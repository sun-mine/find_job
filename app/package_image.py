import gzip
import hashlib
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


PROJECT = Path(__file__).resolve().parent.parent
OUTPUT = PROJECT / "app" / "dist"
SERVER = "root@120.46.160.58"
REMOTE_PROJECT = "/caoshutong/project1"
IMAGE = "find-job-web"
PLATFORM = "linux/amd64"
PYPI_INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple"
SSH_OPTIONS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=yes")


def ssh(command, *, check=True):
    return subprocess.run(["ssh", *SSH_OPTIONS, SERVER, command], check=check)


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_package(release):
    tag = f"{IMAGE}:{release}"
    print(f"正在构建 {tag}", flush=True)
    subprocess.run([
        "docker", "buildx", "build", "--platform", PLATFORM, "--load",
        "--build-arg", f"PIP_INDEX_URL={PYPI_INDEX}",
        "--file", "app/Dockerfile", "--tag", tag, ".",
    ], cwd=PROJECT, check=True)
    image_id = subprocess.check_output([
        "docker", "image", "inspect", "--format", "{{.Id}}", tag,
    ], cwd=PROJECT, text=True).strip()

    OUTPUT.mkdir(parents=True, exist_ok=True)
    archive = OUTPUT / f"{IMAGE}-{release}.tar.gz"
    partial = archive.with_suffix(".gz.part")
    try:
        with subprocess.Popen(["docker", "image", "save", tag], stdout=subprocess.PIPE, cwd=PROJECT) as process:
            with gzip.open(partial, "wb", compresslevel=4) as target:
                shutil.copyfileobj(process.stdout, target)
            if process.wait() != 0:
                raise RuntimeError("Docker 导出镜像失败。")
        partial.replace(archive)
    finally:
        partial.unlink(missing_ok=True)

    print(f"镜像包已生成 {archive}", flush=True)
    return archive, image_id


def upload_package(release, archive, image_id):
    digest = checksum(archive)
    release_dir = f"{REMOTE_PROJECT}/releases"
    staging = f"{release_dir}/{release}.incoming"
    ssh(f"set -eu; umask 027; test -f '{REMOTE_PROJECT}/app/compose.yaml'; "
        f"mkdir -p '{release_dir}'; mkdir '{staging}'")
    print(f"正在上传到 {SERVER}", flush=True)
    try:
        subprocess.run([
            "scp", "-B", *SSH_OPTIONS, archive.relative_to(PROJECT).as_posix(),
            f"{SERVER}:{staging}/image.tar.gz",
        ], cwd=PROJECT, check=True)
        ssh(f"""
set -eu
umask 027
cd '{release_dir}'
printf '%s  %s\\n' '{digest}' 'image.tar.gz' | (cd '{release}.incoming'; sha256sum --status -c -)
printf '%s %s\\n' '{digest}' '{image_id}' > '{release}.incoming/manifest'
mv -T -- '{release}.incoming' '{release}'
pointer=$(mktemp .latest.XXXXXX)
trap 'rm -f -- "$pointer"' EXIT
printf '%s\\n' '{release}' > "$pointer"
mv -Tf -- "$pointer" latest
""")
    except (Exception, KeyboardInterrupt):
        ssh(f"if test -d '{staging}'; then "
            f"rm -f -- '{staging}/image.tar.gz' '{staging}/manifest'; rmdir -- '{staging}'; fi", check=False)
        raise
    print(f"上传完成，服务器待启用版本为 {release}。", flush=True)


def main():
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    release = f"release-{timestamp}-{uuid4().hex[:8]}"
    try:
        archive, image_id = build_package(release)
        upload_package(release, archive, image_id)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"打包或上传失败：{error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
