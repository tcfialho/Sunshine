#!/usr/bin/env python3
"""audit_gate.py plan|ask|check — auditoria de orcamento de testes pelo Codex, a prova de alucinacao.
 plan  : GERA phase1/test_plan.md a partir dos arquivos reais (ab_load.sh, round.sh, hyps/, budget.log, decision_r*.json), com PLAN_SHA256 no fim. Nada escrito a mao.
 ask   : roda `codex exec -s read-only` com o plano; a resposta deve repetir o PLAN_SHA256 e terminar com VERDICT: LEAN|EXCESSIVE. Salva test_budget_audit.md (+ pid em audit.pid).
 check : confere POR CODIGO: plano recalculado == sha do plano; auditoria cita o mesmo sha; ultima linha `VERDICT: LEAN`; arquivo da auditoria mais novo que o plano;
         cada teste <= 60 s; total de medicao <= 1500 s. Sai com codigo 1 se qualquer item falhar (round.sh aborta)."""
import glob, hashlib, json, os, re, subprocess, sys, time
W = "/home/tcfialho/build-optimizations/sunshine"; A = os.path.expanduser("~/.claude/skill-runs/deep-code-opt-20261109-201524/artifacts/phase1")
PLAN, AUD = f"{A}/test_plan.md", f"{A}/test_budget_audit.md"
def facts():
    ab = open(f"{W}/ab_load.sh").read(); m = re.search(r"sun_measure\.py .*--windows (\d+) --secs (\d+) --warm (\d+)", ab)
    w, s, wu = (int(x) for x in m.groups()); per_test = w * (wu + s)
    hyps = sorted(os.path.basename(p)[:-6] for p in glob.glob(f"{W}/hyps/R[0-9]H[0-9].patch"))
    rounds = sorted({h[:2] for h in hyps}); loads_round = 5 + 2  # 5 hipoteses + 2 cargas do campeao (C0 e C1; ordem de round.sh)
    acc = 0
    for f in glob.glob(f"{W}/bench/results/decision_r*.json"):
        acc += sum(1 for v in json.load(open(f)).get("hyps", {}).values() if v.get("decision") == "ACEITA")
    used = sum(int(l.split()[1]) for l in open(f"{W}/budget.log") if len(l.split()) > 1) if os.path.exists(f"{W}/budget.log") else 0
    base_loads = len(rounds) * loads_round; conf_loads = acc * 2
    return {"windows": w, "secs": s, "warm": wu, "per_test_s": per_test, "hyps": len(hyps), "rounds": len(rounds), "loads_per_round": loads_round, "accepted": acc,
            "planned_s": (base_loads + conf_loads) * per_test, "measured_s": used}
def body():
    f = facts()
    return (f"# Plano de testes (GERADO por audit_gate.py a partir dos arquivos reais; nao editar)\n"
            f"- teste = 1 carga: {f['windows']} janelas x ({f['warm']} s aquecimento + {f['secs']} s medidos) = {f['per_test_s']} s por teste, dos quais {f['windows'] * f['secs']} s medidos e {f['windows'] * f['warm']} s de aquecimento (teto duro 60 s); preparacao (compilar, reiniciar servico, reconectar) fora da conta\n"
            f"- hipoteses em hyps/: {f['hyps']} em {f['rounds']} rodadas; por rodada {f['loads_per_round']} cargas (5 hipoteses + 2 cargas do campeao: C0 antes e C1 depois)\n"
            f"- confirmacoes: regra fixa de 2 cargas por hipotese aceita (candidata c1 e campeao cc)\n"
            f"- medicao PLANEJADA sem confirmacoes: {f['hyps'] and f['rounds'] * f['loads_per_round'] * f['per_test_s']} s; teto do conjunto: 1500 s (confirmacoes incluidas, conferido contra budget.log no check)\n")
def sha(t): return hashlib.sha256(t.encode()).hexdigest()
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "plan":
    b = body(); open(PLAN, "w").write(b + f"PLAN_SHA256: {sha(b)}\n"); print(b + f"PLAN_SHA256: {sha(b)}")
elif cmd == "ask":
    plan = open(PLAN).read(); psha = re.search(r"PLAN_SHA256: (\w{64})", plan).group(1)
    prompt = ("Audite o plano de testes abaixo (portugues, ate 15 linhas): ha teste demais, redundancia ou tempo perdido? Cortes concretos. "
              f"Repita EXATAMENTE a linha `PLAN_SHA256: {psha}` e termine com UMA linha final `VERDICT: LEAN` ou `VERDICT: EXCESSIVE`. Nao invente numeros: use so os do plano.\n\n" + plan)
    p = subprocess.Popen(["codex", "exec", "--skip-git-repo-check", "-s", "read-only", "-o", AUD, prompt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    open(f"{A}/audit.pid", "w").write(str(p.pid)); print("codex pid", p.pid); p.wait(); print("codex rc", p.returncode)
elif cmd == "check":
    err = []
    if not os.path.exists(PLAN) or not os.path.exists(AUD): sys.exit("AUDIT_GATE_FAIL: plano ou auditoria ausentes")
    plan, aud = open(PLAN).read(), open(AUD).read(); m = re.search(r"PLAN_SHA256: (\w{64})\s*$", plan)
    if not m or sha(body()) != m.group(1): err.append("plano nao bate com os arquivos reais (alterado/desatualizado): rode audit_gate.py plan e ask de novo")
    if not m or m.group(1) not in aud: err.append("auditoria nao cita o PLAN_SHA256 do plano atual")
    lines = [l.strip() for l in aud.splitlines() if l.strip()]
    if not lines or lines[-1] != "VERDICT: LEAN": err.append(f"veredito nao e LEAN (ultima linha: {lines[-1] if lines else 'vazio'})")
    if os.path.getmtime(AUD) < os.path.getmtime(PLAN): err.append("auditoria mais antiga que o plano")
    f = facts()
    if f["per_test_s"] > 60: err.append(f"teste de {f['per_test_s']} s > 60 s")
    if f["measured_s"] > 1500: err.append(f"medicao {f['measured_s']} s > 1500 s")
    if err: sys.exit("AUDIT_GATE_FAIL: " + "; ".join(err))
    print("AUDIT_GATE_OK")
else: sys.exit("uso: audit_gate.py plan|ask|check")
