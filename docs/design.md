# System design

## Framework

The system has an offline path for accuracy, a real-time path for speed, and a serving layer that combines them.

| Layer | Technology | Why |
|---|---|---|
| Batch processing | Spark (PySpark, MLlib) | ALS is built in and scales to larger datasets |
| Event queue | Kafka | Keeps likes safe for a day if the stream stops, and separates the website from Spark |
| Stream processing | Spark Structured Streaming | Remembers its place in Kafka, so a restart loses no likes |
| Ranking | Python | One guest's list is too small to be worth a Spark job |
| Fast store | Redis | Holds each user's current live list |
| Permanent store | PostgreSQL | Holds batch results, movies and likes |
| API | FastAPI | Same language as the recommendation code |
| Website | Next.js, MUI, Zustand | Zustand tracks likes that are waiting for an update |

## Module interactions

### A like, in real time

```mermaid
sequenceDiagram
  participant W as Website
  participant A as API
  participant K as Kafka
  participant S as Spark stream
  participant P as PostgreSQL
  participant R as Redis
  W->>A: POST /me/likes with the cookie
  A->>P: find or create the guest
  A->>K: like event
  A-->>W: 202 sent
  K->>S: micro-batch
  S->>P: check that the guest exists, save the like (not committed yet)
  S->>P: read this guest's model results
  S->>S: re-rank this guest in Python
  S->>R: new list (up to 50)
  S->>P: commit
  loop every 0.25 seconds until Spark has finished it
    W->>A: GET recommendations
    A->>P: likes and last_event
    A->>R: live list
    A-->>W: list and likes
  end
```

The like and the guest's `last_event` (the time of the newest finished event) are committed only after the new list is in Redis. The website stops waiting when `last_event` reaches its own click, so it never shows the old list as if it were new. The API also keeps the time of the newest click in Redis for a minute (`sent:<id>`), so a page that is reloaded in between keeps waiting. It checks every 0.25 seconds, every second after the first 5 seconds, and gives up after 30. Processing the same event twice gives the same result, so a retry after a crash is safe.

### Removing a like

The filled heart removes a like on every page, and `/likes` lists all of them. The removal is an `unlike` event in the same Kafka partition as the like. If the API deleted the row itself, a like that Spark had not saved yet would come back a moment later.

- Spark deletes the like and makes the list again from the likes that are left. The "Because you liked" row goes too, and the next retrain does not see the like.
- If one batch has several clicks on a movie, only the last one counts.
- Without any likes, the live list is deleted and the guest sees the top rated movies.
- Undo sends the like again with its old time, so it returns to its old place.
- For guests with 20 or more likes, the model may already know the removed like. That influence stays until the next retrain, and a retrain that is already running may still include it.

### Choosing movies

A new visitor to the home page chooses a mood, and then at least 3 movies. "Choose again" on the My likes page opens the same steps with the current likes ticked.

- **Moods** are sets of genres in `starters.py`, such as Comedy for "Something funny". The mood stays in the browser tab and is sent with each request. It is not saved with the guest.
- **Movies to pick:** 24 with 50 or more ratings. Half match the mood and half are varied, and each period from before 1970 to the 2010s gets its turn. A search box finds the rest.
- **One event:** `POST /me/picks` sends all new and removed likes as one `picks` event, so Spark saves them together and the page updates once. Only the differences are sent, so old likes keep their dates.
- **Waiting:** the website shows "Finding movies for you". After 5 seconds it shows top rated movies from the mood instead. If the real list arrives later, a small message offers it, so the page never changes while someone is using it. It keeps looking for 10 minutes.
- **Skip** leads to the top rated movies. The browser remembers that, and a link to a movie page is never interrupted.

### Guests

There is no login. The first like or dismissal creates a guest, so people who only look around leave nothing behind.

