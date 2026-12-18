#!/usr/bin/env python3
"""Lots 3 et 4 - configuration Zabbix par l'API (rejouable).
Usage sur adm : python3 m3-zabbix-api.py   (mot de passe Admin lu dans la variable ZBX_PW)"""
import json, os, urllib.request

URL = "http://127.0.0.1:8080/api_jsonrpc.php"
TOKEN = None

def api(method, params):
    body = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json-rpc"})
    if TOKEN:
        req.add_header("Authorization", "Bearer " + TOKEN)
    r = json.load(urllib.request.urlopen(req))
    if "error" in r:
        raise SystemExit(f"{method}: {r['error']}")
    return r["result"]

TOKEN = api("user.login", {"username": "Admin", "password": os.environ["ZBX_PW"]})

# --- Groupe et hotes --------------------------------------------------------
g = api("hostgroup.get", {"filter": {"name": ["Oreade"]}})
gid = g[0]["groupid"] if g else api("hostgroup.create", {"name": "Oreade"})["groupids"][0]

def iface(ip):
    return [{"type": 1, "main": 1, "useip": 1, "ip": ip, "dns": "", "port": "10050"}]

hosts = {}
srv = api("host.get", {"filter": {"host": ["Zabbix server", "adm"]}, "selectHostGroups": "extend"})[0]
grp = [{"groupid": x["groupid"]} for x in srv["hostgroups"] if x["groupid"] != gid] + [{"groupid": gid}]
api("host.update", {"hostid": srv["hostid"], "host": "adm", "name": "adm", "groups": grp,
                    "macros": [{"macro": "{$OREADE.VERSION}", "value": "1.1",
                                "description": "Version contractuelle d'OreadeTrack (a mettre a jour avec group_vars/web.yml)"}]})
hosts["adm"] = srv["hostid"]
for name, ip in (("n1", "192.168.56.11"), ("n2", "192.168.56.12")):
    h = api("host.get", {"filter": {"host": [name]}})
    hosts[name] = h[0]["hostid"] if h else api("host.create", {
        "host": name, "groups": [{"groupid": gid}], "interfaces": iface(ip),
        "description": "Noeud du cluster oreade-ha (Pacemaker/Corosync)"})["hostids"][0]

# --- Items -----------------------------------------------------------------
def item(host, key, name, vtype, delay, units=""):
    hid = hosts[host]
    ex = api("item.get", {"hostids": hid, "filter": {"key_": key}})
    if ex:
        return ex[0]["itemid"]
    itf = api("hostinterface.get", {"hostids": hid, "filter": {"type": 1}})[0]["interfaceid"]
    return api("item.create", {"hostid": hid, "interfaceid": itf, "name": name, "key_": key, "type": 0,
                               "value_type": vtype, "delay": delay, "units": units,
                               "tags": [{"tag": "service", "value": "oreadetrack"}]})["itemids"][0]

I = {}
I["vip_http"] = item("adm", "oreade.vip.http", "VIP - code HTTP de /health (vu de adm)", 3, "10s")
I["vip_page"] = item("adm", "oreade.vip.page", "VIP - code HTTP de la page d'accueil (vu de adm)", 3, "10s")
I["vip_ver"] = item("adm", "oreade.vip.version", "VIP - version servie (X-App-Version)", 1, "30s")
for n in ("n1", "n2"):
    I[n + "_nodes"] = item(n, "cluster.nodes.online", f"Cluster - noeuds Online vus par {n}", 3, "15s")
    I[n + "_vip"] = item(n, "cluster.vip.local", f"Cluster - {n} porte la VIP", 3, "15s")
    I[n + "_ping"] = item(n, "agent.ping", f"Agent Zabbix joignable sur {n}", 3, "30s")

