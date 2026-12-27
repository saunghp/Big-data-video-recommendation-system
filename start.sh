#!/usr/bin/env bash
# Starts everything: bash start.sh     Press Ctrl+C to stop.
cd "$(dirname "$0")" || exit 1
mkdir -p logs && rm -f logs/*.log
[ -d .venv ] || { echo "Run this first: bash setup.sh"; exit 1; }
source .venv/bin/activate

docker compose up -d || { echo "Docker is not running. Open Docker Desktop and try again."; exit 1; }
pg_isready -q || sudo service postgresql start

for port in 8000 3000; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "Port $port is already in use. Stop the old API or website with Ctrl+C first."
    exit 1
  fi
done

stop() {
  trap - INT EXIT
  trap "" TERM
  echo; echo "Stopping..."
  kill -TERM 0  # everything this script started
  wait 2>/dev/null
  docker compose stop
}
trap 'stop; exit 0' INT TERM
trap stop EXIT

export PYTHONUNBUFFERED=1
uvicorn step4_api:app --no-access-log > logs/api.log 2>&1 &
python step5_stream.py           > logs/stream.log 2>&1 &
python retrain.py --every-hours 24 > logs/retrain.log 2>&1 &
(cd website && exec npm run dev) > logs/website.log 2>&1 &

echo "Starting. This can take a minute..."
until grep -q "^Ready" logs/stream.log; do
  if [ "$(jobs -rp | wc -l)" -lt 4 ]; then
    echo "Something stopped. The last lines of each log:"
    tail -n 5 logs/*.log
    exit 1
  fi
  sleep 1
done
echo "Ready: open http://localhost:3000"
echo "Watching live updates. Press Ctrl+C to stop everything."
tail -n 0 -f logs/stream.log &
wait
