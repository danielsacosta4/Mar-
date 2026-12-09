# 1.8.2's "after a call" on a browser that behaves like REAL iOS Safari. Safari has navigator.audioSession with a settable
# `type` only (iOS 16.4+): no `state`, and `statechange` is never fired (MDN browser-compat-data AudioSession.json;
# WebKit bug 283417 "navigator.audioSession.state is undefined"). test_round10 drove a stand-in that HAS both; this
# file doesn't. A call is played out the way iOS does it: while a song plays the system pauses the element (a `pause`
# Maré didn't cause), play() is refused during the call, the call ends and iOS tells the page nothing.
#  a  locked, nothing else happens                       e  open: the call screen hides Maré, back on screen after it
#  b  as a, then the listener unlocks                     f  open, and the page is never hidden (no event at all)
#  c  as a, then play on the lock screen (media session)  g  earbuds out while locked (media-session pause, then play; 1.5.17)
#  d  a 5 s Siri-like interruption, locked, then unlock   h  earbuds out while open (plain pause, then the play button)
#  0  control: case a with test_round10's stand-in (state + statechange), what 1.8.2 was written against
# Env: CASES (default all), CALL seconds (default 30). WebKit with iPhone rules: MARE_BROWSER=webkit.
import asyncio, sys, os, json
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')
get=lambda path: json.loads(urlopen(B+path).read())
ONLY=os.environ.get('CASES','abcdefgh0'); CALL=int(os.environ.get('CALL','30'))

INIT="""
Object.defineProperty(HTMLMediaElement.prototype,'volume',{configurable:true,get(){return 1},set(){}});   // like iOS
(() => {
  // navigator.audioSession as Safari ships it: an EventTarget whose only property is `type` (no state, no events).
  const full = __FULL__;
  const t = new EventTarget(); let type='auto'; window.__types=[];
  Object.defineProperty(t,'type',{configurable:true,get:()=>type,set:(v)=>{ type=v; __types.push(v); }});
  if (full) { t.state='active'; window.__as=(s)=>{ t.state=s; t.dispatchEvent(new Event('statechange')); }; }
  try { Object.defineProperty(Navigator.prototype,'audioSession',{configurable:true,get:()=>t}); } catch(e) {}
  try { Object.defineProperty(navigator,'audioSession',{configurable:true,get:()=>t}); } catch(e) {}
  // navigator.mediaSession: handlers captured so the test can press the lock-screen buttons.
  window.__ms={};
  const ms={ metadata:null, playbackState:'none', setActionHandler(k,fn){ __ms[k]=fn; }, setPositionState(){} };
  try { Object.defineProperty(Navigator.prototype,'mediaSession',{configurable:true,get:()=>ms}); } catch(e) {}
  try { Object.defineProperty(navigator,'mediaSession',{configurable:true,get:()=>ms}); } catch(e) {}
  if (!window.MediaMetadata) window.MediaMetadata=function(o){ Object.assign(this,o); };
  // Locked / on screen, and a call that refuses play() while it lasts.
  window.__hid=false;
  Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.__hid});
  Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>window.__hid?'hidden':'visible'});
  window.__vis=(h)=>{ window.__hid=h; document.dispatchEvent(new Event('visibilitychange')); };
  window.__incall=false; const play=HTMLMediaElement.prototype.play, pause=HTMLMediaElement.prototype.pause;
  HTMLMediaElement.prototype.play=function(){ if (window.__incall) { return Promise.reject(new DOMException('interrupted by a call','NotAllowedError')); } return play.call(this); };
  window.__sysPause=()=>pause.call(Player.audio);     // iOS pausing the element itself
  window.__tl=[];
  setInterval(()=>{ try { const a=Player.audio; __tl.push([Date.now(), +Player.pos().toFixed(2), a.paused]); } catch(e) {} }, 250);
})();
"""
problems=[]
def say(ok, text):
    print(('ok      ' if ok else 'PROBLEM ')+text)
    if not ok: problems.append(text)

