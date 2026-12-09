# Not a pass/fail suite: many fake iPhones (Safari's engine, iPhone rules) listening at the same time for a long while,
# each in its own situation (locked, weak signal, server gone, calls, AirPods, storage cleared, a busy listener, iOS 12),
# against the REAL Navidrome (test/real_navidrome.sh, ideally the long hi-res library: MARE_ND_LONG=1 ... setup).
# Every phone goes through its own real Caddy (the installer's Caddyfile) and two stand-in networks:
#   phone <-front-> Caddy <-back-> Navidrome      front = the phone's signal, back = Navidrome reachable or not.
# Each phone keeps a timeline: song changes, STOPS (should be playing, time not moving for > 2 s), SKIPS (song left
# before its end without a tap), freezes (the page busy > 1 s) and Maré's own Playback log around each.
#   python3 test/audit_iphone.py [out-dir]     AUDIT_MIN=100 (minutes), AUDIT_PHONES=A,B,... (default all)
# Needs caddy, Navidrome running on 127.0.0.1:4533 (admin / secret), MARE_BROWSER=webkit.
import asyncio, os, sys, json, time, random, subprocess, re, tempfile, shutil
from playwright.async_api import async_playwright
from browser import launch, phone, NAME
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
SP = sys.argv[1] if len(sys.argv) > 1 else 'test-output'; OUT = os.path.join(SP, 'audit-iphone'); os.makedirs(OUT, exist_ok=True)
MINUTES = float(os.environ.get('AUDIT_MIN', '100')); ND = os.environ.get('MARE_NAVIDROME', 'http://127.0.0.1:4533')
WANT = os.environ.get('AUDIT_PHONES', 'A,B,C,D,E,F,G,H,I').split(',')
T0 = time.time(); SHIFT = int(os.environ.get('AUDIT_PORT_SHIFT', '0'))   # to run a second audit beside one already running
def stamp(): return f'{(time.time() - T0) / 60:5.1f} min'

# ---------- stand-in network ----------
class Net:
    """A TCP relay that can be slowed (bytes/s towards the phone), stalled, cut (open connections dropped) or down."""
    def __init__(self, port, up):
        self.port, self.up = port, up; self.rate = None; self.stall_until = 0; self.down = False; self.conns = set(); self.free = 0
    async def start(self): self.srv = await asyncio.start_server(self.handle, '127.0.0.1', self.port)
    def cut(self):
        for w in list(self.conns):
            try: w.transport.abort()
            except Exception: pass
    async def pump(self, r, w, slow):
        try:
            while True:
                b = await r.read(16384)
                if not b: break
                while time.time() < self.stall_until: await asyncio.sleep(0.2)
                if slow and self.rate:
                    now = time.time(); t = max(now, self.free); self.free = t + len(b) / self.rate
                    if self.free - now > 0.001: await asyncio.sleep(self.free - now)
                w.write(b); await w.drain()
        except Exception: pass
        finally:
            try: w.close()
            except Exception: pass
    async def handle(self, cr, cw):
        if self.down: cw.transport.abort(); return
        try: ur, uw = await asyncio.open_connection('127.0.0.1', self.up)
        except Exception: cw.transport.abort(); return
        self.conns.update([cw, uw])
        await asyncio.gather(self.pump(cr, uw, False), self.pump(ur, cw, True))
        self.conns.discard(cw); self.conns.discard(uw)

def caddyfile(port, back_port, appdir, geodir):
    src = open(os.path.join(ROOT, 'build/mare.sh.in')).read()
    fn = re.search(r'^caddyfile\(\) \{.*?^EOF\n\}', src, re.S | re.M).group(0)
    ver = re.search(r"MARE_VERSION = '([^']+)'", open(os.path.join(appdir, 'app.js')).read()).group(1)
    out = subprocess.run(['bash', '-c', fn + f'\nMARE_VERSION={ver}; caddyfile http://127.0.0.1:{back_port}'], capture_output=True, text=True, check=True).stdout
    return out.replace(':80 {', f':{port} {{').replace('/var/www/mare', appdir).replace('/var/lib/mare/geo', geodir)

