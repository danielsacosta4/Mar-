# Phone playback edge cases suspected in review (1.9.0). iPhone rules (no volume control -> one player), service worker
# in control, the owner's settings: streaming quality Original, phone playback quality Opus 128 (songs saved ahead).
# Each case prints "ok" when Maré copes and "PROBLEM" when the listener would hear a skip or a stop.
#  1  a saved copy cut short by the server's converter (HTTP says complete) -> stored, then the song stops halfway
#  2  a song playing from its saved copy whose time stops without an error -> rescued?
#  3  a new service worker (a new release) deletes the saved copies while the app still lists them
#  4  requests without a time limit: a copy download that never finishes; a ping that never answers
#  5  a network drop during a live song that has no copy (DROP=15 s by default; DROP=5 is ridden out in WebKit)
#  6  the phone playback quality changed while the song plays from its saved copy (Settings and the player-bar picker)
#  7  "Shuffle your library" (endless) after the app is reopened, and a refill request that fails once
#  8  the position after reopening with a queue longer than the 1000 songs Maré keeps (1100 songs, playing number 1051)
# Mock hooks used: /__real, /__conv, /__trickle, /__livefail, /__hangapi, /__hold, /__swver, /__down, /__navi (see mock_server.py).
import asyncio, sys, os, json, time
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')
get=lambda path: json.loads(urlopen(B+path).read())
ONLY=os.environ.get('CASES','12345')
INIT="""
Object.defineProperty(HTMLMediaElement.prototype,'volume',{configurable:true,get(){return 1},set(){}});   // like iOS
window.__rate=1; window.__tl=[];
setInterval(()=>{ try { Player.els.forEach(a=>{ if(a.playbackRate!==__rate) a.playbackRate=__rate; });
  const a=Player.audio, s=Player.current(); __tl.push([Date.now(), s&&s.id, +Player.pos().toFixed(2), a.paused, (a.getAttribute('src')||'').split('?')[0].replace(/^.*\\/rest\\//,'rest/')]); } catch(e) {} }, 250);
"""
problems=[]
def say(ok, text):
    print(('ok      ' if ok else 'PROBLEM ')+text)
    if not ok: problems.append(text)

async def setup(br, p):
    ctx=await br.new_context(**phone(p, 390, 844)); await ctx.add_init_script(INIT)
    pg=await ctx.new_page()
    pg.on('pageerror', lambda e: print('  page error:', e))
    await pg.goto(B)
    await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')
    await pg.evaluate("Prefs.set('quality','original'); Prefs.set('phoneQuality','opus128')")
    await pg.reload(); await pg.wait_for_selector('.shelf .card')
    await pg.wait_for_function("!!navigator.serviceWorker.controller", timeout=15000)
    assert await pg.evaluate("Player.volLocked && Ahead.phone()"), 'not in phone playback mode'
    return ctx, pg

async def play_album(pg, al='al2'):
    await pg.goto(B+'#/album/'+al); await pg.wait_for_selector('.track'); await pg.click('.track >> nth=0')
    await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)

async def playlog(pg, since):
    rows=await pg.evaluate("(since)=>(store.get('playlog')||[]).filter(x=>x.t>=since).reverse()", since)
    return [f"+{(x['t']-since)/1000:4.1f}s {x['title']} @{x['pos']}/{x['tag']}s: {x['why']}" for x in rows]

def show(lines):
    for l in lines: print('    log |', l)

def silences(tl, t0, t1=None):
    """Longest stretch (seconds) without the position moving, playing or not, between t0 and t1 (page ms)."""
    pts=[x for x in tl if x[0]>=t0 and (t1 is None or x[0]<=t1)]
    longest=cur=0; start=None
    for a,b in zip(pts, pts[1:]):
        moving = b[1]==a[1] and b[2]>a[2]+0.02 and not b[3]
        moving = moving or (b[1]!=a[1] and not b[3])
        if moving: start=None; cur=0
        else:
            start=start or a[0]; cur=(b[0]-start)/1000; longest=max(longest,cur)
    return round(longest,1)

def reached(tl, sid):
    return max([x[2] for x in tl if x[1]==sid] or [0])

