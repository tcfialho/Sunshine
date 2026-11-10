#!/bin/bash
# build.sh <id> [configure]  — compila o Sunshine do work/ (copia isolada do fonte) com templates/flags.env + CDSort.
# Saida: bins/<id>/sunshine (nao instalado; entra so por bind-mount via ab_load.sh). Log: logs/<id>.log
set -o pipefail
W=/home/tcfialho/build-optimizations/sunshine; ID=$1; B=$W/build-icpx; mkdir -p $W/logs $W/bins/$ID
[ -n "$ID" ] || { echo "uso: build.sh <id> [configure]"; exit 2; }
# --- flags.env INTEGRAL (copia literal, menos as omissoes registradas em phase2/adaptations.md) ---
export PATH=/opt/intel/oneapi/compiler/2026.0/bin:$PATH CC=/opt/intel/oneapi/compiler/2026.0/bin/icx CXX=/opt/intel/oneapi/compiler/2026.0/bin/icpx
CFLAGS="-march=native -mtune=native -mavx2 -mfma -O3 -pipe -flto=thin"
CFLAGS="$CFLAGS -mllvm -inline-threshold=1500"             # clang-bolt-opt (matriz unificada)
CFLAGS="$CFLAGS -fPIE -fno-direct-access-external-data -fno-plt -fno-semantic-interposition -falign-functions=32 -falign-loops=32"
CFLAGS="$CFLAGS -fno-stack-protector -fomit-frame-pointer"
CFLAGS="$CFLAGS -fno-math-errno -fno-trapping-math"
CFLAGS="$CFLAGS -ffast-math"                                 # clang-bolt-opt: fast-math por padrao; reverte so se houver defeito grosseiro (Portao 1)
CFLAGS="$CFLAGS -gline-tables-only -fdebug-info-for-profiling"
CXXFLAGS="$CFLAGS -fvisibility-inlines-hidden -fstrict-vtable-pointers"           # -fno-exceptions -fno-rtti OMITIDOS (Sunshine/Boost usam excecoes e RTTI)
LDFLAGS="-Wl,-O1 -Wl,--sort-common -Wl,--as-needed -Wl,-z,relro -Wl,-z,now -Wl,--hash-style=gnu"
LDFLAGS="$LDFLAGS -pie -fuse-ld=lld -flto=thin -Wl,--emit-relocs"
LDFLAGS="$LDFLAGS -Wl,-z,nopack-relative-relocs"
LDFLAGS="$LDFLAGS -Wl,-mllvm,-inline-threshold=1500"           # clang-bolt-opt
LDFLAGS="$LDFLAGS -Wl,--call-graph-profile-sort=cdsort"   # padrao da skill (etapa unica)
LDFLAGS="$LDFLAGS -Wl,--no-as-needed -lmimalloc"   # mimalloc igual ao As-Is; --no-as-needed segue valendo p/ as libs do CMake (lld descartava dav1d/swresample do ffmpeg estatico)
if [ "$2" = configure ] || [ ! -f $B/build.ninja ]; then
  rm -rf $B; cmake -S $W/work -B $B -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=/opt/intel/oneapi/compiler/2026.0/bin/icx -DCMAKE_CXX_COMPILER=/opt/intel/oneapi/compiler/2026.0/bin/icpx \
    -DCMAKE_C_FLAGS="$CFLAGS" -DCMAKE_CXX_FLAGS="$CXXFLAGS" \
    -DCMAKE_EXE_LINKER_FLAGS="$LDFLAGS" -DCMAKE_SHARED_LINKER_FLAGS="$LDFLAGS" \
    -DCMAKE_C_FLAGS_RELEASE="-DNDEBUG" -DCMAKE_CXX_FLAGS_RELEASE="-DNDEBUG" \
    -DCMAKE_CUDA_HOST_COMPILER=/usr/bin/gcc -DCMAKE_CUDA_ARCHITECTURES=89 -DCMAKE_CUDA_COMPILER=/opt/cuda/bin/nvcc \
    -DSUNSHINE_ASSETS_DIR=share/sunshine -DSUNSHINE_EXECUTABLE_PATH=/usr/local/bin/sunshine-native -DCMAKE_INSTALL_PREFIX=/usr \
    -DFFMPEG_PREPARED_BINARIES=$W/ffmpeg-prepared -DBUILD_DOCS=OFF -DBUILD_TESTS=OFF -DSUNSHINE_ENABLE_CUDA=ON -DSUNSHINE_ENABLE_DRM=ON -DSUNSHINE_ENABLE_KWIN=ON -DSUNSHINE_ENABLE_PORTAL=ON \
    -DSUNSHINE_ENABLE_TRAY=ON -DSUNSHINE_ENABLE_VAAPI=ON -DSUNSHINE_ENABLE_VULKAN=ON -DSUNSHINE_ENABLE_WAYLAND=ON -DSUNSHINE_ENABLE_X11=ON \
    > $W/logs/$ID.configure.log 2>&1 || { echo "configure falhou"; tail -15 $W/logs/$ID.configure.log; exit 3; }
fi
cmake --build $B -j14 > $W/logs/$ID.log 2>&1; rc=$?
echo "build rc=$rc"; [ $rc -eq 0 ] || { grep -a "error:" $W/logs/$ID.log | head -15; tail -5 $W/logs/$ID.log; exit $rc; }
cp $B/sunshine $W/bins/$ID/sunshine && chmod 755 $W/bins/$ID/sunshine
ldd $W/bins/$ID/sunshine | grep -q mimalloc && echo "mimalloc ok" || echo "ATENCAO: sem mimalloc"
readelf -S $W/bins/$ID/sunshine | grep -q '\.rela\.text' && echo "relocs ok" || echo "sem relocs"
sha256sum $W/bins/$ID/sunshine | cut -c1-16
