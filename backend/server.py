"""Runs the FastAPI app (uvicorn) in a background thread and stops it cleanly."""
from __future__ import annotations

import threading
import time


class BackgroundServer:
    def __init__(self, app, host: str = "127.0.0.1", port: int = 0):
        import uvicorn
        # log_config=None: do not touch stdout/stderr (they do not exist in a windowed .exe)
        self._server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_config=None, log_level="warning"))
        self._thread = threading.Thread(target=self._server.run, name="garmentflow-api", daemon=True)
        self.host = host
        self.port = port

    def start(self, timeout: float = 20.0) -> None:
        self._thread.start()
        deadline = time.time() + timeout
        while not self._server.started:
            if not self._thread.is_alive():
                raise RuntimeError("The backend server stopped during start-up (see logs/garment_flow.log).")
            if time.time() > deadline:
                raise RuntimeError("The backend server did not start within 20 seconds.")
            time.sleep(0.05)
        self.port = self._server.servers[0].sockets[0].getsockname()[1]

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def stop(self, timeout: float = 8.0) -> None:
        self._server.should_exit = True
        self._thread.join(timeout)
