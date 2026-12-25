#!/usr/bin/env bash
# ============================================================================
#  Maré — Navidrome web client · all-in-one installer for Proxmox VE
#  Run on the Proxmox host shell:
#    bash -c "$(curl -fsSL https://raw.githubusercontent.com/danielsacosta4/Mar-/main/mare.sh)"
#  or, with the file copied over:   bash mare.sh
#
#  First run : creates a Debian LXC, installs Caddy, installs Maré and
#              connects it to Navidrome.
#  Next runs : finds the Maré container and updates it in place
#              (your settings are kept).
#  In between: the container checks GitHub every hour and installs new
#              releases by itself (mare.sh --apply, run by mare-update).
#
#  The app itself is downloaded from the Maré repository on GitHub (the
#  same version as this script); the Debian template and Caddy come from
#  their own repositories.
# ============================================================================
set -Eeuo pipefail
# The new container has no locales yet; use the built-in one so apt/perl stay quiet.
export LANG=C.UTF-8 LC_ALL=C.UTF-8
unset LANGUAGE

MARE_VERSION="1.11.0"
TAG="mare"
# Where the app comes from: the repository as a tarball (override for testing).
# To go back to an earlier release, use that release's commit (listed with every release) in both places: this script
# writes the web server's settings, so they come back only with the script of that release.
#   MARE_REF=<commit> bash -c "$(curl -fsSL https://raw.githubusercontent.com/danielsacosta4/Mar-/<commit>/mare.sh)"
# Installing a chosen release also PINS it: the container then stops updating itself until this command is run plainly.
MARE_PIN=${MARE_REF:-}
MARE_REF=${MARE_REF:-refs/heads/main}
MARE_SOURCE=${MARE_SOURCE:-https://codeload.github.com/danielsacosta4/Mar-/tar.gz/$MARE_REF}
# The container checks GitHub every hour and installs new releases by itself. MARE_AUTOUPDATE=0 switches that off.
MARE_AUTOUPDATE=${MARE_AUTOUPDATE:-1}
APP_VERSION=

# ---------- look ----------
B=$'\e[1m'; D=$'\e[2m'; G=$'\e[32m'; R=$'\e[31m'; Y=$'\e[33m'; C=$'\e[36m'; N=$'\e[0m'
step() { printf '\n%s\n' "${B}${C}==>${N} ${B}$*${N}"; }
ok()   { printf '  %s %s\n' "${G}✓${N}" "$*"; }
warn() { printf '  %s %s\n' "${Y}!${N}" "$*"; }
die()  { printf '\n  %s %s\n\n' "${R}✗${N}" "${B}$*${N}" >&2; exit 1; }
trap 'die "Something failed on line $LINENO. Copy the output above and send it over."' ERR

ask() {   # ask VAR "Question" "default"
  local __v=$1 __q=$2 __d=${3:-} __a=""
  while :; do
    if [[ -n $__d ]]; then read -r -p "  $__q ${D}[$__d]${N}: " __a </dev/tty; __a=${__a:-$__d}
    else read -r -p "  $__q: " __a </dev/tty; fi
    [[ -n $__a ]] && break
  done
  printf -v "$__v" '%s' "$__a"
}
yesno() { # yesno "Question" Y|N
  local a; read -r -p "  $1 ${D}[$( [[ $2 == Y ]] && echo Y/n || echo y/N )]${N}: " a </dev/tty
  a=${a:-$2}; [[ $a =~ ^[Yy] ]]
}

banner() {
  printf '%s\n' "${B}"
  printf '   __  __                 \n'
  printf '  |  \\/  | __ _ _ __ ___  \n'
  printf '  | |\\/| |/ _` | '"'"'__/ _ \\ \n'
  printf '  | |  | | (_| | | |  __/ \n'
  printf '  |_|  |_|\\__,_|_|  \\___| %s\n' "${N}${D}v${MARE_VERSION} · Navidrome web client${N}"
  printf '\n'
}

# ---------- the app ----------
fetch_app() {   # fetch_app DIR -> the app's files in DIR, APP_VERSION set
  local tgz
  tgz=$(mktemp)
  curl -fsSL -m 120 --retry 3 "$MARE_SOURCE" -o "$tgz" \
    || { rm -f "$tgz"; die "Couldn't download Maré from GitHub. Check the host's internet access and try again; nothing was changed."; }
  mkdir -p "$1"
  tar xzf "$tgz" -C "$1" --strip-components=2 --wildcards '*/app/*' 2>/dev/null \
    || { rm -f "$tgz"; die "The download from GitHub was damaged. Try again; nothing was changed."; }
  rm -f "$tgz"
  [[ -f $1/index.html && -f $1/app.js ]] || die "The download from GitHub is missing the app. Try again; nothing was changed."
  APP_VERSION=$(grep -o "MARE_VERSION = '[^']*'" "$1/app.js" | head -1 | cut -d"'" -f2)
  APP_VERSION=${APP_VERSION:-$MARE_VERSION}
}

# Caddy waits for open streams before it stops (5 s by default, in which nothing else is answered). Told to quit first,
# it is back within a few hundredths of a second, and the song that was playing carries on.
restart_caddy() { systemctl kill -s QUIT caddy >/dev/null 2>&1 || true; systemctl restart caddy || true; }

caddyfile() {   # caddyfile NAVIDROME_URL
  local url=${1%/} scheme hostport base rewrite="" tls=""
  scheme=$(sed -E 's#^(https?)://.*#\1#' <<<"$url")
  hostport=$(sed -E 's#^https?://([^/]+).*#\1#' <<<"$url")
  base=$(sed -E 's#^https?://[^/]+##' <<<"$url")
  [[ -n $base ]] && rewrite=$'\n'"		rewrite * ${base}{uri}"
  [[ $scheme == https ]] && tls=$'\n\t\t\ttransport http {\n\t\t\t\ttls_insecure_skip_verify\n\t\t\t}'
  cat <<EOF
# Maré — written by mare.sh; re-running the script rewrites this file.
{
	admin off
	# A restart waits for the song being streamed; one second is enough, the player picks it up again where it was.
	grace_period 1s
	# When Navidrome is down, Caddy notes every call it couldn't pass on, and the address of a Navidrome call carries its
	# sign-in. The container's log gets the beginning of the address without the part after the "?", and none of the headers.
	log default {
		format filter {
			wrap json
			fields {
				request>uri regexp "(?s)^([^?#%]{0,100}).*$" "\$1"
				request>host regexp "(?s)^(.{0,100}).*$" "\$1"
				request>headers delete
			}
		}
	}
	# Room for saving a playlist of several thousand songs in one call; the default (1 MB) would let a few dozen odd calls
	# take most of a small container's memory.
	servers {
		max_header_size 256KB
	}
}

:80 {
	encode zstd gzip

	# Subsonic API, audio streams and cover art go to Navidrome.
	handle /rest/* {${rewrite}
		reverse_proxy ${scheme}://${hostport} {
			flush_interval -1
			header_up Host {upstream_hostport}
			# Maré itself is reached over plain http (from the proxy in front of it). Passed on, that reads as "this
			# request began insecure", and a proxy in front of Navidrome then answers every call with a redirect.
			header_up X-Forwarded-Proto ${scheme}${tls}
		}
	}

	# MusicBrainz (discographies), with the User-Agent MusicBrainz asks clients to send.
	handle_path /mb/* {
		rewrite * /ws/2{uri}
		reverse_proxy https://musicbrainz.org {
			header_up Host musicbrainz.org
			header_up User-Agent "Mare/1 ( https://github.com/danielsacosta4/Mar- )"
			header_up -X-Forwarded-For
			header_up -X-Real-IP
		}
	}

	# MusicBrainz sign-in (sending star ratings): token exchange without CORS trouble.
	handle_path /mbo/* {
		rewrite * /oauth2{uri}
		reverse_proxy https://musicbrainz.org {
			header_up Host musicbrainz.org
			header_up User-Agent "Mare/1 ( https://github.com/danielsacosta4/Mar- )"
			header_up -X-Forwarded-For
			header_up -X-Real-IP
		}
	}

	# ListenBrainz API (personal playlists, stats, radio), so the browser only talks to this server.
	handle_path /lb/* {
		reverse_proxy https://api.listenbrainz.org {
			header_up Host api.listenbrainz.org
			header_up -X-Forwarded-For
			header_up -X-Real-IP
		}
	}

	# Where the library's artists are from, looked up by this container itself (mare-geo) for every device.
	# It lives outside the app folder, so an update can't remove it; a 404 until the lookups are set up.
	handle /geo.json {
		root * /var/lib/mare/geo
		header Cache-Control "no-cache"
		file_server
	}

	# The listening history kept by this container (mare-story, a program of its own on a local port). It checks the
	# Navidrome sign-in itself. Without it (or while it is away) this answers 502, which the app reads as "not there".
	handle /story/* {
		reverse_proxy 127.0.0.1:7345 {
			header_up -X-Forwarded-For
			header_up -X-Real-IP
		}
	}

	# The app.
	handle {
		root * /var/www/mare
		@shell path / /index.html *.js *.css /manifest.webmanifest
		header @shell Cache-Control "no-cache"
		@fonts path /fonts/*
		header @fonts Cache-Control "public, max-age=2592000"
		try_files {path} /index.html
		file_server
	}
}
EOF
}

# put FILE MODE: takes the new contents on stdin; true only when that changed the file. Written beside it and moved into
# place, so there is never half a file (full disk, power cut), and a script that is running keeps the copy it started with.
# (Bash reads a script as it goes: an updater overwritten by a longer one while it ran installed the release twice.)
put() {
  if cat >"$1.new" && [[ -s $1.new ]] && ! cmp -s "$1.new" "$1" && chmod "$2" "$1.new" && mv -f "$1.new" "$1"; then return 0; fi
  rm -f "$1.new"; return 1
}

write_conf() {   # write_conf NAVIDROME VERSION PIN AUTOUPDATE
  printf 'NAVIDROME=%q\nMARE_VERSION=%q\nMARE_PIN=%q\nMARE_AUTOUPDATE=%q\n' "$1" "$2" "$3" "$4"
}

# ---------- self-update (inside the container) ----------
# The bootstrap the timer runs every hour. Small on purpose: it only finds out whether GitHub has another version and
# then hands over to that release's own mare.sh (--apply), so the install logic always matches the release.
updater_script() {
  cat <<'EOF'
#!/usr/bin/env bash
# Maré self-update. Written by mare.sh; every update rewrites it. Runs from mare-update.timer.
set -u
ROOT=${MARE_ROOT:-}
CONF=$ROOT/etc/mare.conf
[ -r "$CONF" ] || exit 0
. "$CONF"
STATUS=$ROOT/var/www/mare/update.json
RAW=${MARE_RAW:-https://raw.githubusercontent.com/danielsacosta4/Mar-/main}
SRC=${MARE_SOURCE:-https://codeload.github.com/danielsacosta4/Mar-/tar.gz/refs/heads/main}
say() {   # say STATE NOTE -> the line Settings shows
  printf '{"checked":"%s","installed":"%s","state":"%s","note":"%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${MARE_VERSION:-}" "$1" "$2" \
    > "$STATUS.tmp" 2>/dev/null && mv "$STATUS.tmp" "$STATUS" && chmod a+r "$STATUS"
}
[ "${MARE_AUTOUPDATE:-1}" = 1 ] || { say off "Automatic updates are switched off"; exit 0; }
[ -z "${MARE_PIN:-}" ] || { say pinned "Kept on this version on purpose"; exit 0; }
latest=$(curl -fsSL -m 30 "$RAW/app/sw.js" 2>/dev/null | grep -o "VERSION = '[^']*'" | head -1 | cut -d"'" -f2)
[ -n "$latest" ] || { say offline "Could not reach GitHub"; exit 0; }
[ "$latest" != "${MARE_VERSION:-}" ] || { say current ""; exit 0; }
if [ "$latest" = "$(cat "$ROOT/var/lib/mare/failed" 2>/dev/null)" ]; then
  say failed "Version $latest did not start here and was undone. Waiting for the next release."; exit 0
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if ! curl -fsSL -m 180 --retry 3 "$SRC" -o "$tmp/src.tgz" 2>/dev/null \
  || ! tar xzf "$tmp/src.tgz" -C "$tmp" --strip-components=1 2>/dev/null \
  || [ ! -f "$tmp/mare.sh" ] || [ ! -f "$tmp/app/app.js" ]; then
  say offline "The download of version $latest failed. Trying again in an hour."; exit 0
fi
bash "$tmp/mare.sh" --apply "$tmp"
EOF
}

updater_service() {
  printf '%s\n' '[Unit]' 'Description=Maré: check GitHub for a new release and install it' 'After=network-online.target' '' \
    '[Service]' 'Type=oneshot' 'ExecStart=/usr/local/bin/mare-update'
}
updater_timer() {
  printf '%s\n' '[Unit]' 'Description=Maré: hourly update check' '' \
    '[Timer]' 'OnBootSec=2min' 'OnUnitActiveSec=1h' 'RandomizedDelaySec=5min' '' '[Install]' 'WantedBy=timers.target'
}

# Write the updater into the container's file system (ROOT is only non-empty in tests) and switch its timer on or off.
# ---- Globe lookups on the server (1.9.0): /usr/local/bin/mare-geo (build/mare-geo.py, put in here by build.sh),
# run every hour as the user "mare". It asks MusicBrainz where the library's artists are from, once for all devices.
geo_script() {
  cat <<'MARE_GEO_PY'
#!/usr/bin/env python3
# Maré: where your artists are from, looked up once on the server for every device (1.9.0).
# Installed by mare.sh as /usr/local/bin/mare-geo and run by mare-geo.timer. It reads the artist list from Navidrome,
# asks MusicBrainz about each artist it doesn't know yet (about one a second) and writes the answers to
# /var/lib/mare/geo/geo.json, which the app reads instead of asking MusicBrainz from every browser.
# The rules are the same as Geo.find / pick / area / placeOf in app/atlas.js; keep the two in step.
# Standard library only.
import json, os, re, shlex, ssl, sys, time, unicodedata
import urllib.error, urllib.parse, urllib.request

ROOT = os.environ.get('MARE_ROOT', '')
CONF = ROOT + '/etc/mare.conf'
LOGIN = ROOT + '/etc/mare-navidrome'
OUT = ROOT + '/var/lib/mare/geo/geo.json'
MB = os.environ.get('MARE_MB', 'https://musicbrainz.org/ws/2').rstrip('/')
GAP = float(os.environ.get('MARE_MB_GAP', '1.1'))          # seconds between questions (their limit is one a second)
AGAIN_DAYS = 30                                            # artists that weren't found are asked about again after this


class Busy(Exception):
    """MusicBrainz said "slow down" or couldn't be reached: stop, keep what we have, carry on at the next run."""


def settings(path):
    """KEY=value lines as mare.sh writes them (shell-quoted)."""
    out = {}
    try:
        for line in open(path, encoding='utf-8'):
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                k, v = line.split('=', 1)
                parts = shlex.split(v)
                out[k] = parts[0] if parts else ''
    except OSError:
        pass
    return out


def norm(s):
    """The app's norm() (app/discover.js): how two spellings of a name are compared."""
    s = unicodedata.normalize('NFKD', str(s or ''))
    s = re.sub('[̀-ͯ]', '', s).lower()
    s = re.sub(r'\s*[(\[].*?(remaster|live|version|edit|mix|mono|stereo|deluxe|feat|ft\.|with|bonus|demo|acoustic|instrumental).*?[)\]]', '', s)
    s = re.sub(r'\s+-\s+.*(remaster|version|live|edit|mix|mono|stereo).*$', '', s)
    s = re.sub(r'\s+(feat\.?|ft\.?|featuring)\s+.*$', '', s)
    s = s.replace('&', ' and ')
    s = ''.join(c if unicodedata.category(c)[0] in 'LN' else ' ' for c in s)
    s = re.sub(r' +', ' ', s)
    s = re.sub(r'^the ', '', s)
    return s.strip()


last = [0.0]
VERSION = ['1.9']                                          # major.minor of the installed Maré, for the User-Agent


def mb(path, params=None):
    """One question to MusicBrainz, politely spaced; three tries when it is busy."""
    url = '%s/%s?%s' % (MB, path, urllib.parse.urlencode(dict(params or {}, fmt='json')))
    for attempt in range(3):
        wait = last[0] + GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        last[0] = time.time()
        req = urllib.request.Request(url, headers={'Accept': 'application/json',
                                                   'User-Agent': 'Mare/%s ( https://github.com/danielsacosta4/Mar- )' % VERSION[0]})
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            if e.code in (503, 429):
                time.sleep(min(2.5 * (attempt + 1), GAP * 3 + 0.01))
                continue
            raise
        except (urllib.error.URLError, OSError, ValueError):
            raise Busy()
    raise Busy()


def pick(found, name):
    """Of the search results, the one that IS this artist: same name or alias. The top hit always scores 100."""
    n = norm(name)
    for x in found or []:
        if x.get('score', 100) >= 85 and (norm(x.get('name')) == n or any(norm(al.get('name')) == n for al in x.get('aliases') or [])):
            return x
    return None


def code_of(area):
    area = area or {}
    c1 = (area.get('iso-3166-1-codes') or [None])[0]
    if c1:
        return c1
    c2 = (area.get('iso-3166-2-codes') or [None])[0]
    return c2[:2] if c2 else ''


def country_of_area(area, areas):
    """Many people are filed under a town: walk up through "part of" until something carries a country code."""
    trail, code, aid = [], '', (area or {}).get('id')
    hop = 0
    while aid and hop < 5 and not code:
        hop += 1
        if aid in areas:
            code = '' if areas[aid] == '-' else areas[aid]
            break
        trail.append(aid)
        r = mb('area/' + aid, {'inc': 'area-rels'})
        if not isinstance(r, dict) or r.get('error'):
            raise Busy()
        code = code_of(r)
        if code:
            break
        up = next((x.get('area') for x in r.get('relations') or []
                   if x.get('type') == 'part of' and x.get('direction') == 'backward' and x.get('area')), None)
        if not up:
            break
        code = code_of(up)
        aid = up.get('id')
    for t in trail:
        areas[t] = code or '-'
    return code


def place_of(a):
    """Where the artist formed or was born, finer than the country: ['c', name, id] (a town) or ['r', …] (a region); 0 if none."""
    home = (a.get('area') or {}).get('id')
    for which in ('begin', 'area'):
        ar = (a.get('begin-area') or a.get('begin_area')) if which == 'begin' else a.get('area')
        if not ar or not ar.get('id') or ar.get('type') == 'Country' or ar.get('iso-3166-1-codes'):
            continue
        if (not ar.get('type')) if which == 'area' else (ar.get('id') == home):
            continue
        return ['r' if ar.get('type') == 'Subdivision' else 'c', ar.get('name') or '', ar['id']]
    return 0


def find(artist):
    """The artist as MusicBrainz knows them, or None."""
    name = artist.get('name') or ''
    if re.match(r'^(various artists|\[?unknown artist\]?)$', name, re.I):
        return None
    if artist.get('musicBrainzId'):
        try:
            return mb('artist/' + artist['musicBrainzId'])
        except urllib.error.HTTPError as e:
            if e.code in (404, 400):
                return None
            raise
    clean = re.sub(r'["\\]', ' ', name).strip()
    bare = re.sub(r'^the\s+', '', clean, flags=re.I)
    for q in ([clean, bare] if bare != clean else [clean]):
        r = mb('artist', {'query': 'artist:"%s" OR alias:"%s"' % (q, q), 'limit': 5})
        if not isinstance(r, dict) or not isinstance(r.get('artists'), list):
            raise Busy()            # an answer without a result list is "slow down", not "not found"
        a = pick(r['artists'], name) or pick(r['artists'], bare)
        if a:
            return a
    return None


def lookup(artist, data):
    a = find(artist)
    if not a:
        return '-'
    data['p'][artist['id']] = place_of(a)
    return (a.get('country') or country_of_area(a.get('begin-area') or a.get('begin_area'), data['areas'])
            or country_of_area(a.get('area'), data['areas']) or '-')


def navidrome_artists(base, login):
    """The album artists, as the Artists page lists them. Returns (list, None) or (None, why it failed)."""
    q = urllib.parse.urlencode({'u': login.get('NAV_USER', ''), 't': login.get('NAV_TOKEN', ''), 's': login.get('NAV_SALT', ''),
                                'v': '1.16.1', 'c': 'Mare', 'f': 'json'})
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE          # like Maré's own web server: a home server's certificate may be its own
    try:
        with urllib.request.urlopen('%s/rest/getArtists.view?%s' % (base.rstrip('/'), q), timeout=30, context=ctx) as res:
            r = json.load(res).get('subsonic-response') or {}
    except (urllib.error.URLError, OSError, ValueError):
        return None, 'Navidrome did not answer.'
    if r.get('status') != 'ok':
        return None, 'Navidrome refused the login "%s": %s.' % (login.get('NAV_USER', ''), ((r.get('error') or {}).get('message') or 'no reason given').rstrip('.'))
    out = []
    for index in (r.get('artists') or {}).get('index') or []:
        for a in index.get('artist') or []:
            if a.get('id'):
                out.append({'id': a['id'], 'name': a.get('name') or '', 'musicBrainzId': a.get('musicBrainzId') or ''})
    return out, None


def save(data):
    data['at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)                     # never a half-written file


def main():
    conf, login = settings(CONF), settings(LOGIN)
    if not conf.get('NAVIDROME') or not login.get('NAV_USER') or not login.get('NAV_TOKEN'):
        return 0                             # not set up: every browser keeps doing its own lookups
    try:
        data = json.load(open(OUT, encoding='utf-8'))
        if data.get('v') != 1:
            raise ValueError
    except (OSError, ValueError):
        data = {'v': 1}
    for key in ('a', 'p', 'areas', 't'):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    VERSION[0] = '.'.join((conf.get('MARE_VERSION') or '1.9').split('.')[:2])

    artists, why = navidrome_artists(conf['NAVIDROME'], login)
    if artists is None:
        data.update(state='failed', note=why)
        save(data)
        print('mare-geo: ' + why, file=sys.stderr)
        return 0

    ids = {a['id'] for a in artists}
    for key in ('a', 'p', 't'):              # artists that left the library
        for gone in [k for k in data[key] if k not in ids]:
            del data[key][gone]
    today = int(time.time() // 86400)

    def todo(a):
        have = data['a'].get(a['id'])
        if not have:
            return True
        if have == '-':
            return today - data['t'].get(a['id'], today) >= AGAIN_DAYS
        return a['id'] not in data['p']
    waiting = [a for a in artists if todo(a)]
    data.update(total=len(artists), pending=len(waiting), state='working' if waiting else 'ok', note='')
    save(data)

    done = 0
    for a in waiting:
        try:
            if data['a'].get(a['id']) not in (None, '', '-'):
                found = find(a)                                         # placed in a country already: only the town is missing
                data['p'][a['id']] = place_of(found) if found else 0
            else:
                c = lookup(a, data)
                data['a'][a['id']] = c
                if c == '-':
                    data['t'][a['id']] = today
                    data['p'].pop(a['id'], None)
                else:
                    data['t'].pop(a['id'], None)
                    data['p'].setdefault(a['id'], 0)
        except Busy:
            data.update(state='working', note='MusicBrainz asked to slow down; carrying on at the next run.')
            break
        except urllib.error.HTTPError:
            data['a'][a['id']] = '-'                                    # a question MusicBrainz can't parse: not found
            data['t'][a['id']] = today
        done += 1
        data['pending'] = len(waiting) - done
        if done % 20 == 0:
            save(data)
    else:
        data.update(state='ok', note='')
    data['pending'] = len(waiting) - done
    save(data)
    print('mare-geo: %d artists, %d looked up now, %d still waiting' % (len(artists), done, data['pending']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
MARE_GEO_PY
}
geo_service() {
  printf '%s\n' '[Unit]' "Description=Maré: look up where the library's artists are from" 'After=network-online.target' '' \
    '[Service]' 'Type=oneshot' 'User=mare' 'NoNewPrivileges=yes' 'ExecStart=/usr/bin/python3 /usr/local/bin/mare-geo'
}
geo_timer() {
  printf '%s\n' '[Unit]' 'Description=Maré: hourly artist lookups' '' \
    '[Timer]' 'OnBootSec=3min' 'OnUnitActiveSec=1h' 'RandomizedDelaySec=5min' '' '[Install]' 'WantedBy=timers.target'
}
# Inside the container (or a test root): the job's files, its user and its folder. The timer only runs when a login
# has been saved (by the host command) and Python is there. An update never asks for the login or changes it.
install_geo_local() {
  local root=${MARE_ROOT:-}
  mkdir -p "$root/usr/local/bin" "$root/etc/systemd/system" "$root/var/lib/mare/geo"
  geo_script >"$root/usr/local/bin/mare-geo"; chmod 755 "$root/usr/local/bin/mare-geo"
  geo_service >"$root/etc/systemd/system/mare-geo.service"
  geo_timer >"$root/etc/systemd/system/mare-geo.timer"
  if [[ -z $root ]]; then
    id mare >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin -d /var/lib/mare mare >/dev/null 2>&1 || true
    chown mare: /var/lib/mare/geo 2>/dev/null || true
    chmod 755 /var/lib/mare /var/lib/mare/geo 2>/dev/null || true
    chmod 644 /etc/mare.conf 2>/dev/null || true     # the job (user "mare") reads the Navidrome address from it
    if [[ -f /etc/mare-navidrome ]]; then chown mare: /etc/mare-navidrome 2>/dev/null || true; chmod 600 /etc/mare-navidrome; fi
  fi
  systemctl daemon-reload >/dev/null 2>&1 || true
  if [[ -s $root/etc/mare-navidrome ]] && { [[ -n $root ]] || command -v python3 >/dev/null 2>&1; }; then
    systemctl enable -q --now mare-geo.timer >/dev/null 2>&1 || true
  else systemctl disable -q --now mare-geo.timer >/dev/null 2>&1 || true; fi
}
install_updater_local() {   # install_updater_local AUTOUPDATE
  local root=${MARE_ROOT:-}
  mkdir -p "$root/usr/local/bin" "$root/etc/systemd/system" "$root/var/lib/mare"
  updater_script | put "$root/usr/local/bin/mare-update" 755 || true     # it is running right now
  updater_service >"$root/etc/systemd/system/mare-update.service"
  updater_timer >"$root/etc/systemd/system/mare-update.timer"
  systemctl daemon-reload >/dev/null 2>&1 || true
  if [[ $1 == 1 ]]; then systemctl enable -q --now mare-update.timer >/dev/null 2>&1 || true
  else systemctl disable -q --now mare-update.timer >/dev/null 2>&1 || true; fi
}

# mare.sh --apply DIR: install the release unpacked in DIR, from inside the container. Undoes itself if Maré
# doesn't answer with the new version afterwards.
apply_local() {
  local src=$1 root=${MARE_ROOT:-} conf www cf nav was pin auto new changed=0 okh=0 url
  trap - ERR
  conf=$root/etc/mare.conf; www=$root/var/www; cf=$root/etc/caddy/Caddyfile
  [[ -r $conf && -f $src/app/app.js ]] || { echo "mare.sh --apply: nothing to do here" >&2; exit 1; }
  nav=$(. "$conf"; printf %s "${NAVIDROME:-}"); was=$(. "$conf"; printf %s "${MARE_VERSION:-}")
  pin=$(. "$conf"; printf %s "${MARE_PIN:-}"); auto=$(. "$conf"; printf %s "${MARE_AUTOUPDATE:-1}")
  new=$(grep -o "MARE_VERSION = '[^']*'" "$src/app/app.js" | head -1 | cut -d"'" -f2)
  url=${MARE_HEALTH_URL:-http://127.0.0.1/app.js}
  status() {   # status INSTALLED STATE NOTE
    printf '{"checked":"%s","installed":"%s","state":"%s","note":"%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" "$2" "$3" >"$www/mare/update.json"
    chmod a+r "$www/mare/update.json"
  }
  refuse() {   # refuse NOTE: this release is not installed and not tried again
    mkdir -p "$root/var/lib/mare"; printf '%s\n' "$new" >"$root/var/lib/mare/failed"
    status "$was" failed "$1"; echo "mare-update: $1" >&2; exit 1
  }
  noroom() {   # nothing was changed yet: the next hourly check tries again
    rm -rf "$www/mare.new" "$cf.new" "$cf.old"
    status "$was" failed "There was not enough room on the container's disk for version $new. Trying again in an hour." || true
    echo "mare-update: no room for $new" >&2; exit 1
  }
  # An update that was cut off half way (a power cut) has left the version it set aside: that one comes back first.
  if [[ -d $www/mare.old ]] && ! grep -q "MARE_VERSION = '$was'" "$www/mare/app.js" 2>/dev/null; then
    [[ ! -s $cf.old ]] || { mv -f "$cf.old" "$cf"; restart_caddy; }
    rm -rf "$www/mare"; mv "$www/mare.old" "$www/mare"
  fi
  [[ -n $new && -n $nav ]] || refuse "Version ${new:-?} could not be read; it was not installed."

  rm -rf "$www/mare.new" "$www/mare.old" "$cf.old"
  mkdir -p "$www/mare.new" && cp -a "$src/app/." "$www/mare.new/" && chmod -R a+rX "$www/mare.new" || noroom
  caddyfile "$nav" >"$cf.new" || noroom
  if ! caddy validate --config "$cf.new" --adapter caddyfile >/dev/null 2>&1; then
    rm -rf "$www/mare.new" "$cf.new"; refuse "Version $new has a server configuration this container rejects; it was not installed."
  fi
  cmp -s "$cf.new" "$cf" || changed=1
  if ((changed)); then cp -p "$cf" "$cf.old" || noroom; fi
  # Onto the disk before anything points to it: after a power cut the settings said "installed" and every file was empty.
  sync -f "$www/mare.new" "$cf.new" 2>/dev/null || sync

  mv "$www/mare" "$www/mare.old" && mv "$www/mare.new" "$www/mare"
  if ((changed)); then mv "$cf.new" "$cf"; restart_caddy; else rm -f "$cf.new"; fi
  for _ in $(seq 1 10); do
    # Read the whole file first: "curl | grep -q" stops reading at the version line, curl then reports a failed write,
    # and with a big enough app.js a healthy release was undone (1.10.0 passed 7 times in 10, 1.10.1 never).
    page=$(curl -fsS -m 5 "$url" 2>/dev/null) || page=
    if [[ $page == *"MARE_VERSION = '$new'"* ]]; then okh=1; break; fi
    sleep "${MARE_HEALTH_WAIT:-2}"
  done
  if ((!okh)); then   # put everything back
    if ((changed)); then mv "$cf.old" "$cf"; restart_caddy; fi     # the music first
    rm -rf "$www/mare"; mv "$www/mare.old" "$www/mare"
    refuse "Version $new did not start here and was undone. Waiting for the next release."
  fi

  write_conf "$nav" "$new" "$pin" "$auto" | put "$conf" 644 || true
  rm -rf "$www/mare.old" "$cf.old" "$root/var/lib/mare/failed"
  install_updater_local "$auto"
  install_geo_local
  status "$new" updated "Updated from ${was:-an earlier version}"
  echo "mare-update: installed $new (was ${was:-?})"
}

# Host side: put the updater into the container and let it report straight away.
push_updater() {   # push_updater CTID
  local id=$1 tmp
  tmp=$(mktemp -d)
  updater_script >"$tmp/mare-update"; updater_service >"$tmp/mare-update.service"; updater_timer >"$tmp/mare-update.timer"
  pct push "$id" "$tmp/mare-update" /usr/local/bin/mare-update
  pct push "$id" "$tmp/mare-update.service" /etc/systemd/system/mare-update.service
  pct push "$id" "$tmp/mare-update.timer" /etc/systemd/system/mare-update.timer
  pct exec "$id" -- sh -c "
    chmod 755 /usr/local/bin/mare-update; mkdir -p /var/lib/mare; rm -f /var/lib/mare/failed
    systemctl daemon-reload >/dev/null 2>&1 || true
    if [ '$MARE_AUTOUPDATE' = 1 ]; then systemctl enable -q --now mare-update.timer >/dev/null 2>&1 || true
    else systemctl disable -q --now mare-update.timer >/dev/null 2>&1 || true; fi
    systemctl start --no-block mare-update.service >/dev/null 2>&1 || true"
  rm -rf "$tmp"
}
# The server can look up where the artists are from once, for every device. It needs a Navidrome login for that.
# Only the user name and the one-way token Navidrome's own login uses are kept; the password itself is not.
GEO_LOGIN_FILE=""; GEO_USER=""
ask_geo_login() {   # ask_geo_login CTID NAVIDROME_URL
  local id=$1 nav=$2 have user="" pass="" salt token
  have=$(pct exec "$id" -- sh -c '. /etc/mare-navidrome 2>/dev/null; printf %s "${NAV_USER:-}"' 2>/dev/null || true)
  if [[ -n $have ]]; then
    GEO_USER=$have
    yesno "The globe's lookups run on this server as Navidrome user \"$have\". Change that login?" N || return 0
  else
    echo "  ${D}Maré can find out where your artists are from once, on this server, for all your devices.${N}"
    echo "  ${D}It needs a Navidrome login for that: your own, or a separate user. Just press Enter to skip.${N}"
  fi
  read -r -p "  Navidrome user for the lookups ${D}[skip]${N}: " user </dev/tty || true
  [[ -n $user ]] || return 0
  read -r -s -p "  Password for $user ${D}(not shown, and not kept)${N}: " pass </dev/tty || true
  echo
  salt=$(head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n')
  token=$(printf '%s%s' "$pass" "$salt" | md5sum | cut -d' ' -f1); pass=""
  if pct exec "$id" -- curl -fsSk -m 10 -G "$nav/rest/ping.view" --data-urlencode "u=$user" --data-urlencode "t=$token" \
       --data-urlencode "s=$salt" -d v=1.16.1 -d c=Mare -d f=json 2>/dev/null | grep -Eq '"status" *: *"ok"'; then
    GEO_LOGIN_FILE=$(mktemp); chmod 600 "$GEO_LOGIN_FILE"
    printf 'NAV_USER=%q\nNAV_TOKEN=%q\nNAV_SALT=%q\n' "$user" "$token" "$salt" >"$GEO_LOGIN_FILE"
    GEO_USER=$user
    ok "Navidrome accepts that login"
  else
    warn "Navidrome didn't accept that login, so nothing was saved. Run this command again to retry."
  fi
}
push_geo() {   # push_geo CTID: the job's files, a login just given (if any), Python when a login exists
  local id=$1 tmp
  tmp=$(mktemp -d)
  geo_script >"$tmp/mare-geo"; geo_service >"$tmp/mare-geo.service"; geo_timer >"$tmp/mare-geo.timer"
  pct push "$id" "$tmp/mare-geo" /usr/local/bin/mare-geo
  pct push "$id" "$tmp/mare-geo.service" /etc/systemd/system/mare-geo.service
  pct push "$id" "$tmp/mare-geo.timer" /etc/systemd/system/mare-geo.timer
  if [[ -n $GEO_LOGIN_FILE ]]; then pct push "$id" "$GEO_LOGIN_FILE" /etc/mare-navidrome; rm -f "$GEO_LOGIN_FILE"; GEO_LOGIN_FILE=""; fi
  pct exec "$id" -- sh -c '
    chmod 755 /usr/local/bin/mare-geo
    id mare >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin -d /var/lib/mare mare >/dev/null 2>&1 || true
    mkdir -p /var/lib/mare/geo; chown mare: /var/lib/mare/geo 2>/dev/null || true; chmod 755 /var/lib/mare /var/lib/mare/geo
    chmod 644 /etc/mare.conf 2>/dev/null || true
    systemctl daemon-reload >/dev/null 2>&1 || true
    if [ -s /etc/mare-navidrome ]; then
      chown mare: /etc/mare-navidrome 2>/dev/null || true; chmod 600 /etc/mare-navidrome
      command -v python3 >/dev/null 2>&1 || { export DEBIAN_FRONTEND=noninteractive; apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq python3 >/dev/null 2>&1 || true; }
      if command -v python3 >/dev/null 2>&1; then
        systemctl enable -q --now mare-geo.timer >/dev/null 2>&1 || true
        systemctl start --no-block mare-geo.service >/dev/null 2>&1 || true
      fi
    else systemctl disable -q --now mare-geo.timer >/dev/null 2>&1 || true; fi'
  rm -rf "$tmp"
}
geo_line() {
  if [[ -n $GEO_USER ]]; then echo "by this server, as Navidrome user \"$GEO_USER\"; the first pass takes a second per artist"
  else echo "in each browser (no login given; run this command again to change that)"; fi
}
updates_line() {
  if [[ $MARE_AUTOUPDATE != 1 ]]; then echo "automatic updates are off; run this command again to update"
  elif [[ -n $MARE_PIN ]]; then echo "kept on this version; run the plain install command to follow new releases again"
  else echo "Maré checks GitHub every hour and installs new releases by itself"; fi
}

normalise_url() { local u=${1%/}; [[ $u =~ ^https?:// ]] || u="http://$u"; printf '%s' "$u"; }

ct_ip() { pct exec "$1" -- sh -c "hostname -I 2>/dev/null | awk '{print \$1}'" 2>/dev/null || true; }

wait_for_network() {
  local id=$1 i
  for i in $(seq 1 30); do
    if pct exec "$id" -- sh -c 'getent hosts deb.debian.org >/dev/null 2>&1'; then return 0; fi
    sleep 2
  done
  die "Container $id has no internet access (can't resolve deb.debian.org). Check the bridge/IP/gateway."
}

push_app() {   # push_app CTID NAVIDROME_URL
  local id=$1 nav=$2 tmp
  tmp=$(mktemp -d)
  tar czf "$tmp/mare.tgz" -C "$APPDIR" .
  caddyfile "$nav" >"$tmp/Caddyfile"
  write_conf "$nav" "$APP_VERSION" "$MARE_PIN" "$MARE_AUTOUPDATE" >"$tmp/mare.conf"
  pct push "$id" "$tmp/mare.tgz" /tmp/mare.tgz
  pct push "$id" "$tmp/Caddyfile" /etc/caddy/Caddyfile
  pct push "$id" "$tmp/mare.conf" /etc/mare.conf
  pct exec "$id" -- sh -c '
    set -e
    rm -rf /var/www/mare.new && mkdir -p /var/www/mare.new
    tar xzf /tmp/mare.tgz -C /var/www/mare.new && rm -f /tmp/mare.tgz
    rm -rf /var/www/mare.old
    [ -d /var/www/mare ] && mv /var/www/mare /var/www/mare.old
    mv /var/www/mare.new /var/www/mare && rm -rf /var/www/mare.old
    chmod -R a+rX /var/www/mare
    caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1 \
      || { caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile; exit 1; }
    systemctl enable -q caddy && systemctl restart caddy
    # Log the Proxmox console straight in as root, like Community Scripts containers.
    if [ -d /etc/systemd/system ] && [ ! -f /etc/systemd/system/container-getty@1.service.d/override.conf ]; then
      mkdir -p /etc/systemd/system/container-getty@1.service.d
      printf "[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin root --noclear --keep-baud tty%%I 115200,38400,9600 \$TERM\n" \
        > /etc/systemd/system/container-getty@1.service.d/override.conf
      systemctl daemon-reload >/dev/null 2>&1 || true
      systemctl restart container-getty@1.service >/dev/null 2>&1 || true
    fi'
  rm -rf "$tmp"
}

check_navidrome() {   # check_navidrome CTID URL -> 0 if it answers
  pct exec "$1" -- sh -c "curl -fsS -m 8 '$2/rest/ping.view' 2>/dev/null | grep -q subsonic-response"
}
# The same question asked the way the app asks it: through Maré's own web server. (On 28 Nov 2026 Navidrome answered
# the container directly while every call through Maré was redirected, and this script said all was well.)
check_through_mare() {   # check_through_mare CTID -> 0 if Navidrome answers through Maré
  pct exec "$1" -- sh -c "curl -fsS -m 12 'http://127.0.0.1/rest/ping.view' 2>/dev/null | grep -q subsonic-response"
}
navidrome_report() {   # navidrome_report CTID URL
  if check_through_mare "$1"; then ok "Navidrome answers through Maré"
  elif check_navidrome "$1" "$2"; then warn "Navidrome answers at $2, but not through Maré. Send this line to Claude."
  else warn "Navidrome didn't answer at $2"; fi
}

# ============================================================================
# Inside the container, called by the updater with a freshly downloaded release.
if [[ ${1:-} == --apply ]]; then apply_local "${2:?usage: mare.sh --apply DIR}"; exit 0; fi

banner

command -v pct >/dev/null && command -v pveam >/dev/null \
  || die "Run this on the Proxmox host shell (Datacenter → your node → Shell), not inside a container."
[[ $EUID -eq 0 ]] || die "Run as root."

# Download the app before touching anything.
step "Downloading Maré"
APPDIR=$(mktemp -d)
trap 'rm -rf "$APPDIR"' EXIT
fetch_app "$APPDIR"
ok "Maré v$APP_VERSION downloaded"

# ---------- existing install? ----------
EXISTING=""
for f in /etc/pve/lxc/*.conf; do
  [[ -e $f ]] || continue
  if grep -Eq "^tags:.*(^|[;, ])${TAG}([;, ]|$)" "$f" || grep -Eq "^tags: *${TAG} *$" "$f"; then
    EXISTING=$(basename "$f" .conf); break
  fi
done

if [[ -n $EXISTING ]]; then
  HN=$(awk -F': ' '/^hostname:/{print $2}' "/etc/pve/lxc/$EXISTING.conf")
  step "Found Maré in container $EXISTING ($HN)"
  if yesno "Update it to v$APP_VERSION?" Y; then
    [[ $(pct status "$EXISTING") == *running* ]] || { pct start "$EXISTING"; sleep 3; }
    NAV=$(pct exec "$EXISTING" -- sh -c '. /etc/mare.conf 2>/dev/null; printf %s "$NAVIDROME"' || true)
    if [[ -z $NAV ]] || yesno "Change the Navidrome address (now: ${NAV:-not set})?" N; then
      ask NAV "Navidrome address (e.g. 192.168.1.40:4533)" "${NAV:-}"
      NAV=$(normalise_url "$NAV")
    fi
    ask_geo_login "$EXISTING" "$NAV"
    step "Updating"
    push_app "$EXISTING" "$NAV"
    push_updater "$EXISTING"
    push_geo "$EXISTING"
    ok "Maré v$APP_VERSION installed"
    ok "Updates: $(updates_line)"
    ok "Globe lookups: $(geo_line)"
    navidrome_report "$EXISTING" "$NAV"
    IP=$(ct_ip "$EXISTING")
    printf '\n  %s\n  Open: http://%s\n\n' "${G}${B}Done.${N}" "${IP:-<container IP>}"
    exit 0
  fi
  yesno "Create a second, separate Maré container instead?" N || exit 0
fi

# ---------- settings ----------
step "Navidrome"
echo "  ${D}The address you use for Navidrome on your network. Add /path if it has a BaseUrl.${N}"
ask NAV "Navidrome address (e.g. 192.168.1.40:4533)"
NAV=$(normalise_url "$NAV")

CTID=$(pvesh get /cluster/nextid)
HOSTNAME_CT="mare"
CORES=1; RAM=256; DISK=2
BRIDGE="vmbr0"
NET="dhcp"; GW=""
ROOT_STORE=$(pvesm status -content rootdir 2>/dev/null | awk 'NR>1 && $3=="active"{print $1}' | grep -m1 -E '^local-lvm$' \
  || pvesm status -content rootdir 2>/dev/null | awk 'NR>1 && $3=="active"{print $1; exit}')
TPL_STORE=$(pvesm status -content vztmpl 2>/dev/null | awk 'NR>1 && $3=="active"{print $1}' | grep -m1 -E '^local$' \
  || pvesm status -content vztmpl 2>/dev/null | awk 'NR>1 && $3=="active"{print $1; exit}')
[[ -n $ROOT_STORE ]] || die "No storage for containers found."
[[ -n $TPL_STORE ]] || die "No storage for templates found."

step "Container"
printf '  %-14s %s\n' "ID" "$CTID" "Name" "$HOSTNAME_CT" "CPU / RAM" "$CORES core / ${RAM} MB" \
  "Disk" "${DISK} GB on $ROOT_STORE" "Network" "$BRIDGE, DHCP" "Starts on boot" "yes"
if ! yesno "Use these settings?" Y; then
  ask CTID "Container ID" "$CTID"
  ask HOSTNAME_CT "Name" "$HOSTNAME_CT"
  echo "  ${D}Storages: $(pvesm status -content rootdir | awk 'NR>1 && $3=="active"{printf "%s ", $1}')${N}"
  ask ROOT_STORE "Disk storage" "$ROOT_STORE"
  ask DISK "Disk size (GB)" "$DISK"
  ask RAM "RAM (MB)" "$RAM"
  ask BRIDGE "Network bridge" "$BRIDGE"
  ask NET "IP address with mask (e.g. 192.168.1.60/24) or dhcp" "$NET"
  if [[ $NET != dhcp ]]; then ask GW "Gateway" "$(ip route | awk '/^default/{print $3; exit}')"; fi
fi
pct status "$CTID" >/dev/null 2>&1 && die "Container ID $CTID is already in use."

# ---------- template ----------
step "Debian template"
pveam update >/dev/null 2>&1 || warn "Couldn't refresh the template list; using what's known."
TPL=$(pveam available --section system 2>/dev/null | awk '{print $2}' | grep -E '^debian-13-standard_.*_amd64\.tar\.(zst|xz|gz)$' | sort -V | tail -1 || true)
[[ -n $TPL ]] || TPL=$(pveam available --section system 2>/dev/null | awk '{print $2}' | grep -E '^debian-12-standard_.*_amd64\.tar\.(zst|xz|gz)$' | sort -V | tail -1 || true)
[[ -n $TPL ]] || die "Couldn't find a Debian template. Check the host's internet access."
if pveam list "$TPL_STORE" 2>/dev/null | grep -q "$TPL"; then
  ok "$TPL already downloaded"
else
  pveam download "$TPL_STORE" "$TPL" >/dev/null
  ok "Downloaded $TPL"
fi

# ---------- create ----------
step "Creating container $CTID"
NETCFG="name=eth0,bridge=$BRIDGE,ip=$NET"
[[ $NET != dhcp ]] && NETCFG+=",gw=$GW"
pct create "$CTID" "$TPL_STORE:vztmpl/$TPL" \
  --hostname "$HOSTNAME_CT" --cores "$CORES" --memory "$RAM" --swap 256 \
  --rootfs "$ROOT_STORE:$DISK" --net0 "$NETCFG" \
  --unprivileged 1 --features nesting=1 --onboot 1 --tags "$TAG" \
  --description "Maré — Navidrome web client. It updates itself from GitHub; the install command on the host also updates it." >/dev/null
pct start "$CTID"
ok "Container $CTID created and started"

step "Installing Caddy"
wait_for_network "$CTID"
pct exec "$CTID" -- sh -c 'export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq >/dev/null
  apt-get install -y -qq caddy curl ca-certificates >/dev/null
  apt-get -y -qq upgrade >/dev/null 2>&1 || true'
ok "Caddy installed"

step "Installing Maré v$APP_VERSION"
push_app "$CTID" "$NAV"
push_updater "$CTID"
ok "App installed and Caddy configured"

step "Checking"
if check_navidrome "$CTID" "$NAV"; then ok "Navidrome answers at $NAV"; ask_geo_login "$CTID" "$NAV"
else warn "Navidrome didn't answer at $NAV — the app will load, but sign-in will fail until it does. Run the script again to change the address."; fi
push_geo "$CTID"

IP=""
for _ in $(seq 1 10); do IP=$(ct_ip "$CTID"); [[ -n $IP ]] && break; sleep 2; done
SERVING=0
for _ in $(seq 1 10); do
  if [[ -n $IP ]] && [[ $(curl -fsS -m 5 "http://$IP/" 2>/dev/null || true) == *'<title>Maré'* ]]; then SERVING=1; break; fi
  sleep 2
done
if ((SERVING)); then ok "Maré is serving on http://$IP"
else warn "Couldn't reach http://${IP:-?} from the host yet; give it a few seconds."; fi

cat <<EOF

  ${G}${B}Maré is installed.${N}

  Open        http://${IP:-<container IP>}
  NPMplus     point your music subdomain at http://${IP:-<container IP>} port 80
  Updates     $(updates_line)
  Globe       lookups $(geo_line)
  Container   $CTID ($HOSTNAME_CT)

EOF
exit 0
