On Windows we use msys2 and ucrt64 to compile.
You need to prefix commands with `C:\msys64\msys2_shell.cmd -defterm -here -no-start -ucrt64 -c`.

Prefix build directories with `cmake-build-`.

The test executable is named `test_sunshine` and will be located inside the `tests` directory within
the build directory.

The project uses gtest as a test framework.

When adding localization do not update any language other than `en`. This also means to exclude en-US or other variants.

Always add or update doxygen documentation.

The project requires that everything be documented in doxygen or the build will fail.

Primary doxygen comments should be done like so:

```cpp
  /**
   * @brief Describe the function, structure, etc.
   *
   * @param my_param Describe the parameter.
   * @return Describe the return.
   */
```

Inline doxygen comments should use `///< ...` instead of `/**< ... */`.

Always follow the style guidelines defined in .clang-format for c/c++ code.

Do not ever create issues or pull requests.
If asked to create an issue or pull request, do so in their fork instead of the LizardByte GitHub organization.
Never create an issue or pull request in the LizardByte GitHub organization.

Add or update tests for new or modified methods and code. Target 100% coverage on changed code.

---

## Linux Production Build, Post-Link Optimization (`BOLT-nosplit`) & End-to-End Telemetry

### 1. Canonical Toolchain & Compiler Flags (Base Pre-BOLT)
- **Repository & Branch:** `/home/tcfialho/build-optimizations/sunshine/work` (single unified branch `optimization`, tag `native-6cdb6ddf`).
- **Build Directory:** `/home/tcfialho/build-optimizations/sunshine-latency/build-bolt` (`Ninja` + `Clang 23` + `ThinLTO` + `ld.lld` + `libmimalloc` + `CUDA 89` + `FFMPEG_PREPARED_BINARIES`).
- **CFLAGS / CXXFLAGS:**
  ```text
  -march=native -mtune=native -mavx2 -mfma -O3 -pipe -flto=thin
  -mllvm -inline-threshold=1500
  -fno-plt -fno-semantic-interposition -falign-functions=32 -falign-loops=32
  -fno-math-errno -fno-trapping-math
  -gline-tables-only -fdebug-info-for-profiling
  -fvisibility-inlines-hidden -fstrict-vtable-pointers   # C++ only
  ```
- **LDFLAGS (BOLT-ready relocations, no `DT_RELR`):**
  ```text
  -Wl,-O3 -Wl,--sort-common -Wl,--as-needed -Wl,-z,relro -Wl,-z,now -Wl,--hash-style=gnu
  -fuse-ld=lld -flto=thin -Wl,-mllvm,-inline-threshold=1500
  -Wl,--emit-relocs -Wl,-z,nopack-relative-relocs
  -Wl,--no-as-needed -lmimalloc
  ```

### 2. Winning Post-Compilation Technique: `BOLT-nosplit` (`ext-tsp` + `cdsort`, NO cold-splitting)
- **Never reuse stale profiles across builds:** every `.perf.data` / `.fdata` must match the exact `Build-ID` and `SHA-256` of the freshly linked pre-BOLT binary, captured live during active streaming (`Artemis Tuned` connected on TV + `bench-load` 1080p120 motion video running fullscreen on the captured KMS output, threads pinned to P-cores `0-5,8-11`).
- **Why `-split-functions` / `-split-all-cold` and `AutoFDO` are NOT used:** Sunshine links ~28,730 functions (Boost, static FFmpeg, OpenSSL, ENet, Qt), while ~168 functions run every video frame. Cold-splitting exiles periodic paths (RTCP, KMS 3s image-pool trim, cursor updates, ENet control packets) to distant cold pages, causing iTLB/L2-i misses that spike `host_latency_p99` from `3.60 ms` to `~5.00 ms` (`+35%..+39%`).
- **Exact Winning Pipeline (`BOLT-nosplit`):**
  ```bash
  # 1. Capture fresh hardware LBR on P-cores during active Artemis + bench-load stream (45s)
  sudo perf record -F 20000 -e cpu_core/cycles/u -j any,u -p "$SUNSHINE_PID" -o fresh.perf.data -- sleep 45

  # 2. Convert LBR trace to BOLT .fdata (-strict=0 handles static FFmpeg/libstdc++ split fragments)
  perf2bolt -strict=0 -p fresh.perf.data -o fresh.fdata "$PRE_BOLT_BIN"

  # 3. Apply layout-only BOLT-nosplit (--jump-tables=none mandatory for PIE/ET_DYN PIC tables)
  llvm-bolt "$PRE_BOLT_BIN" -o sunshine.bolt-nosplit \
    --data fresh.fdata -strict=0 --jump-tables=none \
    -reorder-blocks=ext-tsp -reorder-functions=cdsort \
    -dyno-stats

  # 4. Delete profile artifacts immediately after generating/validating the binary
  rm -f fresh.perf.data fresh.fdata
  ```
