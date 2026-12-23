"""Download named, checksum-pinned public research fixtures. Never run them."""

import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).parent / "original"
# The first was cross-checked with npm integrity; rig hashes come from the
# official expanded assets page. Z3 is a local byte pin, not an upstream digest.
SAMPLES = {
    "node-pty/node-pty-1.2.0-beta.2.tgz": (
        "https://registry.npmjs.org/node-pty/-/node-pty-1.2.0-beta.2.tgz",
        "4537d0df2320e4cb3cceca62fc4c64e6d8952ff732f34c70ec1c97d2acde1e02",
    ),
    "rig/rig-linux-0.8.0.tar.gz": (
        "https://github.com/r-lib/rig/releases/download/v0.8.0/rig-linux-0.8.0.tar.gz",
        "89d8bb91de2d2fa4b2b91d991429e30d3594dec4713fdfb656461a8ce4470e9c",
    ),
    "rig/rig-linux-arm64-0.8.0.tar.gz": (
        "https://github.com/r-lib/rig/releases/download/v0.8.0/rig-linux-arm64-0.8.0.tar.gz",
        "62bbf8881594f2239e7306799bfdd8c4c0e90b93a368cf6288aa38d58cb3978a",
    ),
    "rig/rig-windows-0.8.0.exe": (
        "https://github.com/r-lib/rig/releases/download/v0.8.0/rig-windows-0.8.0.exe",
        "1de99a3906453c2e18848a587cfd752183e9cfaa2b7931f60c64c40f04489eab",
    ),
    "rig/rig-windows-arm64-0.8.0.exe": (
        "https://github.com/r-lib/rig/releases/download/v0.8.0/rig-windows-arm64-0.8.0.exe",
        "56eceb4754574435128199d13ff18cda2617058984d5d08c977fafee4e8e16ee",
    ),
    "z3/z3-4.13.0-arm64-glibc-2.35.zip": (
        "https://github.com/Z3Prover/z3/releases/download/z3-4.13.0/z3-4.13.0-arm64-glibc-2.35.zip",
        "50fae93d74689bc3460bec939273cf602a4c6f60a047f2a9cf48f609dc444d48",
    ),
}


def fetch(entry):
    name, (url, expected) = entry
    path = ROOT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with urlopen(url, timeout=60) as source:
            blob = source.read(110 * 1024**2 + 1)
        if len(blob) > 110 * 1024**2 or sha256(blob).hexdigest() != expected:
            raise ValueError(f"new bytes exceed budget or do not match fixture: {name}")
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp.write(blob)
        Path(temp.name).rename(path)
    blob = path.read_bytes()
    if sha256(blob).hexdigest() != expected:
        raise ValueError(f"cached fixture does not match pinned bytes: {name}")
    return {"asset": name, "url": url, "bytes": len(blob), "sha256": expected}


GRAFANA = {
    "grafana/mcp-grafana_2.10.0.mcpb": (
        "https://github.com/grafana/mcp-grafana/releases/download/v2.10.0/mcp-grafana_2.10.0.mcpb",
        "886461c34aaa8821c1d717fc18166c2d41bb51881a89d9c2ff8d614ac3daff3a",
    ),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--grafana", action="store_true", help="also fetch the 97 MiB MCP bundle"
    )
    include_grafana = parser.parse_args().grafana
    selected = SAMPLES | (GRAFANA if include_grafana else {})
    with ThreadPoolExecutor(4) as pool:
        report = list(pool.map(fetch, selected.items()))
    (ROOT / "evidence.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{len(report)} research fixtures matched pinned bytes")


if __name__ == "__main__":
    main()
