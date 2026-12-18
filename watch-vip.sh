#!/bin/bash
# Sonde du client, une requete par seconde sur la VIP : heure, code HTTP, version servie, noeud qui repond.
# Usage : ~/watch-vip.sh | tee -a ~/chrono-vip.log      (Ctrl+C pour arreter)
VIP=${1:-192.168.56.100}
while true; do
  r=$(curl -s -D - -o /dev/null --max-time 1 -w '%{http_code}' "http://$VIP/health")
  code=${r: -3}
  ver=$(printf '%s' "$r" | awk -F': ' 'tolower($1)=="x-app-version"{gsub(/[\r"]/,"",$2); print $2}')
  printf '%s %s version=%s\n' "$(date '+%T.%3N')" "$code" "${ver:--}"
  sleep 1
done
