"""Configuration for MMU Silent Sync (Browser Extension + Local Receiver)."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"

TOKEN_PATH = DATA_DIR / "local_token.txt"
SNAPSHOT_PATH = DATA_DIR / "snapshot.json"
REPORT_PATH = DATA_DIR / "report.md"
LOG_PATH = LOGS_DIR / "sync.log"

HOST = "127.0.0.1"
PORT = 18765
