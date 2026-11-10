# Revisao critica (Judge) — deep-code-opt, alvo Sunshine
Voce e o Judge independente. Responda em portugues, objetivo (<= 70 linhas), terminando com UMA linha `VERDICT: APPROVE`, `VERDICT: APPROVE_WITH_CONDITIONS` ou `VERDICT: BLOCKERS` (+ condicoes/blockers enumerados). Sem executar nada.

## Contexto
Sunshine (servidor de streaming), thread `session::video`, laco `nvenc_base::encode_frame_in_blocks` (nvenc_base.cpp) com `nvEncLockBitstream(doNotWait=1)` e `std::this_thread::yield()` (sub-frame: cada fatia enviada assim que pronta; stream real 1080p120 HEVC, 4 fatias, para um Fire Stick). Perf: `__sched_yield` = 46% inclusivo da thread (~2 M syscalls/s).
Campeao final = base (Clang 23 ThinLTO + flags.env + matriz clang-bolt-opt, empata com o binario instalado em GCC+BOLT: CPU -0.43%, ruido 0.37%) + R2H3 + R5H3 (diff abaixo, contra o fonte original).

## Metodologia
Metrica externa (perf + AF_PACKET, sem instrumentar o binario): CPU (task-clock) da thread de video por frame; portoes de latencia de saida: duracao da rajada do frame (1o->ultimo pacote) p50/p99, gap entre frames p99, fps; controle = threads de audio. Cada hipotese: 1 carga (2 janelas x 12 s, reinicio do servico + reconexao do Fire Stick fora da janela), campeao medido intercalado (C0 H1 H2 C1 H3 H4 C2 H5 C3); aceita se CPU <= -0.5% e > 2xMAD (ruido 0.3-0.5%), sem regressao nos portoes (alta > ruido; queda de span > 10% = sub-frame perdido), confirmada em 2 cargas extras contra o campeao.
Resultados: R1 (5 hip. PAUSE/yield): nenhuma aceita (R1H1 +37.7% CPU, -20% fps). R2: R2H3 aceita (-1.28%, conf. -1.49%/-3.12%); R2H5 (lock bloqueante) -92% CPU mas span -63% = sub-frame perdido, REVERTIDA. R3 (5 hip. memoria): nenhuma (R3H1 -6.7% mas p99 pior). R4 (5 hip. branches): nenhuma. R5 (sintese): R5H3 aceita: CPU -75.6% (conf. -74.7% / -74.5%), sched_yield/s -91%, span50 -1.0%, span99 -1.8%, gap99 -0.14%, fps 120.9 igual.
Limites conhecidos: nao ha timestamp de captura; a latencia ate o 1o pacote relativo a captura nao e medida diretamente (so cadencia e duracao da rajada). Orcamento de medicao: 1560 s (teto 1500 s, excedido em 4% pelas confirmacoes). Ruido A/A entre cargas 0.4-2.5% (noise-floor registrado).

## Perguntas
1. A mudanca (espera por previsao EWMA por indice de fatia, nap de 10 us com PR_SET_TIMERSLACK=1, margem 90%) pode ADICIONAR latencia por fatia ou piorar a cauda? Em que cenarios (IDR grande, bitrate alto, 4K, cena estatica, primeiro frame, troca de encoder, RFI)?
2. Corretude/ABI/memoria: `static thread_local`, `seen_slices_n`, indice `blocks_sent` vs numSlices, `clock_nanosleep`, uso de TPAUSE nao (so PAUSE/nap), unlock/lock, interacao com `async_event_handle` e outros caminhos (`encode_frame` nao muda).
3. Os portoes de nao-regressao cobrem o risco real? O que falta medir antes de instalar (ex.: latencia fim a fim no Fire Stick, perda de pacotes, jitter com carga de CPU)?
4. Algum ponto da metodologia invalida o resultado?
Filtre preciosismo teorico irrelevante para streaming.

