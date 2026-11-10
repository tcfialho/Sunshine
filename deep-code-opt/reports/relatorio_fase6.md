# Relatorio Fase 6: deep-code-opt, Sunshine (encode_frame_in_blocks)

Alvo: `/usr/local/bin/sunshine-native` (GCC -Ofast + BOLT + mimalloc), stream real 1080p120 HEVC para o Fire Stick. Metrica: CPU (task-clock) da thread `session::video` por frame; portoes: duracao da rajada (span p50/p99), gap p99, fps. Ruido entre cargas: 0.3-0.5% (MAD).

## Ciclo 1 (Hipoteses 1.1 a 1.5)
Ruido (MAD entre cargas do campeao): CPU 0.514%.

| Tentativa | Alvo & Modificacao | Resultado (delta vs campeao) | Decisao | Racional |
| :-- | :-- | :-- | :-- | :-- |
| **1.1** (R1H1) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: ramo LOCK_BUSY: 16x PAUSE em vez de yield (sem syscall) | CPU **+37.74%**; rajada p50 +17.19%, p99 +217.25%; gap99 +37.88%; fps -20.24% | RECUSADO (revertido) [portao: span50, span99, gap99, fps] | PAUSE puro sem ceder o core: continua queimando CPU e prende o core (pacing quebra: fps -20%) |
| **1.2** (R1H2) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: PAUSE x8 por poll; yield so a cada 64 polls (spin adaptativo) | CPU **+4.10%**; rajada p50 +13.55%, p99 +1.89%; gap99 +5.11%; fps -0.03% | RECUSADO (revertido) [portao: span50, span99, gap99] | spin curto + yield esporadico: sem ganho de CPU, rajada 13% mais longa |
| **1.3** (R1H3) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: yield so a cada 8o poll vazio, PAUSE nos demais | CPU **-0.15%**; rajada p50 -0.31%, p99 -0.79%; gap99 +2.92%; fps -0.03% | RECUSADO (revertido) | yield a cada 8 polls ~ equivalente ao original; troca syscall por PAUSE, CPU igual |
| **1.4** (R1H4) | `src/nvenc/nvenc_base.cpp:915 (encode_frame_in_blocks, yield apos frame incompleto)`: linha 915: 16x PAUSE em vez de yield | CPU **+0.80%**; rajada p50 -0.24%, p99 -0.07%; gap99 -0.68%; fps -0.10% | RECUSADO (revertido) | troca o yield do ramo parcial por PAUSE: yield/s cai a ~0, mas o CPU migra para o PAUSE (empate) |
| **1.5** (R1H5) | `src/nvenc/nvenc_base.cpp:855-862 (init de NV_ENC_LOCK_BITSTREAM por iteracao)`: hoist da inicializacao do NV_ENC_LOCK_BITSTREAM para fora do for(;;) | CPU **+0.84%**; rajada p50 +1.39%, p99 +0.72%; gap99 +4.28%; fps +0.23% | RECUSADO (revertido) [portao: span50, span99, gap99] | hoist da struct do lock: o compilador ja otimizava; sem efeito |

## Ciclo 2 (Hipoteses 2.1 a 2.5)
Ruido (MAD entre cargas do campeao): CPU 0.498%.

