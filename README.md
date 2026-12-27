# Big data video recommender

Movie recommendations that update right after a like. Spark trains a collaborative filtering model offline and processes the stream of likes from Kafka. Python then ranks each guest's list and saves it in Redis.

## Results

Measured on MovieLens (ml-latest-small: 100,836 ratings from 610 users). It lists 9,742 movies, and 9,724 of them have at least one rating. Each user's newest 20% of ratings were held back for testing, and settings were tuned on training data only.

| Metric | Popularity baseline | ALS | Change |
|---|---|---|---|
| RMSE (lower is better) | 1.0049 | 0.9461 | 6% lower |
| Precision@10 | 0.0581 | 0.0735 | 27% higher |
| NDCG@10 | 0.0756 | 0.0917 | 21% higher |
| Users with a hit in their top 10 | 32% | 41% | 28% higher |
| Different movies recommended | 98 | 564 | 5.8 times as many |

A hit is a recommended movie that the user later rated 4 stars or higher. The website shows these results, and their limits, at `/results`.

## How it works

```mermaid
flowchart LR
  subgraph Offline
    ML[(MovieLens)] --> T[Spark ALS training]
  end
  T --> PG[(PostgreSQL)]
  subgraph Real-time
    K[[Kafka]] --> S[Spark Structured Streaming] --> Y[Python ranking] --> R[(Redis)]
  end
  PG -- model results --> Y
  S -- likes --> PG
  PG -- likes --> T
  PG --> API[FastAPI]
  R --> API
  API <--> W[Next.js website]
  API -- likes --> K
```

- **Offline:** a daily job retrains on all ratings, plus the likes of guests who have 20 or more.
- **Real-time:** each like re-ranks that guest's list, from the first like on. Spark processes the stream, and plain Python does the ranking: one list is only a few hundred sums, so starting a Spark job for it took far longer than the sums.
- **Guests:** there is no login. The first like or "Not interested" creates a guest, whose secret code is kept in a secure cookie. PostgreSQL only stores the code's hash.
- **New visitors** choose a mood and at least 3 movies they like, and get their own list in about a second. They can skip this and see the top rated movies.
- **Demo profiles** at `/demo/family` show what four real MovieLens users liked, next to what ALS recommends to them.
- **Privacy:** no names, emails or locations. Guests can delete their data at any time, and it is deleted after 90 days without a visit.
- **If Redis is down,** the API falls back to PostgreSQL.

The full design is in [docs/design.md](docs/design.md).

## Run it

You need Linux or WSL with Java 17, Python 3.11 or newer, Node.js 20.9 or newer, PostgreSQL and Docker. On Ubuntu:

```bash
sudo apt install openjdk-17-jdk python3-venv nodejs npm postgresql
```

1. Download `ml-latest-small.zip` from [GroupLens](https://grouplens.org/datasets/movielens/latest/) and unzip it into `data/`, so that `data/ml-latest-small/ratings.csv` exists.
2. Set up once: `bash setup.sh`
3. Optional, for movie images: get a free [TMDB](https://www.themoviedb.org/settings/api) API key (v3) and put `TMDB_API_KEY=your_key` in `website/.env.local`. Without it, the website draws its own artwork.
4. Start everything: `bash start.sh`
5. Open http://localhost:3000. Use Chrome or Edge, because Safari only keeps secure cookies on HTTPS sites.

Logs are in `logs/`. Press Ctrl+C to stop.

## Files

| File | Job |
|---|---|
| `step1_baseline.py` | Explore the data, split it by time, score the baseline |
| `step2_als.py` | Tune, train and evaluate ALS |
| `evaluate.py` | Compare ALS with the baseline for the results page |
| `step3_save_to_db.py` | Save results to PostgreSQL |
| `step4_api.py` | FastAPI service |
| `starters.py` | The moods, the movies that new visitors can pick from, and the demo profiles |
| `step5_stream.py` | Real-time updates |
| `retrain.py` | Daily offline retraining |
| `likes.py` | The tables that keep likes and dismissed movies |
| `guests.py` | Create, find and delete guests |
| `website/` | Next.js, TypeScript, MUI and Zustand |

## Data

MovieLens is not included, because its licence does not allow redistribution without permission.

F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context. ACM Transactions on Interactive Intelligent Systems 5, 4: 19:1-19:19. https://doi.org/10.1145/2827872

Movie images come from [TMDB](https://www.themoviedb.org). This product uses the TMDB API but is not endorsed or certified by TMDB.
