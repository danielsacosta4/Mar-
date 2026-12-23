# 1.10.1, the repairs from the audit. Each case prints ok / PROBLEM; the suite ends with an error when there is a problem.
#  1  Navidrome restarts behind a working web server (502) mid-song: nothing is skipped, the next song isn't asked for ten
#     times a second, and the music carries on from the same place once it is back
#  2  Maré opened while Navidrome is away: the place in the song is kept, nothing starts by itself, Play works again
#  3  Navidrome turns the sign-in away for a moment (wrong passwords from elsewhere): still signed in, queue intact; when
#     it stays refused the password is asked for, and the queue is still there after signing in
#  4  the browser's storage is full: old remembered answers make way; a long shuffled queue stays small; it says so if not
#  5  downloads: an error message or half a song is never "Downloaded"; an unreadable copy streams instead; pages seen
#     before open offline although there are downloads
#  6  plays kept while the server was away are sent when Maré opens
#  7  converted songs: the end is the real one, not Navidrome's whole seconds
#  8  notes, biographies and playlist texts from outside can't run code
#  9  wording: songs played, that year's plays, Daily Jams, Rediscover, the Library link
# 10  keyboard: Play in the "…" menu, focus into Now Playing and sheets and back, Space on a button
# 11  phone: Made for You cards and their page, accents in big titles, lyrics, tapped buttons, the resting globe
import asyncio, sys, os, json, time
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:%s/'%os.environ.get('MARE_MOCK_PORT','8765'))
get=lambda path: json.loads(urlopen(B+path).read())
ONLY=[x for x in os.environ.get('CASES','1,2,3,4,5,6,7,8,9,10,11').split(',') if x]
problems=[]
def say(ok, text, extra=''):
    print(('ok      ' if ok else 'PROBLEM ')+text+(f'  [{extra}]' if extra!='' else ''))
    if not ok: problems.append(text)
def reset():
    for x in ('__gate?0','__lock?0','__badfile?','__halffile?','__trickle?0','__down?0','__real?1'): get(x)
ST="({i:Player.index, n:Player.queue.length, id:Player.current()?.id, paused:Player.audio.paused, pos:Player.pos(), off:Offline.offline, bar:!!document.querySelector('#offline-bar')})"

async def signin(ctx, lb=False):
    pg=await ctx.new_page(); pg.errs=[]
    pg.on('pageerror', lambda e: (pg.errs.append(str(e)), print('  page error:', e)))
    await pg.goto(B)
    await pg.evaluate("localStorage.setItem('mare.lbAsked','true')")
    if lb: await pg.evaluate("localStorage.setItem('mare.lb', JSON.stringify({user:'modren12',token:'good'}))")
    await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.shelf .card')
    return pg
async def play(pg, al='al2', n=0):
    await pg.goto(B+'#/album/'+al); await pg.wait_for_selector('.track'); await pg.click(f'.track >> nth={n}')
    await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)
async def until(pg, js, ms=8000):
    try: await pg.wait_for_function(js, timeout=ms); return True
    except Exception: return False
desk=dict(viewport={'width':1280,'height':800})

async def c1(p, br):
    ctx=await br.new_context(**desk); pg=await signin(ctx); get('__trickle?20000')
    await play(pg, 'al2', 1); await pg.wait_for_timeout(9000)
    n0=len(get('__log')); a=await pg.evaluate(ST); get('__gate?502')
    ok=await until(pg, "Player.audio.paused && Player.waitNet", 25000); s=await pg.evaluate(ST)
    if not ok and NAME=='webkit': await pg.wait_for_timeout(1500); ok=abs((await pg.evaluate(ST))['pos']-s['pos'])<0.1   # desktop WebKit reports no error: it stands still on the song
    say(ok and s['i']==a['i'], 'Navidrome gone mid-song: it waits on the same song', s)
    say(s['off'] and s['bar'], 'and says that Navidrome isn\'t answering', await pg.evaluate("document.querySelector('#offline-bar')?.textContent"))
    await pg.wait_for_timeout(6000)
    asked=[x for x in get('__log')[n0:] if x.startswith('gate stream')]
    say(len(asked)<=12, 'the songs aren\'t asked for over and over meanwhile', f'{len(asked)} times')
    get('__gate?0'); ok=await until(pg, "!Player.audio.paused && Player.audio.currentTime>0.5", 12000); await pg.wait_for_timeout(1000); b=await pg.evaluate(ST)
    say(ok and b['i']==a['i'] and s['pos']-2<=b['pos']<=s['pos']+13, 'back: the same song carries on where it stopped', f"{s['pos']:.1f} -> {b['pos']:.1f}")
    say(await until(pg, "!Offline.offline && !document.querySelector('#offline-bar')", 16000), 'and the notice is gone')
    await ctx.close()

