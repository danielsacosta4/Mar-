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

MARE_VERSION="1.11.1"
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
# The listening history needs Python, which a job of its own installs. Until that has worked, ask for it again (no waiting).
units=$ROOT/etc/systemd/system
if [ -f "$units/mare-story-setup.service" ] \
  && { [ ! -x "$ROOT/usr/bin/python3" ] || [ ! -e "$units/multi-user.target.wants/mare-story.service" ]; }; then
  systemctl start --no-block mare-story-setup.service >/dev/null 2>&1
fi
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
# ---- Listening history (1.11.1): /usr/local/bin/mare-story (build/mare-story.py, put in here by build.sh), a program
# that keeps running as the user "mare" and answers /story/*. The music comes first: an update never waits for anything
# here and never fails because of it, and when the container's memory runs out this program is the first to be stopped.
story_script() {
  cat <<'MARE_STORY_PY'
#!/usr/bin/env python3
# Maré: the listening history, kept once on the server for every device (1.11.1).
# Installed by mare.sh as /usr/local/bin/mare-story and kept running by mare-story.service as the user "mare". It reads
# the owner's plays from ListenBrainz once, looks every hour for new ones, and hands them to the app as one file.
# Standard library only, Python 3.9 or newer. It listens on 127.0.0.1:7345; Caddy passes /story/* on to it.
#
#   GET  /story/health  what works here, without a sign-in: {program, python, store, navidrome, listenbrainz, age, authorization,
#                       enabled}. The three in the middle are the last look, `age` seconds ago; null until the first one is done.
#                       It looks when it starts; then once an hour while something is missing or there is a history to keep up to date
#   GET  /story/state   {state: off | reading | waiting | ok | failed, program, user, done, count, oldest, newest, rev, at, partial, need, note}
#   GET  /story/plays   the file (gzip when accepted); 404 {"error":"none"} when there is none
#   POST /story/start   {user, export?, token?}: the first Navidrome user who starts it owns it. Answers with the state, and with
#                       "taken": true | false when an export was sent along. False with need "": it isn't needed. False with need
#                       "export": not now (the last one is under an hour ago, or there were three in an hour): hand it over again
#                       later. (Only in this answer `need` says that also for a small history, or while something is being read)
#   POST /story/stop    stops, and deletes everything (the owner or a Navidrome admin)
# Everything but health needs "Authorization: Subsonic u=<urlencoded>&t=<token>&s=<salt>", which Navidrome checks.
# Refusals: 401 signin, 403 other-user, 409 version, 429 wait, 503 navidrome, 507 storage (nothing was changed).
#
# "ok" always means that there is a file, "failed" that there is none; a `note` says what went wrong last, in both. "off" is only
# said when nothing is kept. `partial`: ListenBrainz's count says that this isn't the whole history (plays are missing, or were deleted
# there). `need` is "export" while an export of ListenBrainz is needed for that and none is on its way; up to 10,000 plays it never is.
# A copy that left `partial` true was too old: the next one has to be asked for anew, not taken from ListenBrainz's list of old ones.
#
# The file: {v:1, user, rev, at, partial, count, oldest, newest, artists:[name], albums:[name], songs:[[artist no., title, album
# no. or -1, seconds or 0]], l:[seconds since the previous play, song no., …]}, oldest first. The first play is at `oldest`
# (its own entry says 0). Every time is in UNIX seconds.
#
# A history that is there is never given up for one answer or one full disk: after every round it is compared with ListenBrainz's
# own count and read again when plays are missing; an export counts as all of it when that count agrees; far fewer plays than before
# are believed when two hourly rounds in a row say so; and for another ListenBrainz name it makes way when ListenBrainz has said
# that it knows that name.
#
# It shares a small container with the web server that plays the music, so: at most one job at a time, in a process of its own
# that gives its memory back; no plays are asked of ListenBrainz before the time of the next try is on the disk; and nothing is
# written when the disk is nearly full.
import errno, gzip, hashlib, http.client, json, os, re, shlex, shutil, socket, ssl, subprocess, sys, threading, time, zlib
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROGRAM = '1.11.1'                                          # the release in which this file last changed
ROOT = os.environ.get('MARE_ROOT', '')
CONF = ROOT + '/etc/mare.conf'
DIR = ROOT + '/var/lib/mare/story'
STATE, DB, PLAYS, ZIP = DIR + '/state.json', DIR + '/history.db', DIR + '/plays.json.gz', DIR + '/export.zip'
LB = os.environ.get('MARE_LB', 'https://api.listenbrainz.org').rstrip('/')
PORT = int(os.environ.get('MARE_STORY_PORT') or 7345)
FAST = 60 * float(os.environ.get('MARE_STORY_FAST') or 0) or 1     # tests: 1 = a second stands for a minute, 60 = for an hour
MINUTE, HOUR, DAY = 60 / FAST, 3600 / FAST, 86400 / FAST
AGENT = 'Mare/1 (self-hosted music player)'
GAP, PAGE, SMALL = 1.2 / FAST, 1000, 10000                  # seconds between questions; plays per page; more than this = export
SPARE = 100 << 20                                           # bytes of the disk that are left alone, whatever happens
MEMORY = 110 << 20                                          # what a job may take before it is refused more
NET = (OSError, ValueError, KeyError, TypeError, EOFError, zlib.error, http.client.HTTPException)   # an answer that didn't come, or isn't one

# What the listener reads. The technical word for it goes to the journal only.
NO_ROOM = 'The server can\'t save the history: its disk is full.'
NOT_SAVED = 'The server can\'t save the history at the moment.'
NO_ANSWER = 'ListenBrainz isn\'t answering.'
GAPS = 'ListenBrainz didn\'t send the whole history.'
UNREADABLE = 'Too many plays came back in a form that Maré can\'t read.'
CUT = 'The copy from ListenBrainz didn\'t arrive whole.'
OLDER = 'The copy from ListenBrainz has fewer plays than there are here, so the history stays as it was.'
STUMBLED = 'The reading stopped unexpectedly.'
STOPPED = 'The reading was interrupted.'


def log(text):
    """One line for the journal. Never a name, a sign-in or a token."""
    print('<4>mare-story: ' + text, file=sys.stderr, flush=True)


def settings():
    """KEY=value lines as mare.sh writes them (shell-quoted). Read again each time: an update or a new address needs no restart."""
    out = {}
    try:
        with open(CONF, encoding='utf-8') as f:
            for line in f:
                k, eq, v = line.strip().partition('=')
                if eq and not k.startswith('#'):
                    out[k] = (shlex.split(v) or [''])[0]
    except (OSError, ValueError):
        pass
    return out


def enabled():
    """The app can't use the history before 1.12 (or after going back to an older release): then nothing is read."""
    return [int(n) for n in re.findall(r'\d+', settings().get('MARE_VERSION', ''))[:2]] >= [1, 12]


class Stay(urllib.request.HTTPRedirectHandler):
    """No redirects: they would carry a token along to somewhere else."""
    def redirect_request(self, *a):
        return None


own = ssl.create_default_context()
own.check_hostname, own.verify_mode = False, ssl.CERT_NONE  # like Maré's own web server: a home server's certificate may be its own
LAN = urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay, urllib.request.HTTPSHandler(context=own))
WEB = urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay)


# ---- The job: a process of its own (mare-story --job), started by the service below. The task comes in on its input, so a
# token is in no address, argument or file; the progress and the result go out as lines of JSON.

class Later(Exception):
    """It can't be done now. The text is what the listener reads, `more` is for the service."""
    def __init__(self, note, **more):
        super().__init__(note)
        self.more = more


