# deep-code-opt: Sunshine, laco de espera do NVENC

Campanha de otimizacao da thread `session::video` do Sunshine (stream real 1080p120 HEVC, 4 fatias sub-frame, captura KMS, RTX 4050, Fire Stick via Wi-Fi). Metodo, harness, 25 hipoteses medidas e licoes de campo.

## Resultado (campeao `R5H3b` x binario original instalado, GCC -Ofast + BOLT)

| Metrica | Original | Final |
|---|--:|--:|
| CPU da thread de video (ms/frame) | 3.93 | **0.97** (-75%) |
| fps | 120.9 | 121.3 |
| Latencia submissao -> 1o pacote p50 / p99 (ms) | 1.97 / 6.7-6.9 | 1.97-1.99 / 6.3-6.7 |
| sched_yield/s | ~1.97 M | ~0.16 M |

Compilacao medida: Clang 23 + flags da skill empata com o original (-0.4%); Clang x Intel icpx empata (-0.03%).

## O que mudou no codigo
`src/nvenc/nvenc_base.cpp`, `nvenc_base::encode_frame_in_blocks`: o laco fazia `nvEncLockBitstream(doNotWait=1)` + `std::this_thread::yield()` (46% da thread, ~2 M syscalls/s). Agora preve o tempo da proxima fatia (EWMA por indice de fatia), dorme (`clock_nanosleep` 10 us, `PR_SET_TIMERSLACK=1`) ate 90% do previsto e entao faz spin curto; se passar de 2x o previsto ou de 1 ms, volta ao yield (IDR, 4K, travamento).
Hipotese que NAO serve: lock bloqueante (-92% CPU) entrega as 4 fatias juntas no fim do frame e perde o sub-frame.

## Mapa
| Caminho | O que e |
|---|---|
| `docs/METHODOLOGY.md` | metrica, portoes de nao-regressao, regra de decisao, teto de 60 s por teste |
| `docs/FIELD_NOTES.md` | armadilhas nao obvias (bind-mount, setcap, perf --no-scale, locale, hooks, Codex sem stdin...) |
| `bench/` | `sun_measure.py` (hipoteses) e `sun_valid.py` (validacao com uprobe), resultados brutos em `bench/results/` |
| `hyps/` | as 25 hipoteses como patches (`R<rodada>H<n>.patch`), geradores e metadados; `R5H3b.patch` e o endurecimento do Judge |
| `scripts/` | `guard.sh` (snapshot/restore/verify do sistema), `ab_load.sh`, `round.sh`, `decide.py`, `audit_gate.py` (auditoria Codex a prova de alucinacao), builds Clang e icpx, deploy e rollback |
| `reports/` | relatorio da Fase 6 (25 hipoteses), parecer do Judge, shootout, flags |

Os scripts tem caminhos absolutos (`/home/tcfialho/build-optimizations/sunshine`); ajuste a variavel `W` no topo.

## Limites
Uma carga isolada do campeao teve fps 95-96 (nao reproduzida em 5 outras). Nao cobertos: soak de 10 min e IDR forcado (regra: nenhum teste > 60 s). Latencia fim a fim no cliente nao foi lida (nao altera prefs do usuario).
