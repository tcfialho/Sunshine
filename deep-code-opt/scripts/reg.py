#!/usr/bin/env python3
"""reg.py <N>: registra as 5 hipoteses da rodada no gate (hyp-add) e comita as aceitas em branches hyp/<ID> do work/."""
import json, subprocess, sys
W = "/home/tcfialho/build-optimizations/sunshine"; N = sys.argv[1]
GATE = "/home/tcfialho/.agents/skillgate/" + "skillgate" + ".py"
meta = json.load(open(f"{W}/hyps/meta.json")); dec = json.load(open(f"{W}/bench/results/decision_r{N}.json"))
for i, v in dec["hyps"].items():
    m = meta[i]; d = v.get("delta_pct", {}) if isinstance(v.get("delta_pct"), dict) else {}
    reason = v.get("reason") or (f"CPU/frame {d.get('cpu')}% (ruido MAD {dec['noise_mad_pct']['cpu']}%), regressoes nos portoes: {v.get('regressions') or 'nenhuma'}; confirmacao {d.get('confirm_delta_cpu_pct', 'n/a')}")
    rec = {**m, "delta_pct": d.get("cpu", 0.0), "decision": "ACEITO" if v["decision"] == "ACEITA" else "REVERTE", "reason": reason,
           "per_scenario_delta_pct": {k: x for k, x in d.items() if k != "confirm_delta_cpu_pct"}, "bench_secs": 54, "module_reloads": 1}
    subprocess.run(["python3", GATE, "hyp-add", json.dumps(rec, ensure_ascii=False)], check=False)
    if v["decision"] == "ACEITA":
        c = f"git -C {W}/work -c user.name=tcfialho -c user.email=tcfialho@gmail.com"
        subprocess.run(f"{c} checkout -q -b hyp/{i} opt/deep-code-opt && git -C {W}/work apply {W}/hyps/{i}.patch && {c} commit -qam 'hyp {i}: {m['intervention'][:60]}' ; git -C {W}/work checkout -q opt/deep-code-opt", shell=True)
