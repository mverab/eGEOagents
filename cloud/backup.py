"""SQLite backups with a restore check.

``python -m cloud backup /data/backups`` writes ``cloud-YYYYMMDDTHHMMSSZ.sqlite3`` with
SQLite's online backup API (safe while the app and worker write), opens the copy and
runs ``PRAGMA integrity_check``, then keeps the newest ``keep`` files.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List, Optional

from .clock import utcnow

REQUIRED_TABLES = ("accounts", "projects", "prompts", "runs", "answers", "schema_migrations")


class BackupError(RuntimeError):
    pass


def verify(path: Path) -> None:
    """Raise BackupError unless ``path`` is a readable, intact copy of the app database."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise BackupError(f"integrity_check failed for {path.name}: {result}")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        missing = [t for t in REQUIRED_TABLES if t not in tables]
        if missing:
            raise BackupError(f"{path.name} lacks tables: {', '.join(missing)}")
    finally:
        conn.close()


def backup(db_path: str, dest_dir: str, keep: int = 14, stamp: Optional[str] = None) -> Path:
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    stamp = stamp or utcnow().strftime("%Y%m%dT%H%M%SZ")
    target = dest / f"cloud-{stamp}.sqlite3"
    partial = target.with_suffix(".partial")
    source = sqlite3.connect(db_path)
    copy = sqlite3.connect(str(partial))
    try:
        source.backup(copy)
        # The live database is in WAL mode; a backup is a single self-contained file.
        copy.execute("PRAGMA journal_mode = DELETE")
    finally:
        copy.close()
        source.close()
    verify(partial)
    partial.replace(target)
    prune(dest, keep)
    return target


def prune(dest: Path, keep: int) -> List[Path]:
    files = sorted(dest.glob("cloud-*.sqlite3"))
    removed = files[:-keep] if keep > 0 else []
    for path in removed:
        path.unlink()
    return removed
