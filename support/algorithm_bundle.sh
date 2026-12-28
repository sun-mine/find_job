#!/bin/sh
# Run from the repository root. Build a minimal Python package without the legacy web app.
set -eu
dest=${1:?provide an empty output directory}
mkdir -p "$dest"
test ! -e "$dest/app"
for file in job_taxonomy.py app/__init__.py app/algorithm.py app/catalog.py app/discovery.py app/skill_vectors.json \
    app/core/config.py app/core/database.py app/core/features.py \
    app/matching/rules.py app/matching/scoring.py app/matching/validation.py app/resumes/parser.py \
    app/recommend/models.py app/recommend/recall.py app/recommend/pipeline.py app/recommend/train.py
do
    mkdir -p "$dest/$(dirname "$file")"
    cp "$file" "$dest/$file"
done
chmod -R a+rX "$dest"
