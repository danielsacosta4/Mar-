# 1.9.2: Recently Played (#/recent). The mock's last 7 days of ListenBrainz listens are a fixed set (RECENT in
# mock_server.py): today Night Song 3 three times in a row, a song not in the library, Saudade, Glass Song 2; yesterday
# Neon Song 4, Old Tram 28, another unknown song, Static Song 2; earlier this week four more. Checks the groups and their
# order, the folded repeats, the "not in your library" note, the time on each row, tapping a row (plays it, then the next
# row's song), Play All, the links (Library, sidebar, Home), the albums shown without ListenBrainz or when it fails, and
# the phone layout (back arrow clear of the title, nothing wider than the screen). Phone + computer, light + dark.
import asyncio, sys, os, re, json
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')

IDS=['so1_3','so2_1','so4_2','so3_4','so5_1','so6_2','so7_1','so8_5','so9_2','so0_1']
TITLES=['Night Song 3','Saudade','Glass Song 2','Neon Song 4','Old Tram 28','Static Song 2','Atlântico','Paper Song 5','Low Song 2','Maré Alta']
GROUPS=['Today']*3+['Yesterday']*3+['This Week']*4

async def login(pg):
    await pg.goto(B); await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')

async def main():
    problems=[]; errs=[]
    def check(label, ok, extra=''):
        print(('  ok   ' if ok else '  FAIL ')+label+(f'  [{extra}]' if extra else ''))
        if not ok: problems.append(label)
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
        async def run(name, mobile, scheme, full):
            print(f'== {name} ({NAME})')
            opts=phone(p) if mobile else dict(viewport={'width':1280,'height':860})
            ctx=await br.new_context(color_scheme=scheme, service_workers='block', **opts)
            pg=await ctx.new_page()
            pg.on('console', lambda m: m.type=='error' and 'TUNNEL' not in m.text and 'Failed to load resource' not in m.text and errs.append(f'{name}: {m.text}'))
            pg.on('pageerror', lambda e: errs.append(f'{name} PAGEERR: {e}'))
            await login(pg)
            await pg.evaluate("localStorage.setItem('mare.lb', JSON.stringify({user:'modren12',token:'good'}))")

            # Skeleton at once while ListenBrainz is slow.
            if full:
                async def slow(route):
                    await asyncio.sleep(1.5)
                    try: await route.continue_()
                    except Exception: pass
                await pg.route('**/lb/1/user/*/listens*', slow)
                await pg.goto(B+'#/recent'); await pg.wait_for_timeout(400)
                check('skeleton shown at once while ListenBrainz answers', await pg.locator('#rp-body .rp-skel .skel').count()>0,
                      await pg.text_content('#rp-note'))
            else:
                await pg.goto(B+'#/recent')
            await pg.wait_for_selector('.rp-list .track', timeout=20000); await pg.wait_for_timeout(300)
            if full: await pg.unroute('**/lb/1/user/*/listens*')

            rows=await pg.evaluate("[...document.querySelectorAll('.rp-list .track')].map(r=>({id:r.dataset.song,g:r.dataset.group,t:r.querySelector('.t-name').textContent,when:(r.querySelector('.t-when')||{}).textContent||'',times:(r.querySelector('.t-times')||{}).textContent||''}))")
            heads=await pg.evaluate("[...document.querySelectorAll('.rp-list .rp-head')].map(h=>h.dataset.group+'|'+h.querySelector('.label').textContent)")
            check('groups in order Today / Yesterday / This Week', [h.split('|')[0] for h in heads]==['Today','Yesterday','This Week'], heads)
            check('group play counts (repeats count, unknown songs don\'t)', heads==['Today|5 plays','Yesterday|3 plays','This Week|4 plays'], heads)
            check('rows: library songs only, newest first', [r['id'] for r in rows]==IDS, [r['t'] for r in rows])
            check('each row in the right group', [r['g'] for r in rows]==GROUPS)
            check('titles', [r['t'] for r in rows]==TITLES)
            check('three plays in a row fold into one row "played 3 times"', rows and 'played 3 times' in rows[0]['times'] and not any(r['times'] for r in rows[1:]), rows[0]['times'] if rows else '')
            seen=(await pg.evaluate("document.querySelector('.rp-list .t-times').innerText")).lower()
            check('…written "×3" on a phone, "played 3 times" on a computer', seen==(' · ×3' if mobile else ' · played 3 times'), repr(seen))
            check('time of day on each row', all(re.search(r'\d{1,2}\D\d{2}', r['when']) for r in rows), [r['when'] for r in rows][:4])
            check('yesterday\'s first row says the time it was played (21:40)', len(rows)>3 and re.search(r'(21|9|09)\D40', rows[3]['when']), rows[3]['when'] if len(rows)>3 else '')
            check('earlier this week: the day too', len(rows)>6 and re.match(r'\D', rows[6]['when']) and rows[6]['when']!=rows[3]['when'], rows[6]['when'] if len(rows)>6 else '')
            note=await pg.text_content('#rp-note')
            check('note: plays not in the library aren\'t shown', '2 plays of songs not in your library aren\'t shown' in note, note)
            await pg.screenshot(path=f'{SP}/r16-{name}-recent.png', full_page=not mobile)
            if mobile: await pg.screenshot(path=f'{SP}/r16-{name}-recent-full.png', full_page=True)

            if mobile:
                bb=await pg.locator('.back-btn').bounding_box(); tb=await pg.locator('.page-title').bounding_box()
                check('phone: back arrow shown and clear of the title', bb is not None and tb is not None and bb['y']+bb['height']<=tb['y']+1, f'arrow {bb} title {tb}')
                wide=await pg.evaluate("(()=>{const m=document.querySelector('#main');return m.scrollWidth-m.clientWidth})()")
                check('phone: nothing wider than the screen', wide<=1, wide)
                pb=await pg.locator('[data-act=recent-play]').bounding_box()
                check('phone: Play All on screen', pb is not None and pb['x']>=0 and pb['x']+pb['width']<=390, pb)

            # Tap the 3rd row: it plays, and the next row's song follows (across the group boundary).
            await pg.locator('.rp-list .track >> nth=2 >> .t-name').click()
            await pg.wait_for_function("Player.current() && Player.current().id==='so4_2'", timeout=5000)
            q=await pg.evaluate("Player.queue.map(s=>s.id)")
            check('tap the 3rd row: plays that song, the page\'s songs follow in order', q==IDS and await pg.evaluate('Player.index')==2, q)
            await pg.wait_for_timeout(1200)
            await pg.evaluate("Player.next()")
            try:
                await pg.wait_for_function("Player.current().id==='so3_4'", timeout=5000); nxt=True
            except Exception: nxt=False
            check('the next song is the next row (yesterday\'s first)', nxt, await pg.evaluate('Player.current().id'))
            if full:
                # The 3rd song plays to its end and the next one starts by itself (mock songs are 8 s long).
                await pg.locator('.rp-list .track >> nth=2 >> .t-name').click()
                await pg.wait_for_function("Player.current().id==='so4_2'", timeout=5000)
                try:
                    await pg.wait_for_function("Player.current().id==='so3_4' && !Player.audio.paused", timeout=20000); nat=True
                except Exception: nat=False
                check('...and it follows by itself when the song ends', nat, await pg.evaluate('Player.current().id+" paused="+Player.audio.paused'))
            await pg.click('[data-act=recent-play]')
            await pg.wait_for_function("Player.current() && Player.current().id==='so1_3' && Player.index===0", timeout=5000)
            check('Play All: from the first row, all 10 in order, shuffle off', await pg.evaluate("Player.queue.map(s=>s.id)")==IDS and not await pg.evaluate('Player.shuffle'))
            await pg.wait_for_timeout(400)
            check('the playing row is marked', await pg.locator('.rp-list .track.is-playing').count()>=1)
            await pg.evaluate("Player.audio.pause()")
            if full and not mobile:
                # Opened again in a new visit: the songs found last time are remembered, no question per song to the server.
                n0=len(json.loads(urlopen(B+'__log').read()))
                await pg.reload(); await pg.wait_for_selector('#app'); await pg.goto(B+'#/recent'); await pg.wait_for_selector('.rp-list .track', timeout=20000)
                asked=[x for x in json.loads(urlopen(B+'__log').read())[n0:] if x=='getSong']
                check('opened again after a reload: no getSong per row', not asked and await pg.locator('.rp-list .track').count()==len(IDS), f'{len(asked)} getSong')
                # The server can't be reached: says so (not "none of your songs are in your library").
                await pg.goto(B+'#/albums'); await pg.wait_for_selector('.grid .card', timeout=15000)   # (a reload on #/recent would find them all again)
                await pg.evaluate("Object.keys(localStorage).filter(k=>k.startsWith('mare.m.')||k==='mare.recentSongs').forEach(k=>localStorage.removeItem(k))")
                await pg.reload(); await pg.wait_for_selector('#app')
                await pg.goto(B+'#/albums'); await pg.wait_for_selector('.grid .card', timeout=15000)
                urlopen(B+'__down?1')
                try:
                    await pg.goto(B+'#/recent')
                    await pg.wait_for_function("!document.querySelector('#rp-body .rp-skel')", timeout=30000)
                    note=await pg.text_content('#rp-note')
                    check('server unreachable: says it couldn\'t reach the server', 'Couldn\'t reach your server' in note, note)
                finally: urlopen(B+'__down?0')
                await pg.goto(B+'#/albums'); await pg.wait_for_selector('.grid .card', timeout=15000); await pg.goto(B+'#/recent')
                await pg.wait_for_selector('.rp-list .track', timeout=20000)
                check('…and once it answers, the songs are found again (nothing "not in your library" was kept)', await pg.locator('.rp-list .track').count()==len(IDS))

            # Ways in.
            await pg.goto(B+'#/library'); await pg.wait_for_selector('.lib-links [href="#/recent"]', timeout=5000)
            check('Library: link right after Favorites', await pg.evaluate("document.querySelector('.lib-links [href=\"#/recent\"]').previousElementSibling.getAttribute('href')")=='#/favorites')
            check('sidebar: Recently Played right after Favorites', await pg.evaluate("(()=>{const a=document.querySelector('.side-nav [data-nav=recent]');return !!a&&a.previousElementSibling.dataset.nav==='favorites'})()"))
            if full or mobile:
                await pg.click('.lib-links [href="#/recent"]'); await pg.wait_for_selector('.rp-list .track', timeout=20000)
                check('the Library link opens the page', pg.url.endswith('#/recent'))
            if not mobile:
                await pg.goto(B+'#/albums'); await pg.wait_for_selector('.grid .card')
                await pg.click('.side-nav [data-nav=recent]'); await pg.wait_for_selector('.rp-list .track', timeout=20000)
                check('sidebar link opens the page and is lit', await pg.locator('.side-nav [data-nav=recent].active').count()==1)
            await pg.goto(B+'#/');
            try: await pg.wait_for_selector('#home-rest .section-head [href="#/recent"]', timeout=15000); home=True
            except Exception: home=False
            check('Home: "Song by song" beside See all on Recently Played', home and (await pg.text_content('#home-rest .section-head [href="#/recent"] .hl-long')).strip()=='Song by song')
            if full: await pg.locator('#home-rest .section-head [href="#/recent"]').scroll_into_view_if_needed(); await pg.screenshot(path=f'{SP}/r16-{name}-home-link.png')

            # Without ListenBrainz: Navidrome's recently played albums.
            await pg.evaluate("localStorage.removeItem('mare.lb')")
            await pg.goto(B+'#/albums'); await pg.wait_for_selector('.grid .card'); await pg.goto(B+'#/recent')
            await pg.wait_for_selector('#rp-body .grid .card', timeout=10000); await pg.wait_for_timeout(500)
            note=await pg.text_content('#rp-note')
            check('no ListenBrainz: recently played albums as a grid', await pg.locator('#rp-body .grid .card').count()==6 and await pg.locator('.rp-list').count()==0)
            check('no ListenBrainz: says to connect it in Settings', 'Connect ListenBrainz in Settings to see every song' in note and await pg.locator('#rp-note a[href="#/settings"]').count()==1, note)
            check('no ListenBrainz: no Play All', await pg.locator('[data-act=recent-play]').count()==0)
            await pg.screenshot(path=f'{SP}/r16-{name}-no-lb.png')
            # ListenBrainz connected but failing: the same albums, and why.
            if full:
                await pg.evaluate("localStorage.setItem('mare.lb', JSON.stringify({user:'modren12',token:'good'}))")
                await pg.route('**/lb/1/user/*/listens*', lambda r: r.abort())
                await pg.goto(B+'#/albums'); await pg.wait_for_selector('.grid .card'); await pg.goto(B+'#/recent')
                await pg.wait_for_selector('#rp-body .grid .card', timeout=10000)
                note=await pg.text_content('#rp-note')
                check('ListenBrainz failing: albums instead, and it says so', 'Couldn\'t read ListenBrainz' in note, note)
                await pg.unroute('**/lb/1/user/*/listens*')
            await ctx.close()
        await run('desktop-light', False, 'light', True)
        await run('desktop-dark', False, 'dark', False)
        await run('phone-light', True, 'light', False)
        await run('phone-dark', True, 'dark', True)
        await br.close()
    check('no page errors', not errs, ' | '.join(errs[:4]))
    print('RESULT:', 'OK' if not problems else f'PROBLEMS ({len(problems)}): '+' | '.join(problems))
    sys.exit(1 if problems else 0)

asyncio.run(main())
