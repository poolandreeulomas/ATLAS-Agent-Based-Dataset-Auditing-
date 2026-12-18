"""Fetch only the CSV-based (non-PCAP) baseline files from Flood et al. (EuroS&P 2024).

Upstream repository: https://github.com/DataBadSmells/DataBadSmells (~1 GB total due to
compressed dataset archives in data/ and nb/data/). This script downloads only the small
Python source files, dataset metadata JSONs, and reference shell scripts (~70 KB total),
pinned to an exact commit SHA, into `upstream/` (which is gitignored because the upstream
repository does not include a LICENSE file).

Usage:
    python evaluation/baselines/flood_et_al/fetch_upstream.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = "DataBadSmells/DataBadSmells"
COMMIT_SHA = "88f3278a30ff3be33a49d072e53463ba2f800a09"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO}/{COMMIT_SHA}"

FILES_TO_FETCH = [
    "README.md",
    "requirements.txt",
    # Core CSV-only heuristic & metric modules (no PCAP dependencies)
    "src/__init__.py",
    "src/data_manip.py",
    "src/metrics.py",
    "src/ml.py",
    "src/netstats.py",
    "src/tests.py",
    "src/utils.py",
    # Reference metadata configs (core D01-D05 + CIC2018)
    "metadata/unsw/metadata.json",
    "metadata/cic/metadata.json",
    "metadata/bot/metadata.json",
    "metadata/ton/metadata.json",
    "metadata/cic2018/metadata.json",
    # Reference batch invocation scripts
    "scripts/UNSW_calculations.sh",
    "scripts/CIC17_calculations.sh",
    "scripts/BOT_calculations.sh",
    "scripts/TON_calculations.sh",
    "scripts/CIC18_calculations.sh",
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(dest_dir: Path, force: bool = False) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {
        "repository": f"https://github.com/{REPO}",
        "commit_sha": COMMIT_SHA,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "license_note": "No LICENSE file was present in upstream at this commit; upstream/ is gitignored.",
        "files": {},
    }
    file_records: dict[str, dict[str, object]] = {}

    for rel_path in FILES_TO_FETCH:
        out_path = dest_dir / rel_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if out_path.exists() and not force:
            data = out_path.read_bytes()
            status = "cached"
        else:
            url = f"{RAW_BASE}/{rel_path}"
            req = urllib.request.Request(url, headers={"User-Agent": "atlas-eval-fetch/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            out_path.write_bytes(data)
            status = "downloaded"
        file_records[rel_path] = {
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "status": status,
        }
        print(f"[{status:10s}] {rel_path} ({len(data):,} bytes)")

    manifest["files"] = file_records
    manifest_path = dest_dir / "FETCH_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\nDone. Manifest written to {manifest_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dest",
        type=Path,
        default=Path(__file__).resolve().parent / "upstream",
        help="Destination directory for verbatim upstream files (default: ./upstream)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download files even if they already exist locally",
    )
    args = parser.parse_args()
    try:
        fetch(args.dest, force=args.force)
    except Exception as exc:
        print(f"ERROR: failed to fetch upstream files: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