async def wait_copies(pg, ids, timeout=25000):
    await pg.wait_for_function("(ids)=>ids.every(i=>Ahead.has(i))", arg=ids, timeout=timeout)

async def cache_keys(pg):
    return await pg.evaluate("(async()=>(await (await caches.open('mare-ahead')).keys()).map(r=>new URL(r.url).pathname))()")

def reset():
    for h in ('__conv?','__trickle?0','__livefail?0','__hangapi?0','__hold?','__swver?','__down?0'): get(h)

# ---------------------------------------------------------------------------------------------------------------------
async def case1(br, p):
    print('\n1. A saved copy cut short (converter stopped at 50%, reply complete as far as HTTP is concerned)')
    get('__conv?cut&so2_2')
    ctx, pg = await setup(br, p)
    await play_album(pg); await wait_copies(pg, ['so2_3'])
    await pg.wait_for_timeout(3000)
    keys=await cache_keys(pg); listed=await pg.evaluate('Ahead.has("so2_2")')
    print(f"  after saving ahead: so2_2 listed {listed}, in the cache {'/ahead/so2_2' in keys} | tries refused: {await pg.evaluate('Ahead.bad.so2_2||0')}")
    say(not listed and '/ahead/so2_2' not in keys, 'a copy cut to half is not kept as a complete copy')
    # The safety net: a short copy that got stored anyway (put there by hand, as an older release would have kept it).
    await pg.evaluate("""(async()=>{ const r=await fetch(API.stream('so2_2',{format:'opus',maxBitRate:128})); const b=await r.blob();
      const c=await caches.open('mare-ahead'); await c.put('/ahead/so2_2', new Response(b,{headers:{'Content-Type':'audio/wav','Content-Length':b.size}}));
      const l=Ahead.list().filter(k=>k!=='/ahead/so2_2'); l.push('/ahead/so2_2'); Ahead.remember(l); delete Ahead.bad.so2_2; })()""")
    get('__conv?')   # the live stream of the rest is whole
    t0=await pg.evaluate("Date.now()")
    await pg.evaluate("window.__rate=4; Player.next(false,'test: next')")
    await pg.wait_for_function("Player.current().id==='so2_2' && !Player.audio.paused && Player.pos()>0.5")
    src=await pg.evaluate("Player.audio.getAttribute('src')"); shown=await pg.evaluate("Player.dur()")
    print(f"  song 2 plays from {src}; Maré shows its length as {shown:.0f} s (tag 54 s)")
    try: await pg.wait_for_function("Player.current().id!=='so2_2'", timeout=40000)
    except Exception: pass
    tl=await pg.evaluate("__tl"); lines=await playlog(pg, t0); show(lines)
    r=reached(tl, 'so2_2'); now=await pg.evaluate("Player.current().id")
    print(f"  so2_2 got to {r:.0f} s of 54 s, then the player moved on to {now}")
    say(r>=50 or now=='so2_2', f'song 2 with a cut saved copy got to {r:.0f} s of 54 s (below 50 = the listener loses the rest of the song)')
    await ctx.close(); reset()

# ---------------------------------------------------------------------------------------------------------------------
async def case2(br, p):
    print('\n2. A song playing from its saved copy whose time stops without an error')
    print('  (simulated: sw.js answers /ahead/ from memory and has no hook to hold an answer, so the element is switched to')
    print('   a mock URL that sends 3 s and then nothing, keeping el._local = true as for a saved copy)')
    ctx, pg = await setup(br, p)
    await play_album(pg); await wait_copies(pg, ['so2_2'])
    await pg.evaluate("Player.next(false,'test: next')")
    await pg.wait_for_function("Player.current().id==='so2_2' && Player.audio._local && !Player.audio.paused && Player.pos()>0.3")
    for local in (True, False):
        t0=await pg.evaluate("Date.now()")
        await pg.evaluate("""([url,local])=>{const a=Player.audio; Player.ownPause=Date.now(); a.src=url; a._local=local; a._offset=0; a.play().catch(()=>{});}""", [B+'__hold?so2_2', local])
        await pg.wait_for_timeout(20000)
        tl=await pg.evaluate("__tl"); lines=await playlog(pg, t0)
        st=await pg.evaluate("[Player.audio.paused, Player.pos(), Player.audio.getAttribute('src').split('?')[0].slice(-22), Player.audio.error&&Player.audio.error.code]")
        print(f"  {'saved copy (el._local)' if local else 'control: same stuck answer on a LIVE stream'}: after 20 s paused={st[0]} at {st[1]:.1f} s, src …{st[2]}, error={st[3]}, longest silence {silences(tl,t0)} s")
        show(lines)
        rescued=any('stalled' in l or 'resum' in l or 'error' in l for l in lines)
        if local: say(rescued, 'a song stuck while playing from its saved copy is rescued (reload the copy, then live)')
        else: print(f"  control rescued: {rescued}")
        get('__hold?'); await pg.wait_for_timeout(500)
        if local:   # back to the copy for the control run
            await pg.evaluate("Player.reload(Player.current(), 0)"); await pg.wait_for_timeout(1500)
    await ctx.close(); reset()

