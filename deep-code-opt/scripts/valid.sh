#!/bin/bash
# valid.sh: validacao enxuta pos-Judge, cada teste <= 60 s de medicao (regra dura): base vs campeao endurecido (latencia submit->1o pacote por uprobe),
# e o campeao sob carga de CPU em todos os nucleos.
W=/home/tcfialho/build-optimizations/sunshine; cd $W; LOG=$W/state_valid.log; exec > >(tee -a $LOG) 2>&1
B0=$W/bins/base/sunshine; B2=$W/bins/R5H3b/sunshine
sudo ./guard.sh snapshot >/dev/null
L="--windows 3 --secs 12 --warm 3 --lat"
./vload.sh v_base $B0 $L; ./vload.sh v_r5h3b $B2 $L; ./vload.sh v_stress_r5h3b $B2 $L --stress
for f in v_base v_r5h3b v_stress_r5h3b; do sudo chown tcfialho: bench/results/$f.json 2>/dev/null; done
sudo ./guard.sh restore | tail -2; sudo ./guard.sh disarm >/dev/null; echo VALID_DONE
