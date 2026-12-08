"""Load KEY=VALUE pairs from a local, git-ignored .env into os.environ (never overrides)."""

from __future__ import annotations

import os
from pathlib import Path


def load_env(path: str | os.PathLike[str] = ".env") -> None:
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))
