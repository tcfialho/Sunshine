# Notas de campo (o que nao era obvio)

1. **bind-mount e processo em execucao:** `umount` falha com "alvo ocupado" se o servico ainda roda o binario montado; as cargas "instalado" mediram o candidato sem eu perceber. Ordem certa: parar o servico, matar o processo, `umount` em laco ate nao haver mais camadas, so entao montar/reiniciar. Sempre conferir o sha de `/proc/<pid>/exe`.
2. **`perf stat` em CPU hibrida:** sem `--no-scale` o valor de cada PMU (cpu_core/cpu_atom) e extrapolado pelo tempo rodando, inflando ciclos quando a thread migra. Usar `task-clock`.
3. **Locale pt_BR:** `perf stat -x,` separa decimais com virgula e quebra o CSV; rodar com `LC_ALL=C`.
4. **`StartLimitBurst=5` / 500 s** da unit do Sunshine: reinicios seguidos dao `start-limit-hit`; `reset-failed` antes de cada restart.
5. **Qt + icpx:** o Intel icpx so linkou o tray do Sunshine com `-fno-direct-access-external-data -fPIE -pie`.
6. **FFmpeg do build:** o CMake baixa um FFmpeg maior que o do usuario e o link falha (`dav1d_*`, `swr_*`); apontar `FFMPEG_PREPARED_BINARIES` para o `_deps/ffmpeg` enxuto do build atual.
7. **`codex exec` precisa de `stdin=DEVNULL`** quando chamado por script, senao fica esperando input.
8. **`pkill -f <padrao>` mata o proprio shell** se o padrao aparece na linha de comando; matar so por PID.
9. **Metrica de latencia que engana:** a duracao da rajada (1o->ultimo pacote) premia o lock bloqueante (-63%) quando ele na verdade perde o sub-frame; o portao precisa reprovar queda forte tambem.
10. **Regime do NVENC/GPU muda entre cargas** (rajada p50 1.35 ou 1.75 ms); sempre comparar com o campeao medido perto no tempo.
11. **Proxies de compressao de contexto** (tamp) trocam texto repetido por `<tamp-file-ref .../>`; nao e mensagem do usuario.