# ---------- in the page ----------
INIT = """
Object.defineProperty(HTMLMediaElement.prototype,'volume',{configurable:true,get(){return 1},set(){}});   // iOS: no volume
window.__hid=false;
Object.defineProperty(document,'hidden',{configurable:true,get:()=>!!window.__hid});
Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>window.__hid?'hidden':'visible'});
window.__lock=(h)=>{ window.__hid=h; document.dispatchEvent(new Event('visibilitychange')); };
(()=>{ const s=new EventTarget(); s.type='auto'; s.state='active';           // iOS 17 navigator.audioSession
  Object.defineProperty(navigator,'audioSession',{configurable:true,value:s});
  window.__sess=(st)=>{ s.state=st; s.dispatchEvent(new Event('statechange')); }; })();
window.__ms={};                                                              // lock screen / AirPods buttons
if (!window.MediaMetadata) window.MediaMetadata=class{constructor(o){Object.assign(this,o||{})}};
if (!navigator.mediaSession) Object.defineProperty(navigator,'mediaSession',{configurable:true,value:{metadata:null,playbackState:'none',setActionHandler(){},setPositionState(){}}});
{ const ms=navigator.mediaSession, o=ms.setActionHandler.bind(ms); ms.setActionHandler=(k,fn)=>{ window.__ms[k]=fn; try{o(k,fn)}catch(e){} }; }
if (localStorage.getItem('audit.noOpus')) { const c=HTMLMediaElement.prototype.canPlayType; HTMLMediaElement.prototype.canPlayType=function(t){ return /opus/i.test(t)?'':c.call(this,t) }; }
"""
WATCH = """() => {
  if (window.__aud) return;
  const A = window.__aud = {ev:[], quiet:false, qend:0, act:0, songs:0, open:null};
  const log = () => (window.store && store.get('playlog')) || [];
  let last = {id:null, pos:0, dur:0, title:''}, lastMove = Date.now(), lastPos = -1, tick = Date.now();
  setInterval(() => { try {
    const now = Date.now();
    if (now - tick > 1500) A.ev.push({k:'freeze', t:tick, len:now-tick-500});
    tick = now;
    const s = Player.current(); if (!s) return;
    const a = Player.audio, pos = Player.pos(), dur = Player.dur() || s.duration || 0;
    if (A.qend > lastMove) lastMove = A.qend;
    if (s.id !== last.id) {
      if (last.id) {
        const early = last.pos < (last.dur || 1e9) - 8, acted = now - A.act < 5000;
        A.ev.push({k: early && !acted ? 'skip' : 'song', t:now, from:last.title, at:Math.round(last.pos), of:Math.round(last.dur), to:s.title, acted,
                   log: log().slice(0,5).map(x => x.why)});
      }
      A.songs++; last = {id:s.id, pos:0, dur, title:s.title}; lastPos = -1; lastMove = now;
    }
    if (pos > last.pos) last.pos = pos; if (dur) last.dur = dur;
    if (Math.abs(pos - lastPos) > 0.15) {
      lastMove = now; lastPos = pos;
      if (A.open) { A.open.len = now - A.open.t; A.ev.push(A.open); A.open = null; }
    } else if (!A.quiet && !A.open && now - lastMove > 2000 && !(a.ended && Player.index >= Player.queue.length - 1)) {
      A.open = {k:'stop', t:lastMove, title:s.title, at:Math.round(pos), of:Math.round(dur), paused:a.paused, local:!!a._local, hidden:document.hidden, diag:Player.diag()};
    }
    if (A.open && !A.open.log && now - A.open.t > 6000) {
      const o = A.open; o.paused = a.paused; o.diag = Player.diag();
      o.log = log().filter(x => x.t >= o.t - 5000).map(x => `${new Date(x.t).toISOString().slice(11,19)} ${x.why} @${x.pos}/${x.dur}`).slice(0,10);
    }
  } catch (e) { A.err = String(e); } }, 500);
}"""

