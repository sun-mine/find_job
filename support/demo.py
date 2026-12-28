"""Create private credentials for the isolated local Docker Compose example."""
import argparse
import os
import subprocess
from pathlib import Path
from secrets import token_urlsafe

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--up", action="store_true", help="Build and launch the Docker Compose demo")
parser.add_argument("--model", action="store_true", help="Use the existing app/.env Messages endpoint in Java")
args = parser.parse_args()
target = root / ".demo.env"
if not target.exists():
    with target.open("x", encoding="utf-8") as stream:
        for key in ("DEMO_PASSWORD", "DEMO_DB_PASSWORD", "ZHIFAN_TOKEN", "DEMO_SECRET"):
            stream.write(f"{key}={token_urlsafe(32)}\n")
    target.chmod(0o600)
print("Local credentials ready in .demo.env. Login as demo with DEMO_PASSWORD.")
if args.up:
    env = os.environ.copy()
    model_keys = ("CUSTOM_BASE_URL", "CUSTOM_API_KEY", "CUSTOM_MODEL", "CUSTOM_MODELS", "CUSTOM_AUTH_MODE")
    for name in model_keys:
        env.pop(name, None)
    if args.model:
        from dotenv import dotenv_values
        config = dotenv_values(root / "app" / ".env", interpolate=False, encoding="utf-8-sig")
        if not all(config.get(k) for k in model_keys[:3]):
            raise SystemExit("Missing model settings in app/.env")
        env.update({key:config[key] for key in model_keys if config.get(key)})
    subprocess.run(["docker", "compose", "--env-file", ".demo.env", "up", "--build", "-d"],
                   env=env, cwd=root, check=True)
