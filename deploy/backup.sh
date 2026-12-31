#!/bin/sh
# Saves the guests, likes and hidden movies once a day. The retrain can rebuild everything else.
# It checks every hour, because the server may be off at any fixed time.
while true; do
  file=/backups/guests-$(date +%F).sql.gz
  if [ ! -f "$file" ]; then
    if pg_dump --clean --if-exists --no-owner -t guests -t likes -t dismissed -Z 6 -f "$file.part"; then
      mv "$file.part" "$file"
      echo "Saved $file"
    else
      rm -f "$file.part"
      echo "The backup failed. Trying again in an hour"
    fi
  fi
  find /backups -name 'guests-*.sql.gz' -mtime +6 -delete # older than 7 days
  sleep 3600
done
