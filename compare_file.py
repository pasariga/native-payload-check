"""Independent libmagic experiment: direct archive APIs, file's parser."""

import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

root = Path(__file__).parent
checks = json.loads((root / "real-manifest.json").read_text())["checks"]
for row in checks:
    path = root / "original" / row["asset"]
    name = row["member"]
    if path.name.endswith(".zip"):
        with zipfile.ZipFile(path) as archive, archive.open(name) as f:
            data = f.read(1024 * 1024)
    else:
        with tarfile.open(path) as archive, archive.extractfile(name) as f:
            data = f.read(1024 * 1024)
    result = subprocess.run(
        ["file", "-b", "-"], input=data, check=True, capture_output=True
    )
    print(f"{row['asset']}::{name}\t{result.stdout.decode().strip()}")
for path in sorted((root / "original" / "rig").glob("*.exe")):
    result = subprocess.run(
        ["file", "-b", path], text=True, check=True, capture_output=True
    )
    print(f"{path.name}\t{result.stdout.strip()}")


# Optional additional genuine universal binary control. libmagic is given the
# whole file so its second fat slice is not mistaken for a truncated sample.
grafana = root / "original/grafana/mcp-grafana_2.10.0.mcpb"
if grafana.is_file():
    import shutil
    import tempfile

    rows = json.loads((root / "grafana-manifest.json").read_text())["checks"]
    with zipfile.ZipFile(grafana) as archive:
        for row in rows:
            with (
                archive.open(row["member"]) as member,
                tempfile.NamedTemporaryFile() as temp,
            ):
                shutil.copyfileobj(member, temp)
                temp.flush()
                result = subprocess.run(
                    ["file", "-b", temp.name],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                print(f"{row['asset']}::{row['member']}\t{result.stdout.strip()}")
