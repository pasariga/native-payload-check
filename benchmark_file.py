"""Private incumbent control: share the manifest semantics, but classify with file."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter

from asset_arch import Incomplete, comparison, manifest, member

HERE = Path(__file__).resolve().parent
ROOT = HERE / "original"


def classify(text):
    if text.startswith("Mach-O"):
        fmt = "mach-o"
        arch = [a for a in ("x86_64", "arm64") if re.search(r"\b" + a + r"\b", text)]
        if "univers" in text and len(arch) != 2:
            raise Incomplete("not both expected universal slice names")
    elif text.startswith(("ELF ", "PE32")):
        fmt = "elf" if text.startswith("ELF ") else "pe"
        arch = (
            ["x86_64"]
            if "x86-64" in text
            else ["arm64"]
            if re.search(r"\b(aarch64|ARM64)\b", text)
            else []
        )
    else:
        raise Incomplete("unsupported file output")
    if not arch:
        raise Incomplete("unsupported CPU")
    return {"format": fmt, "architectures": sorted(arch)}


def run_libmagic(checks):
    rows = []
    written = 0
    for asset, name, fmt, arches in checks:
        path = ROOT / asset
        if not path.resolve().is_relative_to(ROOT.resolve()):
            raise Incomplete("asset outside root")
        with member(path, name) as (s, size), tempfile.NamedTemporaryFile() as temp:
            if name is not None:
                shutil.copyfileobj(s, temp)
                temp.flush()
                assert temp.tell() == size
                written += temp.tell()
            label = temp.name if name is not None else str(path)
            output = subprocess.run(
                ["file", "-b", "--", label],
                text=True,
                capture_output=True,
                check=True,
                env=dict(os.environ, LC_ALL="C"),
            ).stdout
        value = classify(output)
        rows.append(
            "match" if value == {"format": fmt, "architectures": arches} else "mismatch"
        )
    return rows, written


def main():
    manifest_files = ("real-manifest.json", "grafana-manifest.json")
    checks = [check for path in manifest_files for check in manifest(HERE / path)]
    for i in range(3):
        start = perf_counter()
        own = comparison(checks, ROOT)
        middle = perf_counter()
        rows, written = run_libmagic(checks)
        end = perf_counter()
        assert rows == [x["status"] for x in own["results"]]
        print(
            json.dumps(
                {
                    "pass_num": i + 1,
                    "own_seconds": round(middle - start, 3),
                    "file_seconds": round(end - middle, 3),
                    "file_temp_bytes": written,
                    "compared": len(checks),
                }
            )
        )


if __name__ == "__main__":
    main()