# ---------- one phone ----------
class Phone:
    def __init__(s, key, what, k, nd_port=4533):
        s.key, s.what = key, what; k += SHIFT; s.front = Net(4800 + k, 4700 + k); s.back = Net(4600 + k, nd_port)
        s.port = 4700 + k; s.url = f'http://127.0.0.1:{4800 + k}/'
        s.events = []; s.checks = []; s.notes = []; s.songs = 0
    def check(s, name, ok, detail=''):
        s.checks.append({'t': stamp(), 'name': name, 'ok': bool(ok), 'detail': str(detail)[:300]})
        if not ok: print(f'[{s.key}] {stamp()} PROBLEM {name} | {detail}', flush=True)
    async def collect(s):
        try:
            got = await s.pg.evaluate("(()=>{ const A=window.__aud; if(!A) return null; const e=A.ev; A.ev=[]; return {e, songs:A.songs, open:A.open, err:A.err||''} })()")
        except Exception as e: s.notes.append(f'{stamp()} could not read the page: {str(e)[:80]}'); return
        if not got: return
        for e in got['e']: e['min'] = round((e['t'] / 1000 - T0) / 60, 1); s.events.append(e)
        s.songs_page = got['songs']; s.pending = got['open']
        for e in got['e']:
            if e['k'] in ('stop', 'skip') or (e['k'] == 'freeze' and e['len'] > 2000):
                print(f"[{s.key}] {e['min']} min {e['k'].upper()} {json.dumps({k: e.get(k) for k in ('len','title','from','at','of','paused','local','log')})[:400]}", flush=True)
    async def ev(s, js, arg=None):
        try: return await s.pg.evaluate(js, arg) if arg is not None else await s.pg.evaluate(js)
        except Exception as e: s.notes.append(f'{stamp()} {js[:40]}: {str(e)[:80]}'); return None
    async def act(s): await s.ev("window.__aud && (__aud.act=Date.now())")
    async def quiet(s, on): await s.ev(f"window.__aud && (__aud.quiet={'true' if on else 'false'}, __aud.qend={'0' if on else 'Date.now()'})")
    async def lock(s, h): await s.ev(f"__lock({'true' if h else 'false'})")
    async def playing(s, within=6):
        """Is the music moving again within N seconds?"""
        try:
            p0 = await s.pg.evaluate("Player.pos()"); i0 = await s.pg.evaluate("Player.index")
            await s.pg.wait_for_function(f"!Player.audio.paused && (Player.index!=={i0} || Math.abs(Player.pos()-{p0})>0.6)", timeout=within * 1000)
            return True
        except Exception: return False
    async def tap_sel(s, sel):
        loc = s.pg.locator(sel).first
        await loc.evaluate("el => el.scrollIntoView({block: 'center'})"); await asyncio.sleep(0.4)   # never tap under the player bar
        box = await loc.bounding_box()
        if not box: return False
        await s.pg.touchscreen.tap(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2); return True

    async def open(s, ctx, legacy=False):
        s.ctx = ctx; s.pg = await ctx.new_page(); s.errs = []
        s.pg.on('pageerror', lambda e: s.errs.append(f'{stamp()} {e}'))
        s.pg.on('crash', lambda *_: s.notes.append(f'{stamp()} PAGE CRASHED'))
        await s.pg.goto(s.url)
        if legacy: await s.pg.evaluate("localStorage.setItem('mare.forceLegacy','1'); localStorage.setItem('audit.noOpus','1')"); await s.pg.reload()
        await s.pg.fill('input[name=user]', 'admin'); await s.pg.fill('input[name=pass]', 'secret'); await s.pg.click('button[type=submit]')
        await s.pg.wait_for_selector('#app:not([hidden])', timeout=30000)
        await s.pg.evaluate("store.set('lbAsked', true)")

    async def start(s, prefs):
        await s.pg.evaluate("p => { for (const [k,v] of Object.entries(p)) Prefs.set(k,v); localStorage.removeItem('mare.playlog'); }", prefs)
        await s.pg.reload(); await s.pg.wait_for_selector('.shelf .card', timeout=40000)
        try: await s.pg.wait_for_function("!!navigator.serviceWorker.controller", timeout=15000)
        except Exception: s.notes.append('no service worker in control')
        albums = await s.pg.evaluate("(async()=>{ const r = await API.call('getAlbumList2',{type:'alphabeticalByName',size:20}); return r.albumList2.album.map(a=>a.id) })()")
        random.Random(s.key).shuffle(albums)
        await s.pg.goto(s.url + '#/album/' + albums[0]); await s.pg.wait_for_selector('.track', timeout=20000); await s.pg.wait_for_timeout(800)
        await s.pg.evaluate(WATCH); await s.act()
        for attempt in range(3):   # a tap can land while the page is still busy: tap again, like a person would
            await s.tap_sel('.track >> nth=0')
            try: await s.pg.wait_for_function("Player.pos()>0.3", timeout=25000); break
            except Exception:
                if attempt == 2: raise
                s.notes.append(f'{stamp()} first tap did not start the music, tapping again')
        await s.pg.evaluate("""async (ids) => { for (const id of ids) { const r = await API.call('getAlbum',{id}); Player.addToQueue(r.album.song); } }""", albums[1:])
        s.check('music starts and 30 songs are queued', await s.ev("Player.queue.length") >= 25, await s.ev("Player.diag()"))

    async def reopen(s, tap=True):
        """iOS closed the app; the listener opens it again from the Home Screen and taps play."""
        await s.collect()
        before = await s.ev("({title: Player.current()?.title, pos: Math.round(Player.pos())})")
        await s.pg.close(); await asyncio.sleep(2)
        s.pg = await s.ctx.new_page(); s.pg.on('pageerror', lambda e: s.errs.append(f'{stamp()} {e}'))
        await s.pg.goto(s.url); await s.pg.wait_for_selector('#app:not([hidden])', timeout=40000); await s.pg.wait_for_timeout(1500)
        await s.pg.evaluate(WATCH)
        after = await s.ev("({title: Player.current()?.title, pos: Math.round(Player.pos())})")
        s.check('reopened at the same song and place', before and after and before['title'] == after['title'] and abs(after['pos'] - before['pos']) <= 15, f'{before} -> {after}')
        if tap:
            await s.act(); await s.tap_sel('.p-mini-toggle')
            s.check('plays after a tap on reopening', await s.playing(10), await s.ev("Player.diag()"))