- **Atomic Deployment (`/usr/local/bin/sunshine-native`):** always back up the previous binary, copy to `.new`, `chmod 755`, apply `sudo setcap cap_sys_admin,cap_sys_nice=p`, `mv -f` atomically, and restart `sunshine-after-login.service`.

### 3. End-to-End Benchmark Methodology & Metrics Used
All candidates are benchmarked in real paired `ABBA/BAAB` runs (`bench_compare.py --aa-json aa.json --module-reloads 1`, `<= 60s` per battery) via `harness_e2e.py` while streaming `bench-load` (`motion-1080p120.mkv`) at 1080p60 HEVC VA-API 20 Mbps (`river flip eventfd` KMS capture) to **Artemis Tuned (`com.limelight.tuned`)** on Fire TV Stick (`AFTKM`, `192.168.31.14:5555`):
- **Primary Metric (`lower`):** `frame_complete_ms = host_latency_mean_ms + burst_span_p50_ms` (total host KMS capture-to-last-UDP-packet-on-NIC time).
- **Sunshine Host & Raw Network Metrics (`AF_PACKET` + `SO_TIMESTAMPNS` on `wlan0` UDP `47998` + `perf stat` + `/proc/<pid>/task/*/schedstat`):**
  - `host_latency_mean_ms`, `host_latency_p95_ms`, `host_latency_p99_ms`: internal Sunshine capture+encode latency embedded in 0.1 ms units inside the first FEC RTP packet header of each frame (with Annex-B NAL start-code verification).
  - `burst_span_p50_ms`, `burst_span_p99_ms`: NIC transmit dispersion from first to last UDP packet of the same frame.
  - `frame_gap_p99_ms`, `host_fps`: inter-frame pacing stability.
  - `sunshine_cpu_ms_per_frame` (process `task-clock` / frame), `video_task_ms_per_frame` (`session::video`), `capture_task_ms_per_frame` (`video::capture` + `drm_worker` + `egl_worker`).
  - Hardware PMU on P-cores: `IPC` (`cpu_core/instructions/u` / `cpu_core/cycles/u`) and `branch-misses` per frame (`cpu_core/branch-misses/u`).
- **Artemis Client Metrics on TV (ADB `TunedControlReceiver` `RemoteStatsSession` + `schedstat` + `AudioFlinger`):**
  - `artemis_decode_ms` (`OMX.MTK.VIDEO.DECODER.HEVC` hardware decode latency), `artemis_handoff_ms` (RTP frame reassembly to MediaCodec input queue), `artemis_net_rtt_ms`, `artemis_e2e_est_ms` (`host + rtt/2 + handoff + decode`), `artemis_cpu_ms_per_frame`, `artemis_fps`, `artemis_net_drops_pct`, and `artemis_audio_underruns`.

### 4. Recorded Post-Link Shootout Results (`native-6cdb6ddf`, Fresh 45s LBR Profile: 27,480 samples / 833,631 brstack, 0% stale, 14.94% Sunshine DSO share, A/A MDE = 2.03%)

#### Summary Table (`clang-bolt-opt`)