## Diff final (campeao vs fonte original)
diff --git a/src/nvenc/nvenc_base.cpp b/src/nvenc/nvenc_base.cpp
index 70f28a5f3..eee1c9057 100644
--- a/src/nvenc/nvenc_base.cpp
+++ b/src/nvenc/nvenc_base.cpp
@@ -23,6 +23,28 @@
 #include "src/logging.h"
 #include "src/utility.h"
 
+// deep-code-opt helpers (hipoteses de espera do NVENC)
+#include <immintrin.h>
+#include <sys/prctl.h>
+#include <time.h>
+#include <cstring>
+namespace {
+  inline void relax_n(int n) {
+    for (int i = 0; i < n; ++i) {
+      _mm_pause();
+    }
+  }
+  inline void nap_ns(long ns) {
+    static thread_local bool slack_set = [] {
+      prctl(PR_SET_TIMERSLACK, 1UL, 0UL, 0UL, 0UL);
+      return true;
+    }();
+    (void) slack_set;
+    timespec ts {0, ns};
+    clock_nanosleep(CLOCK_MONOTONIC, 0, &ts, nullptr);
+  }
+}  // namespace
+
 namespace {
 
   using namespace NVENC_NAMESPACE;
@@ -851,6 +873,9 @@ namespace NVENC_NAMESPACE {
     const uint32_t block_count = std::min(slices, MAX_OUTPUT_BLOCKS);
     uint32_t blocks_sent = 0;
     uint32_t bytes_sent = 0;
+    auto phase_t0 = std::chrono::steady_clock::now();
+    static thread_local long ewma_slice[MAX_OUTPUT_BLOCKS + 1] = {600000, 400000, 400000, 400000, 400000};
+    uint32_t seen_slices_n = 0;
 
     for (;;) {
       NV_ENC_LOCK_BITSTREAM lock_bitstream = {.version = NV_ENC_LOCK_BITSTREAM_VER};
@@ -860,7 +885,12 @@ namespace NVENC_NAMESPACE {
 
       const auto status = nvenc->nvEncLockBitstream(encoder, &lock_bitstream);
       if (status == NV_ENC_ERR_LOCK_BUSY || status == NV_ENC_ERR_ENCODER_BUSY) {
-        std::this_thread::yield();
+        const auto el_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - phase_t0).count();
+        if (el_ns < ewma_slice[blocks_sent < MAX_OUTPUT_BLOCKS ? blocks_sent : MAX_OUTPUT_BLOCKS] * 90 / 100) {
+          nap_ns(10000);
+        } else {
+          relax_n(8);
+        }
         continue;
       }
       if (nvenc_failed(status)) {
@@ -868,6 +898,14 @@ namespace NVENC_NAMESPACE {
         return {};
       }
 
+      if (lock_bitstream.numSlices > seen_slices_n) {
+        const auto now_t = std::chrono::steady_clock::now();
+        const auto el_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(now_t - phase_t0).count();
+        const uint32_t idx = blocks_sent < MAX_OUTPUT_BLOCKS ? blocks_sent : MAX_OUTPUT_BLOCKS;
+        ewma_slice[idx] = (ewma_slice[idx] * 7 + el_ns) / 8;
+        phase_t0 = now_t;
+        seen_slices_n = lock_bitstream.numSlices;
+      }
       // hwEncodeStatus: 1 while slices are still being encoded, 2 once the whole frame is done
       const bool complete = lock_bitstream.hwEncodeStatus == 2;
       const auto *data_pointer = (const uint8_t *) lock_bitstream.bitstreamBufferPtr;
@@ -912,7 +950,14 @@ namespace NVENC_NAMESPACE {
         return {{}, output_timestamp, idr, after_rfi};
       }
 
-      std::this_thread::yield();
+      {
+        const auto el_t = std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - phase_t0).count();
+        if (el_t < ewma_slice[blocks_sent < MAX_OUTPUT_BLOCKS ? blocks_sent : MAX_OUTPUT_BLOCKS] * 90 / 100) {
+          nap_ns(10000);
+        } else {
+          std::this_thread::yield();
+        }
+      }
     }
   }
 