def tell(**what):
    """Also how a job notices that its service is gone or stopped: then this fails, and the job ends."""
    print(json.dumps(what), flush=True)


def room(more=0):
    if shutil.disk_usage(DIR).free < SPARE + more:
        raise Later(NO_ROOM)


last = [0.0]                                                # when ListenBrainz was asked last; a job gets it from the service


def lb(path, token='', post=False, packed='gzip'):
    """One request to ListenBrainz, at least GAP after the one before."""
    time.sleep(max(0, last[0] + GAP - time.monotonic()))
    last[0] = time.monotonic()
    head = {'User-Agent': AGENT, 'Accept-Encoding': packed}
    if token:
        head['Authorization'] = 'Token ' + token
    return WEB.open(urllib.request.Request(LB + path, b'' if post else None, head), timeout=max(3, 30 / FAST))


def ask(path, token='', post=False):
    """The JSON answer to one question; three tries when ListenBrainz is busy or away."""
    for n in (1, 2, 3):
        pause = 5 * n
        try:
            with lb(path, token, post) as r:
                body = (gzip.GzipFile(fileobj=r) if r.headers.get('Content-Encoding') == 'gzip' else r).read(16 << 20)
            return json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise
            pause = max(pause, int(re.sub(r'\D', '', e.headers.get('X-RateLimit-Reset-In') or '')[:4] or 0))
        except NET:
            pass
        if n < 3:
            time.sleep(min(pause, 60) / FAST)
    raise Later(NO_ANSWER)


def row(x):
    """(second, number of the recording, artist, title, album, seconds) of one play, from a page or from the export."""
    t = x['track_metadata']
    a = t.get('additional_info') or {}
    names = [str(v or '').encode('utf-8', 'replace').decode() for v in (t.get('artist_name'), t.get('track_name'), t.get('release_name'))]
    rec = x.get('recording_msid') or a.get('recording_msid') or '\0'.join(names)
    try:
        sec = round(float(a.get('duration_ms') or 0) / 1000) or round(float(a.get('duration') or 0))
    except (ValueError, TypeError, OverflowError):
        sec = 0
    second = int(float(x['listened_at']))
    if not 0 <= second < 1 << 40:
        raise ValueError
    return (second, int.from_bytes(hashlib.sha256(str(rec).encode()).digest()[:6], 'big'), *names, max(0, min(sec, 1 << 30)))


bad = [0, 0]                                                # plays that couldn't be read, and all of them


def readable(plays, how=row):
    """The rows of these plays. One that can't be read is left out and counted: it must not cost the listener all the others."""
    out = []
    for x in plays:
        bad[1] += 1
        try:
            out.append(how(x))
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
            bad[0] += 1
    return out


def enough(plays):
    """One play in a hundred may be unreadable: of the whole history, also when this round has only seen its newest page."""
    if bad[0] > max(20, max(bad[1], plays) / 100):
        raise Later(UNREADABLE)


def page(user, top):
    """(the plays before `top`, how many ListenBrainz sent, the second of the first play ever)."""
    p = ask('/1/user/%s/listens?count=%d%s' % (urllib.parse.quote(user, safe=''), PAGE, '&max_ts=%d' % top if top else ''))['payload']
    rows = [r for r in readable(p['listens']) if not top or r[0] < top]
    if p['listens'] and not rows:
        raise Later(UNREADABLE)                             # nothing can be concluded from such a page
    return rows, len(p['listens']), p.get('oldest_listen_ts') or 0


