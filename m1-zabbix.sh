#!/bin/bash
# Lot 1 - Serveur Zabbix 7.0 sur adm (Debian 12). Usage : bash -s <mdp_base> <mdp_admin>
set -e
DBPW=$1; ADMPW=$2
export DEBIAN_FRONTEND=noninteractive
echo "== Depot Zabbix 7.0"
cd /tmp
wget -q https://repo.zabbix.com/zabbix/7.0/debian/pool/main/z/zabbix-release/zabbix-release_latest_7.0+debian12_all.deb
dpkg -i zabbix-release_latest_7.0+debian12_all.deb
apt-get -q update
echo "== Paquets"
apt-get -y -q install mariadb-server zabbix-server-mysql zabbix-frontend-php php8.2-mysql \
  zabbix-nginx-conf zabbix-sql-scripts zabbix-agent2 zabbix-get >/tmp/apt-zabbix.log
tail -2 /tmp/apt-zabbix.log
echo "== Base MariaDB"
mysql -uroot <<SQL
CREATE DATABASE IF NOT EXISTS zabbix CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE USER IF NOT EXISTS 'zabbix'@'localhost' IDENTIFIED BY '$DBPW';
GRANT ALL PRIVILEGES ON zabbix.* TO 'zabbix'@'localhost';
SET GLOBAL log_bin_trust_function_creators = 1;
SQL
if [ "$(mysql -uroot -N -e 'select count(*) from information_schema.tables where table_schema="zabbix"')" -eq 0 ]; then
  zcat /usr/share/zabbix-sql-scripts/mysql/server.sql.gz | mysql --default-character-set=utf8mb4 -uzabbix -p"$DBPW" zabbix
fi
mysql -uroot -e 'SET GLOBAL log_bin_trust_function_creators = 0;'
echo "== Configuration serveur et frontend"
sed -i "s/^# DBPassword=.*/DBPassword=$DBPW/" /etc/zabbix/zabbix_server.conf
grep -q '^DBPassword=' /etc/zabbix/zabbix_server.conf || echo "DBPassword=$DBPW" >> /etc/zabbix/zabbix_server.conf
# Le port 8080 etait occupe par le repartiteur oreade-lb du TP1 (bonus), plus utilise : on le libere
rm -f /etc/nginx/sites-enabled/oreade-lb
sed -i -E 's/^#?\s*listen\s+8080;/        listen          8080;/; s/^#?\s*server_name\s+example.com;/        server_name     adm;/' /etc/zabbix/nginx.conf
grep -q 'php_value\[date.timezone\]' /etc/zabbix/php-fpm.conf && sed -i 's|^;*\s*php_value\[date.timezone\].*|php_value[date.timezone] = Europe/Paris|' /etc/zabbix/php-fpm.conf
cat > /etc/zabbix/web/zabbix.conf.php <<PHP
<?php
\$DB['TYPE']     = 'MYSQL';
\$DB['SERVER']   = 'localhost';
\$DB['PORT']     = '0';
\$DB['DATABASE'] = 'zabbix';
\$DB['USER']     = 'zabbix';
\$DB['PASSWORD'] = '$DBPW';
\$DB['SCHEMA']   = '';
\$DB['ENCRYPTION'] = false;
\$DB['KEY_FILE'] = '';
\$DB['CERT_FILE'] = '';
\$DB['CA_FILE'] = '';
\$DB['VERIFY_HOST'] = false;
\$DB['CIPHER_LIST'] = '';
\$DB['VAULT'] = '';
\$DB['VAULT_URL'] = '';
\$DB['VAULT_PREFIX'] = '';
\$DB['VAULT_DB_PATH'] = '';
\$DB['VAULT_TOKEN'] = '';
\$DB['VAULT_CERT_FILE'] = '';
\$DB['VAULT_KEY_FILE'] = '';
\$DB['DOUBLE_IEEE754'] = true;
\$ZBX_SERVER_NAME = 'Oreade - supervision';
\$IMAGE_FORMAT_DEFAULT = IMAGE_FORMAT_PNG;
PHP
chown www-data:www-data /etc/zabbix/web/zabbix.conf.php; chmod 640 /etc/zabbix/web/zabbix.conf.php
nginx -t
systemctl restart zabbix-server zabbix-agent2 nginx php8.2-fpm
systemctl enable zabbix-server zabbix-agent2 nginx php8.2-fpm mariadb 2>/dev/null
sleep 8
echo "== Mot de passe Admin (API)"
api() { curl -s -H 'Content-Type: application/json-rpc' -d "$1" http://127.0.0.1:8080/api_jsonrpc.php; }
TOK=$(api '{"jsonrpc":"2.0","method":"user.login","params":{"username":"Admin","password":"zabbix"},"id":1}' | sed -n 's/.*"result":"\([^"]*\)".*/\1/p')
if [ -n "$TOK" ]; then
  api '{"jsonrpc":"2.0","method":"user.update","params":{"userid":"1","current_passwd":"zabbix","passwd":"'"$ADMPW"'"},"auth":"'"$TOK"'","id":2}'; echo
else
  echo "Admin/zabbix refuse : mot de passe deja change"
fi
api '{"jsonrpc":"2.0","method":"user.login","params":{"username":"Admin","password":"zabbix"},"id":3}' | grep -q error && echo "Ancien mot de passe Admin refuse : OK"
api '{"jsonrpc":"2.0","method":"apiinfo.version","params":{},"id":4}'; echo
