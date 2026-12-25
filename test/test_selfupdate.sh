#!/usr/bin/env bash
# The container's self-update (mare-update + mare.sh --apply), exercised in a scratch folder: nothing outside it is
# touched. "GitHub" is a local web server; caddy and systemctl are stand-ins that only record what they were asked.
#   test/test_selfupdate.sh        (needs ./mare.sh built by build/build.sh)
set -uo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d); R=$T/root; G=$T/github; BIN=$T/bin
trap 'kill $P1 $P2 2>/dev/null; rm -rf "$T"' EXIT
FAIL=0
check() { if eval "$2"; then echo "  ok      $1"; else echo "  PROBLEM $1"; FAIL=1; fi; }
state() { python3 -c "import json,sys;print(json.load(open('$R/var/www/mare/update.json'))['state'])" 2>/dev/null; }
conf() { ( . "$R/etc/mare.conf"; eval "printf %s \"\${$1:-}\"" ); }
appv() { grep -o "MARE_VERSION = '[^']*'" "$R/var/www/mare/app.js" | cut -d"'" -f2; }

# --- stand-ins
mkdir -p "$BIN" "$G/raw/app" "$R/etc/caddy" "$R/var/www/mare"
printf '#!/bin/bash\necho "caddy $*" >> %q\n[[ -f %q ]] && exit 1\nexit 0\n' "$T/calls.log" "$T/caddy-rejects" > "$BIN/caddy"
printf '#!/bin/bash\necho "systemctl $*" >> %q\nexit 0\n' "$T/calls.log" > "$BIN/systemctl"
# sync notes which version is in place while it runs; cp fails while "$T/full" is there (a full disk)
printf '#!/bin/bash\necho "sync $* | $(grep -o "MARE_VERSION = [^;]*" %q)" >> %q\n' "$R/var/www/mare/app.js" "$T/calls.log" > "$BIN/sync"
printf '#!/bin/bash\n[[ -f %q ]] && { echo "cp: No space left on device" >&2; exit 1; }\nexec /bin/cp "$@"\n' "$T/full" > "$BIN/cp"
chmod +x "$BIN"/*; export PATH="$BIN:$PATH"

# --- a release = this repository's app + mare.sh, at a given version number
release() {   # release VERSION -> $G/src.tgz and the version GitHub shows
  local d=$T/rel/Mar--main; rm -rf "$T/rel"; mkdir -p "$d"
  cp -a app mare.sh "$d/"
  sed -i "s/MARE_VERSION = '[^']*'/MARE_VERSION = '$1'/" "$d/app/app.js"
  sed -i "s/const VERSION = '[^']*'/const VERSION = '$1'/" "$d/app/sw.js"
  { printf '\n/* '; head -c 400000 /dev/zero | tr '\0' x; printf ' */\n'; } >> "$d/app/app.js"   # bigger than today's: the check that it opens must read any size (1.10.1)
  tar czf "$G/src.tgz" -C "$T/rel" Mar--main
  cp "$d/app/sw.js" "$G/raw/app/sw.js"
}
announce() { sed -i "s/const VERSION = '[^']*'/const VERSION = '$1'/" "$G/raw/app/sw.js"; }   # GitHub shows a version…

# --- the container before: an old Maré, no updater
printf "window.MARE_VERSION = '1.0.0';\n" > "$R/var/www/mare/app.js"
printf 'old caddyfile\n' > "$R/etc/caddy/Caddyfile"
printf 'NAVIDROME=http://127.0.0.1:4533\nMARE_VERSION=1.0.0\n' > "$R/etc/mare.conf"

GH_PORT=${MARE_SU_PORT:-8791}; HP=$((GH_PORT + 1))
python3 -m http.server $GH_PORT --bind 127.0.0.1 --directory "$G" >/dev/null 2>&1 & P1=$!
( cd "$R/var/www" && exec python3 -c "
import http.server, functools, os
class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, p): return os.path.join('$R/var/www/mare', p.split('?')[0].lstrip('/'))
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(('127.0.0.1', $HP), H).serve_forever()" ) & P2=$!
sleep 1
export MARE_ROOT=$R MARE_RAW=http://127.0.0.1:$GH_PORT/raw MARE_SOURCE=http://127.0.0.1:$GH_PORT/src.tgz
export MARE_HEALTH_URL=http://127.0.0.1:$HP/app.js MARE_HEALTH_WAIT=0.2
UPD=$R/usr/local/bin/mare-update

