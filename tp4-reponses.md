# TP4 — Réponses (lot 3)

*BEKA KAMEWE Manuel — projet OréadeTrack, jeudi (J4)*

## Ce qui est supervisé

| Hôte | Clé | Ce qu'elle mesure | Intervalle |
|---|---|---|---|
| adm | `oreade.vip.http` | code HTTP de `http://192.168.56.100/health`, vu de l'extérieur du cluster (`000` = pas de réponse en 2 s) | 10 s |
| adm | `oreade.vip.version` | en-tête `X-App-Version` servi par la VIP (contrôle du lot 4) | 30 s |
| n1, n2 | `cluster.nodes.online` | nombre de nœuds Online vus par ce nœud (`crm_mon` via sudo, en lecture seule) | 15 s |
| n1, n2 | `cluster.vip.local` | 1 si ce nœud porte la VIP, 0 sinon : c'est **le porteur de la VIP** | 15 s |
| n1, n2 | `agent.ping` | l'agent répond | 30 s |

Les trois déclencheurs du lot 3 :

| Déclencheur | Expression | Sévérité |
|---|---|---|
| OreadeTrack : VIP indisponible | `count(/adm/oreade.vip.http,#2,"ne","200")=2` (récupération : `last(...)=200`) | Haut |
| OreadeTrack : cluster degrade (moins de 2 noeuds en ligne) | `last(n1 nodes)<2 or last(n2 nodes)<2 or nodata(n1 nodes,60s)=1 or nodata(n2 nodes,60s)=1` | Moyen |
| OreadeTrack : split-brain suspecte | `(last(n1 vip.local)+last(n2 vip.local))>1 or (last(n1 nodes)=1 and last(n2 nodes)=1)` | Désastre |

Les notifications passent par le type de média « Oreade - fichier » (script `notify-file.sh`), qui écrit dans `/var/log/zabbix/alerts.log`. L'action « Oreade - astreinte » notifie à partir de la sévérité Avertissement, pour le groupe Oreade. Le tableau de bord s'appelle « Oreade - Exploitation ».

**Test de bout en bout (§3.4)** : `pcs resource disable oreade_web` à 03:16:32. Le PROBLEM arrive dans `alerts.log` à 03:16:48, soit 16 s plus tard. Après `enable` à 03:17:53, le RESOLVED arrive à 03:17:57. Voir `tp4-alerts.log` et les captures 05 à 07.

## Question 1 — Les deux situations que détecte le déclencheur « split-brain suspecté »

1. **La VIP est portée par les deux nœuds à la fois** : `cluster.vip.local` vaut 1 sur n1 **et** sur n2, donc la somme dépasse 1. Les deux nœuds répondent à l'ARP pour 192.168.56.100, et le client tombe sur l'un ou l'autre au hasard des caches ARP.
2. **Les deux nœuds sont vivants mais chacun ne voit que lui-même** : `cluster.nodes.online` vaut 1 sur n1 **et** sur n2. Les deux agents répondent à Zabbix, donc le réseau adm → nœuds fonctionne. Seul le lien entre les nœuds (Corosync) est coupé : c'est une partition. Avec `no-quorum-policy=ignore` et sans STONITH, chaque moitié se croit seule survivante et démarre les ressources. On voit donc souvent la situation 2 juste avant la situation 1.

Ce déclencheur ne se confond pas avec « cluster dégradé ». Quand un nœud est réellement arrêté, son agent ne répond plus et il ne renvoie pas 1. Quand Pacemaker est arrêté sur un nœud, ce nœud renvoie 0. Seule la partition donne 1 des deux côtés.

## Question 2 — `enabled` de l'agent et `enabled` de nginx

- **`zabbix-agent2` est `enabled`** sur n1 et n2 : systemd le démarre au boot sur **chaque** machine. C'est voulu, parce que l'agent observe le nœud et doit tourner partout, que le nœud soit actif ou passif, et même si le cluster est arrêté. Il n'est pas une ressource du cluster.
- **`nginx` est `disabled`** (rôle `web`, TP2/TP3) : systemd ne le démarre **pas** au boot, car c'est **Pacemaker** (ressource `oreade_nginx`) qui le démarre, sur un seul nœud, après la VIP. S'il était `enabled`, nginx démarrerait sur les deux nœuds au boot, hors du contrôle du cluster. Le cluster ne serait plus maître de l'état, et `pcs resource disable` ne garantirait plus l'arrêt.

En résumé, `enabled` signifie « systemd s'en charge au démarrage ». On le veut pour un service de chaque machine (l'agent), et surtout pas pour un service géré par le cluster (nginx).
