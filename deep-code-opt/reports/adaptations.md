# Adaptacoes de flags (Sunshine, executavel C++ — nao biblioteca)
- `-fno-exceptions -fno-rtti` OMITIDOS: Sunshine, Boost e libs usam excecoes e RTTI (dynamic_cast/typeid); build quebra. (request flags-adaptations)
- `-lmimalloc` ACRESCENTADO: igual ao As-Is (comparabilidade). `-Wl,--no-as-needed` no fim do LDFLAGS: lld descartava libs do ffmpeg estatico. (flags-adaptations / flags-skill-merge)
- `-Wl,--call-graph-profile-sort=cdsort`: padrao da skill.
- Matriz da skill clang-bolt-opt incorporada: `-mllvm -inline-threshold=1500` (compile e link), `-ffast-math`, `-fstrict-vtable-pointers` (request flags-skill-merge).
- Conflito resolvido a favor de deep-code-opt: `-Wl,-z,nopack-relative-relocs`.
- CUDA host compiler = gcc (nvcc nao aceita clang 23); FFmpeg preparado = o enxuto do build atual do usuario (`_deps/ffmpeg`), nao o do third-party.
