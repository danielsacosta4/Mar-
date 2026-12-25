"""1.11 (test_round20): a library with credits, labels, genres and years, the way Navidrome reports them.
Switched on in mock_server.py by GET /__names?1 (/__names?0 = the plain mock again). The 12 albums al0..al11 stay; about 320
invented ones join them. Copied from what the real Navidrome 0.64 answered to tagged FLACs:
 - contributors on every song, the ROLES in another order on every answer, people inside a role in the file's order;
   the song's artist and album artist are not in there, they are in artists[] / albumArtists[]
 - search3 finds people by their credits. Words in quotes must stand next to each other, words without quotes match as
   beginnings. Letters like ø or ł become plain in the question but not in the credits, so "Jørgen" finds nobody who is
   only a credit; Japanese names are found as singers only (their letters anywhere in title, album or artist, never in credits)
 - when several words are asked for and all are one or two letters long ("N W A"), the same poor search is used
 - getArtist knows only albums of which the person is the album artist: albumCount 0 and no list for everybody else
 - byYear and the songs have the year of the release, while the album shows the original year (Sete Ondas: 1994, found under 2019)
Who is who (ids):
  p-rosa  Rosa Teles: 4 albums of her own; produced n5, wrote and sings on n6 (2 songs), sings on the compilation n7
  p-vilar Tomás Vilar: never an artist. Producer, composer on 5 albums (n5 n1 n6 n9 n10). Song so_n11_1 is only CALLED
          "Tomás Vilar", and its producer is Tomás Vilarinho
  p-ivo   Ivo Campos: guitar on 34 albums, one song each; Navidrome has a picture of him
  p-nadir Nadir Faro: engineer on all 600 songs of the 300 Ambient albums (d1..d300) and on n12: 604 songs, 301 albums
  p-lange Jørgen Lange: producer of n14 and n15 (findable as "Lange"); p-aero Børge Ærø: composer there, no findable word
  p-ryu   坂本龍一: album artist of n16, composer on n14 and n15
  p-solo  Vera Só: drums on two songs of ONE album; p-pia Pia Ærø Lund: producer of n17 and n18, findable as "Pia" "Lund" only
  p-nwa   N.W.A: producer of n21 and n22, whose titles hold none of these letters together
  ar1     Lua Azul (an artist of the plain mock) wrote one song of n8"""
import copy, random, re, threading, unicodedata

PEOPLE = {'rosa': 'Rosa Teles', 'vilar': 'Tomás Vilar', 'vilarinho': 'Tomás Vilarinho', 'ivo': 'Ivo Campos', 'nadir': 'Nadir Faro', 'lange': 'Jørgen Lange',
          'aero': 'Børge Ærø', 'ryu': '坂本龍一', 'solo': 'Vera Só', 'duarte': 'Duarte Reis', 'viz': 'Os Vizinhos', 'vid': 'Os Vidreiros', 'orq': 'Orquestra do Cais',
          'verde': 'Linha Verde', 'bjerg': 'Søren Bjerg', 'va': 'Various Artists', 'unk': '[Unknown Artist]', 'ana': 'Ana Couto', 'maestro': 'Helena Brás', 'pia': 'Pia Ærø Lund', 'nwa': 'N.W.A', 'bica': 'Bica Aberta', 'ar1': 'Lua Azul',
          'long': 'Coro dos Antigos Alunos do Conservatório da Cidade Velha e Amigos do Bairro'}
PEOPLE.update({f'c{i}': n for i, n in enumerate(['Alda Pires', 'Bento Rua', 'Clara Nunes', 'Davi Torga', 'Elsa Prado', 'Filipe Mar', 'Gil Serra', 'Hugo Vale', 'Inês Lobo', 'Júlio Faia'], 1)})
PEOPLE.update({f'v{i}': n for i, n in enumerate(['Vasco Um', 'Vasco Dois', 'Vasco Três', 'Vasco Quatro', 'Vasco Cinco'], 1)})
PEOPLE.update({f'e{i}': f'Estúdio {i}' for i in range(1, 11)})
PICTURE = {'rosa': 'ar-21', 'ivo': 'ar-22', 'duarte': 'ar-23'}
who = lambda k: {'id': k if k == 'ar1' else 'p-' + k, 'name': PEOPLE[k]}

