#!/usr/bin/env bash
# First-time setup. Run once: bash setup.sh
set -euo pipefail
cd "$(dirname "$0")"

for tool in java python3 node npm docker psql; do
  command -v "$tool" >/dev/null || { echo "Please install $tool first. See README.md."; exit 1; }
done
# Check these now, because training takes minutes and the website and Kafka come last
node -e 'const [a, b] = process.versions.node.split("."); process.exit(a > 20 || (a == 20 && b >= 9) ? 0 : 1)' || {
  echo "Node.js $(node --version) is too old. Please install 20.9 or newer from https://nodejs.org"; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is not running, or you may not use it. Start it and try again."; exit 1; }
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
