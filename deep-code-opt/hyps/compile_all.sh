#!/bin/bash
# compila cada patch isoladamente (so verifica que compila e linka), reverte sempre
W=/home/tcfialho/build-optimizations/sunshine; cd $W/work
for p in $W/hyps/R*.patch; do i=$(basename $p .patch)
  git checkout -q -- . ; git apply $p || { echo "$i APPLY_FAIL"; continue; }
  $W/build.sh chk_$i > /tmp/claude-1000/chk_$i.out 2>&1 && echo "$i COMPILA_OK" || { echo "$i COMPILA_FALHA"; grep -a "error:" $W/logs/chk_$i.log | head -3; }
  git checkout -q -- .
done
rm -rf $W/bins/chk_*; echo COMPILE_ALL_DONE
