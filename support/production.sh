#!/bin/sh
# Run from any directory on the production host. The release is two levels below the site.
set -eu
cd "$(dirname "$0")"
root=$(cd ../.. && pwd)
export ZHIFAN_RESUMES="$root/data/resumes"
compose() {
    docker compose -p zhifan-main --env-file "$root/app/.env" --env-file "$root/.zhifan.env" \
        -f app/compose.yaml -f app/compose.java.yaml "$@"
}
run_internal() {
    compose exec -T java sh -ec 'printf "Authorization: Bearer %s\n" "$ZHIFAN_TOKEN"' |
      curl -fsS --max-time 5250 --header @- --data '' "http://127.0.0.1:18091/internal/v1/$1"
}
case "$1" in
    start) compose up --no-build --pull never -d --wait --wait-timeout 150 ;;
    status) compose ps ;;
    stop) compose stop ;;
    feed) run_internal "feed/${2:?missing source}" ;;
    refresh)
        run_internal skills/refresh
        RANK_MEMORY=480m compose run --rm --no-deps -T --pull never rank python -m app.catalog
        run_internal digests/refresh ;;
    check) compose config -q ;;
    *) exit 2 ;;
esac
