"""Audit explicitly listed release payload architectures, without running or extracting them."""

from __future__ import annotations

import argparse
import json
import lzma
import stat
import struct
import tarfile
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

ELF_MACHINE = {
    3: ("x86", 1),
    62: ("x86_64", 2),
    183: ("arm64", 2),
    40: ("arm", 1),
    243: ("riscv64", 2),
}
MACH_CPU = {7: "x86", 0x01000007: "x86_64", 12: "arm", 0x0100000C: "arm64"}
PE_MACHINE = {0x014C: "x86", 0x8664: "x86_64", 0xAA64: "arm64"}
THIN = {
    b"\xce\xfa\xed\xfe": ("<", 28),
    b"\xfe\xed\xfa\xce": (">", 28),
    b"\xcf\xfa\xed\xfe": ("<", 32),
    b"\xfe\xed\xfa\xcf": (">", 32),
}
FAT = {
    b"\xca\xfe\xba\xbe": (">", False),
    b"\xbe\xba\xfe\xca": ("<", False),
    b"\xca\xfe\xba\xbf": (">", True),
    b"\xbf\xba\xfe\xca": ("<", True),
}
FORMATS = {"elf", "mach-o", "pe"}
MAX_OFFSET = 256 * 1024**2


class Incomplete(ValueError):
    pass


def at(file, offset, size):
    if offset < 0 or offset + size > MAX_OFFSET:
        raise Incomplete("header offset outside supported 256 MiB window")
    file.seek(offset)
    data = file.read(size)
    if len(data) != size:
        raise Incomplete("truncated native header")
    return data


def elf(file):
    ident = at(file, 0, 16)
    if ident[4] not in (1, 2) or ident[5] not in (1, 2) or ident[6] != 1:
        raise Incomplete("unsupported ELF identity")
    h = at(file, 0, {1: 52, 2: 64}[ident[4]])
    endian = {1: "<", 2: ">"}[ident[5]]
    kind, machine, version = struct.unpack_from(endian + "HHI", h, 16)
    if kind not in (2, 3) or version != 1:
        raise Incomplete("not a supported ELF executable/shared object")
    # EM_PPC64 is shared by two byte orders, unlike the Rust target names.
    if machine == 21 and ident[4] == 2:
        return "ppc64le" if ident[5] == 1 else "ppc64"
    # EM_S390 includes the 31-bit ABI; s390x is ELF64 big-endian only.
    if machine == 22 and ident[4] == 2 and ident[5] == 2:
        return "s390x"
    detected = ELF_MACHINE.get(machine)
    if detected is None or detected[1] != ident[4]:
        raise Incomplete(f"unsupported ELF machine {machine} for class {ident[4]}")
    return detected[0]


def pe(file):
    (offset,) = struct.unpack("<I", at(file, 0x3C, 4))
    if offset < 0x40:
        raise Incomplete("invalid PE header offset")
    head = at(file, offset, 26)
    if head[:4] != b"PE\0\0":
        raise Incomplete("missing PE signature")
    (machine,) = struct.unpack_from("<H", head, 4)
    optional_size, characteristics, magic = struct.unpack_from("<HHH", head, 20)
    detected = PE_MACHINE.get(machine)
    if (
        not detected
        or optional_size < 2
        or not characteristics & 2
        or magic != (0x10B if machine == 0x014C else 0x20B)
    ):
        raise Incomplete(f"unsupported PE machine {machine:#x} or optional header")
    at(file, offset, 24 + optional_size)
    return detected


def macho_thin(file, offset=0, size=None):
    endian, min_size = THIN[at(file, offset, 4)]
    if size is not None and size < min_size:
        raise Incomplete("truncated Mach-O slice")
    header = at(file, offset, min_size)
    cpu, _, kind = struct.unpack_from(endian + "III", header, 4)
    if kind not in (2, 6, 8) or (bool(cpu & 0x01000000) != (min_size == 32)):
        raise Incomplete("not a supported Mach-O executable/library")
    detected = MACH_CPU.get(cpu)
    if not detected:
        raise Incomplete(f"unsupported Mach-O CPU {cpu:#x}")
    return cpu, detected


