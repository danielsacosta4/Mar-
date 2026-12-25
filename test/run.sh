#!/usr/bin/env bash
# Runs the browser tests against the mock Navidrome + ListenBrainz server, then against the real Navidrome.
# Needs: python3, Pillow, Playwright with Chromium (pip install playwright pillow && playwright install chromium).
# Usage: test/run.sh                     -> all suites, 4 at a time, each with its own mock server; logs and screenshots in
#                                           test-output/. Ends with an error when a suite stopped or reported a problem.
#        JOBS=2 test/run.sh              -> fewer at a time (they are timing tests: not more than the machine can carry)
#        SUITES="test_core test_round19" test/run.sh   -> only these
set -uo pipefail
cd "$(dirname "$0")/.."
export OUT=${OUT:-test-output} PYTHONDONTWRITEBYTECODE=1; mkdir -p "$OUT"
MOCKED="test_round14 test_round15 test_mobile test_round18_studio test_round8 test_round16_sleep test_round10 test_core test_discovery test_round3 test_round4 test_round5 test_round6 test_round7 test_round9 test_round11 test_round12 test_round13 test_round16_recent test_round16_smart test_round17 test_legacy test_streams test_round19 test_round20"
MOCKED=${SUITES:-$MOCKED}
# The long ones run in parts, side by side (number of the round : its cases).
MOCKED=${MOCKED/test_round19/19:1,6 19:2,7 19:3,8 19:4,5 19:9,10,11}
MOCKED=${MOCKED/test_round20/20:1,2 20:3,9 20:4,6 20:5,8 20:7,10 20:11}

# What a finished log says: every line that reports a problem, except the known ones: test_round15 a, d and f (music coming
# back by itself after a call while the iPhone is still locked, or without Maré ever being hidden; see 1.9.1).
problems() { grep -aE '^ *(PROBLEM|FAIL) |^ *page error:|^Traceback' "$1" | grep -v 'due to access control checks' | { [[ $1 == *test_round15* ]] && grep -vE '^ *PROBLEM (locked: music comes back by itself|open, never hidden:)' || cat; }; }
# ("due to access control checks" is how WebKit reports a request that a page change cut off.)
verdict() {   # name, exit code, log, seconds
  local bad; bad=$(problems "$3")
  # test_round15 always ends "with problems" because of the known ones: only its lines count.
  if [[ -n $bad || ( $2 -ne 0 && $1 != test_round15 ) ]]; then echo "PROBLEM $1 (exit $2, $4 s, $3)"; echo "${bad:-$(tail -4 "$3")}" | cut -c1-300 | sed 's/^/          /'; echo "$1" >> "$OUT/failed.txt"
  elif grep -qa SKIPPED "$3"; then echo "SKIPPED $1: $(grep -am1 SKIPPED "$3" | cut -c1-160)"
  else echo "ok      $1 ($4 s)"; fi
}
one() {   # number, suite: with a mock server of its own
  local port=$((8770 + $1)) t=$2 name=${2//[:,]/_} s=$SECONDS log mock code; [[ $t == *:* ]] && name=test_round$name; log=$OUT/$name.log
  [[ $t == *:* ]] && { export CASES=${t#*:}; t=test_round${t%%:*}; }
  MARE_MOCK_PORT=$port python3 test/mock_server.py app > "$OUT/$name.mock.log" 2>&1 & mock=$!
  sleep 1.5; MARE_MOCK_PORT=$port MARE_URL=http://127.0.0.1:$port/ python3 "test/$t.py" "$OUT" > "$log" 2>&1; code=$?
  kill "$mock"; verdict "$name" "$code" "$log" $((SECONDS - s))
}
alone() { local s=$SECONDS name=$1; shift; "$@" > "$OUT/$name.log" 2>&1; verdict "$name" $? "$OUT/$name.log" $((SECONDS - s)); }
export -f problems verdict one
rm -f "$OUT/failed.txt"; i=0
for t in $MOCKED; do i=$((i + 1)); echo "$i $t"; done | xargs -P "${JOBS:-4}" -L 1 bash -c 'one "$0" "$1"'

if [[ -z ${SUITES:-} ]]; then
  python3 test/mock_server.py app > "$OUT/mock.log" 2>&1 & MOCK=$!; trap 'kill $MOCK 2>/dev/null' EXIT; sleep 1.5
  # Against the real Navidrome (skipped without it); the second one switches the server off and on (needs its folder).
  alone test_navidrome python3 test/test_navidrome.py "$OUT"
  alone test_navidrome_iphone env MARE_IPHONE=1 python3 test/test_navidrome.py "$OUT"
  # The container's self-update, in a scratch folder (needs ./mare.sh from build/build.sh).
  alone test_selfupdate bash test/test_selfupdate.sh
  # The listening history's program, against imitations of its own (as root: one part needs a small disk of its own).
  alone test_round21_server python3 test/test_round21_server.py
fi
if [[ -s $OUT/failed.txt ]]; then echo; echo "WITH PROBLEMS: $(sort "$OUT/failed.txt" | tr '\n' ' ')"; exit 1; fi
echo; echo "All suites OK"