async def c2(p, br):
    ctx=await br.new_context(**desk); pg=await signin(ctx); get('__trickle?400000')
    await play(pg, 'al2', 3); await pg.wait_for_timeout(1500); await pg.evaluate("Player.seek(30)"); await pg.wait_for_timeout(1200); await pg.evaluate("Player.toggle()"); await pg.wait_for_timeout(300)
    a=await pg.evaluate(ST); get('__gate?502'); await pg.reload(); await pg.wait_for_timeout(5000); b=await pg.evaluate(ST)
    say(abs(b['pos']-a['pos'])<2 and b['i']==a['i'] and b['n']==a['n'], 'opened while Navidrome is away: song and place kept', f"{a['pos']:.1f} -> {b['pos']:.1f}")
    await pg.reload(); await pg.wait_for_timeout(2500); b=await pg.evaluate(ST)
    say(abs(b['pos']-a['pos'])<2, 'also when opened a second time', f"{b['pos']:.1f}")
    get('__gate?0'); await pg.evaluate("API.call('ping')"); await pg.wait_for_timeout(2500); c=await pg.evaluate(ST)
    say(c['paused'], 'back: nothing starts by itself')
    await pg.evaluate("Player.toggle()"); ok=await until(pg, "!Player.audio.paused && Player.audio.currentTime>1", 8000); d=await pg.evaluate(ST)
    say(ok and a['pos']-2<=d['pos']<=a['pos']+6, 'Play plays, from that place', f"{d['pos']:.1f}")
    await pg.evaluate("Player.toggle()"); a=await pg.evaluate(ST); get('__gate?502'); await pg.reload(); await pg.wait_for_timeout(4000)
    await pg.evaluate("Player.toggle()"); await pg.wait_for_timeout(2500); get('__gate?0')
    ok=await until(pg, "!Player.audio.paused && Player.audio.currentTime>1", 12000); d=await pg.evaluate(ST)
    say(ok and a['pos']-2<=d['pos']<=a['pos']+8, 'Play pressed while it was away: starts when it is back', f"{a['pos']:.1f} -> {d['pos']:.1f}")
    await ctx.close()

async def c3(p, br):
    ctx=await br.new_context(**desk, service_workers='block'); pg=await signin(ctx); await play(pg, 'al2', 1); await pg.wait_for_timeout(800)
    await pg.evaluate("SignIn.WAIT=2500"); a=await pg.evaluate(ST); get('__lock?1')
    await pg.evaluate("location.hash='#/artists'"); await pg.wait_for_timeout(1200); b=await pg.evaluate(ST)
    out=await pg.evaluate("({login:!document.querySelector('#login').hidden, session:!!localStorage['mare.session'], bar:document.querySelector('#signin-bar')?.textContent||''})")
    say(b['n']==a['n'] and out['session'] and not out['login'], 'sign-in turned away for a moment: still signed in, queue there', f"{a['n']} -> {b['n']} songs, login shown {out['login']}")
    say(not b['paused'], 'the song plays on'); say('Trying again' in out['bar'], 'it says so', out['bar'])
    get('__lock?0'); ok=await until(pg, "!document.querySelector('#signin-bar') && !document.querySelector('#main > .empty') && location.hash==='#/artists' && document.querySelector('#main a[href^=\"#/artist/\"]')", 6000)
    say(ok, 'a moment later the page opens by itself')
    get('__lock?1'); await pg.evaluate("SignIn.WAIT=600; API.bust(); location.hash='#/songs'")
    ok=await until(pg, "!document.querySelector('#login').hidden", 6000); say(ok, 'still refused after two more tries: the password is asked for')
    get('__lock?0'); n=await pg.evaluate("Player.queue.length")
    await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','nope'); await pg.click('button[type=submit]'); await pg.wait_for_timeout(500)
    say('Wrong' in await pg.text_content('#login-error'), 'a wrong password is told')
    await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]'); await pg.wait_for_selector('.track', timeout=5000)
    c=await pg.evaluate(ST); say(c['n']==n and c['id']==a['id'], 'signed in again: the same queue', f"{c['n']} songs")
    get('__lock?1'); await pg.reload(); await pg.wait_for_timeout(1500); d=await pg.evaluate(ST); login=await pg.evaluate("!document.querySelector('#login').hidden")
    say(d['n']==n and not login, 'opened during the refusal: the same', f"{d['n']} songs, login shown {login}")
    get('__lock?0'); await ctx.close()

