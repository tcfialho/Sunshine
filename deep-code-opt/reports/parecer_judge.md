# Judge: deep-code-opt / Sunshine (`encode_frame_in_blocks`)

## 1. Latência e cauda
**O ponto central: o EWMA não define quando a fatia sai. Ele só escolhe entre nap e spin.** Nos dois caminhos (`LOCK_BUSY` e após unlock), `nvEncLockBitstream` é chamado de novo a cada iteração. Uma fatia pronta é detectada em até ~10 µs mais a latência de wakeup do hrtimer, com slack de 1 ns e típico de 2 a 30 µs conforme o C-state. Por isso um erro de previsão custa no máximo dezenas de µs por fatia, nunca o tamanho do erro. Frente a 8,3 ms de frame e à rede/decoder do Fire Stick, isso é irrelevante.

Por cenário:
- **IDR, scene change, RFI, bitrate alto, 4K:** a fatia demora mais que o EWMA e o loop entra em `relax_n(8)`, que é spin sem yield. A latência fica igual ou melhor, mas o CPU volta ao nível antigo enquanto durar. Depois de um IDR o EWMA fica inflado por cerca de 8 a 16 frames. Nesse tempo há mais naps e uma granularidade levemente pior, ainda limitada a dezenas de µs.
- **Cena estática ou fatias rápidas:** só se aplica a granularidade do nap. Sem risco relevante.
- **Primeiro frame ou troca de resolução/encoder:** os defaults de 600/400 µs se ajustam em cerca de 16 frames e o efeito é só no CPU. O estado é `thread_local`, então uma sessão nova (thread nova) volta aos defaults. Um reinit na mesma thread herda o EWMA, o que é aceitável.
- **Risco real e não medido: contenção de CPU.**
  - O spin no caminho `BUSY` sem yield pode atrasar a thread de broadcast (FEC, cripto, `sendto`) da fatia anterior se as duas dividirem o core. A preempção no wakeup do EEVDF atenua isso, mas não prova nada.
  - O nap sob carga depende da preempção no wakeup. O antigo yield tinha comportamento diferente.
  - Um jogo rodando no host é o caso típico de uso.

## 2. Corretude, ABI e memória
- **Índices:** `ewma_slice[MAX+1]` com 5 inicializadores só é válido se `MAX_OUTPUT_BLOCKS==4`. Recomendo `static_assert`. O índice limitado a `MAX` está correto. A semântica é consistente: atualiza `[blocks_sent]` antes do envio e a espera seguinte usa o índice já incrementado.
- **Saltos:** se um lock revelar várias fatias e `blocks_sent` pular 2, um slot usa valor velho. É inofensivo, só afeta CPU.
- **Overflow:** `ewma*90` não estoura em `long`.
- **`static thread_local`:** sem data race nem problema de ABI. O lambda de `prctl` roda uma vez por thread.
- **`PR_SET_TIMERSLACK=1`:** vale para a thread inteira e é herdado por threads criadas depois por ela. Se a captura em modo sync roda na mesma thread, o pacing por sleep também fica mais preciso. O gap99 não mudou, mas isso precisa ser documentado.
- **`clock_nanosleep`:** EINTR ignorado está ok. TPAUSE ausente, então não há dependência de WAITPKG.
- **Unlock/lock:** o fluxo é o mesmo do original. O caminho `complete` retorna depois da atualização do EWMA e não toca no estado.
- **Outros caminhos:** `encode_frame` e `async_event_handle` não são afetados. O loop já era infinito sem timeout antes, então um stall do driver continua sendo spin, sem piora.
- **Portabilidade:** `sys/prctl.h`, `clock_nanosleep` e `immintrin.h` quebram o build do Windows (nvenc_base.cpp é compartilhado com d3d11) e do aarch64. Sem impacto na instalação local, mas é blocker para upstream ou multiplataforma.

## 3. Os portões cobrem o risco?
Cobrem bem a perda de sub-frame (span) e a cadência (gap e fps). Ficam três lacunas:
- **Ponto cego estrutural:** um atraso constante antes da 1ª fatia desloca o início e o fim da rajada juntos. Span e gap não mudam, e esse atraso não aparece em nenhuma métrica. A análise do mecanismo diz que é de dezenas de µs, mas isso não foi medido.
- **Cauda subamostrada:** 2 × 12 s a 120 fps dá ~2880 frames, ou seja, o p99 vem de ~29 amostras. Não há p99,9 nem gap máximo.
- **Custo deslocado:** o task-clock da thread não conta interrupções de hrtimer nem wakeups. Falta o total de `nanosleep`/s e de wakeups.