| Question | Answer |
|---|---|
| Who is this? | A random 256-bit code in a cookie. PostgreSQL has only its SHA-256 hash |
| Can page scripts read the code? | No. The cookie is `Secure`, `HttpOnly` and `SameSite=Lax` |
| Can a visitor ask for someone else's data? | No. Addresses start with `/me`, and the API ignores any user id |
| Can another website change a guest's data? | No. The API refuses changes whose `Origin` is not on the `SITE_URLS` list |
| Can an id clash with MovieLens? | No. Guests start at 1,000,000,000, and no id is used twice. The 32M dataset has about 200,000 users |

The browser only talks to Next.js, which forwards `/backend/...` to FastAPI at `API_URL`. The website sends changes one at a time, so two quick clicks can't create two guests.

**Deleting.** "Reset choices" on the My likes page removes the guest, likes, dismissals and lists in one transaction. The stream locks the guest while it saves a like, and drops likes from guests that no longer exist, so a like that is still in Kafka can't bring data back. The retrain job also deletes guests who have not visited for 90 days, before it trains.

The API also deletes guests who have not visited for 90 days when it starts, because the retrain only runs if the computer is on at that time.

Three copies last longer: Kafka keeps messages for about a day, the public server keeps backups for 7 days, and the files of the last two training runs include guests with 20 or more likes.

### Spark's place in Kafka

Spark remembers which message it read last. If the Kafka topic is ever made again, its messages count from 0, and Spark would skip likes because it remembers a higher number. Each topic has its own id, so the stream keeps a separate checkpoint folder for each, and reads a new topic from the start. Kafka's data is in a Docker volume, so recreating the container keeps the topic.

### The daily retrain

1. `retrain.py` deletes old guests, then reads all ratings, plus the likes of guests who have 20 or more. A like counts as five stars.
2. It trains the implicit ALS model that `LIVE` in `step2_als.py` names. Ratings below 3.5 are left out of the training, but those movies still count as rated, so they are not recommended.
3. `step3_save_to_db.py` replaces the PostgreSQL results in one transaction.
4. The `output/production` link moves to the new run. The stream already uses the new results, because it reads them from PostgreSQL for each like.
5. The live lists of those guests are cleared, because the new model already includes their likes.
6. For guests with fewer than 20 likes who visited in the last 7 days, it sends a `refresh` event, and the stream makes their lists again with the new model.

ALS can't learn much from a few likes, and every MovieLens user has at least 20 ratings, so guests need 20 as well. Until then, their lists come from movies similar to their likes.

Training makes a Spark checkpoint every 10 iterations. Without them, 20 iterations sometimes crashed, because Spark remembers every step since the last one.

**Going back.** `MODELS` in `step2_als.py` has the settings of the old and the new model. To go back, set `LIVE = "old"`, run `python retrain.py` and restart `start.sh`. This changes the training, the similar movies and the weight of the ALS scores together.

If any step before the link moves fails, the live lists stay as they were. The last two runs are kept.

### Where a list comes from

| Order | Source | When |
|---|---|---|
| 1 | Redis (`live`) | The guest liked something since the last retrain, or has fewer than 20 likes |
| 2 | PostgreSQL (`als`) | The guest was in the last training run |
| 3 | PostgreSQL (`mood`) | The lists above are too short, and the visitor chose a mood |
| 4 | PostgreSQL (`top_rated`) | The lists above are too short |

`mood` has the top rated movies that fit the mood, and `top_rated` has those from all movies. This matters for guests who only like rare movies, because those have no similar movies. Visitors without likes get `top_rated` at once. Both use a weighted average, so a few high ratings are not enough. If a guest comes back after the live list has expired, the API sends a `refresh` event and the website waits for the new list.

The website shows 10 movies. Redis and PostgreSQL keep up to 50 per guest, so there is something to show when movies are hidden. If one source runs out, the next one fills the gap. Movies that the guest has liked or dismissed are skipped, and none is repeated.

### Not interested