# ---------- what each phone goes through ----------
OWNER = {'quality': 'original', 'phoneQuality': 'opus128', 'ahead': True}
async def nap(end, secs):
    """Sleep, but never past the end of the run. False when the run is over."""
    await asyncio.sleep(max(0, min(secs, end - time.time())))
    return time.time() < end - 1
async def every(ph, end, lo, hi, fn):
    while await nap(end, random.uniform(lo, hi)): await fn()

async def life_locked(ph, end, unlock_every=600):
    await ph.lock(True)
    async def unlock():
        await ph.lock(False); await nap(end, 25)
        await ph.lock(True)
    await every(ph, end, unlock_every * 0.7, unlock_every * 1.3, unlock)

async def run_C(ph, end):   # weak mobile signal
    ph.front.rate = 300_000
    async def trouble():
        r = random.random()
        if r < 0.5: d = random.uniform(8, 25); ph.notes.append(f'{stamp()} signal stalls {d:.0f} s'); ph.front.stall_until = time.time() + d
        elif r < 0.65: ph.notes.append(f'{stamp()} connections dropped'); ph.front.cut()
        elif r < 0.8: ph.notes.append(f'{stamp()} signal gone silent for 100 s (connections stay open)'); ph.front.stall_until = time.time() + 100
        else:
            ph.notes.append(f'{stamp()} very weak signal (100 KB/s) for 3 min'); ph.front.rate = 100_000
            await nap(end, 180); ph.front.rate = 300_000
    await asyncio.gather(life_locked(ph, end), every(ph, end, 120, 240, trouble))

async def run_D(ph, end):   # no signal, then Navidrome gone behind Caddy
    async def cuts():
        plan = [(10, 'front', 90), (30, 'back', 180), (55, 'front', 240), (80, 'back', 120)]
        for at, which, d in plan:
            if not await nap(end, T0 + at * 60 - time.time()) or T0 + at * 60 + d > end: return
            n = ph.front if which == 'front' else ph.back
            ph.notes.append(f"{stamp()} {'no signal' if which == 'front' else 'Navidrome unreachable'} for {d} s")
            n.down = True; n.cut(); await nap(end, d); n.down = False
            ph.notes.append(f'{stamp()} back')
    await asyncio.gather(life_locked(ph, end), cuts())