def macho_fat(file, magic, size):
    endian, width = FAT[magic]
    (n,) = struct.unpack(endian + "I", at(file, 4, 4))
    if not 1 <= n <= 16:
        raise Incomplete("unsupported universal Mach-O slice count")
    layout = struct.Struct(endian + ("IIQQII" if width else "IIIII"))
    table_end = 8 + n * layout.size
    table = at(file, 8, table_end - 8)
    slices = list(layout.iter_unpack(table))
    prev = table_end
    detected = set()
    for cpu, _, off, length, *_ in sorted(slices, key=lambda row: row[2]):
        if off < prev or length < 4 or off + length > size:
            raise Incomplete("invalid or overlapping universal Mach-O slices")
        actual, arch = macho_thin(file, off, length)
        if cpu != actual:
            raise Incomplete("Mach-O member CPU differs from universal table")
        prev = off + length
        detected.add(arch)
    return detected


def header(file, size):
    sig = at(file, 0, 4)
    if sig == b"\x7fELF":
        return "elf", {elf(file)}
    if sig.startswith(b"MZ"):
        return "pe", {pe(file)}
    if sig in THIN:
        return "mach-o", {macho_thin(file)[1]}
    if sig in FAT:
        return "mach-o", macho_fat(file, sig, size)
    raise Incomplete("unrecognized executable header")


def relative(s):
    if not isinstance(s, str) or not s or "\\" in s or "\x00" in s:
        raise Incomplete("expected a relative POSIX path")
    p = PurePosixPath(s)
    if (
        p.is_absolute()
        or str(p) != s
        or any(x in {"..", "."} for x in p.parts)
        or not p.parts
    ):
        raise Incomplete(f"expected canonical relative path: {s!r}")
    return s


@contextmanager
def member(archive, name):
    if name is None:
        with archive.open("rb") as stream:
            yield stream, archive.stat().st_size
    elif archive.name.endswith((".tar.gz", ".tgz", ".tar")):
        with tarfile.open(archive, "r:*") as tar:
            found = [x for x in tar.getmembers() if x.name.removeprefix("./") == name]
            if len(found) != 1 or not found[0].isfile():
                raise Incomplete(
                    f"expected one regular member {name!r}, found {len(found)}"
                )
            with tar.extractfile(found[0]) as stream:
                yield stream, found[0].size
    elif archive.name.endswith((".zip", ".nupkg", ".mcpb", ".node-package")):
        with zipfile.ZipFile(archive) as zip:
            found = [x for x in zip.infolist() if x.filename.removeprefix("./") == name]
            if (
                len(found) != 1
                or found[0].is_dir()
                or stat.S_ISLNK(found[0].external_attr >> 16)
            ):
                raise Incomplete(
                    f"expected one regular member {name!r}, found {len(found)}"
                )
            with zip.open(found[0]) as stream:
                yield stream, found[0].file_size
    else:
        raise Incomplete(f"unsupported archive {archive.name!r}")


def manifest(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or data.get("schema") != 1
        or not isinstance(data.get("checks"), list)
    ):
        raise Incomplete("expected manifest JSON {schema:1,checks:[...]}")
    checks = []
    seen = set()
    for row in data["checks"]:
        if not isinstance(row, dict) or set(row) - {
            "asset",
            "member",
            "format",
            "architectures",
        }:
            raise Incomplete("unknown check fields")
        asset = relative(row.get("asset"))
        name = relative(row["member"]) if "member" in row else None
        fmt = row.get("format")
        arches = row.get("architectures")
        if (
            not isinstance(fmt, str)
            or fmt not in FORMATS
            or not isinstance(arches, list)
            or not arches
            or any(
                not isinstance(a, str)
                or a not in {"x86", "x86_64", "arm", "arm64", "riscv64", "ppc64", "ppc64le", "s390x"}
                for a in arches
            )
            or len(set(arches)) != len(arches)
        ):
            raise Incomplete("expected format and exact declared architectures")
        ident = (asset, name or "")
        if ident in seen:
            raise Incomplete(f"duplicate check {ident!r}")
        seen.add(ident)
        checks.append((asset, name, fmt, sorted(arches)))
    if not checks:
        raise Incomplete("empty manifest")
    return sorted(checks, key=lambda x: (x[0], x[1] or ""))


