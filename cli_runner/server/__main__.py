"""Entry point: python -m cli_runner.server"""

from __future__ import annotations

import argparse
import os

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="cli-runner HTTP server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3456)
    parser.add_argument("--cwd", default=None, help="CLI working directory")
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if args.cwd:
        os.environ["CLI_RUNNER_CWD"] = os.path.abspath(args.cwd)

    uvicorn.run(
        "cli_runner.server.app:create_app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        factory=True,
    )


if __name__ == "__main__":
    main()