async def run_E(ph, end):   # calls, AirPods, Siri, lock/unlock
    kinds = ['call-locked', 'airpods-locked', 'call-open', 'siri', 'airpods-open', 'call-pause-first', 'long-lock']
    n = 0
    await ph.lock(True)
    while time.time() < end - 120:
        if not await nap(end - 150, random.uniform(150, 260)): break
        k = kinds[n % len(kinds)]; n += 1
        if not await ph.ev("!Player.audio.paused"): ph.check(f'{k}: playing before it starts', False, await ph.ev("Player.diag()")); await ph.act(); await ph.ev("Player.audio.play()"); continue
        locked = 'open' not in k
        await ph.lock(locked); ph.notes.append(f'{stamp()} {k}')
        if k.startswith('call') or k == 'siri':
            await ph.quiet(True)
            if k == 'call-pause-first': await ph.ev("Player.audio.pause()"); await asyncio.sleep(0.3); await ph.ev("__sess('interrupted')")
            else: await ph.ev("__sess('interrupted')"); await asyncio.sleep(0.2); await ph.ev("Player.audio.pause()")
            await asyncio.sleep(6 if k == 'siri' else random.uniform(25, 90))
            await ph.ev("__sess('active')"); await ph.quiet(False)
            ph.check(f'{k}: music comes back by itself', await ph.playing(8), (await ph.ev("(store.get('playlog')||[]).slice(0,3).map(x=>x.why)")))
        elif k.startswith('airpods'):
            await ph.quiet(True)
            if locked: await ph.ev("__ms.pause && __ms.pause()")       # locked: iOS sends the earbud-out pause through the lock screen controls
            else: await ph.ev("Player.audio.pause()")
            await asyncio.sleep(random.uniform(10, 40))
            await ph.act(); await ph.ev("__ms.play && __ms.play()"); await ph.quiet(False)
            ph.check(f'{k}: plays again after a press on the AirPods', await ph.playing(8), (await ph.ev("(store.get('playlog')||[]).slice(0,3).map(x=>x.why)")))
        else:
            await nap(end, 240)
        await ph.lock(False); await nap(end, 10); await ph.lock(True)

async def run_F(ph, end):   # iOS clears storage, kills the app
    steps = [(12, 'saved songs cleared'), (25, 'app closed by iOS, reopened'), (40, 'everything cleared, reopened'), (52, 'a new Maré release arrives'), (65, 'saved songs cleared'), (78, 'app closed by iOS, reopened')]
    await ph.lock(True)
    for at, what in steps:
        if T0 + at * 60 > end - 60 or not await nap(end, T0 + at * 60 - time.time()): break
        ph.notes.append(f'{stamp()} {what}')
        if what == 'saved songs cleared': await ph.ev("caches.delete('mare-ahead')")
        elif what.startswith('app closed'): await ph.reopen(); await ph.lock(True)
        elif what.startswith('a new'):
            sw = os.path.join(ph.appdir, 'sw.js'); open(sw, 'w').write(re.sub(r"VERSION = '([^']+)'", r"VERSION = '\1-next'", open(sw).read()))
            await ph.ev("navigator.serviceWorker.getRegistration().then(r => r && r.update())")
            await asyncio.sleep(20)
            ph.check('copies still there after the new release', await ph.ev("(async()=>{ const c=await caches.open('mare-ahead'); return (await c.keys()).length })()"), 'copies in the cache after the update')
        else:
            await ph.ev("(async()=>{ for (const k of await caches.keys()) await caches.delete(k); for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister(); })()")
            await ph.reopen(); await ph.lock(True)

async def run_G(ph, end):   # a busy listener
    pg = ph.pg
    async def one():
        k = random.choice(['next', 'next', 'prev', 'seek', 'bar', 'quality', 'browse', 'browse', 'jump', 'playnext'])
        await ph.act(); ph.notes.append(f'{stamp()} {k}')
        try:
            if k == 'next': await ph.tap_sel('.p-mini-next')
            elif k == 'prev': await ph.ev("Player.prev()")
            elif k == 'seek': await ph.ev("Player.seek(Player.dur()*Math.random()*0.9)")
            elif k == 'bar':
                await ph.tap_sel('.p-now'); await pg.wait_for_selector('#np:not([hidden])', timeout=5000); await asyncio.sleep(1)
                box = await pg.locator('.np-scrub').bounding_box()
                if box: await pg.touchscreen.tap(box['x'] + box['width'] * random.uniform(0.1, 0.9), box['y'] + box['height'] / 2)
                await asyncio.sleep(1.5); await ph.tap_sel('.np-close')
            elif k == 'quality':
                q = random.choice(['opus128', 'high', 'original', 'opus128'])
                await pg.evaluate("location.hash = '#/settings'"); await pg.wait_for_selector('[data-pref=phoneQuality]', timeout=10000)   # goto to the same address reloads the page
                await pg.select_option('[data-pref=phoneQuality]', q); ph.notes[-1] += f' -> {q}'
            elif k == 'browse':
                where = random.choice(['#/collection', '#/year/2025', '#/albums', '#/artists', '#/home', '#/moments'])
                await pg.evaluate("h => location.hash = h", where); ph.notes[-1] += ' ' + where
                await asyncio.sleep(3); await pg.mouse.wheel(0, 3000)
            elif k == 'jump': await ph.ev("Player.jump(Math.min(Player.index+2, Player.queue.length-1))")
            elif k == 'playnext': await ph.ev("(async()=>{ const r=await API.call('getAlbumList2',{type:'random',size:1}); const a=await API.call('getAlbum',{id:r.albumList2.album[0].id}); Player.playNext(a.album.song.slice(0,2)); })()")
        except Exception as e: ph.notes.append(f'{stamp()} {k} failed: {str(e)[:80]}')
        await ph.act()
        if k not in ('browse',):
            ph.check(f'{k}: music playing afterwards', await ph.playing(7), await ph.ev("Player.diag()"))
    await every(ph, end, 30, 90, one)

