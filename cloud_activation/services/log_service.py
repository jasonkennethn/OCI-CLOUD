"""
In-memory thread-safe ring-buffer log handler for live dashboard logs.
"""

import logging
import threading
from collections import deque
from datetime import datetime

import pytz

_IST = pytz.timezone('Asia/Kolkata')
_LOG_BUFFER = deque(maxlen=200)
_LOCK = threading.Lock()


class MemoryLogHandler(logging.Handler):
    """Stores recent log records in an in-memory ring buffer."""

    def emit(self, record):
        try:
            dt = datetime.fromtimestamp(record.created, tz=_IST)
            entry = {
                'time': dt.strftime('%d %b, %I:%M:%S %p').lstrip('0'),
                'level': record.levelname,
                'message': record.getMessage(),
            }
            with _LOCK:
                _LOG_BUFFER.append(entry)
        except Exception:
            self.handleError(record)


def get_recent_logs() -> list:
    """Return a snapshot of recent log entries."""
    with _LOCK:
        return list(_LOG_BUFFER)