def far(plays, count):
    """Clearly another number? A few plays always differ: what is being played now, and what can't be read."""
    return abs(plays - count) > max(20, count // 100)


def put(db, rows):
    """Adds the plays that aren't there yet (same second and same recording = the same play). How many were new."""
    new = 0
    for second, rec, *song in rows:
        db.execute('insert or ignore into song(artist, title, album, sec) values(?,?,?,?)', song)
        new += db.execute('insert or ignore into play select ?, ?, id from song where artist=? and title=? and album=? and sec=?',
                          (second, rec, *song)).rowcount
    return new


def back(top, rows):
    """Where the next page starts: one second is read twice, because the page may have ended in the middle of it."""
    low = min(r[0] for r in rows)
    return low + 1 if not top or low + 1 < top else low


def read_pages(db, user, count):
    """The newest SMALL plays, a page at a time. True when the very first play was among them."""
    top, done = 0, 0
    while done < SMALL + PAGE:
        room()
        rows, size, first = page(user, top)
        if not size and (top or far(0, count)):
            raise Later(GAPS)                               # the last page always has a play that is known: this isn't the end
        new = put(db, rows)
        done += new
        tell(done=done, count=max(count, done))
        # Three signs of the end, and two of them are enough: the page isn't full, nothing in it is new, the first play ever is in
        # it. One alone is not: a full page with nothing new is a second in which more than a page was played.
        if (size < PAGE) + (not new) + (min((r[0] for r in rows), default=0) <= first) > 1:
            return True
        if done >= SMALL and count > SMALL:
            return False
        top = back(top, rows)
    return False


def catch_up(db, user, count):
    """Replaces the newest plays by what ListenBrainz says now, so late and deleted plays come right too.
    How many plays changed, or None when that doesn't reach the plays known here: then all of it has to be read again."""
    known = db.execute('select max(ts) from play').fetchone()[0] or 0
    top, changed = 0, 0
    for _ in range(10):
        room()
        tell()
        rows, size, first = page(user, top)
        if not size and count:
            raise Later(GAPS)                               # "nothing", from a user with plays: not to be believed
        if not rows:
            return None
        low = min(r[0] for r in rows)
        if size < PAGE and low <= first and size >= count:
            low = -1                                        # all there is: whatever is older here is gone there
        here = set(db.execute('select ts, rec from play where ts > ? and ts < ?', (low, top or 1 << 40)))
        gone = here - {r[:2] for r in rows}
        db.executemany('delete from play where ts=? and rec=?', gone)
        changed += len(gone) + put(db, rows)
        if low <= known:
            return changed
        if size < PAGE and low <= (first or low):
            return None                                     # the end, without meeting them
        top = back(top, rows)
    return None


def fetch_export(number, token):
    """The archive, straight to the disk. It can't be resumed: a cut download starts again."""
    for n in (1, 2, 3):
        try:
            with lb('/1/export/%d/download' % number, token, packed='identity') as r, open(ZIP, 'wb') as f:
                size, got = int(r.headers.get('Content-Length') or 0), 0
                room(size)
                while True:
                    part = r.read(1 << 16)
                    if not part:
                        break
                    f.write(part)
                    got += len(part)
                    if got % (1 << 24) < 1 << 16:
                        room()
            if got and got >= size:
                return
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise Later('ListenBrainz didn\'t hand over the copy of your history.')
        except NET as e:
            if full(e):
                raise
        tell()
        if n < 3:
            time.sleep(10 * n / FAST)
    raise Later(CUT)


def read_export(db, user, count):
    """The archive's months, line by line: only one line is ever in memory."""
    import zipfile
    done, rows = 0, []
    try:
        with zipfile.ZipFile(ZIP) as z:
            if 'user.json' in z.namelist():
                name = str(json.loads(z.read('user.json')).get('username') or user)
                if name.lower() != user.lower():
                    raise Later('That copy belongs to another ListenBrainz user.')
            for name in z.namelist():
                if re.fullmatch(r'listens/\d+/\d+\.jsonl', name):
                    with z.open(name) as lines:
                        for line in lines:
                            if line.strip():
                                rows += readable([line], lambda x: row(json.loads(x)))
                            if len(rows) == PAGE:
                                done += put(db, rows)
                                rows = []
                                room()
                                tell(done=done, count=max(count, done))
            put(db, rows)
    except (zipfile.BadZipFile, EOFError, zlib.error, NotImplementedError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Later(CUT)


# The number says which program can read this database. A later one that needs other tables raises it; an earlier one then knows
# that it isn't its own, and reads the plays again instead of failing for ever.
VERSION = 1
TABLES = ('create table meta(k text primary key, v)',
          'create table song(id integer primary key, artist text, title text, album text, sec int, unique(artist, title, album, sec))',
          'create table play(ts int, rec int, song int, primary key(ts, rec)) without rowid')


def open_db(user=None):
    """The history as it was left. None when there is none, when it is damaged, somebody else's, or not one of this program's."""
    import sqlite3
    if not os.path.exists(DB):
        return None
    db = sqlite3.connect(DB)
    try:
        tables = {sql.lower() for (sql,) in db.execute("select sql from sqlite_master where type = 'table'")}
        if db.execute('pragma user_version').fetchone()[0] == VERSION and tables == set(TABLES) \
                and db.execute('pragma quick_check(1)').fetchone()[0] == 'ok':
            m = meta(db)
            if set(NOTES) <= set(m) and (user is None or m['user'].lower() == user.lower()):
                return db
    except sqlite3.OperationalError:
        raise                                               # no room or no access: that isn't damage
    except sqlite3.DatabaseError:
        pass
    db.close()
    return None


# What the database knows about itself. The differences are the plays here minus ListenBrainz's count.
NOTES = {'owner': '', 'user': '', 'rev': '',
         'seen': 0, 'diff': 0, 'left': 0,                   # the count and the difference at the last look, and how often to look again
         'partial': 0,                                      # 1: only the newest plays were read, 2: the count says that some are missing
         'off': 0,                                          # the difference right after everything had been read: that much is no news
         'odd': 0, 'again': 0,                              # rounds in a row in which it was another one; last read anew because of that
         'export': 0, 'gap': 0}                             # the number of the last export, and the difference it left


def meta(db, **new):
    """Reads the notes, or changes some of them first."""
    db.executemany('insert or replace into meta values(?, ?)', new.items())
    return dict(db.execute('select k, v from meta'))


def held(db):
    return db.execute('select count(*) from play').fetchone()[0]


def new_rev():
    return '%x' % time.time_ns()


def build(db, user):
    """The file for the devices: written beside the old one and then put in its place, so it is never half there."""
    m = meta(db)
    count, oldest, newest = db.execute('select count(*), min(ts), max(ts) from play').fetchone()
    short = lambda v: json.dumps(v, ensure_ascii=False, separators=(',', ':'))
    with open(PLAYS + '.new', 'wb') as raw:
        with gzip.open(raw, 'wt', 6, encoding='utf-8') as f:
            f.write(short({'v': 1, 'user': user, 'rev': m['rev'], 'at': int(time.time()), 'partial': bool(m['partial']),
                           'count': count, 'oldest': oldest or 0, 'newest': newest or 0})[:-1])
            numbers = {}
            for field in ('artist', 'album'):
                no = numbers[field] = {}
                f.write(',"%ss":[' % field)
                for (name,) in db.execute('select %s from song where id in (select song from play) order by id' % field):
                    if name not in no and (name or field == 'artist'):
                        f.write((',' if no else '') + short(name))
                        no[name] = len(no)
                f.write(']')
            songs, sep = {}, ''
            f.write(',"songs":[')
            for i, artist, title, album, sec in db.execute('select * from song where id in (select song from play) order by id'):
                f.write(sep + short([numbers['artist'][artist], title, numbers['album'].get(album, -1), sec]))
                songs[i], sep = len(songs), ','
            f.write('],"l":[')
            before, sep = oldest, ''
            for second, song in db.execute('select ts, song from play order by ts, rec'):
                f.write('%s%d,%d' % (sep, second - before, songs[song]))
                before, sep = second, ','
            f.write(']}')
        raw.flush()
        os.fsync(raw.fileno())
    room()
    tell()
    os.replace(PLAYS + '.new', PLAYS)


def head():
    """What the served file says about itself: everything before its lists. {} when there is none, or it can't be read."""
    try:
        with gzip.open(PLAYS) as f:
            start = f.read(4096)
        return json.loads(start[:start.index(b',"artists":')] + b'}')
    except (OSError, EOFError, ValueError, zlib.error):
        return {}


def full(e):
    """No room for what was being written? (SQLite has its own words for it.)"""
    return isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EDQUOT, errno.EFBIG) or str(e) in ('database or disk is full', 'disk I/O error')


def believe(plays, sure):
    """A good file isn't replaced by one with far fewer plays, or with none, before two hourly rounds in a row have said so."""
    old = head().get('count', 0)
    if plays < old * .9 and (old - plays > 20 or not plays) and not sure:
        raise Later('ListenBrainz suddenly shows far fewer plays, so the history stays as it was.', fewer=True)


def used_up(task):
    """The copy has been read. ListenBrainz would keep it for a month, and the app would find it there again."""
    try:
        ask('/1/export/%d/delete' % task['export'], task['token'], post=True)
    except (Later, *NET):
        pass


def job(task):
    """One round: only the new plays when there is a history, else all of it. With `check`, only: does ListenBrainz know this name?"""
    import sqlite3
    user, export, reread = task['user'], task.get('export', 0), False
    db = None if task.get('check') else open_db(user)
    room()
    if db and head().get('rev') != meta(db)['rev']:
        build(db, user)                                     # before anything is asked: for this nobody else is needed
    count = int(ask('/1/user/%s/listen-count' % urllib.parse.quote(user, safe=''))['payload']['count'])
    if task.get('check'):
        return {'result': 'known', 'count': count}
    # Three days without an export: the newest plays then, unless the devices have a file that knows more than that.
    newest = task['newest'] and head().get('count', 0) <= SMALL + PAGE
    m = meta(db) if db else NOTES
    if db and not export and not newest:
        changed = catch_up(db, user, count) if m['seen'] != count or m['left'] else 0
        if changed is not None:
            plays, now = held(db), time.time()
            diff = plays - count
            enough(plays)
            believe(plays, task['fewer'])
            # ListenBrainz may send a page that is an hour old, without the plays it has counted. So when the plays here didn't change
            # by as much as the count, this count is looked at again, three times in all.
            left = 0 if diff in (0, m['diff']) else 2 if m['seen'] != count else m['left'] - 1
            # Is it all there? Old plays can be added or deleted at ListenBrainz where the newest page doesn't show it. Its count
            # may itself be wrong for days, so what it differed by right after a complete reading is no news, until they agree.
            off, gap = (m['off'], m['gap']) if far(plays, count) else (0, 0)
            # (The newest plays only, because no export came: that is all there can be, until the count is small enough for pages.)
            odd = m['odd'] + 1 if (count <= SMALL if m['partial'] == 1 else far(plays - off, count)) else 0
            partial = m['partial']
            if partial != 1:                                # too many plays are only a matter for an export: pages put that right
                partial = 2 if odd and (partial or odd > 1) and (plays < count or count > SMALL) else 0
            reread = odd > 1 and count <= SMALL and task['pages'] and not 0 <= now - m['again'] < DAY
            meta(db, seen=count, diff=m['diff'] if left else diff, left=left, off=off, gap=gap, odd=odd, partial=partial,
                 rev=new_rev() if changed or partial != m['partial'] else m['rev'])
            db.commit()
            if head().get('rev') != meta(db)['rev']:
                build(db, user)
            if not reread:
                return {'result': 'ok', 'count': count}
    if db:
        db.rollback()                                       # a round that didn't reach the known plays leaves no holes
    if count > SMALL and not export and not newest:
        if db and not m['partial']:                         # ten pages didn't reach what is here, so many plays are missing
            meta(db, partial=2, rev=new_rev())
            db.commit()
            build(db, user)
        return {'result': 'waiting', 'count': count}
    by_pages = not (count > SMALL and export)
    if by_pages and not task['pages']:
        raise Later('The history was read from the start several times in the last hour.')

    tell(done=0, count=count, pages=by_pages)
    new = sqlite3.connect(DB + '.new')
    new.executescript('pragma journal_mode=off; pragma synchronous=off; pragma cache_size=-4000; pragma user_version=%d;' % VERSION + ';'.join(TABLES))
    if by_pages:
        try:
            whole = read_pages(new, user, count)
        except Later as e:
            if not reread:
                raise
            # The new plays are in already, so the hourly rounds go on as ever. Only the reading anew waits: an hour, then six.
            wait = 1 if time.time() - m['again'] > 2 * DAY else 6
            meta(db, again=time.time() - DAY + wait * HOUR)
            db.commit()
            return {'result': 'ok', 'count': count, 'note': str(e) + again(wait)}
        plays = held(new)
        enough(plays)
        if reread and not whole:                            # there are more than the count says: it is wrong, and what is here is better
            meta(db, again=time.time())
            db.commit()
            return {'result': 'ok', 'count': count}
        partial = 0 if whole else 1
        believe(plays, task['fewer'] or reread and not far(plays, count))
    else:
        fetch_export(export, task['token'])
        read_export(new, user, count)
        os.remove(ZIP)
        met = catch_up(new, user, count) is not None        # what was played since the copy was made
        plays = held(new)
        enough(plays)
        # The copy may be older than an import, or of a few years only. So it is the whole history when the count agrees; or when a
        # second one, made later (its number is higher), leaves the same difference: then it is the count that is wrong.
        whole = met and (not far(plays, count) or 0 < m['export'] < export and not far(plays - m['gap'], count))
        partial = 0 if whole else 2 if met else 1
        # And one that isn't the whole history takes no plays away. (A few it may when the database is lost: with nothing to go on
        # with, every copy would be refused for ever.)
        served = head().get('count', 0)
        if not whole and plays < served and (db or far(plays, served)):
            if db:
                meta(db, export=export, gap=plays - count)
                db.commit()
            used_up(task)
            raise Later(OLDER)
    meta(new, owner=task['owner'], user=user, rev=new_rev(), seen=count, diff=plays - count, left=0, partial=partial,
         off=0 if partial else plays - count, odd=0, again=time.time() if reread else m['again'],
         export=0 if by_pages else export, gap=plays - count)
    new.commit()
    new.close()
    with open(DB + '.new', 'rb') as f:
        os.fsync(f.fileno())
    tell()
    if db:
        db.close()
    for old in (DB, DB + '-journal'):                       # a journal left behind by a crash must not be applied to the new one
        if os.path.exists(old):
            os.remove(old)
    os.replace(DB + '.new', DB)
    build(sqlite3.connect(DB), user)
    if not by_pages:
        used_up(task)
    return {'result': 'ok', 'count': count}


def job_main():
    import resource
    resource.setrlimit(resource.RLIMIT_DATA, (MEMORY, MEMORY))     # out of memory must end this job, never the web server
    os.nice(10)
    task = json.loads(sys.stdin.readline())
    last[0] = task['last']
    try:
        end = job(task)
    except Later as e:
        end = {'note': str(e), **e.more}
    except BrokenPipeError:
        os._exit(1)
    except urllib.error.HTTPError as e:
        end = {'note': 'ListenBrainz doesn\'t know the user "%s".' % task['user'], 'unknown': True} if e.code == 404 \
            else {'note': 'ListenBrainz refused the question.', 'why': 'answer %d' % e.code}
    except MemoryError:
        end = {'note': 'The server has too little memory for this history.', 'why': 'MemoryError'}
    except Exception as e:
        end = {'note': NO_ROOM if full(e) else 'Something unexpected came back.', 'why': type(e).__name__}
    tell(**{'result': 'failed', 'skipped': bad[0], **end})


# ---- The service: what is wanted (state.json, written by this process alone), the hourly rounds, and the answers to the app.

LOCK = threading.RLock()                                    # around everything below
S = {}                                                      # what is in state.json; {} = off
NEW = {'owner': '', 'user': '', 'state': 'failed', 'note': '',
       'wish': '',                                          # another ListenBrainz name, until ListenBrainz has said whether it knows it
       'next': 0, 'hours': 1,                               # the time of the next try, and how many hours away it was set
       'read': 0, 'exported': 0,                            # when the last reading began, by pages and from an export
       'asked': 0, 'at': 0, 'count': 0,                     # waiting for an export since; last complete look, and ListenBrainz's count then
       'fails': 0, 'fewer': False}                          # full readings in a row that failed; the last round found far fewer plays
RUN = {}                                                    # the job at work: child, done, count, pages, export
LENT = {}                                                   # export number and token, from the app until the job starts (for the wish, if any)
STARTED = {True: [], False: []}                             # when a history was read by pages, and when from an export; only in memory
WAKE = threading.Event()


def save(s=None):
    """'' when it is written, else why not. The file is replaced in one move, after it has reached the disk."""
    try:
        with open(STATE + '.new', 'w', encoding='utf-8') as f:
            json.dump(S if s is None else s, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(STATE + '.new', STATE)
        return ''
    except OSError as e:
        if os.path.isfile(STATE + '.new'):
            os.remove(STATE + '.new')
        return NO_ROOM if full(e) else NOT_SAVED


def tidy(everything=False, state=True):
    """What an interrupted job left behind; or everything, with state.json first: without it, nothing may remain.
    False when something could not be deleted."""
    done = True
    for name in sorted(os.listdir(DIR) if os.path.isdir(DIR) else (), key=lambda n: n != 'state.json'):
        if everything and (state or name != 'state.json') or name == 'export.zip' or name.startswith('probe.db') or '.new' in name:
            try:
                os.remove(DIR + '/' + name)
            except OSError:
                done = False
    return done


def kept():
    """Is there a history of the plays, or at least its file?"""
    return bool(head()) or os.path.exists(DB)


def rest():
    """The state when nothing is going on."""
    return 'ok' if head() else 'failed'


def short(s, h):
    """Is something missing that only an export can bring? Up to SMALL plays, the pages bring them all."""
    return h.get('partial', False) and s['count'] > SMALL


def wanted():
    return S['state'] != 'ok' or short(S, head())


def by_export(s):
    """Was the last reading one from an export?"""
    return s['exported'] > s['read']


def lately(pages):
    """How many readings of this kind began in the last hour. Not written down: off and on again must not start the count anew."""
    STARTED[pages] = [t for t in STARTED[pages] if t > time.monotonic() - HOUR]
    return len(STARTED[pages])


def wait_for_export(s, note=''):
    """Three days from the first time it was asked for. Then the newest plays are read."""
    now = time.time()
    asked = min(s['asked'] or now, now)
    s.update(state='waiting', note=note, read=0, asked=asked, fails=0, hours=72, next=max(asked + 3 * DAY, now))


def broken_off(s, export, note, more=''):
    """The state after a reading that didn't get to its end. If that was from an export, and there is no database with which the
    hourly rounds could go on, only another export helps: it is asked for at once."""
    db = open_db(s['user']) if export and s['count'] > SMALL else None
    if db:
        db.close()                                          # left open here, it would keep the next job from writing
    if export and s['count'] > SMALL and not db:
        # (It stays there for days, long after ListenBrainz is back or the disk has room again.)
        wait_for_export(s, note and 'What went wrong at the last try: ' + note)
    else:
        s.update(state=rest(), note=note + more)


def end_job():
    child = RUN.get('child')
    RUN.clear()
    if child:
        child.kill()
        child.wait()
        last[0] = time.monotonic()                          # it may have asked something just now: the next job keeps the pause too


def load():
    """state.json; {} when the history is off. If it is damaged, the database still knows whose history it is. If that can't say it
    either, nobody knows any more who may see it: then it is off, and recover() deletes it."""
    try:
        with open(STATE, encoding='utf-8') as f:
            s = {**NEW, **json.load(f)}
        if s['owner'] and s['user'] and all(isinstance(s[k], str if isinstance(v, str) else (int, float)) for k, v in NEW.items()):
            return s
    except FileNotFoundError:
        return {}
    except (ValueError, TypeError, RecursionError):
        pass
    db = open_db()
    if not db:
        return {}
    m, now = meta(db), time.time()
    db.close()
    log('state.json was damaged and is made again')
    return dict(NEW, owner=m['owner'], user=m['user'], count=m['seen'], state=rest(), note='' if head() else STOPPED + again(1),
                read=now, next=now + HOUR)


def recover():
    """Before the first answer, and after a stumble: what is on the disk, and is anything unfinished? On "off" every device throws
    its copy away, so that is only said when it is certain. Whatever goes wrong here, the web part goes on without it."""
    global S
    with LOCK:
        end_job()
        try:
            os.makedirs(DIR, exist_ok=True)
            os.chmod(DIR, 0o700)
            S = load()
            # Of another ListenBrainz user: the program was stopped between taking up a new name and deleting the old history.
            old = S and head().get('user', S['user']).lower() != S['user'].lower()
            tidy(everything=not S or old, state=not S)
            if S.get('state') == 'reading':
                broken_off(S, by_export(S), STOPPED, again(1))
            if S:
                save()
        except Exception as e:
            log('the history can\'t be opened (%s)' % type(e).__name__)
            S = dict(NEW, broken=True, next=time.time() + HOUR,
                     note='The server can\'t open its saved history. Maré tries again within the hour.')


def turn():
    """Runs a job when its time has come. Returns the seconds until the next look."""
    with LOCK:
        now = time.time()
        if S and S['next'] > now + S['hours'] * HOUR + MINUTE:
            S['next'] = now + HOUR                          # written while the clock was wrong
        if S.get('broken') and S['next'] <= now:
            recover()
        if not S or S.get('broken') or not enabled():
            return MINUTE
        if S['next'] > now and not S['wish']:
            return min(S['next'] - now, MINUTE)
        mine, old, name, why, export = S, dict(S), S['wish'], '', bool(LENT) and not S['wish']
        whole, newest = export or S['state'] != 'ok', bool(S['asked'] and now >= S['asked'] + 3 * DAY)
        tidy()
        if name:
            task = {'user': name, 'check': True, 'last': last[0]}
        else:
            task = dict(LENT, user=S['user'], owner=S['owner'], newest=newest, fewer=S['fewer'] and not export, pages=lately(True) < 3, last=last[0])
            # The time of the next try goes to the disk before the first question. So whatever happens from here on, a crash or a
            # restart included, ListenBrainz is asked once an hour at most. If it can't be written, nothing is asked.
            S.update(next=now + HOUR, hours=1, note='')
            if whole:
                S['state'] = 'reading'
                S['exported' if export else 'read'] = now
            why = save()
        if not why:
            try:
                child = subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), '--job'],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except OSError:
                why = 'The server is too busy to read the history.'
        if why:
            if name:
                change(name, {'note': why})
            else:                                           # an export has to be handed over again: `need` says so
                S.update(old, next=now + HOUR, hours=1)
                broken_off(S, export, why, again(1))
                LENT.clear()
            return MINUTE
        RUN.update(child=child, done=0, count=0 if name else S['count'], export=export)
        if not name:
            LENT.clear()
    end = hear(child, task)
    with LOCK:
        if S is not mine or RUN.get('child') is not child:
            return 0                                        # stopped, or started anew, in the meantime
        pages = RUN.get('pages')
        RUN.clear()
        last[0] = time.monotonic()
        tidy()
        if name:
            change(name, end)
        else:
            finish(end, pages, newest, export)
        return 0