async def setup(br, p, full=False):
    ctx=await br.new_context(**phone(p, 390, 844)); await ctx.add_init_script(INIT.replace('__FULL__', 'true' if full else 'false'))
    pg=await ctx.new_page()
    pg.on('pageerror', lambda e: print('  page error:', e))
    await pg.goto(B)
    await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')
    await pg.evaluate("Prefs.set('quality','original'); Prefs.set('phoneQuality','opus128')")
    await pg.reload(); await pg.wait_for_selector('.shelf .card')
    assert await pg.evaluate("Player.volLocked"), 'not under iPhone rules'
    await pg.goto(B+'#/album/al2'); await pg.wait_for_selector('.track'); await pg.click('.track >> nth=0')
    await pg.wait_for_function("!Player.audio.paused && Player.pos()>3", timeout=20000)
    info=await pg.evaluate("[navigator.audioSession.type, String(navigator.audioSession.state), Object.keys(__ms).join(',')]")
    print(f"  audioSession.type={info[0]} state={info[1]} | media-session handlers: {info[2]}")
    return ctx, pg

async def playlog(pg, since):
    rows=await pg.evaluate("(since)=>(store.get('playlog')||[]).filter(x=>x.t>=since).reverse()", since)
    return [f"+{(x['t']-since)/1000:4.1f}s @{x['pos']}s: {x['why']}" for x in rows]

async def moving(pg, ms=2500):
    """Playing and the position really advancing."""
    a=await pg.evaluate("Player.pos()"); await pg.wait_for_timeout(ms); b=await pg.evaluate("[Player.pos(), Player.audio.paused]")
    return (not b[1]) and b[0]>a+0.5, b[0]

async def call(pg, secs, hidden, hide_during=False):
    """iOS takes the sound: pause the element, refuse play() for `secs`, then end the call without a word to the page."""
    if hidden: await pg.evaluate("__vis(true)"); await pg.wait_for_timeout(1500)
    t0=await pg.evaluate("Date.now()"); p0=await pg.evaluate("Player.pos()")
    await pg.evaluate("window.__incall=true; __sysPause()")
    if hide_during: await pg.wait_for_timeout(300); await pg.evaluate("__vis(true)")
    await pg.wait_for_timeout(secs*1000)
    await pg.evaluate("window.__incall=false")      # the call is over; iOS sends nothing
    return t0, p0

def show(lines, flag):
    for l in lines: print('    log |', l)
    und=[l for l in lines if 'undefined' in l]
    if und: flag.append(len(und))

UND=[]
async def report(pg, t0, label, expect_back, ms=12000):
    await pg.wait_for_timeout(ms)
    ok,pos=await moving(pg)
    st=await pg.evaluate("[Player.audio.paused, !!Player.sysPaused, !!Player.interrupted, !!Player.resumeOnShow, !!Player.lockedNudge]")
    print(f"  {label}: playing={ok} at {pos:.1f} s | paused={st[0]} sysPaused={st[1]} interrupted={st[2]} resumeOnShow={st[3]} lockedNudge={st[4]}")
    show(await playlog(pg, t0), UND)
    if expect_back is not None: say(ok, expect_back)
    return ok

async def case_a(br, p, full=False, tail=''):
    ctx, pg = await setup(br, p, full)
    t0,p0=await call(pg, CALL, hidden=True) if not full else (None,None)
    if full:   # what 1.8.2 expects: statechange interrupted -> pause -> ... -> active
        await pg.evaluate("__vis(true)"); await pg.wait_for_timeout(1500)
        t0=await pg.evaluate("Date.now()")
        await pg.evaluate("window.__incall=true; __as('interrupted'); __sysPause()"); await pg.wait_for_timeout(CALL*1000)
        await pg.evaluate("window.__incall=false; __as('active')")
    return ctx, pg, t0

