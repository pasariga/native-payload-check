# Gate a final npm tarball using the build plan

For npm packages that ship native addons in
`prebuilds/<node-platform>-<node-arch>/`, maintain the **target list** rather
than separately maintaining a manifest full of complete tar member paths.
The [example adapter](../examples/emit_npm_contract.py) combines a
[planned target list](../examples/npm-prebuild-plan.json) with a short
role list per operating system. It does not open the npm archive. Use your
actual loader convention and roles; packages that use a different layout
(e.g. one optional dependency per platform) need a different adapter.

1. Freeze the intended `target` set and per-platform roles from the
   project's build plan before examining the artifacts. Generate the
   plan JSON in a CI planning job if you already have a build matrix.
   Include only prebuilds intended for this **release channel**; targets
   intentionally using a source-build fallback are not missing prebuilds.
2. Prepare/build the package as usual, then make the final npm archive.
   Save the name from the pack step, not from a directory glob over older
   build outputs. Generate a contract whose role paths follow the npm tar
   layout, and run native-payload-check before upload.
3. Have the existing publish step use the very same audited archive.
   If it repacks from the checkout, the audit doesn't cover that second
   archive. This check does not replace ABI, dependency or smoke testing.

The adapter selects ELF/Mach-O/PE from the **planned operating system**
and the exact CPU-family from the **planned target**, not the actual
archive headers, which are what the checker independently validates.
If your loader authorizes a multi-architecture payload, express its full
allowed set explicitly instead of using this one-CPU-per-target example.

## Runnable, offline packaging example

This demo needs Python 3.10+, npm, and the already-installed
native-payload-check. From the project checkout, run:

```sh
python examples/stage_npm_demo.py demo-npm
mkdir demo-npm-artifacts
npm pack --offline --ignore-scripts --pack-destination demo-npm-artifacts ./demo-npm
python examples/emit_npm_contract.py examples/npm-prebuild-plan.json payload-gate-demo-0.0.0.tgz > demo-npm-contract.json
native-payload-check demo-npm-contract.json demo-npm-artifacts
```

The staging script makes a **private, synthetic** Node package containing
ELF headers, not loadable binaries. No scripts are run or published.
The checker returns `0` for two matching archived members. For a
controlled failure, choose new staging and artifact directories and
repeat with `python examples/stage_npm_demo.py OTHER_DIR --mode wrong`
or `--mode missing`. npm still packs the fixture, but the CLI returns
`1` (ARM package member contains an x86-64 header) or `2` (required ARM
package member missing). Thus a successful pack is not an architecture
assertion.

## Why the final archive matters

[The node-pty historical report](https://github.com/microsoft/node-pty/issues/860)
is a concrete example: a member was present in the expected Linux ARM
folder, but its actual ELF machine was x86-64. A local replay against
the six-target beta plan from
[node-pty's prebuild pipeline](https://github.com/microsoft/node-pty/blob/5727cd4fa21a94f6fd73a8e7e22b21bfce83d2da/pipelines/prebuilds.yml)
reproduced the issue on beta.2; the selected roles in beta.19 matched.
This is an example of a diagnostic, not an upstream deployment or an
assertion that older stable releases should ship identical prebuild sets.
