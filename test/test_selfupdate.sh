#!/usr/bin/env bash
# The container's self-update (mare-update + mare.sh --apply), exercised in a scratch folder: nothing outside it is
# touched. "GitHub" is a local web server; caddy and systemctl are stand-ins that only record what they were asked
# (the units of the listening history are also checked with systemd-analyze, when this machine has it).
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
# systemctl also notes when somebody waits for the history's services (that could take as long as apt does), and makes the
# link that "enable" makes. apt-get brings Python when $T/apt-works exists; df says how many MB are free ($T/free).
cat > "$BIN/systemctl" <<EOF
#!/bin/bash
echo "systemctl \$*" >> "$T/calls.log"
[[ \$* == *mare-story* && \$* =~ (start|--now|stop) && \$* != *--no-block* ]] && echo "WAITED \$*" >> "$T/calls.log"
if [[ \$* == "enable -q mare-story.service" ]]; then
  mkdir -p "$R/etc/systemd/system/multi-user.target.wants"; touch "$R/etc/systemd/system/multi-user.target.wants/mare-story.service"
fi
exit 0
EOF
cat > "$BIN/apt-get" <<EOF
#!/bin/bash
echo "apt-get \$*" >> "$T/calls.log"
[[ \$* == *" install "* ]] || exit 0
[[ -f "$T/apt-works" ]] || { echo "E: Unable to fetch some archives" >&2; exit 100; }
mkdir -p "$R/usr/bin"; ln -sf "$(command -v python3)" "$R/usr/bin/python3"
EOF
printf '#!/bin/bash\necho "dpkg $*" >> %q\n' "$T/calls.log" > "$BIN/dpkg"
printf '#!/bin/bash\necho Avail; cat %q 2>/dev/null || echo 900\n' "$T/free" > "$BIN/df"
# sync notes which version is in place while it runs; cp fails while "$T/full" is there (a full disk)
printf '#!/bin/bash\necho "sync $* | $(grep -o "MARE_VERSION = [^;]*" %q)" >> %q\n' "$R/var/www/mare/app.js" "$T/calls.log" > "$BIN/sync"
printf '#!/bin/bash\n[[ -f %q ]] && { echo "cp: No space left on device" >&2; exit 1; }\nexec /bin/cp "$@"\n' "$T/full" > "$BIN/cp"
chmod +x "$BIN"/*; export PATH="$BIN:$PATH"

# --- a release = this repository's app + mare.sh, at a given version number
release() {   # release VERSION [INSTALLER] -> $G/src.tgz and the version GitHub shows
  local d=$T/rel/Mar--main; rm -rf "$T/rel"; mkdir -p "$d"
  cp -a app "$d/"; cp "${2:-mare.sh}" "$d/mare.sh"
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

echo "== 7. the listening history's program (mare-story): there, and never in the way"
SYS=$R/etc/systemd/system; ON=$SYS/multi-user.target.wants/mare-story.service
mark() { MARK=$(wc -l < "$T/calls.log"); }
asked() { tail -n +$((MARK + 1)) "$T/calls.log" | grep -c -- "$1"; }      # how often since mark
ASK="^systemctl start --no-block mare-story-setup.service"; AGAIN="^systemctl restart --no-block mare-story.service"
setup() { bash -c 'exec -a mare-story-setup sh "$0"' "$R/usr/local/bin/mare-story-setup" >"$T/setup.log" 2>&1; }
# (A problem here right after editing build/mare-story.py means: run build/build.sh first.)
check "program, setup job and both units are installed, nothing half-written left behind" \
  'cmp -s build/mare-story.py "$R/usr/local/bin/mare-story" && [[ -x $R/usr/local/bin/mare-story && -x $R/usr/local/bin/mare-story-setup && -f $SYS/mare-story.service && -f $SYS/mare-story-setup.service ]] && ! ls "$R"/usr/local/bin/*.new "$SYS"/*.new "$R"/etc/*.new >/dev/null 2>&1'
check "it runs as the user mare, comes back for ever, is stopped before Caddy when memory runs out, and mounts nothing" \
  'grep -qx "User=mare" "$SYS/mare-story.service" && grep -qx "Restart=always" "$SYS/mare-story.service" && grep -qx "StartLimitIntervalSec=0" "$SYS/mare-story.service" && grep -qx "OOMScoreAdjust=500" "$SYS/mare-story.service" && ! grep -Eq "^(Private|Protect(System|Home|Proc|Kernel|Control)|ProcSubset|ReadOnly|ReadWrite|Bind|Inaccessible)" "$SYS/mare-story.service"'
if command -v systemd-analyze >/dev/null; then
  mkdir -p "$T/units"; cp "$SYS/mare-story.service" "$T/units/"
  sed "s#=/usr/local/bin/#=$R/usr/local/bin/#" "$SYS/mare-story-setup.service" > "$T/units/mare-story-setup.service"
  systemd-analyze verify --man=no "$T"/units/*.service >"$T/verify.log" 2>&1; echo "exit $?" >>"$T/verify.log"
  check "systemd finds nothing to say about the units" '[[ $(cat "$T/verify.log") == "exit 0" ]]'; grep -v "^exit 0" "$T/verify.log"
else echo "  (left out: no systemd-analyze here)"; fi

mark; bash "$UPD"
check "no Python yet: the hourly check asks for it again, and still says all is well" '[[ $(asked "$ASK") == 1 && $(state) == current ]]'
printf 'MARE_PIN=abc123\n' >> "$R/etc/mare.conf"; mark; bash "$UPD"; sed -i '/^MARE_PIN=/d' "$R/etc/mare.conf"
check "also when the version is pinned" '[[ $(asked "$ASK") == 1 && $(state) == pinned ]]'
mark; release 5.1.0; bash "$UPD" >/dev/null 2>&1
check "a release installs without Python, says updated, and leaves the history alone" '[[ $(appv) == 5.1.0 && $(state) == updated && $(asked "$AGAIN") == 0 ]] && (( $(asked "$ASK") >= 1 ))'
echo 100 > "$T/free"; mark; setup; code=$?; rm "$T/free"
check "setup with a nearly full disk: installs nothing, says why" '[[ $code != 0 && $(asked "^apt-get") == 0 && ! -e $ON ]] && grep -q "Less than 150 MB" "$T/setup.log"'
mark; setup; code=$?
check "setup without internet: fails, switches nothing on" '[[ $code != 0 && ! -e $ON && $(asked "mare-story") == 0 ]] && grep -q "Python is not there yet" "$T/setup.log"'
check "it repairs an installation that was cut off before it uses apt, and waits for another apt" \
  '[[ $(tail -n +$((MARK + 1)) "$T/calls.log" | head -1) == dpkg*"--configure -a" ]] && (( $(asked "^apt-get.*DPkg::Lock::Timeout=.* install") == 1 ))'
mkdir -p "$R/usr/bin"; printf '#!/bin/sh\nexit 1\n' > "$R/usr/bin/python3"; chmod +x "$R/usr/bin/python3"; mark; bash "$UPD"; setup
check "Python only half there: setup is asked for again and goes to apt" '[[ $(asked "$ASK") == 1 && $(asked "^apt-get.* install") == 1 && ! -e $ON ]]'
touch "$T/apt-works"; mark; setup; code=$?
check "Python arrives: the program is switched on and started" '[[ $code == 0 && -e $ON && $(asked "^systemctl start --no-block mare-story.service") == 1 ]]'
mark; bash "$UPD"; check "from then on the hourly check leaves it alone" '[[ $(asked mare-story) == 0 && $(state) == current ]]'

mkdir -p "$R/var/lib/mare/story"; echo "ten years of plays" > "$R/var/lib/mare/story/history.db"
mark; release 5.1.1; bash "$UPD" >/dev/null 2>&1
check "a release with the same program doesn't restart it" '[[ $(appv) == 5.1.1 && $(asked "$AGAIN") == 0 && $(asked "$ASK") == 0 ]]'
sed "/<<'MARE_STORY_PY'/a # another program" mare.sh > "$T/other-program"; sed 's/^RestartSec=30s/RestartSec=31s/' mare.sh > "$T/other-unit"
mark; release 5.1.2 "$T/other-program"; MARE_HEALTH_URL=http://127.0.0.1:9/app.js bash "$UPD" >/dev/null 2>&1
check "a release that doesn't open leaves the program as it was" '[[ $(appv) == 5.1.1 && $(asked "mare-story") == 0 ]] && cmp -s build/mare-story.py "$R/usr/local/bin/mare-story"'
mark; release 5.1.3 "$T/other-program"; bash "$UPD" >/dev/null 2>&1
check "a changed program: exactly one restart" '[[ $(appv) == 5.1.3 && $(asked "$AGAIN") == 1 ]] && head -1 "$R/usr/local/bin/mare-story" | grep -q "another program"'
mark; release 5.1.4; bash "$UPD" >/dev/null 2>&1; one=$(asked "$AGAIN"); mark; release 5.1.5 "$T/other-unit"; bash "$UPD" >/dev/null 2>&1
check "a changed unit: exactly one restart" '[[ $one == 1 && $(asked "$AGAIN") == 1 ]] && grep -qx "RestartSec=31s" "$SYS/mare-story.service"'
check "the history itself is untouched by all that" '[[ $(cat "$R/var/lib/mare/story/history.db") == "ten years of plays" ]]'
eval "$(sed -n '/^put() {/,/^}/p' mare.sh)"; echo old > "$T/f"; : | put "$T/f" 644; code=$?
check "a file that came out empty (full disk) never replaces the old one" '[[ $code == 1 && $(cat "$T/f") == old && ! -e $T/f.new ]]'

# The installers of the releases before this program: 1.10.1 and 1.11.0, from this repository's history.
old_installer() {   # old_installer COMMIT -> the mare.sh that commit's build makes
  git show "$1:build/mare-geo.py" > "$T/old-geo.py" 2>/dev/null && git show "$1:build/mare.sh.in" 2>/dev/null \
    | sed -e "/^__GEO_SCRIPT__\$/{r $T/old-geo.py" -e 'd}' > "$T/old-$1" && [[ -s $T/old-$1 ]]
}
for o in 1.10.1:ccba389 1.11.0:366f2db; do v=${o%:*} c=${o#*:}
  old_installer "$c" || { echo "  (left out: going back to $v, commit $c isn't in this copy of the repository)"; continue; }
  mark; release "$v" "$T/old-$c"; bash "$UPD" >/dev/null 2>&1
  check "back to $v: installs, the program stays and is not touched" '[[ $(appv) == $v && $(conf MARE_VERSION) == $v && $(state) == updated && $(asked mare-story) == 0 && -s $R/usr/local/bin/mare-story ]]'
  check "  its updater knows nothing of the history (it reads the version, and rests)" '! grep -q mare-story "$UPD"'
  mark; release "5.2.${v##*.}" "$T/other-program"; bash "$UPD" >"$T/run.log" 2>&1
  check "  $v's own updater installs this release, once" '[[ $(appv) == 5.2.${v##*.} && $(state) == updated && $(asked "^caddy validate") == 1 ]] && ! grep -Eq "command not found|syntax error|unexpected" "$T/run.log"'
  check "  and the program comes along" 'grep -q mare-story "$UPD" && [[ $(asked "$AGAIN") == 1 ]]'
  release "5.3.${v##*.}"; bash "$UPD" >/dev/null 2>&1       # the ordinary program again, for the next round
done
rm -rf "$SYS"/mare-story* "$SYS/multi-user.target.wants" "$R"/usr/local/bin/mare-story* "$R/usr/bin/python3"
if old_installer ccba389; then
  cp "$T/old-ccba389" "$T/un/mare.sh"; cp -a app "$T/un/"; sed -i "s/MARE_VERSION = '[^']*'/MARE_VERSION = '1.10.1'/" "$T/un/app/app.js"; bash "$T/un/mare.sh" --apply "$T/un" >/dev/null 2>&1
  mark; release 5.4.0; bash "$UPD" >"$T/run.log" 2>&1
  check "a container on 1.10.1 that never had the program gets it, and asks for Python once" '[[ $(appv) == 5.4.0 && $(state) == updated && $(asked "^caddy validate") == 1 && $(asked "$ASK") == 1 ]] && cmp -s build/mare-story.py "$R/usr/local/bin/mare-story"'
fi
check "nobody ever waited for the history's services" '! grep "^WAITED" "$T/calls.log"'

echo "RESULT: $([[ $FAIL == 0 ]] && echo OK || echo PROBLEMS)"
exit $FAIL
