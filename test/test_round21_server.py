# 1.11.1: the server's listening history (build/mare-story.py). The real program runs in a scratch folder against an imitation of
# Navidrome (with its 20-second lock after 5 wrong sign-ins) and an imitation of ListenBrainz (pages, count, export, faults).
# Nothing here ever talks to the real ones. MARE_STORY_FAST makes an hour pass in a second or two.
#   python3 test/test_round21_server.py            all parts, side by side (about a minute)
#   PARTS=signin,big python3 …                     only these
#   MARE_PYTHON=python3.11 …                       runs the program with that Python (the default run also starts it with the oldest one found)
#   PARTS=real REAL_NAVIDROME=http://127.0.0.1:4533 …   the sign-in rules against a real Navidrome (admin / secret; test/real_navidrome.sh)
import bisect, glob, gzip, hashlib, io, json, os, random, re, resource, shutil, signal, socket, subprocess, sys, tempfile, threading, time, zipfile
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); PROGRAM = os.path.join(HERE, '..', 'build', 'mare-story.py')
PYTHON = os.environ.get('MARE_PYTHON', sys.executable)
TOKEN = '6f1c0de5-7e57-4b1d-9999-aaaabbbbcccc'                # what must never be found anywhere
problems = []
def check(label, ok, extra=''):
    print(('  ok      ' if ok else '  PROBLEM ') + label + (f'  {extra}' if extra != '' else ''), flush=True)
    if not ok: problems.append(label)
def wait(for_what, seconds=20, step=.01):
    end = time.time() + seconds
    while time.time() < end:
        r = for_what()
        if r: return r
        time.sleep(step)
    return for_what()
def port():
    with socket.socket() as s: s.bind(('127.0.0.1', 0)); return s.getsockname()[1]

