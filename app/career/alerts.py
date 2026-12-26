"""Deliver state changes and explicit deadline notices inside the existing daily digest."""

from datetime import timedelta
from contextlib import closing
from ..catalog import INDEX, reader
from .repository import tracks
from ..matching.rules import analyze_job
from job_taxonomy import RECRUITMENT_TYPES


def alerts(user, settings, profile, today):
    if not INDEX.exists():
        return []
    saved = {(r["source"], r["source_job_id"]) for r in tracks(user)}
    out = []
    with closing(reader()) as db:
        # Deduplicate changes within the current local calendar day.
        for r in db.execute(
            """SELECT d.*,e.seq,e.kind AS event,e.stamp FROM docs d LEFT JOIN events e
  ON d.source=e.source AND d.job=e.job AND e.stamp>=?
  WHERE e.seq IS NOT NULL OR (d.closed=0 AND d.deadline IN (?,?)) ORDER BY e.seq""",
            (
                today.isoformat(),
                today.isoformat(),
                (today + timedelta(days=3)).isoformat(),
            ),
        ):
            k = (r["source"], r["job"])
            if k not in saved:
                if r["closed"]:
                    continue
                if any(
                    settings.get(a)
                    and not any(x.lower() in r[b].lower() for x in settings[a])
                    for a, b in [("cities", "city"), ("keywords", "title")]
                ):
                    continue
                if any(
                    settings.get(a) and r[b] not in settings[a]
                    for a, b in [("companies", "company"), ("types", "kind")]
                ):
                    continue
                if not {v.lower() for v in settings.get("skills", [])} <= set(
                    r["tags"].split(",")
                ):
                    continue
                if settings.get("threshold"):
                    a, _, b = r["body"].rpartition("\n")
                    if (
                        analyze_job(
                            dict(title=r["title"], requirements=b, responsibilities=a),
                            profile,
                        )["score"]
                        or 0
                    ) < settings["threshold"]:
                        continue
            reason = r["event"] or "截止提醒 " + r["deadline"]
            if r["event"] == "职责变更":
                reason = "岗位信息更新"
            if (
                r["deadline"]
                in (today.isoformat(), (today + timedelta(days=3)).isoformat())
                and r["event"]
                and not r["closed"]
            ):
                reason += " · 截止 " + r["deadline"]
            out.append(
                dict(
                    company=r["company"],
                    title=r["title"],
                    city=r["city"],
                    source=k[0],
                    source_job_id=k[1],
                    recruitment_label=RECRUITMENT_TYPES.get(r["kind"], ""),
                    closed=bool(r["closed"]),
                    reason=reason,
                    score=None,
                )
            )
    return out