def hear(child, task):
    """Gives the job its task and listens until it ends. Returns the last thing it said."""
    limit = threading.Timer(max(60, 45 * MINUTE), child.kill)
    limit.daemon = True
    limit.start()
    end = {}
    try:
        with child.stdin as f:
            f.write(json.dumps(task).encode() + b'\n')
        task.clear()                                        # the token goes with it
        for line in child.stdout:
            end = json.loads(line)
            with LOCK:
                if RUN.get('child') is child:
                    RUN.update((k, end[k]) for k in ('done', 'count', 'pages') if k in end)
                    if 'pages' in end:                      # said before the first page or the export is asked for
                        STARTED[end['pages']].append(time.monotonic())
                        # (The count of an export says whether pages would do, should it break off: broken_off().)
                        S.update({'read': time.time()} if end['pages'] else {'exported': time.time(), 'count': end['count']})
                        save()
    except (OSError, ValueError):
        pass                                                # it died: `end` says how far it came
    child.stdout.close()
    child.wait()
    limit.cancel()
    return end


def again(hours):
    return ' Maré tries again %s.' % {1: 'within the hour', 24: 'tomorrow'}.get(hours, 'in %d hours' % hours)


def finish(end, pages, newest, export):
    """What a job has brought goes into state.json, with the time of the next one."""
    now, hours = time.time(), 1
    # Far fewer plays are believed when two hourly rounds in a row say so. A job for an export starts early and isn't one of them.
    S['fewer'] = bool(end.get('fewer')) and (S['fewer'] or not export)
    if end.get('result') == 'waiting':
        S.update(count=end['count'], asked=now if newest else S['asked'])
        wait_for_export(S)
    elif end.get('result') == 'ok' and head():
        S.update(state='ok', note=end.get('note', ''), count=end['count'], at=int(now), asked=0, fails=0, hours=1, next=now + HOUR)
    else:
        if pages:                                           # all those pages for nothing: less and less often, a day at most
            S['fails'] += 1
            hours = min(24, 2 ** min(S['fails'] - 1, 5))
        elif end.get('unknown') and not kept():
            hours = 24                                      # with a history, a name that is gone is one failure like another
        S.update(hours=hours, next=now + hours * HOUR)
        broken_off(S, export, end.get('note') or STUMBLED, again(hours))
        log('a reading failed (%s)' % (end.get('why') or end.get('note') and 'said in the app' or 'the job ended by itself'))
    if pages and end.get('skipped'):
        log('%d plays could not be read' % end['skipped'])
    if LENT and wanted():
        S['next'] = 0                                       # an export came in while this was at work
    else:
        LENT.clear()
    save()