Dismissing a movie writes one row to PostgreSQL, and the API leaves that movie out of every list. It does not go through Kafka, because hiding a movie needs no model. The replacement appears at once without waiting for Spark, and Undo only deletes the row.

- Search still finds dismissed movies, and their pages offer Undo.
- Liking a dismissed movie cancels the dismissal. A liked movie can't be dismissed.
- Dismissals survive the retrain, but are not used for training.

### Home page rows

`GET /me/rows` returns the rows around the top picks, in this order:

| Row | Movies |
|---|---|
| Something funny for you | Only if the visitor chose a mood, and shown above the top picks. The guest's own ranking after the top 10, limited to movies that fit the mood, and then top rated movies from the mood |
| Because you liked ... | Similar movies, one row for each of the two newest likes |
| Popular with everyone | The most rated movies |
| Popular in a genre | The most rated movies in the two genres that appear most in the top picks |

- The mood never changes the order of the guest's own list. It only adds the row, and fills a list that is too short.
- No movie appears twice, and movies that the guest has liked or dismissed are hidden.
- Rows hold up to 12 movies. Rows with fewer than 5 are left out.
- The rows are a separate request, because the website checks the recommendations several times a second after a like. It loads the rows again only when the recommendations or likes change.

### Demo profiles

`/demo/family`, `/demo/crime`, `/demo/scifi` and `/demo/romance` each show one MovieLens user: 8 movies they rated 4 stars or higher, and their top 10 from the last training run.

- The four users are listed in `starters.py`. The API only accepts those names, never a user id.
- The profiles are view only. They have no like or hide buttons, and nothing is saved.
- They were chosen because they differ: each has more than 100 ratings, and no movie was in two of the four top 10s when they were chosen. A retrain can change the lists. The new model no longer fitted two of the first four users, so family and sci-fi have new ones.
- The favourites were picked to fit the profile's name, so they are not everything that the user likes.
- They belong to ml-latest-small. With another dataset the same ids are other people, so the API checks that the user has rated all 8 movies, and otherwise says the profile does not exist.

### Movie pages

`/movie/{id}` uses the MovieLens id. Next.js renders it on the server from two sources:

| Source | Gives | If it fails |
|---|---|---|
| FastAPI | Title, year, genres and similar movies | The page shows an error with a retry button |
| TMDB | Image, description, length and trailer | The page leaves these out |

- Only the Next.js server calls the TMDB API, so the key never reaches the browser. Errors are not cached.
- Nothing is loaded from YouTube until the visitor presses Play.

### TMDB data

TMDB is optional. Without `TMDB_API_KEY`, the website draws its own artwork, leaves out descriptions, lengths and trailers, and sends nothing to TMDB.

- **Only for showing.** TMDB data is never used to train a model, to rank movies or to choose what somebody sees. The models and the ranking use only MovieLens ratings and guests' likes. TMDB answers stay in the Next.js server and are never written to PostgreSQL, Redis, Kafka or the training files. PostgreSQL has each movie's TMDB number, which comes from MovieLens.
- **Cached for at most 30 days.** Answers are only in the website's memory, so a restart also clears them. A browser keeps a photo's address for one day. TMDB allows 6 months.
- **Credit.** With a key, every page shows TMDB's logo and notice. Without one, neither is shown.
- **Terms.** TMDB's terms forbid using its data "in connection with" a machine learning application. Showing it next to recommendations may count as that, so the public website should have TMDB's permission before it gets a key.

## Public server

[deploy.md](deploy.md) has the steps. `compose.prod.yml` runs everything on one server, and `start.sh` stays the way to run it on a laptop.

```mermaid
flowchart LR
  V[Visitor] -->|"HTTPS, ports 80 and 443"| C[Caddy]
  C --> W[Next.js]
  C -->|/backend| A[FastAPI]
  W --> A
  W -.->|optional| T[TMDB]
  subgraph back ["Private network, no internet"]
    P[(PostgreSQL)]
    R[(Redis)]
    K[Kafka]
    S[Spark stream]
    J[Daily retrain]
    B[Daily backup]
  end
  A --> P & R & K
  K --> S --> P & R
  J --> P
  B --> P
```