# id, name, artist, year, genres, labels, songs, {role or 'performer:instrument': [(person, songs; 0 = all)]}, more
CAIS = 'Discos do Cais'
ALBUMS = [
    ('n1', 'Casa de Vidro', 'rosa', 2021, ['Fado'], [CAIS], 8, {'producer': [('vilar', 0)], 'composer': [('rosa', (1, 2, 3, 4, 5)), ('vilar', (6, 7))]}, {}),
    ('n2', 'Noites Frias', 'rosa', 2018, ['Fado'], [CAIS], 14, {'producer': [('rosa', 0)]}, {}),
    ('n3', 'Rua do Sol', 'rosa', 2012, ['Fado'], [CAIS], 3, {}, {'type': 'EP', 'displayComposer': 'Lennon, McCartney'}),
    ('n4', 'Sete Ondas (2019 Remaster)', 'rosa', 1994, ['Fado'], ['Columbia/Legacy'], 7, {'composer': [('rosa', 0)]},
     {'by': 2019, 'version': '2019 Remaster', 'released': (2019, 10, 11), 'first': (1994, 3, 21)}),
    ('n5', 'Linha do Sul', 'duarte', 2022, ['Folk'], [CAIS], 8, {'producer': [('rosa', 0), ('vilar', 0)], 'composer': [('vilar', (1, 2, 3))]}, {}),
    ('n6', 'Quarto Andar', 'viz', 2016, ['Rock'], [CAIS], 8, {'producer': [('vilar', 0)], 'composer': [('rosa', (1, 2)), ('ana', (3,))], 'performer:vocals': [('rosa', (2,))], 'performer:drums': [('solo', (4, 5))]}, {}),
    ('n7', 'Festa no Cais', 'va', 2008, ['Pop'], ['Mirante'], 4, {}, {'comp': True, 'singers': {1: ['duarte'], 2: ['viz'], 3: ['rosa'], 4: ['verde']}}),
    ('n8', 'Vozes', 'duarte', 2005, ['Folk'], ['Mirante'], 6, {'composer': [('ar1', (2,))], 'performer:piano': [('ana', 0)]}, {}),
    ('n9', 'Pedra e Sal', 'duarte', 2010, ['Folk'], ['n/a'], 8, {'producer': [('vilar', (1, 2, 3, 4)), ('unk', (5, 6))], 'performer:choir': [('long', (1,))]}, {}),
    ('n10', 'Primeira Noite', 'viz', 1994, ['Rock', 'Cabaret'], ['Edições Únicas'], 8, {'composer': [('vilar', 0)], 'producer': [('unk', 0)], 'performer:choir': [('long', (1,))]}, {'released': (1994, 5, 2)}),
    ('n11', 'Zona', 'verde', 2001, ['Electronic'], ['n/a'], 5, {'producer': [('vilarinho', 0)]}, {'titles': {1: 'Tomás Vilar', 2: 'Jorgen Lange'}}),
    ('n12', 'Cinco Andamentos', 'orq', 1999, ['Classical'], [CAIS], 4,
     {'composer': [(f'c{i}', 0) for i in range(1, 11)], 'lyricist': [('ana', 0)], 'conductor': [('maestro', 0)], 'arranger': [('c1', 0)], 'producer': [('vilarinho', 0)], 'engineer': [('nadir', 0)],
      'mixer': [('c2', 0)], 'remixer': [('c3', (4,))], 'djmixer': [('c4', (4,))], 'director': [('maestro', 0)], 'performer:violin': [(f'v{i}', 0) for i in range(1, 6)],
      'performer:piano': [('c5', (1, 2, 3))], 'performer:double bass': [('c7', (1, 2))], 'performer:cello': [('c6', (3, 4))]}, {'released': (2009, 9, 1), 'first': (1999, 5, 14), 'by': 2009}),
    ('n13', 'Cordas', 'orq', 2003, ['Classical'], ['Columbia/Legacy'], 3, {'composer': [('c1', 0), ('c6', 0)], 'conductor': [('maestro', 0)], 'performer:violin': [('v5', 0), ('v1', 0)]}, {}),
    ('n14', 'Nordlys', 'bjerg', 1988, ['Electronic'], ['Columbia'], 4, {'producer': [('lange', 0)], 'composer': [('aero', (1, 2)), ('ryu', (3, 4))]}, {}),
    ('n15', 'Fjorden', 'bjerg', 1992, ['Electronic'], ['Columbia', 'Glasswork'], 4, {'producer': [('lange', (1,))], 'composer': [('ryu', 0), ('aero', (2,))]}, {}),
    ('n16', '音楽図鑑', 'ryu', 1984, ['Electronic'], ['Columbia'], 4, {}, {}),
    ('n17', 'Ritmo', 'verde', 2006, ['R&B/Soul'], ['100% Discos'], 3, {'producer': [('pia', 0)]}, {}),
    ('n18', 'Ritmo Dois', 'verde', 2007, ['R&B/Soul'], ['100% Discos'], 3, {'producer': [('pia', 0)]}, {}),
    ('n19', 'Sem Data', 'va', None, ['Pop'], [], 2, {}, {'comp': True, 'singers': {1: ['viz'], 2: ['verde']}}),
    ('n20', 'Casa de Vidro', 'vid', 2014, ['Rock'], [], 5, {}, {}),      # the title of Rosa's album, by somebody else
    ('n21', 'Compasso', 'bica', 2002, ['Rap'], [], 3, {'producer': [('nwa', 0)]}, {}),
    ('n22', 'Compasso Dois', 'bica', 2004, ['Rap'], [], 3, {'producer': [('nwa', (1, 2))]}, {}),
]
ALBUMS += [(f'd{i}', f'Drift {i:03d}', f'e{(i - 1) % 10 + 1}', 1980 + i % 10, ['Ambient'], [], 2,
            {'engineer': [('nadir', 0)], **({'performer:guitar': [('ivo', (1,))]} if i <= 34 else {})}, {}) for i in range(1, 301)]
