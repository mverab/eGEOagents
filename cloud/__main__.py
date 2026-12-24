"""``python -m cloud`` runs the app with uvicorn (settings from the environment)."""
from __future__ import annotations

import logging
import os


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    uvicorn.run(
        "cloud.app:create_app",
        factory=True,
        host=os.environ.get("EGEO_CLOUD_HOST", "127.0.0.1"),
        port=int(os.environ.get("EGEO_CLOUD_PORT", "8000")),
        proxy_headers=True,
    )


if __name__ == "__main__":
    main()