- **Private parts.** Only Caddy opens ports. The website can't reach the databases, and Spark's web pages are off.
- **Limits per IP address.** 10 new guests an hour, 600 API requests a minute, and 1,200 pages and photos a minute. All visitors together can start 1,000 guests a day. `limits.py` counts them in memory only, so no address is saved to a disk. Caddy replaces the address header that a visitor sends, so it can't be faked.
- **Search engines.** Every answer has the header `X-Robots-Tag: noindex, nofollow`. There is no `robots.txt` that blocks them, because then they could not read this.
- **Retrain.** It runs at 4:00, Singapore time. A run that was missed because the server was off is skipped. On a laptop, `start.sh` still retrains every 24 hours and catches up.
- **Secrets.** They are in `.env` on the server. Each program only gets the ones it needs, and the Docker images contain no secrets and no MovieLens files.

## Recommendation algorithm

### Offline: ALS matrix factorisation

ALS learns a short list of numbers (factors) for each user and movie. The dot product of the two predicts how well they match. Two kinds of model are trained, because the metrics ask different questions:

| Model | Predicts | Scored by | Chosen settings |
|---|---|---|---|
| Explicit ALS | The star rating | RMSE | rank 10, regularisation 0.2 |
| Implicit ALS, new | What the user will choose | Precision@10, NDCG@10 | rank 80, regularisation 0.1, alpha 0.1, 20 iterations, ratings of 3.5 or higher |
| Implicit ALS, old | The same | The same | rank 10, regularisation 0.1, alpha 1.0, 10 iterations, all ratings |

The website uses the new implicit model. Movies that a user has already rated are removed.

**Why only ratings of 3.5 or higher.** Implicit ALS treats every rating as a sign of interest, and a low one only as a weaker sign. A movie that somebody disliked therefore pulled similar movies into their list. Leaving low ratings out helped more than any other change.

One of the 610 users has no rating that high, so the model does not know them. They get the most rated movies that they have not rated.

**Similar movies** are found with cosine similarity between movie factors. A movie gets a list if it has 5 or more ratings of any kind, but only movies with 5 or more ratings of 3.5 or higher can be in one, because the factors of the others are unreliable. With the new model, 3,525 movies have a list instead of 3,650, and 2,412 can be suggested. All 1,297 movies with 20 or more ratings have one. Requiring 5 high ratings on both sides gave equally good lists, but would have left 1,238 movies without one.

### Real-time: re-ranking

For each candidate movie `m`:

```
score(m) = 2 x ALS score(m) + sum over recent likes i of 0.85^i x similarity(like_i, m)
```

- `i = 0` is the newest like, so older likes count less. The latest 20 are used.
- The ALS score counts only for the first 10 of the user's saved movies.
- It counts double, because the new model's scores are about half as high as the old one's (a median of 0.31 instead of 0.62 in the top 10). The old model used 1. See "Checking the live lists".
- Rated and liked movies are removed, and the best 50 are kept.
- The like that adds most to a score is shown as "Because you liked ...".

**Why Python and not Spark.** Spark trains the model and processes the stream, where there is a lot of data or a place in Kafka to remember. One guest's list is the opposite: at most 20 likes with 20 similar movies each. Spark took about a second to plan and start that job, and about 5 seconds just after a restart. Python takes less than a millisecond, and gave the same lists in 240 random comparisons.

Everything the ranking needs is read from PostgreSQL by guest or by movie, using the primary keys. The stream keeps no ratings in memory, so this also suits MovieLens 32M.

Kafka also waits up to 500 ms for more messages before it answers. The stream sets that to 20 ms, because one like should not wait for the next.

**Before and after.** Measured on 27 December 2026 on one laptop, from the click until the page showed the new list. The old and the new code ran right after each other. Medians of 24 likes, in seconds:

| Stage | Before | After |
|---|---|---|
| Website to Kafka | 0.05 | 0.04 |
| Spark notices the message | 0.16 | 0.15 |
| Spark reads it | 0.56 | 0.08 |
| Ranking | 1.40 | under 0.01 |
| Saving to PostgreSQL and Redis | 0.02 | 0.01 |
| The website notices | 0.81 | 0.24 |
| **Total** | **3.25** | **0.67** |

The slowest like took 4.74 seconds before and 0.81 after. The total is a median too, so the stages do not add up to it exactly. The first like after a restart is slower, because Spark is still warming up: 6.63 seconds before and 2.56 after, over four restarts.

### Evaluation

- **Data:** MovieLens ml-latest-small, with 100,836 ratings from 610 users. It lists 9,742 movies, and 9,724 of them have at least one rating.
- **Split:** each user's oldest 80% of ratings for training, and the newest 20% for testing.
- **Tuning:** on a validation split inside the training data. The test data is used once.
- **Baseline:** movie averages for RMSE, and the most rated unseen movies for ranking.
- **A hit** is a recommended movie that the user rated 4 or higher in the test period.

| Metric | Popularity | Old ALS | New ALS |
|---|---|---|---|
| Precision@10 | 0.0581 | 0.0735 | 0.0943 |
| NDCG@10 | 0.0756 | 0.0917 | 0.1182 |
| Users with a hit | 32% | 41% | 49% |
| Different movies recommended | 98 | 564 | 707 |

RMSE is 1.0049 for movie averages and 0.9461 for explicit ALS, which the website does not use.

**How the new model was chosen.** `experiment.py` compared 172 ALS settings, 30 item-based models and 77 mixes of ALS and popularity on a validation split, and scored one winner on the test data. A mix with 40% popularity was not clearly better (NDCG@10 +0.0025, 95% interval -0.0028 to +0.0080), and gave people with less common tastes fewer movies of their favourite genre. The best rank and alpha are at the edge of what was tried, but going from rank 40 to 80 added little.

`evaluate.py` compares the three lists for each of the 592 scored users, using the files saved by steps 1 and 2. It stops if its scores differ from theirs. The totals go to `output/evaluation.json`, and `--publish` also adds them to the website's `/results` page, which can hold several datasets. For ml-latest-small:

| New ALS against | Better | Same | Worse | Average gain in NDCG@10 | 95% bootstrap interval |
|---|---|---|---|---|---|
| Old ALS | 203 | 273 | 116 | 0.0265 | 0.0163 to 0.0369 |
| Popularity | 226 | 264 | 102 | 0.0425 | 0.0298 to 0.0556 |

About half of the users still have no hit. People with less common tastes got 1.22 movies of their favourite genre in their top 10, instead of 1.09, which could be luck. The 19 documentary fans got none, and horror fans less than one.

### Testing on 32M

`run_32m.py` tests the same model on MovieLens 32M: 32,000,204 ratings from 200,948 users, with 87,585 movies listed and 84,432 rated. The live website still uses the model trained on ml-latest-small. **The settings were chosen on the small dataset, not tuned for 32M**, so they may not be the best ones here.

| Metric | Popularity | New ALS |
|---|---|---|
| Precision@10 | 0.0575 | 0.1111 |
| NDCG@10 | 0.0731 | 0.1421 |
| Users with a hit | 33% | 54% |
| Different movies recommended | 345 | 2,281 |

Both were scored on the same 197,241 users. The new ALS was better for 87,776, the same for 79,240 and worse for 30,225. The average gain in NDCG@10 is 0.0690, with a 95% bootstrap interval of 0.0683 to 0.0698. The interval only covers which users were drawn, not training the model again. 68 of the users had no training rating of 3.5 or higher. They got popular movies, as on the website, and they count.

