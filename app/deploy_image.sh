#!/usr/bin/env bash
set -euo pipefail

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
releases="$project/releases"
active_image=find-job-web:latest
compose=(docker compose --env-file /dev/null -f "$project/app/compose.yaml")

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

if [[ ! -f "$releases/latest" ]]; then
    fail '还没有上传可启用的镜像包。'
fi
exec 9>"$releases/.deploy.lock"
flock -n 9 || fail '已有另一个部署正在运行。'

read -r release < "$releases/latest"
[[ $release =~ ^release-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$ ]] || fail '待启用版本号无效。'
directory="$releases/$release"
read -r checksum expected_id < "$directory/manifest"
[[ $checksum =~ ^[0-9a-f]{64}$ && $expected_id =~ ^sha256:[0-9a-f]{64}$ ]] || fail '镜像包清单无效。'

printf '%s  image.tar.gz\n' "$checksum" | (cd "$directory"; sha256sum --status -c -) \
    || fail '镜像包校验失败，当前服务仍在使用已有版本。'

current_container=$("${compose[@]}" ps -q web)
previous_id=
if [[ -n "$current_container" ]]; then
    previous_id=$(docker inspect --format '{{.Image}}' "$current_container")
fi

verify_web() {
    local container
    container=$("${compose[@]}" ps -q web) || return 1
    [[ -n "$container" && $(docker inspect --format '{{.Image}}' "$container") == "$1" ]] || return 1
    "${compose[@]}" exec -T web python -c '
import json
from urllib.request import urlopen
with urlopen("http://127.0.0.1:8000/api/jobs", timeout=8) as response:
    data = json.load(response)
total = data["total"]
assert isinstance(data["jobs"], list) and isinstance(total, int)
print(f"岗位接口正常，共 {total} 条岗位。")
'
}

if [[ "$previous_id" == "$expected_id" ]] && verify_web "$expected_id"; then
    printf '版本 %s 已在运行。\n' "$release"
    exit 0
fi

candidate="find-job-web:$release"
docker image load --input "$directory/image.tar.gz"
loaded=$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$candidate")
[[ "$loaded" == "$expected_id linux/amd64" ]] || fail '镜像 ID 或平台与清单不符。'
docker image tag "$candidate" "$active_image"

if "${compose[@]}" up -d --no-build --pull never --wait --wait-timeout 60 web && verify_web "$expected_id"; then
    printf '已启用版本 %s。\n' "$release"
    exit 0
fi

if [[ -n "$previous_id" ]]; then
    printf '新版本检查失败，正在恢复原来的镜像。\n' >&2
    if docker image tag "$previous_id" "$active_image" &&
        "${compose[@]}" up -d --no-build --pull never --force-recreate --wait --wait-timeout 60 web && verify_web "$previous_id"; then
        fail '已恢复原来的镜像，新版本未启用。'
    fi
    fail '新版本检查失败，原镜像也未通过恢复检查。'
fi

"${compose[@]}" stop web
fail '新版本检查失败，网站容器已停止。'