async def c4(p, br):
    ctx=await br.new_context(**desk, service_workers='block'); pg=await signin(ctx)
    r=await pg.evaluate("""async()=>{ const base=(await API.call('search3',{query:'',songCount:500,artistCount:0,albumCount:0})).searchResult3.song, many=[];
      for(let i=0;i<2000;i++) many.push({...base[i%base.length], id:'x'+i, contributors:Array(6).fill({role:'performer',artist:{id:'abcdef',name:'Some Artist Name'}}), path:'Music/Artist/Album/'+i+'.flac'});
      Player.playList(many,0,{shuffle:true}); await new Promise(r=>setTimeout(r,300)); Player.audio.pause(); Player.persist();
      return {size:(localStorage['mare.player']||'').length, keep:Player.queue.slice(0,5).map(s=>s.id)} }""")
    say(0<r['size']<700000, 'a shuffled playlist of 2,000 songs is kept in little space', f"{r['size']:,} characters")
    await pg.evaluate("""()=>{ localStorage.setItem('mare.lbc.old', JSON.stringify({t:Date.now()-9*864e5,v:1})); localStorage.setItem('mare.lbc.new', JSON.stringify({t:Date.now(),v:1})) }""")
    await pg.reload(); await pg.wait_for_selector('.shelf .card')
    b=await pg.evaluate("({first:Player.queue.slice(0,5).map(s=>s.id), n:Player.queue.length, order:Player.order&&Player.order.length})")
    say(b['first']==r['keep'] and b['n']==1000, 'and comes back the same after a reload', b)
    u=await pg.evaluate("(()=>{ const c=Player.current().id; Player.toggleShuffle(); const q=Player.queue.map(s=>+s.id.slice(1)); return {cur:Player.current().id===c, sorted:q.every((x,i)=>!i||x>q[i-1])} })()")
    say(u['cur'] and u['sorted'], 'shuffle off after a reload: the original order, on the same song', u)
    await pg.wait_for_timeout(3200)
    say(await pg.evaluate("!localStorage['mare.lbc.old'] && !!localStorage['mare.lbc.new']"), 'old remembered answers are cleared after opening')
    f="""(kind)=>{ let n=0; for(let s=1<<20;s>=16;s>>=1) for(;;){ try{ localStorage.setItem(kind+(n++), '{"t":'+Date.now()+',"v":"'+'x'.repeat(s)+'"}') }catch{ break } } return n }"""
    await pg.evaluate(f, 'mare.lbc.fill');
    await pg.evaluate("Prefs.set('quality','mp3-192'); Player.playList(Player.queue.slice(0,40).reverse(),0,{shuffle:false}); Player.audio.pause(); Player.persist()")
    q=await pg.evaluate("Player.queue.slice(0,5).map(s=>s.id)"); await pg.reload(); await pg.wait_for_selector('.shelf .card')
    z=await pg.evaluate("({q:Prefs.get('quality'), first:Player.queue.slice(0,5).map(s=>s.id)})")
    say(z['q']=='mp3-192' and z['first']==q, 'storage full of remembered answers: settings and queue are still kept', z)
    await pg.evaluate("Object.keys(localStorage).filter(k=>/^mare\\.(lbc|m|mb|hist|front|catalog|tints)/.test(k)).forEach(k=>localStorage.removeItem(k))"); await pg.evaluate(f, 'other')
    t=await pg.evaluate("(()=>{ Prefs.set('dlQuality','x'.repeat(3000)); return document.querySelector('#toast').textContent })()")
    say('full' in t, 'really full: it says so', t)
    await ctx.close()

