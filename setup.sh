#!/usr/bin/env bash
# First-time setup. Run once: bash setup.sh
set -euo pipefail
cd "$(dirname "$0")"

for tool in java python3 npm docker psql; do
  command -v "$tool" >/dev/null || { echo "Please install $tool first. See README.md."; exit 1; }
done
if [ ! -f data/ml-latest-small/ratings.csv ]; then
  echo "Download ml-latest-small.zip from https://grouplens.org/datasets/movielens/latest/"
  echo "and unzip it into the data folder. Then run this again."
  exit 1
fi

[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
(cd website && npm install)

pg_isready -q || sudo service postgresql start
psql -d postgres -c "" 2>/dev/null || sudo -u postgres createuser --createdb "$USER"
psql -d video_recommender -c "" 2>/dev/null || createdb video_recommender

python step1_baseline.py
python step2_als.py
python evaluate.py
docker compose up -d
python retrain.py
echo "Setup finished. Start everything with: bash start.sh"
