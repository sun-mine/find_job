"""Private algorithm worker. No cookie sessions, public routes or business writes."""

import base64
from collections import Counter
from io import BytesIO
from secrets import compare_digest
from types import SimpleNamespace

from flask import Flask, request
from .core.config import configure
from .core.database import close_db
from .matching.scoring import ranked
from .discovery import parse, plan
from .matching.rules import (
    analyze_job,
    has_match_sections,
    terms,
    EVIDENCE_SECTIONS,
    clauses,
)
from .matching.validation import supported_draft
from .core.features import query
from .recommend.pipeline import compute, recommendation_options
from .resumes.parser import (
    parse_resume,
    extract_resume,
    ResumeParseError,
    SECTION_FIELDS,
)
from .catalog import ELIGIBLE


def calculate(kind, data):
    profile = data.get("profile", {})
    if kind in ("rank", "search"):
        user = data["user"]
        if type(user) is not int or user <= 0:
            raise ValueError("user")
        if kind == "rank":
            opts = recommendation_options(profile, data["preferences"])
            batch = compute(user, profile, opts, "recommend")
            return dict(user=user, version=data["version"], batch=batch, cacheable=True)
        firms = query(
            f"SELECT DISTINCT company FROM recruitment_jobs d WHERE {ELIGIBLE}"
        )
        opts = parse(
            data["q"], [r["company"] for r in firms], hints=data.get("hints", {})
        )
        batch = compute(user, profile, opts, "search")
        jobs = [row["detail"] for row in batch["rows"]]
        for job in jobs:
            job["plan"] = plan(job) if "interview" in opts["tools"] else []
        counts = Counter(k for job in jobs for k in set(job["missing"]))
        return dict(
            batch=batch,
            filters=opts,
            compare="compare" in opts["tools"],
            gaps=counts.most_common(6) if "gaps" in opts["tools"] else [],
        )
    if kind == "parse":
        text = data.get("text", "")
        if data.get("file"):
            upload = SimpleNamespace(
                filename=data["name"],
                stream=BytesIO(base64.b64decode(data["file"], validate=True)),
            )
            text = extract_resume(upload)
        return parse_resume(text)
    if kind == "compare":
        result = ranked(data["jobs"], profile)
        for row in result["jobs"]:
            row["alternatives"] = []
            row["plan"] = plan(row)
        return result
    if kind == "points":
        return {
            "points": [
                {"area": EVIDENCE_SECTIONS[k], "text": line[:300]}
                for k in EVIDENCE_SECTIONS
                for entry in profile.get("sections", {}).get(k, [])
                for line in clauses(entry)
                if len(line) >= 4
            ][:100]
        }
    if kind == "match":
        job = data["job"]
        result = analyze_job(job, profile)
        result["has_resume"] = has_match_sections(profile)
        result["suggestion_source"] = "rules"
        result["plan"] = plan(
            dict(job, skills=result["strengths"], missing=result["missing"])
        )
        return result
    if kind == "tailor":
        return tailor(profile, data["job"], data["suggestions"])
    if kind == "validate":
        return {
            "valid": [
                i
                for i, row in enumerate(data["items"])
                if supported_draft(row["draft"], row["original"])
            ]
        }
    if kind == "tags":
        from job_taxonomy import (
            classify_recruitment,
            classify_category,
            mainland_locations,
        )

        rows = []
        for row in data["jobs"]:
            required = terms(row["requirements"])
            tags = required | terms(row["title"]) | terms(row["responsibilities"])
            rows.append(
                dict(
                    skills=sorted(tags),
                    required=sorted(required),
                    category=classify_category(row["title"], row.get("category", "")),
                    city=mainland_locations(row["city"]),
                    kind=classify_recruitment(
                        row.get("label", "") + " " + row["title"], row.get("kind", "")
                    ),
                )
            )
        return {"rows": rows}
    raise ValueError("unknown algorithm")


def tailor(profile, job, items):
    import re

    skills = terms(job["requirements"] + " " + job["responsibilities"])
    changes = []
    for key, entries in profile.get("sections", {}).items():
        before = entries[:]
        for i, entry in enumerate(entries):
            for item in items:
                if (
                    item["draft"]
                    and item["original"] in entry
                    and item["area"] == EVIDENCE_SECTIONS.get(key)
                    and supported_draft(item["draft"], item["original"])
                ):
                    entries[i] = entry.replace(item["original"], item["draft"], 1)
                    break
        if key in {"projects", "skills", "internships", "work"}:
            if key == "skills" and len(entries) == 1:
                bits = re.split(r"[、,，]", entries[0])
                if all(len(bit) < 32 for bit in bits):
                    entries[0] = "、".join(
                        sorted(bits, key=lambda text: -len(terms(text) & skills))
                    )
            entries.sort(key=lambda text: -len(terms(text) & skills))
        if before != entries:
            changes.append(
                {
                    "key": key,
                    "title": SECTION_FIELDS[key][0],
                    "before": before,
                    "after": entries,
                }
            )
    return {"changes": changes, "advice": [s["question"] for s in items]}


def offline_app():
    """Offline indexing and model training are separate from the HTTP worker."""
    app = Flask(__name__, static_folder=None)
    configure(app)
    app.config.update(MYSQL_READ_TIMEOUT=300)
    app.teardown_appcontext(close_db)
    return app


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    configure(app)
    app.config.update(config or {})
    app.config.update(
        MAX_CONTENT_LENGTH=8 * 1024 * 1024, ALGORITHM_READ_ONLY=True, SECRET_KEY=None
    )
    app.teardown_appcontext(close_db)
    app.json.ensure_ascii = False

    @app.post("/internal/v1/<kind>")
    def run(kind):
        token = app.config["ZHIFAN_TOKEN"]
        if len(token) < 24 or not compare_digest(
            request.headers.get("Authorization", "").encode(),
            ("Bearer " + token).encode(),
        ):
            return "", 403
        data = request.get_json()
        if not isinstance(data, dict):
            return "", 400
        try:
            return calculate(kind, data)
        except ResumeParseError as exc:
            return {"error": str(exc)}, 400
        except (ValueError, KeyError, TypeError):
            return {"error": "算法输入无效。"}, 400

    return app