async def c5(p, br):
    ctx=await br.new_context(**desk); pg=await signin(ctx); await pg.reload(); await pg.wait_for_selector('.shelf .card')
    await pg.goto(B+'#/album/al5'); await pg.wait_for_selector('.track'); await pg.goto(B+'#/artists'); await pg.wait_for_selector('#main a[href^="#/artist/"]')
    get('__badfile?so2_2'); get('__halffile?so2_3')
    await pg.goto(B+'#/album/al2'); await pg.wait_for_selector('[data-dl]'); await pg.click('[data-dl]'); await until(pg, "Offline.has('album:al2') && !Offline.jobs.size", 30000)
    r=await pg.evaluate("({b:Offline.hasSong('so2_2'), h:Offline.hasSong('so2_3'), g:Offline.hasSong('so2_4'), t:document.querySelector('[data-dl]').textContent, on:document.querySelector('[data-dl]').classList.contains('on')})")
    say(not r['b'] and not r['h'] and r['g'], 'an error message and half a song aren\'t kept as songs, the good ones are', r)
    say(not r['on'] and 'rest' in r['t'], 'the button offers the rest instead of "Downloaded"', r['t'])
    get('__badfile?'); get('__halffile?'); await pg.click('[data-dl]'); await until(pg, "!Offline.jobs.size && document.querySelector('[data-dl].on')", 30000)
    say(await pg.evaluate("Offline.hasSong('so2_2') && Offline.hasSong('so2_3') && document.querySelector('[data-dl]').textContent.includes('Downloaded')"), 'pressed again: complete')
    await pg.evaluate("caches.open('mare-audio').then(c=>c.put('/offline/song/so2_5', new Response('{\"error\":70}',{headers:{'Content-Type':'application/json','Content-Length':'12'}})))")
    await pg.click('.track >> nth=4'); ok=await until(pg, "!Player.audio.paused && Player.pos()>0.5", 8000); s=await pg.evaluate(ST)
    say(ok and s['id']=='so2_5', 'a broken copy from before: the song streams instead of being skipped', s)
    await pg.evaluate("Player.toggle()"); get('__gate?502'); await pg.reload(); await pg.wait_for_timeout(2500)
    await pg.goto(B+'#/album/al5'); await pg.wait_for_timeout(1500); h=await pg.evaluate("[location.hash, document.querySelectorAll('.track').length]")
    say(h==['#/album/al5',8], 'Navidrome away, with downloads: an album seen before opens', h)
    await pg.goto(B+'#/artists'); await pg.wait_for_timeout(1500); h=await pg.evaluate("[location.hash, document.querySelectorAll('#main a[href^=\"#/artist/\"]').length>3]"); say(h==['#/artists',True], 'and the artists', h)
    await pg.goto(B+'#/album/al2'); await pg.wait_for_timeout(1000); say('Downloaded' in (await pg.text_content('.detail-kicker')), 'the downloaded album opens from the download')
    await pg.goto(B+'#/album/al9'); await pg.wait_for_timeout(2500); h=await pg.evaluate("location.hash"); say(h=='#/downloads', 'one never seen leads to the downloads', h)
    get('__gate?0'); await ctx.close()

async def c6(p, br):
    ctx=await br.new_context(**desk); pg=await signin(ctx)
    await pg.evaluate("store.set('scrobbleQueue',[{id:'so1_1',submission:true,time:1700000000000},{id:'so1_2',submission:true,time:1700000300000}])")
    n=get('__log').count('scrobble'); await pg.reload(); await pg.wait_for_timeout(5000); m=get('__log').count('scrobble'); left=await pg.evaluate("(store.get('scrobbleQueue')||[]).length")
    say(m-n==2 and left==0, 'plays kept from an outage are sent once when Maré opens', f'{m-n} sent, {left} left'); await ctx.close()

async def c7(p, br):
    ctx=await br.new_context(**desk); pg=await signin(ctx)
    r=await pg.evaluate("""()=>{ Prefs.set('quality','opus128'); const s={id:'z',duration:57,suffix:'flac',bitRate:900}, e=(d,o=0)=>Player.end({_song:s,_offset:o,duration:d,currentTime:0});
      const out=[e(57.9935), e(Infinity), e(27.9935,30), e(0), e(12)]; Prefs.set('quality','original'); out.push(e(57.9935)); return out }""")
    say([round(x,2) for x in r]==[57.99,58,57.99,58,58,57.99], 'the end of a converted song: its true length, or a second of patience', r); await ctx.close()

