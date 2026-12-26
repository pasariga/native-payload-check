import io
import json
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from asset_arch import Incomplete, header

ENTRY = Path(__file__).resolve().with_name("asset_arch.py")


def elf(machine=62, endian="<"):
    b = bytearray(64)
    b[:7] = b"\x7fELF" + bytes([2, 1 if endian == "<" else 2, 1])
    struct.pack_into(endian + "HHI", b, 16, 3, machine, 1)
    return bytes(b)


def macho(cpu):
    b = bytearray(32)
    b[:4] = b"\xcf\xfa\xed\xfe"
    struct.pack_into("<III", b, 4, cpu, 0, 2)
    return bytes(b)


def fat(advertised_2=0x0100000C):
    cpu1, cpu2 = 0x01000007, 0x0100000C
    return (
        b"\xca\xfe\xba\xbe"
        + struct.pack(">I", 2)
        + struct.pack(">IIIII", cpu1, 0, 48, 32, 0)
        + struct.pack(">IIIII", advertised_2, 0, 80, 32, 0)
        + macho(cpu1)
        + macho(cpu2)
    )


def pe():
    data = bytearray(156)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x40)
    data[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<H", data, 0x44, 0xAA64)
    struct.pack_into("<HHH", data, 0x54, 0x44, 2, 0x20B)
    return bytes(data)


def recognize(data):
    return header(io.BytesIO(data), len(data))


def check(asset, fmt, *arch, member=None):
    r = {"asset": asset, "format": fmt, "architectures": list(arch)}
    if member is not None:
        r["member"] = member
    return r


class StaticCase(unittest.TestCase):
    def test_elf_both_endiannesses(self):
        self.assertEqual(recognize(elf()), ("elf", {"x86_64"}))
        self.assertEqual(recognize(elf(183, ">")), ("elf", {"arm64"}))

    def test_ppc64_preserves_endianness(self):
        self.assertEqual(recognize(elf(21)), ("elf", {"ppc64le"}))
        self.assertEqual(recognize(elf(21, ">")), ("elf", {"ppc64"}))

    def test_s390x_only_64_bit_big_endian(self):
        self.assertEqual(recognize(elf(22, ">")), ("elf", {"s390x"}))
        with self.assertRaises(Incomplete):
            recognize(elf(22, "<"))
        for mach in (21, 22):
            with self.subTest(mach=mach), self.assertRaises(Incomplete):
                data = bytearray(elf(mach, ">"))
                data[4] = 1
                recognize(data)

    def test_pe_machine(self):
        self.assertEqual(recognize(pe()), ("pe", {"arm64"}))

    def test_macho_thin_fat(self):
        self.assertEqual(recognize(macho(0x0100000C)), ("mach-o", {"arm64"}))
        self.assertEqual(recognize(fat()), ("mach-o", {"x86_64", "arm64"}))

    def test_fat_wrong_slice_header_is_incomplete(self):
        with self.assertRaisesRegex(Incomplete, "member CPU"):
            recognize(fat(advertised_2=0x01000007))

    def test_fat_overlap(self):
        b = bytearray(fat())
        struct.pack_into(">I", b, 36, 56)
        with self.assertRaisesRegex(Incomplete, "overlapping"):
            recognize(b)

    def test_fat_truncated(self):
        with self.assertRaisesRegex(Incomplete, "invalid or overlapping"):
            recognize(fat()[:-2])

    def test_elf_class_mismatch(self):
        b = bytearray(elf())
        b[4] = 1
        with self.assertRaisesRegex(Incomplete, "unsupported ELF machine"):
            recognize(b)

    def test_unknown_file_is_not_a_pass(self):
        with self.assertRaisesRegex(Incomplete, "unrecognized"):
            recognize(b"#!/bin/sh\n")

    def test_high_offset_refused(self):
        h = bytearray(pe())
        struct.pack_into("<I", h, 0x3C, 300 * 1024**2)
        with self.assertRaisesRegex(Incomplete, "256 MiB"):
            recognize(h)


class CLITest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "binary").write_bytes(elf())
        with zipfile.ZipFile(self.base / "mix.zip", "w") as z:
            z.writestr("bin/one", elf())
            z.writestr("bin/two", fat())

    def run_cli(self, checks, code):
        manifest = self.base / "manifest.json"
        manifest.write_text(json.dumps({"schema": 1, "checks": checks}))
        r = subprocess.run(
            [sys.executable, ENTRY, manifest, self.base],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(r.returncode, code, (r.stdout, r.stderr))
        return json.loads(r.stdout)

    def test_explicit_scope(self):
        a, b = (
            check("mix.zip", "mach-o", "arm64", "x86_64", member="bin/two"),
            check("binary", "elf", "x86_64"),
        )
        self.assertEqual(self.run_cli([a, b], 0), self.run_cli([b, a], 0))

    def test_wrong_member_machine(self):
        result = self.run_cli([check("mix.zip", "elf", "arm64", member="bin/one")], 1)
        self.assertEqual(result["results"][0]["observed"]["architectures"], ["x86_64"])

    def test_extra_architecture_is_not_exact_match(self):
        self.run_cli([check("mix.zip", "mach-o", "arm64", member="bin/two")], 1)

    def test_incomplete_dominates(self):
        self.run_cli(
            [
                check("mix.zip", "elf", "arm64", member="bin/one"),
                check("missing", "elf", "x86_64"),
            ],
            2,
        )

    def test_tar_duplicate_member_incomplete(self):
        with tarfile.open(self.base / "dup.tgz", "w:gz") as tar:
            for n in ("bin/one", "./bin/one"):
                data = elf()
                info = tarfile.TarInfo(n)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        self.run_cli([check("dup.tgz", "elf", "x86_64", member="bin/one")], 2)

    def test_grouped_tar_retains_late_duplicate_and_missing(self):
        with tarfile.open(self.base / "many.tgz", "w:gz") as tar:
            for name, payload in [("./first", elf()), ("second", elf(183)),
                                  ("first", elf()), ("third", b"data")]:
                info = tarfile.TarInfo(name)
                info.size = len(payload)
                tar.addfile(info, io.BytesIO(payload))
        checks = [check("many.tgz", "elf", "arm64", member=name)
                  for name in ("third", "first", "second", "absent")]
        report = self.run_cli(checks, 2)
        individual = [self.run_cli([row], code)["results"][0]
                      for row, code in zip(checks, (2, 2, 0, 2))]
        self.assertEqual(report["results"], sorted(individual, key=lambda r: r["member"]))

    def test_valid_group_avoids_individual_member_reopen(self):
        from unittest.mock import patch
        import asset_arch
        with tarfile.open(self.base / "pair.tgz", "w:gz") as tar:
            for name, data in (("a", elf()), ("b", fat())):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        rows = iter([("pair.tgz", "a", "elf", ["x86_64"]),
                     ("pair.tgz", "b", "mach-o", ["arm64", "x86_64"])])
        with patch.object(asset_arch, "member", side_effect=AssertionError("extra scan")):
            report = asset_arch.comparison(rows, self.base)
        self.assertEqual(report["status"], "match")
        self.assertEqual(len(report["results"]), 2)

    def test_grouped_complete_index_caches_absent_and_duplicate(self):
        from unittest.mock import patch
        import asset_arch
        with tarfile.open(self.base / "pair.tgz", "w:gz") as tar:
            for name in ("present", "./present"):
                info = tarfile.TarInfo(name)
                info.size = 64
                tar.addfile(info, io.BytesIO(elf()))
        rows = [("pair.tgz", key, "elf", ["x86_64"]) for key in ("absent", "present")]
        with patch.object(asset_arch, "member", side_effect=AssertionError("extra scan")):
            report = asset_arch.comparison(rows, self.base)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual([r["error"] for r in report["results"]],
                         ["expected one regular member 'absent', found 0",
                          "expected one regular member 'present', found 2"])

    def test_architecture_and_format_differ(self):
        r = self.run_cli([check("binary", "pe", "arm64")], 1)
        self.assertEqual(r["results"][0]["observed"]["format"], "elf")

    def test_archive_format_differs(self):
        r = self.run_cli([check("mix.zip", "pe", "x86_64", member="bin/one")], 1)
        self.assertEqual(r["results"][0]["observed"]["format"], "elf")

    def test_grounded_required_manifest_members(self):
        self.run_cli([check("../binary", "elf", "x86_64")], 2)
        self.run_cli([], 2)
        self.run_cli([check("mix.zip", "elf", "x86_64", member="bin/missing")], 2)


if __name__ == "__main__":
    unittest.main()
