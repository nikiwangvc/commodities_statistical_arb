"""Verify retained research artifacts after the user's documented cleanup."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT/"research/cleanup_20261102.json"


def verify_recorded(expected, base=ROOT):
    """Accept only exact recorded removals/maintenance edits; retain run hashes."""
    cleanup=json.loads(RECORD.read_text()) if RECORD.exists() else {}
    removed=cleanup.get("removed_files",{})
    updated=cleanup.get("updated_code",{})
    for name,digest in expected.items():
        path=Path(base)/name
        relative=str(path.relative_to(ROOT))
        if not path.is_file():
            assert relative in removed, f"Unrecorded missing artifact: {relative}"
            assert removed[relative]["sha256"]==digest, f"Removal hash mismatch: {relative}"
            continue
        actual=hashlib.sha256(path.read_bytes()).hexdigest()
        if actual==digest:
            continue
        change=updated.get(relative,{})
        assert actual==change.get("after_sha256"), f"Changed retained artifact: {relative}"
        assert digest in change.get("previous_sha256",[]), f"Unknown prior version: {relative}"