async def c8(p, br):
    ctx=await br.new_context(**desk, service_workers='block'); pg=await signin(ctx, lb=True); bad='Fine <b>words</b> here.<img src="x" onerror="window.__ran=1"><script>window.__ran=2</script><svg onload="window.__ran=3">'
    async def sub(route, body): await route.fulfill(content_type='application/json', body=json.dumps(body))
    ok=lambda **k: {"subsonic-response":{"status":"ok","version":"1.16.1",**k}}
    await pg.route('**/rest/getAlbumInfo2*', lambda r: sub(r, ok(albumInfo={"notes":bad})))
    await pg.route('**/rest/getArtistInfo2*', lambda r: sub(r, ok(artistInfo2={"biography":bad})))
    await pg.route('**/lb/1/playlist/*', lambda r: sub(r, {"playlist":{"title":"Weekly Jams for x, week of 2026-10-06 Mon","annotation":bad,"track":[]}}))
    seen=[]
    for h,sel in (('#/album/al3','.liner-notes'),('#/artist/ar1','.bio'),('#/lb/wj2','.lb-about')):
        await pg.goto(B+h); await pg.wait_for_selector(sel); await pg.wait_for_timeout(500); seen.append(await pg.text_content(sel))
    ran=await pg.evaluate("window.__ran"); say(ran is None and all(x.strip()=='Fine words here.' for x in seen), 'text from outside is shown as text, nothing in it runs', [ran,*seen]); await ctx.close()

async def c9(p, br):
    ctx=await br.new_context(**desk); pg=await signin(ctx, lb=True); await pg.wait_for_selector('.mfy-card:not(.skel)')
    t=await pg.evaluate("[...document.querySelectorAll('.mfy-card')].map(c=>c.querySelector('.mfy-title').textContent+' | '+c.querySelector('.mfy-sub').textContent)")
    dj=[x for x in t if x.startswith('Daily')][0]; say('Week' not in dj and '12' in dj and all('Week of' in x for x in t if x!=dj), 'Daily Jams shows its day, the weekly ones their week', t)
    red="[...document.querySelectorAll('.section')].find(s=>s.querySelector('h2')?.textContent==='Rediscover')"
    await pg.wait_for_function(f"!!{red}"); ids=f"[...{red}.querySelectorAll('.card')].map(c=>c.getAttribute('href')).join()"; one=await pg.evaluate(ids)
    await pg.goto(B+'#/albums'); await pg.wait_for_selector('.card'); await pg.goto(B+'#/home'); await pg.wait_for_function(f"!!{red}"); two=await pg.evaluate(ids)
    say(one==two and one.count(',')>2, 'Rediscover keeps its albums during the day');
    q=await pg.text_content('.feature-quote'); say('songs from it' in q, 'the album of the week counts songs', q)
    w=await pg.evaluate("(()=>{ const t=document.querySelector('.feature-title'), r=document.createRange(); r.selectNodeContents(t); return [new Set([...r.getClientRects()].map(x=>Math.round(x.top))).size, t.textContent, t.scrollWidth<=t.clientWidth] })()")
    say(w[0]<=len(w[1].split()) and w[2], 'no word of its title is cut in two', w)
    await pg.click('.side-nav a[href="#/library"]'); await pg.wait_for_selector('.lib-links'); say(await pg.locator('a[href^="#/smart/"]').first.is_visible() and await pg.locator('.side-nav a[href="#/library"].active').count()==1, 'Library in the sidebar opens the library with its smart playlists')
    await pg.goto(B+'#/album/al1'); await pg.wait_for_selector('.track'); m=await pg.text_content('.sleeve-front .detail-meta'); say('songs played' in m and 'time' not in m, 'the album page counts songs', m)
    await pg.goto(B+'#/year/2025'); await pg.wait_for_selector('#year-body .track', timeout=30000)
    y=await pg.evaluate("""()=>{ const s=store.get('hist.2025'); const rows=[...document.querySelectorAll('#year-body .track')].map(r=>[r.dataset.song, r.querySelector('.t-plays')?.textContent.trim()]);
      const by=Object.entries(s.songs).sort((a,b)=>b[1]-a[1]); return {rows:rows.slice(0,3), all:rows.length, nums:rows.map(r=>parseInt((r[1]||'').replace(/\\D/g,''))||0), top:by[0]} }""")
    say(y['nums'][0]>=y['top'][1] and y['nums']==sorted(y['nums'],reverse=True), 'Your Year\'s top songs show that year\'s plays, most first', y['nums'])
    say('songs from it' in (await pg.text_content('#year-body .feature-quote')), 'and its album too', await pg.text_content('#year-body .feature-quote')); await ctx.close()