# --- Declencheurs ------------------------------------------------------------
def trigger(desc, expr, prio, comment, rexpr=None):
    ex = api("trigger.get", {"filter": {"description": desc}})
    p = {"description": desc, "expression": expr, "priority": prio, "comments": comment,
         "manual_close": 1, "tags": [{"tag": "service", "value": "oreadetrack"}]}
    if rexpr:
        p.update({"recovery_mode": 1, "recovery_expression": rexpr})
    if ex:
        p["triggerid"] = ex[0]["triggerid"]
        api("trigger.update", p)
        return ex[0]["triggerid"]
    return api("trigger.create", p)["triggerids"][0]

T = {}
T["vip"] = trigger(
    "OreadeTrack : VIP indisponible",
    'count(/adm/oreade.vip.http,#2,"ne","200")=2',
    4, "Deux controles de suite (20 s) sans 200 sur http://192.168.56.100/health depuis adm : le client ne peut plus utiliser le service.",
    "last(/adm/oreade.vip.http)=200")
T["degrade"] = trigger(
    "OreadeTrack : cluster degrade (moins de 2 noeuds en ligne)",
    "last(/n1/cluster.nodes.online)<2 or last(/n2/cluster.nodes.online)<2"
    " or nodata(/n1/cluster.nodes.online,60s)=1 or nodata(/n2/cluster.nodes.online,60s)=1",
    3, "Le service peut encore repondre, mais il n'y a plus de redondance : la prochaine panne coupe le client.")
T["split"] = trigger(
    "OreadeTrack : split-brain suspecte",
    "(last(/n1/cluster.vip.local)+last(/n2/cluster.vip.local))>1"
    " or (last(/n1/cluster.nodes.online)=1 and last(/n2/cluster.nodes.online)=1)",
    5, "Situation 1 : la VIP est portee par les deux noeuds. Situation 2 : les deux noeuds repondent mais chacun ne voit que lui-meme (partition).")
# Ajout apres ORE-2041 : la page d'accueil, pas seulement /health
T["page"] = trigger(
    "OreadeTrack : page d'accueil en erreur",
    'count(/adm/oreade.vip.page,#2,"ne","200")=2',
    4, "La VIP repond (/health OK) mais la page d'accueil ne renvoie pas 200 (ORE-2041 : 403, fichier illisible). Depend de 'VIP indisponible'.",
    "last(/adm/oreade.vip.page)=200")
api("trigger.update", {"triggerid": T["page"], "dependencies": [{"triggerid": T["vip"]}]})
# Ajout apres ORE-2043 : erreurs intermittentes (une requete sur deux) - pas de clignotement
T["intermittent"] = trigger(
    "OreadeTrack : erreurs intermittentes sur la page d'accueil",
    'count(/adm/oreade.vip.page,3m,"ne","200")>=3',
    3, "Au moins 3 echecs sur 3 minutes (18 releves) : le service marche par intermittence (ORE-2043). Ne se resout qu'apres 3 minutes sans aucun echec.",
    'count(/adm/oreade.vip.page,3m,"ne","200")=0')
# Lot 4 - controle concu : bonne version servie
T["version"] = trigger(
    "OreadeTrack : version servie differente de {$OREADE.VERSION}",
    'count(/adm/oreade.vip.version,#3,"ne","{$OREADE.VERSION}")=3',
    3, "La VIP repond mais ne sert pas la version contractuelle (3 controles de suite, 90 s). Depend de 'VIP indisponible'.",
    'last(/adm/oreade.vip.version)="{$OREADE.VERSION}"')
api("trigger.update", {"triggerid": T["version"], "dependencies": [{"triggerid": T["vip"]}]})