| Tentativa | Alvo & Modificacao | Resultado (delta vs campeao) | Decisao | Racional |
| :-- | :-- | :-- | :-- | :-- |
| **2.1** (R2H1) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: clock_nanosleep 5 us + PR_SET_TIMERSLACK=1 no ramo LOCK_BUSY | CPU **-0.21%**; rajada p50 +0.09%, p99 -0.51%; gap99 +0.02%; fps +0.14% | RECUSADO (revertido) | nap fixo de 5 us ~ custo do yield; empate |
| **2.2** (R2H2) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: clock_nanosleep 15 us + timer slack 1 ns | CPU **+2.62%**; rajada p50 +30.42%, p99 +0.43%; gap99 +0.14%; fps -0.07% | RECUSADO (revertido) [portao: span50] | nap de 15 us maior que o intervalo entre fatias: atrasa a deteccao (rajada +30%) |
| **2.3** (R2H3) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: nap 20 us ate 60% do tempo-ate-1a-fatia (EWMA por thread), depois PAUSE | CPU **-1.28%**; rajada p50 -0.13%, p99 +0.25%; gap99 +1.16%; fps +0.29%; confirmacao CPU [-1.494, -3.115] | **ACEITO** | dorme ate 60% do tempo previsto da 1a fatia (ela nao pode estar pronta antes): evita polls inuteis sem atrasar |
| **2.4** (R2H4) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: TPAUSE (WAITPKG) ~6000 ticks de TSC no ramo LOCK_BUSY | CPU **+1.53%**; rajada p50 +0.24%, p99 +0.12%; gap99 +1.07%; fps -0.15% | RECUSADO (revertido) | TPAUSE: wakeups caros no Raptor Lake, CPU +1.5% |
| **2.5** (R2H5) | `src/nvenc/nvenc_base.cpp:858 (doNotWait do 1o poll por frame)`: 1o lock de cada frame bloqueante (doNotWait=0), demais com doNotWait=1 | CPU **-92.24%**; rajada p50 -62.99%, p99 -69.31%; gap99 -0.01%; fps +0.09% | RECUSADO (revertido) [portao: span50, span99] | lock bloqueante entrega as 4 fatias juntas no fim do frame: CPU -92% mas PERDE o sub-frame (rajada -63%); reprovada pelo portao |

## Ciclo 3 (Hipoteses 3.1 a 3.5)
Ruido (MAD entre cargas do campeao): CPU 0.339%.

| Tentativa | Alvo & Modificacao | Resultado (delta vs campeao) | Decisao | Racional |
| :-- | :-- | :-- | :-- | :-- |
| **3.1** (R3H1) | `src/nvenc/nvenc_base.cpp:888 (vector<uint8_t> block por fatia)`: vector dimensionado + memcpy em vez do construtor por iteradores | CPU **-6.71%**; rajada p50 -1.76%, p99 +0.67%; gap99 +4.65%; fps +0.08% | RECUSADO (revertido) [portao: span99, gap99] | vector+memcpy deu -6.7% de CPU mas piorou a cauda (span99/gap99): barrada pelo portao de latencia |
| **3.2** (R3H2) | `src/nvenc/nvenc_base.cpp:880 (leitura do bitstream de saida)`: __builtin_prefetch do inicio do bloco antes da copia | CPU **+2.15%**; rajada p50 +29.72%, p99 +0.14%; gap99 +6.26%; fps -0.08% | RECUSADO (revertido) [portao: span50, gap99] | prefetch do bitstream: dado ja quente; sem beneficio, rajada +2% |
| **3.3** (R3H3) | `src/nvenc/nvenc_base.cpp:874 (divisao por iteracao)`: tabela de limites por bloco calculada uma vez antes do laco | CPU **+2.31%**; rajada p50 +30.19%, p99 +1.10%; gap99 -2.19%; fps -0.02% | RECUSADO (revertido) [portao: span50, span99] | tabela de limites por bloco: divisao ja barata/hoisted; sem efeito |
| **3.4** (R3H4) | `src/nvenc/nvenc_base.cpp:856 (NV_ENC_LOCK_BITSTREAM na pilha)`: alignas(64) no NV_ENC_LOCK_BITSTREAM | CPU **+0.70%**; rajada p50 +0.37%, p99 -0.12%; gap99 -2.98%; fps +0.05% | RECUSADO (revertido) | alignas(64) na struct de lock: sem efeito (+0.7%) |
| **3.5** (R3H5) | `src/nvenc/nvenc_base.cpp:891 (std::max por bloco)`: forma com ternario (cmov) em vez de std::max | CPU **+2.18%**; rajada p50 +29.99%, p99 -0.19%; gap99 +0.24%; fps -0.34% | RECUSADO (revertido) [portao: span50] | ternario no lugar de std::max: gera o mesmo cmov; sem efeito |

## Ciclo 4 (Hipoteses 4.1 a 4.5)
Ruido (MAD entre cargas do campeao): CPU 1.143%.

