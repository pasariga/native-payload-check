"""Build a synthetic archive of ELF headers, not viable executables."""

import argparse
import struct
from pathlib import Path
from zipfile import ZipFile


def elf_header(machine: int) -> bytes:
    result = bytearray(64)
    result[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHI", result, 16, 3, machine, 1)
    return bytes(result)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ns = ap.parse_args()
    ns.out.mkdir(exist_ok=False)
    for archive, arch in (("correct.zip", 183), ("incorrect.zip", 62)):
        with ZipFile(ns.out / archive, "w") as writer:
            writer.writestr("bin/tool", elf_header(arch))


if __name__ == "__main__":
    main()