# ---------------------------------------------------------------------------------------------------------------------
async def case3(br, p):
    print('\n3. A new service worker activates (a new release) while songs are saved ahead')
    ctx, pg = await setup(br, p)
    await play_album(pg); await wait_copies(pg, ['so2_1','so2_2','so2_3','so2_4'])
    get('__conv?slow8&so2_5')            # the copy of song 5 will be on its way when the new worker takes over
    await pg.evaluate("Player.next(false,'test: next')")
    await pg.wait_for_function("Player.current().id==='so2_2' && !Player.audio.paused && Player.pos()>0.3")
    print('  song 2 plays from', await pg.evaluate("Player.audio.getAttribute('src')"))
    await pg.wait_for_timeout(2500)
    inflight=await pg.evaluate("Ahead.busy")
    get('__swver?test14')
    t0=await pg.evaluate("Date.now()")
    await pg.evaluate("""(async()=>{ const r=await navigator.serviceWorker.getRegistration(); await r.update(); })()""")
    await pg.wait_for_function("(async()=>{const r=await navigator.serviceWorker.getRegistration(); return !r.installing && !r.waiting})()", timeout=20000)
    await pg.wait_for_timeout(1500)
    print('  new worker active:', await pg.evaluate("(async()=>{const r=await fetch('sw.js'); return (await r.text()).match(/VERSION = '([^']+)'/)[1]})()"),
          '| copy of song 5 in flight at that moment:', inflight)
    listed=await pg.evaluate("Ahead.list()"); keys=await cache_keys(pg)
    print(f"  just after activation: listed {listed} | in the cache {keys}")
    say(set(listed)<=set(keys), f'the saved copies survive a new release ({len(listed)} listed, {len(keys)} actually there)')
    await pg.wait_for_timeout(9000)     # song 5's copy arrives and is stored into the deleted cache
    listed=await pg.evaluate("Ahead.list()"); keys=await cache_keys(pg)
    print(f"  after the in-flight copy finished: listed {listed} | in the cache {keys}")
    say('/ahead/so2_5' not in listed or '/ahead/so2_5' in keys, 'a copy finished during the switch is listed only if it is really stored')
    s2=await pg.evaluate("[Player.current().id, Player.audio.paused, Player.pos()]"); print('  song 2 meanwhile:', s2)
    errs=0
    for n in range(3):
        before=await pg.evaluate("Date.now()")
        await pg.evaluate("Player.next(false,'test: next')"); await pg.wait_for_timeout(3500)
        lines=await playlog(pg, before)
        st=await pg.evaluate("[Player.current().id, Player.audio.paused, Player.pos(), (Player.audio.getAttribute('src')||'').split('?')[0]]")
        print(f"  next -> {st[0]}: paused={st[1]} pos={st[2]:.1f} src={st[3]}"); show(lines)
        errs+=any(': error' in l for l in lines)
    tl=await pg.evaluate("__tl")
    print(f"  longest silence after the switch: {silences(tl, t0)} s")
    say(errs==0, f'next songs start cleanly after a new release ({errs} of 3 started with an error, then streamed live)')
    await ctx.close(); reset()

