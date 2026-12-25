"""Entry points.

    python -m cloud [web]              serve the app with uvicorn
    python -m cloud worker             run the tracking worker loop
    python -m cloud backup DEST [N]    back up the database into DEST, keep N copies (default 14)
"""
from __future__ import annotations

import logging
import os
import sys
from typing import List, Optional


def _web() -> None:
    import uvicorn

    uvicorn.run(
        "cloud.app:create_app",
        factory=True,
        host=os.environ.get("EGEO_CLOUD_HOST", "127.0.0.1"),
        port=int(os.environ.get("EGEO_CLOUD_PORT", "8000")),
        proxy_headers=True,
    )


def _worker() -> None:
    from .runtime import serve_worker

    serve_worker()


def _backup(args: List[str]) -> None:
    from .backup import backup
    from .settings import Settings

    if not args:
        raise SystemExit("usage: python -m cloud backup DEST [KEEP]")
    keep = int(args[1]) if len(args) > 1 else 14
    path = backup(Settings.from_env().db_path, args[0], keep=keep)
    print(f"backup ok: {path}")


def main(argv: Optional[List[str]] = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    command = argv[0] if argv else "web"
    if command == "web":
        _web()
    elif command == "worker":
        _worker()
    elif command == "backup":
        _backup(argv[1:])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
