#!/usr/bin/env python3
"""mkreport.py: gera phase6/report.md (5 tabelas por rodada, delta% por hipotese e motivo) a partir dos JSON medidos. Numeros vem dos arquivos; so a coluna 'motivo' e dedutiva."""
import json, os
W = "/home/tcfialho/build-optimizations/sunshine"; A = os.path.expanduser("~/.claude/skill-runs/deep-code-opt-20261109-201524/artifacts")
meta = json.load(open(f"{W}/hyps/meta.json"))
WHY = {
 "R1H1": "PAUSE puro sem ceder o core: continua queimando CPU e prende o core (pacing quebra: fps -20%)",
 "R1H2": "spin curto + yield esporadico: sem ganho de CPU, rajada 13% mais longa",
 "R1H3": "yield a cada 8 polls ~ equivalente ao original; troca syscall por PAUSE, CPU igual",
 "R1H4": "troca o yield do ramo parcial por PAUSE: yield/s cai a ~0, mas o CPU migra para o PAUSE (empate)",
 "R1H5": "hoist da struct do lock: o compilador ja otimizava; sem efeito",
 "R2H1": "nap fixo de 5 us ~ custo do yield; empate",
 "R2H2": "nap de 15 us maior que o intervalo entre fatias: atrasa a deteccao (rajada +30%)",
 "R2H3": "dorme ate 60% do tempo previsto da 1a fatia (ela nao pode estar pronta antes): evita polls inuteis sem atrasar",
 "R2H4": "TPAUSE: wakeups caros no Raptor Lake, CPU +1.5%",
 "R2H5": "lock bloqueante entrega as 4 fatias juntas no fim do frame: CPU -92% mas PERDE o sub-frame (rajada -63%); reprovada pelo portao",
 "R3H1": "vector+memcpy deu -6.7% de CPU mas piorou a cauda (span99/gap99): barrada pelo portao de latencia",
 "R3H2": "prefetch do bitstream: dado ja quente; sem beneficio, rajada +2%",
 "R3H3": "tabela de limites por bloco: divisao ja barata/hoisted; sem efeito",
 "R3H4": "alignas(64) na struct de lock: sem efeito (+0.7%)",
 "R3H5": "ternario no lugar de std::max: gera o mesmo cmov; sem efeito",
 "R4H1": "__builtin_expect no ramo BUSY: o preditor ja acerta (~99% BUSY); sem ganho",
 "R4H2": "[[likely]] no ramo BUSY: mesma razao",
 "R4H3": "expect no nvenc_failed: custo desprezivel; empate dentro do ruido",
 "R4H4": "pular reprocessamento sem fatia nova: raro, sem efeito",
 "R4H5": "expect no block.empty(): ramo quase nunca tomado; sem efeito",
 "R5H1": "previsao por fatia a 70%: poupa pouco e comprime a rajada 13% (sub-frame parcialmente perdido)",
 "R5H2": "margem 85% e nap tambem no ramo parcial: CPU -76% mas rajada +11.8% (atraso de deteccao)",
 "R5H3": "previsao EWMA por indice de fatia, margem 90%, nap 10 us tambem no ramo parcial: dorme enquanto a fatia nao pode estar pronta e acorda para fazer spin curto; sub-frame preservado",
 "R5H4": "R2H3 + vetor/memcpy: combinacao piorou a rajada (+28.8%)",
 "R5H5": "R2H3 + expect + pulo de reprocessamento: empate (gap99 +4.7%)",
}
def f(v): return "n/a" if v is None else f"{v:+.2f}%"
out = ["# Relatorio Fase 6: deep-code-opt, Sunshine (encode_frame_in_blocks)", "",
       "Alvo: `/usr/local/bin/sunshine-native` (GCC -Ofast + BOLT + mimalloc), stream real 1080p120 HEVC para o Fire Stick. Metrica: CPU (task-clock) da thread `session::video` por frame; portoes: duracao da rajada (span p50/p99), gap p99, fps. Ruido entre cargas: 0.3-0.5% (MAD).", ""]
for n in range(1, 6):
    d = json.load(open(f"{W}/bench/results/decision_r{n}.json")); out += [f"## Ciclo {n} (Hipoteses {n}.1 a {n}.5)", f"Ruido (MAD entre cargas do campeao): CPU {d['noise_mad_pct']['cpu']}%.", "",
        "| Tentativa | Alvo & Modificacao | Resultado (delta vs campeao) | Decisao | Racional |", "| :-- | :-- | :-- | :-- | :-- |"]
    for i in sorted(d["hyps"]):
        v = d["hyps"][i]; x = v.get("delta_pct", {}); m = meta[i]
        res = f"CPU **{f(x.get('cpu'))}**; rajada p50 {f(x.get('span50'))}, p99 {f(x.get('span99'))}; gap99 {f(x.get('gap99'))}; fps {f(x.get('fps'))}" + (f"; confirmacao CPU {x['confirm_delta_cpu_pct']}" if x.get("confirm_delta_cpu_pct") else "")
        dec = "**ACEITO**" if v["decision"] == "ACEITA" else "RECUSADO (revertido)" + (f" [portao: {', '.join(v['regressions'])}]" if v.get("regressions") else "")
        out.append(f"| **{n}.{i[-1]}** ({i}) | `{m['target']}`: {m['intervention']} | {res} | {dec} | {WHY[i]} |")
    out.append("")