# ---------------------------------------------------------------------------------------------------------------------
async def case4(br, p):
    print('\n4a. The playing song\'s copy download never finishes')
    get('__conv?hang&so2_1')
    ctx, pg = await setup(br, p)
    await play_album(pg)
    await pg.wait_for_timeout(25000)
    st=await pg.evaluate("[Ahead.busy, Ahead.list()]")
    print(f"  after 25 s: Ahead.busy={st[0]} (busy again = the stuck song gets one more try), saved: {st[1]}")
    say(any('so2_2' in k for k in st[1]) and any('so2_3' in k for k in st[1]), 'one stuck copy download does not block the copies of the next songs')
    await pg.evaluate("Player.next(false,'test: next')"); await pg.wait_for_timeout(1500)
    print('  song 2 plays from', await pg.evaluate("Player.audio.getAttribute('src').split('?')[0]"), '(live: nothing was saved)')
    get('__conv?'); await pg.wait_for_timeout(3000)
    print('  once the stuck download is let go: busy', await pg.evaluate("Ahead.busy"))
    await ctx.close(); reset()

    print('\n4b. A live song breaks while the server answers nothing at all (ping without a time limit)')
    get('__conv?fail'); get('__trickle?1')
    ctx, pg = await setup(br, p)
    await play_album(pg); await pg.wait_for_timeout(6000)
    t0=await pg.evaluate("Date.now()")
    get('__hangapi?1'); get('__livefail?1')
    await pg.wait_for_timeout(25000)
    mid=await playlog(pg, t0)
    st=await pg.evaluate("[Player.audio.paused, Player.pos(), Offline.offline]")
    print(f"  25 s with the server silent: paused={st[0]} at {st[1]:.1f} s, offline={st[2]}"); show(mid)
    t1=await pg.evaluate("Date.now()")
    get('__hangapi?0'); get('__livefail?0')
    try: await pg.wait_for_function("!Player.audio.paused && (()=>{const t=__tl.slice(-4); return t.length===4 && t[3][2]>t[0][2]+0.2})()", timeout=20000)
    except Exception: pass
    took=(await pg.evaluate("Date.now()")-t1)/1000
    lines=await playlog(pg, t1); show(lines)
    tl=await pg.evaluate("__tl")
    print(f"  playing again {took:.1f} s after the server answered; longest silence {silences(tl, t0)} s")
    rows=await pg.evaluate("(since)=>(store.get('playlog')||[]).filter(x=>x.t>=since).reverse()", t0)
    err=next((x['t'] for x in rows if x['why'].startswith('error')), None); after=next((x['t'] for x in rows if err and x['t']>err and not x['why'].startswith('error')), None)
    waited=round(((after or t1)-err)/1000,1) if err else 0
    print(f"  from the error to Maré's next step: {waited} s (the server stayed silent for {(t1-t0)/1000:.0f} s)")
    if err: say(waited<6, f'after a stream error Maré acts without waiting for an unanswered ping (it waited {waited} s, until the server answered)')
    skipped=[l for l in lines+mid if 'skipped after error' in l]
    say(not skipped, 'the broken song is picked up where it stopped once the server answers'+(' (it was SKIPPED: the stall reload had already used up resume() at that position, and a failed reload makes no progress, so resume() refused)' if skipped else ''))
    await ctx.close(); reset()

# ---------------------------------------------------------------------------------------------------------------------
async def drop(pg, secs=int(os.environ.get('DROP','15')), watch=30):
    """Network gone for a few seconds at ~8 s into a live, half-loaded song; then watch."""
    await pg.wait_for_function("Player.pos()>8", timeout=20000)
    t0=await pg.evaluate("Date.now()"); s0=await pg.evaluate("[Player.current().id, Player.pos()]")
    get('__down?1'); await pg.wait_for_timeout(secs*1000); get('__down?0'); get('__trickle?400000')   # back, and quick (a reload must not wait for the trickle)
    t1=await pg.evaluate("Date.now()")
    await pg.wait_for_timeout(watch*1000)
    tl=await pg.evaluate("__tl"); lines=await playlog(pg, t0)
    st=await pg.evaluate("[Player.current().id, Player.audio.paused, Player.pos(), Offline.offline]")
    trace=[f"{(x[0]-t0)/1000:.0f}s:{x[1][-1]}@{x[2]:.0f}{'P' if x[3] else ''}" for x in tl if x[0]>=t0][::10]
    print('    trace (time since drop: song@pos, P = paused):', ' '.join(trace))
    return t0, t1, s0, st, tl, lines

