#!/usr/bin/env bash
# Runs the browser tests against the mock Navidrome + ListenBrainz server.
# Needs: python3, Pillow, Playwright with Chromium (pip install playwright pillow && playwright install chromium).
# Usage: test/run.sh            -> all suites, screenshots in test-output/
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${OUT:-test-output}; mkdir -p "$OUT"
python3 test/mock_server.py app > "$OUT/mock.log" 2>&1 &
MOCK=$!; trap 'kill $MOCK 2>/dev/null' EXIT
sleep 1.5
for t in test_core test_discovery test_round3 test_round4 test_round5 test_round6 test_round7 test_round8 test_round9 test_round10 test_round11 test_round12 test_round13 test_round18_studio test_mobile test_legacy test_streams test_navidrome; do
  echo "== $t"; python3 "test/$t.py" "$OUT"
done
# Phone playback against the real Navidrome (it switches the server off and on: needs test/real_navidrome.sh's folder).
echo "== test_navidrome, iPhone rules"; MARE_IPHONE=1 python3 test/test_navidrome.py "$OUT"
# The container's self-update, in a scratch folder (needs ./mare.sh from build/build.sh).
echo "== test_selfupdate"; bash test/test_selfupdate.sh