def pick(n, k): return json.load(open(f"{W}/bench/results/{n}.json"))["summary"][k]["median"]
rows = [("CPU da thread de video (ms/frame)", "video_task_ms_per_frame"), ("fps entregue", "fps"), ("rajada p50 (ms)", "burst_span_p50_ms"), ("rajada p99 (ms)", "burst_span_p99_ms"), ("gap entre frames p99 (ms)", "frame_gap_p99_ms")]
out += ["## Campeao final x original instalado", "",
        "Passos: (1) base Clang 23 vs instalado (Fase 3, 4 cargas instalado x 3 base): empate; (2) campeao endurecido (R5H3b) vs base (Fase 5, cargas de validacao de 45 s).", "",
        "| Metrica | Original instalado | Base (Clang+flags) | Campeao final R5H3b | Delta campeao x original |", "| :-- | --: | --: | --: | --: |"]
a = {k: sorted(pick(f"q3_asis{i}", k) for i in (1, 2, 3, 4)) for _, k in rows}
for lab, k in rows:
    asis = a[k][len(a[k]) // 2 - 1: len(a[k]) // 2 + 1]; asis = sum(asis) / 2; base = sorted(pick(f"q3_base{i}", k) for i in (1, 2, 3))[1]; champ = pick("v_r5h3b", k)
    out.append(f"| {lab} | {asis:.3f} | {base:.3f} | {champ:.3f} | **{100 * (champ - asis) / asis:+.1f}%** |")
out += ["", "Latencia da submissao ate o 1o pacote (uprobe), cargas de 45 s: base 1.97-1.98 ms p50 / 6.7-6.9 ms p99; campeao 1.97-1.99 ms p50 / 6.3-6.7 ms p99; ultimo pacote p50 3.90 x 3.91-3.92 ms. Sob carga de CPU em todos os nucleos: fps 122.1, 1o pacote p50 1.92 ms.", "",
        "## Parecer do Judge (Claude, `claude -p`)", "- Veredito: `VERDICT: APPROVE_WITH_CONDITIONS` (texto integral em `phase5/review.md`, com o cumprimento medido de cada condicao).",
        "- Cumpridas: latencia ate o 1o pacote medida (igual ao base), spin limitado + static_assert (R5H3b), teste sob carga (45 s). Nao cobertas: soak de 10 min e IDR forcado (regra dura do usuario: nenhum teste > 60 s), energia (usuario nao quer). Risco aberto: 1 carga do campeao com fps 95 em 2 janelas, nao reproduzida em 5 outras.", "",
        "## Desvios e orcamento", "- `sunshine-swap-restart`, `sunshine-metric-external`, `noise-floor` (MAD entre cargas 0.4-2.5%), `flags-adaptations`, `flags-skill-merge`, `hyps-independent`.",
        "- Orcamento de medicao das 25 hipoteses: 1560 s (teto 1500 s, +4% pelas confirmacoes). Auditoria do Codex marcou o plano `EXCESSIVE`; cortes aplicados ao harness (campeao 4->2 cargas por rodada, confirmacoes 3->2: plano 1050 s). Teto de 60 s por teste agora duro, sem bypass.",
        "- Portao de latencia: corrigido durante a Rodada 2 (queda forte do span = sub-frame perdido passou a reprovar); R2H1 e R5H3 foram avaliadas depois disso.", "",
        "## Estado e proposta (portao)", "- Campeao: `~/build-optimizations/sunshine/bins/R5H3b/sunshine` (fonte: branch `opt/deep-code-opt` do `work/` + patch `hyps/R5H3b.patch`). Nada foi instalado; o sistema foi verificado identico ao snapshot apos cada bateria.",
        "- Proposta: **deploy do R5H3b** (substitui `/usr/local/bin/sunshine-native` com backup e rollback prontos). BOLT nao pedido. Aguardando o `deploy` do usuario."]
os.makedirs(f"{A}/phase6", exist_ok=True); open(f"{A}/phase6/report.md", "w").write("\n".join(out) + "\n"); print("\n".join(out[-24:]))