async def case5(br, p):
    print(f"\n5a. A {os.environ.get('DROP','15')} s network drop during a live song with no copy (the next songs are saved)")
    get('__conv?fail&so2_1'); get('__trickle?1')
    ctx, pg = await setup(br, p)
    await play_album(pg); await wait_copies(pg, ['so2_2','so2_3'])
    t0,t1,s0,st,tl,lines=await drop(pg)
    show(lines)
    r=reached(tl,'so2_1')
    print(f"  dropped at {s0[1]:.0f} s of {s0[0]}; 30 s after the network came back: playing {st[0]} paused={st[1]} at {st[2]:.0f} s, offline={st[3]}; so2_1 got to {r:.0f} of 47 s")
    say(st[0]=='so2_1' or r>=44, 'a drop does not skip the rest of the playing song'+('' if st[0]=='so2_1' or r>=44 else f' (it jumped to the next saved song at {r:.0f} s of 47 s)'))
    await ctx.close(); reset()

    print('\n5b. The same drop with nothing saved')
    get('__conv?fail'); get('__trickle?1')
    ctx, pg = await setup(br, p)
    await play_album(pg)
    t0,t1,s0,st,tl,lines=await drop(pg)
    show(lines)
    print(f"  dropped at {s0[1]:.0f} s; 30 s after the network came back: {st[0]} paused={st[1]} at {st[2]:.0f} s, offline={st[3]}; longest silence {silences(tl,t0)} s")
    say(not st[1], 'music starts again by itself once the network is back'+(' (it stays paused until the listener presses play)' if st[1] else ''))
    say(silences(tl,t1)<12, f'music is moving again soon after the network is back (longest silence after it came back: {silences(tl,t1)} s)')
    await ctx.close(); reset()


# ---------------------------------------------------------------------------------------------------------------------
async def elstate(pg):
    return await pg.evaluate("""(()=>{const a=Player.audio, b=a.buffered; return {id:Player.current().id, paused:a.paused, ended:a.ended,
      rs:a.readyState, ns:a.networkState, err:a.error&&a.error.code, t:+a.currentTime.toFixed(1), local:!!a._local,
      src:(a.getAttribute('src')||'').split('?')[0].replace(/^.*\\/rest\\//,'rest/'), loaded:b.length?+b.end(b.length-1).toFixed(1):0,
      has:Ahead.has(Player.current().id), saved:Ahead.list().length, phone:Ahead.phone()}})()""")

# What the service worker now answers for the file the player is reading (an iPhone keeps asking for small ranges of it
# while it plays): status, total size, and the first bytes (OggS = the Opus copy, ID3 / ff fb = an MP3).
PROBE="""(async()=>{ const u=Player.audio.getAttribute('src'); if(!u||!u.startsWith('/ahead/')) return {src:u&&u.split('?')[0].slice(0,30)};
  const r=await fetch(u,{headers:{Range:'bytes=0-3'}}); const b=new Uint8Array(await r.arrayBuffer());
  return {src:u, status:r.status, total:(r.headers.get('Content-Range')||'').split('/')[1]||null, head:String.fromCharCode(...b).replace(/[^ -~]/g,'.')}; })()"""