ROLES = ['composer', 'lyricist', 'conductor', 'arranger', 'producer', 'engineer', 'mixer', 'remixer', 'djmixer', 'director', 'performer']

W = {}   # albums, songs, artists: made on the first question
_lock = threading.Lock()
_rnd = random.Random()


def build(albums):
    date = lambda d: {'year': d[0], 'month': d[1], 'day': d[2]} if d else {}
    A, S = [], []
    for a in albums:      # the plain mock's albums, with the fields Navidrome sends as well
        a = {k: v for k, v in copy.deepcopy(a).items() if v is not None}
        me = [{'id': a['artistId'], 'name': a['artist']}]
        songs = a.pop('songs')
        a.update(artists=me, displayArtist=a['artist'], genres=[{'name': a['genre']}], recordLabels=a.get('recordLabels') or [], releaseDate=a.get('releaseDate') or {}, originalReleaseDate={}, version='', isCompilation=False)
        for s in songs: s.update(artists=me, albumArtists=me, displayArtist=s['artist'], displayAlbumArtist=s['artist'], genres=[{'name': s['genre']}], contributors=s.get('contributors') or [])
        A.append({**a, '_songs': songs, '_by': a['year']}); S += songs
    for n, (aid, name, by, year, genres, labels, count, credits, more) in enumerate(ALBUMS):
        me = [who(by)]; songs = []
        for t in range(1, count + 1):
            sing = [who(k) for k in more.get('singers', {}).get(t, [by])]
            con = []
            for role in ROLES:
                for k, people in credits.items():
                    r, _, sub = k.partition(':')
                    if r == role: con += [{'role': r, **({'subRole': sub} if sub else {}), 'artist': who(p)} for p, on in people if on == 0 or t in on]
            s = dict(id=f'so_{aid}_{t}', isDir=False, title=more.get('titles', {}).get(t, f"{name.split(' (')[0]} {t}"), album=name, albumId=aid, coverArt=aid, artist=' & '.join(x['name'] for x in sing), artistId=sing[0]['id'],
                     track=t, discNumber=1, duration=150 + t, suffix='flac', bitRate=900, bitDepth=16, samplingRate=44100, size=20000000, genre=genres[0], genres=[{'name': g} for g in genres], created='2025-05-01T10:00:00Z', playCount=(n + t) % 4,
                     artists=sing, albumArtists=me, displayArtist=' & '.join(x['name'] for x in sing), displayAlbumArtist=me[0]['name'], contributors=con)
            if year: s['year'] = more.get('by', year)
            if more.get('displayComposer'): s['displayComposer'] = more['displayComposer']; del s['contributors']
            songs.append(s)
        a = dict(id=aid, name=name, artist=me[0]['name'], artistId=me[0]['id'], artists=me, displayArtist=me[0]['name'], coverArt=aid, songCount=count, duration=sum(s['duration'] for s in songs), created='2025-05-01T10:00:00Z',
                 genre=genres[0], genres=[{'name': g} for g in genres], recordLabels=[{'name': x} for x in labels], releaseDate=date(more.get('released')), originalReleaseDate=date(more.get('first')),
                 releaseTypes=[more.get('type', 'Album')], isCompilation=bool(more.get('comp')), version=more.get('version', ''), playCount=n % 5)
        if year: a['year'] = year
        A.append({**a, '_songs': songs, '_by': more.get('by', year or 0)}); S += songs
    art = {}
    for a in A:
        for x in a['artists']: art.setdefault(x['id'], {'name': x['name'], 'roles': [], 'albums': []})['albums'].append(a)
        for s in a['_songs']:
            for role, x in [(c['role'], c['artist']) for c in s.get('contributors', [])] + [('artist', x) for x in s['artists']] + [('albumartist', x) for x in s['albumArtists']]:
                p = art.setdefault(x['id'], {'name': x['name'], 'roles': [], 'albums': []})
                if role not in p['roles']: p['roles'].append(role)
                if role != 'albumartist' and 'maincredit' not in p['roles'] and role == 'artist': p['roles'].append('maincredit')
    raw = lambda x, keys: ' '.join(str(x.get(k) or '') for k in keys).lower()
    for s in S: s['_raw'] = raw(s, ('title', 'album', 'artist', 'displayAlbumArtist'))
    for a in A: a['_raw'] = raw(a, ('name', 'artist'))
    for s in S:
        s['_text'] = [words(s[k], True) for k in ('title', 'album', 'artist', 'displayAlbumArtist')] + [words(' '.join(c['artist']['name'] for c in s.get('contributors', [])), False)]
    for a in A:
        a['_text'] = [words(a[k], True) for k in ('name', 'artist')] + [words(' '.join(c['artist']['name'] for s in a['_songs'] for c in s.get('contributors', [])), False)]
    W.update(albums=A, songs=S, artists=art, byId={a['id']: a for a in A}, songById={s['id']: s for s in S})


