"""Process logging for the studio: timestamps, INFO level, and one rotating file per process.

Before 29 Nov 2026 the control plane never configured logging, so every studio message (video created, stage changes, spending holds,
failures) was dropped and only uvicorn's request lines were kept. Call `setup("<process>")` once at process start.
Files go to LOG_DIR (default E:\\project-data\\logs when that drive exists, else ./logs), 10 MB each, 5 old copies kept.
No prompts or keys are logged by the studio's own messages; do not add any."""

import logging
import os
from logging.handlers import RotatingFileHandler

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def log_dir() -> str:
    d = os.environ.get("LOG_DIR") or (r"E:\project-data\logs" if os.path.isdir("E:\\project-data") else "logs")
    os.makedirs(d, exist_ok=True)
    return d


def setup(process: str, level: int = logging.INFO) -> str:
    """Root logger -> console + logs/<process>.log. Safe to call twice."""
    path = os.path.join(log_dir(), f"{process}.log")
    fmt = logging.Formatter(FORMAT)
    root = logging.getLogger()
    root.setLevel(level)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        fh = RotatingFileHandler(path, maxBytes=10_000_000, backupCount=5, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
    if not any(type(h) is logging.StreamHandler for h in root.handlers):
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)
    for noisy in ("httpx", "httpcore", "botocore", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return path
