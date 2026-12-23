"""Stage a private synthetic npm package. Files are headers, not runnable."""

import argparse
import json
from pathlib import Path

from generate_demo import elf_header


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--mode", choices=("correct", "wrong", "missing"), default="correct"
    )
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False)
    metadata = {
        "name": "payload-gate-demo",
        "version": "0.0.0",
        "private": True,
        "files": ["prebuilds/"],
    }
    (args.out / "package.json").write_text(json.dumps(metadata) + "\n")
    for target, machine in (("linux-x64", 62), ("linux-arm64", 183)):
        if target == "linux-arm64" and args.mode == "missing":
            continue
        path = args.out / "prebuilds" / target / "addon.node"
        path.parent.mkdir(parents=True)
        payload = elf_header(62 if args.mode == "wrong" else machine)
        path.write_bytes(payload)


if __name__ == "__main__":
    main()