PLAIN = str.maketrans({'Æ': 'AE', 'æ': 'ae', 'Ð': 'D', 'ð': 'd', 'Ø': 'O', 'ø': 'o', 'Þ': 'TH', 'þ': 'th', 'ß': 'ss', 'ẞ': 'SS', 'Ł': 'L', 'ł': 'l', 'Œ': 'OE', 'œ': 'oe'})


def words(text, plain):
    t = ''.join(c for c in unicodedata.normalize('NFKD', text.translate(PLAIN) if plain else text) if not unicodedata.combining(c))
    return re.findall(r'[^\W_]+', t.lower())


def finder(query):
    """The question as Navidrome reads it: None = everything."""
    phrases = [words(p, True) for p in re.findall(r'"([^"]*)"', query)]
    loose = words(re.sub(r'"[^"]*"', ' ', query), True)
    if not any(phrases) and not loose: return None
    # Letters anywhere: Japanese, or nothing but tiny words (Navidrome's ftsQueryDegraded, which counts a closing quote too).
    parts = [w for p in re.findall(r'"[^"]*"|[^\s"]+', query) for w in p.split()]
    tiny = lambda w: len((w.strip('"') if w[0] == '"' else w).encode()) <= 2
    if re.search('[\u3040-\u30ff\u3400-\u9fff]', query) or (re.search(r'[\W_]', query.replace('"', '').strip()) and all(map(tiny, parts))):
        bits = query.replace('"', '').lower().split()
        return lambda x: all(b in x['_raw'] for b in bits)
    def hit(x):
        text = x['_text']
        return all(any(col[i:i + len(p)] == p for col in text for i in range(len(col))) for p in phrases if p) and all(any(x.startswith(w) for col in text for x in col) for w in loose)
    return hit


def out(x):
    """As sent: without the mock's own notes, the roles in a new order."""
    y = {k: v for k, v in x.items() if k[0] != '_'}
    if y.get('contributors'):
        order = list({c['role'] for c in y['contributors']}); _rnd.shuffle(order)
        y['contributors'] = sorted(y['contributors'], key=lambda c: order.index(c['role']))
    return y


def artist(aid):
    p = W['artists'][aid]
    pic = PICTURE.get(aid[2:]) if aid.startswith('p-') else 'ar-' + aid[-1] if re.match(r'ar\d$', aid) else None
    return {'id': aid, 'name': p['name'], **({'coverArt': pic} if pic else {}), 'albumCount': len(p['albums']), 'musicBrainzId': '', 'sortName': p['name'].lower(), 'roles': p['roles']}


