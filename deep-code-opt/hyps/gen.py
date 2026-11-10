#!/usr/bin/env python3
"""gen.py: gera hyps/<ID>.patch (contra work/ HEAD, so src/nvenc/nvenc_base.cpp) + hyps/meta.json (alvo, gargalo, evidencia, intervencao)."""
import difflib, json, os, subprocess
W = "/home/tcfialho/build-optimizations/sunshine"; F = "src/nvenc/nvenc_base.cpp"
base = subprocess.run(["git", "-C", f"{W}/work", "show", f"HEAD:{F}"], capture_output=True, text=True, check=True).stdout

HELPERS = '''#include "src/utility.h"

// deep-code-opt helpers (hipoteses de espera do NVENC)
#include <immintrin.h>
#include <sys/prctl.h>
#include <time.h>
#include <cstring>
namespace {
  inline void relax_n(int n) {
    for (int i = 0; i < n; ++i) {
      _mm_pause();
    }
  }
  inline void nap_ns(long ns) {
    static thread_local bool slack_set = [] {
      prctl(PR_SET_TIMERSLACK, 1UL, 0UL, 0UL, 0UL);
      return true;
    }();
    (void) slack_set;
    timespec ts {0, ns};
    clock_nanosleep(CLOCK_MONOTONIC, 0, &ts, nullptr);
  }
}  // namespace
'''
BUSY = '''      if (status == NV_ENC_ERR_LOCK_BUSY || status == NV_ENC_ERR_ENCODER_BUSY) {
        std::this_thread::yield();
        continue;
      }
'''
TAIL = '''      std::this_thread::yield();
    }
  }

  bool nvenc_base::invalidate_ref_frames'''
HEAD = '''    for (;;) {
      NV_ENC_LOCK_BITSTREAM lock_bitstream = {.version = NV_ENC_LOCK_BITSTREAM_VER};
      lock_bitstream.outputBitstream = output_bitstream;
      lock_bitstream.doNotWait = 1;
      lock_bitstream.sliceOffsets = slice_offsets.data();

'''
BYTES = "    uint32_t bytes_sent = 0;\n"
HWCMT = "      // hwEncodeStatus: 1 while slices are still being encoded, 2 once the whole frame is done\n"
VEC = "        std::vector<uint8_t> block {data_pointer + bytes_sent, data_pointer + block_end};\n"
BES = "        const uint32_t block_end_slice = (blocks_sent + 1) * slices / block_count;\n"
LASTB = "        const bool last_block = blocks_sent + 1 == block_count;\n"
FAIL = "      if (nvenc_failed(status)) {\n"
EMPTY = "        if (block.empty()) {\n"
MAXL = "        block_end = std::max(block_end, bytes_sent);\n"

def busy(body): return ("busy", BUSY, "      if (status == NV_ENC_ERR_LOCK_BUSY || status == NV_ENC_ERR_ENCODER_BUSY) {\n" + body + "        continue;\n      }\n")

