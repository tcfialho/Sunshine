#!/usr/bin/env python3
"""sun_measure.py NOME [--windows N] [--secs S] [--warm W]   (root; stream ativo; NAO altera nenhuma config)

Mede o Sunshine em execucao, so por fora (perf), sem instrumentar o binario:
  * ciclos de CPU (user+kernel, cpu_core + cpu_atom) POR FRAME por grupo de threads (comm):
      video=session::video (alvo)  capture=video::capture  send=stream::videoBr  ctrl=audio::encode+session::audio (controle)
  * frames = frameIndex distintos nos pacotes de video RTP (UDP src 47998, AF_PACKET com timestamp do kernel; nao precisa de tcpdump)
  * portao de nao-regressao (so por fora): intervalo entre frames (1o pacote), duracao da rajada do frame (1o->ultimo pacote ~ tempo de
    codificacao em fatias) e blocos; p50/p95/p99
  * sched_yield/s (diagnostico do laco de espera)
Cada janela = W s de aquecimento descartado + S s medidos. Saida: results/NOME.json
"""
import argparse, json, os, re, statistics as st, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); os.makedirs(f"{HERE}/results", exist_ok=True)
ap = argparse.ArgumentParser(); ap.add_argument("name"); ap.add_argument("--windows", type=int, default=3)
ap.add_argument("--secs", type=float, default=15); ap.add_argument("--warm", type=float, default=3); a = ap.parse_args()
GROUPS = {"video": ["session::video"], "capture": ["video::capture"], "send": ["stream::videoBr"], "ctrl": ["audio::encode", "session::audio"]}
import socket, struct, threading
class Capture:
    """AF_PACKET em wlan0: agrupa pacotes de video (UDP sport 47998) por frameIndex com timestamp do kernel."""
    def __init__(self, dev=None, sport=47998):
        self.dev = dev or sh("ip -o route get 192.168.31.14 2>/dev/null | grep -oP 'dev \\K\\S+'").stdout.strip() or "wlan0"
        self.sport = sport; self.run = False; self.pk = []; self.by = {}
    def start(self):
        self.s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(3)); self.s.bind((self.dev, 0))
        self.s.setsockopt(socket.SOL_SOCKET, 35, 1)  # SO_TIMESTAMPNS
        self.s.settimeout(0.2); self.run = True; self.t = threading.Thread(target=self.loop, daemon=True); self.t.start()
    def loop(self):
        while self.run:
            try: data, anc, _, _ = self.s.recvmsg(2048, 64)
            except socket.timeout: continue
            ts = None
            for lvl, typ, d in anc:
                if lvl == socket.SOL_SOCKET and typ == 35: sec, ns = struct.unpack("ll", d[:16]); ts = sec + ns / 1e9
            if ts is None or len(data) < 14 + 20 + 8 + 24 or data[12:14] != b"\x08\x00" or data[23] != 17: continue
            ihl = (data[14] & 15) * 4; u = 14 + ihl
            if struct.unpack("!H", data[u:u + 2])[0] != self.sport: continue
            pl = data[u + 8:]
            if len(pl) < 24: continue
            fidx = struct.unpack("<I", pl[20:24])[0]
            self.pk.append(ts); f = self.by.get(fidx)
            if f is None: self.by[fidx] = [ts, ts]
            else: f[1] = ts
    def stop(self): self.run = False; self.t.join(); self.s.close()
    def frames(self):
        v = sorted(self.by.values()); return v[1:-1] if len(v) > 4 else v
def sh(c, **k): return subprocess.run(c, shell=True, capture_output=True, text=True, **k)
def mad(x): m = st.median(x); return st.median([abs(v - m) for v in x])
def pctl(x, p):
    x = sorted(x); return x[min(len(x) - 1, int(p / 100 * len(x)))] if x else None
def threads():
    pid = int(sh("pgrep -x sunshine-native | head -1").stdout.strip())
    t = {}
    for tid in os.listdir(f"/proc/{pid}/task"):
        try: t.setdefault(open(f"/proc/{pid}/task/{tid}/comm").read().strip(), []).append(int(tid))
        except OSError: pass
    return pid, t
