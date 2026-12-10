"""MMU Academic Agent."""
import sys as _sys


def _harden_console_streams():
    # Windows consoles and Task Scheduler often use a legacy code page (cp1252/cp437/cp936).
    # Printing a course title with Chinese text or emoji must never crash a sync after its work
    # is done, so unencodable characters are escaped instead of raising UnicodeEncodeError.
    for stream in (_sys.stdout, _sys.stderr):
        try:
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(errors="backslashreplace")
        except (AttributeError, OSError, ValueError):
            pass


_harden_console_streams()
