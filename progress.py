"""Per-feed checkpoints, advanced only after the previous page committed."""

import json, os, time
from pathlib import Path
from contextvars import ContextVar

current = ContextVar("checkpoint", default=None)


class Checkpoint:
    def __init__(self, path):
        self.file = Path(path)
        self.flush = None
        self.page = 1
        self.seen = set()
        if self.file.exists() and time.time() - self.file.stat().st_mtime < 3 * 3600:
            data = json.loads(self.file.read_text())
            self.page = data["page"]
            self.seen = set(data["seen"])
        self.resumed = self.page > 1

    def advance(self, page, seen):
        if self.flush:
            self.flush()
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(page=page, seen=sorted(seen))))
        os.replace(tmp, self.file)

    def finish(self):
        self.file.unlink(missing_ok=True)
