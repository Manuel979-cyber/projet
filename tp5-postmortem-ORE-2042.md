# Post-mortem — ORE-2042 : split-brain du cluster oreade-ha

*BEKA KAMEWE Manuel — 18/12/2026 — format TP5 Mission 4, sans recherche de coupable*
*Sources : `~/chrono-incident.txt` (tenu en direct), `/var/log/zabbix/alerts.log`, `journalctl` de n1 et n2, `~/sonde-client.log`, preuves dans `/root/incident-ORE-2042/` sur les deux nœuds*

## 1. Résumé
Le 18/12/2026, à 10:26:14, une règle de pare-feu posée sur n2 a coupé le trafic Corosync entre les deux nœuds. Le trafic IP, lui, continuait de passer. En 7 secondes, chaque nœud s'est cru seul. n2 a démarré la VIP et nginx alors que n1 les portait déjà : **la VIP 192.168.56.100 a été servie par deux machines pendant 2 min 30 s**. Zabbix l'a détecté en 9 s (« split-brain suspecté », Désastre). Le service est revenu à un seul porteur à 10:28:47 et le cluster à 2 nœuds à 10:29:20, **sans redémarrer de VM** et sans coupure pour les clients.

## 2. Impact
| | |
|---|---|
| Durée | 10:26:21 → 10:28:47 avec VIP en double (2 min 26 s). Retour à la normale complet à 10:29:20. |
| Disponibilité | **aucune requête en échec** : la sonde client n'a relevé que des 200 de 10:26 à 10:30 |
| Cohérence | **touchée** : de 10:26:22 à 10:27:27, le client adm parlait à **n2** au lieu de n1, selon son cache ARP. Un dépôt dans `uploads/` aurait atterri sur un seul nœud. |
| Données | 0 fichier dans `uploads/` sur n1 et n2 au constat : **aucune divergence à fusionner**, mais par chance plutôt que par conception |
| Clients | tous, puisque chaque client est envoyé sur n1 ou n2 selon son cache ARP |

## 3. Chronologie (chaque ligne sourcée)
| Heure | Événement | Source |
|---|---|---|
| 10:26:14 | Pose de la règle `nftables` sur n2 : `udp dport 5405` vers et depuis 192.168.56.11 → `drop` | `chrono-incident.txt` l. 11 |
| 10:26:17 | n1 et n2 : `[TOTEM] A processor failed, forming new configuration: token timed out (3000ms), waiting 3600ms for consensus` | `journalctl -u corosync` n1 et n2 |
| 10:26:21 | n1 : `A new membership (1.85) was formed. Members left: 2`. n2 : `(2.85) … Members left: 1` | `journalctl -u corosync` n1 et n2 |
| 10:26:21 | n2 : `Node n1 state is now lost` ; `On loss of quorum: Ignore` ; `Actions: Start oreade_vip (n2)` ; `Result of start operation for oreade_vip on n2: ok` | `journalctl -u pacemaker` n2 |
| 10:26:22 | Le client adm est servi par **n2** (`noeud=n2`) | `sonde-client.log` |
| 10:26:22 | Alerte `PROBLEM: OreadeTrack : cluster degrade` (Moyen) | `alerts.log` |
| 10:26:23 | Alerte `PROBLEM: OreadeTrack : split-brain suspecte` (Désastre) | `alerts.log` |
| 10:26:24 | n2 : `Result of start operation for oreade_nginx on n2: ok` | `journalctl -u pacemaker` n2 |
| 10:27:25 | Constat : VIP sur n1 **et** n2 (`ip -4 -br addr`), deux MAC répondent à `arping`, `Total votes: 1` des deux côtés | `chrono-incident.txt` l. 12 ; `ORE-2042-diagnostic.txt` |
| 10:27:27 | Le client adm revient sur **n1** | `sonde-client.log` |
| 10:28:43 | Fiche écrite (étapes 1 à 6), preuves sauvegardées. `pcs node standby n2` lancé **sur n2** | `chrono-incident.txt` l. 13-14 |
| 10:28:44 | n2 : `Actions: Stop oreade_vip (n2) due to node availability` | `journalctl -u pacemaker` n2 |
| 10:28:47 | n2 : `Result of stop operation for oreade_nginx on n2: ok`, puis arrêt de la VIP. **Fin de la VIP en double.** | `journalctl -u pacemaker` n2 |
| 10:29:01 | Une seule MAC répond (`08:00:27:27:AE:43`, n1). Suppression de la table `inet panne_ore2042` sur n2 | `chrono-incident.txt` l. 15-16 |
| 10:29:04 | n1 : `link: Resetting MTU for link 0 because host 2 joined` ; `A new membership (1.89) was formed. Members joined: 2` | `journalctl -u corosync` n1 |
| 10:29:04 | Alerte `RESOLVED: OreadeTrack : split-brain suspecte` (après 2 min 41 s) | `alerts.log` |
| 10:29:07 | Alerte `RESOLVED: OreadeTrack : cluster degrade` (après 2 min 45 s) | `alerts.log` |
| 10:29:20 | `pcs node unstandby n2` → `Online: [ n1 n2 ]`, groupe sur n1 | `chrono-incident.txt` l. 17 |
| 10:30:48 | Vérifications finales : VIP sur n1 seul, `No failcounts`, `--check` changed=0 | `chrono-incident.txt` l. 18 |

