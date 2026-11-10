O harness é um bom ponto de partida, mas eu colocaria **latência por fatia e trabalho total do host** ao lado de ciclos do Sunshine por frame. Uma mudança pode reduzir o custo da thread e deslocá-lo para o kernel, outra thread ou a GPU.

**1. Cenários mínimos**

- Um cliente, clipe de movimento alto e cena quase estática, ambos com quadros efetivamente atualizados a 120 Hz. Confirme capturas, encodes e envios: uma tela parada pode não produzir 120 frames/s e medir outro caminho.
- Inclua cortes de cena e IDRs em posições conhecidas; teste RFI separadamente, **se estiver habilitado e puder ser acionado de forma reproduzível**. Registre o tipo de frame e analise seus eventos à parte.
- Dois clientes são um cenário adicional, não substituto: primeiro confirme se o fork cria encodes independentes ou compartilha algum trabalho. Inclua-o se refletir uso real.
- Fixe arquivo, trecho, início e configuração; registre hash do **workload**, FPS real, bytes, IDRs, perdas e erros. Hash do bitstream não é um requisito adequado aqui.

**2. Isolamento**

- Prefira um cliente em outra máquina para a validação final. No loopback, fixe Sunshine em P-cores e cliente/mpv em E-cores separados, deixando livre o irmão SMT do P-core crítico. Verifique se o cliente *offscreen* realmente decodifica e consome todos os frames.
- A afinidade não isola GPU, memória, energia ou temperatura. Decode por software elimina NVDEC, mas pode saturar E-cores; confira quedas, utilização e clocks. O mpv ainda disputa recursos gráficos com captura/conversão.
- Meça separadamente ciclos do Sunshine e **CPU total do sistema**, incluindo kernel/softirq; registre também tempo de CPU e, se disponível e estável, energia de pacote por frame. Ciclos não equivalem diretamente a energia. Áudio e cliente são controles úteis, mas podem variar indiretamente.

**3. Perf e estatística**

- Confira a topologia real em `thread_siblings_list` e os conjuntos de `cpu_core`/`cpu_atom`; não presuma numeração dos irmãos SMT. Fixe todas as threads medidas em P-cores ou conte **ambas** as PMUs separadamente. Migração para E-core torna `cpu_core/cycles/` incompleto. Verifique `time_running/time_enabled` e evite multiplexação significativa. [perf-stat](https://man7.org/linux/man-pages/man1/perf-stat.1.html)
- `perf stat -p` mede tarefas, não filtra automaticamente por nome; identifique PID/TIDs e confirme cobertura de threads existentes e criadas depois. Use contagem para a métrica e amostragem em rodada separada para diagnóstico. Inclua ciclos de usuário **e kernel**.
- Sincronize precisamente início/fim dos contadores e da contagem de frames; não divida ciclos de inicialização ou troca por frames do trecho ativo. Alterne A/B e B/A, com várias rodadas independentes, temperatura e clocks registrados. Uma janela de 25 s a 120 Hz dá ~3.000 frames: insuficiente para caracterizar bem p99,9.
- **MAD < 0,2% é o requisito da skill, não prova de ausência de viés.** Se o A/A não atingir o limite, não conclua ganhos pequenos; documente a limitação ou solicite o desvio previsto na skill antes de avançar.

**4. Latência sem alterar o código**

Use tracing externo, em rodada própria, para timestamps de entrada/retorno de `nvEncLockBitstream`, mudanças de escalonamento e envio de pacotes, correlacionados por TID e frame quando possível. Uprobes podem exigir símbolos/endereço utilizável; chamadas por tabela de funções, otimização e BOLT dificultam a identificação. Valide o overhead contra uma rodada sem tracing.

Isso mede **quando o host percebe e envia** uma fatia, não o instante exato em que o hardware a tornou pronta. Compare primeira e última fatia, intervalos entre fatias e p50/p95/p99, além de captura→envio e FPS. Defina previamente tolerâncias absolutas, inclusive para caudas; uma média de `encode_ms` ou overlay não demonstra ausência de regressão por fatia. Para latência visual de ponta a ponta, use cliente externo e medição independente.

**5. Hipóteses prioritárias**

1. Perfil de alocação e cópias por fatia: o código cria um `std::vector` em [nvenc_base.cpp](/home/tcfialho/Documents/poc/references/sunshine-aur/src/sunshine/src/nvenc/nvenc_base.cpp:888). Investigue reutilização de buffers e propriedade dos dados; acesso direto exige garantir validade até o consumo e antes do unlock.
2. Cópias, fragmentação, FEC e contenção na fila/rede após o callback; quantifique antes de mudar mutex ou batching. Batching pode atrasar a primeira fatia.
3. Afinidade e `pause`/espera adaptativa, medindo caudas e consumo. `UMWAIT` não recebe por si só uma notificação de que o NVENC produziu dados; precisa de mecanismo válido de despertar ou timeout e suporte efetivo da plataforma.
4. Despriorize `async_event_handle` para este Linux: a NVIDIA documenta modo assíncrono apenas em Windows/WDDM; o fork também condiciona subframe à ausência do handle em [nvenc_base.cpp](/home/tcfialho/Documents/poc/references/sunshine-aur/src/sunshine/src/nvenc/nvenc_base.cpp:643). Lock bloqueante para frame completo é um controle útil, mas pode perder o benefício de subframe. [Guia NVENC](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.0/nvenc-video-encoder-api-prog-guide/)

A análise foi somente de leitura; nenhuma medição ou alteração foi executada.