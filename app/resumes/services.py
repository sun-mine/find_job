"""简历附件与持久化服务。"""
import re
from pathlib import Path
from time import time
from uuid import uuid4

from flask import current_app

from ..core.database import get_db
from . import repository
from .parser import PERSONAL_FIELDS, SECTION_FIELDS, group_entries

MAX_PERSONAL_CHARS = 255
TOKEN = re.compile(r"[0-9a-f]{32}\.(?:pdf|docx|txt)")
FILE_NAME = re.compile(r"[\w·-]{1,40}_[0-9a-f]{32}\.(?:pdf|docx|txt)")


def storage(user_id, pending=False):
    base = Path(current_app.config["RESUME_DIR"])
    return base / ("pending" if pending else "saved") / str(user_id)


def stage_upload(user_id, upload, version):
    _, current = repository.lock_resume(user_id)
    if current != version:
        return None
    folder = storage(user_id, True)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    token = uuid4().hex + Path(upload.filename).suffix.lower()
    upload.stream.seek(0)
    target = folder / token
    try:
        with target.open("xb") as stream:
            target.chmod(0o600)
            upload.save(stream)
        for path in folder.iterdir():
            if TOKEN.fullmatch(path.name) and path != target:
                path.unlink(missing_ok=True)
    except OSError:
        target.unlink(missing_ok=True)
        raise
    get_db().commit()
    return token


def persist(user_id, version, profile, token=""):
    previous, current = repository.lock_resume(user_id)
    if current != version:
        return False
    old = previous.get("attachment", "")
    new_path = None
    pending = None
    if token:
        if not TOKEN.fullmatch(token):
            return False
        pending = storage(user_id, True) / token
        if not pending.is_file() or time() - pending.stat().st_mtime > 86400:
            return False
        name = re.sub(r"[^\w·-]+", "_", profile["personal"].get("name", "")).strip("_-")[:40] or "未命名"
        profile["attachment"] = f"{name}_{token}"
        storage(user_id).mkdir(mode=0o700, parents=True, exist_ok=True)
        new_path = storage(user_id) / profile["attachment"]
        new_path.hardlink_to(pending)
    elif profile and FILE_NAME.fullmatch(old):
        profile["attachment"] = old

    cleanup = []
    if not profile:
        for folder, pattern in ((storage(user_id, True), TOKEN), (storage(user_id), FILE_NAME)):
            if folder.exists():
                cleanup.extend(path for path in folder.iterdir() if pattern.fullmatch(path.name))
    try:
        saved = repository.save_resume(user_id, version, profile)
    except Exception:
        if new_path:
            new_path.unlink(missing_ok=True)
        raise
    if not saved:
        if new_path:
            new_path.unlink(missing_ok=True)
        return False
    if pending:
        cleanup.append(pending)
        if FILE_NAME.fullmatch(old):
            cleanup.append(storage(user_id) / old)
    for path in cleanup:
        path.unlink(missing_ok=True)
    return True


def build_profile(fields):
    return {
        "personal": {key: fields[key] for key in PERSONAL_FIELDS if fields[key]},
        "sections": {key: group_entries(fields[key]) for key in SECTION_FIELDS if fields[key]},
    }