def change(name, end):
    """ListenBrainz was asked about another name. If it knows it, a new history takes the place of the old one, and an export that
    was sent along is read for it; if not, nothing changes, and the export is dropped."""
    global S
    why = end.get('note') or STUMBLED
    if end.get('result') == 'known':
        new = dict(NEW, owner=S['owner'], user=name, state='reading', count=end['count'])
        why = save(new)
        if not why:
            S = new
            tidy(everything=True, state=False)
            return
    LENT.clear()
    S.update(wish='', note=why + ' The history of "%s" stays as it was.' % S['user'])
    save()


def keeper():
    while True:
        try:
            checks()
            wait = turn()
        except Exception as e:                              # whatever it is: the web part goes on, and so does the next round
            log('the keeper stumbled (%s)' % type(e).__name__)
            recover()
            wait = 10 * MINUTE
        WAKE.wait(max(wait, .02))
        WAKE.clear()


# ---- Who is asking. Navidrome locks a user name for 20 seconds after 5 wrong sign-ins from one address, and Caddy and this
# program share an address: too many wrong questions from here would stop the music.

PEPPER = os.urandom(16)
KNOWN = {}                                                  # sign-in -> [good until, admin or None when not asked]
GOOD = {}                                                   # sign-in -> user name: the last ones that were right once
REFUSED = {}                                                # sign-in -> [not asked again until, pause]
WRONG = {}                                                  # user name -> the times of its wrong sign-ins
EXTRA = {}                                                  # user name -> when one was asked although there were too many wrong ones
AWAY = [0.0]                                                # Navidrome didn't answer: not asked again until
ONE = threading.Lock()                                      # one question at a time: ten devices at once are one question


