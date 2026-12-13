"""One copy of each app per computer: the calendar, the thinking card, Jude, the server.

Opening an app that is already open hands the request to the open one ("show
yourself", "ask this") and leaves. Two things make that hold on macOS, Linux
and Windows alike, whichever launcher was clicked:

- a FILE LOCK says who is the one. The kernel drops it when the process ends,
  so a crash or a `kill -9` never leaves an app that refuses to start, and two
  clicks at the same moment cannot both win (a socket alone let them).
- a LOCAL SOCKET carries the message to the one that holds it.

Per login, not per checkout: a second worktree's calendar is still a second
calendar. The lock files are under `~/.assistant_tools/run/`
(`MACALENDAR_RUN_DIR`; the tests point it at a scratch folder).
"""
from __future__ import annotations

import errno
import json
import logging
import os
import platform
import time

from assistant.model_protocol import _lock_nb

logger = logging.getLogger(__name__)

CALENDAR = "macalendar-calendar"
HUD = "macalendar-hud"
JUDE = "macalendar-jude"
SERVER = "macalendar-server-host"           # install/install.py knows this one too

#: How long a second copy waits for the first to answer: it may hold the lock
#: and not be listening yet, or be on its way out.
WAIT_SECONDS = 5.0


def _run_dir() -> str:
    return os.environ.get("MACALENDAR_RUN_DIR") or os.path.expanduser("~/.assistant_tools/run")


def _open_lock(name: str) -> int | None:
    try:
        os.makedirs(_run_dir(), exist_ok=True)
        return os.open(os.path.join(_run_dir(), f"{name}.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as exc:
        logger.warning("No lock file for %s (%s) — relying on its socket alone", name, exc)
        return None


def _take(fd: int) -> bool:
    try:
        _lock_nb(fd)
        return True
    except OSError as exc:
        if exc.errno in (errno.EAGAIN, errno.EACCES):
            return False
        logger.warning("This folder cannot lock files (%s) — relying on the socket alone", exc)
        return True


def _tell(name: str, payload: bytes) -> bool:
    """Hand `payload` to the copy listening on `name`; False when nobody is."""
    from PyQt6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(300):
        return False
    if payload:
        sock.write(payload)
        sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


def _parse(data: bytes) -> dict:
    """A message as a dict. Plain words are one too: the server's menu sends
    the card `show`, the installer sends the server `quit <folder>`."""
    text = data.decode(errors="replace").strip()
    try:
        msg = json.loads(text)
        if isinstance(msg, dict):
            return msg
    except ValueError:
        pass
    return {"do": text}


class Instance:
    """The one copy. Keep it for the life of the app."""

    def __init__(self, name: str, fd: int | None):
        from PyQt6.QtNetwork import QLocalServer
        self._fd = fd
        self._handler = None
        QLocalServer.removeServer(name)               # a stale socket from a crash
        self._server = QLocalServer()
        self._server.newConnection.connect(self._accept)
        if not self._server.listen(name):
            logger.warning("%s cannot listen (%s): opening it again will not bring it forward",
                           name, self._server.errorString())

    def on_message(self, handler) -> None:
        """`handler(message: dict)`; `message["do"]` is what is asked."""
        self._handler = handler

    def _accept(self) -> None:
        while (conn := self._server.nextPendingConnection()) is not None:
            # The whole message has arrived once the sender has hung up, which
            # can be before this connection is even picked up.
            conn.disconnected.connect(lambda c=conn: self._read(c))
            if conn.state() == conn.LocalSocketState.UnconnectedState:
                self._read(conn)

    def _read(self, conn) -> None:
        data = bytes(conn.readAll())
        conn.deleteLater()
        if data.strip() and self._handler is not None:
            self._handler(_parse(data))

    def release(self) -> None:
        """Stop being the one. A window app calls this as it starts to quit, so
        an app reopened straight after closing starts instead of talking to a
        copy that is leaving."""
        self._server.close()
        if self._fd is not None:
            os.close(self._fd)                        # closing drops the lock
            self._fd = None


def claim(name: str, do: str = "show", **extra) -> Instance | None:
    """Become the one copy of `name`, or tell the open one to `do` and return
    None — the caller then exits. An empty `do` only checks, and tells it
    nothing. Needs a QApplication."""
    payload = b""
    if do:
        # Wayland lets a window come forward only with the token the click
        # itself was given, and the click was given to THIS process.
        token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
        payload = json.dumps({"do": do, "token": token, **extra}).encode()
    fd = _open_lock(name)
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        mine = fd is None or _take(fd)
        # Asked even when the lock was free: a copy from before this file
        # existed (2026-12-11) listens without holding one.
        told = _tell(name, payload)
        if mine and not told:
            return Instance(name, fd)
        if told or time.monotonic() > deadline:
            logger.info("%s is already open%s", name, "" if told else " but did not answer")
            if fd is not None:
                os.close(fd)
            return None
        time.sleep(0.1)


def tell(name: str, message: dict) -> bool:
    """Hand `message` (a dict, `do` saying what is asked) to the open copy of
    `name` WITHOUT becoming it — `claim` would take the lock if nobody were
    listening, which is wrong for an app that only wants to talk to the
    calendar (the thinking card's "go to" buttons). False when none is open.
    Needs a QApplication."""
    return _tell(name, json.dumps(message).encode())


def activate_app() -> None:
    """An accessory app's windows open BEHIND the frontmost app on macOS."""
    if platform.system() != "Darwin":
        return
    try:
        import AppKit
        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    except Exception:                                 # noqa: BLE001 — best effort
        pass


def bring_forward(window, message: dict | None = None) -> None:
    """Put `window` in front, out of the Dock if minimised, its size kept."""
    from PyQt6.QtCore import Qt
    if window is None:
        return
    token = (message or {}).get("token")
    if token:
        os.environ["XDG_ACTIVATION_TOKEN"] = str(token)   # Qt reads it, once
    window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    window.show()
    activate_app()
    window.raise_()
    window.activateWindow()