async def run(case, br, p):
    if case=='a':
        print(f'\na. A {CALL} s call with the phone locked; the call ends, nothing else happens')
        ctx,pg,t0=await case_a(br,p)
        await report(pg, t0, f'{CALL+12} s after the call began', 'locked: music comes back by itself after the call (1.8.2 "resumed after a call")')
    elif case=='0':
        print(f'\n0. Control: the same locked call with test_round10\'s stand-in (state + statechange), what 1.8.2 was written for')
        ctx,pg,t0=await case_a(br,p,full=True)
        await report(pg, t0, 'after "active"', 'control: with statechange the music comes back')
    elif case=='b':
        print(f'\nb. A {CALL} s locked call, then the listener unlocks the phone (Maré on screen)')
        ctx,pg,t0=await case_a(br,p)
        await report(pg, t0, 'call over, still locked', None, ms=5000)
        t1=await pg.evaluate("Date.now()"); await pg.evaluate("__vis(false)")
        await report(pg, t1, 'after unlocking', 'unlocked after a call: music comes back when Maré is on screen (1.8.2 resumeOnShow)', ms=4000)
    elif case=='c':
        print(f'\nc. A {CALL} s locked call, then the listener presses play on the lock screen')
        ctx,pg,t0=await case_a(br,p)
        await report(pg, t0, 'call over, still locked', None, ms=5000)
        t1=await pg.evaluate("Date.now()"); await pg.evaluate("__ms.play()")
        await report(pg, t1, 'after lock-screen play', 'lock-screen play after a call starts the music (with a reload)', ms=5000)
    elif case=='d':
        print('\nd. A 5 s Siri-like interruption, locked')
        ctx, pg = await setup(br, p)
        t0,p0=await call(pg, 5, hidden=True)
        await report(pg, t0, '17 s after it began', 'locked: music comes back by itself after a short interruption')
        t1=await pg.evaluate("Date.now()"); await pg.evaluate("__vis(false)")
        await report(pg, t1, 'after unlocking', 'after a short interruption: music comes back once Maré is on screen', ms=4000)
    elif case=='e':
        print(f'\ne. Maré open on screen; the call screen covers it for {CALL} s, then Maré is back on screen')
        ctx, pg = await setup(br, p)
        t0,p0=await call(pg, CALL, hidden=False, hide_during=True)
        await pg.wait_for_timeout(1000); await pg.evaluate("__vis(false)")
        await report(pg, t0, 'back on screen after the call', 'open: music comes back after the call (1.8.2 "resumed after a call")', ms=5000)
    elif case=='f':
        print(f'\nf. Maré open on screen, a {CALL} s interruption that never hides the page (e.g. answered on a watch)')
        ctx, pg = await setup(br, p)
        t0,p0=await call(pg, CALL, hidden=False)
        await report(pg, t0, 'after the interruption', 'open, never hidden: music comes back after the interruption')
    elif case=='g':
        print('\ng. Earbuds out with the phone locked (media-session pause), put back, then play from the lock screen (1.5.17)')
        ctx, pg = await setup(br, p)
        await pg.evaluate("__vis(true)"); await pg.wait_for_timeout(1500); t0=await pg.evaluate("Date.now()")
        await pg.evaluate("__ms.pause()"); await pg.wait_for_timeout(8000)
        ok,_=await moving(pg, 1500); say(not ok, 'earbuds out (locked): stays paused until the listener acts')
        await pg.evaluate("__ms.play()")
        await report(pg, t0, 'after lock-screen play', 'earbuds back + lock-screen play: music plays (with a reload)', ms=5000)
    elif case=='h':
        print('\nh. Earbuds out with Maré open (a plain pause from the system), then the play button')
        ctx, pg = await setup(br, p)
        t0=await pg.evaluate("Date.now()")
        await pg.evaluate("__sysPause()"); await pg.wait_for_timeout(6000)
        ok,_=await moving(pg, 1500); say(not ok, 'earbuds out (open): stays paused until the listener acts')
        await pg.evaluate("Player.toggle()")
        await report(pg, t0, 'after the play button', 'earbuds out, then play: music plays', ms=4000)
    await ctx.close()

async def main():
    get('__real?1')
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
        for c in ONLY:
            try: await run(c, br, p)
            except Exception as e: import traceback; traceback.print_exc(); say(False, f'case {c} could not run: {e!r}'[:300])
        await br.close()
    get('__real?0')
    if UND: print(f'note: {sum(UND)} Playback log line(s) contained "undefined" (refresh() prints audioSession.state, which Safari lacks)')
    print('RESULT:', 'OK' if not problems else f'PROBLEMS ({len(problems)}): '+' | '.join(problems))
asyncio.run(main())