# ---- The two imitations
class Fake(ThreadingHTTPServer):
    daemon_threads, block_on_close, request_queue_size = True, False, 64
    def __init__(self):
        me = self
        class H(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            def log_message(self, *a): pass
            def do_GET(self): me.answer(self, b'')
            def do_POST(self): me.answer(self, self.rfile.read(int(self.headers.get('Content-Length') or 0)))
        super().__init__(('127.0.0.1', 0), H); self.log = []; self.url = 'http://127.0.0.1:%d' % self.server_port
        threading.Thread(target=self.serve_forever, daemon=True).start()
    def handle_error(self, *a): pass
    def say(self, h, what, code=200, **head):
        b = what if isinstance(what, bytes) else json.dumps(what).encode()
        if 'gzip' in h.headers.get('Accept-Encoding', '') and code == 200 and not head: b = gzip.compress(b, 1); head['Content_Encoding'] = 'gzip'
        h.send_response(code)
        for k, v in {'Content_Type': 'application/json', 'Content_Length': len(b), **head}.items(): h.send_header(k.replace('_', '-'), str(v))
        h.end_headers(); h.wfile.write(b)

class Navidrome(Fake):
    """5 wrong sign-ins for a name within `window` seconds: then every sign-in for it is refused, the right one too."""
    def __init__(self, fast=0):
        super().__init__(); self.users = {'dan': ('secret', True), 'eva': ('other', False), 'boss': ('admin', True), 'éva': ('one', False), 'Éva': ('two', False)}; self.wrong = {}; self.window = 20 / (60 * fast or 1); self.mode = ''
    def answer(self, h, body):
        q = dict(urllib.parse.parse_qsl(body.decode())); path, _, address = h.path.partition('?'); self.log.append((time.time(), h.command, h.path, q, dict(h.headers)))
        if self.mode == 'hang': time.sleep(30); return
        if self.mode == 'html': return self.say(h, b'<html>Bad gateway</html>', 502)
        no = lambda code, text: self.say(h, {'subsonic-response': {'status': 'failed', 'version': '1.16.1', 'error': {'code': code, 'message': text}}})
        if not all(q.get(k) for k in 'uts'): return no(10, 'missing parameter')
        u, now = q['u'].translate({n: n + 32 for n in range(65, 91)}), time.time(); self.wrong[u] = [t for t in self.wrong.get(u, []) if t > now - self.window]
        good = u in self.users and hashlib.md5((self.users[u][0] + q['s']).encode()).hexdigest() == q['t']
        if len(self.wrong[u]) >= 5: return no(40, 'Wrong username or password')
        if not good: self.wrong[u].append(now); return no(40, 'Wrong username or password')
        r = {'status': 'ok', 'version': '1.16.1'}
        if path == '/rest/getUser.view': r['user'] = {'username': u, 'adminRole': self.users[u][1]}
        self.say(h, {'subsonic-response': r})
    def pings(self, name=None): return [x for x in self.log if x[2] == '/rest/ping.view' and x[3].get('u') and (name is None or x[3]['u'].lower() == name)]

def some_plays(n, seed=1, newest=None, threes=True):
    """n plays: (second, recording id, artist, title, album, milliseconds), oldest first. Every page edge falls between plays of the same second."""
    r = random.Random(seed); t = 1262304000; out = []; songs = []
    for a in range(max(3, n // 60)):
        artist = r.choice(['Marta Fado', 'Jørgen Ødegård', '坂本龍一', 'The "Quotes" \\ Band', 'Artist']) + ' %d' % (a // 3)
        for s in range(11):
            album = 'Álbum %d – %s' % (a, 'x' * r.randrange(15)) if a % 9 else ''
            songs.append(('%032x' % r.getrandbits(128), artist, 'Song %d.%d %s' % (a, s, 'y' * r.randrange(20)), album, r.choice([0, 215500, 180000, r.randrange(90000, 400000)])))
    # The same song under a second recording id (as when a file's tags were changed): two plays when they share a second.
    songs += [('%032x' % r.getrandbits(128), *x[1:]) for x in songs[:40]]
    span = (newest or 1766500000) - t; step = max(2, span // max(n, 1))
    while len(out) < n:
        t += r.randrange(1, 2 * step)
        for s in r.sample(songs, 3 if threes else 1): out.append((t, *s))
    return sorted(out[:n])

class ListenBrainz(Fake):
    def __init__(self, plays, user='Modren'):
        super().__init__(); self.user = user; self.mode = ''; self.hook = None; self.deleted = []; self.zip = b''; self.export_user = user; self.cuts = 0; self.looks = []; self.offset = 0; self.number = 41; self.poor = lambda p: False      # poor: plays that come back in a form nobody can read
        self.set(plays)
    def set(self, plays): self.plays = sorted(plays); self.times = [p[0] for p in self.plays]
    def truth(self): return sorted((t, a, s, al, round(ms / 1000)) for t, _, a, s, al, ms in self.plays)
    def listen(self, p, export=False):
        t, rec, artist, title, album, ms = p; rec = '%s-%s-%s-%s-%s' % (rec[:8], rec[8:12], rec[12:16], rec[16:20], rec[20:])
        info = {'media_player': 'Navidrome', 'submission_client': 'navidrome', 'submission_client_version': '0.64.2 (10114574)', 'recording_msid': rec, 'artist_names': [artist], 'tracknumber': 3}
        if ms: info['duration_ms'] = ms
        d = {'inserted_at': t + 9, 'listened_at': float(t) + (.25 if t % 2 else 0) if export else t, 'recording_msid': rec, 'track_metadata': {'artist_name': artist, 'track_name': title, 'release_name': album or None, 'additional_info': info,
             'mbid_mapping': {'artist_mbids': [rec], 'artists': [{'artist_credit_name': artist, 'artist_mbid': rec, 'join_phrase': ''}], 'caa_id': 27454736372, 'caa_release_mbid': rec, 'recording_mbid': rec, 'recording_name': title, 'release_mbid': rec}}}
        if not album and t % 3: del d['track_metadata']['release_name']
        if self.poor(p): d['track_metadata'] = None
        return d if export else {**d, 'user_name': self.user}
    def make_export(self, plays=None):
        b = io.BytesIO(); months = {}
        for p in plays if plays is not None else self.plays: months.setdefault(time.gmtime(p[0])[:2], []).append(json.dumps(self.listen(p, True), ensure_ascii=False))
        with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            z.writestr('user.json', json.dumps({'user_id': 7, 'username': self.export_user}) + '\n')
            for (y, m), lines in months.items(): z.writestr('listens/%d/%d.jsonl' % (y, m), '\n'.join(lines) + '\n')
            z.writestr('feedback.jsonl', '{"score":1}\n')
        self.zip = b.getvalue()
    def answer(self, h, body):
        path, _, q = h.path.partition('?'); q = dict(urllib.parse.parse_qsl(q)); look = path == '/1/status/get-dump-info'          # the hourly look around has a list of its own
        (self.looks if look else self.log).append((time.time(), h.command, h.path, h.headers.get('Authorization') or '', h.headers.get('User-Agent')))
        if self.hook and self.hook(path, h): return
        if self.mode == 'down': return self.say(h, b'<html>503</html>', 503)
        if self.mode == 'html': return self.say(h, b'<html>Hello</html>')
        if self.mode == '429': return self.say(h, {'code': 429, 'error': 'Too many requests.'}, 429, X_RateLimit_Reset_In='7', X_RateLimit_Remaining='0')
        if self.mode == 'hang': time.sleep(20); h.close_connection = True; return
        if self.mode == 'odd': return self.say(h, {'payload': None})
        if look: return self.say(h, {'code': 200, 'message': 'ok'})
        m = re.fullmatch('/1/user/([^/]+)/(listens|listen-count)', path)
        if m and urllib.parse.unquote(m[1]).lower() != self.user.lower(): return self.say(h, {'code': 404, 'error': 'Cannot find user: x'}, 404)
        if m and m[2] == 'listen-count': return self.say(h, {'payload': {'count': len(self.plays) + self.offset}})
        if m:
            n = min(1000, int(q.get('count', 25))); hi = bisect.bisect_left(self.times, int(q['max_ts'])) if 'max_ts' in q else len(self.plays); lo = max(0, hi - n)
            return self.say(h, {'payload': {'count': hi - lo, 'latest_listen_ts': self.times[-1] if self.times else 0, 'oldest_listen_ts': self.times[0] if self.times else 0, 'user_id': self.user, 'listens': [self.listen(p) for p in reversed(self.plays[lo:hi])]}})
        if h.headers.get('Authorization') != 'Token ' + TOKEN: return self.say(h, {'code': 401, 'error': 'You need to provide an Authorization header.'}, 401)
        if path == '/1/export/%d/download' % self.number and self.number not in self.deleted:
            if self.cuts:                                      # the connection ends halfway
                self.cuts -= 1; h.send_response(200); h.send_header('Content-Type', 'application/zip'); h.send_header('Content-Length', str(len(self.zip))); h.end_headers(); h.wfile.write(self.zip[:len(self.zip) // 2]); h.close_connection = True; return
            return self.say(h, self.zip, Content_Type='application/zip')
        if path == '/1/export/%d/delete' % self.number and h.command == 'POST': self.deleted.append(self.number); return self.say(h, {'success': True})
        return self.say(h, {'code': 404, 'error': 'Export not found'}, 404)
    def once(self, nth, listens):
        """The nth page from now on comes back with these entries instead, one time."""
        n = []; self.hook = lambda path, h: path.endswith('/listens') and (n.append(1) or len(n) == nth) and (self.say(h, {'payload': {'count': len(listens), 'listens': listens, 'latest_listen_ts': self.times[-1], 'oldest_listen_ts': self.times[0]}}) or True); return n
    def asked(self, what, since=0): return [x[0] for x in self.log if what in x[2] and x[0] >= since]

# ---- The program
class Story:
    def __init__(self, nav, lb, fast=60, version='1.12.0', python=PYTHON):
        self.root = tempfile.mkdtemp(prefix='mare-story-'); self.dir = self.root + '/var/lib/mare/story'; self.nav, self.lb, self.fast, self.python = nav, lb, fast, python
        self.port = port(); self.hour = 60 / fast if fast else 3600; self.p = None; self.log = self.root + '.log'; self.peak = {}; self.first_user = None
        os.makedirs(self.root + '/etc'); os.makedirs(self.root + '/var/lib/mare'); self.conf(version)
    def conf(self, version, nav=None):
        with open(self.root + '/etc/mare.conf.new', 'w') as f: f.write("NAVIDROME=%s\nMARE_VERSION=%s\nMARE_PIN=''\nMARE_AUTOUPDATE=1\n" % (nav or self.nav.url, version))
        os.replace(self.root + '/etc/mare.conf.new', self.root + '/etc/mare.conf')
    def start(self, limit=None):
        env = {**os.environ, 'MARE_ROOT': self.root, 'MARE_LB': self.lb.url, 'MARE_STORY_PORT': str(self.port), 'MARE_STORY_FAST': str(self.fast or '')}
        with open(self.log, 'ab') as out:
            self.p = subprocess.Popen([self.python, '-I', PROGRAM], env=env, stdout=out, stderr=out, preexec_fn=(lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (limit, resource.RLIM_INFINITY))) if limit is not None else None)
        threading.Thread(target=self.watch, args=(self.p.pid,), daemon=True).start()
        if not wait(lambda: self.call('GET', 'nix', None)[0], 15): raise SystemExit('  PROBLEM the program does not start: ' + open(self.log).read()[-800:])
        return self
    def jobs(self):
        out = []
        for f in glob.glob('/proc/%d/task/*/children' % self.p.pid):
            try: out += [int(x) for x in open(f).read().split()]
            except OSError: pass
        return out
    def watch(self, pid):
        while self.p.pid == pid and self.p.poll() is None:
            for x in [pid] + self.jobs():
                try: self.peak[x] = max(self.peak.get(x, 0), int(re.search(r'VmHWM:\s+(\d+)', open('/proc/%d/status' % x).read())[1]))
                except (OSError, TypeError): pass
            time.sleep(.004)
    def kill(self): self.p.send_signal(signal.SIGKILL); self.p.wait()
    def restart(self): self.kill(); return self.start()
    def end(self):
        if self.p and self.p.poll() is None:
            for x in self.jobs():
                try: os.kill(x, signal.SIGKILL)
                except OSError: pass
            self.kill()
        subprocess.run(['umount', self.dir], stderr=subprocess.DEVNULL) if os.path.ismount(self.dir) else None
        shutil.rmtree(self.root, ignore_errors=True); os.path.exists(self.log) and os.remove(self.log)
    def call(self, method, path, who='dan:secret', body=None, salt='pepper', gz=True, headers=None):
        h = dict(headers or {})
        if who:
            u, _, p = who.partition(':'); h['Authorization'] = 'Subsonic ' + urllib.parse.urlencode({'u': u, 't': hashlib.md5((p + salt).encode()).hexdigest(), 's': salt}, quote_via=urllib.parse.quote)
        if gz: h['Accept-Encoding'] = 'gzip'
        q = urllib.request.Request('http://127.0.0.1:%d/story/%s' % (self.port, path), method=method, headers=h, data=None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode())
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=60) as r: code, head, b = r.status, r.headers, r.read()
        except urllib.error.HTTPError as e: code, head, b = e.code, e.headers, e.read()
        except OSError: return 0, {}, None
        self.headers = head; self.raw = b
        if head.get('Content-Encoding') == 'gzip': b = gzip.decompress(b)
        try: return code, head, json.loads(b)
        except ValueError: return code, head, b
    def state(self, who='dan:secret'): return self.call('GET', 'state', who)[2] or {}
    def begin(self, user='Modren', **more): return self.call('POST', 'start', body={'user': user, **more})
    def until(self, state, seconds=20): return wait(lambda: (lambda s: s if s.get('state') == state else None)(self.state()), seconds, .03) or self.state()
    def files(self): return sorted(os.listdir(self.dir))
    def plays(self): return decode(self.call('GET', 'plays')[2])
    def right(self): return self.plays() == self.lb.truth()
    def reads(self): return self.lb.asked('/listen-count')
    def rounds(self, n, seconds=15):
        have = len(self.reads()); wait(lambda: len(self.reads()) >= have + n, seconds); wait(lambda: not self.jobs(), 5); return self.state()
    def note(self, seconds=8): return wait(lambda: (lambda x: x if x.get('note') else None)(self.state()), seconds) or self.state()
    def change(self, name, how):
        f = self.dir + '/' + name; d = open(f, 'rb').read(); open(f, 'wb').write(how(d))
    def saved(self, **new):
        with open(self.dir + '/state.json') as f: d = json.load(f)
        if new: open(self.dir + '/state.json', 'w').write(json.dumps({**d, **new}))
        return d
    def full(self, on=True): resource.prlimit(self.p.pid, resource.RLIMIT_FSIZE, (10 if on else resource.RLIM_INFINITY, resource.RLIM_INFINITY))      # stands for a full disk
    def leaks(self, what):
        """Where this text is: in the program's files, its log, its processes' command lines or their environments."""
        found = [f for f in glob.glob(self.root + '/**', recursive=True) + [self.log] if os.path.isfile(f) and what.encode() in open(f, 'rb').read()]
        for x in [self.p.pid] + self.jobs():
            for part in ('cmdline', 'environ'):
                try: found += ['%s of %d' % (part, x)] if what.encode() in open('/proc/%d/%s' % (x, part), 'rb').read() else []
                except OSError: pass
        return found

def older(lb, n, k=0): return [(lb.times[0] - 90000000 + i * 5000, '%032x' % (i + 7 + k), 'Old Artist', 'Old %d' % (i + k), 'Old Album', 0) for i in range(n)]      # as an import from elsewhere brings them

def decode(f):
    """The file, play by play, as the contract describes it."""
    if not isinstance(f, dict) or 'l' not in f: return None
    t, out = f['oldest'], []
    for i in range(0, len(f['l']), 2):
        t += f['l'][i]; artist, title, album, sec = f['songs'][f['l'][i + 1]]; out.append((t, f['artists'][artist], title, f['albums'][album] if album >= 0 else '', sec))
    return sorted(out) if [x[0] for x in out] == sorted(x[0] for x in out) and len(out) == f['count'] and (not out or out[-1][0] == f['newest']) else 'not in order, or not as many as it says'

# ---- The parts
def signin():
    nav, lb = Navidrome(), ListenBrainz(some_plays(120)); s = Story(nav, lb, fast=0, version='1.11.1').start()
    try:
        wait(lambda: s.call('GET', 'health', None)[2]['age'] is not None); c, h, r = s.call('GET', 'health', None)
        check('health needs no sign-in and says what works here, and how old that is', c == 200 and r == {'program': r.get('program'), 'python': r.get('python'), 'store': True, 'navidrome': True, 'listenbrainz': True, 'age': r['age'], 'authorization': False, 'enabled': False} and 0 <= r['age'] < 5 and re.fullmatch(r'\d+\.\d+\.\d+', r['program']), json.dumps(r))
        check('health sees whether the Authorization header arrives', s.call('GET', 'health')[2]['authorization'] is True)
        n = len(nav.log); [s.call('GET', 'health', None) for _ in range(20)]
        check('asked 20 times, it looks around only once an hour', len(nav.log) == n and len(lb.looks) == 1 and not lb.log, f'{lb.looks[0][2]}')
        check('ListenBrainz is told who asks', lb.looks[0][4] == 'Mare/1 (self-hosted music player)')
        n = len(lb.log)
        check('before 1.12 it can be asked, and says "off"', s.state() == {'state': 'off', 'program': r['program'], 'user': '', 'done': 0, 'count': 0, 'oldest': 0, 'newest': 0, 'rev': '', 'at': 0, 'partial': False, 'need': '', 'note': ''}, str(s.state()))
        check('before 1.12 it can\'t be started: 409 version, and ListenBrainz is not asked', s.begin()[::2] == (409, {'error': 'version'}) and len(lb.log) == n and s.files() == [])
        s.conf('1.12.0'); c, _, r = s.begin()
        check('the release changed: no restart needed, it starts', c == 200 and r['state'] == 'reading' and r['user'] == 'Modren', str(r))
        r = s.until('ok'); check('the history of 120 plays is there', r['state'] == 'ok' and r['count'] == r['done'] == 120 and s.right(), str(r))
        check('the folder is for this program only: 700, files 600', oct(os.stat(s.dir).st_mode)[-3:] == '700' and {oct(os.stat(s.dir + '/' + f).st_mode)[-3:] for f in s.files()} == {'600'}, str(s.files()))
        nothing = {'content-type', 'content-length', 'cache-control', 'connection', 'server', 'date', 'retry-after'}
        def refused(label, code, want, *a, **k):
            c, h, r = s.call(*a, **k); check(label, c == code and r == want and {x.lower() for x in h} <= nothing, f'{c} {r}' + ('' if {x.lower() for x in h} <= nothing else str(dict(h))))
        for path in ('state', 'plays'):
            refused(f'{path}: no sign-in', 401, {'error': 'signin'}, 'GET', path, None)
            refused(f'{path}: a sign-in in the address is not one', 401, {'error': 'signin'}, 'GET', path + '?u=dan&s=pepper&t=' + hashlib.md5(b'secretpepper').hexdigest(), None)
            refused(f'{path}: another user', 403, {'error': 'other-user', 'admin': False}, 'GET', path, 'eva:other')
            refused(f'{path}: another user who is an admin can\'t read either', 403, {'error': 'other-user', 'admin': True}, 'GET', path, 'boss:admin')
        refused('start: another user can\'t take it over', 403, {'error': 'other-user', 'admin': False}, 'POST', 'start', 'eva:other', {'user': 'Eva'})
        refused('stop: another user can\'t stop it', 403, {'error': 'other-user', 'admin': False}, 'POST', 'stop', 'eva:other')
        check('"DAN" is the same user as "dan"', s.state('DAN:secret').get('state') == 'ok')
        check('without gzip it is the same file', decode(s.call('GET', 'plays', gz=False)[2]) == lb.truth() and 'Content-Encoding' not in s.headers)
        n = len(nav.log); [s.state() for _ in range(30)]
        check('a good sign-in is remembered: 30 calls ask Navidrome nothing', len(nav.log) == n)
        for label, got in {'a body that is no JSON': s.call('POST', 'start', body=b'{'), 'no name': s.begin(' '), 'a name with a line break': s.begin('a\nb'), 'a name that is a number': s.begin(7), 'an export without a token': s.begin(export=41), 'a token with a line break': s.begin(export=41, token='abcdefgh\nX: 1'), '9 KB': s.call('POST', 'start', body=b'x' * 9000)}.items():
            check(f'start refuses {label}', got[0] == 400 and got[2] == {'error': 'request'}, str(got[2]))
        check('an unknown address, or a method it doesn\'t have: JSON, never a page', s.call('GET', 'nix')[::2] == (404, {'error': 'unknown'}) and s.call('PUT', 'state', body={})[::2] == (501, {'error': 'request'}))

        # Navidrome's lock. 25 seconds are 25 seconds here (this part runs at normal speed).
        t0 = time.time(); got = [s.call('GET', 'state', 'dan:wrong%d' % i)[0] for i in range(12)]
        check('12 different wrong passwords: 3 are asked, the rest hears "wait"', got == [401] * 3 + [429] * 9 and len(nav.wrong['dan']) == 3, str(got))
        check('the music goes on: Navidrome still takes the right password', len(nav.wrong['dan']) < 5 and s.state()['state'] == 'ok')
        n = len(nav.log); got = {s.call('GET', 'state', 'dan:wrong0')[0] for _ in range(50)}
        check('one wrong sign-in 50 times more: not asked again', got == {401} and len(nav.log) == n, str(got))
        got = [s.call('GET', 'state', 'nobody%d:x' % i)[0] for i in range(4)]; check('names Navidrome doesn\'t know: 401 like any other', got == [401] * 4)
        [nav.wrong['eva'].append(time.time()) for _ in range(5)]; a = s.call('GET', 'state', 'eva:other', salt='x')[0]; t1 = time.time()
        check('the right password with a new salt has to wait too, and is let in when the 25 seconds are over', s.call('GET', 'state', salt='new')[0] == 429 and wait(lambda: s.call('GET', 'state', salt='new')[0] == 200, 30, .5) and time.time() - t0 > 24, f'{time.time() - t0:.0f} s')
        time.sleep(max(0, t1 + 25.5 - time.time())); b = s.call('GET', 'state', 'eva:other', salt='x')[0]
        check('a right password refused during Navidrome\'s own lock is asked again later, not refused for good', (a, b) == (401, 403), f'{a}, then {b}')
        nav.mode = 'html'; a = s.call('GET', 'state', salt='n1')[::2]; b = s.state()['state']; nav.mode = ''
        check('Navidrome gives an error page: 503 for new sign-ins, the remembered one still works', a == (503, {'error': 'navidrome'}) and b == 'ok', str(a))
        time.sleep(5.2); nav.mode = 'hang'; t0 = time.time(); out = []; ts = [threading.Thread(target=lambda i=i: out.append(s.call('GET', 'state', salt='h%d' % i)[0])) for i in range(8)]; [t.start() for t in ts]; [t.join() for t in ts]
        check('Navidrome hangs: 8 at once all hear 503 after one wait of 5 seconds, not 8', out == [503] * 8 and time.time() - t0 < 7, f'{time.time() - t0:.1f} s'); nav.mode = ''
        check('it asks Navidrome with POST: no sign-in in any address', all(x[1] == 'POST' and '?' not in x[2] for x in nav.log))

        s.call('POST', 'stop', 'boss:admin'); check('a Navidrome admin can stop it: everything is deleted', s.state()['state'] == 'off' and s.files() == [] and s.call('GET', 'plays')[::2] == (404, {'error': 'none'}))
        s.call('POST', 'start', 'eva:other', {'user': 'Modren'}); check('and then the next one who starts owns it', wait(lambda: s.state('eva:other').get('state') == 'ok') and wait(lambda: s.call('GET', 'state')[2] == {'error': 'other-user', 'admin': True}, 7, .5))
        check('nothing of a sign-in is in a file, the log or a process\'s command line', not s.leaks('pepper') and not s.leaks(hashlib.md5(b'secretpepper').hexdigest()) and not s.leaks('secret'), open(s.log).read()[:200])
        # Slow and half-finished callers
        many = [socket.create_connection(('127.0.0.1', s.port)) for _ in range(100)]; [x.sendall(b'POST /story/stop HTTP/1.1\r\nContent-Length: 900\r\n') for x in many[:40]]; time.sleep(.5)
        n = len(os.listdir('/proc/%d/task' % s.p.pid)); [x.close() for x in many]; ok = wait(lambda: s.call('GET', 'health', None)[0] == 200, 15)
        check('100 half-finished calls: at most 60 threads, and it answers again', n <= 62 and ok, f'{n} threads')
    finally: s.end()

def pages():
    # At normal speed: the pause between two questions, and nothing twice within the hour.
    nav, lb = Navidrome(), ListenBrainz(some_plays(2600, 2)); s = Story(nav, lb, fast=0).start(); f = None
    try:
        s.begin(); wait(lambda: len(lb.asked('/listens?')) == 2); r = s.state()
        check('while it reads, it says how far it is', r['state'] == 'reading' and r['done'] == 1000 and r['count'] == 2600 and r['need'] == '', str(r))
        r = s.until('ok', 25); times = [x[0] for x in lb.log if '/user/' in x[2]]; gaps = [b - a for a, b in zip(times, times[1:])]
        check('2,600 plays by pages, never less than 1.2 s between two questions', s.right() and len(gaps) == 3 and min(gaps) > 1 and sum(gaps) > 3.45, ' '.join('%.2f' % g for g in gaps))
        check('no token was needed or sent', all(not x[3] for x in lb.log))
        n = len(lb.asked('/user/')); s.begin(); s.restart(); s.begin(); time.sleep(2)
        check('started again, restarted, started again: nothing is asked within the hour', len(lb.asked('/user/')) == n and s.state()['state'] == 'ok')

        # An hour is 2 seconds from here on.
        nav, lb = Navidrome(30), ListenBrainz(some_plays(4000, 3)); f = Story(nav, lb, fast=30).start(); f.begin(); r = f.until('ok')
        share = sum(1 for a, b in zip(lb.times, lb.times[1:]) if a == b)
        check(f'4,000 plays, {share} of them in the same second as another, at every page edge too: all there once', f.right() and r['partial'] is False and r['oldest'] == lb.times[0] and r['newest'] == lb.times[-1], str(r)[:200])
        raw = f.call('GET', 'plays')[2]; r = f.state()
        check('the file is as described', list(raw) == ['v', 'user', 'rev', 'at', 'partial', 'count', 'oldest', 'newest', 'artists', 'albums', 'songs', 'l'] and raw['v'] == 1 and raw['user'] == 'Modren' and raw['rev'] == r['rev'] and raw['count'] == 4000 and abs(raw['at'] - time.time()) < 30
              and len(set(raw['artists'])) == len(raw['artists']) and '' not in raw['albums'] and any(x[2] == -1 for x in raw['songs']) and any(x[3] == 0 for x in raw['songs']) and raw['l'][0] == 0, f'{len(f.raw)} bytes compressed')
        n = len(lb.log); t = time.time(); wait(lambda: len(f.reads()) >= 3); new = [x[2] for x in lb.log[n:]]
        check('nothing new: one small question an hour, the file stays the same', set(new) == {'/1/user/Modren/listen-count'} and f.state()['rev'] == r['rev'] and f.state()['at'] >= int(t), f'{len(new)} questions')
        before = {x: os.stat(f.dir + '/' + x).st_mtime_ns for x in ('history.db', 'plays.json.gz')}
        # Three new plays, one of them sent ten days late; two deleted ones; and the newest second of all got a second play.
        p = list(lb.plays); gone = [p[-700], p[-3]]; [p.remove(x) for x in gone]
        p += [(p[-1][0] + 60, 'a' * 32, 'New Artist', 'New Song', 'New Album', 200000), (p[-500][0] + 1, 'b' * 32, 'New Artist', 'Late Song', '', 0), (p[-1][0], 'c' * 32, 'Marta Fado 0', 'Same second', 'Álbum', 1000)]
        n = len(lb.log); lb.set(p); r2 = wait(lambda: (lambda x: x if x['rev'] != r['rev'] else None)(f.state()), 8)
        check('new, late and deleted plays: right again after the next hour, with a new rev', r2 and r2['count'] == 4001 and f.right() and r2['state'] == 'ok', str(r2)[:160])
        check('it took one page', len([x for x in lb.log[n:] if '/listens?' in x[2]]) == 1)
        check('the file was replaced, not written over', os.stat(f.dir + '/plays.json.gz').st_mtime_ns != before['plays.json.gz'] and wait(lambda: f.files() == ['history.db', 'plays.json.gz', 'state.json'], 3), str(f.files()))
        # Away for a while: 3,300 new plays
        more = [(lb.times[-1] + 100 + x[0] - 1262304000, *x[1:]) for x in some_plays(3300, 5, newest=1262304000 + 9000000)]; n = len(lb.log); lb.set(lb.plays + more); r3 = wait(lambda: (lambda x: x if x['count'] > 7000 else None)(f.state()), 8)
        check('3,300 new plays at once: as many pages as it takes to meet the known ones, no hole', r3 and f.right() and len([x for x in lb.log[n:] if '/listens?' in x[2]]) == 4, f"{len([x for x in lb.log[n:] if '/listens?' in x[2]])} pages")
        lb.offset = 3; time.sleep(f.hour * 1.3); lb.offset = 0; rev = f.state()['rev']
        check('ListenBrainz counts wrong for a while: nothing changes for the devices', rev == r3['rev'] and f.right())
        # A name with everything in it, and an empty history
        lb.user = 'Zé & Co/é'; lb.set([]); c = f.begin('zé & co/É')[0]; r = f.until('ok'); check('another name of its own: read anew at once; a user without plays gives an empty history', c == 200 and r['user'] == 'zé & co/É' and r['count'] == 0 and f.plays() == [] and r['state'] == 'ok', str(r)[:200])
        lb.set(some_plays(2300)); check('its first plays, 2,300 at once, arrive with the next hour', wait(lambda: f.state()['count'] == 2300, 8) and f.right())
        lb.set([]); check('and all of them deleted at ListenBrainz: empty again, when it has said so twice', wait(lambda: f.state()['note'], 8) and 'far fewer' in f.state()['note'] and f.state()['count'] == 2300 and wait(lambda: f.state()['count'] == 0, 8) and f.plays() == [])
        # Stop in the middle of a read
        lb.user = 'Modren'; lb.set(some_plays(6000, 6)); seen = []
        def hook(path, h):
            if path.endswith('/listens'):
                seen.append(1)
                if len(seen) == 3: time.sleep(.5)
        lb.hook = hook; f.begin(); wait(lambda: len(seen) == 3); job = f.jobs(); c, _, r = f.call('POST', 'stop'); n = len(lb.log)
        check('stopped in the middle of a read: it is off at once', c == 200 and r['state'] == 'off' and job and not f.jobs()); time.sleep(f.hour * 1.5)
        check('and nothing comes back: no file, no question to ListenBrainz', f.files() == [] and len(lb.log) == n and f.state()['state'] == 'off', str(f.files()))
        n = len(f.reads()); f.restart(); time.sleep(.5); check('not after a restart either', f.state()['state'] == 'off' and f.files() == [] and len(f.reads()) == n)
        lb.hook = None; f.begin(); check('started again by hand, it reads', f.until('ok')['count'] == 6000 and f.right())
        f.conf('1.11.0'); time.sleep(.2); n = len(lb.log); time.sleep(f.hour * 1.5); check('back to a release before 1.12: it asks nothing any more, but still answers', len(lb.log) == n and f.state()['state'] == 'ok' and f.right())
    finally: s.end(); f and f.end()

def export():
    nav, lb = Navidrome(30), ListenBrainz(some_plays(25000, 4)); s = Story(nav, lb, fast=30).start(); found = []
    try:
        s.begin(); r = s.until('waiting')
        check('25,000 plays: it doesn\'t page through them, it waits for the export', r['state'] == 'waiting' and r['need'] == 'export' and r['count'] == 25000 and r['done'] == 0 and r['note'] == '' and not lb.asked('/listens?'), str(r))
        check('there is no file yet', s.call('GET', 'plays')[::2] == (404, {'error': 'none'})); time.sleep(s.hour * 1.3)
        check('waiting asks ListenBrainz nothing, also after a restart', len(s.reads()) == 1 and s.restart().state()['state'] == 'waiting' and len(s.reads()) == 1)
        check('a start without the export changes nothing', s.begin()[2]['state'] == 'waiting' and len(s.reads()) == 1)
        lb.make_export(lb.plays[:-40]); lb.cuts = 1                      # forty plays since the copy was made; the first download is cut
        def hook(path, h):
            if 'download' in path or 'delete' in path or 'listens' in path: found.extend(s.leaks(TOKEN)); len(s.jobs()) == 1 or found.append('no job seen')
        lb.hook = hook; n = len(lb.log); c, _, r = s.begin(export=41, token=TOKEN); check('the export is handed over', c == 200 and r['state'] == 'reading' and TOKEN not in json.dumps(r)); r = s.until('ok', 40)
        check('the first download was cut, the second one is read: every play, decimal seconds and the newest forty included', r['state'] == 'ok' and s.right() and r['count'] == 25000 and not r['partial'] and len(lb.asked('/download')) == 2, str(r)[:220])
        check('the export is deleted at ListenBrainz when all is done', lb.deleted == [41] and lb.log[-1][2] == '/1/export/41/delete')
        check('the token went only where it was needed', {x[2] for x in lb.log if TOKEN in x[3]} == {'/1/export/41/download', '/1/export/41/delete'} and not any(TOKEN in x[2] for x in lb.log))
        check('and it was never in a file, the log, a command line or an environment', not found and not s.leaks(TOKEN), str(found)[:200])
        check('nothing is left of the archive', s.files() == ['history.db', 'plays.json.gz', 'state.json'], str(s.files()))
        lb.hook = None; p = lb.plays[:-1] + [(lb.times[-1] + 5, 'd' * 32, 'New', 'Song', 'After', 1000)]; lb.set(p + [(lb.times[-1] + 9, 'e' * 32, 'New', 'Song', 'After', 1000)])
        check('from then on, hourly pages only', wait(lambda: s.state()['count'] == 25001, 10) and s.right() and len(lb.asked('/download')) == 2)
        s.kill()
    finally: s.end()

def bad_export():
    nav, lb = Navidrome(15), ListenBrainz(some_plays(10800, 4)); s = Story(nav, lb, fast=15).start()             # an hour is 4 seconds
    # It fails, and there is nothing yet: then it waits for another export at once, and says why. That one is taken when the hour is over.
    failed = lambda: wait(lambda: (lambda x: x if x['state'] == 'waiting' and x['need'] == 'export' and x['rev'] == '' and x['note'] else None)(s.state()), 9) or s.state()
    again = lambda n=41, token=TOKEN: wait(lambda: s.begin(export=n, token=token)[2].get('taken'), 8, .1)
    try:
        s.begin(); s.until('waiting'); lb.export_user = 'Somebody'; lb.make_export()
        s.begin(export=41, token=TOKEN); r = failed(); check('an export of another ListenBrainz user is not used', 'another ListenBrainz user' in r['note'] and lb.deleted == [], r['note'])
        n = len(lb.asked('/download')); c = s.begin(export=41, token=TOKEN)[2]; time.sleep(.3)
        check('handed over again at once: not a second reading within the hour, and the answer says that it wasn\'t taken and is still needed', c['state'] == 'waiting' and c['taken'] is False and c['need'] == 'export' and len(lb.asked('/download')) == n)
        lb.export_user = 'modren'; lb.make_export(); lb.zip = lb.zip[:len(lb.zip) // 2] + bytes(3000) + lb.zip[len(lb.zip) // 2 + 3000:]; again(); r = failed()
        check('a damaged archive is noticed', 'didn\'t arrive whole' in r['note'] and s.files() == ['state.json'], r['note'])
        lb.make_export(); lb.cuts = 9; n = len(lb.asked('/download')); again(); r = failed(); check('a download that is cut every time: three tries, then later', len(lb.asked('/download')) - n == 3 and 'whole' in r['note'], r['note']); lb.cuts = 0
        again(42); r = failed(); check('an export that isn\'t there', 'didn\'t hand over' in r['note'], r['note'])
        again(41, 'wrong-token-0000'); r = failed(); check('a token ListenBrainz refuses', 'didn\'t hand over' in r['note'], r['note'])
        check('none of it reached a file or the log', not s.leaks(TOKEN) and not s.leaks('wrong-token')); again(); r = s.until('ok')
        check('and with a good one it works', s.right() and r['count'] == 10800 and not r['partial'] and r['note'] == '' and lb.deleted == [41])
    finally: s.end()

def three_days():
    nav, lb = Navidrome(1440), ListenBrainz(some_plays(12500, 8)); s = Story(nav, lb, fast=1440).start()       # a day is a second
    try:
        s.begin(); t = time.time(); s.until('waiting'); time.sleep(1); s.restart(); time.sleep(.8)
        check('two days without the export, and a restart in between: still waiting', s.state()['state'] == 'waiting' and not lb.asked('/listens?')); r = s.until('ok'); took = lb.asked('/listens?')[0] - t; got = s.plays(); truth = lb.truth()
        check('three days: it reads the newest 10,000 by itself and says that it isn\'t all', 2.9 < took < 9 and r['partial'] is True and 10000 <= r['count'] <= 11000 and got == truth[-len(got):], f"{r['count']} plays after {took:.1f} s, {len(lb.asked('/listens?'))} pages")
        # Slower from here on: an hour is 2 seconds
        s.kill(); s.fast, s.hour = 6, 10; nav.window = 20 / 360; s.saved(read=time.time()); s.start(); lb.make_export(); check('it still asks for the export', s.state()['need'] == 'export' and s.state()['state'] == 'ok')
        t = time.time(); r = s.begin(export=41, token=TOKEN)[2]; check('it is taken, although the pages were read less than an hour ago', r['taken'] is True and r['state'] == 'reading' and r['need'] == '' and r['rev'] != '', str(r)[:200])
        r = wait(lambda: (lambda x: x if not x['partial'] else None)(s.state()), 9); check('and the rest is filled in at once', bool(r) and time.time() - t < 9 and s.right() and r['count'] == 12500 and r['need'] == '' and s.until('ok')['state'] == 'ok', str(r)[:160])
        r = s.begin(export=41, token=TOKEN)[2]; check('one that isn\'t needed is not taken', r['taken'] is False and r['need'] == '' and r['state'] == 'ok')
        # The database is damaged, the file for the devices is whole. A day is a second again.
        s.kill(); s.change('history.db', lambda d: d[:90000] + os.urandom(9000) + d[99000:]); s.fast, s.hour = 1440, 60 / 1440; nav.window = 20 / 86400; n = len(lb.asked('/listens?')); s.start(); r = s.until('waiting'); time.sleep(4.5); q = s.state()
        check('the database is damaged: five days without an export, and the whole file isn\'t given up for the newest 10,000', r['need'] == 'export' and q['need'] == 'export' and q['state'] in ('waiting', 'reading') and s.right() and len(lb.asked('/listens?')) == n, str(q)[:200])
        lb.deleted.clear(); lb.set(lb.plays + [(lb.times[-1] + 9, 'f' * 32, 'N', 'S', 'A', 5000)]); s.kill(); s.fast, s.hour = 60, 1; s.start(); wait(lambda: s.state()['need'] == 'export'); s.begin(export=41, token=TOKEN); check('and with the export it goes on', wait(s.right, 15) and s.until('ok')['count'] == 12501)
        lb.offset = -12400; s.rounds(4); lb.offset = 0; r = s.rounds(3); check('ListenBrainz counts 101 plays for a few hours: nothing is lost', s.right() and r['count'] == 12501 and not r['partial'] and r['note'] == '' and r['state'] == 'ok', str(r)[:200])
    finally: s.end()

def killed(stages):
    """kill -9 at one stage after another: of the whole program or of the job alone (as the system does when memory runs out)."""
    big = some_plays(10500, 9); small = some_plays(3500, 9)
    for name, who in stages:
      for attempt in range(4):                                 # a short stage can be over before it is seen: once more, then
        nav = Navidrome(30); lb = ListenBrainz(small if name in ('count', 'page 2', 'refresh') else big); s = Story(nav, lb, fast=20).start(); hit = threading.Event()
        def kill():
            if hit.is_set(): return
            hit.set(); [os.kill(x, signal.SIGKILL) for x in s.jobs()] if who == 'job' else s.p.send_signal(signal.SIGKILL)
        def hook(path, h, n=[0]):
            if name == 'count' and path.endswith('listen-count') or name == 'refresh' and s_ready.is_set() and path.endswith('/listens') or name == 'delete' and path.endswith('/delete'): kill()
            if name == 'page 2' and path.endswith('/listens'): n[0] += 1; n[0] == 2 and kill()
            if name == 'download' and path.endswith('/download') and not hit.is_set(): h.send_response(200); h.send_header('Content-Length', str(len(lb.zip))); h.end_headers(); h.wfile.write(lb.zip[:300000]); h.wfile.flush(); time.sleep(.2); kill(); return True
        s_ready = threading.Event(); lb.hook = hook; watch = {'import': 'done', 'build': 'plays.json.gz.new', 'state': 'state.json.new'}.get(name)
        def look():
            while not hit.is_set() and s.p.poll() is None:
                if s.state().get('done') if name == 'import' else os.path.exists(s.dir + '/' + watch): kill()
        try:
            s.begin(); times = []
            if lb.plays is not small and len(lb.plays) > 10000:
                s.until('waiting'); lb.make_export()
                if watch: s_ready.set(); threading.Thread(target=look, daemon=True).start()
                s.begin(export=41, token=TOKEN)
            elif name == 'refresh': s.until('ok'); old = lb.truth(); s_ready.set(); lb.set(lb.plays[:-5] + [(lb.times[-1] + 9, 'f' * 32, 'N', 'S', 'A', 5000)])
            ok = wait(lambda: hit.is_set() or watch and s.state().get('state') == 'ok', 30) and hit.is_set(); at = time.time(); time.sleep(.1); leak = s.leaks(TOKEN) if who == 'job' else [f for f in glob.glob(s.root + '/**', recursive=True) if os.path.isfile(f) and TOKEN.encode() in open(f, 'rb').read()]
            if not ok and attempt < 3: continue
            if who == 'all': s.p.wait()
            due = json.load(open(s.dir + '/state.json')); due = due['next'] if due['state'] != 'waiting' else 0      # what the program had written down (while it waits, only the next export starts it)
            if who == 'all': time.sleep(.15); s.start()
            r = s.state(); early = time.time() < max(x for x in s.reads() if x <= at) + s.hour
            if name == 'refresh': fine = r['state'] == 'ok' and s.plays() == old
            elif name == 'delete': fine = r['state'] == 'ok' and r['at'] > 1e9
            elif name in ('build', 'state'): fine = True
            else: fine = not early or r['state'] == ('waiting' if name in ('download', 'import') else 'failed') and ('interrupted' in r['note'] or 'unexpectedly' in r['note']) and r['rev'] == ''
            if name in ('count', 'page 2', 'refresh'): end = wait(lambda: (lambda x: x if x['state'] == 'ok' and x['rev'] and x['note'] == '' and s.right() else None)(s.state()), 12, .1)
            else:
                again = wait(lambda: (lambda x: x if x['state'] in ('waiting', 'ok') else None)(s.state()), 12, .05)
                if again and again['state'] == 'waiting': wait(lambda: s.begin(export=41, token=TOKEN)[2].get('taken'), 9, .1)
                end = wait(lambda: (lambda x: x if x['state'] == 'ok' and x['rev'] and s.right() else None)(s.state()), 20, .1)
            # Not a moment before the time on the disk, and that is an hour after the last one (less what the job needs to get going on a
            # busy machine). At "state" the reading that was killed may not have begun yet.
            wait(lambda: s.reads()[-1] > at + .1, 10); first = min([x for x in s.reads() if x > at + .1] or [0]); pause = first - max(x for x in s.reads() if x <= at); quiet = first >= due - .02 and pause >= s.hour - 1 or name == 'state' and len(lb.asked('/download')) == 1
            left = wait(lambda: s.files() == ['history.db', 'plays.json.gz', 'state.json'], 3)
            check(f'kill -9 of the {"program" if who == "all" else "job"} at "{name}": nothing read again within the hour ({s.hour:.0f} s here), then complete and right', ok and quiet and fine and bool(end) and bool(left) and not leak, f"then: {r['state']}, {r['note'][:40]!r}; {pause:.1f} s to the next reading" + ('' if ok and quiet and fine and end and left and not leak else f' hit={ok} quiet={quiet} fine={fine} end={end} files={s.files()} leak={leak} {[x[2] for x in lb.log[-6:]]}'))
            break
        finally: s.end()

def faults():
    nav, lb = Navidrome(60), ListenBrainz(some_plays(2500, 11)); s = Story(nav, lb, fast=60).start()           # an hour is a second
    dumb = ListenBrainz(some_plays(300)); dumb.mode = 'hang'; h = Story(Navidrome(20), dumb, fast=20).start(); h.begin()
    try:
        for mode, label in (('down', 'answers 503'), ('429', 'answers 429'), ('html', 'answers with a page'), ('odd', 'answers something else')):
            lb.mode = mode; n = len(s.reads()); s.begin(); r = s.until('failed'); n = len(s.reads()) - n; lb.mode = ''; ok = s.until('ok')
            check(f'ListenBrainz {label} at the first read: it says so, and an hour later it works', r['state'] == 'failed' and 'tries again within the hour' in r['note'] and ('ListenBrainz' in r['note'] or mode == 'odd') and n <= 3 and ok['state'] == 'ok' and ok['note'] == '' and s.right(), r['note']); s.call('POST', 'stop')
        s.begin(); s.until('ok'); rev = s.state()['rev']; lb.mode = 'down'; r = wait(lambda: (lambda x: x if x['note'] else None)(s.state()), 8); lb.set(lb.plays + [(lb.times[-1] + 9, 'f' * 32, 'N', 'S', 'A', 5000)])
        check('ListenBrainz down at an hourly look: the history stays, with a note', r and r['state'] == 'ok' and r['rev'] == rev and r['count'] == 2500 and 'isn\'t answering' in r['note'], str(r)[:200])
        lb.mode = ''; check('and the note goes when it is back', wait(lambda: s.state()['note'] == '' and s.right(), 10))
        lb.server_close(); lb.shutdown(); r = wait(lambda: (lambda x: x if x['note'] else None)(s.state()), 8); check('no connection at all: the same', r and r['state'] == 'ok', r and r['note'])
        lb = s.lb = ListenBrainz(lb.plays); s.restart()
        # Answers with a user's plays missing
        lb.hook = lambda path, h: path.endswith('/listens') and (lb.say(h, {'payload': {'count': 0, 'listens': [], 'oldest_listen_ts': 0, 'latest_listen_ts': 0}}) or True); lb.offset = 1; r = wait(lambda: (lambda x: x if x['note'] else None)(s.state()), 8)
        check('an empty page from a user with plays is not believed', r and r['state'] == 'ok' and s.right(), r and r['note']); lb.hook = None; lb.offset = 0; s.call('POST', 'stop')
        # A name ListenBrainz doesn't know
        n = len(lb.log); s.begin('Nobody Here'); r = s.until('failed'); time.sleep(3.2)
        check('a name ListenBrainz doesn\'t know: said plainly, and not asked again every hour', r['note'].startswith('ListenBrainz doesn\'t know the user "Nobody Here".') and len(lb.log) == n + 1, r['note'])
        s.begin('Modren'); check('the right name afterwards starts at once', s.until('ok')['user'] == 'Modren' and s.right())
        r = h.until('failed', 30); dumb.mode = ''; check('ListenBrainz takes the question and never answers: the same', 'isn\'t answering' in r['note'] and h.until('ok')['state'] == 'ok' and h.right(), r['note'])
        lb.user = 'Renamed'; r = s.note(); check('the name disappears at ListenBrainz: said, the history stays, and it asks again within the hour', 'doesn\'t know' in r['note'] and 'within the hour' in r['note'] and r['state'] == 'ok' and r['count'] == 2501 and len(s.plays()) == 2501, r['note'])
        lb.user = 'Modren'; lb.set(lb.plays[:-1]); check('it is back: so is everything else', wait(lambda: s.right() and s.state()['note'] == '', 6))
    finally: s.end(); h.end()

def damage():
    nav, lb = Navidrome(60), ListenBrainz(some_plays(2500, 12)); s = Story(nav, lb, fast=60).start(); b = f = None
    try:
        s.begin(); s.until('ok')
        hurt = s.change
        for label, how in (('junk in the middle', lambda d: d[:5000] + os.urandom(30000) + d[35000:]), ('cut in half', lambda d: d[:len(d) // 2]), ('empty', lambda d: b''), ('not a database', lambda d: b'<html>' * 900)):
            rev = s.state()['rev']; hurt('history.db', how); mid = s.right(); r = wait(lambda: (lambda x: x if x['rev'] != rev else None)(s.state()), 8)
            check(f'the database is {label}: read again at the next hour, the devices notice nothing', mid and r and r['state'] == 'ok' and s.right() and wait(lambda: s.files() == ['history.db', 'plays.json.gz', 'state.json'], 3), f'{mid} {s.files()} {str(r)[:120]}')
        for label, how in (('cut', lambda d: d[:9]), ('junk', lambda d: os.urandom(4000)), ('empty', lambda d: b'')):
            hurt('plays.json.gz', how); a = s.call('GET', 'plays')[::2]; r = s.state(); check(f'the file is damaged ({label}): not handed out, said, and made again without a new reading', a == (404, {'error': 'none'}) and (r['rev'] == '' and (r['state'] == 'failed' and r['note'] != '' or r['state'] == 'reading') or s.right()) and wait(lambda: s.right(), 8), str(r)[:160])   # "reading": the damage came while it was being made again
        os.remove(s.dir + '/plays.json.gz'); check('the file is gone: made again', wait(lambda: s.right(), 8)); os.remove(s.dir + '/history.db'); check('the database is gone: read again', wait(lambda: os.path.exists(s.dir + '/history.db'), 8) and s.right())
        for label, text in (('cut', '{"owner": "da'), ('empty', ''), ('another list', '[1]'), ('of another kind', '{"owner": "dan", "user": "Modren", "next": "soon"}')):
            s.kill(); open(s.dir + '/state.json', 'w').write(text); s.start(); rev = s.state()['rev']
            check(f'state.json is damaged ({label}): the database knows whose history it is, so it stays, and the file when it was made', s.state()['state'] == 'ok' and s.state()['at'] > 1e9 and s.right() and rev and s.call('GET', 'plays', 'eva:other')[0] == 403 and s.saved()['owner'] == 'dan')
        lb.set(lb.plays[:-1]); check('and it goes on from there', wait(s.right, 8))
        s.kill(); os.rename(s.dir + '/state.json', s.dir + '/hidden'); os.mkdir(s.dir + '/state.json'); s.start(); r = s.state(); a = s.call('GET', 'plays')[0], s.begin()[0], s.call('POST', 'stop', 'eva:other')[0]
        check('state.json can\'t be read at all: it runs, says so, deletes nothing and gives nothing away', r['state'] == 'failed' and 'can\'t open' in r['note'] and r['user'] == r['rev'] == '' and r['count'] == 0 and a == (404, 507, 403) and 'history.db' in s.files() and s.p.poll() is None, r['note'])
        os.rmdir(s.dir + '/state.json'); os.rename(s.dir + '/hidden', s.dir + '/state.json'); check('it can be read again: back within the hour, without a restart', wait(s.right, 6) and s.until('ok')['state'] == 'ok')
        s.kill(); open(s.dir + '/state.json', 'w').write('{"owner": "da'); s.change('history.db', lambda d: d[:5000]); s.start(); check('state.json and the database are both damaged: nobody knows whose it was, so nothing is left for anybody else to read', s.state()['state'] == 'off' and s.files() == [] and s.call('GET', 'plays', 'eva:other')[0] == 404 and s.begin()[0] == 200 and s.until('ok')['state'] == 'ok' and s.right())
        for label, ahead in (('30 years', 1e9), ('two days', 48 * s.hour)):
            s.kill(); s.saved(next=time.time() + ahead); s.start(); n = len(s.reads()); check(f'the clock was {label} ahead for a while: it carries on after an hour', wait(lambda: len(s.reads()) > n, 4))
        # Tables of another release, and what a database without a number would do
        import sqlite3
        for label, sql in (('a later release', 'pragma user_version = 2'), ('no number', 'pragma user_version = 0'), ('one column more', 'alter table play add column skipped int'), ('a table named otherwise', 'alter table song rename to track'), ('a note missing', "delete from meta where k = 'seen'")):
            s.kill(); d = sqlite3.connect(s.dir + '/history.db'); d.executescript(sql); d.commit(); d.close(); s.start(); rev, mid = s.state()['rev'], s.right(); lb.set(lb.plays[:-1])
            check(f'the database is of {label}: made again, and the old file is there until then', mid and rev and wait(s.right, 8) and s.state()['rev'] != rev and s.until('ok')['note'] == '')
        # The database is whole and the file for the devices can't be made
        s.call('POST', 'stop'); os.mkdir(s.dir + '/plays.json.gz.new'); s.begin(); r = s.note(); n = len(lb.asked('/listens?'))
        check('no file, no "ok": the state is "failed" and says why, in plain words', r['state'] == 'failed' and r['rev'] == '' and r['note'].startswith('Something unexpected came back.') and 'history.db' in s.files(), r['note'])
        os.rmdir(s.dir + '/plays.json.gz.new'); check('an hour later it is made, without reading anything again', s.until('ok')['note'] == '' and s.right() and len(lb.asked('/listens?')) == n); s.end()

        # More than 10,000 plays, and the database is lost: the export is needed again, and the devices keep what there is.
        lb = ListenBrainz(some_plays(10300, 13)); b = Story(nav, lb, fast=60).start(); b.begin(); b.until('waiting'); lb.make_export(); b.begin(export=41, token=TOKEN); b.until('ok'); open(b.dir + '/history.db', 'wb').write(b'x'); r = b.until('waiting'); n = len(lb.asked('/listens?')); time.sleep(1.5)
        check('a large history loses its database: it asks for the export, the file is still there', r['need'] == 'export' and r['rev'] and b.right() and len(lb.asked('/listens?')) == n, str(r)[:200]); b.end()

        # No room. A limit on the size of any file stands for a full disk; it can be set on the running program.
        lb = ListenBrainz(some_plays(6000, 14)); f = Story(nav, lb, fast=30).start(limit=200000); limit = lambda n: resource.prlimit(f.p.pid, resource.RLIMIT_FSIZE, (n, resource.RLIM_INFINITY)); f.begin(); r = f.until('failed')
        check('no room in the middle of a reading: it says so and leaves nothing behind', 'its disk is full' in r['note'] and f.files() == ['state.json'], f"{r['note']} {f.files()}")
        n = len(f.reads()); limit(resource.RLIM_INFINITY); check('room again: an hour later it works', f.until('ok')['state'] == 'ok' and f.right() and len(f.reads()) == n + 1)
        limit(10); n = len(lb.log); time.sleep(f.hour * 1.6); r = f.state(); m = len(lb.log); check('not even the time of the next look can be written: then nothing is asked, the history stays', m <= n + 1 and r['state'] == 'ok' and 'disk is full' in r['note'] and f.right(), f"{m - n} questions, {r['note']}")
        c = f.call('POST', 'stop')[0]; check('stop and delete work without room', c == 200 and f.files() == [] and f.state()['state'] == 'off'); n = len(lb.log); c = f.begin(); time.sleep(.3); check('a start without room is refused, and nothing is asked', c[::2] == (507, {'error': 'storage'}) and len(lb.log) == n and f.state()['state'] == 'off' and wait(lambda: f.files() == [], 2), f'{c[2]} {len(lb.log) - n} questions, {f.files()}')
        f.kill()
        if os.geteuid() == 0 and subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=60m', 'none', f.dir], stderr=subprocess.DEVNULL).returncode == 0:
            f.start(); h = f.call('GET', 'health', None)[2]; n = len(lb.log); f.begin(); r = f.until('failed'); check('a disk with less than 100 MB free: health says so, and it doesn\'t begin', h['store'] is False and 'disk is full' in r['note'] and len(lb.log) == n, r['note'])
        else: print('  (not run: a nearly full disk; needs root and mount)')
    finally: s.end(); b and b.end(); f and f.end()

def names():
    """Another ListenBrainz name, and a disk that is full at the wrong moment: a history that is there is not given up for either."""
    nav, lb = Navidrome(60), ListenBrainz(some_plays(2500, 21)); s = Story(nav, lb, fast=60).start(); p = None
    same = lambda: (lambda x: x['rev'] == rev and x['user'] == 'Modren' and x['newest'] == lb.times[-1] and s.right() and s.files() == ['history.db', 'plays.json.gz', 'state.json'])(s.state())
    try:
        s.begin(); rev = s.until('ok')['rev']
        r = s.begin('Modrem')[2]; mid = same(); q = s.note(); check('a name that ListenBrainz doesn\'t know: the old history stays as it was, with a note', r['state'] == 'reading' and mid and same() and q['state'] == 'ok' and q['note'] == 'ListenBrainz doesn\'t know the user "Modrem". The history of "Modren" stays as it was.', q['note'])
        s.rounds(2); check('and it goes on being kept up to date', s.state()['note'] == '' and lb.log[-1][2] == '/1/user/Modren/listen-count')
        lb.mode = 'down'; s.begin('Someone'); q = s.note(); lb.mode = ''; check('ListenBrainz isn\'t there to ask: the same', same() and 'isn\'t answering' in q['note'] and 'stays as it was' in q['note'], q['note'])
        s.full(); a = s.begin('Someone')[::2]; b = s.state()['state']; s.full(False); check('no room when another name is wanted: 507, and nothing has changed', a == (507, {'error': 'storage'}) and b == 'ok' and same(), str(a))
        # The answer about the new name takes a while. In that time everything is still the old one's.
        go = threading.Event(); old, new = lb.plays, some_plays(1200, 22)
        def hook(path, h):
            if path == '/1/user/Someone/listen-count': seen.append((s.state(), s.right())); go.set(); lb.user = 'Someone'; lb.set(new)
        seen = []; lb.hook = hook; s.begin('Someone'); go.wait(9); r = s.until('ok'); lb.hook = None
        check('a name it knows: the old history is there until ListenBrainz has answered, then the new one takes its place', seen[0][0]['rev'] == rev and seen[0][0]['user'] == 'Modren' and seen[0][1] and r['user'] == 'Someone' and r['count'] == 1200 and s.right() and len(seen) == 2, str(r)[:160])
        # Killed after the new name was written down and before the old files were deleted
        s.kill(); s.saved(user='Modren', state='reading', next=0); lb.user = 'Modren'; lb.set(old); s.start(); r = s.state(); a = s.call('GET', 'plays')[0]; check('killed in between: nobody gets the old history under the new name', (a == 404 and r['rev'] == '' or s.right()) and s.until('ok')['user'] == 'Modren' and wait(s.right, 9), f"{r['state']}, plays {a}")
        # Up to here with a history of its own that is complete; the export of a large one meets a full disk.
        s.end(); lb = ListenBrainz(some_plays(12200, 23)); p = Story(nav, lb, fast=1440).start(); p.begin(); p.until('waiting'); p.until('ok'); p.kill(); p.fast, p.hour = 30, 2; p.start(); lb.make_export(); r = p.state(); held = p.plays()
        p.full(); a = p.begin(export=41, token=TOKEN)[::2]; q = p.state(); f = p.files(); check('an export is handed over and there is no room: 507, and the history that was there is still there', r['partial'] and a == (507, {'error': 'storage'}) and q['rev'] == r['rev'] and q['state'] == 'ok' and q['need'] == 'export' and p.plays() == held and f == ['history.db', 'plays.json.gz', 'state.json'], f'{a} {q["state"]} {f}')
        p.full(False); r = p.begin(export=41, token=TOKEN)[2]; check('room again: it is taken and read', r['taken'] is True and wait(p.right, 15))
    finally: s.end(); p and p.end()

def count():
    """Is it all there? Compared with ListenBrainz's own count, which can itself be wrong for days."""
    nav, lb = Navidrome(60), ListenBrainz(some_plays(2500, 24)); s = Story(nav, lb, fast=60).start(); b = d = None
    old = older
    try:
        lb.offset = 700; s.begin(); s.until('ok'); n = len(lb.asked('/listens?')); r = s.rounds(4); check('its count is wrong from the start: read once, and that is that', s.right() and len(lb.asked('/listens?')) == n and r['note'] == '' and not r['partial'], f'{n} pages')
        lb.offset = 0; r = s.rounds(4); check('the count is put right: looked at once more, nothing else', s.right() and not r['partial'] and len(lb.asked('/listens?')) == n + 1, f"{len(lb.asked('/listens?')) - n} pages")
        s.call('POST', 'stop'); s.begin(); s.until('ok'); lb.set(lb.plays + old(lb, 1500)); check('1,500 old plays are added at ListenBrainz (an import from elsewhere): there after two rounds', wait(s.right, 9) and not s.state()['partial'])
        pages = len(lb.asked('/listens?')); lb.set(lb.plays[1500:]); r = s.rounds(4); check('deleted there again on the same day: this count is looked at three times, everything is read again once a day at most', len(lb.asked('/listens?')) == pages + 3 and not r['partial'] and r['state'] == 'ok' and r['count'] == 4000)
        s.kill(); import sqlite3; c = sqlite3.connect(s.dir + '/history.db'); c.execute("update meta set v = v - ? where k = 'again'", (24 * s.hour,)); c.commit(); c.close(); s.start(); check('and the next day it is right', wait(s.right, 6) and s.state()['count'] == 2500)
        # One round of nonsense
        p = lb.plays; rev = s.state()['rev']; n = len(s.reads()); lb.set([]); r = s.note(); lb.set(p); check('ListenBrainz says "no plays" once: not believed', r['state'] == 'ok' and 'far fewer' in r['note'] and r['rev'] == rev and s.right(), r['note']); s.rounds(2); check('it is itself again: nothing was lost', wait(lambda: s.state()['note'] == '', 5) and s.right())
        lb.set(p[:300]); check('far fewer, and it says so twice: then it is true', wait(lambda: s.state()['count'] == 300, 9) and s.right() and s.until('ok')['note'] == '')
        lb.hook = lambda path, h, k=[]: path.endswith('/listens') and (k.append(1) or len(k) == 3) and (lb.say(h, {'payload': {'count': 0, 'listens': [], 'oldest_listen_ts': 0, 'latest_listen_ts': 0}}) or True)
        s.call('POST', 'stop'); lb.set(some_plays(6000, 25)); s.begin(); r = s.note(); lb.hook = None; check('an empty page in the middle of a reading is not the end of it', r['state'] == 'failed' and 'didn\'t send the whole history' in r['note'] and s.until('ok')['count'] == 6000 and s.right(), r['note'])
        # More than 10,000
        lb = ListenBrainz(some_plays(10300, 26)); b = Story(nav, lb, fast=60).start(); b.begin(); b.until('waiting'); lb.make_export(); b.begin(export=41, token=TOKEN); rev = b.until('ok')['rev']
        lb.offset = 400; r = wait(lambda: (lambda x: x if x['partial'] else None)(b.state()), 9); check('a large history lacks 400 plays: it says so after two rounds and asks for a new export', r and r['need'] == 'export' and r['state'] == 'ok' and r['rev'] != rev and b.right() and not lb.asked('&max_ts'), str(r)[:200])
        lb.offset = 0; r = wait(lambda: (lambda x: x if not x['partial'] else None)(b.state()), 9); check('it was only the count: no export needed any more', r and r['need'] == '' and b.right())
        lb.set(lb.plays + old(lb, 900)); wait(lambda: b.state()['need'] == 'export', 9); lb.make_export(); lb.deleted.clear(); r = b.begin(export=41, token=TOKEN)[2]; check('900 really were added: the export brings them', r['taken'] is True and wait(b.right, 15) and wait(lambda: not b.state()['partial'], 5)); b.end()
        # Plays that can't be read
        lb = ListenBrainz(some_plays(3000, 27)); d = Story(nav, lb, fast=60).start(); sick = {lb.plays[k][:2] for k in (5, 1000, 2990)}; lb.poor = lambda p: p[:2] in sick; d.begin(); r = d.until('ok'); truth = [x for p, x in zip(lb.plays, [(t, a, s_, al, round(ms / 1000)) for t, _, a, s_, al, ms in lb.plays]) if p[:2] not in sick]
        check('three plays out of 3,000 can\'t be read: the others are there', r['count'] == 2997 and r['note'] == '' and d.plays() == sorted(truth), str(r)[:120]); d.call('POST', 'stop')
        lb.poor = lambda p: p[0] % 20 == 0; t = time.time(); d.begin(); d.note(); wait(lambda: len([x for x in d.reads() if x > t]) >= 4, 20); q = [x for x in d.reads() if x > t][:4]; gaps = [y - x for x, y in zip(q, q[1:])]; r = d.note()
        check('one in twenty can\'t: it says so, and tries less and less often (1, 2, 4 hours)', 'can\'t read' in r['note'] and len(gaps) == 3 and gaps[0] >= .99 and gaps[1] >= 1.99 and gaps[2] >= 3.99 and gaps[0] < gaps[1] < gaps[2] and 'in 8 hours' in wait(lambda: (lambda x: x if 'in 8' in x['note'] else None)(d.state()), 5)['note'], ' '.join('%.1f' % g for g in gaps) + ' s, ' + r['note'])
    finally: s.end(); b and b.end(); d and d.end()

def calm():
    """Whoever switches it on and off, ListenBrainz hears little of it; and health and half-sent calls hold nobody up."""
    old = next((x for x in map(shutil.which, ('python3.9', 'python3.10', 'python3.11')) if x and subprocess.run([x, '-c', 'import sqlite3, ssl']).returncode == 0), PYTHON)
    nav, lb = Navidrome(), ListenBrainz(some_plays(1200, 28)); s = Story(nav, lb, fast=0, python=old); hang = ListenBrainz(some_plays(10)); hang.mode = 'hang'; h = Story(Navidrome(), hang, fast=0).start(); d = Story(nav, lb, fast=.5)
    raw = lambda s, b: (lambda c: (c.sendall(b), c.settimeout(9), c)[2])(socket.create_connection(('127.0.0.1', s.port)))
    def read(c):
        got = b''
        try:
            while x := c.recv(9999): got += x
        except OSError: pass
        return got
    try:
        t = time.time(); r = h.call('GET', 'health', None)[2]; a = time.time() - t; wait(lambda: hang.looks); t = time.time(); [h.call('GET', 'health', None) for _ in range(30)]
        check('ListenBrainz hangs: health answers at once, and says that it hasn\'t looked yet', a < 1 and time.time() - t < 3 and r['listenbrainz'] is None and r['age'] is None and r['program'], f'{a:.2f} s')
        s.start(); wait(lambda: lb.looks); lb.log.clear(); seen = []
        for i in range(5): s.begin(); seen.append(wait(lambda: (lambda x: x if x['state'] != 'reading' else None)(s.state()), 12)); s.call('POST', 'stop')
        q = [x[0] for x in lb.looks + lb.log]; gaps = [b - a for a, b in zip(q, q[1:])]; r = seen[-1]
        check('switched on and off five times in a minute: three readings an hour, then it waits and says so', [x['state'] for x in seen] == ['ok'] * 3 + ['failed'] * 2 and len(lb.asked('/listens?')) == 6 and 'several times' in r['note'] and 'within the hour' in r['note'], r['note'])
        check('and the pause between two questions holds from one reading to the next', min(gaps) > 1, ' '.join('%.2f' % g for g in gaps))
        lb.log.clear(); [s.begin('Name%d' % i) for i in range(40)]; r = s.note(); check('40 names in a row: only the last one is asked about', len(lb.log) == 1 and 'Name39' in r['note'], f'{len(lb.log)}'); s.call('POST', 'stop')
        # What anybody on the network can send
        t = time.time(); c = raw(s, b'POST /story/stop HTTP/1.1\r\nContent-Length: 900\r\n\r\n{'); time.sleep(1.5); c.sendall(b' '); r = read(c); took = time.time() - t
        check('half a body, and a byte now and then: two seconds in all', 1.9 < took < 3.5 and b' 401 ' in r, f'{took:.1f} s')
        r = [read(raw(s, b'GET /story/health HTTP/1.1\r\n' + x + b'\r\n')) for x in (b'X: ' + b'a' * 15000 + b'\r\n', b'X: ' + b'a' * 17000 + b'\r\n', b'X: a\r\n' * 90, b'X: a\r\n' * 110)]
        check('more than 16 KB or 100 lines of headers: refused', [b' 200 ' in x for x in r] == [True, False, True, False] and all(b' 431 ' in x or not x for x in r[1::2]), str([x[:12] for x in r]))
        n = [s.call('POST', 'start', None, b'[' * 4096)[0], s.call('POST', 'start', body=b'[' * 4096)[0]]; check('a thousand brackets: refused like any other nonsense, and nothing in the log', n == [401, 400] and 'RecursionError' not in open(s.log).read(), str(n))
        # "éva" and "ÉVA" are two users for Navidrome
        s.call('POST', 'start', 'éva:one', {'user': 'Modren'}); check('a name that differs in a capital É is somebody else', s.call('GET', 'state', 'éva:one')[0] == 200 and s.call('GET', 'state', 'ÉVA:two')[2] == {'error': 'other-user', 'admin': False} and s.call('POST', 'stop', 'ÉVA:two')[0] == 403)
        # Somebody tries wrong passwords for "dan" all the time. Here 25 seconds are 0.8, and five minutes 10 seconds.
        nav = d.nav = Navidrome(.5); nav.window = 25 / 30; d.conf('1.12.0'); d.start(); d.state(); [d.call('GET', 'state', 'dan:secret', salt='mine')]; [d.call('GET', 'state', 'eva:other', salt='f%d' % i) for i in range(320)]; going = [True]; codes = []
        def attack(i):
            k = 0
            while going[0]: k += 1; codes.append(d.call('GET', 'state', 'dan:no%d-%d' % (i, k))[0]); time.sleep(.02)
        ts = [threading.Thread(target=attack, args=(i,)) for i in range(3)]; time.sleep(9); [t.start() for t in ts]; time.sleep(1.5); mine = [d.call('GET', 'state', 'dan:secret', salt='mine')[0] == 200]; new = []
        for i in range(12): mine.append(wait(lambda: d.call('GET', 'state', 'dan:secret', salt='mine')[0] == 200, 2)); new.append(d.call('GET', 'state', 'dan:secret', salt='new%d' % i)[0]); time.sleep(.1)
        check('wrong passwords for the owner\'s name all the time: a device that was let in before still gets in, also after 320 sign-ins of somebody else', all(mine), f'new sign-ins meanwhile: {sorted(set(new))}, {len(codes)} wrong ones')
        nav.users['dan'] = ('changed', True); time.sleep(10.2); [(d.call('GET', 'state', 'dan:secret', salt='mine'), time.sleep(.05)) for _ in range(40)]; going[0] = False; [t.join() for t in ts]
        no = [x[0] for x in nav.pings('dan') if x[3]['s'] not in ('mine',) and not x[3]['s'].startswith('new') or x[0] > time.time() - 2.5]; most = max(sum(1 for y in no if x <= y < x + 25 / 30) for x in no)
        check('and Navidrome never gets more than 4 wrong ones in 25 seconds, so it never locks the music out', most <= 4 and len(no) > 10, f'{most} at most, {len(no)} in all')
    finally: s.end(); h.end(); d.end()

def copies():
    """Exports that aren't the whole history, that come at a bad moment, or too often. An hour is a second."""
    nav, lb = Navidrome(60), ListenBrainz(some_plays(10300, 31)); s = Story(nav, lb, fast=60).start(); d = Story(nav, lb, fast=1)
    give = lambda n: (setattr(lb, 'number', n), lb.deleted.clear(), wait(lambda: s.begin(export=n, token=TOKEN)[2].get('taken'), 6, .05), wait(lambda: s.state()['state'] != 'reading' and lb.deleted, 12), s.state())[-1]
    try:
        lb.make_export(); lb.set(lb.plays + older(lb, 300)); s.begin(); s.until('waiting'); r = give(41)
        check('the export was made before 300 older plays were imported: it isn\'t taken for the whole history', r['state'] == 'ok' and r['partial'] is True and r['need'] == 'export' and r['count'] == 10300, str(r)[:200])
        r = give(41), give(40); check('the same export once more, or one made before it, proves nothing', all(x['partial'] is True and x['need'] == 'export' for x in r))
        time.sleep(s.hour); lb.number = 42; at = threading.Event(); lb.hook = lambda path, h: '/download' in path and (at.set() or time.sleep(.5)); a = s.begin(export=42, token=TOKEN)[2]; at.wait(5); s.begin('Nobody'); r = s.begin()[2]; lb.hook = None
        check('another name is typed while an export is being read, and taken back: it says that the reading was interrupted, and that the export is still needed', a['taken'] is True and at.is_set() and (r['state'], r['need'], r['user']) == ('ok', 'export', 'Modren') and r['note'].startswith('The reading was interrupted.'), str(r)[-200:])
        r = give(43); n = s.rounds(3); check('a second one leaves the same difference: then the count is wrong, and that is that', r['partial'] is False and r['need'] == '' and n['rev'] == r['rev'] and n['note'] == '', str(r)[:200])
        lb.set(lb.plays + older(lb, 400, 1000)); r = wait(lambda: (lambda x: x if x['partial'] else None)(s.state()), 9); check('400 more are imported: noticed all the same', r and r['need'] == 'export')
        held = s.plays(); lb.make_export(lb.plays[900:]); r = give(44); check('an old copy with fewer plays than there are here takes none away, and is not left at ListenBrainz to be found again', s.plays() == held and r['state'] == 'ok' and r['need'] == 'export' and 'fewer plays' in r['note'] and lb.deleted == [44], r['note'])
        # ListenBrainz says "no plays" in an hourly round, and right after it the app hands over the export it was asked for
        time.sleep(s.hour); p = lb.plays; lb.set([]); r = wait(lambda: (lambda x: x if 'far fewer' in x['note'] else None)(s.state()), 8); t = time.time(); c = s.begin(export=44, token=TOKEN)[2]; wait(lambda: not s.state()['state'] == 'reading', 5); took = time.time() - t; n = s.state(); a = s.plays(); lb.set(p)
        check('"no plays" twice, but only one of them in an hourly round: not believed', r and r['need'] == 'export' and c['taken'] is True and n['count'] == len(held) and a == held and 'far fewer' in n['note'], f"{n['count']} plays, {took:.2f} s after the first time")
        # The export comes together with another name, and ListenBrainz takes its time over that name
        wait(lambda: s.state()['note'] == '', 9); lb.make_export(); lb.number = 45; go = threading.Event(); lb.hook = lambda path, h: '/Nobody/' in path and go.wait(9) and False
        c = s.begin('Nobody', export=45, token=TOKEN)[2]; r = s.state(); go.set(); check('an export for another name: it isn\'t asked for a second time', c['taken'] is True and c['partial'] is True and c['need'] == r['need'] == '' and r['state'] == 'reading', str(c)[:160]); s.note()
        # An export comes in while the hourly round is at work, and then a name that ListenBrainz doesn't know
        time.sleep(s.hour); at = threading.Event(); lb.hook = lambda path, h: '/Modren/' in path and (at.set() or time.sleep(.6)); at.wait(5); c = s.begin(export=45, token=TOKEN)[2]; s.begin('Nobody'); r = s.note(); lb.hook = None
        check('it was for the name before: dropped at once, not kept for an hour', c['taken'] is True and 'Nobody' in r['note'] and r['state'] == 'ok' and r['need'] == 'export', f"{r['state']} {r['note']}")
        r = give(45); check('and handed over again it brings everything', r['partial'] is False and s.right() and r['need'] == '')
        # More new plays at once than ten pages hold: only an export brings them, and that one is cut
        lb.set(lb.plays + [(lb.times[-1] + 60 * i, '%032x' % (i + 10 ** 7), 'New', 'New %d' % (i % 900), 'A', 5000) for i in range(1, 10201)]); r = s.until('waiting'); a = r['partial'] and r['need'] == 'export' and r['count'] == len(lb.plays) and r['rev']; lb.make_export(); lb.cuts = 3; lb.number = 46; time.sleep(s.hour)
        c = s.begin(export=46, token=TOKEN)[2]['taken']; r = s.note(); b = s.begin(export=46, token=TOKEN)[2]; check('10,200 new plays at once, and the export for them is cut: the history that is there stays, and says all the time that much is missing', a and c is True and r['need'] == 'export' and r['partial'] is True and 'arrive whole' in r['note'] and (b['taken'], b['need']) == (False, 'export'), str(r)[:200])
        check('handed over again later it is taken', give(46)['partial'] is False and s.right())
        # Off and on with an export each time. An hour is a minute here.
        s.kill(); d.start(); lb.deleted.clear(); lb.number = 45; seen = []
        for i in range(5): n = len(lb.asked('/download')); seen.append(d.begin(export=45, token=TOKEN)[2]); wait(lambda: len(lb.asked('/download')) > n or d.state()['state'] == 'waiting', 5); i < 4 and d.call('POST', 'stop')
        r = d.until('waiting'); check('switched off and on with an export five times: three are read in an hour, the others are still needed later', [x['taken'] for x in seen] == [True] * 3 + [False] * 2 and seen[3]['need'] == seen[4]['need'] == 'export' and r['need'] == 'export', str([(x['taken'], x['need']) for x in seen]))
    finally: s.end(); d.end()

def drift():
    """Single wrong answers, and plays that come in late: nothing is lost for good, and nothing is called complete that isn't. An hour is a second."""
    nav, lb = Navidrome(60), ListenBrainz(some_plays(10500, 32)); s = Story(nav, lb, fast=60).start(); d = f = None; new = lambda lb, n, k=0: [(lb.times[-1] + 200 * i, '%032x' % (i + 99 + k), 'New', 'New %d' % (i + k), 'A', 5000) for i in range(1, n + 1)]
    try:
        # Three smaller ones first, while the large one gets its export
        s.begin(); s.until('waiting'); lb.make_export(); s.begin(export=41, token=TOKEN); small = ListenBrainz(some_plays(2015, 33)); d = Story(nav, small, fast=60).start(); n = small.once(3, []); d.begin(); r = d.note()
        check('the last page comes back empty, with only a handful of plays missing: tried again', r['state'] == 'failed' and 'didn\'t send the whole history' in r['note'] and d.until('ok')['count'] == 2015 and d.right(), r['note'])
        one = ListenBrainz(some_plays(500, 34)); one.set(one.plays + [(one.times[-1] + 900, '%032x' % (i + 10 ** 6), 'Artist', 'S%d' % i, 'A', 0) for i in range(1200)]); f = Story(nav, one, fast=60).start(); f.begin(); r = f.until('ok')
        check('1,200 plays in one second: a full page with nothing new isn\'t the end, all the older ones are there', r['count'] == 1500 and r['oldest'] == one.times[0], f"{r['count']} plays"); f.end()
        # The re-reading is cut; and more old plays come in on the same day
        small.hook = None; small.set(small.plays + older(small, 300)); cut = []; small.hook = lambda path, h: 'max_ts' in h.path and len(cut) < 3 and (cut.append(1) or small.say(h, b'', 503) or True); r = d.note(); mid = d.state()
        check('300 older plays are imported, and the reading that would bring them is cut: it says that some are missing, but asks for no export', len(cut) == 3 and r['state'] == 'ok' and mid['partial'] is True and mid['need'] == '', str(mid)[:200])
        check('and it is tried again within the hour, not the next day', wait(d.right, 6) and wait(lambda: not d.state()['partial'], 3)); small.set(small.plays + older(small, 200, 500))
        r = wait(lambda: (lambda x: x if x['partial'] else None)(d.state()), 6); check('200 more on the same day: until everything is read again the next day, it says that some are missing', r and r['need'] == '' and r['state'] == 'ok' and r['count'] == 2315, str(r)[:200])
        check('an export wouldn\'t help such a small history: not taken, not needed', (lambda x: (x['taken'], x['need']))(d.begin(export=41, token=TOKEN)[2]) == (False, ''))
        # The count is too low for some hours, then right
        s.until('ok'); lb.offset = 100 - 10500; s.rounds(3); lb.offset = 0; r = s.rounds(3); check('ListenBrainz counts 100 of 10,500 plays for three hours: when it is right again nothing is missing, and no export is asked for', s.right() and r['partial'] is False and r['need'] == '' and r['note'] == '', str(r)[:200])
        lb.once(1, [{'listened_at': None}] * 1000); lb.set(lb.plays + new(lb, 1)); r = s.note(); check('a page of which nothing can be read, once: the large history doesn\'t wait for an export because of it', r['state'] == 'ok' and 'can\'t read' in r['note'] and wait(s.right, 5), f"{r['state']} {r['note']}"); lb.hook = None
        # 1% of all plays may be unreadable, also when they are all on the newest page
        d.call('POST', 'stop'); small.hook = None; small.set(some_plays(4000, 35)); sick = {p[:2] for p in small.plays[-300:-265]}; small.poor = lambda p: p[:2] in sick; d.begin(); a = d.until('ok')['count']; small.set(small.plays + new(small, 1)); ok = wait(lambda: d.state()['count'] == a + 1, 4)
        check('35 of 4,000 can\'t be read, all of them on the newest page: new plays still arrive', a == 3965 and ok, f"{a}, then {d.state()['count']} {d.state()['note']}"); small.poor = lambda p: False
        # The page is an hour older than the count
        d.call('POST', 'stop'); d.begin(); d.until('ok'); small.once(1, [small.listen(p) for p in reversed(small.plays[-1000:])]); small.set(small.plays + new(small, 5, 50)); check('five new plays are counted, but the page is an old one: they are there an hour later', wait(d.right, 5)); small.hook = None
        d.rounds(1); n = len(small.asked('/listens?')); small.offset = 3; d.rounds(6); check('a count that stays wrong is looked at three times, not for ever', len(small.asked('/listens?')) == n + 3, f"{len(small.asked('/listens?')) - n} pages")
        small.mode = 'down'; d.rounds(1); d.change('plays.json.gz', lambda x: x[:900]); ok = wait(d.right, 4); r = d.until('ok'); check('the file is damaged while ListenBrainz is away: made again from the database', ok and r['state'] == 'ok' and 'isn\'t answering' in d.note()['note'], str(r)[:160]); small.mode = ''; small.offset = 0; d.rounds(1)
        # Another name, and a restart before ListenBrainz has answered
        at = threading.Event(); small.hook = lambda path, h: '/Someone/' in path and not at.is_set() and (at.set() or time.sleep(1)); d.begin('Someone'); at.wait(5); d.kill(); small.user = 'Someone'; small.set(some_plays(700, 36)); d.start(); r = wait(lambda: (lambda x: x if x['user'] == 'Someone' and x['state'] == 'ok' else None)(d.state()), 5)
        check('another name, and a restart before ListenBrainz has answered: the wish isn\'t forgotten', r and r['count'] == 700 and d.right(), str(r or d.state())[:200])
    finally: s.end(); d and d.end(); f and f.end()

def quiet():
    """What Navidrome and ListenBrainz hear of it when it is off, when a password was changed, and after a lock."""
    nav, lb = Navidrome(60), ListenBrainz(some_plays(120)); s = Story(nav, lb, fast=60).start(); f = Story(Navidrome(), lb, fast=0); d = Story(Navidrome(1), lb, fast=1)
    try:
        wait(lambda: s.call('GET', 'health', None)[2]['age'] is not None); time.sleep(3 * s.hour); r = s.call('GET', 'health', None)[2]
        check('three hours switched off: ListenBrainz and Navidrome were looked at once, at the start, and health says how long ago', len(lb.looks) == 1 and len(nav.log) == 1 and not lb.log and r['listenbrainz'] is True and r['navidrome'] is True and r['age'] >= 2, f"{len(lb.looks)} times, {r['age']} s ago"); s.begin(); check('switched on: once an hour again', wait(lambda: len(lb.looks) >= 3, 6)); s.end()
        # Eight devices of somebody else, whose password is changed. Normal speed.
        nav = f.nav; f.start(); nav.users['fay'] = ('one', False); a = [f.call('GET', 'state', 'fay:one', salt='s%d' % i)[0] for i in range(8)]; f.begin(); nav.users['fay'] = ('two', False); b = [f.call('GET', 'state', 'fay:one', salt='s%d' % i)[0] for i in range(8)]; n = len([x for x in nav.log if x[2] == '/rest/getUser.view' and x[3]['u'] == 'fay'])
        check('eight sign-ins that were right a minute ago and no longer are: Navidrome hears four of them at most, and doesn\'t lock the name', a == [200] * 8 and b == [403] * 8 and n <= 4 and len(nav.wrong['fay']) < 5, f'{n} questions'); check('and a refused one is forgotten here too', f.call('GET', 'state', 'fay:one', salt='s0')[0] == 401); f.end()
        # For a while Navidrome refuses the right sign-in (a lock). 25 seconds are 0.4 here, the five minutes 5 seconds.
        nav = d.nav; d.start(); d.begin(); time.sleep(5.2); nav.users['dan'] = ('locked', True); t = time.time(); got = set()
        while time.time() - t < 3.2: got.add(d.call('GET', 'state')[0]); time.sleep(.02)
        n = len(nav.pings('dan')); nav.users['dan'] = ('secret', True); t = time.time(); ok = wait(lambda: d.call('GET', 'state')[0] == 200, 9); took = time.time() - t
        check('a known device after a lock of three minutes: back within 25 seconds, not after ever longer pauses', got == {401} and ok and took < 1.2 and n < 12, f'{took * 60:.0f} s, {n - 1} questions meanwhile')
    finally: s.end(); f.end(); d.end()

def healed():
    """What the last checker found: things that went wrong once and then stayed wrong. An hour is a second."""
    nav, lb = Navidrome(60), ListenBrainz(some_plays(10300, 41)); s = Story(nav, lb, fast=60); d = Story(Navidrome(1), ListenBrainz(some_plays(60)), fast=1)
    give = lambda n: (setattr(lb, 'number', n), lb.deleted.clear(), wait(lambda: s.begin(export=n, token=TOKEN)[2].get('taken'), 6, .05), wait(lambda: s.state()['state'] != 'reading' and lb.deleted, 12), s.state())[-1]
    try:
        # After a power cut this is up before Navidrome and the internet
        nav.mode, lb.mode = 'html', 'down'; s.start(); h = lambda: s.call('GET', 'health', None)[2]; a = wait(lambda: (lambda x: x if x['age'] is not None else None)(h())); nav.mode = lb.mode = ''
        ok = wait(lambda: h()['navidrome'] and h()['listenbrainz'], 4); n = len(lb.looks); time.sleep(3 * s.hour); check('switched off, and Navidrome comes up later than this: health says so within the hour, and then nobody is asked any more', (a['navidrome'], a['listenbrainz']) == (False, False) and ok and len(lb.looks) == n, f'{n} looks')
        # The count is wrong while the first export is read; weeks later a single old copy happens to lack as many plays
        s.begin(); s.until('waiting'); lb.make_export(); lb.cuts = 3; s.begin(export=41, token=TOKEN); r = s.note(); check('what went wrong with an export is told as something past: it may stay there for days', r['state'] == 'waiting' and r['note'].startswith('What went wrong at the last try: The copy'), r['note'])
        time.sleep(s.hour); lb.offset = 900; a = give(42); lb.offset = 0; b = wait(lambda: not s.state()['partial'], 5); lb.set(lb.plays + older(lb, 900)); c = wait(lambda: s.state()['partial'], 6); r = give(43)
        check('a difference that was explained long ago doesn\'t make an old copy the whole history', a['partial'] is True and b and c and r['partial'] is True and r['need'] == 'export', str(r)[:200]); lb.make_export(); r = give(44); check('and a new one brings everything', s.right() and not r['partial'])
        # The database is lost, the count is wrong for good, and a few plays were deleted at ListenBrainz
        lb.offset = 300; lb.set(lb.plays[5:]); lb.make_export(); s.change('history.db', lambda x: b'x' * 5000); r = wait(lambda: (lambda x: x if x['need'] else None)(s.state()), 6); a = r and s.plays(); r = give(45)
        check('no database any more, and every copy has five plays fewer than the file: taken, not refused for ever', a and r['state'] == 'ok' and r['count'] == len(a) - 5 and s.right() and 'history.db' in s.files(), str(r)[:200]); lb.offset = 0
        # Another name and back, while there is a reason to read
        s.call('POST', 'stop'); lb.set(some_plays(300, 42)); s.begin(); s.until('ok'); os.remove(s.dir + '/plays.json.gz'); os.mkdir(s.dir + '/plays.json.gz.new'); r = wait(lambda: (lambda x: x if x['state'] == 'failed' and x['note'].startswith('Something') and time.time() - s.saved()['read'] < .4 else None)(s.state()), 6)      # just tried, so typing it again starts nothing
        go = threading.Event(); lb.hook = lambda path, h: '/Other/' in path and go.wait(5) and False; a = s.begin('Other')[2]; b = s.begin()[2]; go.set(); lb.hook = None; check('another name typed and taken back: the note is still there', r and (a['state'], a['note']) == ('reading', '') and b['state'] == 'failed' and b['note'].startswith(('Something', 'The reading was interrupted')), f"{b['state']} {b['note']}")
        os.rmdir(s.dir + '/plays.json.gz.new')
        # Old plays are imported, and ListenBrainz can't send its older pages for hours
        s.call('POST', 'stop'); lb.set(some_plays(3000, 43)); s.begin(); s.until('ok'); lb.set(lb.plays + older(lb, 400)); lb.hook = lambda path, h: 'max_ts' in h.path and (lb.say(h, b'', 503) or True); late = []; notes = set(); n = len(lb.asked('max_ts'))
        for i in range(9): lb.set(lb.plays + [(lb.times[-1] + 60, '%032x' % (i + 10 ** 8), 'New', 'New %d' % i, 'A', 5000)]); t = time.time(); wait(lambda: (lambda x: notes.add(x['note']) or x['newest'] == lb.times[-1])(s.state()), 9); late.append(time.time() - t)
        r = s.state(); n = (len(lb.asked('max_ts')) - n) // 3; check('the older pages fail for nine hours: new plays still come in every hour, and the older ones are asked for now and then', max(late) < 2.2 and r['partial'] is True and any('tries again in 6 hours' in x for x in notes) and 2 <= n <= 3, f"{max(late):.1f} h late at most, {n} tries, {sorted(notes)}")
        lb.hook = None; check('and they come when ListenBrainz sends them again', wait(s.right, 9) and wait(lambda: s.state()['note'] == '' and not s.state()['partial'], 3))
        # The password is changed, and eight old devices go on asking every ten seconds, the new sign-in every thirty. 25 seconds are 0.4 here, the five minutes 5 seconds.
        nav = d.nav; d.start(); d.begin(); [d.call('GET', 'state', salt='old%d' % i) for i in range(8)]; time.sleep(5.2); nav.users['dan'] = ('new', True); t = time.time(); stop = []
        def old(i):
            while not stop: d.call('GET', 'state', salt='old%d' % i); time.sleep(.16)
        for i in range(8): threading.Thread(target=old, args=(i,), daemon=True).start()
        time.sleep(1.2); t = time.time(); ok = wait(lambda: d.call('GET', 'state', 'dan:new')[0] == 200, 8, .5); took = time.time() - t; stop.append(1); check('a new password, while eight devices go on with the old one: the new sign-in gets in within two minutes', ok and took < 2.1, f'{took * 60:.0f} s')
    finally: s.end(); d.end()

def big():
    t = time.time(); nav, lb = Navidrome(1), ListenBrainz(some_plays(100000, 15)); lb.make_export(lb.plays[:-1500]); print(f'  ({len(lb.zip) >> 20} MB archive made in {time.time() - t:.0f} s)'); s = Story(nav, lb, fast=1).start()
    try:
        s.begin(); s.until('waiting'); t = time.time(); s.begin(export=41, token=TOKEN); seen = set(); wait(lambda: (seen.add(s.state()['done']), s.state()['state'] == 'ok')[1], 90, .1); r = s.state(); took = time.time() - t
        [s.call('GET', 'plays') for _ in range(5)]; [s.call('GET', 'plays', gz=False) for _ in range(3)]
        check('100,000 plays: all of them right', s.right() and r['count'] == 100000 and not r['partial'], f'{took:.0f} s, file {os.path.getsize(s.dir + "/plays.json.gz") >> 10} KB, database {os.path.getsize(s.dir + "/history.db") >> 10} KB')
        check('it told how far it was', len(seen) > 4, f'{len(seen)} steps')
        main = s.peak[s.p.pid] / 1024; job = max(v for k, v in s.peak.items() if k != s.p.pid) / 1024
        check('memory: every process stays under 80 MB, and both together too', main < 80 and job < 80 and main + job < 80, f'the program {main:.0f} MB at most, the job {job:.0f} MB at most')
        s.peak.clear(); lb.set(lb.plays + [(lb.times[-1] + 5, 'd' * 32, 'New', 'Song', 'After', 1000)]); s.kill(); st = json.load(open(s.dir + '/state.json')); st['next'] = 0; json.dump(st, open(s.dir + '/state.json', 'w')); s.start(); t = time.time(); ok = wait(lambda: s.state()['count'] == 100001, 20)
        check('an hourly round with one new play', ok and s.right(), f'{time.time() - t:.1f} s, {max(v for k, v in s.peak.items() if k != s.p.pid) / 1024:.0f} MB')
    finally: s.end()

def other():
    """The oldest Python here (the container has Debian's); a file that only needs 3.9; and a keeper that dies."""
    import ast; src = open(PROGRAM).read(); ast.parse(src, feature_version=(3, 9)); check('it is written for Python 3.9 or newer, and uses nothing but the standard library', not re.search(r'^\s*(import|from) (?!errno|urllib|http|json|sqlite3|zipfile|resource)', src, re.M))
    old = next((x for x in map(shutil.which, ('python3.9', 'python3.10', 'python3.11', 'python3.12')) if x and subprocess.run([x, '-c', 'import sqlite3, ssl']).returncode == 0), PYTHON)
    nav, lb = Navidrome(30), ListenBrainz(some_plays(10400, 16)); s = Story(nav, lb, fast=30, python=old).start()
    try:
        v = s.call('GET', 'health', None)[2]['python']; s.begin(); s.until('waiting'); lb.make_export(); s.begin(export=41, token=TOKEN); s.until('ok'); a = s.right(); lb.set(lb.plays[:-1]); b = wait(lambda: s.state()['count'] == 10399, 8) and s.right()
        check(f'with Python {v}: the export, the file and an hourly round', a and b)
        lb.set(some_plays(500)); s.begin('modren'); check('the same ListenBrainz name in other letters is the same history', s.state()['user'] == 'Modren')
    finally: s.end()
    # The thread that does the work dies (it catches everything, so this needs a trick): the main one starts another.
    root = tempfile.mkdtemp(prefix='mare-story-'); os.makedirs(root + '/etc'); lb = ListenBrainz(some_plays(300)); open(root + '/etc/mare.conf', 'w').write('NAVIDROME=%s\nMARE_VERSION=1.12.0\n' % nav.url)
    trick = "import runpy,sys,threading; p=sys.argv[1]; src=open(p).read(); g={'__name__':'story','__file__':p}; exec(compile(src,p,'exec'),g); real=g['turn']; n=[0]\ndef turn():\n    n[0]+=1\n    if n[0]==1: raise SystemExit\n    if n[0]==3: raise RuntimeError('boom')\n    return real()\ng['turn']=turn; g['main']()"
    s = Story(nav, lb, fast=60); s.p = subprocess.Popen([PYTHON, '-c', trick, PROGRAM], env={**os.environ, 'MARE_ROOT': s.root, 'MARE_LB': lb.url, 'MARE_STORY_PORT': str(s.port), 'MARE_STORY_FAST': '60'}, stdout=open(s.log, 'ab'), stderr=subprocess.STDOUT); shutil.rmtree(root)
    try:
        wait(lambda: s.call('GET', 'nix', None)[0]); s.begin(); s.until('ok', 15); wait(lambda: 'stumbled' in open(s.log).read(), 8); r = s.until('ok', 15); log = open(s.log).read(); check('the thread that reads dies, and later fails with an error: it is started again, and the history gets there', r['state'] == 'ok' and s.right() and 'was started again' in log and 'stumbled (RuntimeError)' in log and 'boom' not in log, log.replace('\n', ' | ')[:200])
    finally: s.end()

def real():
    """The sign-in rules against a real Navidrome, whose lock is the reason for them."""
    url = os.environ.get('REAL_NAVIDROME', 'http://127.0.0.1:4533'); lb = ListenBrainz(some_plays(50)); nav = Navidrome(); nav.url = url; s = Story(nav, lb, fast=0).start()
    def rest(password, salt='r'):
        q = urllib.parse.urlencode({'u': 'admin', 't': hashlib.md5((password + salt).encode()).hexdigest(), 's': salt, 'v': '1.16.1', 'c': 'test', 'f': 'json'})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + '/rest/ping.view?' + q) as r: return json.load(r)['subsonic-response']['status']
    try:
        check('health sees a real Navidrome', wait(lambda: s.call('GET', 'health', None)[2]['navidrome']) is True); [s.restart() for _ in range(6)]; time.sleep(.5); check('and looking around without a sign-in (7 times) doesn\'t lock anybody out', rest('secret') == 'ok')
        got = [s.call('GET', 'state', 'admin:no%d' % i)[0] for i in range(20)]; check('20 wrong passwords at /story: the music still signs in', got == [401] * 3 + [429] * 17 and rest('secret') == 'ok', str(got[:5]))
        time.sleep(26); check('the right one gets in', s.call('GET', 'state', 'admin:secret')[0] == 200); s.call('POST', 'start', 'admin:secret', {'user': 'Modren'}); check('and can start it', wait(lambda: s.state('admin:secret')['state'] == 'ok') and s.state('ADMIN:secret')['count'] == 50)
        [rest('wrong%d' % i) for i in range(6)]; a = rest('secret'); b = s.call('GET', 'state', 'admin:secret')[0]; c = s.call('GET', 'state', 'admin:secret', salt='z')[0]; check('locked by 6 wrong ones at /rest: the remembered sign-in still works here, a new one is refused', (a, b, c) == ('failed', 200, 401), str((a, b, c)))
        time.sleep(26); check('and it works again after the lock', s.call('GET', 'state', 'admin:secret', salt='z')[0] == 200 and rest('secret') == 'ok')
    finally: s.end()

PARTS = {'signin': signin, 'names': names, 'count': count, 'calm': calm, 'pages': pages, 'export': export, 'bad_export': bad_export, 'three_days': three_days, 'faults': faults, 'damage': damage, 'big': big, 'other': other, 'copies': copies, 'drift': drift, 'quiet': quiet, 'healed': healed,
         'kill1': lambda: killed([('count', 'all'), ('page 2', 'all'), ('page 2', 'job'), ('refresh', 'all')]), 'kill2': lambda: killed([('download', 'all'), ('import', 'all'), ('import', 'job')]), 'kill3': lambda: killed([('build', 'all'), ('state', 'all'), ('delete', 'all'), ('refresh', 'job')])}
LONG = ['signin', 'count', 'calm', 'damage', 'pages', 'big']      # these first
if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--part':
        {**PARTS, 'real': real}[sys.argv[2]](); sys.exit(1 if problems else 0)
    t0 = time.time(); todo = [x for x in os.environ.get('PARTS', '').split(',') if x] or LONG + [x for x in PARTS if x not in LONG]; running = {}; bad = []
    while todo or running:                                     # as many at a time as the machine can carry; most of the time they wait
        while todo and len(running) < int(os.environ.get('JOBS', '6')):
            x = todo.pop(0); out = tempfile.TemporaryFile('w+'); running[x] = (subprocess.Popen([sys.executable, os.path.abspath(__file__), '--part', x], stdout=out, stderr=subprocess.STDOUT), out, time.time())
        for x, (p, out, t) in list(running.items()):
            if p.poll() is not None:
                del running[x]; out.seek(0); text = out.read(); print(f'== {x} ({time.time() - t:.0f} s)\n{text}', end='', flush=True)
                if p.returncode: bad.append(x); 'PROBLEM' in text or print(f'  PROBLEM {x} ended by itself')
        time.sleep(.1)
    print(f'RESULT: {"OK" if not bad else "PROBLEMS in " + ", ".join(bad)} ({time.time() - t0:.0f} s)'); sys.exit(1 if bad else 0)