async def case6(br, p):
    print('\n6. The phone playback quality is changed while the song plays from its saved copy (Settings select, then the player-bar picker)')
    print('   (real Opus / MP3 copies: the mock imitates Navidrome\'s converter, /__navi?1)')
    for via in ('settings', 'picker'):
        for to in ('high', 'original', 'opus128'):
            start='high' if to=='opus128' else 'opus128'
            label=f"{via}: {start} -> {to}"
            print(f'\n  6 [{label}]')
            get('__navi?1')
            ctx, pg = await setup(br, p)
            if start!='opus128': await pg.evaluate(f"Prefs.set('phoneQuality','{start}')")
            await play_album(pg, 'al2'); await wait_copies(pg, ['so2_2'])
            await pg.evaluate("Player.next(false,'test: next')")
            await pg.wait_for_function("Player.current().id==='so2_2' && Player.audio._local && !Player.audio.paused && Player.pos()>0.3")
            await pg.wait_for_timeout(1500)
            before=await pg.evaluate(PROBE)
            print('   before:', await elstate(pg), '| file:', before)
            if via=='settings':
                await pg.evaluate("location.hash='#/settings'"); await pg.wait_for_selector('[data-pref=phoneQuality]')
                t0=await pg.evaluate("Date.now()")
                await pg.select_option('[data-pref=phoneQuality]', to)
            else:
                t0=await pg.evaluate("Date.now()")
                await pg.evaluate(f"""(async()=>{{ let it=null; const o=Menu.open; Menu.open=(a,list)=>{{ it=list.find(x=>x.key==='pq-{to}'); }};
                    try {{ Quality.pick(document.body); }} finally {{ Menu.open=o; }} if (it) await it.run(); }})()""")
            seen=[]
            for i in range(8):   # what the player's file is, every half second (the new copy is saved under the same name)
                pr=await pg.evaluate(PROBE); seen.append(pr)
                await pg.wait_for_timeout(500)
            await pg.wait_for_timeout(8000)
            st=await elstate(pg); tl=await pg.evaluate("__tl"); sil=silences(tl, t0)
            print('   12 s later:', st); show(await playlog(pg, t0))
            uniq=[]
            for x in seen:
                k=(x.get('status'), x.get('head'), x.get('total')) if x.get('status') else ('live', x.get('src'))
                if k not in uniq: uniq.append(k)
            print('   what the player\'s file answers after the change (in order):', uniq)
            say(sil<8 and not st['paused'], f'[{label}] music keeps moving after the change (longest silence {sil} s)')
            pulled=[k for k in uniq if k[0]!='live' and (k[0]!=206 or k[1]!=before.get('head') or k[2]!=before.get('total'))]
            say(not pulled, f'[{label}] the file under the playing song is not taken away or swapped'+
                (f" (the player still reads {before['src']}, {before['head']}… {before['total']} bytes; the service worker then answered {pulled}."
                 " An iPhone asks for the file piece by piece while it plays, so the rest of the song would be a 404 or another file's bytes)" if pulled else ''))
            await ctx.close(); reset(); get('__navi?0')

    print('\n6b. Not Maré: how the long audit (audit_iphone.py run_G) reaches Settings: page.goto(<url>#/settings)')
    ctx, pg = await setup(br, p)
    await play_album(pg)
    for n in (1, 2):
        await pg.wait_for_timeout(4000); p0=await pg.evaluate("Player.pos()")
        await pg.evaluate("window.__same=1")
        await pg.goto(B+'#/settings'); await pg.wait_for_selector('[data-pref=phoneQuality]'); await pg.wait_for_timeout(1500)
        st=await elstate(pg)
        print(f"   goto #/settings, time {n} (from {'an album page' if n==1 else '#/settings'}): same page {await pg.evaluate('window.__same===1')}, paused {st['paused']}, song at {st['t']} s (was {p0:.1f} s)")
    print('   -> when the page is already at #/settings, goto loads the page again: Maré restarts paused (as after iOS closes the app),')
    print('      and the audit counts that as a stop that nothing it does afterwards (seek, another quality change) can end.')
    await ctx.close(); reset()

# ---------------------------------------------------------------------------------------------------------------------
END="""window.__toEnd && clearInterval(__toEnd); window.__rate=4;
  window.__toEnd=setInterval(()=>{ try { if (!Player.audio.paused && Player.dur()>8 && Player.pos()>0.5 && Player.pos()<Player.dur()-4) Player.seek(Player.dur()-3); } catch(e) {} }, 700);"""
FAILONCE="""(n)=>{ window.__rsFail=n; window.__rsCalls=0; if (window.__rsWrapped) return; window.__rsWrapped=1; const o=API.call;
  API.call=function(m,...a){ if (m==='getRandomSongs') { __rsCalls++; if (__rsFail>0) { __rsFail--; return Promise.reject(new Error('test: getRandomSongs refused')); } } return o.call(API,m,...a); }; }"""
