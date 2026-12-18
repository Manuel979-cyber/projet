#!/bin/bash
# Type de media Zabbix "Oreade - fichier" : ecrit chaque notification dans /var/log/zabbix/alerts.log
# Parametres : $1 destinataire ({ALERT.SENDTO}), $2 sujet ({ALERT.SUBJECT}), $3 message ({ALERT.MESSAGE})
printf '%s | %s | %s | %s\n' "$(date '+%F %T')" "$1" "$2" "$(printf '%s' "$3" | tr '\n' ' ')" >> /var/log/zabbix/alerts.log
