# Harness Sunshine (Fase 1)

Alvo: `/usr/local/bin/sunshine-native` (Sunshine, fork local, Clang ThinLTO+BOLT+mimalloc). Hot path medido: thread `session::video`, laco `nvenc_base::encode_frame_in_blocks` (nvenc_base.cpp:855-915) com `nvEncLockBitstream(doNotWait=1)` + `std::this_thread::yield()`; ~2.0 M sched_yield/s, ~40 Mciclos por frame na thread.

- Stream REAL: Fire Stick (Artemis Tuned) via `tuned stream`, 1080p120 HEVC; clip fixo `bench-load` (mpv, motion-1080p120.mkv) na tela virtual. NENHUMA config e alterada (sunshine.conf, prefs Artemis, units).
- Troca de binario: so por bind-mount temporario sobre /usr/local/bin/sunshine-native (setcap na copia do candidato); `guard.sh` tira snapshot sha256 do sistema, arma dead-man switch (restore em 20 min) e `verify` prova que tudo voltou identico.
- Metrica (sun_measure.py, root, so por fora): ciclos de CPU (cpu_core+cpu_atom, user+kernel) POR FRAME por grupo de threads: video (session::video, alvo), capture, send, ctrl (audio::encode + session::audio = controle). Frames = frameIndex distintos dos pacotes RTP de video (AF_PACKET wlan0, timestamp do kernel).
- Portao de nao-regressao (latencia de saida, externo): burst_span p50/p95/p99 (1o->ultimo pacote do frame ~ codificacao em fatias), frame_gap p99 e fps entregue. Diagnostico: sched_yield/s.
- Bateria: 3 janelas x (3 s aquecimento + 15 s medidos) = 54 s, menor que o teto de 60 s; mediana +- MAD por carga e entre cargas; 1 reinicio do servico por carga (~25 s de reinicio/reconexao fora da janela, desvio `sunshine-swap-restart`).
- Fixacao: afinidade nao e alterada; os dois PMUs (cpu_core e cpu_atom) sao somados; temperatura < 75 C entre janelas.
- Consultas (Codex e Claude) em consult_codex.md e consult_claude.md; adotado: metrica dupla (ciclos + latencia de saida), controle audio, contar Lock/yield por frame, sem instrumentar o laco.
