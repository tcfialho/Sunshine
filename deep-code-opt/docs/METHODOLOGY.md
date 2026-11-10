# Metodologia

- **Alvo e perfil:** `perf record --call-graph dwarf -t <tid session::video>` com stream real; o call site do yield foi resolvido com `addr2line` no binario nao-stripado (vaddr = offset + 0x1000).
- **Metrica primaria:** CPU (`task-clock`, `perf stat --no-scale`) da thread `session::video` por frame. Frames = `frameIndex` distintos nos pacotes RTP de video (`AF_PACKET`, timestamp do kernel).
- **Portoes de nao-regressao:** duracao da rajada do frame (1o->ultimo pacote) p50/p99, gap entre frames p99, fps; reprova alta acima do ruido OU queda > 10% da rajada (= sub-frame perdido). Validacao final: latencia submissao->1o pacote por uprobe em `encode_frame_in_blocks` + `net:net_dev_xmit`.
- **Teste:** 1 carga = reiniciar servico + reconectar stream (preparacao, fora da conta) + 2 janelas x (3 s + 12 s) = 30 s. **Teto duro de 60 s por teste, abortado por codigo.** Conjunto das 25 hipoteses <= ~25 min de medicao.
- **Troca de binario sem instalar:** bind-mount do candidato sobre `/usr/local/bin/sunshine-native` (setcap na copia). Antes de medir confere `sha256 /proc/<pid>/exe`.
- **Decisao:** aceita se CPU <= -0.5% e > 2xMAD (ruido 0.3-0.5%), sem regressao nos portoes, confirmada em 2 cargas extras contra o campeao. Cada hipotese e testada isolada contra o campeao (todas editam o mesmo laco); sinteses na rodada 5.
- **Auditoria de orcamento:** `audit_gate.py` gera o plano por codigo, o Codex repete o hash e dá `VERDICT: LEAN|EXCESSIVE`, e um checador de codigo barra rodadas sem `LEAN`.