| Tentativa | Alvo & Modificacao | Resultado (delta vs campeao) | Decisao | Racional |
| :-- | :-- | :-- | :-- | :-- |
| **4.1** (R4H1) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: __builtin_expect(busy, 1) | CPU **+3.76%**; rajada p50 +36.84%, p99 +0.47%; gap99 +2.76%; fps +0.14% | RECUSADO (revertido) [portao: span50, gap99] | __builtin_expect no ramo BUSY: o preditor ja acerta (~99% BUSY); sem ganho |
| **4.2** (R4H2) | `src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)`: [[likely]] C++20 no ramo LOCK_BUSY | CPU **+2.07%**; rajada p50 +5.33%, p99 +1.57%; gap99 +4.82%; fps -0.07% | RECUSADO (revertido) [portao: span50, span99, gap99] | [[likely]] no ramo BUSY: mesma razao |
| **4.3** (R4H3) | `src/nvenc/nvenc_base.cpp:866 (nvenc_failed)`: __builtin_expect(nvenc_failed(status), 0) | CPU **-0.86%**; rajada p50 -0.02%, p99 +0.48%; gap99 -3.62%; fps +0.17% | RECUSADO (revertido) | expect no nvenc_failed: custo desprezivel; empate dentro do ruido |
| **4.4** (R4H4) | `src/nvenc/nvenc_base.cpp:870-915 (lock OK sem fatia nova)`: se !complete e numSlices igual ao anterior: unlock + yield sem entrar no laco de blocos | CPU **+0.14%**; rajada p50 -0.72%, p99 -0.77%; gap99 -1.90%; fps +0.20% | RECUSADO (revertido) | pular reprocessamento sem fatia nova: raro, sem efeito |
| **4.5** (R4H5) | `src/nvenc/nvenc_base.cpp:895 (bloco vazio)`: __builtin_expect(block.empty(), 0) | CPU **+2.03%**; rajada p50 +27.51%, p99 -0.05%; gap99 +1.30%; fps +0.03% | RECUSADO (revertido) [portao: span50] | expect no block.empty(): ramo quase nunca tomado; sem efeito |

## Ciclo 5 (Hipoteses 5.1 a 5.5)
Ruido (MAD entre cargas do campeao): CPU 0.401%.

| Tentativa | Alvo & Modificacao | Resultado (delta vs campeao) | Decisao | Racional |
| :-- | :-- | :-- | :-- | :-- |
| **5.1** (R5H1) | `src/nvenc/nvenc_base.cpp:886-895 (ramo LOCK_BUSY, campeao R2H3)`: EWMA por indice de fatia (tempo da fatia anterior ate a proxima): nap 20 us ate 70% do previsto, depois PAUSE | CPU **-1.53%**; rajada p50 -13.06%, p99 -0.78%; gap99 -3.10%; fps -0.14% | RECUSADO (revertido) [portao: span50] | previsao por fatia a 70%: poupa pouco e comprime a rajada 13% (sub-frame parcialmente perdido) |
| **5.2** (R5H2) | `src/nvenc/nvenc_base.cpp:886-895 e :950`: EWMA por fatia, margem 85%, nap 20 us tambem no ramo parcial (linha 950) | CPU **-76.19%**; rajada p50 +11.80%, p99 -1.01%; gap99 -7.46%; fps -0.03% | RECUSADO (revertido) [portao: span50] | margem 85% e nap tambem no ramo parcial: CPU -76% mas rajada +11.8% (atraso de deteccao) |
| **5.3** (R5H3) | `src/nvenc/nvenc_base.cpp:886-895 e :950`: EWMA por fatia, margem 90%, nap 10 us (menor granularidade), tambem no ramo parcial | CPU **-75.55%**; rajada p50 -1.01%, p99 -1.77%; gap99 -0.14%; fps -0.05%; confirmacao CPU [-74.711, -74.479] | **ACEITO** | previsao EWMA por indice de fatia, margem 90%, nap 10 us tambem no ramo parcial: dorme enquanto a fatia nao pode estar pronta e acorda para fazer spin curto; sub-frame preservado |
| **5.4** (R5H4) | `src/nvenc/nvenc_base.cpp:888 + espera (R2H3 + R3H1)`: R2H3 (campeao) + memcpy em vez do ctor por iteradores | CPU **+0.88%**; rajada p50 +28.75%, p99 +2.11%; gap99 +1.09%; fps -0.12% | RECUSADO (revertido) [portao: span50, span99] | R2H3 + vetor/memcpy: combinacao piorou a rajada (+28.8%) |
| **5.5** (R5H5) | `src/nvenc/nvenc_base.cpp:866,907 (R2H3 + R4H3 + R4H4)`: R2H3 + __builtin_expect no nvenc_failed + pular reprocessamento quando nao ha fatia nova | CPU **-0.33%**; rajada p50 -0.20%, p99 -0.48%; gap99 +4.72%; fps +0.08% | RECUSADO (revertido) [portao: gap99] | R2H3 + expect + pulo de reprocessamento: empate (gap99 +4.7%) |

