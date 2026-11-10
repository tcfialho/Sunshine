Não consegui abrir `nvenc_base.cpp` porque a permissão de leitura foi negada. As respostas abaixo vêm do que você descreveu e do que conheço do Sunshine, do NVENC e do perf. Os pontos marcados **[verificar]** precisam ser confirmados no seu código.

## Crítica geral do harness
- **Ciclos/frame sozinhos dá para enganar.** Qualquer espera mais longa (sleep) baixa os ciclos e piora a latência sem aparecer na métrica. Use uma métrica dupla:
  - **Principal:** energia/frame (RAPL `power/energy-pkg/`, medida em todo o sistema) e CPU-ns/frame (`task-clock`) do Sunshine.
  - **Portão:** p50, p99 e máximo do tempo da fatia pronta até o pacote sair. Não use a média.
- **MAD < 0,2% é irreal para esse laço.** O giro dura o mesmo que o encode na GPU, então herda a variância de clock, térmica e P-state da GPU. Para chegar perto:
  - travar clocks da GPU (`nvidia-smi -lgc/-lmc`) e da CPU (governor performance, sem turbo ou com teto fixo). Isso altera o sistema, é um passo do harness para você aprovar;
  - notebook na tomada, profile fixo;
  - rodadas intercaladas ABAB… com N≥10.
  
  Se a meta da skill continuar sem ser atingida, relaxe para algo como 1% e exija um efeito bem maior que o ruído. Espere ganhos grandes (dezenas de %).
- **`perf stat -p` não pega threads criadas depois do attach.** A `session::video` nasce quando o stream começa. Prefira rodar o Sunshine numa cgroup própria (`systemd-run --scope`) e usar `perf stat -G <cg> -a`. Para dividir por thread, use `--per-thread` com attach depois do início do stream.

## 1. Cenários mínimos
- **A. Movimento alto (principal):** é onde o encode é mais longo e há mais giro por frame.
- **B. Tela estática / baixa complexidade:** o encode é curto e as fatias ficam prontas quase de uma vez. É onde o spin curto tem que ganhar do sleep, e pega regressão de latência na cauda. Confira se o fps entregue continua 120; se a captura pular frames, o denominador muda. **[verificar]**
- **C. Rajada de IDR/RFI:** frames grandes, com fatias que ficam prontas em tempos bem diferentes. Basta perda de pacotes forçada no cliente, ou `tc netem` no lo, em poucas rodadas. Serve de portão, não de métrica.
- **2 clientes:** não precisa nesta fase. É outro pipeline e só multiplica o ruído.

## 2. Contaminação pelo cliente e pelo mpv
- **Cliente:** `moonlight-embedded -platform fake` descarta o vídeo sem decodificar. Isso elimina o `libnvcuvid` e a CPU do decode. O decode por software do moonlight-qt é carga pesada e varia muito.
- **Conteúdo:**
  - mpv com `hwdec=nvdec` usa o NVDEC, que é outro engine, mas divide clock e banda de memória com o NVENC;
  - decode por software no mpv disputa os P-cores.
  
  Melhor um gerador sintético barato e determinístico (shader simples ou loop de vídeo pré-carregado), sempre o mesmo em todas as rodadas.
- **Afinidade:** fixe o cliente e o mpv nos E-cores e o Sunshine nos P-cores. Separe por núcleo físico (os irmãos SMT ficam juntos) para que o giro não roube do irmão de hyperthread.
- **Controle:** os ciclos de `audio::encode` e do cliente têm que ficar estáveis entre A e B. Se o controle variar mais que 2× o MAD, invalide a rodada.

## 3. Armadilhas do perf em CPU híbrida e SMT
- `cycles` sem PMU vira dois eventos (`cpu_core/cycles/` e `cpu_atom/cycles/`). Se a thread migrar para um E-core, a contagem vai para `cpu_atom`. Some os dois ou fixe a thread; a fixação também vira variável de hipótese.
- Ciclos de giro escalam com a frequência. `task-clock` mede tempo e RAPL mede o que você realmente quer economizar.
- Proxies diretos e baratos: `syscalls:sys_enter_sched_yield`, `context-switches` e o número de chamadas de Lock por frame. Use esses em vez de `perf record` no A/B.
- `perf record` só para diagnóstico: o overhead dele distorce o próprio laço.
- `sched_yield` sem outra tarefa na fila não troca de contexto e vira giro puro. O kernel xanmod (EEVDF/BORE) muda essa semântica: fixe kernel e scheduler.
- WAITPKG (`umwait`/`tpause`) existe no Raptor Lake, mas o tempo máximo é limitado por `/sys/devices/system/cpu/umwait_control`. Leia esse valor no harness.

## 4. Latência sem instrumentar o laço
- **Saída na rede:** timestamp de cada pacote UDP de vídeo no lo, com BPF em `udp_sendmsg` filtrado por TID ou por tcpdump na porta de vídeo. O cabeçalho mostra frame e índice do pacote, o que dá o momento de saída de cada fatia.
- **Origem:** tracepoint `drm:drm_vblank_event` (ou o ioctl de captura). Latência = vblank → primeiro e último pacote de cada fatia.
- **Lado do host:** o Sunshine manda no cabeçalho do frame a latência de processamento do host (é o "host processing latency" do overlay do Moonlight). O `moonlight-common-c` expõe `frameHostProcessingLatency` no decode unit. Um cliente mínimo que só registre esse campo instrumenta o cliente, não o código otimizado. **[verificar campo]**
- **Opcional:** uprobe/uretprobe na entrada e saída da função de encode do Sunshine. Com LTO/BOLT ela pode ter sido inlinada; nesse caso, sonde o `ioctl` do nvidia por TID.

## 5. Fora do laço, olharia antes
1. **CUDA sync em modo spin.** O padrão do CUDA é spin. Veja se o contexto usa `CU_CTX_SCHED_BLOCKING_SYNC` nas cópias e conversões da captura KMS. É uma fonte clássica de CPU invisível e pode estar dentro dos 14% do `libnvidia-encode` e dos 2,4% do `[nvidia]`.
2. **Custo por tentativa de Lock.** Cada `nvEncLockBitstream(doNotWait)` provavelmente é um ioctl. Contar chamadas por frame mostra se o problema é a frequência do poll e não o yield. Um spin com `pause` entre tentativas, com teto de tempo, já pode cortar ~90% sem custo de latência mensurável.
3. **`async_event_handle`:** o modo assíncrono do NVENC é oficialmente só Windows. No Linux, essa hipótese tende a ser inviável; confirme no SDK antes de investir.
4. **Fila para o broadcast:** cada fatia faz mutex + condvar + wakeup, ou seja 4×120 = 480 wakeups/s. Medir a latência desse wakeup é barato. Batching de fatias contraria o objetivo da latência; descarte.
5. **FEC (Reed-Solomon) e criptografia na thread de broadcast:** custo real por byte, mas fora do laço. Veja se aparece em outra thread.
6. **`std::vector` por bloco:** ~42 KB/frame a 40 Mbps, custo desprezível perto do giro. Fica em último lugar, a não ser que o perf mostre malloc ou memcpy acima de 1%.

**Ordem sugerida:**
1. Contar Lock e yield por frame e checar o modo de sync do CUDA.
2. Testar o spin limitado com `pause`.
3. Testar `tpause`/`umwait` com prazo.
4. Testar o sleep híbrido estimado pelo tempo histórico de cada fatia.
