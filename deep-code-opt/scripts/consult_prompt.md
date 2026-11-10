# Consulta Fase 1 (deep-code-opt): calibrar cenarios e metrica para otimizar o Sunshine

Responda em portugues, objetivo, maximo ~60 linhas. Sem executar comandos que mudem o sistema (somente leitura).

## Alvo
Sunshine (servidor de streaming, fork local em ~/Documents/poc/references/sunshine-aur/src/sunshine, binario instalado /usr/local/bin/sunshine-native, build Clang 23 ThinLTO + BOLT + mimalloc). Maquina: i7-13620H (hibrida: P-cores 0-11 pares SMT, E-cores), RTX 4050 Laptop, driver nvidia-open 615.78.08, Wayland (River), captura KMS, NVENC nativo HEVC 1080p120 (display HDMI virtual 120 Hz), slices=4, subframe-output, CBR 40 Mbps, 1 ref, sem lookahead.

## Hot path medido (perf -a, 30 s, cpu_core, com stream ativo)
- Thread `session::video` = 61% dos ciclos nao-idle do sistema; cerca de 25% do total e giro em `sched_yield` (libc + do_sched_yield + __schedule + update_curr...).
- Origem no codigo: `src/nvenc/nvenc_base.cpp` `nvenc_base::encode_frame_in_blocks()` linhas ~855-915: laco `for(;;)` chamando `nvEncLockBitstream` com `doNotWait=1`; em `NV_ENC_ERR_LOCK_BUSY`/`ENCODER_BUSY` faz `std::this_thread::yield(); continue;` e, se o frame ainda nao esta completo, `yield()` de novo. Foi adicionado de proposito (commit "native NVENC on Linux with sub-frame output") para enviar cada fatia assim que pronta (baixa latencia).
- Outros: `libnvidia-encode` 14%, `libnvcuvid` 7% (decode do navegador/cliente), `[nvidia]` 2,4%, Wi-Fi inteiro 0,3%.

## O que quero
Reduzir CPU/energia do laco de espera SEM aumentar a latencia de encode/envio (a latencia e a razao de existir do sub-frame). Hipoteses a testar (25, de codigo): espera adaptativa (spin curto + pause/umonitor/umwait + sleep), evento assincrono do NVENC (async_event_handle) para fatias, afinidade/prioridade da thread, batching de blocos, menos copias (`std::vector block {...}`), etc.

## Harness proposto (critique)
- Cliente Moonlight local por loopback (moonlight-qt ou moonlight-embedded com plataforma "fake"/offscreen, decode por software) ja pareado; conteudo = clip 1080p120 em mpv na tela virtual (`bench-load`).
- Metrica principal: ciclos de CPU (perf cycles, cpu_core, so threads do Sunshine filtradas por comm, `perf record --control`/`perf stat -p`) POR FRAME ENVIADO, janela fixa (<= 60 s incluindo troca; stream de ~25 s apos warm-up).
- Portao de nao-regressao: latencia host (encode_ms / tempo de captura-a-envio do log do Sunshine ou do overlay do cliente), fps entregue, frames perdidos, tamanho medio de frame (bit-exact nao se aplica: checar SHA do bitstream nao e viavel com CBR; usar contagem de frames/IDR e erros no log).
- Controle: cenarios que NAO dependem do laco (ex.: thread de audio `audio::encode`, ciclos do cliente).
- Ruido: A/A com MAD < 0,2% (regra da skill). Medir cada binario via `LD`/troca de binario do servico (reiniciar o Sunshine por rodada).

## Perguntas
1. Quais cenarios/workloads minimos tornam a metrica representativa (movimento alto vs estatico, IDR/RFI, 1 vs 2 clientes)?
2. Como evitar que o cliente local e o mpv contaminem a medicao (afinidade, E-cores, GPU compartilhada)?
3. Quais armadilhas de perf com CPU hibrida e SMT (PMU cpu_core vs cpu_atom, migracao de thread)?
4. Como medir latencia do laco sem instrumentar o codigo que estou otimizando?
5. Que hipoteses de codigo fora do laco (alocacao por frame, copias de blocos, mutex de fila) voce olharia antes?