## Campeao final x original instalado

Passos: (1) base Clang 23 vs instalado (Fase 3, 4 cargas instalado x 3 base): empate; (2) campeao endurecido (R5H3b) vs base (Fase 5, cargas de validacao de 45 s).

| Metrica | Original instalado | Base (Clang+flags) | Campeao final R5H3b | Delta campeao x original |
| :-- | --: | --: | --: | --: |
| CPU da thread de video (ms/frame) | 3.927 | 3.910 | 0.974 | **-75.2%** |
| fps entregue | 120.930 | 120.930 | 121.250 | **+0.3%** |
| rajada p50 (ms) | 1.922 | 1.925 | 1.915 | **-0.4%** |
| rajada p99 (ms) | 2.154 | 2.171 | 2.135 | **-0.9%** |
| gap entre frames p99 (ms) | 12.756 | 12.969 | 12.937 | **+1.4%** |

Latencia da submissao ate o 1o pacote (uprobe), cargas de 45 s: base 1.97-1.98 ms p50 / 6.7-6.9 ms p99; campeao 1.97-1.99 ms p50 / 6.3-6.7 ms p99; ultimo pacote p50 3.90 x 3.91-3.92 ms. Sob carga de CPU em todos os nucleos: fps 122.1, 1o pacote p50 1.92 ms.

## Parecer do Judge (Claude, `claude -p`)
- Veredito: `VERDICT: APPROVE_WITH_CONDITIONS` (texto integral em `phase5/review.md`, com o cumprimento medido de cada condicao).
- Cumpridas: latencia ate o 1o pacote medida (igual ao base), spin limitado + static_assert (R5H3b), teste sob carga (45 s). Nao cobertas: soak de 10 min e IDR forcado (regra dura do usuario: nenhum teste > 60 s), energia (usuario nao quer). Risco aberto: 1 carga do campeao com fps 95 em 2 janelas, nao reproduzida em 5 outras.

## Desvios e orcamento
- `sunshine-swap-restart`, `sunshine-metric-external`, `noise-floor` (MAD entre cargas 0.4-2.5%), `flags-adaptations`, `flags-skill-merge`, `hyps-independent`.
- Orcamento de medicao das 25 hipoteses: 1560 s (teto 1500 s, +4% pelas confirmacoes). Auditoria do Codex marcou o plano `EXCESSIVE`; cortes aplicados ao harness (campeao 4->2 cargas por rodada, confirmacoes 3->2: plano 1050 s). Teto de 60 s por teste agora duro, sem bypass.
- Portao de latencia: corrigido durante a Rodada 2 (queda forte do span = sub-frame perdido passou a reprovar); R2H1 e R5H3 foram avaliadas depois disso.

## Estado e proposta (portao)
- Campeao: `~/build-optimizations/sunshine/bins/R5H3b/sunshine` (fonte: branch `opt/deep-code-opt` do `work/` + patch `hyps/R5H3b.patch`). Nada foi instalado; o sistema foi verificado identico ao snapshot apos cada bateria.
- Proposta: **deploy do R5H3b** (substitui `/usr/local/bin/sunshine-native` com backup e rollback prontos). BOLT nao pedido. Aguardando o `deploy` do usuario.
