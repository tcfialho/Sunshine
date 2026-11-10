#!/bin/bash
# ab_load.sh NOME [CANDIDATO]  — UMA carga de medicao do Sunshine, sem tocar em nenhuma config nem instalar nada.
#   CANDIDATO (opcional): binario fora do sistema; entra por bind-mount temporario sobre /usr/local/bin/sunshine-native
#   (setcap so na copia do candidato). Sem CANDIDATO mede o binario instalado (As-Is) apos reiniciar o servico.
# Ao fim NAO restaura: use `sudo guard.sh restore` depois da bateria (o dead-man switch restaura sozinho em 20 min).
D=/home/tcfialho/build-optimizations/sunshine; BIN=/usr/local/bin/sunshine-native; NAME=$1; CAND=${2:-}
[ -n "$NAME" ] || { echo "uso: ab_load.sh NOME [CANDIDATO]"; exit 2; }
sudo $D/guard.sh arm 1200 >/dev/null
systemctl --user stop sunshine-after-login.service; sleep 3; pkill -x sunshine-native; sleep 1
while findmnt -n $BIN >/dev/null 2>&1; do sudo umount $BIN || { echo "FALHA umount"; exit 6; }; done
if [ -n "$CAND" ]; then
  [ -x "$CAND" ] || { echo "candidato nao executavel: $CAND"; exit 3; }
  sudo setcap cap_sys_admin,cap_sys_nice=p "$CAND" && sudo mount --bind "$CAND" $BIN || { echo "FALHA bind-mount"; sudo $D/guard.sh restore; exit 4; }
fi
echo "$(date +%T) reiniciando servico (exe=$([ -n "$CAND" ] && echo candidato || echo instalado))"
tuned stop >/dev/null 2>&1; bench-load stop >/dev/null 2>&1
systemctl --user reset-failed sunshine-after-login.service 2>/dev/null; systemctl --user restart sunshine-after-login.service
for i in $(seq 1 40); do ss -ltn 2>/dev/null | grep -q ':47989 ' && break; sleep 1; done
sleep 3
timeout 40 tuned stream >/dev/null 2>&1
for i in $(seq 1 20); do timeout 8 tuned is-streaming >/dev/null 2>&1 && break; sleep 1; done
timeout 8 tuned is-streaming >/dev/null 2>&1 || { echo "FALHA: stream nao subiu"; sudo $D/guard.sh restore; exit 5; }
EXPECT=$([ -n "$CAND" ] && sha256sum "$CAND" | cut -c1-16 || sha256sum $D/backup-usr-local-sunshine/sunshine-native | cut -c1-16)
GOT=$(sha256sum /proc/$(pgrep -x sunshine-native | head -1)/exe | cut -c1-16)
[ "$EXPECT" = "$GOT" ] || { echo "FALHA: binario em execucao $GOT != esperado $EXPECT"; sudo $D/guard.sh restore; exit 7; }
bench-load start >/dev/null 2>&1
sleep 12
sudo python3 $D/bench/sun_measure.py "$NAME" --windows 2 --secs 12 --warm 3 | tail -1 | cut -c1-400
echo "$NAME 30" >> $D/budget.log