async def run_plain(ph, end): await life_locked(ph, end)

PHONES = {
    'A': ("Owner's settings (Original, copies at Opus 128), mostly locked", OWNER, run_plain, {}),
    'B': ('Original streamed live (no copies), mostly locked', {'quality': 'original', 'phoneQuality': 'original', 'ahead': True}, run_plain, {}),
    'C': ("Owner's settings, weak mobile signal (stalls, drops, slow spells)", OWNER, run_C, {}),
    'D': ("Owner's settings, no signal and Navidrome gone, twice each", OWNER, run_D, {}),
    'E': ("Owner's settings, calls, Siri, AirPods out and in, long locks", OWNER, run_E, {}),
    'F': ("Owner's settings, iOS clears saved songs / closes the app", OWNER, run_F, {}),
    'G': ("Owner's settings, a busy listener (skips, seeks, quality, heavy pages)", OWNER, run_G, {}),
    'H': ('iOS 12 copy (iPhone 6), MP3 copies, mostly locked', OWNER, run_plain, {'legacy': True, 'size': (375, 667)}),
    'I': ("Owner's settings, Navidrome's converter sometimes stops early (copies cut short)", OWNER, run_plain, {'nd': 4534}),
}

async def main():
    tmp = tempfile.mkdtemp(prefix='audit-'); geodir = os.path.join(tmp, 'geo'); os.makedirs(geodir)
    phones = [Phone(k, PHONES[k][0], i, PHONES[k][3].get('nd', 4533)) for i, k in enumerate('ABCDEFGHI') if k in WANT]
    caddies = []; nd2 = None
    if 'I' in WANT:   # a second Navidrome on the same songs whose converter sometimes stops early (test/fakeffmpeg)
        nddir = os.environ.get('MARE_ND_DIR', '/tmp/mare-navidrome'); r = os.path.join(nddir, 'root'); d2 = os.path.join(tmp, 'nd-data'); os.makedirs(d2)
        env = dict(os.environ, ND_MUSICFOLDER=os.path.join(nddir, 'music'), ND_DATAFOLDER=d2, ND_PORT='4534', ND_ADDRESS='127.0.0.1', ND_DEVEXTERNALSCANNER='false',
                   ND_DEVAUTOCREATEADMINPASSWORD='secret', ND_FFMPEGPATH=os.path.join(HERE, 'fakeffmpeg/ffmpeg'), ND_ENABLEINSIGHTSCOLLECTOR='false', ND_SCANNER_SCANONSTARTUP='true',
                   AUDIT_CUT_LOG=os.path.join(OUT, 'cut.log'))
        nd2 = subprocess.Popen([os.path.join(r, 'lib/ld-musl-x86_64.so.1'), '--library-path', f"{r}/lib:{r}/usr/lib", os.path.join(r, 'app/navidrome')], env=env,
                               stdout=subprocess.DEVNULL, stderr=open(os.path.join(tmp, 'nd2.log'), 'w'))
        await asyncio.sleep(12)
    for ph in phones:
        ph.appdir = os.path.join(ROOT, 'app')
        if ph.key == 'F': ph.appdir = os.path.join(tmp, 'app-F'); shutil.copytree(os.path.join(ROOT, 'app'), ph.appdir)   # gets a "new release" mid-session
        cf = os.path.join(tmp, f'Caddyfile-{ph.key}'); open(cf, 'w').write(caddyfile(ph.port, ph.back.port, ph.appdir, geodir))
        caddies.append(subprocess.Popen(['caddy', 'run', '--config', cf, '--adapter', 'caddyfile'], stdout=subprocess.DEVNULL, stderr=open(os.path.join(tmp, f'caddy-{ph.key}.log'), 'w')))
        await ph.front.start(); await ph.back.start()
    await asyncio.sleep(2)
    end = T0 + MINUTES * 60
    async with async_playwright() as p:
        br = await launch(p)
        async def life(ph):
            name, prefs, fn, opt = PHONES[ph.key]
            w, h = opt.get('size', (390, 844))
            ctx = await br.new_context(**phone(p, w, h)); await ctx.add_init_script(INIT)
            try:
                await ph.open(ctx, opt.get('legacy')); await ph.start(prefs)
            except Exception as e:
                ph.check('set up', False, e)
                try: await ph.pg.screenshot(path=os.path.join(OUT, f'setup-{ph.key}.png')); print(f'[{ph.key}] url', ph.pg.url, ph.notes[-3:], flush=True)
                except Exception: pass
                return
            print(f'[{ph.key}] {stamp()} playing: {name} | {await ph.ev("Player.diag()")}', flush=True)
            async def collector():
                while time.time() < end + 5:
                    await asyncio.sleep(15); await ph.collect()
            await asyncio.gather(fn(ph, end), collector())
            await ph.collect()
            ph.final = await ph.ev("({diag: Player.diag(), index: Player.index, queue: Player.queue.length, log: (store.get('playlog')||[]).slice(0,60).map(x=>`${new Date(x.t).toISOString().slice(11,19)} | ${x.why} | ${x.title} | ${x.pos}/${x.dur}`)})")
            await ph.pg.screenshot(path=os.path.join(OUT, f'phone-{ph.key}.png'))
        await asyncio.gather(*[life(ph) for ph in phones])
        await br.close()
    for c in caddies: c.terminate()
    if nd2: nd2.terminate()
    report = []
    for ph in phones:
        stops = [e for e in ph.events if e['k'] == 'stop'] + ([dict(ph.pending, len=-1, min=round((ph.pending['t'] / 1000 - T0) / 60, 1))] if getattr(ph, 'pending', None) else [])
        skips = [e for e in ph.events if e['k'] == 'skip']; songs = [e for e in ph.events if e['k'] in ('song', 'skip')]
        freezes = [e for e in ph.events if e['k'] == 'freeze']
        r = {'phone': ph.key, 'what': PHONES[ph.key][0], 'songs': len(songs) + 1, 'stops': stops, 'skips': skips,
             'freezes': len(freezes), 'longest_freeze_ms': max([e['len'] for e in freezes] or [0]),
             'problems': [c for c in ph.checks if not c['ok']], 'checks_ok': sum(c['ok'] for c in ph.checks), 'notes': ph.notes,
             'page_errors': ph.errs[:10], 'final': getattr(ph, 'final', None), 'events': ph.events}
        report.append(r)
        print(f"\n== {ph.key}: {r['what']}\n   songs {r['songs']} | stops {len(stops)} ({sum(max(0, s.get('len', 0)) for s in stops) / 1000:.0f} s) | skips {len(skips)} | "
              f"checks ok {r['checks_ok']}, problems {len(r['problems'])} | freezes {len(freezes)} (longest {r['longest_freeze_ms']} ms) | page errors {len(ph.errs)}")
        for s in stops: print(f"   STOP {s.get('min')} min {s.get('len', -1) / 1000:.1f} s | {s.get('title')} at {s.get('at')}/{s.get('of')} | paused {s.get('paused')} local {s.get('local')} | {s.get('diag')} | {s.get('log')}")
        for s in skips: print(f"   SKIP {s.get('min')} min | {s.get('from')} left at {s.get('at')}/{s.get('of')} | {s.get('log')}")
        for c in r['problems']: print(f"   PROBLEM {c['t']} {c['name']} | {c['detail']}")
    json.dump(report, open(os.path.join(OUT, 'report.json'), 'w'), indent=1, default=str)
    shutil.rmtree(tmp, ignore_errors=True)
    print('\nreport:', os.path.join(OUT, 'report.json'))
asyncio.run(main())
