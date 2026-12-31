#!/bin/sh
# Points the web address at this server. AWS gives the server a new IP address after every stop.
last=""
while true; do
  # The address in "ip" is empty, so DuckDNS uses the one that this request comes from
  answer=$(curl -sS --max-time 20 "https://www.duckdns.org/update?domains=$DUCKDNS_NAME&token=$DUCKDNS_TOKEN&ip=" 2>/dev/null)
  if [ "$answer" = "OK" ]; then
    [ "$last" = "OK" ] || echo "$DUCKDNS_NAME.duckdns.org points to this server"
    pause=300
  else
    echo "DuckDNS did not accept the update. Check DUCKDNS_NAME and DUCKDNS_TOKEN in .env"
    pause=30
  fi
  last=$answer
  sleep $pause
done
