# 1.9.2: smart playlists ("Made from your library"): four tiles on the Library page and a page for each (#/smart/<kind>):
# Never Played, Added in the Last 30 Days, Forgotten Favourites, Your Year on Repeat (ListenBrainz, or Navidrome's play
# counts without it). What each page should list is worked out here from the mock's own answers, by the same rules.
# Prints "ok" / "FAIL" per check and "RESULT: OK" at the end; exits non-zero on a failure.
import asyncio, sys, os, json, time, hashlib
from datetime import datetime, timezone
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')
fails=[]
def check(ok, text):
    print(('ok      ' if ok else 'FAIL    ')+text)
    if not ok: fails.append(text)

# ---------- what the mock holds, and what each list should be ----------
AUTH='u=demo&t='+hashlib.md5(b'secretxy').hexdigest()+'&s=xy&f=json'
def rest(m, q=''): return json.loads(urlopen(f'{B}rest/{m}?{AUTH}&{q}').read())['subsonic-response']
ts=lambda iso: datetime.fromisoformat(iso.replace('Z','+00:00')).timestamp()
NOW=time.time(); DAY=86400
ALL=rest('getAlbumList2','type=alphabeticalByName&size=500')['albumList2']['album']
byNewest=lambda L: sorted(L, key=lambda a: a.get('created',''), reverse=True)
EXP_UNPLAYED=[a['id'] for a in byNewest([a for a in ALL if not a.get('playCount')])]
EXP_ADDED=[a['id'] for a in byNewest([a for a in ALL if a.get('created') and ts(a['created'])>=NOW-30*DAY])]
songs_of=lambda aid: rest('getAlbum','id='+aid)['album']['song']
SONGS=rest('search3','query=&songCount=500&albumCount=0&artistCount=0')['searchResult3']['song']
STARRED=rest('getStarred2')['starred2']['song']
pool={s['id']:s for s in SONGS if (s.get('userRating') or 0)>=4}
pool.update({s['id']:s for s in STARRED})
when=lambda s: ts(s['played']) if s.get('played') else 0
forg=[s for s in pool.values() if (s.get('starred') or (s.get('userRating') or 0)>=4) and (when(s)<NOW-182*DAY if s.get('played') else not s.get('playCount'))]
forg.sort(key=lambda s:(when(s), s['artist'], s['album'], s.get('discNumber',1), s.get('track',0)))
EXP_FORGOTTEN=[s['id'] for s in forg]
freq=rest('getAlbumList2','type=frequent&size=40')['albumList2']['album']
tops=[s for a in freq for s in songs_of(a['id']) if (s.get('playCount') or 0)>0]
tops.sort(key=lambda s:-s['playCount'])
EXP_TOP_ND=[s['id'] for s in tops[:50]]
EXP_TOP_LB=[s['id'] for s in SONGS[1::7][:12]]   # the mock's ListenBrainz "recordings" (5 plays each)
album_songs=lambda ids: [s['id'] for a in ids[:20] for s in songs_of(a)]
print('expected | never played:', EXP_UNPLAYED, '| added:', EXP_ADDED, '| forgotten:', len(EXP_FORGOTTEN),
      f"({sum(1 for s in forg if not s.get('played'))} never played)", '| top (Navidrome):', len(EXP_TOP_ND), '| top (ListenBrainz):', len(EXP_TOP_LB))
check(len(EXP_UNPLAYED)>=2 and len(EXP_ADDED)>=2 and len(EXP_FORGOTTEN)>=3 and any(s.get('played') for s in forg) and any(not s.get('played') for s in forg),
      'mock data has something in each list (both old and never-played forgotten favourites)')

async def login(pg):
    await pg.goto(B); await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')

async def open_page(pg, kind):
    await pg.goto(B+'#/smart/'+kind)
    await pg.wait_for_function("(k)=>document.querySelector('.smart-detail[data-kind=\"'+k+'\"] ~ #smart-body') && !document.querySelector('#smart-body .skel, #smart-body .smart-wait')", arg=kind, timeout=20000)

async def listed(pg, kind):
    if kind in ('unplayed','added'):
        return await pg.eval_on_selector_all('#smart-body .card', "e=>e.map(x=>x.getAttribute('href').split('/')[2])")
    return await pg.eval_on_selector_all('#smart-body .track', "e=>e.map(x=>x.dataset.song)")

