#!/usr/bin/env python3
"""gen5.py: Rodada 5 (sintese). Patches contra o campeao (base + R2H3). Acrescenta ao hyps/meta.json."""
import difflib, json, subprocess
W = "/home/tcfialho/build-optimizations/sunshine"; F = "src/nvenc/nvenc_base.cpp"
base = subprocess.run(["git", "-C", f"{W}/work", "show", f"HEAD:{F}"], capture_output=True, text=True, check=True).stdout
NOW = "std::chrono::steady_clock::now()"
DUR = lambda ref: f"std::chrono::duration_cast<std::chrono::nanoseconds>({NOW} - {ref}).count()"
INIT_OLD = "    const auto wait_t0 = std::chrono::steady_clock::now();\n    static thread_local long ewma_ns = 600000;\n    bool first_ok = false;\n"
BUSY_OLD = f"""        const auto el_ns = {DUR('wait_t0')};
        if (el_ns < ewma_ns * 6 / 10) {{
          nap_ns(20000);
        }} else {{
          relax_n(8);
        }}
        continue;
"""
UPD_OLD = f"""      if (!first_ok) {{
        first_ok = true;
        const auto el_ns = {DUR('wait_t0')};
        ewma_ns = (ewma_ns * 7 + el_ns) / 8;
      }}
"""
TAIL_OLD = "      std::this_thread::yield();\n    }\n  }\n\n  bool nvenc_base::invalidate_ref_frames"
VEC = "        std::vector<uint8_t> block {data_pointer + bytes_sent, data_pointer + block_end};\n"
FAIL = "      if (nvenc_failed(status)) {\n"
HW = "      const bool complete = lock_bitstream.hwEncodeStatus == 2;\n"
BYTES_ANCHOR = INIT_OLD
EVID = "re-perfil do campeao (base+R2H3): espera ativa continua dominante; R2H3 (nap ate 60% do tempo-ate-1a-fatia) deu -1.28%/-1.49%/-3.12% sem perder o sub-frame; R2H5 (lock bloqueante) -92% CPU mas perde sub-frame (span -63%)"

def slice_edits(margin, nap, tail_nap):
    e = [(INIT_OLD, "    auto phase_t0 = " + NOW + ";\n    static thread_local long ewma_slice[MAX_OUTPUT_BLOCKS + 1] = {600000, 400000, 400000, 400000, 400000};\n    uint32_t seen_slices_n = 0;\n"),
         (BUSY_OLD, f"""        const auto el_ns = {DUR('phase_t0')};
        if (el_ns < ewma_slice[blocks_sent < MAX_OUTPUT_BLOCKS ? blocks_sent : MAX_OUTPUT_BLOCKS] * {margin} / 100) {{
          nap_ns({nap});
        }} else {{
          relax_n(8);
        }}
        continue;
"""),
         (UPD_OLD, f"""      if (lock_bitstream.numSlices > seen_slices_n) {{
        const auto now_t = {NOW};
        const auto el_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(now_t - phase_t0).count();
        const uint32_t idx = blocks_sent < MAX_OUTPUT_BLOCKS ? blocks_sent : MAX_OUTPUT_BLOCKS;
        ewma_slice[idx] = (ewma_slice[idx] * 7 + el_ns) / 8;
        phase_t0 = now_t;
        seen_slices_n = lock_bitstream.numSlices;
      }}
""")]
    if tail_nap:
        e.append((TAIL_OLD, f"""      {{
        const auto el_t = {DUR('phase_t0')};
        if (el_t < ewma_slice[blocks_sent < MAX_OUTPUT_BLOCKS ? blocks_sent : MAX_OUTPUT_BLOCKS] * {margin} / 100) {{
          nap_ns({nap});
        }} else {{
          std::this_thread::yield();
        }}
      }}
    }}
  }}

  bool nvenc_base::invalidate_ref_frames"""))
    return e

H = {
 "R5H1": ("src/nvenc/nvenc_base.cpp:886-895 (ramo LOCK_BUSY, campeao R2H3)", "R2H3 so poupa CPU ate a 1a fatia; as fatias 2-4 continuam em espera ativa", "EWMA por indice de fatia (tempo da fatia anterior ate a proxima): nap 20 us ate 70% do previsto, depois PAUSE", slice_edits(70, 20000, False)),
 "R5H2": ("src/nvenc/nvenc_base.cpp:886-895 e :950", "idem, e o yield apos lock parcial segue consumindo", "EWMA por fatia, margem 85%, nap 20 us tambem no ramo parcial (linha 950)", slice_edits(85, 20000, True)),
 "R5H3": ("src/nvenc/nvenc_base.cpp:886-895 e :950", "idem, margem mais agressiva", "EWMA por fatia, margem 90%, nap 10 us (menor granularidade), tambem no ramo parcial", slice_edits(90, 10000, True)),
 "R5H4": ("src/nvenc/nvenc_base.cpp:888 + espera (R2H3 + R3H1)", "sintese: R3H1 deu -6.7% CPU (vetor+memcpy) mas piorou cauda isolado", "R2H3 (campeao) + memcpy em vez do ctor por iteradores", [(VEC, "        const size_t blk_len = block_end - bytes_sent;\n        std::vector<uint8_t> block(blk_len);\n        if (blk_len) {\n          std::memcpy(block.data(), data_pointer + bytes_sent, blk_len);\n        }\n")]),
 "R5H5": ("src/nvenc/nvenc_base.cpp:866,907 (R2H3 + R4H3 + R4H4)", "sintese dos empates individuais (R4H3 -0.86%, R4H4 +0.14%) sobre o campeao", "R2H3 + __builtin_expect no nvenc_failed + pular reprocessamento quando nao ha fatia nova", [
     (FAIL, "      if (__builtin_expect(nvenc_failed(status), 0)) {\n"),
     (INIT_OLD, INIT_OLD + "    uint32_t seen_slices = 0;\n"),
     (HW, HW + "      if (!complete && lock_bitstream.numSlices == seen_slices) {\n        if (nvenc_failed(nvenc->nvEncUnlockBitstream(encoder, lock_bitstream.outputBitstream))) {\n          BOOST_LOG(error) << \"NvEnc: NvEncUnlockBitstream() failed: \" << last_nvenc_error_string;\n        }\n        std::this_thread::yield();\n        continue;\n      }\n      seen_slices = lock_bitstream.numSlices;\n")]),
}
meta = json.load(open(f"{W}/hyps/meta.json"))
for i, (target, bott, interv, edits) in H.items():
    txt = base
    for old, new in edits:
        assert txt.count(old) == 1, (i, old[:70], txt.count(old)); txt = txt.replace(old, new, 1)
    open(f"{W}/hyps/{i}.patch", "w").write("".join(difflib.unified_diff(base.splitlines(True), txt.splitlines(True), f"a/{F}", f"b/{F}")))
    meta[i] = {"id": i, "kind": "code", "target": target, "bottleneck": bott, "evidence": EVID, "intervention": interv}
json.dump(meta, open(f"{W}/hyps/meta.json", "w"), indent=1, ensure_ascii=False)
print("ok", sorted(H))