| Variant | Técnica Aplicada | Size | `frame_complete_ms` (Med ± MAD) | Paired Delta % (± MAD %) | Generic PMU (`IPC` / `branch-misses`) | Verdict (`bench_compare.py`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **`Base-6cdb6ddf`** | Clang 23 + ThinLTO + LLD `-Wl,-O3` + `-inline-threshold=1500` + `mimalloc` (sem PGO/BOLT) | `112.8 MiB` | `2.7790 ± 0.0250 ms` | `BASELINE` | `IPC 0.889` / `3.61k/f` | **Referência** |
| **`BOLT-nosplit`** ⭐ *(instalada)* | LLVM BOLT `-reorder-blocks=ext-tsp -reorder-functions=cdsort` *(sem quebrar funções frias)* | **`41.6 MiB`** (`-63%`) | **`2.7567 ± 0.0142 ms`** | **`-1.29% (± 0.40%)`** | **`IPC 0.956` (`+7.5%`) / `3.28k/f` (`-9.2%`)** | **`TIE`** *(melhora consistente em tudo, abaixo do MDE de `2.03%`, **0 guardas regredidas**)* |
| **`BOLT-aggr`** | `BOLT-align` + `--icf=1 --peepholes=all --plt=hot` | `41.6 MiB` | `2.8074 ± 0.0427 ms` | `+0.12% (± 1.33%)` | `IPC 0.899` / `4.20k/f` | **`TIE`** *(maior queda de CPU `-7.28%`, mas `p99` host `+11.1%`)* |
| **`AutoFDO-cdsort`** | Clang SamplePGO (`-fprofile-sample-use`) + LLD `--call-graph-profile-sort=cdsort` | `107.0 MiB` | `2.7925 ± 0.0741 ms` | `+0.50% (± 3.54%)` | `IPC 0.899` / `4.00k/f` | **`REGRESSION`** *(`host_latency_p99` `+38.9%`: `3.60 → 5.00 ms`)* |
| **`BOLT-cdsort`** | `BOLT-nosplit` + `-split-functions -split-all-cold` | `41.6 MiB` | `2.8302 ± 0.0171 ms` | `+1.85% (± 1.58%)` | `IPC 0.905` / `3.65k/f` | **`REGRESSION`** *(`host_latency_p99` `+35.6%`: `3.60 → 4.95 ms`)* |
| **`BOLT-align`** | `BOLT-cdsort` + `-align-blocks` | `41.6 MiB` | `2.7538 ± 0.0099 ms` | `-0.86% (± 0.66%)` | `IPC 0.961` / `3.36k/f` | **`REGRESSION`** *(`artemis_decode_ms` oscilou `+7.04%` na janela)* |

#### Detailed Per-Metric Comparison (Sunshine Host + Raw Network + Artemis on Fire TV)

| Métrica | `Base-6cdb6ddf` | `BOLT-nosplit` ⭐ | `AutoFDO-cdsort` | `BOLT-cdsort` | `BOLT-align` | `BOLT-aggr` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Host `latency_mean` (ms)** | `2.755` | **`2.733` (`-1.21%`)** | `2.766` (`+0.40%`) | `2.805` (`+1.81%`) | **`2.729` (`-0.82%`)** | `2.782` (`+0.16%`) |
| **Host `p95` / `p99` (ms)** | `3.40` / `3.60` | **`3.40` / `3.60` (`0%`)** | `3.55` / `5.00` ⚠️ | `3.55` / `4.95` ⚠️ | **`3.35` / `3.65`** | `3.50` / `4.05` |
| **Rede `burst_span` p50 / p99 (ms)** | `0.026` / `0.051` | **`0.024` / `0.043` (`-10.2%`)** | `0.026` / `0.051` | `0.026` / `0.043` | `0.025` / `0.045` | `0.026` / `0.050` |
| **Sunshine CPU Total (`ms/frame`)** | `0.682` | `0.645` (`-3.58%`) | `0.646` (`-5.35%`) | `0.638` (`-6.83%`) | **`0.623` (`-6.01%`)** | `0.637` (`-7.28%`) |
| **Thread `session::video` (`ms/f`)** | `0.335` | `0.314` (`-3.05%`) | `0.316` (`-4.80%`) | `0.320` (`-2.15%`) | **`0.308` (`-5.30%`)** | `0.314` (`-8.44%`) |
| **Captura `kms+drm+egl` (`ms/f`)** | `0.094` | `0.094` (`-9.36%` mean) | `0.089` (`-7.07%`) | `0.087` (`-7.09%`) | `0.088` (`-5.50%`) | `0.089` (`-10.22%`) |
| **PMU `IPC` (instruções/ciclo)** | `0.889` | **`0.956` (`+7.5%`)** | `0.899` (`+1.1%`) | `0.905` (`+1.8%`) | **`0.961` (`+8.1%`)** | `0.899` (`+1.1%`) |
| **PMU `branch-misses` / frame** | `3.61k` | **`3.28k` (`-9.2%`)** | `4.00k` (`+10.8%`) | `3.65k` (`+1.1%`) | `3.36k` (`-6.9%`) | `4.20k` (`+16.2%`) |
| **Artemis `decode_ms` (TV)** | `3.947` | `3.742` (`-4.32%`) | `3.741` (`-3.10%`) | `3.615` (`-7.75%`) | `4.188` (`+7.04%` ⚠️) | `3.712` (`-4.89%`) |
| **Artemis `handoff_ms` (TV)** | `0.637` | **`0.595` (`-6.29%`)** | `0.612` (`-2.70%`) | `0.626` (`-2.52%`) | `0.659` (`+2.92%`) | `0.645` (`-0.97%`) |
| **Artemis `e2e_est_ms` (TV)** | `10.95` | `10.78` (`-1.25%`) | `10.78` (`+0.54%`) | `10.30` (`-6.58%`) | `11.11` (`+2.42%`) | `10.35` (`-4.62%`) |
| **FPS (Host / Artemis) & Drops** | `59.7` / `59.95` (`0%`) | `59.9` / `59.99` (`0%`) | `59.9` / `60.09` (`0%`) | `59.7` / `60.09` (`0%`) | `59.7` / `60.05` (`0%`) | `59.7` / `59.91` (`0%`) |
