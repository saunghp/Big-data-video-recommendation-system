"""
Test the live ALS model on MovieLens 32M, next to the popularity baseline.

    python run_32m.py --data data/ml-latest-small    check this script on the small dataset
    python run_32m.py --sample 0.1                    a random 10% of the 32M users
    python run_32m.py                                 all 32M users
    python run_32m.py --publish                       also show them on the results page

This only tests the model. It never uses the website's database or the output folder, and
only --publish changes a file of the website: website/app/results/results.json. It adds
totals, no MovieLens data, and leaves the results of the small dataset as they are.
Everything is saved in output-32m, one folder for each run. Each step is saved when it is
done, so after a stop the same command continues with the next step. ALS can't continue in
the middle of its training, so a stop in step 4 starts step 4 again.

The settings of ALS were chosen by experiment.py on the small dataset (ml-latest-small), not
on 32M. They may not be the best ones here.
"""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import signal
import sys
import threading
import time
from pathlib import Path

# One thread for each Python worker, because Spark already runs several of them
os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
os.environ["PYSPARK_PYTHON"] = sys.executable  # also works when .venv isn't active

import numpy as np
from pyspark.ml.recommendation import ALSModel
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from evaluate import (
    PUBLISHED,
    compare,
    genre_movies,
    load_genres,
    movie_genres,
    publish,
    score_users,
    user_tastes,
)
from step1_baseline import RELEVANT_RATING, load, split_by_time
from step2_als import MODELS, fit_als, fit_implicit, recommend

ROOT = Path(__file__).resolve().parent / "output-32m"
MODEL = "new"  # in step2_als.py
SEED = 42
TRIAL = 2  # iterations of the short training that comes before the real one
LEAST_FREE = 500  # MB. Stop below this, before Ubuntu has to stop programs itself
SETTINGS_FROM = "ml-latest-small"
NOTE = f"Settings were chosen on the small dataset ({SETTINGS_FROM}), not tuned for 32M."
TEST = ("ratings", "split", "popularity", "train", "lists", "scores")
STEPS = (*TEST, "tastes")  # the last one is only for the results page


def parse_args():
    p = argparse.ArgumentParser(description="Test the live ALS model on MovieLens 32M")
    p.add_argument("--data", default="data/ml-32m", help="unzipped MovieLens folder")
    p.add_argument("--sample", type=float, default=1.0, help="share of the users, such as 0.1")
    p.add_argument("--k", type=int, default=10, help="recommendations per user")
    p.add_argument("--memory", default="4g", help="Spark driver memory")
    p.add_argument("--cores", type=int, default=6, help="processor cores for Spark")
    p.add_argument("--max-hours", type=float, default=8, help="don't start a longer training")
    p.add_argument("--publish", action="store_true", help="also update the website's results page")
    args = p.parse_args()
    if not 0 < args.sample <= 1:
        p.error("--sample must be above 0 and at most 1")
    if args.publish and (args.sample < 1 or Path(args.data).name != "ml-32m"):
        p.error("--publish is only for all users of ml-32m. evaluate.py publishes the small dataset")
    return args


def duration(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02}m"
    return f"{minutes}m {seconds:02}s"


def folder_mb(folder):
    total = 0
    for path, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.lstat(os.path.join(path, name)).st_size
            except FileNotFoundError:  # Spark removes its temporary files while we count
                pass
    return total / 1e6


def free_mb():
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable"):
            return int(line.split()[1]) / 1024


def our_processes():
    """This process and everything it started: Java and the Python workers."""
    children = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                stat = Path("/proc", entry, "stat").read_text()
            except OSError:  # it has just ended
                continue
            parent = int(stat.rsplit(")", 1)[1].split()[1])
            children.setdefault(parent, []).append(int(entry))
    found = [os.getpid()]
    for pid in found:
        found += children.get(pid, [])
    return found


def used_mb():
    """Memory of our processes. What they share is counted once (PSS)."""
    total = 0
    for pid in our_processes():
        try:
            for line in open(f"/proc/{pid}/smaps_rollup"):
                if line.startswith("Pss:"):
                    total += int(line.split()[1])
        except OSError:
            pass
    return total / 1024