def navidrome(call, **q):
    """One question to Navidrome, or None. POST: the sign-in is then in no address, and so in nobody's log."""
    try:
        body = urllib.parse.urlencode(dict(q, v='1.16.1', c='Mare server', f='json')).encode()
        where = settings().get('NAVIDROME', '').rstrip('/') + '/rest/' + call + '.view'
        with LAN.open(urllib.request.Request(where, body, {'User-Agent': AGENT}), timeout=5) as r:
            return dict(json.loads(r.read(1 << 16))['subsonic-response'])
    except NET:
        return None


def inquire(call, u, t, s, key, **more):
    """One question about a sign-in, the only way there is to ask one: ('ok' | 'signin' | 'wait' | 'navidrome', Navidrome's answer).
    'signin': refused, 'wait': too many wrong ones just now, 'navidrome': it doesn't answer. Only with ONE held."""
    now, name = time.monotonic(), u.lower()
    until, pause = REFUSED.get(key, (0, 0))
    if until > now:
        return 'signin', None
    if AWAY[0] > now:
        return 'navidrome', None
    for n in [n for n, times in WRONG.items() if times[-1] < now - 25 / FAST]:
        del WRONG[n]
    tries = [x for x in WRONG.get(name, []) if x > now - 25 / FAST]
    if len(tries) >= 3 or len(WRONG) > 200 or pause and key in GOOD:
        # Somebody else's wrong tries must not shut out a device that was let in before: it gets one question more. That makes
        # four wrong ones in 25 seconds at most. (One that was refused since gets no other: after a change of the password the
        # old devices would take the three from the new sign-in.)
        if key not in GOOD or EXTRA.get(name, -DAY) > now - 25 / FAST:
            return 'wait', None
        EXTRA[name] = now
    r = navidrome(call, u=u, t=t, s=s, **more)
    now = time.monotonic()
    if r and r.get('status') == 'ok':
        REFUSED.pop(key, None)
        GOOD.pop(key, None)
        GOOD[key] = name
        # 20 for each name: nobody pushes out somebody else's devices with sign-ins of his own.
        for k in [k for k, n in GOOD.items() if n == name][:-20] + list(GOOD)[:-300]:
            GOOD.pop(k, None)
        return 'ok', r
    if r and (r.get('error') or {}).get('code') in (40, 41):
        KNOWN.pop(key, None)
        WRONG[name] = tries + [now]
        # During such a lock Navidrome refuses the right sign-in with the same words. So a refused one is asked about again: one
        # that was right before after 25 s each time, any other less and less often, after 25 s, 50 s, … an hour.
        pause = 25 / FAST if key in GOOD else min(pause * 2 or 25 / FAST, HOUR)
        REFUSED.pop(key, None)
        REFUSED[key] = (now + pause, pause)
        while len(REFUSED) > 1000:
            del REFUSED[next(iter(REFUSED))]
        return 'signin', None
    AWAY[0] = now + 5 / FAST
    return 'navidrome', None


def signed_in(u, t, s):
    """What inquire() says about this sign-in, and the key under which a good one is remembered for five minutes."""
    if not (u and s and re.fullmatch('[0-9a-fA-F]{32}', t or '')) or len(u) > 200 or len(s) > 200:
        return 'signin', None
    key = hashlib.sha256(PEPPER + json.dumps([u, t, s]).encode()).digest()
    if KNOWN.get(key, [0])[0] > time.monotonic():
        return 'ok', key
    with ONE:
        if KNOWN.get(key, [0])[0] > time.monotonic():
            return 'ok', key
        r = inquire('ping', u, t, s, key)[0]
        if r == 'ok':
            now = time.monotonic()
            for k in [k for k, v in KNOWN.items() if v[0] < now]:
                del KNOWN[k]
            KNOWN[key] = [now + 300 / FAST, None]
        return r, key


def is_admin(u, t, s, key):
    """False as well when Navidrome can't be asked, or says that this sign-in is no longer right."""
    with ONE:
        known = KNOWN.get(key) or [0, None]
        if known[1] is None:
            r, said = inquire('getUser', u, t, s, key, username=u)
            if r == 'ok':
                known[1] = bool((said.get('user') or {}).get('adminRole'))
        return bool(known[1])


CHECKED = {}                                                # the last look at the surroundings, for /story/health


def checks():
    """Does everything the history needs work here? At the start, and then once an hour until all is well (after a power cut this is up
    before Navidrome) and while there is a history to keep up to date: nobody is asked for a thing that is switched off. Only the keeper looks, because ListenBrainz may take half a minute not to
    answer: whoever asks /story/health hears at once what it found last, and how long ago that was."""
    well = all(CHECKED.get(k) for k in ('store', 'navidrome', 'listenbrainz'))
    if CHECKED and (time.monotonic() - CHECKED['when'] < HOUR or well and (not S or not enabled())):
        return
    try:
        import sqlite3
        room()
        db = sqlite3.connect(DIR + '/probe.db')
        db.execute('create table t(a)')
        db.close()
        store = True
    except Exception:
        store = False
    with LOCK:
        tidy()                                              # the file it tried with
    try:
        with lb('/1/status/get-dump-info') as r:
            web = r.status == 200
    except urllib.error.HTTPError as e:
        web = e.code < 500
    except NET:
        web = False
    # Without a sign-in Navidrome answers "a parameter is missing", which doesn't count as a wrong sign-in.
    CHECKED.update(store=store, listenbrainz=web, navidrome=navidrome('ping') is not None, when=time.monotonic())


def view():
    with LOCK:
        s = {**NEW, 'state': 'off', **S}
        h = head() if s['user'] else {}
        state, note = 'reading' if s['wish'] or LENT else s['state'], '' if s['wish'] else s['note']
        if state == 'ok' and not h:                         # damaged or deleted by somebody: the next round makes it again
            state, note = 'failed', note or 'The saved history can\'t be read. Maré makes it again within the hour.'
        done = count = h.get('count', 0)                    # the plays in the file; while it is being made, how far that is
        if state in ('reading', 'waiting'):
            done, count = RUN.get('done', 0), 0 if s['wish'] else RUN.get('count', s['count'])
        need = (state == 'waiting' or short(s, h)) and not (s['wish'] or LENT or RUN.get('export'))
        return {'state': state, 'program': PROGRAM, 'user': s['user'], 'done': done, 'count': count,
                'oldest': h.get('oldest', 0), 'newest': h.get('newest', 0),
                'rev': h.get('rev', ''), 'at': s['at'] or h.get('at', 0), 'partial': h.get('partial', False),
                'need': 'export' if need else '', 'note': note}