## 4. A metodologia invalida o resultado?
Não.
- **R5H3:** −75% é muito maior que o ruído A/A (≤2,5%), e com medição intercalada e duas confirmações.
- **R2H3:** o efeito (−1,3%) é pequeno frente ao ruído entre cargas, mas as confirmações intercaladas o sustentam. Pode haver algum winner's curse, sem consequência prática.
- **Orçamento:** os +4% acima do teto são irrelevantes.

## Condições antes de instalar
1. **Medir a latência de submit até o 1º pacote sem instrumentar o binário.** Usar uprobe em `nvEncEncodePicture` e `nvEncLockBitstream` (sucesso com `numSlices` novo) mais o 1º `sendto` do frame, em p50/p99, campeão contra a base. Complementar com o overlay de stats do Moonlight no Fire Stick: host processing latency, frames dropped e network latency.
2. **Rodar sob carga real.** Jogo no host mais carga sintética em todos os cores, por ≥10 min, reportando gap p99,9/máximo, fps, perda e FEC. Repetir com IDRs forçados (troca de cena ou RFI provocado).
3. **Limitar o spin do caminho `BUSY`.** Por exemplo: se `el_ns` passar de 2×EWMA ou de ~1 ms, voltar para yield (ou nap). Isso limita o CPU em IDR, 4K ou stall e evita prender o core da thread de broadcast. Revalidar com 1 carga.
4. **Registrar CPU de sistema e energia.** RAPL de pacote, wakeups/s e `nanosleep`/s, para confirmar que o ganho não foi só deslocado para IRQ ou idle.
5. **Adicionar `static_assert(MAX_OUTPUT_BLOCKS == 4)`** (ou inicializar o array em loop) e um comentário sobre o efeito do timerslack na thread inteira.
6. **Só para upstream:** proteger o código com `#if defined(__linux__) && defined(__x86_64__)`, com fallback para o yield original.

VERDICT: APPROVE_WITH_CONDITIONS (1–5 obrigatórias antes de instalar; 6 só se for para upstream)

## Cumprimento das condicoes do Judge (medido; cada teste <= 60 s por regra dura do usuario)
1. Latencia submit->1o pacote (uprobe em encode_frame_in_blocks + net_dev_xmit, 3 janelas de 12 s, ~3600 frames): base 1.97-1.98 ms p50 / 6.72-6.94 ms p99 (2 cargas) x campeao endurecido 1.97-1.99 ms p50 / 6.35-6.74 ms p99; ultimo pacote p50 3.90 x 3.91-3.92 ms. SEM regressao de latencia. (Uma carga extra do base deu 1.81/4.46 ms em regime de GPU mais rapido: fora de banda para os dois.)
2. Sob carga: campeao com 14 processos de CPU a 100% (1 teste de 45 s): fps 122.1, 1o pacote p50 1.92 / p99 6.70 ms, gap max 18.1 ms. Soak de 10 min NAO feito (regra dura do usuario: nenhum teste > 60 s). IDR/RFI forcados NAO cobertos. Uma carga do campeao (v_r5h3b_2) mostrou fps 95-96 em 2 de 3 janelas, nao reproduzida nas outras 5 cargas do campeao (2 dessas de R5H3 sem endurecimento): risco declarado, sem causa identificada.
3. Spin do ramo BUSY limitado (2x EWMA e 1 ms, depois yield) = patch R5H3b: CPU 3.6-3.9 -> 0.97 ms/frame (-73 a -75%), sched_yield/s -90%, nanosleep ~34k/s.
4. Energia/RAPL: NAO medida (usuario nao quer). Wakeups medidos: ctx-switches 3.8k/s -> 37k/s, nanosleep 1k/s -> 34k/s.
5. static_assert(MAX_OUTPUT_BLOCKS == 4) e comentario do timerslack: aplicados em R5H3b.
6. Portabilidade (Windows/aarch64): fora do escopo (instalacao local x86_64 Linux).
Fire Stick: nenhum overlay/metrica de cliente foi lida (nao altera prefs do usuario).
