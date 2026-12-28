"""Stage a complete Java and algorithm release. Activation remains a separate step."""

import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

PROJECT = Path(__file__).resolve().parent.parent
OUTPUT = PROJECT / "app" / "dist"
SERVER = "root@120.46.160.58"
REMOTE_PROJECT = "/caoshutong/project1"
SSH_OPTIONS = (
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=10",
    "-o",
    "StrictHostKeyChecking=yes",
)


def ssh(command):
    subprocess.run(["ssh", *SSH_OPTIONS, SERVER, command], check=True)


def main():
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    release = f"java-main-{timestamp}-{uuid4().hex[:8]}"
    package = OUTPUT / release
    subprocess.run(
        ["sh", "support/package_java.sh", str(package)], cwd=PROJECT, check=True
    )
    staging = f"{REMOTE_PROJECT}/releases/{release}.incoming"
    ssh(
        f"set -eu; umask 077; test -f '{REMOTE_PROJECT}/.zhifan.env'; mkdir '{staging}'"
    )
    subprocess.run(
        [
            "scp",
            "-Br",
            *SSH_OPTIONS,
            *sorted(p.name for p in package.iterdir()),
            f"{SERVER}:{staging}/",
        ],
        cwd=package,
        check=True,
    )
    ssh(f"""
        set -eu
        cd '{staging}'
        sha256sum --quiet -c sha256.txt
        sh production.sh check
        cd ..
        mv -T -- '{release}.incoming' '{release}'
    """)
    print(f"已上传并校验 {release}。线上服务保持原版本。")


if __name__ == "__main__":
    main()