H = {}  # id -> (meta, [(old, new), ...])
def add(i, target, bottleneck, intervention, edits): H[i] = ({"id": i, "kind": "code", "target": target, "bottleneck": bottleneck, "evidence": EVID, "intervention": intervention}, edits)
EVID = "perf call-graph (session::video, base): __sched_yield 46.2% inclusivo (syscall+schedule) chamado de encode_frame_in_blocks nvenc_base.cpp:858-863; libnvidia-encode+0x2751e 12.0% self; sched_yield 1.97M/s"
POLL = "src/nvenc/nvenc_base.cpp:858 (encode_frame_in_blocks, ramo LOCK_BUSY)"
TL = "src/nvenc/nvenc_base.cpp:915 (encode_frame_in_blocks, yield apos frame incompleto)"
# R1: eliminar o syscall do poll
add("R1H1", POLL, "syscall sched_yield a ~2M/s no poll de nvEncLockBitstream", "ramo LOCK_BUSY: 16x PAUSE em vez de yield (sem syscall)", [(BUSY, busy("        relax_n(16);\n")[2])])
add("R1H2", POLL, "syscall sched_yield no poll", "PAUSE x8 por poll; yield so a cada 64 polls (spin adaptativo)", [(BUSY, busy("        static thread_local unsigned spins = 0;\n        if (++spins < 64) {\n          relax_n(8);\n        } else {\n          spins = 0;\n          std::this_thread::yield();\n        }\n")[2])])
add("R1H3", POLL, "syscall sched_yield no poll", "yield so a cada 8o poll vazio, PAUSE nos demais", [(BUSY, busy("        static thread_local unsigned spins = 0;\n        if ((++spins & 7u) == 0) {\n          std::this_thread::yield();\n        } else {\n          relax_n(8);\n        }\n")[2])])
add("R1H4", TL, "yield apos lock OK com frame incompleto (espera pela proxima fatia)", "linha 915: 16x PAUSE em vez de yield", [(TAIL, "      relax_n(16);\n    }\n  }\n\n  bool nvenc_base::invalidate_ref_frames")])
add("R1H5", "src/nvenc/nvenc_base.cpp:855-862 (init de NV_ENC_LOCK_BITSTREAM por iteracao)", "struct de ~1.5 KB reinicializada a cada poll (~2M/s)", "hoist da inicializacao do NV_ENC_LOCK_BITSTREAM para fora do for(;;)", [(HEAD, "    NV_ENC_LOCK_BITSTREAM lock_bitstream = {.version = NV_ENC_LOCK_BITSTREAM_VER};\n    lock_bitstream.outputBitstream = output_bitstream;\n    lock_bitstream.doNotWait = 1;\n    lock_bitstream.sliceOffsets = slice_offsets.data();\n    for (;;) {\n")])
# R2: espera por tempo
add("R2H1", POLL, "poll continuo queima CPU enquanto o NVENC codifica (~1.9 ms/frame)", "clock_nanosleep 5 us + PR_SET_TIMERSLACK=1 no ramo LOCK_BUSY", [(BUSY, busy("        nap_ns(5000);\n")[2])])
add("R2H2", POLL, "poll continuo queima CPU", "clock_nanosleep 15 us + timer slack 1 ns", [(BUSY, busy("        nap_ns(15000);\n")[2])])
add("R2H3", POLL, "poll antes da fatia poder estar pronta", "nap 20 us ate 60% do tempo-ate-1a-fatia (EWMA por thread), depois PAUSE", [
    (BYTES, BYTES + "    const auto wait_t0 = std::chrono::steady_clock::now();\n    static thread_local long ewma_ns = 600000;\n    bool first_ok = false;\n"),
    (BUSY, busy("        const auto el_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - wait_t0).count();\n        if (el_ns < ewma_ns * 6 / 10) {\n          nap_ns(20000);\n        } else {\n          relax_n(8);\n        }\n")[2]),
    (HWCMT, "      if (!first_ok) {\n        first_ok = true;\n        const auto el_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - wait_t0).count();\n        ewma_ns = (ewma_ns * 7 + el_ns) / 8;\n      }\n" + HWCMT)])
add("R2H4", POLL, "poll continuo queima CPU", "TPAUSE (WAITPKG) ~6000 ticks de TSC no ramo LOCK_BUSY", [(BUSY, busy("        _tpause(0, __rdtsc() + 6000);\n")[2])])
add("R2H5", "src/nvenc/nvenc_base.cpp:858 (doNotWait do 1o poll por frame)", "o 1o poll de cada frame sempre volta BUSY (~1 ms de espera ativa)", "1o lock de cada frame bloqueante (doNotWait=0), demais com doNotWait=1", [
    (BYTES, BYTES + "    bool first_poll = true;\n"),
    ("      lock_bitstream.doNotWait = 1;\n      lock_bitstream.sliceOffsets", "      lock_bitstream.doNotWait = first_poll ? 0 : 1;\n      first_poll = false;\n      lock_bitstream.sliceOffsets")])
# R3: memoria / L1D
add("R3H1", "src/nvenc/nvenc_base.cpp:888 (vector<uint8_t> block por fatia)", "alocacao+copia por fatia (mimalloc 1.4% + range-ctor)", "vector dimensionado + memcpy em vez do construtor por iteradores", [(VEC, "        const size_t blk_len = block_end - bytes_sent;\n        std::vector<uint8_t> block(blk_len);\n        if (blk_len) {\n          std::memcpy(block.data(), data_pointer + bytes_sent, blk_len);\n        }\n")])
add("R3H2", "src/nvenc/nvenc_base.cpp:880 (leitura do bitstream de saida)", "cache-miss na 1a leitura do bitstream devolvido pelo driver", "__builtin_prefetch do inicio do bloco antes da copia", [(LASTB, "        __builtin_prefetch(data_pointer + bytes_sent, 0, 3);\n" + LASTB)])
add("R3H3", "src/nvenc/nvenc_base.cpp:874 (divisao por iteracao)", "divisao inteira (blocks_sent+1)*slices/block_count a cada poll/bloco", "tabela de limites por bloco calculada uma vez antes do laco", [
    (BYTES, BYTES + "    uint32_t block_end_tbl[MAX_OUTPUT_BLOCKS] = {};\n    for (uint32_t bi = 0; bi < block_count; ++bi) {\n      block_end_tbl[bi] = (bi + 1) * slices / block_count;\n    }\n"),
    (BES, "        const uint32_t block_end_slice = block_end_tbl[blocks_sent];\n")])
