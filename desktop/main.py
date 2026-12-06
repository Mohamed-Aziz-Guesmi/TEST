"""Point d'entrée de l'application bureau Windows native Ordo (pywebview + Flask + React)."""

from __future__ import annotations

import socket
import sys
import threading
from pathlib import Path

import webview
from werkzeug.serving import make_server

DESKTOP_ROOT = Path(__file__).resolve().parent
DIST_DIR = DESKTOP_ROOT / "dist"
ICON_PATH = DESKTOP_ROOT / "assets" / "ordo.ico"

if str(DESKTOP_ROOT) not in sys.path:
    sys.path.insert(0, str(DESKTOP_ROOT))

from ro_desktop.server import PlanningService, create_app  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> int:
    if not (DIST_DIR / "index.html").is_file():
        raise SystemExit(
            f"Bundle frontend introuvable dans {DIST_DIR}. "
            "Exécutez `npm run build` dans desktop/frontend."
        )

    service = PlanningService()
    app = create_app(service=service, dist_dir=DIST_DIR)
    port = _free_port()
    server = make_server("127.0.0.1", port, app, threaded=True)

    server_thread = threading.Thread(target=server.serve_forever, daemon=True, name="ordo-flask")
    server_thread.start()

    try:
        # Correctif Windows : autoriser les téléchargements ZIP dans pywebview
        webview.settings["ALLOW_DOWNLOADS"] = True

        webview.create_window(
            title="Ordo",
            url=f"http://127.0.0.1:{port}",
            width=1366,
            height=768,
            min_size=(1024, 660),
            background_color="#F8FAFC",
        )
        start_kwargs: dict[str, object] = {"debug": False}
        if ICON_PATH.is_file():
            start_kwargs["icon"] = str(ICON_PATH)
        webview.start(**start_kwargs)
    finally:
        server.shutdown()
        service.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
