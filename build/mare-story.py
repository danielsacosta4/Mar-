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
