FROM public.ecr.aws/docker/library/python:3.12-alpine AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv/find-job

COPY requirements.txt ./requirements.txt
COPY app/requirements.txt ./app/requirements.txt
ARG PIP_INDEX_URL
RUN pip install --no-cache-dir -r app/requirements.txt 'gunicorn>=27.0.1,<28'

FROM base AS fixtures
COPY app/ ./app/
COPY crawl_jobs.py job_schema.py job_sources.py job_taxonomy.py progress.py ./
RUN test ! -e app/dist && test ! -e app/.env && chmod -R a+rX app && chmod a+r *.py && python -c "import app.discovery, app.recommend.pipeline, app.recommend.train, crawl_jobs"

USER 10001:10001

FROM fixtures AS bundle
USER root
COPY support/algorithm_bundle.sh ./support/
RUN sh support/algorithm_bundle.sh /bundle

FROM base AS algorithm
COPY --from=bundle /bundle/ ./
USER 10001:10001
RUN python -c "from app.algorithm import create_app; create_app()"
EXPOSE 18082
CMD ["gunicorn","--bind","0.0.0.0:18082","--workers","1","--threads","2","--no-control-socket","app.algorithm:create_app()"]