def start(owner, user, export, token):
    """(is it going on now, was the export taken). False, False when it can't be written down: then nothing has changed.
    A second start joins what is already going on."""
    global S
    with LOCK:
        now, taken = time.time(), bool(export) and lately(False) < 3
        ago = lambda t: now - t if t <= now else now        # a time still to come was written while the clock was wrong
        if S.get('broken'):
            return False, False
        if S and S['user'].lower() == user.lower():
            # Two readings from an export are an hour apart, and so are two by pages; but one doesn't wait for the other.
            taken = taken and ago(S['exported']) >= HOUR and wanted()
            new = dict(S, wish='')                          # if another name was wanted: back to the one it has
            # (While a round of this name is at work, the export waits in LENT: finish() sees to it. What is at work for a wish ends.)
            if (taken or not export and S['state'] == 'failed' and ago(S['read']) >= HOUR) and (S['wish'] or not RUN):
                new.update(state='reading', note='', next=0)
        elif S and kept():                                  # the old history stays until ListenBrainz knows the new name
            new = dict(S, wish=user)
            if S['wish'].lower() == user.lower():
                new = S
            elif S['state'] == 'reading':
                broken_off(new, by_export(S), STOPPED, again(1))
        else:
            new = dict(NEW, owner=owner, user=user, state='reading')
        if new != S:
            if save(new):
                return False, False
            if not S or (new['user'], new['wish']) != (S['user'], S['wish']):
                end_job()                                   # what is at work, or waits for its turn, was for the name before
                LENT.clear()
            S = new
            if not kept():
                tidy(everything=True, state=False)          # leftovers that nobody can read
        if taken:
            LENT.update(export=export, token=token)
    WAKE.set()
    return True, taken


def stop():
    """Deletes everything. False when the server can't: then the history is still there."""
    global S
    with LOCK:
        end_job()
        LENT.clear()
        if not tidy(everything=True) and os.path.exists(STATE):
            recover()
            return False
        S = {}
        return True


class Few:
    """The head of a request may have 16 KB. Python allows 100 lines of 64 KB each, and that for every caller at once."""
    def __init__(self, f, left):
        self.f, self.left = f, left

    def readline(self, limit):
        line = self.f.readline(min(limit, self.left + 1)) if self.left > 0 else b''
        self.left -= len(line)
        if self.left <= 0:
            raise http.client.LineTooLong('head')           # answered with 431
        return line


class Handler(BaseHTTPRequestHandler):
    # One answer per connection: they come from this machine, and an idle one would only hold a thread.
    protocol_version, server_version, sys_version, wbufsize, timeout = 'HTTP/1.1', 'Mare', '', 1 << 16, 10
    answered = False

    def log_message(self, *a):
        pass

    def send_error(self, code, *a, **k):                    # Python's own error page is HTML, which the app reads as "no such service"
        self.say(code, {'error': 'request'})

    def parse_request(self):
        whole, self.rfile = self.rfile, Few(self.rfile, (16 << 10) - len(self.raw_requestline))
        try:
            return super().parse_request()
        finally:
            self.rfile = whole

    def begin(self, code, **headers):
        self.answered = self.close_connection = True
        self.send_response(code)
        for k, v in dict(headers, Content_Type='application/json', Cache_Control='no-store', Connection='close').items():
            self.send_header(k.replace('_', '-'), str(v))
        self.end_headers()

    def say(self, code, what, **headers):
        body = json.dumps(what).encode()
        self.begin(code, Content_Length=len(body), **headers)
        if self.command != 'HEAD':
            self.wfile.write(body)

    def who(self):
        """The signed-in user's name, or None after saying no. "Dan" and "dan" are one user for Navidrome, but "Éva" and "éva" are
        two: only A to Z are made small."""
        kind, _, text = self.headers.get('Authorization', '').partition(' ')
        p = dict(urllib.parse.parse_qsl(text, keep_blank_values=True)) if kind == 'Subsonic' else {}
        self.sign = [p.get(k, '') for k in 'uts']
        r, self.key = signed_in(*self.sign)
        if r == 'ok':
            return self.sign[0].translate({n: n + 32 for n in range(65, 91)})
        self.say({'signin': 401, 'wait': 429, 'navidrome': 503}[r], {'error': r}, **({'Retry_After': 25} if r == 'wait' else {}))

    def other(self, u, admins=False):
        """True when the history is somebody else's (and that has been said). An admin may stop it, but not read it. When nobody
        knows whose it is, because the disk can't be read, there is nothing in the answers either."""
        with LOCK:
            theirs = S and S['owner'] != u and (admins or not S.get('broken'))
        if not theirs:
            return False
        admin = is_admin(*self.sign, self.key)
        if admins and admin:
            return False
        self.say(403, {'error': 'other-user', 'admin': admin})
        return True

    def body(self):
        """The JSON sent along, or None. A slow sender gets two seconds in all, because it holds a thread before anybody has asked
        who it is."""
        n, got, end = self.headers.get('Content-Length', '0'), b'', time.monotonic() + 2
        if not re.fullmatch('[0-9]{1,4}', n) or int(n) > 4096:
            return None
        try:
            while len(got) < int(n):
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.connection.settimeout(left)
                part = self.rfile.read1(int(n) - len(got))
                if not part:
                    return None
                got += part
            return dict(json.loads(got or b'{}'))
        except (ValueError, TypeError, RecursionError, socket.timeout):
            return None
        finally:
            self.connection.settimeout(self.timeout)

    def health(self):
        c = dict(CHECKED)
        self.say(200, {'program': PROGRAM, 'python': sys.version.split()[0], 'store': c.get('store'), 'navidrome': c.get('navidrome'),
                       'listenbrainz': c.get('listenbrainz'), 'age': int(time.monotonic() - c['when']) if c else None,
                       'authorization': bool(self.headers.get('Authorization')), 'enabled': enabled()})

    def plays(self):
        if not S or S.get('broken') or not head():
            return self.say(404, {'error': 'none'})
        with open(PLAYS, 'rb') as f:
            if 'gzip' in self.headers.get('Accept-Encoding', ''):
                self.begin(200, Content_Encoding='gzip', Content_Length=os.fstat(f.fileno()).st_size)
                shutil.copyfileobj(f, self.wfile, 1 << 16)
            else:
                self.begin(200)                             # its length isn't known: the end of the connection is the end of the file
                shutil.copyfileobj(gzip.GzipFile(fileobj=f), self.wfile, 1 << 16)

    def get(self, path):
        if path == '/story/health':
            return self.health()
        if path not in ('/story/state', '/story/plays'):
            return self.say(404, {'error': 'unknown'})
        u = self.who()
        if u is None or self.other(u):
            return None
        return self.say(200, view()) if path == '/story/state' else self.plays()

    def post(self, path):
        sent = self.body()                                  # read first: an answer before the question was heard may get lost
        if path not in ('/story/start', '/story/stop'):
            return self.say(404, {'error': 'unknown'})
        if path == '/story/start' and not enabled():
            return self.say(409, {'error': 'version'})
        u = self.who()
        if u is None or self.other(u, admins=path == '/story/stop'):
            return None
        if path == '/story/stop':
            return self.say(200, view()) if stop() else self.say(507, {'error': 'storage'})
        user, export, token = ((sent or {}).get(k) for k in ('user', 'export', 'token'))
        user = user.strip() if isinstance(user, str) else ''
        lent = type(export) is int and export > 0 and isinstance(token, str) and re.fullmatch(r'[\w-]{8,100}', token, re.A)
        if not 0 < len(user) <= 100 or not user.isprintable() or (export or token) and not lent:
            return self.say(400, {'error': 'request'})
        with LOCK:                                          # two people at the same moment: only the first one owns it
            if S and S['owner'] != u and not S.get('broken'):
                return self.say(403, {'error': 'other-user', 'admin': False})
            going, taken = start(u, user, export if lent else None, token if lent else None)
            if not going:
                return self.say(507, {'error': 'storage'})
            r = view()
            if lent:                                        # while there is nothing yet, the app must keep the one that wasn't taken
                r.update(taken=taken, need=r['need'] if taken or r['rev'] else 'export')
            return self.say(200, r)

    def answer(self, how):
        try:
            how(self.path.partition('?')[0])
        except (ConnectionError, socket.timeout):
            self.close_connection = True
        except Exception as e:
            log('a question failed (%s)' % type(e).__name__)
            if not self.answered:
                self.say(500, {'error': 'program'})

    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)


