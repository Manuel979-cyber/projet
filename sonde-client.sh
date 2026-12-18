#!/bin/bash
# Sonde "client" en continu (vendredi) : chaque seconde, code de la page d'accueil et de /health
# via la VIP, et noeud qui a repondu (en-tete X-Served-By). Journal : ~/sonde-client.log
while true; do
  t=$(date '+%T')
  a=$(curl -s -o /dev/null -D - --max-time 1 -w 'CODE=%{http_code}' http://192.168.56.100/ | tr -d '\r')
  h=$(curl -s -o /dev/null --max-time 1 -w '%{http_code}' http://192.168.56.100/health)
  printf '%s accueil=%s health=%s noeud=%s\n' "$t" "${a##*CODE=}" "$h" "$(printf '%s' "$a" | awk -F': ' 'tolower($1)=="x-served-by"{print $2}')"
  sleep 1
done
