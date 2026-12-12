"""The Windows desktop window (PySide6 + Qt WebEngine) that shows the web frontend."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox

log = logging.getLogger("garmentflow.desktop")
LOCAL_HOSTS = {"127.0.0.1", "localhost"}


class LocalPage(QWebEnginePage):
    """Keeps navigation inside our own backend; external links open in the normal browser."""

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        if url.scheme() in ("blob", "data", "about") or url.host() in LOCAL_HOSTS:
            return True
        QDesktopServices.openUrl(url)
        return False

    def javaScriptConsoleMessage(self, level, message, line, source) -> None:
        log.debug("JS console: %s (%s:%s)", message, source, line)


class MainWindow(QMainWindow):
    def __init__(self, url: str, icon_path: Path | None = None):
        super().__init__()
        self.setWindowTitle("GARMENT FLOW - Production Planning System")
        self.resize(1480, 920)
        self.setMinimumSize(1100, 700)
        if icon_path and icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.view = QWebEngineView(self)
        self.page = LocalPage(self.view.page().profile(), self.view)
        self.view.setPage(self.page)
        self.setCentralWidget(self.view)
        self.page.profile().downloadRequested.connect(self._on_download)
        QShortcut(QKeySequence("F5"), self, activated=self.view.reload)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.view.reload)
        self.view.load(QUrl(url))

    def _on_download(self, download: QWebEngineDownloadRequest) -> None:
        """Excel exports arrive as downloads: ask where to save them."""
        suggested = Path.home() / "Downloads" / download.downloadFileName()
        target, _ = QFileDialog.getSaveFileName(self, "Save file", str(suggested), "Excel workbook (*.xlsx);;All files (*)")
        if not target:
            download.cancel()
            return
        path = Path(target)
        download.setDownloadDirectory(str(path.parent))
        download.setDownloadFileName(path.name)
        download.stateChanged.connect(lambda state, p=path: self._download_state(state, p))
        download.accept()

    def _download_state(self, state, path: Path) -> None:
        if state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
            self.statusBar().showMessage(f"Saved: {path}", 8000)
            if QMessageBox.question(self, "File saved", f"Saved to:\n{path}\n\nOpen the containing folder?") == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        elif state == QWebEngineDownloadRequest.DownloadState.DownloadInterrupted:
            QMessageBox.warning(self, "Download failed", "The file could not be saved.")