def temp(): return max(int(open(f).read()) for f in sh("ls /sys/class/thermal/thermal_zone*/temp").stdout.split()) / 1000
if a.windows * (a.warm + a.secs) > 60: sys.exit("REGRA DURA: nenhum teste pode ser projetado para durar mais de 60 s; sem excecao e sem bypass")
pid, th = threads()
if not th.get("session::video"): sys.exit("sem stream ativo (thread session::video ausente)")
out = {"name": a.name, "pid": pid, "exe_sha": sh(f"sha256sum /proc/{pid}/exe | cut -c1-16").stdout.strip(), "windows": []}
for w in range(a.windows):
    while temp() > 75: time.sleep(2)
    pid, th = threads()
    tids = ",".join(str(t) for g in GROUPS.values() for c in g for t in th.get(c, []))
    tmp = f"/tmp/sunm_{os.getpid()}.data"
    time.sleep(a.warm)
    cap = Capture(); cap.start()
    stat = sh(f"LC_ALL=C perf stat --no-scale -x, --per-thread -e cpu_core/cycles/,cpu_atom/cycles/,task-clock,syscalls:sys_enter_sched_yield -t {tids} -- sleep {a.secs}")
    cap.stop()
    cyc = {g: 0.0 for g in GROUPS}; tsk = {g: 0.0 for g in GROUPS}; yld = 0.0
    tid2g = {t: g for g, cs in GROUPS.items() for c in cs for t in th.get(c, [])}
    for line in stat.stderr.splitlines():
        f = line.split(",")
        if len(f) < 4 or not re.fullmatch(r"[\d.]+", f[1].strip()): continue
        m = re.match(r".*-(\d+)$", f[0]); tid = int(m.group(1)) if m else None
        ev = f[3]
        if "cycles" in ev and tid in tid2g: cyc[tid2g[tid]] += float(f[1])
        elif "task-clock" in ev and tid in tid2g: tsk[tid2g[tid]] += float(f[1])  # msec
        elif "sched_yield" in ev: yld += float(f[1])
    fr = cap.frames(); frames = len(fr)
    ts0 = [f[0] for f in fr]; spans = [(f[1] - f[0]) * 1000 for f in fr]
    gaps = [(ts0[i + 1] - ts0[i]) * 1000 for i in range(len(ts0) - 1)]
    first, span = gaps, spans; pk = cap.pk
    win = {"frames": frames, "fps": round(frames / a.secs, 2), "temp_c": round(temp(), 1), "sched_yield_per_s": round(yld / a.secs),
           "cycles_per_frame": {g: round(c / frames) if frames else None for g, c in cyc.items()},
           "task_ms_per_frame": {g: round(c / frames, 4) if frames else None for g, c in tsk.items()}, "busy_pct": {g: round(100 * c / (a.secs * 1000 * max(1, len([t for t in tid2g.values() if t == g]))), 2) for g, c in tsk.items()},
           "frame_gap_ms": {p: round(pctl(first, p), 3) for p in (50, 95, 99)} if first else None,
           "burst_span_ms": {p: round(pctl(span, p), 3) for p in (50, 95, 99)} if span else None, "net_pkts_per_s": round(len(pk) / a.secs)}
    out["windows"].append(win); print(json.dumps(win), flush=True)
def med(path):
    xs = [path(w) for w in out["windows"]]; xs = [x for x in xs if x is not None]
    return {"median": st.median(xs), "mad_pct": round(100 * mad(xs) / st.median(xs), 3) if xs and st.median(xs) else None, "n": len(xs)}
out["summary"] = {"video_task_ms_per_frame": med(lambda w: w["task_ms_per_frame"]["video"]), "video_busy_pct": med(lambda w: w["busy_pct"]["video"]), "ctrl_task_ms_per_frame": med(lambda w: w["task_ms_per_frame"]["ctrl"]), "video_cycles_per_frame": med(lambda w: w["cycles_per_frame"]["video"]), "ctrl_cycles_per_frame": med(lambda w: w["cycles_per_frame"]["ctrl"]),
                  "burst_span_p50_ms": med(lambda w: (w["burst_span_ms"] or {}).get(50)), "burst_span_p99_ms": med(lambda w: (w["burst_span_ms"] or {}).get(99)), "frame_gap_p99_ms": med(lambda w: (w["frame_gap_ms"] or {}).get(99)),
                  "fps": med(lambda w: w["fps"]), "sched_yield_per_s": med(lambda w: w["sched_yield_per_s"])}
json.dump(out, open(f"{HERE}/results/{a.name}.json", "w"), indent=1)
print("SUMMARY", json.dumps(out["summary"]))
