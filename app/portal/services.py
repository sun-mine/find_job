"""岗位数据的展示层转换。"""
from datetime import date
from urllib.parse import urlsplit

from job_taxonomy import RECRUITMENT_TYPES


def public_job(row):
    for field in ("published_at", "source_updated_at"):
        value = row[field]
        row[field] = value.isoformat() if isinstance(value, date) else None
    if row.get("added_on"):
        row["added_on"] = row["added_on"].isoformat()
    row["recruitment_label"] = RECRUITMENT_TYPES.get(row["recruitment_type"], "待确认")
    return row


def public_url(value):
    try:
        parsed = urlsplit(value or "")
    except ValueError:
        return None
    if parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None:
        return value
    return None
