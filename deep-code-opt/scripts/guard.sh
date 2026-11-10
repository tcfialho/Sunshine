#!/bin/bash
# guard.sh snapshot|verify|restore|arm <s>|disarm  — garante que o sistema volta EXATAMENTE como estava.
# Regra: candidatos rodam por bind-mount (nada no disco muda); este script desfaz o mount, para o que iniciamos e confere sha256.
# arm = dead-man switch (timer root): se a sessao de teste morrer, o restore roda sozinho.
G=/home/tcfialho/build-optimizations/sunshine/guard; mkdir -p $G; S=$G/snapshot.txt
BIN=/usr/local/bin/sunshine-native; U=1000; UENV="XDG_RUNTIME_DIR=/run/user/$U"
FILES=(/usr/local/bin/sunshine-native /usr/local/bin/sunshine-prelogin-start /home/tcfialho/.config/sunshine/sunshine.conf /home/tcfialho/.config/sunshine/apps.json
  /home/tcfialho/.config/sunshine/sunshine_state.json /home/tcfialho/.config/systemd/user/sunshine-after-login.service
  /home/tcfialho/.config/systemd/user/sunshine-after-login.service.d/native.conf /home/tcfialho/.config/systemd/user/sunshine-after-login.service.d/virtual-display.conf
  /home/tcfialho/.local/bin/sunshine-display-normal /home/tcfialho/.local/bin/sunshine-display-stream /home/tcfialho/.local/bin/sunshine-session-start
  /home/tcfialho/.local/bin/tuned /home/tcfialho/.local/bin/bench /home/tcfialho/.config/river/init)
state() {
  for f in "${FILES[@]}"; do [ -e "$f" ] && echo "file $(sha256sum < "$f" | cut -c1-64) $f" || echo "file MISSING $f"; done
  echo "cap $(getcap $BIN 2>/dev/null)"
  echo "bindmount $(findmnt -n $BIN >/dev/null 2>&1 && echo SIM || echo nao)"
  echo "sunshine_unit $(runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin $UENV systemctl --user is-active sunshine-after-login.service 2>&1)"
  echo "sunshine_exe $(readlink /proc/$(pgrep -x sunshine-native | head -1)/exe 2>/dev/null)"
  echo "prelogin $(systemctl is-active sunshine-prelogin.service 2>&1)"
  echo "streaming $(timeout 8 runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin tuned is-streaming >/dev/null 2>&1 && echo SIM || echo nao)"
  echo "artemis_prefs $(timeout 10 runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin tuned dump 2>/dev/null | sha256sum | cut -c1-64)"
  echo "outputs $(runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin $UENV WAYLAND_DISPLAY=$(ls /run/user/$U | grep -m1 '^wayland-[0-9]*$') wlr-randr 2>/dev/null | grep -E '^[A-Za-z]|Enabled|current' | tr '\n' ' ' | sha256sum | cut -c1-64)"
}
case "$1" in
snapshot) state > $S; echo "snapshot gravado: $S"; cat $S | cut -c1-110;;
verify)   state > $G/now.txt; if diff <(grep -v '^streaming' $S) <(grep -v '^streaming' $G/now.txt) >/dev/null; then echo "VERIFY_OK: sistema identico ao snapshot"; else echo "VERIFY_DIFF:"; diff $S $G/now.txt; exit 1; fi;;
restore)
  echo "== restore $(date +%T)"
  pgrep -f "sunshine-candidate" >/dev/null && pkill -f sunshine-candidate
  if findmnt -n $BIN >/dev/null 2>&1; then runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin $UENV systemctl --user stop sunshine-after-login.service; sleep 3; pkill -x sunshine-native; sleep 1; umount $BIN && echo "bind-mount desfeito" || umount -l $BIN; fi
  runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin bench-load stop >/dev/null 2>&1
  was_stream=$(grep '^streaming' $S | awk '{print $2}')
  [ "$was_stream" = nao ] && runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin tuned stop >/dev/null 2>&1
  want=$(grep '^sunshine_unit' $S | awk '{print $2}')
  if [ "$want" = active ]; then runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin $UENV systemctl --user reset-failed sunshine-after-login.service; runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin $UENV systemctl --user restart sunshine-after-login.service; sleep 8
  else runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin $UENV systemctl --user stop sunshine-after-login.service; fi
  [ "$was_stream" = SIM ] && runuser -u tcfialho -- env HOME=/home/tcfialho PATH=/home/tcfialho/.local/bin:/usr/local/bin:/usr/bin:/bin tuned stream >/dev/null 2>&1
  sleep 3; $0 verify;;
arm)   systemctl stop sunshine-guard.timer 2>/dev/null; systemd-run --unit=sunshine-guard --on-active=${2:-900} /bin/bash $0 restore >/dev/null && echo "dead-man switch armado: restore em ${2:-900}s";;
disarm) systemctl stop sunshine-guard.timer sunshine-guard.service 2>/dev/null; echo "dead-man switch desarmado";;
*) echo "uso: guard.sh snapshot|verify|restore|arm <s>|disarm"; exit 2;;
esac
