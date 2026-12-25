# 1.12, "Your history": the listening history for the mock. Off unless switched on: then /story/* answers as build/mare-story.py does, and
# the mock's ListenBrainz (listens, count, export) tells the same history. The library gets twelve albums more, each there for one rule.
#   GET /__story?1             on: the history is there (state ok). /__story?0 = off, everything as before
#     &n=12000                 about so many plays (default 3000); more than 10,000 need an export
#     &state=off|reading|waiting|ok|failed     what the program says first. off: "Read my history" works, start and stop too
#     &speed=3                 seconds a reading takes after "start" (state=reading stands still, for pictures)
#     &partial=1               only the newest plays are in the file, and need is "export" (&need=0: is "")
#     &note=<text>             beside ok, waiting or failed
#     &owner=other[&admin=1]   the history of another Navidrome user: 403
#     &none=1 | 502 | html     no such service: 404 | 502 | the app's own page with 200. &busy=401|429|503: refused like that
#     &stray=1                 three plays in 2012, long before everything else
#     &real=1[&fast=60]        the real build/mare-story.py answers (in a scratch folder). fast=60: its hour is a second, its three days 72
#                              seconds; fast=10: six seconds. (It wants a real token: TOKEN below; the imitation also takes "good")
#   GET /__story/expect?tz=Europe/Lisbon   what the app must say, worked out below by plain loops
#   GET /__story/info          count, state, exports asked for and deleted, calls so far
#   GET /__story/add?id=so1_1&at=<UNIX s>  a play arrives at ListenBrainz (scrobbles to the mock do the same)
#   GET /__story/read          the program's hourly round: it takes in what ListenBrainz has now
#   GET /__story/export?completed | failed | old | period | clear     the pending export is ready / failed; one from 30 hours ago or of a few
#                              months is on the list; the list is empty. (By itself an export is ready after &ready=4 seconds)
#   GET /__story/kill          real=1: the program is gone (502); /__story/again: it is started again
# Two Navidrome users: demo / secret and eva / other (for "somebody else signs in on this device").
import bisect, copy, datetime as dt, functools, gzip, hashlib, io, json, os, random, re, shutil, subprocess, sys, tempfile, threading, time, unicodedata, zipfile
import urllib.error, urllib.request
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlparse
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
at = lambda y, m, d, hh=12, mm=0, ss=0: int(dt.datetime(y, m, d, hh, mm, ss, tzinfo=UTC).timestamp())
iso = lambda t: time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t))
DAY = 86400
START, HOLE = at(2019, 3, 4, 19), (at(2021, 6, 10), at(2021, 9, 8))         # recorded since; nothing at all was recorded in between
SINCE = at(2024, 3, 2, 10)                                                  # Navidrome counts plays since it was set up

# ---------------------------------------------------------------- the library: the usual twelve albums and these
def more_albums(base):
    """(album, its songs). What each is for stands beside it."""
    def make(i, name, artist, year, added, titles, version='', by=None, date=None):
        aid = f'st{i}'
        songs = [dict(id=f'{aid}_{t}', title=x, artist=(by or {}).get(t, artist)[1], artistId=(by or {}).get(t, artist)[0], displayAlbumArtist=artist[1], album=name, albumId=aid, coverArt=aid, duration=150 + t * 11, track=t,
                      discNumber=1, year=year, genre='Fado', isDir=False, suffix='flac', bitRate=900, bitDepth=16, samplingRate=44100, size=30_000_000, created=added) for t, x in enumerate(titles, 1)]
        a = dict(id=aid, name=name, artist=artist[1], artistId=artist[0], coverArt=aid, songCount=len(songs), duration=sum(s['duration'] for s in songs), year=year, genre='Fado', songs=songs, created=added)
        if version: a['version'] = version
        if date: a['releaseDate'] = date
        return a
    first = '2024-03-02T10:00:00Z'
    lua, lights, marta, kilo, sal = [(f'ar{i}', n) for i, n in enumerate(('Lua Azul', 'The Northern Lights', 'Marta Fado', 'Kilo Echo', 'Sal & Pimenta'), 1)]
    two, sigma, nova, various = ('ar1', 'Lua Azul • Marta Fado'), ('ar6', 'Sigma'), ('ar7', 'Nova Onda'), ('ar8', 'Various Artists')
    names = lambda n: [s['title'] for s in base[n]['songs']]
    return [
        make(0, 'Saudade (Ao Vivo)', marta, 2020, first, names(2), date={'year': 2020, 'month': 10, 'day': 2}),       # live: the studio album's titles, a story of its own
        make(1, 'Horizonte (2011 Remaster)', kilo, 1988, first, ['Horizonte', 'Linha', 'Longe'], version='2011 Remaster'),   # two editions: "Horizonte" may be either,
        make(2, 'Horizonte (Deluxe Edition)', kilo, 1988, first, ['Horizonte', 'Linha', 'Longe', 'Perto'], version='Deluxe Edition'),   # so neither has a story
        make(3, 'Old Tram 28 (Deluxe Edition)', lua, 1995, first, names(5) + ['Old Tram 28 (Demo)', 'Old Song 2 (Demo)'], version='Deluxe Edition'),   # the bare name stays with al5
        make(4, 'Noites de Lisboa', various, 2022, first, ['Night Drive', 'Ruas', 'Tejo', 'Farol'], by={1: lights, 2: marta, 3: sal, 4: sigma}),   # a compilation: any artist fits
        make(5, 'Duas Vozes', two, 2023, first, ['Duas Vozes', 'Canto', 'Resposta', 'Fim'], date={'year': 2023, 'month': 4, 'day': 14}),        # a joint credit
        make(6, '÷', sigma, 2021, first, ['÷', '+', 'Raiz'], date={'year': 2021, 'month': 10, 'day': 1}),            # names without a letter
        make(7, 'Primeira Vez', nova, 2026, '2026-08-20T10:00:00Z', ['Primeira Vez', 'Segunda', 'Terceira (O Regresso)', 'Quarta']),            # new; a subtitle that isn't told on
        make(8, 'Silêncio', sal, 1988, first, ['Silêncio', 'Pausa', 'Sopro', 'Nada']),                               # away for years, but the hole lies in between
        make(9, 'Rosa dos Ventos', lights, 1990, first, ['Rosa dos Ventos', 'Norte', 'Sul', 'Leste']),               # away for years, but heard from a single
        make(10, 'Greatest Hits', kilo, 2001, first, ['Neon Rivers', 'Hit Two', 'Hit Three']),                       # the same name as an album that isn't in the library
        make(11, 'Lado B', lights, 2016, first, ['Lado B', 'Eco', 'Fita']),                                          # only from another release: nothing to say
        make(12, 'Concertos', kilo, 2005, first, ['I. Allegro', 'II. Adagio', 'I. Allegro', 'II. Adagio']),          # titles that are on it twice
    ]

