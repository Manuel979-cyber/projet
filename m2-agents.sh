#!/bin/bash
# Lot 2 - role monitoring : integration au depot, deux passages, zabbix_get, commit. Lance en root sur adm.
set -e
D=/home/oreade/oreade-infra
# collecter-rendu.sh et le play local sur adm utilisent sudo : oreade devient sudoer sur adm (lab)
echo 'oreade ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/oreade && chmod 440 /etc/sudoers.d/oreade && visudo -cf /etc/sudoers.d/oreade
# role depose depuis /tmp/monitoring.tgz
tar -xzf /tmp/monitoring.tgz -C $D/roles
grep -q 'supervision:' $D/inventory/hosts.yml || python3 - $D/inventory/hosts.yml <<'PY'
import sys
p=sys.argv[1]; t=open(p).read()
bloc="""    supervision:
      hosts:
        adm:
          ansible_connection: local
          monitoring_vip_probe: true
"""
t=t.replace("  vars:\n", bloc+"  vars:\n",1)
open(p,"w").write(t)
PY
grep -q 'name: monitoring' $D/site.yml || cat >> $D/site.yml <<'YML'

- name: Supervision Zabbix - agents des noeuds et sondes du service
  hosts: web:supervision
  gather_facts: false
  roles:
    - name: monitoring
YML
chown -R oreade:oreade $D
q(){ printf 'oreade@adm:~/oreade-infra$ %s\n' "$*"; runuser -u oreade -- bash -c "cd ~/oreade-infra; export ANSIBLE_NOCOLOR=1; $*" 2>&1 </dev/null; }
echo "===== PASSAGE 1"
q ansible-playbook site.yml | tail -6
echo "===== PASSAGE 2"
q ansible-playbook site.yml | tail -6
