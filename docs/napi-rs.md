# Check native napi-rs publish staging

The napi-rs release layout may have one optional npm package per target. Use
the addon's locked CLI configuration as the contract, not a directory scan
of downloaded binaries. Place the check after artifact collection, before any
upload. From the addon's root (with its own dependencies installed):

```sh
# Checker checkout on disk; select an exact tested revision in CI.
node "$CHECKER/examples/napi-plan.cjs" --skip-wasi > native-plan.json
# Run the project's existing create-npm-dirs and artifacts commands.
# Check their staging directory, often ./npm.
python "$CHECKER/asset_arch.py" native-plan.json ./npm
```

The example resolves the addon's own `@napi-rs/cli` and calls its
`readNapiConfig` API (tested with 3.12.0). Use it with the standard
`<platformArchABI>/<binaryName>.<platformArchABI>.node` layout. Freeze the
plan **before** artifact collection. Omitting a CI build won't remove it from
the plan. Keep custom layouts or CLI versions under your own integration
tests; unknown targets fail instead of being silently filtered.
`--skip-wasi` explicitly excludes WASI, which is not a native object format.
It will not produce a successful empty manifest.

Node's `ppc64` label covers more than one byte order. The example uses the
Rust triple: `powerpc64le` expects 64-bit little-endian PowerPC, `powerpc64`
expects big-endian. `s390x` requires ELF64 big-endian, not 31-bit S/390.
Other names (such as ARM64) retain their CPU-family semantics. ELF headers
alone do **not** verify glibc vs musl, operating system, ABI or loadability.

## What the integration establishes

We locally replayed the [Snappy 7.4.4 publish staging
workflow](https://github.com/Brooooooklyn/snappy/blob/ff7411ac712ac12f8ca74b11cd5aea9882654c12/.github/workflows/CI.yaml)
using the CLI version in its yarn.lock and payloads from the 18 corresponding
npm registry packages, verified against their registry integrity fields.
All 17 native files matched the independent plan; the eighteenth target was
WASI. As a controlled negative, we placed the real PowerPC64LE bytes in the
S/390x input slot, keeping its expected name. The upstream artifacts command
and a local npm pack of the S/390x package still succeeded; the new gate
returned 1 and identified only that slot. The unmodified published Snappy
package was correct. No upstream installation or change is implied.

This is a staging check on already built inputs, not a rerun of the compiler
matrix, its runtime tests or a guarantee about bytes repacked later. Keep
loader tests; audit final archives separately if packing can change inputs.
