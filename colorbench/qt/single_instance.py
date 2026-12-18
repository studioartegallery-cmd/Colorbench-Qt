# rev 1.1
"""
colorbench/qt/single_instance.py

Qt migration step 3. Only one ColorBench may use a given data folder. The
Flask version could not guarantee that: a second launch opened the database
(init_db, migrations, backups) BEFORE it found the port taken. Here the lock
is taken first, before anything touches the database.

  acquire()          True if this process now owns the data folder. Uses
                     QLockFile, so a lock left by a crashed process (its pid
                     no longer exists) is taken over automatically.
  notify_existing()  Ask the running instance to raise its window (a second
                     launch from the menu then simply shows the first one).
  listen(callback)   Owner side: call callback() whenever another launch asks.

Staleness is decided by whether the owning process still exists (checked on
Linux: a 1-hour-old lock of a live process is NOT taken over, a crashed
owner's lock is). Qt's additional age-based rule is switched off with
setStaleLockTime(0) as a precaution, so a healthy instance can never lose its
lock merely by being open for a long time.
"""

import hashlib
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket

LOCK_NAME = ".colorbench.lock"
RAISE_MESSAGE = b"raise\n"
QUIT_MESSAGE = b"quit\n"


class SingleInstance:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.lock = QLockFile(str(self.data_dir / LOCK_NAME))
        self.lock.setStaleLockTime(0)
        digest = hashlib.sha1(str(self.data_dir.resolve()).encode()).hexdigest()[:12]
        self.server_name = f"colorbench-{digest}"
        self._server = None
        self._callback = None
        self._quit_callback = None

    def acquire(self):
        return self.lock.tryLock(0)

    def holder(self):
        """(pid, hostname, appname) of the process holding the lock, or None."""
        info = self.lock.getLockInfo()           # PySide6: (pid, hostname, appname) or False
        return tuple(info) if info else None

    def release(self):
        if self._server is not None:
            self._server.close()
            self._server = None
        self.lock.unlock()

    def notify_existing(self, timeout_ms=1500):
        """True if the running instance acknowledged the request to raise its window."""
        return self._send(RAISE_MESSAGE, timeout_ms)

    def request_quit(self, timeout_ms=1500):
        """Ask the running instance to close itself (what "Stop ColorBench" does). True if it acknowledged."""
        return self._send(QUIT_MESSAGE, timeout_ms)

    def _send(self, message, timeout_ms):
        socket = QLocalSocket()
        socket.connectToServer(self.server_name)
        if not socket.waitForConnected(timeout_ms):
            return False
        socket.write(message)
        socket.flush()
        acknowledged = socket.waitForReadyRead(timeout_ms)
        socket.disconnectFromServer()
        return acknowledged

    def listen(self, callback, quit_callback=None):
        """Start answering other launches. Only call after acquire() succeeded:
        holding the lock proves any older socket file is a leftover."""
        self._callback = callback
        self._quit_callback = quit_callback
        QLocalServer.removeServer(self.server_name)
        self._server = QLocalServer()
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not self._server.listen(self.server_name):
            return False
        self._server.newConnection.connect(self._on_connection)
        return True

    def _on_connection(self):
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._on_message(s))
            socket.disconnected.connect(socket.deleteLater)

    def _on_message(self, socket):
        data = bytes(socket.readAll())
        if data.startswith(b"raise"):
            socket.write(b"ok\n")
            socket.flush()
            if self._callback:
                self._callback()
        elif data.startswith(b"quit"):
            socket.write(b"ok\n")
            socket.flush()
            if self._quit_callback:
                self._quit_callback()