add("R3H4", "src/nvenc/nvenc_base.cpp:856 (NV_ENC_LOCK_BITSTREAM na pilha)", "struct de ~1.5 KB sem alinhamento de linha (pode cruzar 25 linhas de cache)", "alignas(64) no NV_ENC_LOCK_BITSTREAM", [("      NV_ENC_LOCK_BITSTREAM lock_bitstream = {.version = NV_ENC_LOCK_BITSTREAM_VER};\n      lock_bitstream.outputBitstream = output_bitstream;\n      lock_bitstream.doNotWait = 1;", "      alignas(64) NV_ENC_LOCK_BITSTREAM lock_bitstream = {.version = NV_ENC_LOCK_BITSTREAM_VER};\n      lock_bitstream.outputBitstream = output_bitstream;\n      lock_bitstream.doNotWait = 1;")])
add("R3H5", "src/nvenc/nvenc_base.cpp:891 (std::max por bloco)", "max via chamada generica por bloco", "forma com ternario (cmov) em vez de std::max", [(MAXL, "        block_end = block_end < bytes_sent ? bytes_sent : block_end;\n")])
# R4: branches
add("R4H1", POLL, "ramo LOCK_BUSY e o caminho quente, preditor pode errar a saida", "__builtin_expect(busy, 1)", [(BUSY, "      if (__builtin_expect(status == NV_ENC_ERR_LOCK_BUSY || status == NV_ENC_ERR_ENCODER_BUSY, 1)) {\n        std::this_thread::yield();\n        continue;\n      }\n")])
add("R4H2", POLL, "ramo LOCK_BUSY e o caminho quente", "[[likely]] C++20 no ramo LOCK_BUSY", [(BUSY, "      if (status == NV_ENC_ERR_LOCK_BUSY || status == NV_ENC_ERR_ENCODER_BUSY) [[likely]] {\n        std::this_thread::yield();\n        continue;\n      }\n")])
add("R4H3", "src/nvenc/nvenc_base.cpp:866 (nvenc_failed)", "chamada nvenc_failed no caminho nao-erro", "__builtin_expect(nvenc_failed(status), 0)", [(FAIL, "      if (__builtin_expect(nvenc_failed(status), 0)) {\n")])
add("R4H4", "src/nvenc/nvenc_base.cpp:870-915 (lock OK sem fatia nova)", "lock OK com nenhuma fatia nova repete todo o processamento do bloco", "se !complete e numSlices igual ao anterior: unlock + yield sem entrar no laco de blocos", [
    (BYTES, BYTES + "    uint32_t seen_slices = 0;\n"),
    ("      const bool complete = lock_bitstream.hwEncodeStatus == 2;\n", "      const bool complete = lock_bitstream.hwEncodeStatus == 2;\n      if (!complete && lock_bitstream.numSlices == seen_slices) {\n        if (nvenc_failed(nvenc->nvEncUnlockBitstream(encoder, lock_bitstream.outputBitstream))) {\n          BOOST_LOG(error) << \"NvEnc: NvEncUnlockBitstream() failed: \" << last_nvenc_error_string;\n        }\n        std::this_thread::yield();\n        continue;\n      }\n      seen_slices = lock_bitstream.numSlices;\n")])
add("R4H5", "src/nvenc/nvenc_base.cpp:895 (bloco vazio)", "ramo block.empty() quase nunca tomado", "__builtin_expect(block.empty(), 0)", [(EMPTY, "        if (__builtin_expect(block.empty(), 0)) {\n")])

os.makedirs(f"{W}/hyps", exist_ok=True); meta = {}
for i, (m, edits) in H.items():
    txt = base.replace('#include "src/utility.h"\n', HELPERS, 1)
    for old, new in edits:
        assert txt.count(old) == 1, (i, old[:60], txt.count(old))
        txt = txt.replace(old, new, 1)
    diff = "".join(difflib.unified_diff(base.splitlines(True), txt.splitlines(True), f"a/{F}", f"b/{F}"))
    open(f"{W}/hyps/{i}.patch", "w").write(diff); meta[i] = m
json.dump(meta, open(f"{W}/hyps/meta.json", "w"), indent=1, ensure_ascii=False)
print("patches:", sorted(meta))