RSTATE="[Player.queue.length, Player.index, Player.audio.paused, Player.current()&&Player.current().id, Radio.state?Radio.state.label:null, +Player.pos().toFixed(1)]"

async def start_shuffle(pg):
    await pg.evaluate("actions['mix-library']()")
    await pg.wait_for_function("Radio.state && Radio.state.kind==='library' && !Player.audio.paused && Player.pos()>0.2", timeout=20000)

async def run_out(pg, n0, secs=60):
    """Let the songs at the end of the queue end (each one is moved to 3 s before its end). Returns when the queue grew,
    or when the player has stopped at the last song, or after secs."""
    await pg.evaluate(END)
    try:
        await pg.wait_for_function("""(n0)=>Player.queue.length>n0 && Player.index>=n0-1 && !Player.audio.paused
            || (Player.index===Player.queue.length-1 && Player.audio.paused && (store.get('playlog')||[])[0]?.why==='ended')""", arg=n0, timeout=secs*1000)
    except Exception: pass
    await pg.evaluate("clearInterval(__toEnd); window.__rate=1")
    t1=await pg.evaluate("Date.now()")
    await pg.wait_for_timeout(5000)
    tl=await pg.evaluate("__tl")
    print('    after it ended / grew (s: song@pos, P = paused):', ' '.join([f"{(x[0]-t1)/1000:.0f}s:{x[1]}@{x[2]:.0f}{'P' if x[3] else ''}" for x in tl if x[0]>=t1-3000][::4]))
    return await pg.evaluate(RSTATE)

async def case7(br, p):
    print('\n7a. Control: "Shuffle your library" without reopening; jump to the third-last song and let the songs end')
    ctx, pg = await setup(br, p)
    await start_shuffle(pg)
    n0=await pg.evaluate("Player.queue.length"); print(f"  library shuffle started: {await pg.evaluate(RSTATE)} (queue, index, paused, song, radio, pos)")
    t0=await pg.evaluate("Date.now()")
    await pg.evaluate("Player.jump(Player.queue.length-3)")
    st=await run_out(pg, n0); show(await playlog(pg, t0))
    print(f"  after: queue {n0} -> {st[0]}, at {st[1]}, paused={st[2]}, radio={st[4]!r}")
    say(st[0]>n0 and not st[2], 'control: the endless shuffle adds songs before the queue runs out')
    await ctx.close(); reset()

    print('\n7b. The app is reopened during "Shuffle your library" (iOS closed it; the listener reopens Maré and taps play)')
    ctx, pg = await setup(br, p)
    await start_shuffle(pg)
    await pg.wait_for_timeout(2000)
    before=await pg.evaluate(RSTATE); n0=before[0]
    await pg.reload(); await pg.wait_for_selector('.shelf .card')
    await pg.wait_for_function("Player.current() && Player.audio.getAttribute('src')", timeout=15000)
    after=await pg.evaluate(RSTATE)
    print(f"  before reopening: queue {before[0]}, at {before[1]}, radio {before[4]!r} | after: queue {after[0]}, at {after[1]}, paused={after[2]}, radio {after[4]!r}")
    print(f"  the player bar's queue title / 'Save Queue' name: {await pg.evaluate('Radio.label()')!r}")
    await pg.evaluate("Player.toggle()")   # the listener taps play
    await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)
    t0=await pg.evaluate("Date.now()")
    await pg.evaluate("Player.jump(Player.queue.length-3)")
    st=await run_out(pg, n0); lines=await playlog(pg, t0); show(lines)
    print(f"  after the last songs: queue {n0} -> {st[0]}, at {st[1]} of {st[0]}, paused={st[2]} at {st[5]} s, radio={st[4]!r}")
    say(after[4] is not None, 'the endless shuffle is still on after the app is reopened')
    say(st[0]>n0 and not st[2], 'after reopening, "Shuffle your library" keeps adding songs'+('' if st[0]>n0 and not st[2] else
        f' (the queue stayed at {st[0]}: the last song ended, Maré paused and went back to 0:00 of it)'))
    await ctx.close(); reset()

    for label, back in (('when 4 songs are left (refill tries again at every song change)', 5), ('on the last song (its only chance)', 1)):
        print(f"\n7c. A refill request (getRandomSongs) that fails once, {label}")
        ctx, pg = await setup(br, p)
        await start_shuffle(pg)
        n0=await pg.evaluate("Player.queue.length")
        await pg.evaluate(FAILONCE, 1)
        t0=await pg.evaluate("Date.now()")
        await pg.evaluate(f"Player.jump(Player.queue.length-{back})")
        await pg.wait_for_timeout(2500)
        mid=await pg.evaluate(f"[Player.queue.length, __rsCalls, __rsFail, Radio.state&&Radio.state.busy]")
        print(f"  right after the jump: queue {mid[0]} (was {n0}), getRandomSongs asked {mid[1]}x, failure used: {mid[2]==0}, busy={mid[3]}")
        st=await run_out(pg, n0); lines=await playlog(pg, t0); show(lines)
        calls=await pg.evaluate("__rsCalls")
        print(f"  after the last songs: queue {n0} -> {st[0]}, at {st[1]}, paused={st[2]}; getRandomSongs asked {calls}x in all")
        say(st[0]>n0 and not st[2], f'a refill that failed once is tried again before the queue runs out ({label})'+('' if st[0]>n0 and not st[2] else
            ' (no retry: the queue ran out and the music stopped)'))
        await ctx.close(); reset()