class Server(ThreadingHTTPServer):
    daemon_threads, block_on_close, request_queue_size = True, False, 32

    def process_request(self, request, address):
        if threading.active_count() > 60:                   # a flood is turned away, not stored
            return self.shutdown_request(request)
        return super().process_request(request, address)

    def handle_error(self, request, address):
        pass                                                # the caller went away; anything else is caught in answer()


def main():
    os.umask(0o077)                                         # the folder and every file in it: only for this program
    recover()
    server = Server(('127.0.0.1', PORT), Handler)
    web = threading.Thread(target=server.serve_forever, daemon=True)
    web.start()
    while True:
        work = threading.Thread(target=keeper, daemon=True)
        work.start()
        while web.is_alive() and work.is_alive():
            web.join(MINUTE)
        if not web.is_alive():
            return 1                                        # systemd starts it again
        log('the keeper had stopped and was started again')
        recover()


if __name__ == '__main__':
    sys.exit(job_main() if '--job' in sys.argv else main())
MARE_STORY_PY
}
story_service() {
  cat <<'EOF'
[Unit]
Description=Maré: keeps the listening history and answers the app
ConditionPathExists=/usr/bin/python3
# Without this systemd gives up for good after five failures in a row.
StartLimitIntervalSec=0

[Service]
User=mare
ExecStart=/usr/bin/python3 -I /usr/local/bin/mare-story
Restart=always
RestartSec=30s
TimeoutStopSec=10s
StateDirectory=mare/story
StateDirectoryMode=0700
UMask=0077
NoNewPrivileges=yes
# Behind the web server for the processor, stopped before it when memory runs out, and never above this much.
Nice=10
OOMScoreAdjust=500
MemoryMax=160M
# No memory dump after a crash: a sign-in or the ListenBrainz token could be in it.
LimitCORE=0
Environment=MALLOC_ARENA_MAX=2
# What it prints (only errors) is kept, systemd's own "started / stopped" is not. The journal takes about this many lines an
# hour from it and drops the rest (two or three times as many while the disk has room).
SyslogLevel=notice
LogLevelMax=notice
LogRateLimitIntervalSec=1h
LogRateLimitBurst=50

[Install]
WantedBy=multi-user.target
EOF
}
story_setup() {
  cat <<'EOF'
#!/bin/sh
# Maré: Python for the listening history, then switches the history on. Written by mare.sh, started by mare.sh and by
# mare-update (every hour until it has worked once); nobody waits for it.
export DEBIAN_FRONTEND=noninteractive
python=${MARE_ROOT:-}/usr/bin/python3
ready() { "$python" -I -c 'import http.server, sqlite3, ssl, zipfile' 2>/dev/null; }
later() { echo "<4>$1 The next hourly check tries again."; exit 1; }
# A package installation that was cut off (a restart, the time limit) blocks every later one until this has run. "confold":
# never stop to ask whether Maré's own Caddyfile may stay.
keep="--force-confdef --force-confold"
dpkg $keep --configure -a >/dev/null
if ! ready; then
  [ "$(df -m --output=avail / | tail -n 1)" -lt 150 ] && later "Less than 150 MB free, so Python was not installed."
  apt="apt-get -qq -o DPkg::Lock::Timeout=600 -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30"
  $apt update            # says "done" even without internet: only the last check counts
  $apt install -y --no-install-recommends -o "DPkg::Options::=--force-confdef" -o "DPkg::Options::=--force-confold" python3 >/dev/null
  apt-get clean
fi
ready || later "Python is not there yet (no internet, or another installation is running)."
systemctl enable -q mare-story.service
systemctl start --no-block mare-story.service
EOF
}
story_setup_service() {
  printf '%s\n' '[Unit]' 'Description=Maré: Python for the listening history' '' \
    '[Service]' 'Type=oneshot' 'ExecStart=/usr/local/bin/mare-story-setup' 'TimeoutStartSec=30min' 'Nice=10' 'OOMScoreAdjust=500'
}
# Inside the container (or a test root). The user "mare" is there by now (install_geo_local / push_geo).
install_story_local() {
  local root=${MARE_ROOT:-} units changed=0
  units=$root/etc/systemd/system
  mkdir -p "$root/usr/local/bin" "$units"
  story_script | put "$root/usr/local/bin/mare-story" 755 && changed=1
  story_service | put "$units/mare-story.service" 644 && changed=1
  story_setup | put "$root/usr/local/bin/mare-story-setup" 755
  story_setup_service | put "$units/mare-story-setup.service" 644
  systemctl daemon-reload >/dev/null 2>&1
  if [[ ! -x $root/usr/bin/python3 || ! -e $units/multi-user.target.wants/mare-story.service ]]; then
    systemctl start --no-block mare-story-setup.service >/dev/null 2>&1
  elif ((changed)); then systemctl restart --no-block mare-story.service >/dev/null 2>&1; fi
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

  write_conf "$nav" "$new" "$pin" "$auto" | put "$conf" 644 || true     # the history program may read it at any moment
  rm -rf "$www/mare.old" "$cf.old" "$root/var/lib/mare/failed"
  install_updater_local "$auto"
  install_geo_local
  status "$new" updated "Updated from ${was:-an earlier version}"
  echo "mare-update: installed $new (was ${was:-?})"
  install_story_local || true     # last, when the update is already done and reported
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
      # (mare-story-setup may be installing the very same thing: wait for it instead of giving up)
      command -v python3 >/dev/null 2>&1 || { export DEBIAN_FRONTEND=noninteractive; apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq -o DPkg::Lock::Timeout=600 python3 >/dev/null 2>&1 || true; }
      if command -v python3 >/dev/null 2>&1; then
        systemctl enable -q --now mare-geo.timer >/dev/null 2>&1 || true
        systemctl start --no-block mare-geo.service >/dev/null 2>&1 || true
      fi
    else systemctl disable -q --now mare-geo.timer >/dev/null 2>&1 || true; fi'
  rm -rf "$tmp"
}
push_story() {   # push_story CTID: the same steps as the container's own update, as a small script run in the container
  local tmp in=/var/lib/mare/story-install
  tmp=$(mktemp)
  { declare -f put story_script story_service story_setup story_setup_service install_story_local
    echo "install_story_local; rm -f $in"; } >"$tmp"
  pct push "$1" "$tmp" "$in" && pct exec "$1" -- bash "$in"
  rm -f "$tmp"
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
    push_story "$EXISTING" || true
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
push_story "$CTID" || true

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
