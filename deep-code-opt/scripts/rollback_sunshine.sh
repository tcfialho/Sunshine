#!/bin/bash
# rollback_sunshine.sh (root): volta ao sunshine-native original (backup verificado por sha256) e reinicia o servico.
set -euo pipefail
W=/home/tcfialho/build-optimizations/sunshine; DST=/usr/local/bin/sunshine-native; U=1000
B=$(cat /var/backups/sunshine-native-latest.path 2>/dev/null || true); SRC=${B:+$B/sunshine-native}; [ -f "${SRC:-}" ] || SRC=$W/backup-usr-local-sunshine/sunshine-native
want=$(grep ' sunshine-native$' $W/backup-usr-local-sunshine/SHA256SUMS | cut -d' ' -f1); [ "$(sha256sum $SRC | cut -c1-64)" = "$want" ] || { echo "backup nao confere com o sha256 do original"; exit 2; }
cp -a $SRC $DST.rb; mv -f $DST.rb $DST; setcap cap_sys_admin,cap_sys_nice=p $DST
sudo -u tcfialho env XDG_RUNTIME_DIR=/run/user/$U systemctl --user reset-failed sunshine-after-login.service || true
sudo -u tcfialho env XDG_RUNTIME_DIR=/run/user/$U systemctl --user restart sunshine-after-login.service
sleep 10; echo "ROLLBACK OK sha=$(sha256sum $DST | cut -c1-16) (esperado ${want:0:16})"
