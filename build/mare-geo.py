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