class Monitor(threading.Thread):
    """Measures memory and temporary files, and shows that the run is still working."""

    def __init__(self, temporary):
        super().__init__(daemon=True)
        self.temporary = temporary
        self.begin("start")

    def begin(self, name):
        self.name_now, self.started = name, time.time()
        self.peak = self.peak_temporary = 0
        self.least_free = float("inf")

    def result(self):
        return {
            "seconds": round(time.time() - self.started, 1),
            "peak_memory_mb": round(self.peak),
            "least_free_mb": round(min(self.least_free, free_mb())),
            "peak_temporary_mb": round(self.peak_temporary),
        }

    def run(self):
        shown = time.time()
        while True:
            used, free, files = used_mb(), free_mb(), folder_mb(self.temporary)
            self.peak = max(self.peak, used)
            self.least_free = min(self.least_free, free)
            self.peak_temporary = max(self.peak_temporary, files)
            if free < LEAST_FREE:
                print(
                    f"\nSTOPPED: only {free:.0f} MB of memory was free. "
                    "The finished steps are saved.", flush=True,
                )
                for pid in reversed(our_processes()):
                    os.kill(pid, signal.SIGKILL)
            if time.time() - shown >= 30:
                shown = time.time()
                print(
                    f"    {time.strftime('%H:%M:%S')}  {self.name_now}, "
                    f"{duration(shown - self.started)} so far. Memory {used / 1024:.1f} GB, "
                    f"free {free / 1024:.1f} GB, temporary files {files / 1000:.1f} GB",
                    flush=True,
                )
            time.sleep(1)


class Run:
    """The steps of one run, with a small file for each finished step."""

    def __init__(self, folder, settings, monitor):
        self.folder, self.settings, self.monitor = folder, settings, monitor
        self.redo = False

    def path(self, name):
        return str(self.folder / name)

    def step(self, name, work):
        number = f"Step {STEPS.index(name) + 1} of {len(STEPS)}: {name}"
        done = self.folder / f"{name}.json"
        if done.exists() and not self.redo:
            saved = json.loads(done.read_text())
            if saved["settings"] == self.settings:
                print(f"{number}: already done in {duration(saved['seconds'])}", flush=True)
                return saved["facts"]
        # The later steps were made from the old result of this one, so they run again too
        self.redo = True
        for later in STEPS[STEPS.index(name):]:
            (self.folder / f"{later}.json").unlink(missing_ok=True)

        print(f"{number}: started at {time.strftime('%H:%M:%S')}", flush=True)
        self.monitor.begin(name)
        facts = work()
        measured = self.monitor.result()
        temporary = done.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"settings": self.settings, **measured, "facts": facts}, indent=2)
        )
        temporary.replace(done)
        print(
            f"{number}: done in {duration(measured['seconds'])}, "
            f"peak memory {measured['peak_memory_mb'] / 1024:.1f} GB",
            flush=True,
        )
        return facts


def check_file(folder):
    """Compare ratings.csv with checksums.txt. The small dataset doesn't have one."""
    sums = folder / "checksums.txt"
    if not sums.exists():
        return "no checksums.txt"
    expected = {name: value for value, name in map(str.split, sums.read_text().splitlines())}
    with open(folder / "ratings.csv", "rb") as f:
        if hashlib.file_digest(f, "md5").hexdigest() != expected["ratings.csv"]:
            raise SystemExit("ratings.csv is damaged or incomplete. Download it again.")
    return "ok"


def popular_lists(spark, train, users, k):
    """The K most rated movies that each user has not rated yet, like recommend_popular()."""
    popular = train.groupBy("movieId").count().orderBy(F.desc("count"), "movieId")
    shared = spark.sparkContext.broadcast([r["movieId"] for r in popular.collect()])

    def pick(rows):
        for row in rows:
            seen, rank = set(row["seen"]), 0
            for movie in shared.value:
                if movie not in seen:
                    rank += 1
                    yield row["userId"], movie, rank
                    if rank == k:
                        break

    seen = train.join(users, "userId").groupBy("userId")
    rows = seen.agg(F.collect_list("movieId").alias("seen")).rdd.mapPartitions(pick)
    return spark.createDataFrame(rows, "userId INT, movieId INT, rank INT")


def published_results(folder, name, k):
    """The totals for the results page, from the files that the steps saved."""
    saved = {s: json.loads((folder / f"{s}.json").read_text()) for s in STEPS}
    facts = {s: saved[s]["facts"] for s in STEPS}
    scores, tastes = facts["scores"], facts["tastes"]
    return {
        "name": name,
        "size": {key: facts["ratings"][key] for key in ("ratings", "users", "movies")}
        | {"movies_listed": tastes["movies_listed"]},
        "k": k,
        "train_ratings": facts["split"]["train_ratings"],
        "test_ratings": facts["split"]["test_ratings"],
        "users_scored": scores["users"],
        "users_without_high_rating": scores["users_without_high_rating"],
        "settings_from": SETTINGS_FROM,
        "run": {
            "seconds": round(sum(saved[s]["seconds"] for s in TEST)),
            "peak_memory_mb": max(saved[s]["peak_memory_mb"] for s in TEST),
            "ratings_learned": facts["split"]["used_by_als"],
        },
        "models": {
            ours: {
                "precision": scores["models"][name]["precision"],
                "ndcg": scores["models"][name]["ndcg"],
                "users_with_hit": tastes["users_with_hit"][name],
                "movies_recommended": scores["models"][name]["movies"],
            }
            for ours, name in (("popularity", "popularity"), ("new", "als"))
        },
        "new_against": {"popularity": scores["als_against_popularity"]},
        "tastes": tastes["tastes"],
    }