async def c10(p, br):
    ctx=await br.new_context(**desk); pg=await signin(ctx); K=pg.keyboard
    await pg.goto(B+'#/album/al2'); await pg.wait_for_selector('.track'); await K.press('Tab'); await pg.evaluate("document.querySelectorAll('.t-more')[2].focus()"); await K.press('Enter')
    await pg.wait_for_selector('#menu:not([hidden])'); say(await pg.evaluate("document.activeElement.textContent")=='Play', 'the "…" menu starts with Play')
    await K.press('Escape'); say(await pg.evaluate("document.activeElement===document.querySelectorAll('.t-more')[2]"), 'Esc: focus back on "…"')
    await K.press('Enter'); await K.press('Enter'); ok=await until(pg, "!Player.audio.paused && Player.pos()>0.2"); s=await pg.evaluate(ST); say(ok and s['i']==2 and s['n']==8, 'Play plays the song in its album', s)
    await pg.evaluate("document.querySelector('.player [data-act=repeat]').focus()"); await K.press('Tab'); await K.press('Shift+Tab'); r0=await pg.evaluate("Player.repeat"); await K.press(' '); await pg.wait_for_timeout(200)
    say(await pg.evaluate("Player.repeat")!=r0 and not await pg.evaluate("Player.audio.paused"), 'Space presses the button reached with Tab')
    await pg.click('.player [data-act=repeat]'); r0=await pg.evaluate("Player.repeat"); await K.press(' '); await pg.wait_for_timeout(300)
    say(await pg.evaluate("Player.repeat")==r0 and await pg.evaluate("Player.audio.paused"), 'after a click with the mouse Space pauses')
    await K.press('Tab'); await pg.evaluate("document.querySelector('.p-now').focus()"); await K.press('Enter'); await pg.wait_for_timeout(500)
    say(await pg.evaluate("document.querySelector('#np').contains(document.activeElement) && document.querySelector('#app').inert"), 'Now Playing takes the focus; the page under it is out of reach')
    out=False
    for _ in range(30):
        await K.press('Tab'); out=out or await pg.evaluate("document.querySelector('#app').contains(document.activeElement)")
    say(not out, 'Tab stays inside it')
    await K.press('Escape'); await pg.wait_for_timeout(500); say(await pg.evaluate("document.activeElement===document.querySelector('.p-now') && !document.querySelector('#app').inert"), 'closed: focus back where it was')
    await pg.goto(B+'#/playlists'); await pg.wait_for_selector('[data-act=pl-new]'); await pg.evaluate("document.querySelector('[data-act=pl-new]').focus()"); await K.press('Enter'); await pg.wait_for_selector('.sheet'); await pg.wait_for_timeout(100); out=False
    for _ in range(8):
        await K.press('Tab'); out=out or await pg.evaluate("document.querySelector('#app').contains(document.activeElement)")
    await pg.evaluate("document.querySelector('.sheet input').focus()"); await K.press('Escape'); await pg.wait_for_timeout(200)
    ok=await pg.evaluate("!document.querySelector('#app').inert"); await pg.goto(B+'#/album/al2'); await pg.wait_for_selector('.track'); await pg.click('.t-more >> nth=1', force=True); await pg.click('[data-mi=addpl]'); await pg.click('.pl-opt[data-pl] >> nth=0'); await pg.wait_for_timeout(700)
    say(ok and await pg.evaluate("!document.querySelector('#app').inert && !document.querySelector('.sheet-wrap')"), 'the page is free again after adding a song to a playlist')
    await pg.goto(B+'#/playlists'); await pg.wait_for_selector('[data-act=pl-new]'); await pg.evaluate("document.querySelector('[data-act=pl-new]').focus()"); await K.press('Enter'); await pg.wait_for_selector('.sheet'); await pg.wait_for_timeout(60); await K.press('Escape'); await pg.wait_for_timeout(200)
    say(not out and await pg.evaluate("document.activeElement===document.querySelector('[data-act=pl-new]') && !document.querySelector('#app').inert"), 'a sheet keeps the focus and gives it back'); await ctx.close()

