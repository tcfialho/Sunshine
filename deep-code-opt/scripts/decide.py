#!/usr/bin/env python3
"""decide.py <N> "<ids ok>" "<ordem de cargas>" [confirm]
Regra (skill): ACEITA se delta CPU/frame <= -0.5% e |delta| > 2xMAD (cargas do campeao na rodada), SEM regressao nos portoes
(burst_span p50/p99, frame_gap p99, fps: piora > 0.5% e > 2xMAD), com confirmacao independente (mesmo sinal e >= -0.5% na carga de confirmacao).
Referencia = media das cargas do campeao vizinhas (anterior e posterior na ordem). Resultado: bench/results/decision_r<N>.json"""
import json, os, statistics as st, sys
W = "/home/tcfialho/build-optimizations/sunshine"; N = sys.argv[1]; ids = sys.argv[2].split(); order = sys.argv[3].split(); confirm = len(sys.argv) > 4
R = lambda n: json.load(open(f"{W}/bench/results/{n}.json"))["summary"] if os.path.exists(f"{W}/bench/results/{n}.json") else None
M = {"cpu": lambda s: s["video_task_ms_per_frame"]["median"], "span50": lambda s: s["burst_span_p50_ms"]["median"], "span99": lambda s: s["burst_span_p99_ms"]["median"],
     "gap99": lambda s: s["frame_gap_p99_ms"]["median"], "fps": lambda s: s["fps"]["median"], "yield_s": lambda s: s["sched_yield_per_s"]["median"],
     "ctrl": lambda s: s["ctrl_task_ms_per_frame"]["median"]}
def mad(x): m = st.median(x); return st.median([abs(v - m) for v in x])
champs = [k for k in order if k.startswith("C")]; cv = {m: [f(R(f"r{N}_{k}")) for k in champs if R(f"r{N}_{k}")] for m, f in M.items()}
noise = {m: (100 * mad(v) / st.median(v) if len(v) > 2 and st.median(v) else 0.0) for m, v in cv.items()}
out = {"round": N, "champ_loads": champs, "champ_median": {m: st.median(v) for m, v in cv.items()}, "noise_mad_pct": {m: round(x, 3) for m, x in noise.items()}, "hyps": {}}
def ref(i):
    p = order.index(i); lo = [k for k in order[:p] if k.startswith("C")][-1:]; hi = [k for k in order[p + 1:] if k.startswith("C")][:1]
    return [k for k in lo + hi if R(f"r{N}_{k}")]
def delta(cand, refs, m):
    c = M[m](cand); r = st.mean([M[m](R(f"r{N}_{k}")) for k in refs]); return 100 * (c - r) / r
for i in ids:
    s = R(f"r{N}_{i}")
    if s is None: out["hyps"][i] = {"decision": "FALHA", "reason": "sem medicao (stream nao subiu / binario nao rodou)"}; continue
    refs = ref(i); d = {m: round(delta(s, refs, m), 3) for m in M}
    thr = lambda m: max(0.5, 2 * noise[m])
    reg = [m for m in ("span50", "span99") if d[m] > thr(m) or d[m] < -10] + [m for m in ("gap99",) if d[m] > thr(m)] + (["fps"] if d["fps"] < -0.5 else [])  # span: alta > ruido, ou queda > 10%: queda forte = sub-frame perdido (fatias juntas no fim do frame)
    gain = d["cpu"] <= -0.5 and abs(d["cpu"]) > 2 * noise["cpu"]
    dec = "ACEITA?" if gain and not reg else ("REGRESSAO" if reg else "EMPATE" if abs(d["cpu"]) <= max(0.5, 2 * noise["cpu"]) else ("PIOR" if d["cpu"] > 0 else "EMPATE"))
    if confirm and dec == "ACEITA?":
        a, b, cc = (R(f"r{N}_{i}_c1"), R(f"r{N}_{i}_c2"), R(f"r{N}_{i}_cc"))
        if a and cc:
            cref = M["cpu"](cc); dc = [100 * (M["cpu"](x) - cref) / cref for x in (a, b) if x]
            d["confirm_delta_cpu_pct"] = [round(x, 3) for x in dc]
            dec = "ACEITA" if all(x <= -0.5 for x in dc) else "REVERTE (nao confirmou)"
        else: dec = "REVERTE (sem confirmacao)"
    elif confirm and dec != "ACEITA?": dec = {"EMPATE": "REVERTE", "PIOR": "REVERTE", "REGRESSAO": "REVERTE"}.get(dec, dec)
    out["hyps"][i] = {"decision": dec, "delta_pct": d, "refs": refs, "regressions": reg}
    print(f"{i}: cpu {d['cpu']:+.2f}%  span50 {d['span50']:+.2f}% span99 {d['span99']:+.2f}% gap99 {d['gap99']:+.2f}% fps {d['fps']:+.2f}% yield/s {d['yield_s']:+.1f}% -> {dec}")
print("ruido (MAD% entre cargas do campeao):", out["noise_mad_pct"])
json.dump(out, open(f"{W}/bench/results/decision_r{N}.json", "w"), indent=1)