async def play_check(pg, kind, expected_songs, label):
    await pg.evaluate("Player.queue=[]")
    await pg.click('[data-act="smart-play"]')
    try: await pg.wait_for_function("Player.queue.length>0", timeout=10000)
    except Exception: pass
    q=await pg.evaluate("Player.queue.map(s=>s.id)"); sh=await pg.evaluate("Player.shuffle")
    check(q==expected_songs and not sh, f'{label}: Play queues {len(q)} songs in the page\'s order (expected {len(expected_songs)})')
    await pg.evaluate("Player.queue=[]")
    await pg.click('[data-act="smart-shuffle"]')
    try: await pg.wait_for_function("Player.queue.length>0", timeout=10000)
    except Exception: pass
    q2=await pg.evaluate("Player.queue.map(s=>s.id)"); sh=await pg.evaluate("Player.shuffle")
    check(sorted(q2)==sorted(expected_songs) and sh and (q2!=expected_songs or len(q2)<4), f'{label}: Shuffle queues the same {len(q2)} songs, shuffled')
    await pg.evaluate("Player.audio.pause()")

async def main():
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required']); errs=[]
        for scheme in ('light','dark'):
            # ---------- computer ----------
            ctx=await br.new_context(viewport={'width':1300,'height':900}, color_scheme=scheme); pg=await ctx.new_page()
            pg.on('pageerror', lambda e: errs.append(f'PAGEERR: {e}'))
            await login(pg)
            await pg.wait_for_function("!!Catalog.load()", timeout=30000)   # the catalog holds the rated songs
            await pg.goto(B+'#/library'); await pg.wait_for_selector('.smart-mixes .mix')
            titles=await pg.eval_on_selector_all('.smart-mixes .mix .mix-title', "e=>e.map(x=>x.textContent)")
            hrefs=await pg.eval_on_selector_all('.smart-mixes .mix', "e=>e.map(x=>x.getAttribute('href'))")
            if scheme=='light':
                check(titles==['Never Played','Added in the Last 30 Days','Forgotten Favourites','Your Year on Repeat'] and hrefs==['#/smart/unplayed','#/smart/added','#/smart/forgotten','#/smart/top'],
                      f'Library: "Made from your library" has the four tiles {titles}')
                before=await pg.evaluate("[...document.querySelectorAll('.smart-mixes .mix')].map(x=>x.compareDocumentPosition(document.querySelector('#lib-recent')) & 4 ? 1 : 0)")
                check(all(before), 'Library: the tiles come above Recently Added')
            await pg.wait_for_function("[...document.querySelectorAll('.smart-mixes .mix-sub')].every(x=>/\\d|every|Nothing|close/.test(x.textContent))", timeout=30000)
            subs=await pg.eval_on_selector_all('.smart-mixes .mix-sub', "e=>e.map(x=>x.textContent)")
            imgs=await pg.eval_on_selector_all('.smart-mixes .mix', "e=>e.map(x=>x.querySelectorAll('.mix-collage img').length)")
            if scheme=='light':
                check(subs[0].startswith(f'{len(EXP_UNPLAYED)} albums') and subs[1].startswith(f'{len(EXP_ADDED)} albums') and subs[2].startswith(f'{len(EXP_FORGOTTEN)} songs')
                      and subs[3]==f'Your {len(EXP_TOP_ND)} most played songs', f'Library: counts filled in {subs}')
                check(imgs==[4,4,4,4], f'Library: each tile gets four covers {imgs}')
                tinted=await pg.evaluate("[...document.querySelectorAll('.smart-mixes .mix')].every(x=>x.style.getPropertyValue('--mix'))")
                check(tinted, 'Library: each tile takes the colour of its first cover')
                await pg.click('.smart-mixes .mix[data-kind="unplayed"]', button='right'); await pg.wait_for_timeout(300)
                items=await pg.eval_on_selector_all('#menu [data-mi]', "e=>e.map(x=>x.textContent.trim())")
                check(items==['Play','Shuffle','Open'], f'Library: right-click on a tile opens {items}')
                await pg.keyboard.press('Escape')
            await pg.screenshot(path=f'{SP}/r16-library-desktop-{scheme}.png')
            await pg.evaluate("document.querySelector('.smart-sec').scrollIntoView()"); await pg.wait_for_timeout(200)
            await pg.locator('.smart-sec').screenshot(path=f'{SP}/r16-tiles-desktop-{scheme}.png')
            # the pages
            for kind, exp in (('unplayed',EXP_UNPLAYED),('added',EXP_ADDED),('forgotten',EXP_FORGOTTEN),('top',EXP_TOP_ND)):
                await open_page(pg, kind)
                got=await listed(pg, kind)
                if scheme=='light':
                    check(got==exp, f'{kind}: lists {len(got)} {"albums" if kind in ("unplayed","added") else "songs"} {got[:6]}{"…" if len(got)>6 else ""} (expected {len(exp)})')
                    if kind=='forgotten':
                        notes=await pg.eval_on_selector_all('#smart-body .track .t-plays', "e=>e.map(x=>x.textContent)")
                        check(len(notes)==len(got) and notes[0].strip(' ·')=='never played' and any('last played' in n for n in notes), f'forgotten: rows say when last played ({notes[0].strip()} … {notes[-1].strip()})')
                        first=await pg.evaluate("[...document.querySelectorAll('#smart-body .track .t-sub')].every(x=>x.firstChild?.classList?.contains('t-plays'))")
                        check(first, 'forgotten: the note comes before the artist (a narrow line cuts the artist, not the note)')
                    if kind=='top':
                        meta=await pg.text_content('#smart-meta')
                        check('Navidrome' in meta and 'ListenBrainz' in meta, f'top without ListenBrainz: says the counts are Navidrome\'s ({meta[:70]}…)')
                    want=album_songs(exp) if kind in ('unplayed','added') else exp
                    await play_check(pg, kind, want, kind)
                await pg.screenshot(path=f'{SP}/r16-{kind}-desktop-{scheme}.png')
            if scheme=='light':
                # a week-old catalog: a favourite it calls forgotten was played since (the server knows): not listed
                fresh=[x['id'] for x in SONGS if (x.get('userRating') or 0)>=4 and not x.get('starred') and x['id'] not in EXP_FORGOTTEN]
                if fresh:
                    await pg.evaluate("(id)=>{ const d=store.get('catalog'); const e=d.rated.find(x=>x.id===id); if(e){ e.played='2023-01-01T00:00:00Z'; e.playCount=1; } store.set('catalog',d); }", fresh[0])
                    await pg.reload(); await pg.wait_for_selector('#app'); await open_page(pg, 'forgotten')
                    got=await listed(pg, 'forgotten')
                    check(got==EXP_FORGOTTEN, f'forgotten: a song the catalog says is forgotten but the server says was played lately is left out ({fresh[0]})')
                else: check(False, 'forgotten: the mock has a 4-5 star song played lately (for the stale catalog check)')
                # a list that doesn't exist (not even Object's own "constructor")
                await pg.goto(B+'#/smart/constructor'); await pg.wait_for_timeout(500)
                check(await pg.evaluate("document.querySelector('#main .empty h3')?.textContent")=='There is no such list', '#/smart/constructor: "There is no such list"')
                # ListenBrainz connected but no plays this year: Navidrome's counts, and no "connect ListenBrainz"
                await pg.evaluate("localStorage.setItem('mare.lb', JSON.stringify({user:'modren12',token:'good'}))")
                await pg.evaluate("(()=>{ const t=Discover.topSongsWithPlays; Discover.topSongsWithPlays=async()=>[]; Smart.cache.delete('top'); window.__restore=()=>{Discover.topSongsWithPlays=t}; })()")
                await open_page(pg, 'top'); meta=await pg.text_content('#smart-meta')
                check('Navidrome' in meta and 'connect ListenBrainz' not in meta, f'top, ListenBrainz connected but empty: {meta[:90]}…')
                await pg.evaluate("window.__restore(); Smart.cache.delete('top'); localStorage.removeItem('mare.lb')")
                # an empty list says so in a friendly line, and Play/Shuffle are off
                await pg.evaluate("Smart.cache.set('added',{at:Date.now(),p:Promise.resolve({albums:[]})})")
                await open_page(pg, 'added')
                h=await pg.text_content('#smart-body .empty h3'); dis=await pg.evaluate("[...document.querySelectorAll('[data-act^=\"smart-\"]')].every(b=>b.disabled)")
                check(h=="Nothing new in the last 30 days." and dis, f'empty list: "{h}", buttons off: {dis}')
                await pg.screenshot(path=f'{SP}/r16-empty-desktop.png')
                # with ListenBrainz connected: this year's plays from ListenBrainz
                await pg.evaluate("localStorage.setItem('mare.lb', JSON.stringify({user:'modren12',token:'good'}))")
                await pg.reload(); await pg.wait_for_selector('#app'); await open_page(pg, 'top')
                got=await listed(pg, 'top'); meta=await pg.text_content('#smart-meta')
                notes=await pg.eval_on_selector_all('#smart-body .track .t-plays', "e=>e.map(x=>x.textContent.replace(/^ · | · $/g,''))")
                check(got==EXP_TOP_LB, f'top with ListenBrainz: lists its {len(got)} songs (expected {len(EXP_TOP_LB)})')
                check('ListenBrainz' in meta and 'Navidrome' not in meta and notes and all(n=='5 plays this year' for n in notes), f'top with ListenBrainz: rows say "{notes[0] if notes else "?"}"')
                await play_check(pg, 'top', EXP_TOP_LB, 'top (ListenBrainz)')
                await pg.goto(B+'#/library'); await pg.wait_for_function("/this year/.test(document.querySelector('.smart-mixes .mix[data-kind=\"top\"] .mix-sub').textContent)", timeout=20000)
                check(True, 'top with ListenBrainz: the tile says "this year"')
                await pg.screenshot(path=f'{SP}/r16-top-lb-desktop.png')
            await ctx.close()
            # ---------- phone ----------
            ctx=await br.new_context(**phone(p), color_scheme=scheme); pg=await ctx.new_page()
            pg.on('pageerror', lambda e: errs.append(f'PAGEERR: {e}'))
            await login(pg)
            await pg.wait_for_function("!!Catalog.load()", timeout=30000)
            await pg.goto(B+'#/library'); await pg.wait_for_selector('.smart-mixes .mix')
            await pg.wait_for_function("[...document.querySelectorAll('.smart-mixes .mix-collage')].every(x=>x.children.length)", timeout=30000)
            await pg.wait_for_timeout(500)   # the page's slide-in (.main.turn) is over
            vw=pg.viewport_size['width']
            boxes=[await pg.locator(f'.smart-mixes .mix >> nth={i}').bounding_box() for i in range(4)]
            wide=await pg.evaluate("document.querySelector('#main').scrollWidth<=document.querySelector('#main').clientWidth")
            check(all(b and b['x']>=-1 and b['x']+b['width']<=vw+1 for b in boxes) and boxes[1]['y']>boxes[0]['y'] and wide, f'phone ({scheme}): tiles one under the other, inside the screen, no sideways scroll' + ('' if all(boxes) and wide and all(b['x']+b['width']<=vw+1 for b in boxes) else f' {boxes} {wide}'))
            await pg.evaluate("document.querySelector('.smart-sec').scrollIntoView()"); await pg.wait_for_timeout(300)
            await pg.screenshot(path=f'{SP}/r16-library-phone-{scheme}.png')
            await pg.click('.smart-mixes .mix[data-kind="forgotten"]')
            await pg.wait_for_function("location.hash=='#/smart/forgotten' && !document.querySelector('#smart-body .smart-wait')", timeout=20000); await pg.wait_for_timeout(500)
            bb=await pg.locator('.back-btn').bounding_box(); h1=await pg.locator('.smart-detail h1').bounding_box(); art=await pg.locator('.smart-detail .art').bounding_box()
            pad=await pg.evaluate("document.querySelector('.app').classList.contains('back-pad')")
            st=await pg.evaluate("document.querySelector('#main').scrollTop")
            check(st==0, f'phone ({scheme}): the page opens at its top, though the Library was scrolled down to the tiles (scrollTop {st})')
            clear=lambda b: b and bb and (b['y']>=bb['y']+bb['height']-1 or b['x']>=bb['x']+bb['width']-1)
            check(bool(bb) and await pg.is_visible('.back-btn') and clear(h1) and clear(art) and not pad, f'phone ({scheme}): back arrow on the colour header, title and covers clear of it' + ('' if clear(h1) and clear(art) and not pad else f' back {bb} title {h1} cover {art} back-pad {pad}'))
            rows=await pg.locator('#smart-body .track').count()
            over=await pg.evaluate("[...document.querySelectorAll('#smart-body .track')].some(r=>r.getBoundingClientRect().right>innerWidth+1)")
            check(rows==len(EXP_FORGOTTEN) and not over, f'phone ({scheme}): {rows} song rows fit the screen')
            await pg.screenshot(path=f'{SP}/r16-forgotten-phone-{scheme}.png')
            await pg.evaluate("document.querySelector('#main').scrollTo(0, 99999)"); await pg.wait_for_timeout(300)
            await pg.screenshot(path=f'{SP}/r16-forgotten-phone-{scheme}-end.png')
            await pg.evaluate("document.querySelector('#main').scrollTo({top:0,behavior:'instant'})"); await pg.wait_for_timeout(500)   # the arrow fades out once scrolled
            await pg.click('.back-btn'); await pg.wait_for_function("location.hash=='#/library'", timeout=5000)
            check(True, f'phone ({scheme}): the back arrow returns to the Library')
            await open_page(pg, 'unplayed'); await pg.wait_for_timeout(300)
            await pg.screenshot(path=f'{SP}/r16-unplayed-phone-{scheme}.png')
            await ctx.close()
        await br.close()
        for e in errs: print(e)
        check(not errs, f'no page errors ({len(errs)})')
    print('browser:', NAME)
    print('RESULT:', 'OK' if not fails else f'{len(fails)} FAILED')
    sys.exit(1 if fails else 0)

asyncio.run(main())
