#!/bin/bash
# round.sh <N>  — Rodada N (hipoteses R<N>H1..H5): compila cada patch (isolado contra o campeao), mede com o campeao intercalado
# (C0 H1 H2 C1 H3 H4 C2 H5 C3), decide, confirma as aceitas (C H C) e registra no gate. Sistema restaurado e verificado ao fim.
W=/home/tcfialho/build-optimizations/sunshine; N=$1; cd $W
python3 $W/audit_gate.py check || { echo "AUDIT_GATE_FAIL: auditoria do Codex ausente/invalida; rodada nao inicia"; exit 1; }
CH=$W/bins/champ/sunshine; [ -x $CH ] || { mkdir -p bins/champ; cp bins/base/sunshine $CH; }
LOG=$W/state_round$N.log; exec > >(tee -a $LOG) 2>&1
echo "== $(date +%T) rodada $N; campeao sha=$(sha256sum $CH | cut -c1-16)"
sudo $W/guard.sh snapshot >/dev/null
IDS=(R${N}H1 R${N}H2 R${N}H3 R${N}H4 R${N}H5); OK=()
for i in "${IDS[@]}"; do
  ( cd work && git checkout -q -- . && git apply $W/hyps/$i.patch ) || { echo "$i APPLY_FAIL"; continue; }
  if $W/build.sh $i > $W/logs/$i.build.out 2>&1; then OK+=($i); echo "$i build ok sha=$(sha256sum bins/$i/sunshine | cut -c1-16)"; else echo "$i BUILD_FALHOU"; tail -3 $W/logs/$i.build.out; fi
  ( cd work && git checkout -q -- . )
done
load() { # nome binario
  ./ab_load.sh "$1" "$2" | tail -1 | cut -c1-90; [ -f bench/results/$1.json ] && sudo chown tcfialho: bench/results/$1.json
}
order=(C0); for i in "${OK[@]}"; do order+=($i); done; order+=(C1)   # auditoria Codex: so 2 cargas de campeao por rodada
echo "ordem: ${order[*]}"
for k in "${order[@]}"; do
  if [[ $k == C* ]]; then load r${N}_$k $CH; else load r${N}_$k bins/$k/sunshine; fi
done
python3 $W/decide.py $N "${OK[*]}" "${order[*]}"
ACC=$(python3 -c "import json;d=json.load(open('$W/bench/results/decision_r$N.json'));print(' '.join(i for i,v in d['hyps'].items() if v['decision']=='ACEITA?'))")
for i in $ACC; do echo "confirmando $i"; load r${N}_${i}_c1 bins/$i/sunshine; load r${N}_${i}_cc $CH; done   # 2 cargas de confirmacao (auditoria Codex)
python3 $W/decide.py $N "${OK[*]}" "${order[*]}" confirm
sudo $W/guard.sh restore | tail -2; sudo $W/guard.sh disarm >/dev/null
echo ROUND${N}_DONE
