FROM public.ecr.aws/docker/library/python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv/find-job

COPY requirements.txt ./requirements.txt
COPY app/requirements.txt ./app/requirements.txt
ARG PIP_INDEX_URL
RUN pip install --no-cache-dir -r app/requirements.txt 'gunicorn>=27.0.1,<28'

COPY app/__init__.py app/auth.py app/db.py app/resume.py app/resume_parser.py ./app/
COPY app/autofill.py app/career.py app/career_data.py app/coaching.py app/job_match.py app/match_rules.py app/match_llm.py ./app/
COPY app/templates/ ./app/templates/
COPY app/static/ ./app/static/
COPY crawl_jobs.py job_schema.py job_sources.py job_taxonomy.py ./
RUN chmod -R a+rX app && chmod a+r crawl_jobs.py job_schema.py job_sources.py job_taxonomy.py

USER 10001:10001
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "2", "--no-control-socket", "app:create_app()"]
