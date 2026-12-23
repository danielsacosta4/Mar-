# 1.9.2: the sleep timer. From the playing song's "…" menu (not from song rows): 15–60 min, end of this song, end of
# this album, turn off. A minutes timer fades out over the last 10 s on computers and pauses; on iPhone (no volume
# control) it only pauses. "End of song / album" never cuts a song: at the next automatic change Maré loads the next
# song and leaves it paused (desktop: the gapless switch must not happen; iPhone: one player, the end of the song).
# Runs twice: computer rules (two players, gapless) at 1280x800 and iPhone rules (volume can't be set) at 390x844.
# Screenshots of the moon and the menus, light and dark, go to the folder given as the first argument.
import asyncio, sys, os, json
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')
get=lambda path: json.loads(urlopen(B+path).read())
IPHONE="""
window.__volSets=0;
Object.defineProperty(HTMLMediaElement.prototype,'volume',{configurable:true,get(){return 1},set(){ window.__volSets++; }});   // like iOS
"""
problems=[]
def check(label, ok, extra=''):
    print(('  ok      ' if ok else '  FAIL    ')+label+(f'  {extra}' if extra else ''))
    if not ok: problems.append(label)

async def login(pg):
    await pg.goto(B); await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')

async def run(p, br, kind):
    mobile = kind=='iphone'
    ctx=await br.new_context(**(phone(p, 390, 844) if mobile else dict(viewport={'width':1280,'height':800})))
    if mobile: await ctx.add_init_script(IPHONE)
    pg=await ctx.new_page(); errs=[]
    pg.on('pageerror', lambda e: errs.append(str(e)))
    await login(pg); await pg.reload(); await pg.wait_for_selector('.shelf .card'); await pg.wait_for_timeout(800)
    E=pg.evaluate
    print(f'== {kind} rules ({NAME}): volLocked', await E("Player.volLocked"), '| touch', await E("document.documentElement.classList.contains('touch')"))
    check('the rules are the intended ones', await E("Player.volLocked")==mobile)

    async def menu_keys(): return await pg.eval_on_selector_all('#menu:not([hidden]) [data-mi]', "e=>e.map(x=>x.dataset.mi)")
    async def toast(): return (await E("document.querySelector('#toast').textContent")).strip()
    async def log(n=6): return await E(f"(store.get('playlog')||[]).slice(0,{n}).map(x=>x.why)")
    async def close_menu(): await E("Menu.close()")
    async def play(al, i, extra=None):
        # The songs of an album (and optionally a second album after it), starting at song i.
        await E("""async ([al,i,extra])=>{ const a=(await albumSongs(al)).songs, b=extra?(await albumSongs(extra)).songs:[];
            Player.repeat='off'; Player.playList(a.concat(b), i, {shuffle:false}); }""", [al, i, extra])
        await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)
    async def wait_change(i0, ms=12000):
        # Until the song changes or the music stops.
        await pg.wait_for_function(f"Player.index!=={i0} || Player.audio.paused", timeout=ms)
        await pg.wait_for_timeout(600)

    # A tap on a song row first: phones only start sound after a tap.
    await pg.goto(B+'#/album/al1'); await pg.wait_for_selector('.track'); await pg.click('.track >> nth=0')
    await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)

    print('-- the menu entry')
    await pg.click('.track >> nth=2 >> .t-more'); await pg.wait_for_timeout(300)
    k=await menu_keys(); check('a song row\'s "…" menu has no sleep timer', bool(k) and 'sleep' not in k, str(k)); await close_menu()
    if mobile:
        await pg.click('.p-mini-more'); await pg.wait_for_timeout(300)
    else:
        await pg.click('.player .p-now', button='right'); await pg.wait_for_timeout(300)
    k=await menu_keys(); check('the playing song\'s menu has "Sleep Timer…"', 'sleep' in k, str(k))
    txt=await E("(document.querySelector('#menu [data-mi=sleep]')||{}).textContent||''")
    check('labelled with a moon', txt.strip()=='Sleep Timer…' and await E("!!document.querySelector('#menu [data-mi=sleep] svg')"), txt)
    inside=await E("(()=>{const m=document.querySelector('#menu').getBoundingClientRect(); return m.top>=0 && m.bottom<=innerHeight && m.left>=0 && m.right<=innerWidth})()")
    check('the menu stays on the screen', inside)
    await pg.click('#menu [data-mi=sleep]'); await pg.wait_for_timeout(300)
    k=await menu_keys(); want=['sl-15','sl-30','sl-45','sl-60','sl-song','sl-album']
    check('the sleep menu offers 15/30/45/60 min, end of song, end of album (no "Turn Off" yet)', k==want, str(k))
    await pg.click('#menu [data-mi=sl-30]'); await pg.wait_for_timeout(250)
    t=await toast(); check('setting it says so', t=='Music will stop in 30 min', t)
    await pg.wait_for_timeout(2000)   # the toast goes before the screenshots
    b=await E("[...document.querySelectorAll('.sleep-badge')].filter(x=>x.offsetParent).map(x=>[x.className, x.textContent.trim(), x.getAttribute('aria-label')])")
    if mobile:
        check('the mini player shows the moon', any('mini-sleep' in x[0] for x in b), str(b))
    else:
        check('the player bar shows the moon with "30 min"', any('p-sleep' in x[0] and x[1]=='30 min' for x in b), str(b))
    if not mobile:
        await pg.screenshot(path=f'{SP}/r16-desktop-bar-light.png', clip={'x':0,'y':800-110,'width':1280,'height':110})
        await pg.emulate_media(color_scheme='dark'); await pg.wait_for_timeout(300)
        await pg.screenshot(path=f'{SP}/r16-desktop-bar-dark.png', clip={'x':0,'y':800-110,'width':1280,'height':110})
        await pg.emulate_media(color_scheme='light')
    # Now Playing
    await E("UI.openNP('art')"); await pg.wait_for_timeout(700)
    nb=await E("(()=>{const e=document.querySelector('#np .np-sleep'); return e&&e.offsetParent?e.textContent.trim():null})()")
    check('Now Playing shows the moon with the time left', nb=='30 min', str(nb))
    lay=await E("""(()=>{const r=q=>document.querySelector(q).getBoundingClientRect(); const a=r('#np .p-cur'), m=r('#np .np-sleep'), d=r('#np .p-dur'); return [Math.round(m.left-a.right), Math.round(d.left-m.right), Math.round(innerWidth-d.right)]})()""")
    check('it sits between the times without touching them', lay[0]>=6 and lay[1]>=6, str(lay))
    if mobile:
        hit=await E("""(()=>{const e=document.querySelector('#np .np-sleep'), r=e.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
            return [[0,-11],[0,17],[-r.width/2-1,0],[r.width/2+1,0]].every(([dx,dy])=>document.elementFromPoint(x+dx,y+dy)?.closest('.np-sleep')===e)})()""")
        check('in Now Playing it is a taller place to tap (between the progress bar and the buttons)', hit)
        up=await E("""(()=>{const e=document.querySelector('#np .np-sleep'), r=e.getBoundingClientRect(); return document.elementFromPoint(r.left+r.width/2, r.top-6)?.closest('.np-sleep')!==e})()""")
        check('…and it does not reach up into the progress bar', up)
        await pg.screenshot(path=f'{SP}/r16-phone-np-light.png')
        await pg.emulate_media(color_scheme='dark'); await pg.wait_for_timeout(300)
        await pg.screenshot(path=f'{SP}/r16-phone-np-dark.png')
        await pg.emulate_media(color_scheme='light')
    await pg.click('#np .np-sleep'); await pg.wait_for_timeout(300)
    k=await menu_keys(); head=await E("(document.querySelector('#menu .sleep-head')||{}).textContent||''")
    check('tapping the moon opens the sleep menu, with what is left and "Turn Off"', 'sl-off' in k and head.strip()=='Music stops in 30 min', f'{k} / {head}')
    if not mobile:
        await pg.screenshot(path=f'{SP}/r16-desktop-np-menu-light.png')
        await pg.emulate_media(color_scheme='dark'); await pg.wait_for_timeout(300)
        await pg.screenshot(path=f'{SP}/r16-desktop-np-menu-dark.png')
        await pg.emulate_media(color_scheme='light')
    await close_menu(); await E("UI.closeNP()"); await pg.wait_for_timeout(500)
    if mobile:
        hit=await E("""(()=>{const e=document.querySelector('.mini-sleep'), r=e.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
            const a=document.querySelector('.p-now .p-art').getBoundingClientRect(), t=document.querySelector('.p-now .p-title').getBoundingClientRect();
            return [r.width>0, [[0,-19],[0,17],[-20,0],[20,0]].every(([dx,dy])=>document.elementFromPoint(x+dx,y+dy)?.closest('.mini-sleep')===e),
              r.left<a.right && r.right>a.right-16 && r.top<a.bottom, r.right<=t.left+2]})()""")
        check('the mini player\'s moon sits on the cover\'s corner, a 40 px place to tap, clear of the title', all(hit), str(hit))
        await pg.click('.mini-sleep'); await pg.wait_for_timeout(300)
        k=await menu_keys(); check('…and opens the sleep menu', 'sl-off' in k, str(k))
        await pg.screenshot(path=f'{SP}/r16-phone-menu-light.png')
        await pg.emulate_media(color_scheme='dark'); await pg.wait_for_timeout(300)
        await pg.screenshot(path=f'{SP}/r16-phone-menu-dark.png')
        await pg.emulate_media(color_scheme='light')
        await close_menu()

    print('-- turn off')
    await (pg.click('.mini-sleep') if mobile else pg.click('.player .p-sleep')); await pg.wait_for_timeout(300)
    await pg.click('#menu [data-mi=sl-off]'); await pg.wait_for_timeout(250)
    t=await toast(); n=await E("document.querySelectorAll('.sleep-badge:not([hidden])').length")
    check('"Turn Off Sleep Timer" clears it and the moon', await E("Sleep.mode===null") and n==0 and t=='Sleep timer off', f'{t} / {n} moons')
    check('the music plays on', await E("!Player.audio.paused"))

    print('-- minutes: the real timer, made shorter (12 s left)')
    v0=await E("__volSets") if mobile else None
    await E("Sleep.set(15); Sleep.at=Date.now()+12000; Sleep.loop()")
    await pg.wait_for_timeout(6500)
    vol=await E("Player.audio.volume"); left=await E("Sleep.left()")
    if mobile:
        check('iPhone: no fade (the volume is never set), still playing 5 s before', await E("__volSets")==v0 and await E("!Player.audio.paused"), f'volume set {await E("__volSets")-v0} times')
    else:
        check('computer: fading out (5 s before the end)', 0.05<vol<0.6 and await E("!Player.audio.paused"), f'volume {vol:.2f}, {left/1000:.1f} s left')
        await pg.wait_for_timeout(3000); vol2=await E("Player.audio.volume")
        check('…and quieter still', vol2<vol, f'{vol2:.2f}')
    await pg.wait_for_function("Player.audio.paused", timeout=9000); late=await E("Sleep.left()===0 && Sleep.mode===null")
    t=await toast()
    check('at the time the music pauses and the timer clears', late and t=='Sleep timer: music paused', t)
    check('the pause is Maré\'s own (not "paused by headphones")', await E("Date.now()-Player.ownPause<3000 && !Player.sysPaused"))
    if not mobile:
        full=await E("Player.vol*Player.gainFor(Player.audio)")   # the volume times the song's levelling, as before the fade
        check('the volume is back to normal', abs(await E("Player.audio.volume")-full)<0.01, f'{await E("Player.audio.volume"):.3f} vs {full:.3f}')
    lg=await log(3); check('the Playback log says why', any('sleep timer: time is up' in x for x in lg), str(lg))
    check('no moon left', await E("document.querySelectorAll('.sleep-badge:not([hidden])').length")==0)

    print('-- minutes: time runs out while the listener has paused')
    await E("Player.toggle()"); await pg.wait_for_timeout(500)
    await E("Sleep.set(15)"); await E("Player.toggle()"); await pg.wait_for_timeout(300)
    await E("Sleep.at=Date.now()+1500"); await pg.wait_for_timeout(2600)
    check('it simply clears, still paused', await E("Sleep.mode===null && Player.audio.paused"), str(await log(2)))
    await E("Player.toggle()"); await pg.wait_for_timeout(1200)
    check('playing again keeps playing', await E("!Player.audio.paused"))

    print('-- end of this song')
    await play('al1', 2)
    await E("Sleep.set('song')"); t=await toast()
    check('setting it says so', t=='Music will stop after this song', t)
    check('the moon says "end of song"', await E("[...document.querySelectorAll('.sleep-badge')].some(x=>x.offsetParent&&(x.textContent.trim()==='end of song'||x.classList.contains('mini-sleep')))"))
    nxt=await E("Player.queue[3].id")
    await E("""(nx)=>{ window.__pre=false; clearInterval(window.__pw); window.__pw=setInterval(()=>{ if(Player.preId===nx) window.__pre=true; },50); }""", nxt)
    await E("Player.seek(Player.dur()-3.5)")
    await wait_change(2)
    st=await E("({i:Player.index, paused:Player.audio.paused, pos:Player.pos(), id:Player.current().id, src:Player.audio.getAttribute('src')||'', mode:Sleep.mode})")
    check('the song played to its end, then Maré stopped with the next song loaded and paused', st['i']==3 and st['paused'] and st['pos']<1 and st['id']==nxt and nxt in st['src'] and st['mode'] is None, str(st))
    if not mobile: check('computer: the next song was never preloaded for the gapless switch', not await E("window.__pre"))
    lg=await log(3); check('logged', any('sleep timer: stopped at the end of the song' in x for x in lg), str(lg))
    check('toast', await toast()=='Sleep timer: music paused')
    await pg.wait_for_timeout(1500); check('…and stays paused', await E("Player.audio.paused && Player.index===3"))
    await E("Player.toggle()")
    try: await pg.wait_for_function("!Player.audio.paused && Player.index===3 && Player.pos()>0.3", timeout=6000)
    except Exception: pass
    check('play carries on from that next song', await E("!Player.audio.paused && Player.index===3 && Player.pos()>0.3"))
    await E("clearInterval(window.__pw)")

    print('-- end of this album (album al1, then al2 in the queue)')
    await play('al1', 6, 'al2')
    await E("Sleep.set('album')"); t=await toast()
    check('setting it says so', t=='Music will stop after this album', t)
    await E("Player.seek(Player.dur()-3.5)"); await wait_change(6)
    st=await E("({i:Player.index, paused:Player.audio.paused, mode:Sleep.mode, al:Player.current().albumId})")
    check('song 7 → song 8 of the same album plays on', st['i']==7 and not st['paused'] and st['mode']=='album' and st['al']=='al1', str(st))
    lg=await log(2)
    if not mobile: check('computer: that change was the gapless one', any(x=='end of song' for x in lg), str(lg))
    await E("Player.seek(Player.dur()-3.5)"); await wait_change(7)
    st=await E("({i:Player.index, paused:Player.audio.paused, pos:Player.pos(), mode:Sleep.mode, al:Player.current().albumId})")
    check('at the end of the album: the next album\'s first song is loaded and paused', st['i']==8 and st['paused'] and st['pos']<1 and st['al']=='al2' and st['mode'] is None, str(st))
    lg=await log(2); check('logged', any('end of the album' in x for x in lg), str(lg))

    print('-- end of this album with Repeat All (a queue of that one album)')
    await play('al1', 7)
    await E("Player.repeat='all'; UI.syncPlayer(); Sleep.set('album')")
    await E("Player.seek(Player.dur()-3.5)"); await wait_change(7)
    await pg.wait_for_timeout(1500)
    st=await E("({i:Player.index, paused:Player.audio.paused, pos:Player.pos(), mode:Sleep.mode})")
    check('stops at the end of the album instead of starting it again (song 1 loaded and paused)', st['i']==0 and st['paused'] and st['pos']<1 and st['mode'] is None, str(st))
    await E("Player.repeat='off'; UI.syncPlayer()")

    print('-- end of this album with Repeat One')
    await play('al1', 1)
    await E("Player.repeat='one'; UI.syncPlayer(); Sleep.set('album')")
    await E("Player.seek(Player.dur()-3)"); await pg.wait_for_function("Player.audio.paused", timeout=12000); await pg.wait_for_timeout(1500)
    st=await E("({i:Player.index, paused:Player.audio.paused, pos:Player.pos(), mode:Sleep.mode})")
    check('stops at the end of that song (Repeat One: the album never ends)', st['i']==1 and st['paused'] and st['pos']<1 and st['mode'] is None, str(st))
    await E("Player.repeat='off'; UI.syncPlayer()")

    print('-- minutes: the time ran out unseen while paused (computer asleep)')
    await play('al1', 2)
    await E("Sleep.set(15)"); await E("Player.toggle()"); await pg.wait_for_timeout(1300)   # the timer's check sees it paused
    await E("clearTimeout(Sleep._t); Sleep.at=Date.now()-60000")                           # ...then the page sleeps past the time
    await E("Player.toggle()"); await pg.wait_for_timeout(2000)
    try: await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.3", timeout=6000)
    except Exception: pass
    check('the next play keeps playing, and the timer is gone', await E("!Player.audio.paused && Sleep.mode===null"), str(await log(2)))

    print('-- minutes: a recovery on its way when the timer stops the music')
    await E("Sleep.set(15); Sleep.at=Date.now()+1500; Sleep.loop()"); await pg.wait_for_function("Player.audio.paused", timeout=9000)
    i0=await E("Player.index")
    await E("Player.next(true, 'skipped after error')"); await pg.wait_for_timeout(1500)
    check('a skip after an error that arrives just after the stop starts nothing', await E(f"Player.audio.paused && Player.index==={i0}"), str(await log(2)))
    await E("Player.toggle()")
    try: await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.1", timeout=6000)
    except Exception: pass
    check('the listener\'s play still works', await E("!Player.audio.paused"))
    await E("Player.next(true, 'test')")
    try: await pg.wait_for_function(f"!Player.audio.paused && Player.index==={i0}+1", timeout=6000)
    except Exception: pass
    check('…and after it, songs move on as usual', await E(f"!Player.audio.paused && Player.index==={i0}+1"))

    print('-- end of this song with Repeat One')
    await play('al1', 1)
    await E("Player.repeat='one'; UI.syncPlayer(); Sleep.set('song')")
    await E("Player.seek(Player.dur()-3)"); await pg.wait_for_function("Player.audio.paused", timeout=12000); await pg.wait_for_timeout(600)
    st=await E("({i:Player.index, paused:Player.audio.paused, pos:Player.pos(), mode:Sleep.mode})")
    check('stops at the end of that song (same song, at its start, paused)', st['i']==1 and st['paused'] and st['pos']<1 and st['mode'] is None, str(st))
    lg=await log(2); check('logged', any('repeat one' in x for x in lg), str(lg))
    await E("Player.repeat='off'; UI.syncPlayer()")

    print('-- end of this song, last song of the queue')
    await play('al1', 7)
    await E("Sleep.set('song'); Player.seek(Player.dur()-3)"); await pg.wait_for_function("Player.audio.paused", timeout=12000); await pg.wait_for_timeout(600)
    st=await E("({i:Player.index, paused:Player.audio.paused, mode:Sleep.mode})")
    check('pauses at the end of the queue', st['i']==7 and st['paused'] and st['mode'] is None, str(st))

    print('-- no timer: the album plays on as before')
    await play('al1', 3)
    await E("Player.seek(Player.dur()-3)"); await wait_change(3)
    check('next song plays by itself', await E("Player.index===4 && !Player.audio.paused"))
    await E("Player.toggle()")
    check('no page errors', not errs, str(errs[:3]))
    await ctx.close()

async def main():
    get('__real?1')   # songs as long as their tags (so ending early isn't "cut off, resuming")
    try:
        async with async_playwright() as p:
            br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
            await run(p, br, 'computer')
            await run(p, br, 'iphone')
            await br.close()
    finally:
        get('__real?0')
    print('RESULT:', 'OK' if not problems else f'{len(problems)} FAILED: '+'; '.join(problems))
    sys.exit(1 if problems else 0)

asyncio.run(main())
