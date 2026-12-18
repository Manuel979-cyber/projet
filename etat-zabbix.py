#!/usr/bin/env python3
"""Affiche les dernieres valeurs Oreade et les problemes actifs (API Zabbix). ZBX_PW dans l'environnement."""
import json, os, time, urllib.request
URL = "http://127.0.0.1:8080/api_jsonrpc.php"; TOKEN = None
def api(m, p):
    req = urllib.request.Request(URL, json.dumps({"jsonrpc": "2.0", "method": m, "params": p, "id": 1}).encode(),
                                 {"Content-Type": "application/json-rpc"})
    if TOKEN: req.add_header("Authorization", "Bearer " + TOKEN)
    r = json.load(urllib.request.urlopen(req))
    if "error" in r: raise SystemExit(r["error"])
    return r["result"]
TOKEN = api("user.login", {"username": "Admin", "password": os.environ["ZBX_PW"]})
print("== Dernieres valeurs (" + time.strftime("%T") + ")")
for it in api("item.get", {"tags": [{"tag": "service", "value": "oreadetrack"}], "selectHosts": ["host"],
                           "output": ["key_", "lastvalue", "lastclock", "state", "error"], "sortfield": "itemid"}):
    t = time.strftime("%T", time.localtime(int(it["lastclock"]))) if it["lastclock"] != "0" else "--"
    print(f'  {it["hosts"][0]["host"]:4} {it["key_"]:22} = {it["lastvalue"]!s:5} a {t} {it["error"]}')
print("== Disponibilite agents")
for h in api("host.get", {"output": ["host"], "selectInterfaces": ["available", "error"]}):
    print(f'  {h["host"]:4} available={h["interfaces"][0]["available"]} {h["interfaces"][0]["error"]}')
print("== Problemes actifs")
for p in api("problem.get", {"output": ["name", "severity", "clock", "r_eventid"], "recent": False}):
    print(f'  [{p["severity"]}] {time.strftime("%T", time.localtime(int(p["clock"])))} {p["name"]}')
