# native-payload-check

A local CLI that verifies an expected **format and exact CPU-family set** for
specified release files and archive members. Explicit contracts keep names and
roles separate: a filename is part of the claim, not the evidence. One
release may legitimately mix architectures (such as a multi-platform npm bundle)
or ship a universal Mach-O.

Try the standalone CLI locally:

```sh
python -m pip install .
python examples/generate_demo.py demo-artifacts
native-payload-check examples/correct.json demo-artifacts   # 0
native-payload-check examples/incorrect.json demo-artifacts # 1
```

The demo uses synthetic headers, not loadable binaries. In a CI gate, freeze
the manifest from the intended targets before the build; pass the artifacts to
the checker before upload. A check can target one raw file or a path *inside*
an archive. Unsupported installers need a build-stage contract over their payload;
do not inspect the wrapper in its place. For npm-style prebuilds, see the
[plan-derived final-package gate](docs/npm-prebuilds.md).

```sh
python -m unittest -v test_asset_arch.py
python fetch_real.py                  # optional; reads about 83 MB of public data
python compare_file.py                # actual libmagic file comparator
python asset_arch.py real-manifest.json original
# returns 1: the two historical failure cases reproduce
python fetch_real.py --grafana        # optional additional 97 MB real bundle
python asset_arch.py grafana-manifest.json original
# returns 0: the four native payload contracts match
```

Python 3.10+, standard library. The checker itself has no network access
and executes no binaries. It reads the specified member in zip and tar/gzip
archives without extracting it to a filesystem.
When a manifest selects several members of the same TAR, the checker groups
header reads during one archive traversal where possible. It still scans the
remaining index for duplicate names. Uncertain rows use the normal per-member
check; neither a universal single-pass bound nor a fixed speedup is guaranteed.
Raw native files with no
member field are supported. Reports are ordered by asset/member. Status/exit:
0 match, 1 measured mismatch, 2 missing/unsupported/incomplete
(incomplete dominates if both are observed).

An example check:

```json
{"schema":1,"checks":[{"asset":"tool-linux-arm64.tgz","member":"bin/tool","format":"elf","architectures":["arm64"]}]}
```

For napi-rs projects that publish one npm package per target, see the
[release-plan adapter and integration replay](docs/napi-rs.md).

## Real cases

| Input | Intended machine | Observation |
|---|---|---|
| [node-pty 1.2.0-beta.2](https://github.com/microsoft/node-pty/issues/860), Linux arm64 `pty.node` | arm64 | ELF x86-64 |
| [Z3 4.13.0](https://github.com/Z3Prover/z3/issues/7201) arm64/glibc zip, `z3` and `libz3.so` | arm64 | ELF x86-64 for both |
| Other five selected native modules of the same node-pty archive | Named OS/architecture | All matched ELF/Mach-O/PE and CPU |
| [Grafana MCP v2.10.0](https://github.com/grafana/mcp-grafana/releases/tag/v2.10.0) bundle, four statically selected launcher payloads | macOS universal, Linux arm64 and x86-64, Windows x86-64 | All four matched; universal Mach-O checks read both slice headers. No launcher was executed. |
| [rig v0.8.0](https://github.com/r-lib/rig/issues/334), current downloadable Linux tarballs | x86-64/arm64 respectively | Both matched. The assets now downloadable from the same tag are correctly labeled; do not present the historical report as a currently reproducible failure. |

GNU `file -b -` on the explicitly selected archive members reported the same
architecture in 14/14 checks (including the optional Grafana control). It already works well for inspection. What the
prototype adds is binding independent release expectations to specific member
paths, detecting missing/duplicate paths, expressing exact universal CPU sets
and returning a stable report/exit code in one command. It is not a replacement
for `file`, `readelf`, loader tests or package-manager validation. A same-manifest comparator (`benchmark_file.py`) agreed on all 14 real
checks. Its complete-file extraction strategy wrote about 429 MB of temporary
payloads per run, while this implementation reads from streams without
writing payload files. This is not a speed claim or a lower bound for all
pipelines. In a synthetic malformed universal binary, libmagic's output
shows two x86-64 table entries plus an arm64 inner header; a comparator that
merely searches for both CPU names can falsely pass. This CLI compares the
advertised CPU to the observed CPU in each slice, then checks the set. A repo that
already asserts its few payload targets using incumbent tools does not need this.

The two rig Windows installers both have Intel i386 **outer headers**. Their
names are about installation targets, not necessarily the stub's CPU. This
prototype does not inspect the executable inside an installer; those files
are not checks in `real-manifest.json`. Filename inference would misdiagnose
this case. An archive missing a required path fails as incomplete. An
undocumented extra member is out of scope, not evidence of an incomplete archive.

## What remains unknown

* It identifies CPU-family and format from structural headers, not full
  loader correctness / OS compatibility, minimum deployment target, libc,
  architecture feature extensions, component execution, file integrity or
  provenance. Mach-O CPU scope is not macOS vs iOS. No mixed/hybrid PE inference.
* Universal Mach-O checks include a real fat binary and synthetic mismatch,
  truncation and exact-set cases. The original 64 MiB header-offset window
  was insufficient for the real bundle: its second slice starts at byte
  70,074,368. The prototype now supports header reads up to 256 MiB.
  No PKG, installer, DMG or recursive unwrapping.
* Keep the input set to trusted build or public release artifacts. This is
  not a hardened archive scanner: the 256 MiB cap limits header offsets per native member, not total archive size
  or scan cost. In particular, `tarfile.getmembers` may scan/decompress the full
  tar. The tool is not a sandbox for untrusted or compression-heavy inputs
  and never runs the payload.
* Experiment proves repeated published problems and a compact CI gate, not
  independent adoption or a release recommendation. Next product test:
  try a real cross-platform release-plan integration with no guessing and
  measure whether it is simpler than that project's incumbent checks.
