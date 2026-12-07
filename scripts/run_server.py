"""Launch the SafeSight AI backend + React UI server."""

from __future__ import annotations

import argparse
import os

import uvicorn

from safety_demo.server import create_app


def main() -> int:
    parser = argparse.ArgumentParser(description="Run SafeSight AI API + Dashboard server.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    args = parser.parse_args()

    app = create_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
