"""Turn an independent npm prebuild plan into native-payload-check input."""

import argparse
import json
from pathlib import Path, PurePosixPath

FORMATS = {"linux": "elf", "darwin": "mach-o", "win32": "pe"}
ARCHES = {"x64": "x86_64", "arm64": "arm64"}


def emit(plan, asset):
    if "/" in asset or "\\" in asset or not asset.endswith(".tgz"):
        raise ValueError("asset must be one npm .tgz basename")
    checks = []
    seen = set()
    if not isinstance(plan, dict) or set(plan) != {"targets", "roles"}:
        raise ValueError("expected targets and roles in the plan")
    for target in plan["targets"]:
        if set(target) != {"platform", "arch"}:
            raise ValueError("expected platform and arch in every target")
        platform, arch = target["platform"], target["arch"]
        if (platform, arch) in seen:
            raise ValueError(f"duplicate target {platform}/{arch}")
        seen.add((platform, arch))
        fmt, cpu = FORMATS[platform], ARCHES[arch]
        roles = plan["roles"][platform]
        if not isinstance(roles, list) or not roles or len(roles) != len(set(roles)):
            raise ValueError(f"expected unique nonempty roles for {platform}")
        for role in roles:
            path = PurePosixPath(role)
            if (
                path.is_absolute()
                or not path.parts
                or str(path) != role
                or ".." in path.parts
                or "\\" in role
            ):
                raise ValueError(f"expected a relative native payload role: {role!r}")
            checks.append(
                {
                    "asset": asset,
                    "member": f"package/prebuilds/{platform}-{arch}/{role}",
                    "format": fmt,
                    "architectures": [cpu],
                }
            )
    if not checks:
        raise ValueError("no planned prebuilds")
    return {"schema": 1, "checks": sorted(checks, key=lambda row: row["member"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("archive_basename")
    args = parser.parse_args()
    try:
        data = json.loads(args.plan.read_text(encoding="utf-8"))
        contract = emit(data, args.archive_basename)
    except (OSError, ValueError, TypeError, KeyError) as err:
        parser.exit(2, f"invalid prebuild plan: {str(err)!a}\n")
    print(json.dumps(contract, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
