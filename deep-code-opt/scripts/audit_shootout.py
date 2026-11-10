#!/usr/bin/env python3
"""audit_shootout.py ask|check: auditoria Codex (a prova de alucinacao) do plano do shootout de compiladores: plano gerado por codigo, hash amarrado, veredito checado por codigo."""
import hashlib, os, re, subprocess, sys
A = os.path.expanduser("~/.claude/skill-runs/deep-code-opt-20261109-201524/artifacts/phase2"); PLAN, AUD = f"{A}/shootout_plan.md", f"{A}/shootout_audit.md"
ORDER = ["clang_1", "icpx_1", "icpx_2", "clang_2"]; WIN, SECS, WARM = 2, 12, 3
def body(): return (f"# Plano do shootout de compiladores (GERADO por audit_shootout.py)\n- candidatos: Clang 23 (bins/R5H3b) x Intel icpx 2026 (bins/icpx_R5H3b), mesmo fonte e mesmas flags; ordem ABBA: {' '.join(ORDER)}\n"
                    f"- cada teste: {WIN} janelas x ({WARM} s aquec. + {SECS} s medidos) = {WIN*(WARM+SECS)} s (teto duro 60 s); total de medicao {len(ORDER)*WIN*(WARM+SECS)} s\n- metrica: CPU da thread de video por frame + portoes de latencia; decisao: diferenca > 2xMAD (ruido 0.4%)\n")
sha = lambda t: hashlib.sha256(t.encode()).hexdigest()
if sys.argv[1] == "ask":
    b = body(); h = sha(b); open(PLAN, "w").write(b + f"PLAN_SHA256: {h}\n")
    p = (f"Audite o plano em portugues (ate 8 linhas): teste demais/redundante? Repita EXATAMENTE `PLAN_SHA256: {h}` e termine com UMA linha `VERDICT: LEAN` ou `VERDICT: EXCESSIVE`. So use numeros do plano.\n\n" + b)
    r = subprocess.run(["codex", "exec", "--skip-git-repo-check", "-s", "read-only", "-o", AUD, p], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120); print("codex rc", r.returncode)
else:
    plan, aud = open(PLAN).read(), open(AUD).read(); m = re.search(r"PLAN_SHA256: (\w{64})", plan); err = []
    if not m or sha(body()) != m.group(1): err.append("plano diferente do gerado")
    if not m or m.group(1) not in aud: err.append("auditoria nao cita o hash")
    l = [x.strip() for x in aud.splitlines() if x.strip()]
    if not l or l[-1] != "VERDICT: LEAN": err.append(f"veredito: {l[-1] if l else 'vazio'}")
    if WIN * (WARM + SECS) > 60: err.append("teste > 60 s")
    print("SHOOTOUT_AUDIT_OK" if not err else "SHOOTOUT_AUDIT_FAIL: " + "; ".join(err)); sys.exit(1 if err else 0)
