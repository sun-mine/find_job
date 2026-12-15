"""岗位匹配接口的领域服务。"""
from flask import request

from .llm import refine_suggestions
from .rules import analyze_job


def valid_job_ref(source, source_job_id):
    return (0 < len(source) <= 24 and 0 < len(source_job_id) <= 80
            and source.isascii() and source_job_id.isascii())


def requested_match_job():
    source = request.args.get("match_source", "")
    job_id = request.args.get("match_job_id", "")
    if not valid_job_ref(source, job_id):
        return {}
    if any(not part.isprintable() or part in {".", ".."} or "/" in part or "\\" in part
           for part in (source, job_id)):
        return {}
    return {"match_source": source, "match_job_id": job_id}


def analyze(job, profile):
    result = analyze_job(job, profile)
    result["suggestion_source"] = "rules"
    return result


def enhance(result, profile):
    result["suggestion_source"] = refine_suggestions(result["suggestions"], profile.get("personal", {}))
    return result
