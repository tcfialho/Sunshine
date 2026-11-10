# Shootout de compiladores (clang-bolt-opt, Fase 1.5): Clang 23 x Intel icpx 2026, mesmo fonte (campeao R5H3b) e mesmas flags
ABBA: clang_1, icpx_1, icpx_2, clang_2; 30 s por teste; binarios conferidos por sha256 (c4f97877... Clang, d40aa132... icpx).
CPU da thread de video: Clang 0.766 ms/frame, icpx 0.766 (-0.03%); rajada p50 1.550 x 1.550; gap p99 11.40 x 11.42 (+0.17%); fps 121.34 x 121.29.
Resultado: EMPATE. Vencedor = Clang 23 (ja e a base). icpx precisou de -fno-direct-access-external-data -fPIE -pie para linkar o Qt do tray (3 tentativas).
AutoFDO/SamplePGO: NAO feito (gargalo e espera por GPU, nao codigo de CPU); BOLT: nao pedido.