async def c11(p, br):
    ctx=await br.new_context(**phone(p, 390, 844)); pg=await signin(ctx, lb=True); await pg.wait_for_selector('.mfy-card:not(.skel)')
    m=await pg.evaluate("""()=>[...document.querySelectorAll('.mfy-card')].map(c=>{ const b=c.getBoundingClientRect(), k=c.querySelector('.mfy-kicker').getBoundingClientRect(), t=c.querySelector('.mfy-title'), tb=t.getBoundingClientRect(), s=c.querySelector('.mfy-sub').getBoundingClientRect();
      const r=document.createRange(); r.selectNodeContents(t); const tr=r.getBoundingClientRect(), lines=new Set([...r.getClientRects()].map(x=>Math.round(x.top))).size; const line=b.top+64; return {line:k.bottom<=line+1&&tb.top>=line+3, fits:tr.right<=b.right-8&&t.scrollWidth<=t.clientWidth&&lines<=t.textContent.split(' ').length, under:s.top>=tb.bottom-1&&s.bottom<=b.bottom} })""")
    say(all(x['line'] and x['fits'] and x['under'] for x in m), 'Made for You cards: nothing struck through or cut', m)
    await pg.locator('.mfy').scroll_into_view_if_needed(); await pg.screenshot(path=f'{SP}/r19-mfy.png')
    await pg.goto(B+'#/lb/we1'); await pg.wait_for_selector('#lb-have .track'); w=await pg.evaluate("[document.querySelector('#main').scrollWidth, document.querySelector('#main').clientWidth]"); say(w[0]<=w[1], 'its page doesn\'t scroll sideways', w); await pg.screenshot(path=f'{SP}/r19-lb.png')
    await pg.goto(B+'#/artist/ar1'); await pg.wait_for_selector('.profile h1')
    a=await pg.evaluate("""()=>{ const h=document.querySelector('.profile h1'), out={}; for (const n of ['António Variações','Ana Moura']) { const t=document.createElement('template'); t.innerHTML='<h1'+titleSize(n)+'>'+n+'</h1>'; h.className=t.content.firstChild.className; h.textContent=n; const c=getComputedStyle(h); out[n]=+(parseFloat(c.lineHeight)/parseFloat(c.fontSize)).toFixed(2) } h.className='h-acc'; h.textContent='António Variações'; return out }""")
    say(a['António Variações']>=1 and a['Ana Moura']<0.95, 'titles with accents get room, the others stay tight', a); await pg.screenshot(path=f'{SP}/r19-accents.png')
    h=await pg.evaluate("[matchMedia('(hover: hover)').matches, [...document.styleSheets].flatMap(s=>{try{return [...s.cssRules]}catch{return []}}).filter(r=>r.selectorText&&/icon-btn:hover|\\.btn:hover/.test(r.selectorText)).length]")
    say(h[1]==0, 'hover looks only where there is a mouse', h)
    c=await pg.evaluate("""()=>{ const l=[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules]}catch{return []}}).find(r=>r.selectorText==='.np-lyrics.synced .ly-line'); return +(/([.\\d]+)\\)$/.exec(l.style.color)[1]) }"""); say(c>=0.7, 'the next lines of the lyrics can be read', c)
    r=await pg.evaluate("""async()=>{ const A=Atlas, fake={n:0}; const real={draw:A.draw,svg:A.svg,inView:A.inView,spin:A.spin};
      A.draw=()=>{ fake.n++; const t=performance.now(); while(performance.now()-t<30); }; A.svg=document.body; A.inView=true; A.spin=true; A.spun=0; A.TURNS=5000; const x=A.rot[0]; A.turn();
      await new Promise(r=>setTimeout(r,2500)); const n=fake.n; await new Promise(r=>setTimeout(r,4500)); const stopped=!A.turning, m=fake.n; await new Promise(r=>setTimeout(r,800)); const o={share:n*30/2500, stopped:stopped&&fake.n===m}; Object.assign(A,real); A.TURNS=40000; return o }""")
    say(r['share']<0.3 and r['stopped'], 'the globe leaves a slow phone time to breathe, and comes to rest', r); await ctx.close()

async def main():
    print(f'== {NAME}')
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
        for k in ONLY:
            print(f'-- case {k}'); reset(); t=time.time()
            try: await globals()['c'+k](p, br)
            except Exception as e: say(False, f'case {k} stopped', str(e).split('\n')[0][:200])
            print(f'   ({time.time()-t:.0f} s)')
        reset(); get('__real?0'); await br.close()
    print('\nPROBLEMS:' if problems else '\nround 19: all ok'); [print(' -', x) for x in problems]
    if problems: sys.exit(1)
asyncio.run(main())
