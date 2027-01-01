# Video recommender
 
A movie recommender that updates live as you like films, explains its picks, and openly shows how well its model works.
 
**[Try the live demo](https://YOUR-NAME.duckdns.org)**, running on AWS EC2. No sign-up needed. It may be offline at times, because I stop the server to save costs.
 
![A new visitor picks a mood and three movies, gets a list, then likes one more movie and the list changes](docs/demo.gif)
 
*Recorded in real time, not sped up.*
 
## Key results
 
| | Compared with | Result |
|---|---|---|
| Users who got a movie they went on to like, **32 million ratings** | 33% when showing popular movies | **54%** with my model |
| The same test on the **small dataset** (100,836 ratings) | 32% when showing popular movies | **49%** with my model |
| Time from a like to the new list on screen | 3.25 seconds before I sped it up | **0.67 seconds** now |
 
The first two rows are offline tests: each user gets 10 recommendations, which are compared with movies they rated later. No real visitors were involved. The times are medians of 24 likes on my laptop. The 32M test took 26m 46s on that same laptop, which has 16 GB of RAM.
 
How I measured [the model](docs/design.md#evaluation) and [the times](docs/design.md#real-time-re-ranking)
 
## Screenshots
 
| Home page | Demo profile | Model results |
|---|---|---|
| ![Home page with a top pick and a row of movies, each with the reason it was chosen](docs/images/home.jpg) | ![A MovieLens user's favourite crime movies next to what the model recommends](docs/images/demo-profile.jpg) | ![Results page: 54% of users got a movie they went on to like](docs/images/results.jpg) |
| Each pick says why it is there | What a real, anonymous MovieLens user liked, and what the model suggests | Scores, and where the model falls short |
 
## How it works
 
```mermaid
flowchart LR
  W[Next.js website] -- like --> A[FastAPI] --> K[[Kafka]] --> S[Spark stream] --> P[Python ranking] --> R[(Redis)]
  R -- new list --> A
  M[(MovieLens ratings)] --> T[Daily Spark training] --> D[(PostgreSQL)] --> P
```
 
- **Every day,** Spark trains a model called ALS, which learns from what people with similar taste liked.
- **After each like,** Kafka passes it to a Spark stream, and Python ranks that visitor's list again.
- **Technologies:** Python, Spark, Kafka, Redis, PostgreSQL, FastAPI, Next.js, TypeScript, MUI, Docker and AWS EC2.
 
[Full design](docs/design.md)
 
## Three decisions
 
**Ranking moved from Spark to Python.** I timed each stage of a like. Ranking one list took Spark 1.4 seconds, mostly to plan and start a job for a few hundred sums. Plain Python takes less than 0.01 seconds and gave the same lists in 240 random comparisons. Spark still does the training and the stream.
 
**Training only on liked movies.** At first the model learned from every rating, so even a movie somebody disliked counted as one they had chosen. Now it learns only from ratings of 3.5 stars or higher. Of everything I tried, this helped the most.
 
**Guests without login.** Anyone can try it at once. The first like creates a guest with a random code in a secure cookie, and the database stores only a hash of that code. No names or emails are collected, and guests can delete their data at any time.
 
## Run it
 
You need Linux or WSL with:
 
- Java 17, Python 3.11 or newer, and PostgreSQL. On Ubuntu: `sudo apt install openjdk-17-jdk python3-venv postgresql`
- [Node.js](https://nodejs.org/en/download) 20.9 or newer. The package in Ubuntu 24.04 is too old.
- [Docker](https://docs.docker.com/get-started/get-docker/), running
 
Then:
 
1. Clone this repository and open its folder.
2. In your browser, download `ml-latest-small.zip` from [GroupLens](https://grouplens.org/datasets/movielens/latest/). Unzip it into `data/`, so that `data/ml-latest-small/ratings.csv` exists.
3. Set up once, which takes about 5 minutes plus downloads: `bash setup.sh`
4. Optional, for movie photos: get a free [TMDB API key](https://www.themoviedb.org/settings/api) (v3) and put `TMDB_API_KEY=your_key` in `website/.env.local`. Without it, the website draws its own artwork.
5. Start everything: `bash start.sh`
6. Open http://localhost:3000 in Chrome or Edge. Safari only keeps secure cookies on HTTPS sites.
 
Press Ctrl+C to stop. Logs are in `logs/`.
 
## Limits
 
- The website's own model is trained on the small dataset. The 32M run only tests the method, with settings chosen on the small dataset.
- Many test users still got no movie they went on to like: 46% on 32 million ratings, and 51% on the small dataset.
- Fans of documentaries got almost none of them.
- It runs on one server, so it is not built for heavy traffic. [How I put it online](docs/deploy.md)
 
## Data credits
 
The ratings come from [MovieLens](https://grouplens.org/datasets/movielens/). They are not included here, because the licence does not allow it without permission.
 
> F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context. ACM Transactions on Interactive Intelligent Systems 5, 4: 19:1-19:19. https://doi.org/10.1145/2827872
 
Movie photos and descriptions come from [TMDB](https://www.themoviedb.org). This product uses the TMDB API but is not endorsed or certified by TMDB.
 