## 4. Cause racine
- **Cause déclenchante** (ce qui a cassé ce jour-là) : une règle `nftables` sur n2 qui bloque UDP 5405, le port de Corosync, avec n1. Le lien knet passe `disconnected`, alors que le ping continue de passer.
- **Cause racine** (pourquoi une simple règle de pare-feu a pu produire deux maîtres) : le cluster est configuré pour **continuer à tout prix** quand il se partage, sans aucun moyen de départager les deux moitiés. Il y a trois éléments : `two_node: 1` (chaque nœud seul garde le quorum), `no-quorum-policy=ignore`, et surtout `stonith-enabled=false` (personne ne peut éteindre l'autre). Ce choix pédagogique du lab n'a jamais été compensé : pas de 3e vote, pas de fencing.

**Cinq pourquoi :**
1. *Pourquoi les clients ont-ils été servis par deux machines différentes ?* Parce que la VIP était active sur n1 **et** sur n2, et que chacune répondait à l'ARP.
2. *Pourquoi n2 a-t-il démarré la VIP alors que n1 la portait ?* Parce que n2 ne recevait plus rien de n1 et a conclu que n1 était mort (`Node n1 state is now lost`).
3. *Pourquoi n2 a-t-il eu le droit de démarrer les ressources seul ?* Parce qu'avec `two_node: 1`, un nœud seul reste « quorate », et que `no-quorum-policy=ignore` l'aurait laissé faire de toute façon (`On loss of quorum: Ignore`).
4. *Pourquoi rien n'a-t-il empêché les deux moitiés d'agir en même temps ?* Parce que `stonith-enabled=false` : aucun mécanisme de fencing ne garantit que le nœud perdu est vraiment arrêté avant que l'autre reprenne.
5. *Pourquoi le cluster est-il resté sans fencing ni arbitre ?* Parce que ces réglages, posés au TP2 pour simplifier le lab, n'ont jamais été réévalués avant de proposer le service à un client. Aucune revue d'exploitabilité ne listait « que se passe-t-il si le lien entre nœuds tombe ? ».

Facteur aggravant : un **ping qui passe** masque la panne. Un test réseau classique conclut que « le réseau va bien ».

## 5. Détection
- Le déclencheur `split-brain suspecte` a fonctionné : levé à **10:26:23**, 9 s après la cause. Ses deux conditions étaient vraies (VIP sur les deux nœuds, et chaque nœud ne voit que lui-même).
- **Sans lui, l'incident aurait été invisible** : la VIP répondait 200, la page aussi, la version était bonne. Seule la supervision **de la redondance** (pas seulement du service) l'a vu.
- À améliorer : l'alerte arrive en même temps que « cluster dégradé », ce qui fait deux messages pour un seul incident. Une dépendance (« dégradé » dépend de « split-brain ») réduirait le bruit.

## 6. Résolution
Ordre suivi, sans redémarrer de VM ni relancer de service « pour voir » :
1. Preuves sauvegardées sur les deux nœuds (`pcs status --full`, `ip addr`, `nft list ruleset`, journal).
2. **Un seul survivant, n1**, celui qui portait la VIP avant l'incident. `pcs node standby n2` lancé **sur n2**, puisque pendant la partition chaque moitié n'agit que sur elle-même. La VIP en double a disparu en 4 s.
3. Vérification côté client : une seule MAC à l'`arping`.
4. Suppression de la cause (la table nftables), règles sauvegardées dans `/root/nft-ORE-2042.txt`.
5. Corosync s'est reformé seul en 3 s (`Members joined: 2`), puis `pcs node unstandby n2`.

Le standby **avant** de rétablir le lien a évité que Pacemaker trouve, au moment de la fusion, le groupe actif deux fois. Dans ce cas, il aurait tout arrêté puis redémarré, ce qui aurait coupé le service.

## 7. Actions correctives
| # | Action | Type | Responsable | Échéance |
|---|---|---|---|---|
| 1 | **Ajouter un troisième vote** : `corosync-qdevice` sur n1/n2 et `corosync-qnetd` sur adm (bonus TP5). Une moitié isolée perd alors le quorum, puis passer à `no-quorum-policy=stop` | technique | équipe exploitation | avant la signature du contrat |
| 2 | **Activer un fencing** (`stonith-enabled=true`, agent `fence_virsh`/`fence_vbox` en lab, IPMI ou PDU en production) pour qu'un nœud perdu soit éteint avant la reprise | technique | équipe exploitation | avant la mise en production |
| 3 | **Gérer nftables par Ansible** sur les nœuds, avec UDP 5405 explicitement autorisé entre n1 et n2, et détection des règles ajoutées à la main (tâche déjà ajoutée au rôle `web` après ORE-2043) | technique | équipe exploitation | fait en partie (commit `46e7e4b`) |
| 4 | **Second lien Corosync** (knet `link1` sur une autre interface) : une seule règle ou une seule carte ne coupe plus le cluster | technique | équipe réseau | sprint suivant |
| 5 | **Revue de changement obligatoire** pour toute modification de pare-feu ou de réseau sur les nœuds du cluster : relecture à deux et test du lien Corosync (`corosync-cfgtool -s`) avant et après | **non technique** (procédure) | responsable technique | immédiat |
| 6 | **Exercice d'astreinte** tous les trimestres : simuler une partition et dérouler la fiche « split-brain » du runbook, chronométrée | **non technique** (formation) | responsable technique | premier exercice dans le mois |

## 8. Ce qui a bien marché / leçons
- **Bien marché :**
  - la supervision de la redondance a détecté en 9 s une panne invisible pour le client ;
  - la fiche du runbook a mené à la cause en moins de 2 min ;
  - la chronologie tenue en direct (`~/chrono`) a permis d'écrire ce post-mortem avec des sources ;
  - la résolution s'est faite sans coupure ni redémarrage.
- **Leçons :**
  - « Un ping qui passe ne prouve pas que le cluster se parle. »
  - « Un cluster à deux nœuds sans fencing ni arbitre n'est pas haute disponibilité, c'est un pari. »
  - L'absence de perte de données était **de la chance** : aucun dépôt pendant les 2 min 26 s.
