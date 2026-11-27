#!/usr/bin/env bash
# Run MobilityData's gtfs-validator on a static GTFS zip; fail on any ERROR notice.
# Usage: scripts/validate-static.sh [path/to/feed.zip]   (default: build/supertram-gtfs.zip)
# The jar is pinned by version and SHA-256 and cached in tools/ (git-ignored). Needs Java 17+.
set -euo pipefail

GTFS_VALIDATOR_VERSION=8.0.1
GTFS_VALIDATOR_SHA256=19293ddd9b6f954f216d4f12054bd8a3232921751c4484339e339764a91000e2

cd "$(dirname "$0")/.."
zip="${1:-build/supertram-gtfs.zip}"
jar="tools/gtfs-validator.jar"
mkdir -p tools build

sha() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

if [ ! -f "$jar" ] || [ "$(sha "$jar")" != "$GTFS_VALIDATOR_SHA256" ]; then
  curl -fsSL --retry 3 -o "$jar" \
    "https://github.com/MobilityData/gtfs-validator/releases/download/v${GTFS_VALIDATOR_VERSION}/gtfs-validator-${GTFS_VALIDATOR_VERSION}-cli.jar"
  [ "$(sha "$jar")" = "$GTFS_VALIDATOR_SHA256" ] || { echo "validator jar checksum mismatch" >&2; rm -f "$jar"; exit 1; }
fi

report="build/validator-report"
rm -rf "$report"
java -jar "$jar" -i "$zip" -o "$report" > build/validator.log 2>&1 || true
python3 - "$report/report.json" <<'PY'
import collections, json, sys
notices = json.load(open(sys.argv[1]))["notices"]
counts = collections.Counter()
for n in notices:
    counts[n["severity"]] += n["totalNotices"]
    print(f'{n["severity"]:8} {n["code"]} x{n["totalNotices"]}')
print(dict(counts))
sys.exit(1 if counts["ERROR"] else 0)
PY
