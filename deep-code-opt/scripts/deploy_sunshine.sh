#!/bin/bash
# deploy_sunshine.sh (root): instala o campeao R5H3b em /usr/local/bin/sunshine-native de forma atomica (rename), com backup e rollback prontos.
# So roda apos o usuario aprovar. NAO mexe em sunshine.conf, units, prefs do Artemis. Reinicia o servico do usuario (reconecta o stream).
set -euo pipefail
W=/home/tcfialho/build-optimizations/sunshine; SRC=$W/bins/R5H3b/sunshine; DST=/usr/local/bin/sunshine-native; U=1000
[ "$(id -u)" = 0 ] || { echo "rode como root"; exit 1; }
[ "$(sha256sum $DST | cut -c1-64)" = "$(grep ' sunshine-native$' $W/backup-usr-local-sunshine/SHA256SUMS | cut -d' ' -f1)" ] || { echo "binario instalado difere do backup verificado"; exit 2; }
B=/var/backups/sunshine-native-stock-$(date +%Y%m%d-%H%M%S); mkdir -p $B; cp -a $DST $B/; echo $B > /var/backups/sunshine-native-latest.path
strip -s -o $DST.new $SRC; chmod 755 $DST.new; setcap cap_sys_admin,cap_sys_nice=p $DST.new; getcap $DST.new
mv -f $DST.new $DST                      # rename atomico (processo em execucao segue no inode antigo)
sudo -u tcfialho env XDG_RUNTIME_DIR=/run/user/$U systemctl --user reset-failed sunshine-after-login.service || true
sudo -u tcfialho env XDG_RUNTIME_DIR=/run/user/$U systemctl --user restart sunshine-after-login.service
sleep 15; echo "em execucao: $(readlink /proc/$(pgrep -x sunshine-native | head -1)/exe) sha=$(sha256sum $DST | cut -c1-16)"
echo "DEPLOY OK. Backup do original em $B. Rollback: sudo $W/rollback_sunshine.sh"