echo "== first install of the updater (what the host command leaves behind): apply release 5.0.0"
release 5.0.0; mkdir -p "$T/un" && tar xzf "$G/src.tgz" -C "$T/un" --strip-components=1
bash "$T/un/mare.sh" --apply "$T/un" >/dev/null 2>&1
check "app is 5.0.0" '[[ $(appv) == 5.0.0 ]]'
check "settings kept, version recorded" '[[ $(conf MARE_VERSION) == 5.0.0 && $(conf NAVIDROME) == http://127.0.0.1:4533 ]]'
check "updater and timer installed, timer switched on" '[[ -x $UPD && -f $R/etc/systemd/system/mare-update.timer ]] && grep -q "enable -q --now mare-update.timer" "$T/calls.log"'
check "Navidrome is told the scheme Maré really uses to reach it (a proxy in front of it redirects 'http' forever)" 'grep -q "header_up X-Forwarded-Proto http$" "$R/etc/caddy/Caddyfile"'
check "server configuration changed -> one restart" '[[ $(grep -c "systemctl restart caddy" "$T/calls.log") == 1 ]]'
check "status says updated" '[[ $(state) == updated ]]'

check "the globe job is installed, but not switched on without a login" '[[ -x $R/usr/local/bin/mare-geo && -f $R/etc/systemd/system/mare-geo.timer ]] && grep -q "User=mare" "$R/etc/systemd/system/mare-geo.service" && ! grep -q "enable -q --now mare-geo.timer" "$T/calls.log" && python3 -c "import ast;ast.parse(open(\"$R/usr/local/bin/mare-geo\").read())"'
check "the server configuration serves the globe file from outside the app folder" 'grep -A1 "handle /geo.json" "$R/etc/caddy/Caddyfile" | grep -q "root \* /var/lib/mare/geo"'

echo "== 1. already up to date"
before=$(find "$R/var/www/mare" -type f ! -name update.json | sort | xargs cat | md5sum)
bash "$UPD"
check "status says current" '[[ $(state) == current ]]'
check "nothing changed" '[[ $(find "$R/var/www/mare" -type f ! -name update.json | sort | xargs cat | md5sum) == "$before" ]]'

echo "== 2. a new release (5.0.1)"
release 5.0.1; bash "$UPD" >/dev/null 2>&1
check "app is 5.0.1" '[[ $(appv) == 5.0.1 && $(conf MARE_VERSION) == 5.0.1 ]]'
check "status says updated" '[[ $(state) == updated ]]'
check "no leftovers" '[[ ! -e $R/var/www/mare.old && ! -e $R/var/www/mare.new && ! -e $R/etc/caddy/Caddyfile.new ]]'
check "same server configuration -> no restart (music not cut)" '[[ $(grep -c "systemctl restart caddy" "$T/calls.log") == 1 ]]'

# A login saved by the host command, and lookups already made: an update keeps both and switches the job on.
printf 'NAV_USER=demo\nNAV_TOKEN=abc\nNAV_SALT=def\n' > "$R/etc/mare-navidrome"; printf '{"v":1,"a":{"ar1":"PT"}}' > "$R/var/lib/mare/geo/geo.json"
release 5.0.15; bash "$UPD" >/dev/null 2>&1
check "an update keeps the login and the lookups, and switches the globe job on" '[[ $(appv) == 5.0.15 ]] && grep -q "NAV_TOKEN=abc" "$R/etc/mare-navidrome" && grep -q "\"ar1\":\"PT\"" "$R/var/lib/mare/geo/geo.json" && grep -q "enable -q --now mare-geo.timer" "$T/calls.log"'
release 5.0.1; bash "$UPD" >/dev/null 2>&1   # back to the version the next steps expect

echo "== 3. a damaged download (GitHub shows 5.0.2, the file is rubbish)"
announce 5.0.2; head -c 2000 /dev/urandom > "$G/src.tgz"; bash "$UPD" >/dev/null 2>&1
check "still 5.0.1" '[[ $(appv) == 5.0.1 && $(conf MARE_VERSION) == 5.0.1 ]]'
check "status says offline (it tries again later)" '[[ $(state) == offline ]]'