def answer(m, q, albums):
    """The reply to one Subsonic call, or None for the calls the plain mock answers."""
    with _lock:
        if not W: build(albums)
    n = lambda k, d: int(q.get(k, d))
    if m == 'search3':
        f = finder(q.get('query', '')); pick = lambda L, kind, d: ([x for x in L if not f or f(x)])[n(kind + 'Offset', 0):][:n(kind + 'Count', d)]
        people = [a for a, p in W['artists'].items() if not f or f({'_text': [words(p['name'], True)], '_raw': p['name'].lower()})]
        return {'searchResult3': {k: v for k, v in (('artist', [artist(a) for a in people[n('artistOffset', 0):][:n('artistCount', 20)]]),
                                                    ('album', [out(a) for a in pick(W['albums'], 'album', 20)]), ('song', [out(s) for s in pick(W['songs'], 'song', 20)])) if v}}
    if m == 'getAlbum' and q['id'] in W['byId']:
        a = W['byId'][q['id']]; return {'album': {**out(a), 'song': [out(s) for s in a['_songs']]}}
    if m == 'getSong' and q['id'] in W['songById']: return {'song': out(W['songById'][q['id']])}
    if m == 'getArtist':
        if q['id'] not in W['artists']: return {'error': {'code': 70, 'message': 'Artist not found'}}
        L = W['artists'][q['id']]['albums']; return {'artist': {**artist(q['id']), **({'album': [out(a) for a in L]} if L else {})}}
    if m == 'getArtists':
        ix = {}
        for aid, p in sorted(W['artists'].items(), key=lambda x: x[1]['name']):
            if p['albums']: ix.setdefault(p['name'][0].upper(), []).append(artist(aid))
        return {'artists': {'index': [{'name': k, 'artist': v} for k, v in ix.items()]}}
    if m == 'getArtistInfo2' and q['id'].startswith('p-'):
        return {'artistInfo2': {'biography': 'Rosa Teles was born above a tavern and sang there before she could reach the counter. ' * 3, 'similarArtist': [artist('p-duarte')]} if q['id'] == 'p-rosa' else {}}
    if m == 'getTopSongs': return {'topSongs': {'song': [out(s) for s in W['songs'] if s['artist'] == q['artist']][:5]}}
    if m == 'getGenres':
        g = {}
        for a in W['albums']:
            for x in a['genres']: c = g.setdefault(x['name'], [0, 0]); c[0] += 1; c[1] += a['songCount']
        return {'genres': {'genre': [{'value': k, 'albumCount': c[0], 'songCount': c[1]} for k, c in g.items()]}}
    if m == 'getScanStatus': return {'scanStatus': {'scanning': False, 'count': len(W['songs']), 'lastScan': '2026-12-01T10:00:00Z'}}
    if m == 'getAlbumList2':
        t = q['type']; L = W['albums'][:]
        if t == 'byGenre': L = sorted((a for a in L if any(g['name'].lower() == q.get('genre', '').lower() for g in a['genres'])), key=lambda a: a['name'])
        elif t == 'byYear': y0, y1 = int(q['fromYear']), int(q['toYear']); L = sorted((a for a in L if min(y0, y1) <= a['_by'] <= max(y0, y1)), key=lambda a: a['_by'], reverse=y0 > y1)
        elif t == 'random': _rnd.shuffle(L)
        elif t == 'alphabeticalByName': L.sort(key=lambda a: a['name'])
        elif t == 'alphabeticalByArtist': L.sort(key=lambda a: a['artist'])
        elif t == 'newest': L.sort(key=lambda a: a['created'], reverse=True)
        elif t == 'frequent': L.sort(key=lambda a: -(a.get('playCount') or 0))
        else: return None
        return {'albumList2': {'album': [out(a) for a in L[n('offset', 0):][:min(500, n('size', 10))]]}}
    return None


# What was listened to in 2025, in ListenBrainz's words: the artist of a listen is the SONG's, guests included.
# [artist as listened, album, plays]
PLAYS = [('Rosa Teles', 'Casa de Vidro', 9), ('Rosa Teles feat. Ana Couto', 'Casa de Vidro', 8), ('Rosa Teles & Duarte Reis', 'Casa de Vidro', 7), ('Os Vidreiros', 'Casa de Vidro', 11),
         ('Estúdio 1', 'Drift 001', 20), ('Nobody Here', 'Not In The Library', 15)] \
    + [(f"Rosa Teles {'•' if i % 2 else 'feat.'} Guest {i}", 'Noites Frias', 3) for i in range(1, 15)] + [(f'Somebody {i}', f'Elsewhere {i}', 4) for i in range(1, 71)]


def listens(at):
    """at = a moment in 2025 (seconds); one play every ten minutes from there, newest first."""
    L = []
    for artist_, album, plays in PLAYS:
        for k in range(plays): L.append({'track_metadata': {'artist_name': artist_, 'track_name': f'{album} {k % 8 + 1}', 'release_name': album}})
    return [{'listened_at': at + i * 600, **x} for i, x in enumerate(L)][::-1]