- **Cost:** 26m 46s and 5.2 GB of memory at most, on a laptop with 16 GB. Spark had 4 GB and 6 cores. ALS learned from 16,251,715 ratings of 3.5 or higher, and its training took 19m 29s.
- **After a stop,** the same command continues with the next step. Only the ALS training can't continue in the middle. The run stops itself if less than 500 MB of memory is free.
- **Memory:** `/tmp` is kept in memory here, so Spark's temporary files (up to 7 GB) go to the disk. Spark also counts the hits, and Python only gets a few numbers per user.
- **Less common tastes:** the 5,992 documentary fans got almost no documentaries, as with the small dataset.
- **Not measured:** the old ALS, RMSE, and the mix that website guests get.

Everything is saved in `output-32m`, which Git ignores. `--publish` adds the totals to the results page, and only works for the full run. The page opens with 32M, and each dataset has its own link: `/results?data=32m` and `/results?data=small`.

### Checking the live lists

Guests do not get the offline list. This was checked on the validation split, with MovieLens users acting as guests who gave some likes:

| Guest | Old NDCG@10 | New NDCG@10 | 95% interval of the difference |
|---|---|---|---|
| 1 like | 0.0727 | 0.0748 | -0.0074 to +0.0115, no clear difference |
| 3 likes | 0.0841 | 0.1001 | +0.0040 to +0.0280 |
| 10 likes | 0.0939 | 0.1123 | +0.0050 to +0.0321 |
| 20 or more, with ALS | 0.1029 | 0.1440 | +0.0246 to +0.0576 |

- **Weight of the ALS scores:** with the new model, 1 gave 0.1330, 2 gave 0.1440 and 3 gave 0.1420, so it is 2. The gain from 1 to 2 is clear (95% interval +0.0030 to +0.0190).
- **Less variety between guests:** with 3 likes, all lists together had 1,332 different movies instead of 1,702, and the movies in them are better known.
- These numbers come from the data that also chose the weight, and MovieLens users are not real visitors.

## Database

```mermaid
erDiagram
  movies ||--o{ recommendations : "is recommended in"
  movies ||--o{ similar_movies : "has"
  movies ||--o| popular_movies : "may be"
  movies ||--o{ rated_movies : "is rated in"
  movies ||..o{ likes : "receives"
  movies ||..o{ dismissed : "is hidden in"
  movies {
    int movie_id PK
    text title
    text_array genres
    int tmdb_id
  }
  recommendations {
    int user_id PK
    int rank PK
    int movie_id FK
    real score
  }
  similar_movies {
    int movie_id PK, FK
    int rank PK
    int similar_movie_id FK
    real similarity
  }
  popular_movies {
    int rank PK
    int movie_id FK
    int num_ratings
    real avg_rating
  }
  rated_movies {
    int user_id PK
    int movie_id PK, FK
  }
  likes {
    int user_id PK
    int movie_id PK
    timestamptz liked_at
  }
  dismissed {
    int user_id PK
    int movie_id PK
    timestamptz dismissed_at
  }
  guests {
    int guest_id PK
    bytea code_hash
    timestamptz last_visit
    bigint last_event
  }
  guests ||..o{ likes : "gives"
  guests ||..o{ dismissed : "gives"
```

The first five tables are rebuilt by every retrain. `likes`, `dismissed` and `guests` are kept until the guest is deleted. The first two have no foreign key to `movies`, which would block the rebuild.

Redis has one key per guest, `recs:user:<id>`, with up to 50 live recommendations as JSON. It expires after 7 days.

## Limitations

- **Popularity bias:** well-known movies tend to appear similar to each other.
- **Ratings, not views:** MovieLens has star ratings, while a real video service would mostly have watch history.
- **Dismissals only hide:** they do not push similar movies down. That would need its own evaluation.
- **Single machine:** Spark and Kafka each run on one node here. Both are designed to run on clusters.
- **One browser per guest:** clearing cookies or changing device starts a new guest.
- **One server:** if it stops, the website is offline, and likes that arrive at that moment are lost.