def dress(albums, extra, artists):
    """The library as it is while the history is on. Changes copies only."""
    albums[5]['songs'][4]['artist'] = 'Lua Azul feat. Marta Fado'                                                    # a guest
    for a in albums:
        a['created'] = min(s['created'] for s in a['songs'])
    return albums + extra, artists + [('ar6', 'Sigma'), ('ar7', 'Nova Onda'), ('ar8', 'Various Artists')]

# ---------------------------------------------------------------- the history
ELSEWHERE = [('Os Vizinhos', 'Rés do Chão'), ('Carta Branca', 'Correio Azul'), ('Nadia Reis', 'Slow Coast'), ('Halden', 'Harbour Notes'), ('Halden', 'Winter Notes'), ('The Paper Kites Club', 'Kitchen Tapes'),
             ('Tomás Prado', 'Alentejo'), ('Orquestra do Cais', 'Suite do Cais'), ('Vera Lume', 'Candeia'), ('Vera Lume', 'Candeia (Remastered)'), ('Queensway', 'Greatest Hits'), ('Lua Azul', 'Lua Cheia'), ('Ondine', 'Undertow')]

class Play(tuple):
    """(at, artist, title, release or '', seconds or 0), and the song's id in the library when it was played from there."""
    sid = None

def history(albums, n, now, stray=False):
    r = random.Random(28); lib = {a['id']: a for a in albums}; out = []
    def put(t, artist, title, release, sec, sid=None):
        p = Play((int(t), artist, title, release, sec)); p.sid = sid; out.append(p)
    def sit(t, aid, which=None, release=None, artist=None, title=None):
        """An album (or some of its songs) from t on, one song after the other. When the last one began."""
        for s in lib[aid]['songs'] if which is None else [lib[aid]['songs'][i - 1] for i in which]:
            put(t, artist or s['artist'], title(s['title']) if title else s['title'], lib[aid]['name'] if release is None else release, s['duration'], s['id'] if release is None or release else None)
            t += s['duration']
        return t
    # al0: heard every year; also across the edges of months, a year and a day in every time zone
    for y in range(2019, 2027):
        for m, d in ((4, 9), (11, 20)):
            if START < at(y, m, d) < now - DAY and not HOLE[0] <= at(y, m, d) < HOLE[1]: sit(at(y, m, d, 20, r.randrange(50)), 'al0', None if m == 4 else (1, 2, 3))
    for t in (at(2022, 12, 31, 23, 52), at(2023, 6, 30, 22, 55), at(2024, 2, 1, 2, 57), at(2024, 9, 30, 10, 54), at(2025, 12, 31, 10, 55), at(2026, 1, 1, 2, 56)): sit(t, 'al0')
    a = lib['al0']['songs']                                                                                          # doubles: told twice. The third is a play of its own
    for t in (at(2025, 5, 6, 21), at(2026, 2, 7, 18)):
        for gap in (0, 3, a[7]['duration'] // 2 - 1, a[7]['duration'] // 2 + 2): put(t + gap, a[7]['artist'], a[7]['title'], 'Maré Alta', a[7]['duration'], a[7]['id'])
        for gap in (0, 29, 31): put(t + 900 + gap, 'Halden', 'Untitled Tape', '', 0)                                 # (its length isn't known: 30 s)
    # al1: away for four years, back this week. Before that also from a compilation, and once without a release
    for t in (at(2019, 5, 3, 21), at(2020, 2, 14, 20), at(2020, 2, 21, 20), at(2020, 10, 4, 18), now - 4 * 365 * DAY - 45 * DAY): sit(t, 'al1')
    put(at(2022, 3, 5, 17), 'The Northern Lights', 'Night Drive', '', 47)                                            # on two albums of the library: counts for neither
    sit(now - 3 * DAY, 'al1'); sit(now - 2 * DAY, 'al1', (1, 2))
    # al2: under its own name, then as an edition; the live album beside it, and one that isn't in the library
    for t in (at(2019, 3, 20, 21), at(2019, 12, 1, 16), at(2021, 1, 9, 22)): sit(t, 'al2')
    for t in (at(2023, 2, 11, 21), at(2023, 2, 12, 21), at(2023, 2, 25, 9), at(2024, 7, 7, 13)): sit(t, 'al2', release='Saudade (Remastered 2021)')
    sit(at(2024, 7, 9, 13), 'al2', (1, 2), release='Saudade (Live)'); sit(at(2024, 8, 9, 13), 'al2', (3,), release='Saudade (Ao Vivo em Lisboa)')
    for t in (at(2021, 11, 2, 21), at(2022, 5, 5, 21), at(2025, 10, 10, 21)): sit(t, 'st0')
    # al3: only in May 2024. al4: one song, once. al6: never. al8: Navidrome counted plays that ListenBrainz never got
    sit(at(2024, 5, 14, 15), 'al3'); sit(at(2024, 5, 18, 15), 'al3', (1, 2, 5))
    sit(at(2024, 5, 12, 15), 'al4', (3,))
    # al7: came into the library in June 2024, after the start: its first play is a fact
    for t in (at(2024, 6, 15, 10), at(2024, 6, 16, 10), at(2024, 6, 29, 10), at(2024, 10, 3, 19), at(2025, 3, 8, 9), at(2026, 6, 1, 20)): sit(t, 'al7')
    sit(at(2025, 4, 2, 9), 'al7', (2, 4), release='')                                                                # without a release, on one album only: these count
    # al9: Navidrome counted more (see count()). al10: heard as a single before it was here
    for t in (at(2025, 2, 10, 19), at(2025, 6, 11, 19)): sit(t, 'al9')
    sit(at(2023, 8, 8, 19), 'al10', (1,), release='Kerosene - Single')
    for t in (at(2025, 7, 20, 19), at(2025, 7, 21, 19), at(2026, 3, 11, 19)): sit(t, 'al10')
    # al11: since January 2026; today as well
    for t in (at(2026, 1, 12, 19), at(2026, 1, 30, 19), at(2026, 9, 2, 19)): sit(t, 'al11')
    sit(now - 1500, 'al11', (1, 2, 3))
    # the others: see more_albums()
    sit(at(2020, 6, 1, 18), 'st1', release='Horizonte'); sit(at(2022, 6, 1, 18), 'st2', release='Horizonte'); sit(at(2024, 11, 3, 18), 'st2')
    sit(at(2022, 9, 9, 18), 'st3'); sit(at(2023, 9, 9, 18), 'st3', (1, 2, 9, 10))
    sit(at(2022, 7, 15, 18), 'st4'); sit(at(2022, 7, 28, 18), 'st4'); sit(at(2023, 12, 24, 18), 'st4', (2, 3))
    for t in (at(2023, 4, 20, 20), at(2023, 4, 22, 20), at(2024, 4, 14, 20)): sit(t, 'st5')
    sit(at(2021, 9, 10, 20), 'st6', (3,), release='')                                                                # Sigma: heard first within 60 days of the second start
    for t in (at(2021, 10, 20, 20), at(2022, 1, 5, 20), at(2025, 1, 5, 20)): sit(t, 'st6')
    for t in (at(2026, 9, 14, 20), at(2026, 10, 2, 20), at(2026, 10, 5, 20)): sit(t, 'st7', title=lambda x: x.replace(' (O Regresso)', ''))
    sit(at(2020, 1, 9, 21), 'st8'); sit(at(2021, 2, 9, 21), 'st8'); sit(now - 5 * DAY, 'st8')
    sit(at(2020, 3, 9, 21), 'st9'); sit(at(2022, 2, 9, 21), 'st9'); sit(at(2024, 3, 19, 21), 'st9', (1,), release='Rosa dos Ventos - Single'); sit(now - 6 * DAY, 'st9')
    sit(at(2023, 5, 25, 21), 'st10'); sit(at(2020, 12, 12, 21), 'st11', release='Fitas Antigas'); sit(at(2024, 11, 23, 21), 'st12'); sit(at(2025, 1, 23, 21), 'st12', (1, 2))
    put(at(2025, 9, 9, 9), 'Kilo Echo & Halden', 'Ponte', 'Ponte', 200)                                              # a joint credit, not in the library
    for k in range(5): put(at(2021, 5, 1 + 4 * k, 9), 'Sal & Pimenta', 'Rádio', 'Rádio', 180)                        # "&", and yet one artist
    if stray: [put(at(2012, 8, 1 + k, 9), 'Vera Lume', 'Candeia 1', 'Candeia', 200) for k in range(3)]
    # and the evenings in between: what one plays again and again, and what isn't in the library
    rest = [x for x in ('al0', 'al5', 'al5', 'al5', 'st3')] + ELSEWHERE * 2
    room = [(START, HOLE[0]), (HOLE[1], now - 2 * DAY)]; long = sum(b - a for a, b in room); evenings = max(130, int((n - len(out)) / (5.5 if n < 6000 else 8.4)))
    for k in range(evenings):
        t = START + (k + r.random() * .8) * long / evenings
        if t >= HOLE[0]: t += HOLE[1] - HOLE[0]
        x = r.choice(rest); first = r.randint(1, 3); last = r.randint(5, 8) if n < 6000 else 8
        if k == 0: t, x, first = START, 'al0', 1
        if isinstance(x, str): sit(t, x, range(first, last + 1)); continue
        for i in range(first, last + 3 if n >= 6000 else last + 1):
            sec = 170 + (i * 37 + len(x[1]) * 11) % 160
            put(t, x[0] + (' feat. Vera Lume' if i == 4 and x[0] == 'Ondine' else ''), f'{x[1].split(" (")[0]} {i}', x[1], sec if i % 5 else 0); t += sec
    out.sort(key=lambda p: p[0]); used = set()                                                                       # one play a second: the order is then the same everywhere
    for i, p in enumerate(out):
        t = p[0]
        while t in used: t += 1
        used.add(t)
        if t != p[0]: q = Play((t, *p[1:])); q.sid = p.sid; out[i] = q
    return sorted(out, key=lambda p: p[0])

def count(albums, plays):
    """What Navidrome counted: every play since it was set up. On three albums it knows something else."""
    n, last = {}, {}
    for p in plays:
        if p.sid and p[0] >= SINCE: n[p.sid] = n.get(p.sid, 0) + 1; last[p.sid] = p[0]
    for a in albums:
        for i, s in enumerate(a['songs']):
            c, t = n.get(s['id'], 0), last.get(s['id'], 0)
            if a['id'] == 'al8' and i in (0, 2): c, t = 3 - i, at(2025, 11, 5, 20)                                   # plays that ListenBrainz never got
            if a['id'] == 'al9' and i == 1: c, t = c + 6, at(2026, 4, 1, 20)                                         # more than ListenBrainz has, and later
            s['playCount'] = c; s.pop('played', None)
            if t: s['played'] = iso(t)
        a['playCount'] = sum(s['playCount'] for s in a['songs']); a.pop('played', None)
        if a['playCount']: a['played'] = max(s['played'] for s in a['songs'] if 'played' in s)

def listen(p, user, exported=False):
    """One play in ListenBrainz's words."""
    t, artist, title, release, sec = p; h = hashlib.md5('\0'.join(map(str, p[1:])).encode()).hexdigest(); msid = '-'.join((h[:8], h[8:12], h[12:16], h[16:20], h[20:]))
    info = {'media_player': 'Navidrome', 'submission_client': 'navidrome', 'recording_msid': msid, **({'duration_ms': sec * 1000} if sec else {})}
    x = {'inserted_at': t + 5, 'listened_at': float(t) if exported else t, 'recording_msid': msid, 'track_metadata': {'artist_name': artist, 'track_name': title, 'release_name': release or None, 'additional_info': info}}
    return x if exported else {**x, 'user_name': user}

def the_file(plays, user, rev, partial=False):
    """The file as the program writes it (see the top of build/mare-story.py)."""
    arts, albs, songs, l = {}, {}, {}, []; before = plays[0][0] if plays else 0
    for t, artist, title, release, sec in plays:
        a = arts.setdefault(artist, len(arts)); b = albs.setdefault(release, len(albs)) if release else -1
        l += [t - before, songs.setdefault((a, title, b, sec), len(songs))]; before = t
    return {'v': 1, 'user': user, 'rev': rev, 'at': int(time.time()), 'partial': partial, 'count': len(plays), 'oldest': plays[0][0] if plays else 0, 'newest': before,
            'artists': list(arts), 'albums': list(albs), 'songs': [list(s) for s in songs], 'l': l}


# ================================================================ What the app must say
# Written from section B of the contract, without looking at app/story.js: slow, plain loops over all plays. Where the contract can be read in
# two ways, the answer is EITHER, and the test only tells what the app does.
EITHER = '?'
MARK = re.compile('[\u0300-\u036f]')
@functools.lru_cache(None)
def norm(s):
    """norm() of app/discover.js."""
    s = MARK.sub('', unicodedata.normalize('NFKD', s or '')).lower()
    s = re.sub(r'\s*[(\[].*?(remaster|live|version|edit|mix|mono|stereo|deluxe|feat|ft\.|with|bonus|demo|acoustic|instrumental).*?[)\]]', '', s)
    s = re.sub(r'\s+-\s+.*(remaster|version|live|edit|mix|mono|stereo).*$', '', s)
    s = re.sub(r'\s+(feat\.?|ft\.?|featuring)\s+.*$', '', s).replace('&', ' and ')
    s = re.sub(' +', ' ', ''.join(c if unicodedata.category(c)[0] in 'LN' else ' ' for c in s))
    return re.sub('^the ', '', s).strip()
SPLIT = re.compile(r'\s*(?:,|&|•|(?a:\bx\b)|/|;|(?a:\bfeaturing\b)|(?a:\bfeat\b)\.?|(?a:\bft\b)\.?|(?a:\bwith\b)|(?a:\band\b))\s*', re.I)
@functools.lru_cache(None)
def each_artist(s): return [x for x in map(norm, SPLIT.split(s or '')) if x]
def plain(s): return norm(s) or s                                           # the text itself when nothing is left of it
def whole(s): return ' '.join(MARK.sub('', unicodedata.normalize('NFKD', s)).lower().replace('&', 'and').split())      # a name as it stands: "A feat. B" isn't "A"

EDITION = re.compile(r"remaster(ed)?\b|deluxe|expanded|anniversary|reissue|\b(special|collector['’]?s|bonus|complete) edition|hi-?res|24-?bit|\bmono\b|\bstereo\b|edição|edición|remasterizad[oa]|anivers[aá]rio|reedição|reedición", re.I)
OTHER = re.compile(r"\blive\b|acoustic|unplugged|\bdemos?\b|re-?recorded|\bsessions?\b|remix|ao vivo|en vivo|en directo|acústico|regravad|versão|versión|taylor['’]s version", re.I)
def ending(s):
    """(the name without ONE bracket or " - ..." at its end, that ending), or (the name, '')."""
    m = re.match(r'^(.*\S)\s*([(\[][^()\[\]]*[)\]])\s*$', s) or re.match(r'^(.*\S)\s+(-\s+.*)$', s)
    return (m[1], m[2]) if m else (s, '')
def bare(s):
    rest, end = ending(s)
    return rest if end and EDITION.search(end) and not OTHER.search(end) else s
def other(s): return bool(OTHER.search(' '.join(re.findall(r'[(\[][^)\]]*[)\]]|\s-\s.*$', s))))      # norm() drops "(Live)"; a live album is another album all the same

class Oracle:
    def __init__(s, albums, artists, plays, tz, now, partial=False):
        s.albums, s.partial, s.now, s.zone = albums, partial, now, ZoneInfo(tz); s.memo = {}
        s.artists = {norm(name): (i, name) for i, name in artists}; s.names = {whole(name) for i, name in artists}
        s.plays = []; kept = {}                                             # doubles: the same song again sooner than half its length after the last one that counted
        for p in plays:
            k = (p[1], p[2])
            if k in kept and p[0] - kept[k] < (p[4] / 2 if p[4] else 30): continue
            kept[k] = p[0]; s.plays.append(p)
        s.stretches = []; run = []
        for p in s.plays + [None]:
            if run and (p is None or p[0] - run[-1] >= 60 * DAY):
                if len(run) >= 50: s.stretches.append((run[0], run[-1]))
                run = []
            if p: run.append(p[0])
        months = [min(x['created'] for x in a['songs'])[:7] for a in albums]
        first = min(months); rest = [months.count(m) for m in set(months) if m != first]
        s.scan = first if rest and months.count(first) >= .4 * len(months) and months.count(first) >= 3 * max(rest) else None
        s.where = {}                                                        # (artists, title) -> the albums of the library that have this song
        for a in albums:
            for x in a['songs']: s.where.setdefault(plain(x['title']), []).append((set(each_artist(x['artist'])), a['id']))

    def day(s, t): return dt.datetime.fromtimestamp(t, s.zone)
    def ym(s, t): d = s.day(t); return d.year, d.month
    def stretch(s, t): return next(((a, b) for a, b in s.stretches if a <= t <= b), None)

    def fits(s, artist, album):
        A, B = each_artist(artist), each_artist(album['artist'])
        return album['artist'].lower().startswith('various') or bool(A and B and (A[0] in B or B[0] in A)) or artist == album['artist']
    def candidates(s, name, artist):
        """The library albums this release may be. One: that is it."""
        k = (name, artist)
        if k not in s.memo:
            mine = [a for a in s.albums if s.fits(artist, a)]
            hit = [a for a in mine if a['name'] == name]
            hit = hit or [a for a in mine if a.get('version') and a['name'] == f"{name} ({a['version']})"]
            if not hit:
                want = plain(bare(name)), other(name)
                hit = [a for a in mine if a['name'] == bare(name)] or [a for a in mine if (plain(bare(a['name'])), other(a['name'])) == want]
            s.memo[k] = [a['id'] for a in hit]
        return s.memo[k] if name else []
    def release(s, name, artist): c = s.candidates(name, artist); return c[0] if len(c) == 1 else None

    def same_song(s, p, a):
        """The numbers of this album's songs that this may be (two when a title is on it twice). The exact title goes first."""
        who = set(each_artist(p[1])); mine = [(i, x) for i, x in enumerate(a['songs']) if who & set(each_artist(x['artist']))]
        for test in (lambda t: t == p[2], lambda t: plain(t) == plain(p[2]), lambda t: ending(t)[1] and plain(ending(t)[0]) == plain(p[2])):
            hit = [i for i, x in mine if test(x['title'])]
            if hit: return hit
        return []

    def facts(s, own, rest, half, sure, last):
        """What album and artist pages have in common. own = the plays, rest = plays of the same songs from elsewhere."""
        t = [p[0] for p in own]; per = {}
        for x in t: per[s.ym(x)] = per.get(s.ym(x), 0) + 1
        top = sorted(per.items(), key=lambda x: -x[1]); most = None
        if len(top) > 1:
            if top[0][1] - top[1][1] >= half: most = dict(y=top[0][0][0], m=top[0][0][1], n=top[0][1])
        run = t[-1]; back = 0                                               # the latest run: from its first play, back to the last pause of two years
        for i in range(len(t) - 1, 0, -1):
            a, b = s.day(t[i - 1]), s.day(t[i])
            full = b.year - a.year - ((b.month, b.day, b.time()) < (a.month, a.day, a.time()))
            if full >= 2:
                hole = not any(x <= t[i - 1] and t[i] <= y for x, y in s.stretches)
                if s.now - t[i] <= 60 * DAY and not hole and not any(t[i - 1] < p[0] < t[i] for p in rest): back = full
                break
        years = {}
        for x in t: years[s.day(x).year] = years.get(s.day(x).year, 0) + 1
        row = None
        if len(years) >= 3:
            start = s.day(s.stretches[0][0]).year; heard = {y for a, b in s.stretches for y in range(s.day(a).year, s.day(b).year + 1)}
            row = {'from': start, 'n': [years.get(y, 0) if y in heard else None for y in range(start, s.day(s.now).year + 1)]}
        return dict(first=dict(at=t[0], sure=sure and not s.partial), most=most, last=max(t[-1], last), back=back, years=row)

    def album(s, a):
        own, rest, mixed = [], [], False; per = [0] * len(a['songs']); nd = [x.get('playCount') or 0 for x in a['songs']]
        for p in s.plays:
            hit = s.same_song(p, a)
            if not hit: continue
            i = max(hit, key=lambda i: nd[i] - per[i])                      # a title twice on the album: a play goes where Navidrome counted one, or it would count twice
            may = s.candidates(p[3], p[1])
            if not p[3]:                                                    # no release: when the song is on one album of the library only
                who = set(each_artist(p[1])); may = {x for w, x in s.where.get(plain(a['songs'][i]['title']), []) if w & who}
            if a['id'] in may and len(may) > 1 and p[3]: mixed = True       # it may be another edition: then neither tells
            if a['id'] in may and len(may) == 1: own.append(p); per[i] += 1
            else: rest.append(p)
        if mixed: return None
        when = [_time(x['played']) for x in a['songs'] + [a] if x.get('played')]
        if not own:
            if any(nd) or a.get('playCount') or rest: return None
            return dict(total=0, only=dict(kind='never'))
        plays = {x['id']: max(per[i], nd[i]) for i, x in enumerate(a['songs'])}
        first = own[0][0]; begin = s.stretch(first); new = False
        if begin:
            d, y = a.get('releaseDate') or {}, a.get('year') or 0
            out = at(d['year'], d.get('month') or 1, d.get('day') or 1) if d.get('year') and d.get('month') else at(y, 1, 1) if y else 0
            added = min(x['created'] for x in a['songs'])
            new = out > begin[0] or added[:7] != s.scan and begin[0] < _time(added) <= first                          # (played before it was added: it was here before, under another date)
        sure = new and not any(p[0] < first for p in rest) and not any(n > per[i] for i, n in enumerate(nd)) and sum(nd) <= len(own) and not (when and min(when) < first)
        half = max(3, len(a['songs']) / 2)
        o = s.facts(own, rest, half, sure, max(when, default=0)); total = sum(plays.values()); o.update(total=total, plays=plays, only=None)
        months = {s.ym(p[0]) for p in own}
        if total == 1: o['only'] = dict(kind='one', at=first)
        elif len(months) == 1 and total == len(own) and all(s.ym(t) in months for t in when): y, m = months.pop(); o['only'] = dict(kind='month', y=y, m=m, n=total)
        return o

    def credit(s, artist):
        """Who is in a credit: the whole when that is an artist of the library, else each part."""
        return [norm(artist)] if whole(artist) in s.names else each_artist(artist)
    def artist(s, i, name):
        own = [p for p in s.plays if norm(name) in s.credit(p[1])]
        if not own: return dict(total=0, only=dict(kind='never'))
        theirs = [len(a['songs']) for a in s.albums if a['artistId'] == i]; half = max(3, (sum(theirs) / len(theirs) if theirs else 10) / 2)      # half an album of theirs
        begin = s.stretch(own[0][0]); o = s.facts(own, [], half, bool(begin) and own[0][0] - begin[0] >= 60 * DAY, max((_time(a['played']) for a in s.albums if a['artistId'] == i and a.get('played')), default=0)); per = {}
        for p in own:
            a = s.release(p[3], p[1])
            if a: per[a] = per.get(a, 0) + 1
        top = sorted(per.items(), key=lambda x: -x[1])
        o.update(total=len(own), topAlbum=None if not top else EITHER if len(top) > 1 and top[0][1] == top[1][1] else dict(id=top[0][0], n=top[0][1]), only=None)
        months = {s.ym(p[0]) for p in own}
        if len(own) == 1: o['only'] = dict(kind='one', at=own[0][0])
        elif len(months) == 1: y, m = months.pop(); o['only'] = dict(kind='month', y=y, m=m, n=len(own))
        return o

    def months(s):
        """Every month since the first play: its plays, albums, songs and artists heard for the first time."""
        out, heard = {}, set()
        for p in s.plays:
            m = out.setdefault('%d/%d' % s.ym(p[0]), dict(total=0, library={}, elsewhere={}, songs={}, first=[]))
            m['total'] += 1; who = s.credit(p[1])
            if p[3]:
                a = s.release(p[3], p[1])
                if a: m['library'][a] = m['library'].get(a, 0) + 1
                else: k = plain(p[3]) + (' *' if other(p[3]) else ''); m['elsewhere'][k] = m['elsewhere'].get(k, 0) + 1
            k = f'{who[0] if who else p[1]}|{p[2]}'; m['songs'][k] = m['songs'].get(k, 0) + 1
            begin = s.stretch(p[0])
            if not heard & set(who) and not s.partial and begin and p[0] - begin[0] >= 60 * DAY:
                m['first'] += [[s.artists[w][0], p[0]] for w in who if w in s.artists]
            heard.update(who)
        return out

    def all(s):
        months = s.months(); years = {}
        for k, m in months.items(): y, n = map(int, k.split('/')); years.setdefault(str(y), [0] * 12)[n - 1] = m['total']
        return dict(count=len(s.plays), stretches=s.stretches, albums={a['id']: s.album(a) for a in s.albums}, artists={i: s.artist(i, n) for i, n in s.artists.values() if n != 'Various Artists'}, months=months, years=years)

_time = lambda text: int(dt.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp())


# ================================================================ The answers
class Story:
    """What /story/* and ListenBrainz's side say. One lock around everything: the mock answers several calls at once."""
    def __init__(s, albums, artists, port):
        s.lib = albums, artists; s.port = port; s.opt = {}; s.lock = threading.RLock(); s.real = None; s.lb = []; s.exports = []; s.deleted = []; s.number = 40; s.calls = []; s.stop()
    def stop(s):
        s.state, s.user, s.note, s.need, s.rev, s.plays, s.partial, s.t0, s.blob = 'off', '', '', '', '', [], False, 0, None

    def on(s, opt):
        s.end(); s.stop(); s.opt = opt; s.exports, s.deleted, s.calls, s.number = [], [], [], 40
        s.now = int(time.time()); s.lb = history(s.lib[0], int(opt.get('n') or 3000), s.now, bool(opt.get('stray'))); count(s.lib[0], s.lb)
        s.others = {'modren13': [p for p in s.lb if p[0] > at(2026, 6, 1)]}                                          # another name ListenBrainz knows
        if opt.get('real'): return s.run()
        want = opt.get('state') or 'ok'
        if want != 'off': s.user, s.state, s.note = 'modren12', want, opt.get('note') or ('ListenBrainz isn\'t answering. Maré tries again within the hour.' if want == 'failed' else '')
        if want == 'ok': s.take(bool(opt.get('partial')))
        if want == 'waiting': s.need = 'export'
    def of(s, user): return s.lb if user.lower() == 'modren12' else s.others.get(user.lower())
    def take(s, partial=False):
        """The program has read everything (or only the newest plays)."""
        have = s.of(s.user); s.plays = have[int(len(have) * .4):] if partial else list(have); s.partial = partial; s.rev = '%x' % time.time_ns(); s.blob = None
        s.state, s.need, s.at = 'ok', 'export' if partial and s.opt.get('need') != '0' else '', int(time.time())
    def add(s, t, sid):
        x = next(x for a in s.lib[0] for x in a['songs'] if x['id'] == sid); a = next(a for a in s.lib[0] if a['id'] == x['albumId'])
        p = Play((int(t), x['artist'], x['title'], x['album'], x['duration'])); p.sid = sid
        with s.lock: bisect.insort(s.lb, p); x['playCount'] = x.get('playCount', 0) + 1; x['played'] = a['played'] = iso(t); a['playCount'] = a.get('playCount', 0) + 1

    # ---- the program: imitated
    def view(s):
        n = len(s.of(s.user) or []) if s.user else 0; done = n
        if s.state == 'reading':
            done = min(n, 1000 * int((time.time() - s.t0) / float(s.opt.get('speed') or 3) * n / 1000)) if s.t0 else min(3000, n // 2)
            if s.t0 and time.time() - s.t0 >= float(s.opt.get('speed') or 3): s.take()
        if s.state == 'waiting': done = 0
        f = s.plays if s.state == 'ok' else []
        return {'state': s.state, 'program': '1.11.1', 'user': s.user, 'done': len(f) if s.state == 'ok' else 0 if s.state == 'off' else done, 'count': len(f) if s.state == 'ok' else n if s.state != 'failed' else 0, 'oldest': f[0][0] if f else 0, 'newest': f[-1][0] if f else 0,
                'rev': s.rev if f else '', 'at': s.at if f else 0, 'partial': s.partial, 'need': s.need, 'note': s.note}
    def begin(s, user, export, token):
        have = s.of(user); taken = None; s.note = ''
        if have is None: s.user, s.state, s.note = user, 'failed', f'ListenBrainz doesn\'t know the user "{user}". Maré tries again tomorrow.'; return s.view()
        new = user.lower() != s.user.lower(); s.user = s.user if not new else user
        if export: taken = s.state == 'waiting' or s.need == 'export'
        if taken: s.deleted.append(export); s.exports = [x for x in s.exports if x['export_id'] != export]
        if taken or (new or s.state == 'failed') and len(have) <= 10000: s.state, s.need, s.t0 = 'reading', '', time.time()
        elif new or s.state == 'failed': s.state, s.need = 'waiting', 'export'
        return {**s.view(), **({'taken': taken} if export else {})}
    def answer(s, h, method, path, body):
        """(code, what) for one question to the program."""
        o = s.opt
        if o.get('busy'): return int(o['busy']), {'error': {'401': 'signin', '429': 'wait', '503': 'navidrome'}.get(o['busy'], 'storage')}
        if path == '/story/health': return 200, {'program': '1.11.1', 'python': '3.11.2', 'store': True, 'navidrome': True, 'listenbrainz': True, 'age': 5, 'authorization': bool(h.get('Authorization')), 'enabled': True}
        kind, _, text = (h.get('Authorization') or '').partition(' '); q = dict(parse_qsl(text)) if kind == 'Subsonic' else {}
        if USERS.get(q.get('u')) is None or q.get('t') != md5(USERS[q['u']] + q.get('s', '')): return 401, {'error': 'signin'}
        admin = q['u'] == 'demo' and bool(o.get('admin'))
        if (o.get('owner') == 'other' or q['u'] != 'demo' and s.state != 'off') and not (path == '/story/stop' and admin): return 403, {'error': 'other-user', 'admin': admin}
        with s.lock:
            if method == 'GET' and path == '/story/state': return 200, s.view()
            if method == 'GET' and path == '/story/plays':
                if not s.plays or s.state != 'ok': return 404, {'error': 'none'}
                s.blob = s.blob or gzip.compress(json.dumps(the_file(s.plays, s.user, s.rev, s.partial), ensure_ascii=False, separators=(',', ':')).encode(), 6)
                return 200, s.blob
            if method == 'POST' and path == '/story/start':
                b = json.loads(body or b'{}')
                if not b.get('user') or bool(b.get('export')) != bool(b.get('token')): return 400, {'error': 'request'}
                return 200, s.begin(b['user'], b.get('export'), b.get('token'))
            if method == 'POST' and path == '/story/stop': o.pop('owner', None); s.stop(); return 200, s.view()
        return 404, {'error': 'unknown'}

    # ---- the program: the real one, in a folder of its own
    def run(s):
        if not s.real:
            root = tempfile.mkdtemp(prefix='mare-story-e2e-'); os.makedirs(root + '/etc'); os.makedirs(root + '/var/lib/mare')
            with open(root + '/etc/mare.conf', 'w') as f: f.write(f"NAVIDROME=http://127.0.0.1:{s.port}\nMARE_VERSION=1.12.0\n")
            s.real = dict(root=root, port=s.port + 20000, log=root + '/journal')
        env = {**os.environ, 'MARE_ROOT': s.real['root'], 'MARE_LB': f'http://127.0.0.1:{s.port}/lb', 'MARE_STORY_PORT': str(s.real['port']), 'MARE_STORY_FAST': s.opt.get('fast') or '60'}
        with open(s.real['log'], 'ab') as out: s.real['p'] = subprocess.Popen([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build', 'mare-story.py')], env=env, stdout=out, stderr=out)
    def kill(s):
        if s.real and s.real['p'].poll() is None: s.real['p'].kill(); s.real['p'].wait()
    def end(s):
        s.kill()
        if s.real: shutil.rmtree(s.real['root'], ignore_errors=True)
        s.real = None
    def passed_on(s, h, method, path, body):
        """What Caddy does: (code, headers, body), 502 when nobody is there."""
        keep = {k: h[k] for k in ('Authorization', 'Accept-Encoding', 'Content-Type') if h.get(k)}
        q = urllib.request.Request(f"http://127.0.0.1:{s.real['port']}{path}", method=method, headers=keep, data=body if method == 'POST' else None)
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=30) as r: return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e: return e.code, e.headers, e.read()
        except OSError: return 502, {}, b''

    # ---- ListenBrainz
    def listenbrainz(s, method, p, q, auth):
        """(code, what) or None: not this file's business."""
        m = re.fullmatch('user/([^/]+)/(listens|listen-count)', p)
        if m:
            user = unquote(m[1]); L = s.of(user)
            if L is None: return 404, {'code': 404, 'error': f'Cannot find user: {user}'}
            if m[2] == 'listen-count': return 200, {'payload': {'count': len(L)}}
            when = [x[0] for x in L]; n = min(1000, int(q.get('count') or 25)); lo = bisect.bisect_right(when, int(q['min_ts'])) if q.get('min_ts') else 0; hi = bisect.bisect_left(when, int(q['max_ts'])) if q.get('max_ts') else len(L)
            if q.get('min_ts') and hi - lo > n: hi = lo + n                                                          # (with both bounds: the ones nearest to min_ts)
            page = L[max(lo, hi - n):hi][::-1]
            return 200, {'payload': {'count': len(page), 'user_id': user, 'latest_listen_ts': when[-1], 'oldest_listen_ts': when[0], 'listens': [listen(x, user) for x in page]}}
        if p == 'validate-token' and auth == 'Token ' + TOKEN: return 200, {'code': 200, 'valid': True, 'user_name': 'modren12', 'message': 'Token valid.'}
        m = re.fullmatch('stats/user/([^/]+)/listening-activity', p)
        if m and q.get('range') == 'all_time':
            ys = {}
            for x in s.of(unquote(m[1])) or []: y = dt.datetime.fromtimestamp(x[0], UTC).year; ys[y] = ys.get(y, 0) + 1
            return 200, {'payload': {'range': 'all_time', 'listening_activity': [{'time_range': str(y), 'listen_count': c, 'from_ts': 0, 'to_ts': 0} for y, c in sorted(ys.items())]}}
        m = re.fullmatch(r'export/(list|\d+)?(?:/(download|delete))?', p)
        if not m: return None
        if auth not in ('Token good', 'Token ' + TOKEN): return 401, {'code': 401, 'error': 'You need to provide an Authorization header.'}
        ready = float(s.opt.get('ready') or 4)
        for x in s.exports:
            if x['status'] in ('waiting', 'in_progress') and not x.get('_held'):
                gone = time.time() - x['_t']
                if gone > ready / 2: x.update(status='in_progress', progress='Exporting listens')
                if gone > ready: s.finish(x)
        shown = lambda x: {k: v for k, v in x.items() if k[0] != '_'}
        if m[1] == 'list': return 200, [shown(x) for x in sorted(s.exports, key=lambda x: -x['_t'])]
        if m[1] is None and method == 'POST':
            if any(x['status'] in ('waiting', 'in_progress') for x in s.exports): return 400, {'code': 400, 'error': 'Data export already requested.'}
            return 200, shown(s.new_export())
        x = next((x for x in s.exports if m[1] and x['export_id'] == int(m[1])), None)
        if x and m[2] == 'delete' and method == 'POST': s.exports.remove(x); s.deleted.append(x['export_id']); return 200, {'success': True}
        if x and m[2] == 'download' and x['status'] == 'completed': return 200, x['_zip']()
        if x and not m[2]: return 200, shown(x)
        return 404, {'code': 404, 'error': 'Export not found'}
    def new_export(s, ago=0, **more):
        s.number += 1; t = time.time() - ago
        x = {'export_id': s.number, 'type': 'export_all_user_data', 'available_until': None, 'created': dt.datetime.fromtimestamp(t, UTC).isoformat(), 'progress': 'Your data export will start soon.', 'status': 'waiting', 'filename': None, 'start_time': None, 'end_time': None, '_t': t, **more}
        s.exports.append(x); return x
    def finish(s, x):
        have = [p for p in s.lb if p[0] < x['_t'] and p[0] >= (x['start_time'] or 0)]
        x.update(status='completed', progress='Export completed', filename='export.zip', available_until=dt.datetime.fromtimestamp(x['_t'] + 30 * DAY, UTC).isoformat(), _zip=lambda: archive(have))
    def do_export(s, what):
        if what == 'clear': s.exports = []
        elif what in ('old', 'period', 'fresh'): s.finish(s.new_export(30 * 3600 if what == 'old' else 600, **({'start_time': at(2025, 1, 1)} if what == 'period' else {})))
        elif what == 'hold': s.new_export(60, _held=True)
        else:
            for x in s.exports:
                if x['status'] in ('waiting', 'in_progress'): s.finish(x) if what == 'completed' else x.update(status='failed', progress='Export failed')

def archive(plays):
    b, months = io.BytesIO(), {}
    for p in plays: d = dt.datetime.fromtimestamp(p[0], UTC); months.setdefault((d.year, d.month), []).append(json.dumps(listen(p, '', True), ensure_ascii=False))
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr('user.json', json.dumps({'user_id': 7, 'username': 'modren12'}) + '\n')
        for (y, m), lines in months.items(): z.writestr(f'listens/{y}/{m}.jsonl', '\n'.join(lines) + '\n')
    return b.getvalue()

USERS = {'demo': 'secret', 'eva': 'other'}
TOKEN = '6f1c0de5-7e57-4b1d-9999-aaaabbbbcccc'                             # of modren12 at ListenBrainz, like "good" everywhere else in the mock
md5 = lambda s: hashlib.md5(s.encode()).hexdigest()

def install(H, albums, songs, artists, by_id, state, log, port):
    """Puts all of this around the mock's request handler. Nothing changes until /__story?1."""
    st = Story(albums, artists, port); usual = albums[:], songs[:], artists[:], dict(by_id)
    get, post, lb = H.do_GET, H.do_POST, H.lb

    def switch(on, opt):
        st.end(); albums[:], songs[:], artists[:] = usual[0], usual[1], usual[2]; by_id.clear(); by_id.update(usual[3]); state['story'] = on
        if not on: return
        a, n = dress(copy.deepcopy(usual[0]), more_albums(usual[0]), usual[2]); albums[:] = a; artists[:] = n; songs[:] = [s for x in a for s in x['songs']]; by_id.update({s['id']: s for s in songs}); st.on(opt)
    def raw(s, code, b, kind='application/json', **head):
        s.send_response(code)
        for k, v in {'Content-Type': kind, 'Content-Length': len(b), 'Cache-Control': 'no-store', **{k.replace('_', '-'): v for k, v in head.items()}}.items(): s.send_header(k, str(v))
        s.end_headers(); s.wfile.write(b)
    def service(s, method, path, body=b''):
        none = st.opt.get('none')
        st.calls.append(dict(t=time.time(), method=method, path=s.path, auth=bool(s.headers.get('Authorization')), body=body.decode()))
        if none or not state.get('story'):
            log.append(f'STORY {method} {path} none')
            if none == '502': return raw(s, 502, b'', 'text/plain')
            if none == 'html': return raw(s, 200, open(os.path.join(sys.argv[1], 'index.html'), 'rb').read(), 'text/html; charset=utf-8')
            s.send_response(404); s.end_headers(); return
        if st.real:
            code, head, b = st.passed_on(s.headers, method, s.path, body); log.append(f'STORY {method} {path} {code}')
            return raw(s, code, b, head.get('Content-Type') or 'text/plain', **({'Content_Encoding': head['Content-Encoding']} if head.get('Content-Encoding') else {}))
        code, what = st.answer(s.headers, method, path, body); log.append(f'STORY {method} {path} {code}')
        if isinstance(what, bytes):
            if 'gzip' in s.headers.get('Accept-Encoding', ''): return raw(s, code, what, Content_Encoding='gzip')
            what = json.loads(gzip.decompress(what))
        raw(s, code, json.dumps(what).encode())

    def do_GET(s):
        u = urlparse(s.path); q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        if u.path == '/__story':
            with st.lock: switch(u.query.split('&')[0] == '1', {k.lower(): v for k, v in q.items()})
            return s.send_json({'story': state['story'], 'plays': len(st.lb), 'state': st.state})
        if u.path.startswith('/__story/'):
            what = u.path[9:]
            if what == 'expect': return s.send_json(Oracle(albums, artists, st.plays if not st.real and not q.get('lb') else st.lb, q.get('tz') or 'UTC', int(q.get('now') or time.time()), st.partial).all())
            with st.lock:
                if what == 'add': st.add(q.get('at') or time.time(), q['id'])
                if what == 'read': st.take(st.partial)
                if what == 'export': st.do_export(u.query)
                if what == 'kill': st.kill()
                if what == 'again': st.run()
            return s.send_json(dict(plays=len(st.lb), held=len(st.plays), state=st.state, rev=st.rev, deleted=st.deleted, exports=[{k: v for k, v in x.items() if k[0] != '_'} for x in st.exports], calls=st.calls, real=st.real and {k: st.real[k] for k in ('root', 'log', 'port')}))
        if u.path.startswith('/story/') or u.path == '/story': return service(s, 'GET', u.path)
        if state.get('story') and u.path.startswith('/rest/'):
            m = u.path[6:].replace('.view', '')
            if q.get('u') == 'eva' and q.get('t') == md5(USERS['eva'] + q.get('s', '')):                             # the second user sees the same library
                q.update(u='demo', t=md5('secret' + q['s'])); pairs = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k not in 'ut'] + [('u', 'demo'), ('t', q['t'])]; s.path = u.path + '?' + urlencode(pairs)
            if not any(state.get(k) for k in ('down', 'gate', 'lock', 'hangapi')) and q.get('u') == 'demo' and q.get('t') == md5('secret' + q.get('s', '')):
                if m == 'scrobble' and q.get('submission') != 'false' and q.get('id') in by_id: st.add(int(q.get('time') or time.time() * 1000) // 1000, q['id'])
                if m == 'getUser': return s.send_json({'subsonic-response': {'status': 'ok', 'version': '1.16.1', 'user': {'username': q.get('username'), 'adminRole': q.get('username') == 'demo'}}})
        return get(s)
    def do_POST(s):
        u = urlparse(s.path)
        if not (u.path.startswith('/story/') or state.get('story') and u.path.startswith(('/rest/', '/lb/1/export/'))): return post(s)
        body = s.rfile.read(int(s.headers.get('Content-Length') or 0))
        if u.path.startswith('/story/'): return service(s, 'POST', u.path, body)
        if u.path.startswith('/rest/'): s.path = u.path + '?' + body.decode(); return do_GET(s)                       # how the program asks Navidrome
        return story_lb(s, u, 'POST')
    def story_lb(s, u, method='GET'):
        r = st.listenbrainz(method, u.path[6:], {k: v[0] for k, v in parse_qs(u.query).items()}, s.headers.get('Authorization', '')) if state.get('story') else None
        if r is None: return lb(s, u)
        log.append(f'LB {method} {u.path[6:]}' if 'export' in u.path else 'LB ' + u.path[6:])
        code, what = r
        if isinstance(what, bytes): return raw(s, code, what, 'application/zip')
        b = json.dumps(what).encode()
        if 'gzip' in s.headers.get('Accept-Encoding', ''): return raw(s, code, gzip.compress(b, 1), Content_Encoding='gzip')
        raw(s, code, b)
    H.do_GET, H.do_POST, H.lb = do_GET, do_POST, story_lb
    import atexit; atexit.register(st.end)
