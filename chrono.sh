#!/bin/bash
# Chronologie en direct (vendredi) : ~/chrono "constat : VIP sur n1 et n2"
# Ajoute une ligne horodatee a ~/chrono-incident.txt et l'affiche.
printf '%s  %s\n' "$(date '+%F %T')" "$*" | tee -a "$HOME/chrono-incident.txt"
