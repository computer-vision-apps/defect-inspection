"""Start the server. A non-loopback address is accepted only in the public demo mode.

    python -m backend.serve                       # http://127.0.0.1:8060, reachable only from this computer
    DEFECT_MODE=demo DEFECT_ALLOWED_HOSTS=bench.example.org DEFECT_HOST=0.0.0.0 python -m backend.serve
"""
import os
from collections.abc import Mapping

import uvicorn

from .settings import load_settings

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
DEFAULT_PORT = 8060


def resolve_bind(env: Mapping[str, str]) -> tuple[str, int]:
    host = env.get("DEFECT_HOST", "127.0.0.1")
    try:
        port = int(env.get("DEFECT_PORT", str(DEFAULT_PORT)))
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise SystemExit("DEFECT_PORT must be a number from 1 to 65535")
    if host not in LOOPBACK:
        try:
            demo = load_settings(env).demo
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        if not demo:
            raise SystemExit(f"Listening on {host} needs DEFECT_MODE=demo. Without it the app only accepts "
                             "connections from this computer.")
    return host, port


def main() -> None:
    host, port = resolve_bind(os.environ)
    uvicorn.run("backend.app:app", host=host, port=port, limit_concurrency=32, timeout_keep_alive=5,
                proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
