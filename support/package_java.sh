#!/bin/sh
# Build the release directory for a Linux host with compatible runtime images.
set -eu
cd "$(dirname "$0")/.."
dest=${1:?pass a new output directory}
test ! -e "$dest" || { echo "Choose a new release directory" >&2; exit 1; }
(cd zhifan-server && mvn -B clean package)
mkdir -p "$dest/app"
chmod 700 "$dest"
cp app/compose.yaml app/compose.java.yaml "$dest/app/"
cp support/production.sh support/daily.sh support/check_release.py "$dest/"
cp zhifan-server/target/zhifan-server-1.0.0.jar "$dest/app.jar"
chmod 644 "$dest/app.jar"
sh support/algorithm_bundle.sh "$dest/algorithm"
cd "$dest"
if command -v sha256sum >/dev/null; then
    find . -type f ! -name sha256.txt | LC_ALL=C sort | xargs sha256sum >sha256.txt
else
    find . -type f ! -name sha256.txt | LC_ALL=C sort | xargs shasum -a 256 >sha256.txt
fi