INSPECTION_ERRORS = (
    ValueError,
    OSError,
    RuntimeError,
    LookupError,
    EOFError,
    zipfile.BadZipFile,
    tarfile.TarError,
    struct.error,
    lzma.LZMAError,
    zlib.error,
)


def _scan_tar(archive, names):
    """Fast path for a stable TAR with multiple selected regular members.

    Cache complete headers and definitive per-member errors. Uncertain rows fall back
    to member(), which owns user-visible error semantics. Finish the index
    scan even after all paths are seen, so later duplicates are not hidden.
    """
    observed = {}
    counts = {}
    try:
        with tarfile.open(archive, "r:*") as tar:
            for item in tar:
                name = item.name.removeprefix("./")
                if name not in names:
                    continue
                counts[name] = counts.get(name, 0) + 1
                if counts[name] == 1 and not item.isfile():
                    observed[name] = f"expected one regular member {name!r}, found 1"
                elif counts[name] == 1:
                    try:
                        with tar.extractfile(item) as f:
                            observed[name] = header(f, item.size)
                    except Incomplete as exc:
                        # Determinate header rejection (not an archive/index read error).
                        observed[name] = str(exc)
                    except INSPECTION_ERRORS:
                        pass
    except INSPECTION_ERRORS:
        return {}
    for name in names:
        n = counts.get(name, 0)
        if n != 1:
            observed[name] = f"expected one regular member {name!r}, found {n}"
    return observed


def comparison(checks, root):
    checks = list(checks)
    grouped = {}
    for asset, name, _, _ in checks:
        if name is not None and asset.endswith((".tar.gz", ".tgz", ".tar")):
            grouped.setdefault(asset, set()).add(name)
    cached = {}

    results = []
    for asset, name, fmt, arches in checks:
        r = {
            "asset": asset,
            "member": name,
            "expected": {"format": fmt, "architectures": arches},
        }
        try:
            file = root / asset
            if not file.resolve().is_relative_to(root.resolve()) or not file.is_file():
                raise Incomplete("asset missing or outside root")
            if asset not in cached and len(grouped.get(asset, ())) > 1:
                cached[asset] = _scan_tar(file, grouped[asset])
            existing = cached.get(asset, {}).get(name)
            if isinstance(existing, str):
                raise Incomplete(existing)
            if existing is None:
                with member(file, name) as (stream, size):
                    detected, machines = header(stream, size)
            else:
                detected, machines = existing
            r["observed"] = {"format": detected, "architectures": sorted(machines)}
            r["status"] = "match" if r["observed"] == r["expected"] else "mismatch"
        except INSPECTION_ERRORS as exc:
            r.update(status="incomplete", error=str(exc))
        results.append(r)
    states = {r["status"] for r in results}
    status = (
        "incomplete"
        if "incomplete" in states
        else "mismatch"
        if "mismatch" in states
        else "match"
    )
    return {"schema": 1, "status": status, "results": results}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--version", action="version", version="%(prog)s 0.2.0")
    ap.add_argument("manifest", type=Path)
    ap.add_argument("root", type=Path)
    ns = ap.parse_args()
    try:
        report = comparison(manifest(ns.manifest), ns.root)
    except (ValueError, OSError) as exc:
        report = {"schema": 1, "status": "incomplete", "error": str(exc)}
    print(json.dumps(report, indent=2, sort_keys=True))
    return {"match": 0, "mismatch": 1, "incomplete": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