echo "== 4. a release that doesn't open (5.0.3 fails its check)"
release 5.0.3
MARE_HEALTH_URL=http://127.0.0.1:9/app.js bash "$UPD" >/dev/null 2>&1
check "rolled back to 5.0.1" '[[ $(appv) == 5.0.1 && $(conf MARE_VERSION) == 5.0.1 ]]'
check "status says failed, the version is remembered" '[[ $(state) == failed && $(cat "$R/var/lib/mare/failed") == 5.0.3 ]]'
check "no leftovers" '[[ ! -e $R/var/www/mare.old && ! -e $R/var/www/mare.new ]]'
n=$(grep -c "caddy validate" "$T/calls.log"); bash "$UPD" >/dev/null 2>&1
check "the same release is not tried again" '[[ $(grep -c "caddy validate" "$T/calls.log") == "$n" && $(appv) == 5.0.1 ]]'
release 5.0.4; touch "$T/caddy-rejects"; bash "$UPD" >/dev/null 2>&1; rm -f "$T/caddy-rejects"
check "a release whose server configuration is rejected is not installed" '[[ $(appv) == 5.0.1 && $(state) == failed ]]'
release 5.0.5; bash "$UPD" >/dev/null 2>&1
check "the next good release (5.0.5) installs and clears the failure" '[[ $(appv) == 5.0.5 && $(state) == updated && ! -e $R/var/lib/mare/failed ]]'

echo "== 5. pinned to a version, and the off switch"
release 5.0.6
printf 'MARE_PIN=abc123\n' >> "$R/etc/mare.conf"; bash "$UPD" >/dev/null 2>&1
check "pinned: stays on 5.0.5, status says pinned" '[[ $(appv) == 5.0.5 && $(state) == pinned ]]'
sed -i '/^MARE_PIN=/d' "$R/etc/mare.conf"; printf 'MARE_AUTOUPDATE=0\n' >> "$R/etc/mare.conf"; bash "$UPD" >/dev/null 2>&1
check "switched off: stays on 5.0.5, status says off" '[[ $(appv) == 5.0.5 && $(state) == off ]]'
sed -i '/^MARE_AUTOUPDATE=/d' "$R/etc/mare.conf"; bash "$UPD" >/dev/null 2>&1
check "switched back on: installs 5.0.6" '[[ $(appv) == 5.0.6 && $(state) == updated ]]'

echo "== 6. cut off half way, and a full disk"
check "the new files are on the disk before anything points to them" 'grep "^sync -f .*/mare.new " "$T/calls.log" | tail -1 | grep -q "5.0.5"'
W=$R/var/www; C=$R/etc/caddy/Caddyfile; good=$(md5sum < "$C")
release 5.0.7; mv "$W/mare" "$W/mare.old"; bash "$UPD" >/dev/null 2>&1        # between the two renames: no app folder at all
check "stopped between the two renames: the next check installs 5.0.7" '[[ $(appv) == 5.0.7 && $(conf MARE_VERSION) == 5.0.7 && $(state) == updated && ! -e $W/mare.old ]]'
# While a release was being tried whose settings are accepted but don't start: the old settings and the old app lie aside.
release 5.0.8; cp -a "$W/mare" "$W/mare.old"; sed -i "s/MARE_VERSION = '[^']*'/MARE_VERSION = '5.0.8'/" "$W/mare/app.js"; mv "$C" "$C.old"; echo 'does not start' > "$C"
n=$(grep -c "systemctl restart caddy" "$T/calls.log"); MARE_HEALTH_URL=http://127.0.0.1:9/app.js bash "$UPD" >/dev/null 2>&1
check "stopped while a bad release was being tried: the version before is back, with its settings and a restart" '[[ $(appv) == 5.0.7 && $(md5sum < "$C") == "$good" && $(state) == failed && ! -e $C.old ]] && (( $(grep -c "systemctl restart caddy" "$T/calls.log") > n ))'
release 5.0.9; touch "$T/full"; bash "$UPD" >/dev/null 2>&1
check "no room on the disk: nothing changes, and Settings says why" '[[ $(appv) == 5.0.7 && $(state) == failed ]] && grep -q "not enough room" "$W/mare/update.json"'
rm -f "$T/full"; bash "$UPD" >/dev/null 2>&1
check "with room again the same release is tried again" '[[ $(appv) == 5.0.9 && $(state) == updated ]]'

echo "RESULT: $([[ $FAIL == 0 ]] && echo OK || echo PROBLEMS)"
exit $FAIL
