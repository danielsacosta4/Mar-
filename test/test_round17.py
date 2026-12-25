# 1.9.2 fixes from the desktop audit (Firefox), computer size: Space after clicking a button plays / pauses instead of
# pressing the button again; number keys rate the playing song after the volume bar was used; Settings / Your Year
# don't draw over a page opened while they were still waiting; the sidebar search doesn't add a Back step per pause in
# typing; Now Playing: "Go to Album" for the page underneath closes it, a page opened from it leaves no hidden Now
# Playing behind for Back, and widening the window keeps a tab marked. The Songs page: one list as pages load (rows play
# on through everything loaded, numbers keep counting, nothing is forgotten after many pages).
import asyncio, sys, os
from playwright.async_api import async_playwright
from browser import launch, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')
problems=[]
def check(label, ok, extra=''):
    print(('  ok      ' if ok else '  FAIL    ')+label+(f'  {extra}' if extra else ''))
    if not ok: problems.append(label)

async def main():
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
        ctx=await br.new_context(viewport={'width':1280,'height':800})
        pg=await ctx.new_page(); errs=[]
        pg.on('pageerror', lambda e: errs.append(str(e)))
        E=pg.evaluate
        await pg.goto(B); await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
        await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')
        print(f'== {NAME}')

        print('-- Space after clicking a button')
        await pg.goto(B+'#/album/al1'); await pg.wait_for_selector('.track'); await pg.click('.track >> nth=0')
        await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)
        await pg.click('.player [data-act=repeat]'); await E("document.querySelector('.player [data-act=repeat]').focus()")   # (Safari doesn't focus a clicked button)
        r0=await E("Player.repeat")
        await pg.keyboard.press(' '); await pg.wait_for_timeout(400)
        check('Space pauses, and the focused Repeat button is not pressed again', await E("Player.audio.paused") and await E("Player.repeat")==r0, f'repeat {r0} -> {await E("Player.repeat")}')
        await pg.keyboard.press(' '); await pg.wait_for_timeout(600)
        check('Space again plays', await E("!Player.audio.paused"))
        await E("Player.repeat='off'; UI.syncPlayer()")
        await pg.click('.side-search input'); await pg.keyboard.type('a b'); await pg.wait_for_timeout(200)
        check('in a text field Space is a space', await E("document.querySelector('.side-search input').value")=='a b' and await E("!Player.audio.paused"))
        await E("document.querySelector('.side-search input').value=''; document.activeElement.blur()")
        await pg.goto(B+'#/album/al1'); await pg.wait_for_selector('.track')

        print('-- number keys after the volume bar')
        await E("document.querySelector('.player .volume').focus()")
        await pg.keyboard.press('4'); await pg.wait_for_timeout(600)
        check('4 rates the playing song with the volume bar focused', await E("Player.current().userRating")==4, str(await E("Player.current().userRating")))
        await pg.keyboard.press('0'); await pg.wait_for_timeout(600)
        await E("document.activeElement.blur()")

        print('-- a slow page doesn\'t draw over the next one')
        await E("""(()=>{ const c=API.call; window.__slowPing=true; API.call=function(m,...a){ return m==='ping'&&window.__slowPing ? new Promise((r)=>setTimeout(()=>r(c.call(API,m,...a)),900)) : c.call(API,m,...a); }; })()""")
        await pg.goto(B+'#/settings'); await pg.wait_for_timeout(100); await pg.goto(B+'#/albums')
        await pg.wait_for_timeout(1800)
        check('Settings opened and left at once: the Albums page stays', await E("!document.querySelector('#main .settings') && !!document.querySelector('#main .card')"), await E("document.querySelector('#main h1')?.textContent"))
        await E("window.__slowPing=false")
        await E("localStorage.setItem('mare.lb', JSON.stringify({user:'modren12',token:'good'}))")
        await pg.route('**/lb/1/stats/user/*/listening-activity*', lambda route: asyncio.ensure_future(slow(route)))
        async def slow(route):
            await asyncio.sleep(1.2); await route.continue_()
        await E("Object.keys(localStorage).filter(k=>k.startsWith('mare.lbc.')).forEach(k=>localStorage.removeItem(k))")
        await pg.goto(B+'#/year/2025'); await pg.wait_for_timeout(100); await pg.goto(B+'#/albums')
        await pg.wait_for_timeout(2500)
        check('Your Year opened and left at once: the Albums page stays', await E("!document.querySelector('#main .masthead') && !!document.querySelector('#main .card')"), await E("document.querySelector('#main h1')?.textContent"))
        await pg.unroute('**/lb/1/stats/user/*/listening-activity*')
        await E("localStorage.removeItem('mare.lb')")

        print('-- the sidebar search')
        await pg.goto(B+'#/home'); await pg.wait_for_selector('.shelf .card')
        n0=await E("history.length")
        await pg.click('.side-search input')
        for w in ['sa', 'sau', 'saud', 'sauda']:
            await pg.fill('.side-search input', w); await pg.wait_for_timeout(700)
        check('typing with pauses: one Back step for the whole search', await E("history.length")-n0==1 and 'q=sauda' in await E("location.hash"), f'{await E("history.length")-n0} steps, {await E("location.hash")}')
        await E("history.back()"); await pg.wait_for_timeout(800)
        check('Back returns to the page before the search', await E("location.hash")=='#/home', await E("location.hash"))
        await E("document.activeElement.blur()")

        print('-- Now Playing and pages')
        await pg.goto(B+'#/album/al1'); await pg.wait_for_selector('.track')
        await E("UI.openNP('art')"); await pg.wait_for_timeout(400)
        await pg.click('#np [data-act=menu-current]'); await pg.wait_for_timeout(300)
        await pg.click('#menu [data-mi=album]'); await pg.wait_for_timeout(600)
        check('Go to Album for the album already underneath closes Now Playing', await E("$('#np').hidden && location.hash==='#/album/al1' && !history.state?.np"), await E("location.hash"))
        await pg.goto(B+'#/home'); await pg.wait_for_selector('.shelf .card')
        await E("UI.openNP('art')"); await pg.wait_for_timeout(400)
        await pg.click('#np .np-artist'); await pg.wait_for_timeout(800)
        on=await E("location.hash")
        check('the artist line in Now Playing opens the artist, Now Playing closed', on.startswith('#/artist/') and await E("$('#np').hidden"), on)
        await E("history.back()"); await pg.wait_for_timeout(800)
        check('one Back returns to the page underneath (no hidden Now Playing step)', await E("location.hash")=='#/home' and not await E("history.state?.np"), f'{await E("location.hash")} {await E("JSON.stringify(history.state)")}')
        await pg.set_viewport_size({'width':900,'height':800}); await pg.wait_for_timeout(200)
        await E("UI.openNP('art')"); await pg.wait_for_timeout(400)
        await pg.set_viewport_size({'width':1280,'height':800}); await pg.wait_for_timeout(400)
        tab=await E("[...document.querySelectorAll('.np-tab.active')].filter(t=>t.offsetParent).map(t=>t.dataset.view)")
        check('Now Playing opened narrow, then widened: a tab is still marked', len(tab)==1 and tab[0]!='art', str(tab))
        await E("UI.closeNP()"); await pg.wait_for_timeout(400)

        print('-- the Songs page')
        await E("View.songs.size=2")
        await pg.goto(B+'#/songs'); await pg.wait_for_selector('#song-list .track')
        for _ in range(60):
            if not await E("!document.querySelector('#more').hidden"): break
            await E("(()=>{ const m=document.querySelector('#more'); if(!m.hidden) m.click() })()"); await pg.wait_for_timeout(120)   # (the page presses it by itself too)
        rows=await E("[...document.querySelectorAll('#song-list .track')].map(r=>[r.dataset.list,+r.dataset.i])")
        lists={r[0] for r in rows}
        check(f'{len(rows)} rows in {(len(rows)+1)//2} pages (more than the 40 lists kept) share one list, numbered on', len(rows)>9 and len(lists)==1 and [r[1] for r in rows]==list(range(len(rows))), f'{len(lists)} lists')
        check('…which holds every loaded song', await E(f"Lists.get('{rows[0][0]}')?.length")==len(rows))
        await pg.click('#song-list .track >> nth=0'); await pg.wait_for_timeout(800)
        check('row 1 still plays, through everything loaded', await E("Player.index")==0 and await E("Player.queue.length")==len(rows), f'{await E("Player.index")} / {await E("Player.queue.length")}')
        await pg.click('#song-list .track >> nth=3'); await pg.wait_for_timeout(800)
        check('a row from the second page plays from there through everything loaded', await E("Player.index")==3 and await E("Player.queue.length")==len(rows), f'{await E("Player.index")} / {await E("Player.queue.length")}')
        await E("Player.toggle()")
        await E("View.songs.size=0")
        check('no page errors', not errs, str(errs[:3]))
        await ctx.close(); await br.close()
    print('RESULT:', 'OK' if not problems else f'{len(problems)} FAILED: '+'; '.join(problems))
    sys.exit(1 if problems else 0)

asyncio.run(main())
