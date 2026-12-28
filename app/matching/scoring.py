"""Score and order a candidate set using resume evidence."""

from collections import Counter
from job_taxonomy import RECRUITMENT_TYPES
from .rules import analyze_job, has_match_sections, resume_evidence, terms


def present(row):
    row["recruitment_label"] = RECRUITMENT_TYPES.get(row["recruitment_type"], "待确认")
    row["closed"] = bool(row.pop("closed_at"))
    row["skills"] = list(filter(None, (row.pop("skill_tags") or "").split(",")))
    row.pop("requirement_tags", None)
    for field in ("added_on", "applied_on", "next_at", "created_at"):
        if row.get(field):
            row[field] = (
                row[field] if isinstance(row[field], str) else row[field].isoformat()
            )[:16]
    return row


def ranked(rows, profile):
    evidence = resume_evidence(profile) if has_match_sections(profile) else None
    known = set().union(*(line[2] for line in evidence or []))
    counts = Counter()
    for row in rows:
        required = terms(row["requirements"])
        counts.update(sorted(required))
        report = analyze_job(row, profile, evidence or [])
        row["score"] = report["score"] if evidence is not None else None
        row["strengths"] = report["strengths"]
        row["missing"] = report["missing"] if evidence is not None else []
        row["gates"] = [g["requirement"] for g in report["gates"] if not g["evidence"]]
        row["brief"] = row["requirements"][:320]
        row.pop("requirements")
        row.pop("responsibilities")
        present(row)
        row["skills"] = sorted(required)
    rows.sort(key=lambda r: (r["closed"], r["score"] is None, -(r["score"] or 0)))
    return {
        "jobs": rows,
        "has_resume": evidence is not None,
        "targets": [
            {"name": k, "count": n, "known": k in known}
            for k, n in counts.most_common()
        ],
    }