# ---------------------------------------------------------------------------------------------------------------------
async def case8(br, p):
    print('\n8. Reopening with a queue of 1100 songs while song 1051 plays (Maré keeps at most 1000)')
    ctx, pg = await setup(br, p)
    # 1100 distinct songs: copies of the library's songs under new ids (the mock streams any id; 8 s each).
    await pg.evaluate("""(async()=>{ const r=await API.call('getRandomSongs',{size:500}); const lib=r.randomSongs.song;
      const list=Array.from({length:1100},(_,i)=>({...lib[i%lib.length], id:'mx'+i, title:'Long Queue '+(i+1), duration:8, track:i+1}));
      Player.playList(list, 1050, {shuffle:false}); return Player.queue.length; })()""")
    await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)
    await pg.evaluate("Player.toggle()")   # paused, so the song can't end before the reopen
    before=await pg.evaluate("[Player.queue.length, Player.index, Player.current().id, Player.current().title, +Player.pos().toFixed(1)]")
    saved=await pg.evaluate("(()=>{ Player.persist(); const s=store.get('player'); return [s.queue.length, s.index, s.queue[s.index]&&s.queue[s.index].id]; })()")
    print(f"  before reopening: queue {before[0]}, index {before[1]}, playing {before[2]} {before[3]!r} at {before[4]} s")
    print(f"  what is saved: {saved[0]} songs, index {saved[1]} (the saved song at that index: {saved[2]})")
    await pg.reload(); await pg.wait_for_selector('.shelf .card')
    await pg.wait_for_function("!!Player.current()", timeout=15000)
    after=await pg.evaluate("[Player.queue.length, Player.index, Player.current().id, Player.current().title, +Player.pos().toFixed(1)]")
    print(f"  after reopening: queue {after[0]}, index {after[1]}, current {after[2]} {after[3]!r}")
    say(after[2]==before[2], f"the same song is there after reopening (was {before[3]!r}, now {after[3]!r})")
    say(after[0]-after[1]-1 > 0, f"songs still to come after reopening: {after[0]-after[1]-1} (were {before[0]-before[1]-1})")
    await ctx.close(); reset()

async def main():
    reset(); get('__real?1')
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
        for n,fn in (('1',case1),('2',case2),('3',case3),('4',case4),('5',case5),('6',case6),('7',case7),('8',case8)):
            if n in ONLY:
                try: await fn(br, p)
                except Exception as e: import traceback; traceback.print_exc(); say(False, f'case {n} could not run: {e!r}'[:300]); reset()
        await br.close()
    get('__real?0'); reset()
    print('RESULT:', 'OK' if not problems else f'PROBLEMS ({len(problems)}): '+' | '.join(problems))
asyncio.run(main())
