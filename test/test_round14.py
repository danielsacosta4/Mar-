# Phone playback edge cases suspected in review (1.9.0). iPhone rules (no volume control -> one player), service worker
# in control, the owner's settings: streaming quality Original, phone playback quality Opus 128 (songs saved ahead).
# Each case prints "ok" when Maré copes and "PROBLEM" when the listener would hear a skip or a stop.
#  1  a saved copy cut short by the server's converter (HTTP says complete) -> stored, then the song stops halfway
#  2  a song playing from its saved copy whose time stops without an error -> rescued?
#  3  a new service worker (a new release) deletes the saved copies while the app still lists them
#  4  requests without a time limit: a copy download that never finishes; a ping that never answers
#  5  a network drop during a live song that has no copy (DROP=15 s by default; DROP=5 is ridden out in WebKit)
# Mock hooks used: /__real, /__conv, /__trickle, /__livefail, /__hangapi, /__hold, /__swver, /__down (see mock_server.py).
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
    await play_album(pg); await wait_copies(pg, ['so2_2','so2_3'])
    sizes=await pg.evaluate("(async()=>{const c=await caches.open('mare-ahead'); const o={}; for (const k of ['so2_2','so2_3']) o[k]=(await (await c.match('/ahead/'+k)).blob()).size; return o})()")
    print(f"  stored copies: so2_2 {sizes['so2_2']} bytes (cut), so2_3 {sizes['so2_3']} bytes (whole) | listed as saved: {await pg.evaluate('Ahead.has(\"so2_2\")')}")
    say(sizes['so2_2']>=sizes['so2_3']*0.9, 'a copy cut to half is not kept as a complete copy')
    t0=await pg.evaluate("Date.now()")
    await pg.evaluate("window.__rate=4; Player.next(false,'test: next')")
    await pg.wait_for_function("Player.current().id==='so2_2' && !Player.audio.paused && Player.pos()>0.5")
    src=await pg.evaluate("Player.audio.getAttribute('src')"); shown=await pg.evaluate("Player.dur()")
    print(f"  song 2 plays from {src}; Maré shows its length as {shown:.0f} s (tag 54 s)")
    try: await pg.wait_for_function("Player.current().id!=='so2_2'", timeout=30000)
    except Exception: pass
    tl=await pg.evaluate("__tl"); lines=await playlog(pg, t0); show(lines)
    r=reached(tl, 'so2_2'); now=await pg.evaluate("Player.current().id")
    print(f"  so2_2 got to {r:.0f} s of 54 s, then the player moved on to {now}")
    say(r>=50 or now=='so2_2', f'the cut copy made song 2 skip at {r:.0f} s of 54 s (the listener loses the second half; nothing streams the rest)')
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
        if local: say(rescued, 'a song stuck while playing from its saved copy is rescued (stallCheck skips el._local; no log line, silent until the listener acts)')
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
    print(f"  after 25 s: Ahead.busy={st[0]}, saved: {st[1]}")
    say(not st[0] and any('so2_2' in k for k in st[1]), 'one stuck copy download does not block the copies of the next songs')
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
      rs:a.readyState, ns:a.networkState, err:a.error&&a.error.code, t:+a.currentTime.toFixed(2), local:!!a._local,
      src:(a.getAttribute('src')||'').split('?')[0].replace(/^.*\\/rest\\//,'rest/'), loaded:b.length?+b.end(b.length-1).toFixed(1):0,
      dur:+Player.dur().toFixed(1), has:Ahead.has(Player.current().id), saved:Ahead.list().length, phone:Ahead.phone(), diag:Player.diag()}})()""")

async def moving(pg, secs=3):
    p0=await pg.evaluate("Player.pos()"); await pg.wait_for_timeout(secs*1000); p1=await pg.evaluate("Player.pos()")
    return p1>p0+0.5

async def case6(br, p):
    """The phone playback quality is changed in Settings while a song plays from its saved copy."""
    print('\n6. Phone playback quality changed in Settings while the song plays from its saved copy')
    variants=[(t, full, via) for via in ('settings','picker') for t in ('high','original','opus128') for full in (True, False)]
    only=os.environ.get('CASE6')   # e.g. CASE6=high,full,settings
    for to, full, via in variants:
        if only and only!=f"{to},{'full' if full else 'part'},{via}": continue
        start='high' if to=='opus128' else 'opus128'
        label=f"{via}: {start} -> {to}, song {'fully' if full else 'partly'} loaded"
        print(f'\n  6 [{label}]')
        if os.environ.get('NAVI','1')=='1': get('__navi?1')
        ctx, pg = await setup(br, p)
        if start!='opus128': await pg.evaluate(f"Prefs.set('phoneQuality','{start}')")
        print('   CAN_OPUS', await pg.evaluate("CAN_OPUS"), '| tag now', await pg.evaluate("Ahead.tag()"))
        await play_album(pg, 'al2'); first=await pg.evaluate("Player.current().id"); second=await pg.evaluate("Player.queue[Player.index+1].id")
        await wait_copies(pg, [second])
        await pg.evaluate("Player.next(false,'test: next')")
        await pg.wait_for_function("(id)=>Player.current().id===id && Player.audio._local && !Player.audio.paused && Player.pos()>0.3", arg=second)
        if full: await pg.wait_for_function("(()=>{const b=Player.audio.buffered; return b.length && b.end(b.length-1)>=Player.audio.duration-0.5})()", timeout=15000)
        await pg.wait_for_timeout(1500)
        print('   before:', await elstate(pg))
        if via=='settings':
            await pg.evaluate("location.hash='#/settings'"); await pg.wait_for_selector('[data-pref=phoneQuality]')
        t0=await pg.evaluate("Date.now()")
        if via=='settings':
            await pg.select_option('[data-pref=phoneQuality]', to)
        else:
            await pg.evaluate(f"""(async()=>{{ const it={{}}; const orig=Menu.open; Menu.open=(a,list)=>{{ Object.assign(it, list.find(x=>x.key==='pq-{to}')); }};
                Quality.pick(document.body); Menu.open=orig; if (it.run) await it.run(); }})()""")
        await pg.wait_for_timeout(500)
        print('   just after:', await elstate(pg))
        print('   cache now:', await cache_keys(pg), '| tag', await pg.evaluate("Ahead.tag()"))
        await pg.wait_for_timeout(12000)
        st=await elstate(pg); tl=await pg.evaluate("__tl")
        print('   12 s later:', st)
        show(await playlog(pg, t0))
        sil=silences(tl, t0)
        print(f'   longest silence since the change: {sil} s')
        stopped=sil>=8 and st['id']==second
        say(not stopped, f'[{label}] music keeps playing after the quality change'+(f" (silent {sil} s; el paused={st['paused']} rs={st['rs']} ns={st['ns']} err={st['err']} src={st['src']})" if stopped else ''))
        if stopped:
            for what, js in (('tap on the progress bar (seekFraction 0.5)', "Player.seekFraction(0.5)"), ('play/pause twice', "Player.toggle(); setTimeout(()=>Player.toggle(), 400)"), ('next', "Player.next(false,'test: next')")):
                t1=await pg.evaluate("Date.now()")
                await pg.evaluate(js); ok=await moving(pg, 4)
                st=await elstate(pg)
                print(f"   after {what}: moving={ok} {st}"); show(await playlog(pg, t1))
                if ok: break
        await ctx.close(); reset(); get('__navi?0')

async def main():
    reset(); get('__real?1')
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
        for n,fn in (('1',case1),('2',case2),('3',case3),('4',case4),('5',case5),('6',case6)):
            if n in ONLY:
                try: await fn(br, p)
                except Exception as e: import traceback; traceback.print_exc(); say(False, f'case {n} could not run: {e!r}'[:300]); reset()
        await br.close()
    get('__real?0'); reset()
    print('RESULT:', 'OK' if not problems else f'PROBLEMS ({len(problems)}): '+' | '.join(problems))
asyncio.run(main())