def show(scores):
    models, gain = scores["models"], scores["als_against_popularity"]
    print(f"\n=== {scores['users']:,} test users ===")
    print(f"{'':22}{'Popularity':>11}{'New ALS':>9}")
    for label, key, form in (
        ("NDCG", "ndcg", ".4f"), ("Precision", "precision", ".4f"),
        ("Users with a hit", "hit_rate", ".1%"), ("Different movies", "movies", ","),
    ):
        print(f"{label:22}{models['popularity'][key]:>11{form}}{models['als'][key]:>9{form}}")
    print(f"ALS gain in NDCG: {gain['gain']:+.4f}, 95% {gain['low']:+.4f} to {gain['high']:+.4f}")
    print(f"ALS better {gain['better']:,}, same {gain['same']:,}, worse {gain['worse']:,}")
    print(
        f"Users with no training rating of {MODELS[MODEL]['min_rating']} or higher: "
        f"{scores['users_without_high_rating']:,}. They got popular movies, and they count."
    )
    print(NOTE)


def main():
    args = parse_args()
    data = Path(args.data)
    folder = ROOT / f"{data.name}-{args.sample * 100:g}pct"
    folder.mkdir(parents=True, exist_ok=True)
    lock = open(folder / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("This run is already going in another window.") from None

    # /tmp is kept in memory on this computer, so temporary files go to the disk instead
    temporary = folder / "temporary"
    shutil.rmtree(temporary, ignore_errors=True)
    temporary.mkdir()
    os.environ["TMPDIR"] = os.environ["SPARK_LOCAL_DIRS"] = str(temporary)
    monitor = Monitor(temporary)
    monitor.start()

    spark = (
        SparkSession.builder.appName("MovieLens32M")
        .master(f"local[{args.cores}]")
        .config("spark.driver.memory", args.memory)
        .config("spark.driver.extraJavaOptions", f"-Djava.io.tmpdir={temporary}")
        .config("spark.local.dir", str(temporary))
        .config("spark.sql.shuffle.partitions", "64")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    spark.sparkContext.setCheckpointDir(str(temporary / "checkpoints"))

    settings = {
        "data": args.data, "sample": args.sample, "seed": SEED, "k": args.k,
        "model": MODELS[MODEL],
    }
    run = Run(folder, settings, monitor)

    def table(name):
        return spark.read.parquet(run.path(name))

    def high(df):
        return df.filter(F.col("rating") >= MODELS[MODEL]["min_rating"])

    def test_users():
        return table("relevant").select("userId").distinct()

    def prepare():
        checksum = check_file(data)
        ratings, _ = load(spark, data)
        if args.sample < 1:
            ids = sorted(r["userId"] for r in ratings.select("userId").distinct().collect())
            size = round(len(ids) * args.sample)
            chosen = np.random.default_rng(SEED).choice(ids, size, replace=False)
            chosen = spark.createDataFrame([(int(u),) for u in chosen], "userId INT")
            ratings = ratings.join(F.broadcast(chosen), "userId")
        ratings.write.mode("overwrite").parquet(run.path("ratings"))
        size = table("ratings").agg(
            F.count("*").alias("ratings"),
            F.countDistinct("userId").alias("users"),
            F.countDistinct("movieId").alias("movies"),
        )
        return {"checksum": checksum, **size.first().asDict()}

    def split():
        train, test = split_by_time(table("ratings"))
        train.write.mode("overwrite").parquet(run.path("train"))
        test.write.mode("overwrite").parquet(run.path("test"))
        relevant = table("test").filter(F.col("rating") >= RELEVANT_RATING)
        relevant.select("userId", "movieId").write.mode("overwrite").parquet(run.path("relevant"))
        return {
            "train_ratings": table("train").count(),
            "test_ratings": table("test").count(),
            "used_by_als": high(table("train")).count(),
            "test_users": test_users().count(),
            "without_high_rating": test_users()
            .join(high(table("train")), "userId", "left_anti").count(),
        }

    def popularity():
        lists = popular_lists(spark, table("train"), test_users(), args.k)
        lists.write.mode("overwrite").parquet(run.path("popular_lists"))
        return {"rows": table("popular_lists").count()}

    def train():
        model = MODELS[MODEL]
        params = {k: model[k] for k in ("rank", "regParam", "alpha")} | {"maxIter": TRIAL}
        begun = time.time()
        fit_als(high(table("train")), params, implicit=True)
        trial = time.time() - begun
        # Loading the data is in the trial too, so this is a little too high
        guess = trial * model["maxIter"] / TRIAL
        print(
            f"    Trial of {TRIAL} iterations: {duration(trial)}. "
            f"All {model['maxIter']} should take at most about {duration(guess)}", flush=True,
        )
        if guess > args.max_hours * 3600:
            raise SystemExit(f"That is over {args.max_hours:g} hours, so training didn't start.")
        begun = time.time()
        fitted = fit_implicit(table("train"), MODEL)
        fitted.write().overwrite().save(run.path("model"))
        return {
            "trial_seconds": round(trial, 1),
            "training_seconds": round(time.time() - begun, 1),
            "users": fitted.userFactors.count(),
            "movies": fitted.itemFactors.count(),
        }

    def lists():
        model = ALSModel.load(run.path("model"))
        recs = recommend(spark, model, table("train"), test_users(), args.k)
        recs.write.mode("overwrite").parquet(run.path("als_lists"))
        return {"rows": table("als_lists").count()}

    def scores():
        relevant = table("relevant").cache()
        seen = table("train").select("userId", "movieId")
        precision, ndcg, models = {}, {}, {}
        for name, saved in (("popularity", "popular_lists"), ("als", "als_lists")):
            recs = table(saved)
            if recs.count() != facts["test_users"] * args.k:
                raise SystemExit(f"Some {name} lists don't have {args.k} movies.")
            if recs.join(seen, ["userId", "movieId"]).count():
                raise SystemExit(f"Some {name} lists have movies that the user already rated.")
            precision[name], ndcg[name] = score_users(recs, relevant, args.k)
            models[name] = {
                "ndcg": round(float(ndcg[name].mean()), 4),
                "precision": round(float(precision[name].mean()), 4),
                "hit_rate": round(float((precision[name] > 0).mean()), 4),
                "movies": recs.select("movieId").distinct().count(),
            }
        return {
            "note": NOTE,
            "users": len(ndcg["als"]),
            "users_without_high_rating": facts["without_high_rating"],
            "models": models,
            "als_against_popularity": compare(precision, ndcg, "als", "popularity"),
        }

    def tastes():
        genres = load_genres(data)
        by_genre = movie_genres(spark, genres)
        fans = user_tastes(table("train"), by_genre, test_users()).cache()
        users = {r["genre"]: r["count"] for r in fans.groupBy("genre").count().collect()}
        hits, in_genre = {}, {}
        for name, saved in (("popularity", "popular_lists"), ("als", "als_lists")):
            recs = table(saved)
            found = recs.join(table("relevant"), ["userId", "movieId"])
            hits[name] = found.select("userId").distinct().count()
            in_genre[name] = genre_movies(recs, fans, by_genre)
        return {
            "movies_listed": len(genres),
            "users_with_hit": hits,
            "tastes": [
                {
                    "genre": genre,
                    "users": n,
                    "popularity": round(in_genre["popularity"].get(genre, 0) / n, 4),
                    "new": round(in_genre["als"].get(genre, 0) / n, 4),
                }
                for genre, n in sorted(users.items(), key=lambda x: (-x[1], x[0]))
            ],
        }

    size = run.step("ratings", prepare)
    print(f"    {size['ratings']:,} ratings, {size['users']:,} users, {size['movies']:,} movies")
    facts = run.step("split", split)
    print(f"    ALS learns from {facts['used_by_als']:,} of {facts['train_ratings']:,} ratings")
    run.step("popularity", popularity)
    run.step("train", train)
    run.step("lists", lists)
    show(run.step("scores", scores))
    print()
    run.step("tastes", tastes)

    spark.stop()
    shutil.rmtree(temporary, ignore_errors=True)
    print(f"\n{'Step':12}{'Time':>9}{'Memory':>10}{'Least free':>12}{'Temporary':>11}")
    total = 0
    for name in STEPS:
        s = json.loads((folder / f"{name}.json").read_text())
        total += s["seconds"] if name in TEST else 0
        print(
            f"{name:12}{duration(s['seconds']):>9}{s['peak_memory_mb'] / 1024:>7.1f} GB"
            f"{s['least_free_mb'] / 1024:>9.1f} GB{s['peak_temporary_mb'] / 1000:>8.1f} GB"
        )
    print(f"{'Total':12}{duration(total):>9}  without tastes")
    print(f"Saved in {folder}, {folder_mb(folder) / 1000:.2f} GB")
    if args.publish:
        publish(published_results(folder, data.name, args.k))
        print(f"Published to {PUBLISHED}")


if __name__ == "__main__":
    main()