# --- Notification par fichier --------------------------------------------------
mt = api("mediatype.get", {"filter": {"name": ["Oreade - fichier"]}})
mtp = {"name": "Oreade - fichier", "type": 1, "status": 0, "exec_path": "notify-file.sh",
       "parameters": [{"sortorder": 0, "value": "{ALERT.SENDTO}"}, {"sortorder": 1, "value": "{ALERT.SUBJECT}"},
                      {"sortorder": 2, "value": "{ALERT.MESSAGE}"}],
       "message_templates": [
           {"eventsource": 0, "recovery": 0, "subject": "PROBLEM: {EVENT.NAME}",
            "message": "Severite {EVENT.SEVERITY} - hote(s) {HOST.NAME} - debut {EVENT.DATE} {EVENT.TIME} - valeur {ITEM.LASTVALUE} - evenement {EVENT.ID}"},
           {"eventsource": 0, "recovery": 1, "subject": "RESOLVED: {EVENT.NAME}",
            "message": "Resolu {EVENT.RECOVERY.DATE} {EVENT.RECOVERY.TIME} apres {EVENT.DURATION} - hote(s) {HOST.NAME} - evenement {EVENT.ID}"}]}
if mt:
    mtp["mediatypeid"] = mt[0]["mediatypeid"]; api("mediatype.update", mtp); mtid = mt[0]["mediatypeid"]
else:
    mtid = api("mediatype.create", mtp)["mediatypeids"][0]
api("user.update", {"userid": "1", "medias": [{"mediatypeid": mtid, "sendto": "astreinte-oreade",
                                                "active": 0, "severity": 63, "period": "1-7,00:00-24:00"}]})
ac = api("action.get", {"filter": {"name": ["Oreade - astreinte"]}})
acp = {"name": "Oreade - astreinte", "eventsource": 0, "status": 0, "esc_period": "1h",
       "filter": {"evaltype": 0, "conditions": [{"conditiontype": 0, "operator": 0, "value": gid},
                                                  {"conditiontype": 4, "operator": 5, "value": "2"}]},
       "operations": [{"operationtype": 0, "opmessage": {"default_msg": 1, "mediatypeid": mtid},
                       "opmessage_usr": [{"userid": "1"}]}],
       "recovery_operations": [{"operationtype": 11, "opmessage": {"default_msg": 1}}]}
if ac:
    acp["actionid"] = ac[0]["actionid"]; del acp["eventsource"]; api("action.update", acp)
else:
    api("action.create", acp)

# --- Tableau de bord -------------------------------------------------------------
def w_item(iid, name, x, y, w=12, h=3):
    return {"type": "item", "name": name, "x": x, "y": y, "width": w, "height": h,
            "fields": [{"type": 4, "name": "itemid.0", "value": iid}]}
widgets = [
    {"type": "problems", "name": "Problemes OreadeTrack", "x": 0, "y": 6, "width": 72, "height": 5,
     "fields": [{"type": 2, "name": "groupids.0", "value": gid}]},
    w_item(I["vip_http"], "VIP /health (code HTTP)", 0, 0),
    w_item(I["vip_ver"], "Version servie", 12, 0),
    w_item(I["n1_nodes"], "Noeuds Online (vu par n1)", 24, 0),
    w_item(I["n2_nodes"], "Noeuds Online (vu par n2)", 36, 0),
    w_item(I["n1_vip"], "n1 porte la VIP", 48, 0),
    w_item(I["n2_vip"], "n2 porte la VIP", 60, 0),
    {"type": "graph", "name": "Code HTTP de la VIP", "x": 0, "y": 3, "width": 72, "height": 3,
     "fields": [{"type": 0, "name": "source_type", "value": 1}, {"type": 4, "name": "itemid.0", "value": I["vip_http"]}]},
]
db = api("dashboard.get", {"filter": {"name": ["Oreade - Exploitation"]}})
dbp = {"name": "Oreade - Exploitation", "display_period": 30, "auto_start": 1,
       "pages": [{"name": "Service", "widgets": widgets}]}
if db:
    dbp["dashboardid"] = db[0]["dashboardid"]; api("dashboard.update", dbp)
else:
    api("dashboard.create", dbp)

print(json.dumps({"hotes": hosts, "items": I, "declencheurs": T, "mediatype": mtid}, indent=1))
