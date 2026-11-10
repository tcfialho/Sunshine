#!/bin/bash
# rounds.sh: espera o compile-check terminar e roda as rodadas 1..4 (cada uma: build, medicao intercalada, decisao, confirmacao, registro no gate)
W=/home/tcfialho/build-optimizations/sunshine; cd $W
until grep -q COMPILE_ALL_DONE hyps/compile_all.log 2>/dev/null; do sleep 5; done
for n in 1 2 3 4; do
  used=$(awk '{s+=$2} END{print s+0}' budget.log 2>/dev/null); echo "orcamento de medicao usado: ${used}s de 1500s"
  [ "$used" -gt 1500 ] && { echo "ORCAMENTO ESGOTADO: parando antes da rodada $n"; break; }
  ./round.sh $n; python3 reg.py $n
done
echo ALL_ROUNDS_DONE
