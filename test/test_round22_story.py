# 1.12.0, "Your history": are the numbers right, and does the way from ListenBrainz over the server to the device work? What is seen of it is
# test_round23_pages.py's business. The history and the numbers it must give come from test/mock_story.py (plain loops, not app/story.js).
# Each case prints ok / PROBLEM (and "note" for what isn't a matter of right or wrong); the suite ends with an error when there is a problem.
#  1 2 3  every album, artist and month in Lisbon, São Paulo and Auckland; Your Year's columns = the month pages
#  4  the same for a file with only the newest plays, and with three stray plays years before
#  5  which release is which album (a table of names), doubles, recorded stretches
#  6  the real program: switched on, read by pages, the hourly round, stopped and deleted
#  7  the real program and more than 10,000 plays: the export is asked for, waited for, handed over, deleted; which old ones are taken
#  8  the real program: another ListenBrainz name, another Navidrome user, a sign-in that is refused later, gone and back
#  9  no such service (404, 502, a web page): Maré as in 1.11.0, one look every six hours, no notice, no sign-in screen
# 10  what an older version left in the browser (hist.<year> 1 and 2, Moments, On This Day)
# 11  a play just made; offline; signed out and in as somebody else; ListenBrainz disconnected
# 12  the browser's storage is full; nothing personal in an address, a log or the storage
import asyncio, os, sys, json, time, re, hashlib
from urllib.request import urlopen
from urllib.parse import quote, unquote, urlparse, parse_qs
from playwright.async_api import async_playwright
from browser import launch, NAME
from mock_story import TOKEN, EITHER, norm, each_artist, plain, HOLE, at
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:%s/'%os.environ.get('MARE_MOCK_PORT','8765'))
get=lambda path: json.loads(urlopen(B+path).read())
ONLY=[x for x in os.environ.get('CASES','1,2,3,4,5,6,7,8,9,10,11,12').split(',') if x]
problems=[]
def say(ok, text, extra=''):
    print(('ok      ' if ok else 'PROBLEM ')+text+(f'  [{str(extra)[:600]}]' if extra!='' else ''), flush=True)
    if not ok: problems.append(text)
note=lambda text, extra='': print('note    '+text+(f'  [{str(extra)[:600]}]' if extra!='' else ''), flush=True)

async def until(pg, js, ms=8000):
    try: await pg.wait_for_function(js, timeout=ms); return True
    except Exception: return False
async def wait(what, seconds=15, step=.1):
    end=time.time()+seconds
    while True:
        r=await what()
        if r or time.time()>end: return r
        await asyncio.sleep(step)

HELP=r"""window.S={
  plain(x){ if(!x) return x; const o={...x}; if(o.plays instanceof Map) o.plays=Object.fromEntries(o.plays); return o },
  async album(id){ const r=await API.call('getAlbum',{id}); return S.plain(Story.album(r.album, r.album.song)) },
  async artist(id){ const r=await API.call('getArtist',{id}); return S.plain(Story.artist(r.artist, r.artist.album||[])) },
  // Everything a page can ask, at once. (Wrong answers are part of the test, so one that throws is told, not hidden.)
  async all(albums, artists, months, years){ const o={albums:{},artists:{},months:{},years:{}}, t=async(f)=>{ try{ return await f() }catch(e){ return {threw:String(e)} } };
    for(const i of albums) o.albums[i]=await t(()=>S.album(i)); for(const i of artists) o.artists[i]=await t(()=>S.artist(i));
    for(const k of months){ const [y,m]=k.split('/').map(Number); o.months[k]=await t(()=>S.plain(Story.month(y,m))) }
    for(const y of years) o.years[y]=await t(async()=>{ const s=await Listens.year(+y); return {months:s.months,plays:s.plays} });
    o.set=[...Story.months()]; o.count=Story.file.count; o.n=Story.file.at_.length; return o },
  keys(re){ return Object.keys(localStorage).filter(k=>re.test(k)).sort() },
  dump(){ return Object.fromEntries(Object.keys(localStorage).map(k=>[k,localStorage[k]])) },
  async copies(){ if(!window.caches) return null; if(!(await caches.keys()).includes('mare-story')) return []; const c=await caches.open('mare-story'), out=[]; for(const r of await c.keys()) out.push([decodeURIComponent(new URL(r.url).pathname), (await (await c.match(r)).text()).length]); return out },
};"""

# A signed-in Maré with ListenBrainz connected. asked = every request of the page; the listening-history question is answered already.
async def signin(br, lb=True, tz='Europe/Lisbon', user='demo', password='secret', keep=None, before='', clock=False, sw=False, wait_file=True, **kw):
    ctx=await br.new_context(service_workers='allow' if sw else 'block', timezone_id=tz, viewport={'width':1280,'height':800}, **kw); pg=await ctx.new_page(); watch(pg)
    if clock: await ctx.clock.install()
    await ctx.add_init_script(HELP)
    await pg.goto(B); s={'mare.lbAsked':'true','mare.storyAsked':'true', **({'mare.lb':json.dumps({'user':'modren12','token':TOKEN})} if lb else {}), **(keep or {})}
    await pg.evaluate("s=>{ for(const [k,v] of Object.entries(s)) localStorage.setItem(k,v) }", s)
    if before: await pg.evaluate(before)
    await login(pg, user, password)
    if wait_file: await pg.evaluate("Catalog.ensure().then(()=>0)"); await ready(pg)
    return ctx, pg
def watch(pg):
    pg.asked=[]; pg.said=[]; pg.sent=[]
    pg.on('pageerror', lambda e: 'due to access control checks' in str(e) or print('  page error:', e))
    pg.on('console', lambda m: pg.said.append(m.text)); pg.on('request', lambda r: (pg.asked.append((time.time(), r.method, r.url)), pg.sent.append((r.url, r.headers, r.post_data if r.method=='POST' else ''))))
async def login(pg, user='demo', password='secret'):
    await pg.fill('input[name=user]',user); await pg.fill('input[name=pass]',password); await pg.click('button[type=submit]'); await pg.wait_for_selector('.shelf .card')
async def ready(pg):
    await pg.evaluate("Story.sync(true).then(()=>0)"); return await until(pg, "Story.ready()")
stories=lambda pg, since=0: [urlparse(u).path for t,m,u in pg.asked[since:] if '/story/' in urlparse(u).path]
state=lambda: get('__story/info')

# ---- the numbers
def same_facts(want, got):
    """What differs, in words; '' when nothing does."""
    if want is None or got is None: return '' if want is got is None else f'want {json.dumps(want)[:260]}, got {json.dumps(got)[:260]}'
    if 'threw' in got: return got['threw']
    if want['only']=={'kind':'never'}: return '' if (got.get('only') or {}).get('kind')=='never' and not got.get('total') else f'want never played, got {json.dumps(got)[:200]}'
    out=[]
    for k in ('total','first','most','last','back','years','only','topAlbum'):
        if k not in want or want[k]==EITHER: continue
        w,g=want[k],got.get(k)
        if k=='topAlbum' and g: g={x:g.get(x) for x in ('id','n')}
        if isinstance(w,dict) and isinstance(g,dict): g={x:g.get(x) for x in w}
        if (w or None)!=(g or None): out.append(f'{k}: want {json.dumps(w)}, got {json.dumps(g)}')
    if 'plays' in want: out+=[f'plays of {i}: want {n}, got {(got.get("plays") or {}).get(i,0)}' for i,n in want['plays'].items() if n!=(got.get('plays') or {}).get(i,0)]
    return '; '.join(out)
def same_month(want, got, year):
    if not got or 'threw' in got: return str(got)
    out=[]; A=got['albums']; mine={x['id']:x['n'] for x in A if x.get('id')}; rest={}
    for x in A:
        if not x.get('id'): rest[key_of(x['name'])]=rest.get(key_of(x['name']),0)+x['n']
    if got['total']!=want['total']: out.append(f"total: want {want['total']}, got {got['total']}")
    if len(mine)!=len([x for x in A if x.get('id')]): out.append('one album twice')
    if mine!=want['library']: out.append(f"library albums: want {want['library']}, got {mine}")
    if rest!=want['elsewhere']: out.append(f"other albums: want {want['elsewhere']}, got {rest}")
    if [x['n'] for x in A]!=sorted((x['n'] for x in A), reverse=True): out.append('albums not most first')
    if sorted(map(key_of,got['others']))!=sorted(want['elsewhere']): out.append(f"others: want {sorted(want['elsewhere'])}, got {got['others']}")
    songs={}
    for x in got['songs']: k=(each_artist(x['artist']) or [x['artist']])[0]+'|'+x['title']; songs[k]=songs.get(k,0)+x['n']
    ws={}
    for k,n in want['songs'].items(): a,t=k.split('|',1); k=(each_artist(a) or [a])[0]+'|'+t; ws[k]=ws.get(k,0)+n
    if len(ws)<=60 and songs!=ws or len(ws)>60 and sorted(songs.values(),reverse=True)!=sorted(ws.values(),reverse=True)[:60]: out.append(f'songs: {[ (k,ws.get(k),songs.get(k)) for k in {**ws,**songs} if ws.get(k)!=songs.get(k)][:6]}')
    first=[[x.get('artistId'),x['at']] for x in got['first']]
    if first!=want['first']: out.append(f"first heard: want {want['first']}, got {got['first']}")
    return '; '.join(out)
from mock_story import other
key_of=lambda name: plain(name)+(' *' if other(name) else '')

async def numbers(pg, tz, what, lb_years=True, skip=()):
    """All of it against the numbers of mock_story.py."""
    e=get(f'__story/expect?tz={tz}&now={int(time.time())}'); g=await pg.evaluate("([a,b,c,d])=>S.all(a,b,c,d)", [list(e['albums']),list(e['artists']),list(e['months']),list(e['years'])])
    say(g['n']==e['count'], f'{what}: plays after doubles', f"{g['n']} of {g['count']}")
    for kind in ('albums','artists'):
        bad={i:d for i in e[kind] if (d:=same_facts(e[kind][i],g[kind][i]))}
        say(not bad, f"{what}: every {kind[:-1]}'s story ({len(e[kind])})", '' if not bad else list(bad.items())[0])
        for i,d in list(bad.items())[1:]: print(f'            {i}: {d[:500]}')
    now=time.localtime()
    months=[k for k in e['months'] if k not in skip]; bad={k:d for k in months if (d:=same_month(e['months'][k],g['months'][k],int(k[:4])))}
    say(not bad, f'{what}: every month ({len(months)})', '' if not bad else list(bad.items())[0])
    for k,d in list(bad.items())[1:6]: print(f'            {k}: {d[:500]}')
    set_=sorted('/'.join(str(int(x)) for x in k.split('/')) for k in g['set']); say(set_==sorted(months), f'{what}: months() names the months with plays', sorted(set(set_)^set(months)) or len(set_))
    wrong=[]
    for y,row in e['years'].items():
        L=(g['years'][y] or {}).get('months'); one=next((g['months'][k]['year'] for k in months if k.startswith(y+'/') and g['months'].get(k)), None)
        if skip and any(k.startswith(y+'/') for k in skip): continue
        if L!=row: wrong.append(f'Your Year {y}: want {row}, got {L}')
        if one is not None and [x or 0 for x in one]!=row: wrong.append(f'month().year of {y}: want {row}, got {one}')
    say(not wrong, f'{what}: the twelve columns are the twelve month pages', '; '.join(wrong))
    return e,g

async def numbers_case(p, br, tz):
    get('__story?1'); ctx,pg=await signin(br, tz=tz); e,g=await numbers(pg, tz, tz)
    now=await pg.evaluate("(()=>{ const d=new Date(); const x=Story.month(d.getFullYear(), d.getMonth()+1); return [d.getMonth(), x&&x.year] })()")
    say([v is None for v in now[1]]==[i>now[0] for i in range(12)], f'{tz}: only the months to come are null', now[1])
    edge=e['months'].get('2023/7',{}).get('total'), e['months'].get('2023/6',{}).get('total'); print(f'            (June and July 2023 here: {edge[1]} and {edge[0]} plays)')
    # The year page itself: the numbers over its columns.
    await pg.evaluate("location.hash='#/year/2023'"); ok=await until(pg, "document.querySelectorAll('.vbars')[0]?.querySelectorAll('.vbar').length===12", 15000)
    cols=await pg.evaluate("[...(document.querySelectorAll('.vbars')[0]?.querySelectorAll('.vbar-n')||[])].map(x=>+x.textContent.replace(/\\D/g,'')||0)")
    say(ok and cols==e['years']['2023'], f'{tz}: the columns on the page of 2023', cols)
    for y in (2022,2025): await pg.evaluate("y=>{location.hash='#/year/'+y}", y); await until(pg, f"document.querySelector('.mast-title')?.textContent.trim()==='{y}' && document.querySelectorAll('.vbars')[0]?.querySelectorAll('.vbar').length===12", 15000)
    await ctx.close()
async def c1(p, br): await numbers_case(p, br, 'Europe/Lisbon')
async def c2(p, br): await numbers_case(p, br, 'America/Sao_Paulo')
async def c3(p, br): await numbers_case(p, br, 'Pacific/Auckland')

async def c4(p, br):
    get('__story?1&partial=1'); ctx,pg=await signin(br); e=get('__story/expect?tz=Europe/Lisbon'); first=next(iter(e['months']))
    e,g=await numbers(pg, 'Europe/Lisbon', 'only the newest plays', skip=(first,))
    say(not any((x or {}).get('first',{}).get('sure') for x in [*g['albums'].values(),*g['artists'].values()] if x and 'threw' not in x and x.get('first')), 'only the newest plays: no first date is a fact')
    say((await pg.evaluate("[Story.status.partial, Story.status.need, Story.file.partial]"))==[True,'export',True], 'and the app knows it', await pg.evaluate("JSON.stringify(Story.status)")); await ctx.close()
    get('__story?1&stray=1'); ctx,pg=await signin(br); e,g=await numbers(pg, 'Europe/Lisbon', 'three plays in 2012')
    say(await pg.evaluate("t=>Story.stretchOf(t)", at(2012,8,2,9)) is None, 'three stray plays are no recording'); await ctx.close()

NAMES=[  # the library's albums (name, artist), what was listened to, the number of the album it is (None: none, or nobody can say)
    ([('Fado em Mim','Mariza')], [('Fado em Mim',0),('Fado em Mim (Ao Vivo)',None),('Fado em Mim - Ao Vivo',None),('Fado em Mim Ao Vivo',None),('Fado em Mim (Live)',None),('Fado em Mim - Live',None),('Fado em Mim (En Directo)',None),('Fado em Mim (Acústico)',None),('Fado em Mim (Unplugged)',None),('Fado em Mim (Demos)',None),
        ('Fado em Mim (Live at the Coliseu) [Remastered]',None),('Fado em Mim (Re-Recorded)',None),('Fado em Mim (Remixes)',None),('Fado em Mim (Edição Especial)',0),('Fado em Mim (Edição Ao Vivo)',None),('Fado em Mim (Versão Acústica)',None),('Fado',None),('Fado em Mim e em Ti',None),('fado em mim',0)]),
    ([('Discovery','DP')], [('Discovery (Expanded)',0),('Discovery (Expanded Edition)',0),('Discovery (Reissue)',0),('Discovery (Edición Especial)',0),('Discovery (Deluxe Edition)',0),('Discovery [Deluxe]',0),('Discovery - Remastered 2011',0),('Discovery (2011 Remaster)',0),('Discovery (25th Anniversary)',0),('Discovery (Hi-Res)',0),('Discovery (24-bit)',0),('Discovery (Mono)',0),('Discovery (Remasterizado)',0),
        ("Discovery (Collector's Edition)",0),('Discovery (Deluxe) (Remastered)',0),('Discovery Deluxe',None),('Discovery - EP',None),('Discovery II',None),('Discovery Channel (Deluxe)',None)]),
    ([('1989','Taylor Swift'),("1989 (Taylor's Version)",'Taylor Swift')], [('1989',0),("1989 (Taylor's Version)",1),('1989 (Deluxe Edition)',0),("1989 (Taylor's Version) [Deluxe]",1)]),
    ([("Red (Taylor's Version)",'Taylor Swift')], [('Red',None),('Red (Deluxe Edition)',None),("Red (Taylor's Version)",0)]),
    ([("(What's the Story) Morning Glory? (Remastered)",'Oasis')], [("(What's the Story) Morning Glory?",0),("(What's the Story) Morning Glory? (Remastered)",0),("(What's the Story) Morning Glory? (Live)",None)]),
    ([('Live Through This','Q'),('Demon Days','Q'),('Living Proof','Q'),('MTV Unplugged','Q')], [('Live Through This (Deluxe)',0),('Demon Days (Deluxe)',1),('Living Proof (Acoustic Bonus Disc)',None),('MTV Unplugged (Deluxe)',3),('Live Through This (Live)',None)]),
    ([('÷','Ed'),('+','Ed')], [('÷',0),('÷ (Deluxe)',0),('+',1),('=',None)]),
    ([('Horizonte (2011 Remaster)','K'),('Horizonte (Deluxe Edition)','K')], [('Horizonte',None),('Horizonte (2011 Remaster)',0),('Horizonte (Deluxe Edition)',1)]),
    ([('Horizonte','K'),('Horizonte (Deluxe Edition)','K')], [('Horizonte',0),('Horizonte (Deluxe Edition)',1)]),
    ([('Lisboa','K'),('Lisboa (Live)','K')], [('Lisboa',0),('Lisboa (Live)',1),('Lisboa (Deluxe)',0),('Lisboa (Ao Vivo)',None)]),
    ([('OK Computer OKNOTOK 1997 2017','R'),('Blue Train','R')], [('OK Computer',None),('Blue',None)]),
    ([('Abbey Road (Remastered)','The Beatles')], [('Abbey Road',0),('Abbey Road (Super Deluxe Edition)',0),('Abbey Road (Live)',None)]),
]
WHO=[  # album artist, artist of the listen, is it the same album?
    ('Rosa Teles','Rosa Teles feat. Ana',1),('Rosa Teles','Ana',0),('Rosa Teles','Ana & Rosa Teles',1),('Rosa Teles & Ana','Ana',1),('Rosa Teles • Ana','Rosa Teles',1),('Rosa Teles & Ana','Rui & Ana',0),('Various Artists','Ana',1),('Various','Rui',1),('The Beatles','Beatles',1),('Rosa Teles','Rosa',0),
]
async def c5(p, br):
    get('__story?1'); ctx,pg=await signin(br)
    # Is the norm() that my numbers use the app's?
    e=get('__story/expect'); names=await pg.evaluate("[...new Set([...Story.file.artists,...Story.file.albums,...Story.file.songs.map(s=>s[1])])]"); mine=[[norm(x),each_artist(x)] for x in names]
    theirs=await pg.evaluate("l=>l.map(x=>[norm(x),eachArtist(x)])", names); say(mine==theirs, f'the same names mean the same here and in the app ({len(names)})', [(n,a,b) for n,a,b in zip(names,mine,theirs) if a!=b][:3] or '')
    ask="""([lib,asks])=>{ const d=Catalog.data; Catalog.data={...d,albums:Object.fromEntries(lib.map(([n,a],i)=>['x'+i,[n,a,'x','FLAC',16,16,44100,44100,1,1,1,1,1,0,0,'2024-03',0,[]]]))};
      try{ return asks.map(([n,a])=>{ const r=Story.releaseOf(n,a); return r==null?null:+String(r.id??r).slice(1) }) } finally{ Catalog.data=d } }"""
    for lib,asks in NAMES:
        got=await pg.evaluate(ask, [lib,[[n,lib[0][1]] for n,_ in asks]]); bad=[f'"{n}" -> {lib[g][0] if g is not None else None}, want {lib[w][0] if w is not None else None}' for (n,w),g in zip(asks,got) if g!=w]
        say(not bad, f"which release is \"{lib[0][0]}\"{' / '+lib[1][0] if len(lib)>1 else ''} ({len(asks)} names)", '; '.join(bad))
    bad=[]
    for own,heard,yes in WHO:
        g=await pg.evaluate(ask, [[['Casa',own]],[['Casa',heard]]])
        if (g[0]==0)!=bool(yes): bad.append(f'"{heard}" on an album by "{own}" -> {g[0]==0}')
    say(not bad, f'whose album it is ({len(WHO)} credits)', '; '.join(bad))
    # Doubles: against the last play that counted, not the last one told.
    x=await pg.evaluate("""()=>{ const f=Story.file, i=f.songs.findIndex(s=>s[1]==='Maré Song 8'), out=[]; for(let k=0;k<f.at_.length;k++) if(f.song_[k]===i) out.push(f.at_[k]); return out }""")
    say([t-at(2025,5,6,21) for t in x if at(2025,5,6)<t<at(2025,5,7)]==[0,50], 'of four within a minute, the first and the last count', [t-at(2025,5,6,21) for t in x if at(2025,5,6)<t<at(2025,5,7)])
    s=await pg.evaluate("l=>l.map(t=>Story.stretchOf(t))", [at(2020,1,1),at(2021,7,20),at(2024,1,1)]); want=[{'from':a,'to':b} for a,b in e['stretches']]
    say([s[0],s[2]]==want and s[1] is None, 'two recorded stretches, and nothing in the hole', s)
    say(await pg.evaluate("[Story.firstMonth, Story.lastMonth].map(String)")==['2019/3', next(reversed(e['months']))], 'the first and the last month', await pg.evaluate("[Story.firstMonth, Story.lastMonth]"))
    a=await pg.evaluate("(async()=>{ const r=await S.album('al0'); return Array.from(Story.file.at_).every((t,i,l)=>!i||t>=l[i-1]) })()"); say(a, 'oldest first')
    await ctx.close()

# ---- the way over the server
async def follow(pg, js, seconds=20):
    """Asks the server like an open page does, until this is true."""
    async def once(): await pg.evaluate("Story.sync(true).then(()=>0)"); return await pg.evaluate(js)
    return await wait(once, seconds, .25)
EMPTY=[]
async def c6(p, br):
    get('__story?1&real=1&fast=10'); await asyncio.sleep(.5); ctx,pg=await signin(br, wait_file=False); await follow(pg, "Story.status.service!==null")
    say(await pg.evaluate("[Story.status.service,Story.status.state,Story.ready()]")==[True,'off',False], 'the program is there, and off', await pg.evaluate("JSON.stringify(Story.status)"))
    await pg.evaluate("Story.start().then(()=>0)"); say(await follow(pg, "Story.status.state==='ok' && Story.ready()"), 'read by pages, and the file is here', await pg.evaluate("JSON.stringify(Story.status)"))
    n=get('__story/info'); say(await pg.evaluate("Story.file.count")==n['plays'], 'every play', n['plays']); say(await pg.evaluate("Story.status.owner")==True, 'it is mine')
    await pg.evaluate("Catalog.ensure().then(()=>0)"); await numbers(pg, 'Europe/Lisbon', 'from the real program')
    # An hour later (six seconds here) there are new plays at ListenBrainz.
    rev=await pg.evaluate("Story.file.rev"); t=int(time.time()); [get(f'__story/add?id=al5_{i}'.replace('al5_','so5_')+f'&at={t-60*i}') for i in (1,2,3)]
    say(await follow(pg, f"Story.file.rev!=='{rev}'", 15), 'the hourly round brings new plays'); say(await pg.evaluate("Story.file.count")==n['plays']+3, 'three more', await pg.evaluate("Story.file.count"))
    k=len(stories(pg)); await pg.evaluate("Story.sync(true).then(()=>0)"); await pg.evaluate("Story.sync(true).then(()=>0)"); say('/story/plays' not in stories(pg)[k:], 'the file is only fetched when it is another one', stories(pg)[k:])
    await pg.reload(); say(await until(pg, "Story.ready()"), 'and opened from this device at the next start'); await pg.wait_for_timeout(500); say('/story/plays' not in stories(pg)[len(stories(pg))-2:], 'without fetching it again')
    r=get('__story/info')['real']; files=lambda: sorted(os.listdir(r['root']+'/var/lib/mare/story'))
    say('plays.json.gz' in files(), 'on the server', files()); await pg.evaluate("Story.stop().then(()=>0)")
    say(files()==[] and await pg.evaluate("[Story.status.state,Story.ready(),!!localStorage['mare.story']]")==['off',False,False] and await pg.evaluate("S.copies()")==EMPTY, 'stopped: nothing left on the server or here', [files(), await pg.evaluate("S.copies()"), await pg.evaluate("S.keys(/story/)")])
    await ctx.close()

async def exports(): return get('__story/info')
async def c7(p, br):
    async def begin(opt='', keep=None):
        get('__story?1&real=1&n=12000&ready=3&fast=10'); [get('__story/export?'+x) for x in opt.split(',') if x]; await asyncio.sleep(.4)
        ctx,pg=await signin(br, clock=True, wait_file=False, keep=keep); await follow(pg, "Story.status.service===true"); await pg.evaluate("Story.start().then(()=>0)"); return ctx,pg
    posts=lambda pg: [u for t,m,u in pg.asked if m=='POST' and urlparse(u).path=='/lb/1/export/']
    async def through(pg, seconds=25):
        async def step(): await pg.clock.fast_forward(31000); await pg.evaluate("Story.sync(true).then(()=>0)"); return await pg.evaluate("Story.status.state==='ok' && Story.ready()")
        return await wait(step, seconds, .5)
    ctx,pg=await begin(); st=await follow(pg, "Story.status.step==='asking'", 8); say(st and len(posts(pg))==1, 'more than 10,000 plays: a copy is asked for, once', [await pg.evaluate("JSON.stringify(Story.status)"), len(posts(pg))])
    x=await pg.evaluate("localStorage['mare.story.export']"); say(x and json.loads(x).get('id')==41 and TOKEN not in x, 'and remembered by its number', x)
    looks=lambda: len([u for t,m,u in pg.asked if urlparse(u).path=='/lb/1/export/41']); k=looks(); await pg.clock.fast_forward(20000); await pg.wait_for_timeout(200); k2=looks(); await pg.clock.fast_forward(11000); await pg.wait_for_timeout(300)
    say((k,k2,looks())==(0,0,1), 'first looked at after 30 seconds', (k,k2,looks())); await pg.clock.fast_forward(100000); await pg.wait_for_timeout(200); a=looks(); await pg.clock.fast_forward(25000); await pg.wait_for_timeout(300); say((a,looks())==(1,2) or looks()==a and a==1, 'then every two minutes', (a,looks()))
    await pg.reload(); await until(pg, "document.querySelector('.shelf .card')"); await pg.clock.fast_forward(8000); say(await through(pg), 'Maré closed and opened again: it carries on, and the history is here', await pg.evaluate("JSON.stringify(Story.status)"))
    i=get('__story/info'); say(len(posts(pg))==1 and i['deleted']==[41] and i['exports']==[], 'one copy in all, and deleted at ListenBrainz', [len(posts(pg)),i['deleted']])
    say(await pg.evaluate("[Story.file.count,Story.file.partial]")==[i['plays'],False], 'every play', await pg.evaluate("[Story.file.count,Story.file.partial]")); say(not await pg.evaluate("localStorage['mare.story.export']||''") and await pg.evaluate("Story.status.step")=='', 'the number is forgotten')
    where=[u for u,h,b in pg.sent if TOKEN in u or TOKEN in (b or '')]; say([urlparse(u).path for u in where]==['/story/start'], 'the token goes to the own server once, with the copy that is ready', where)
    say(all(urlparse(u).path.startswith('/lb/') for u,h,b in pg.sent if TOKEN in ' '.join(h.values())), 'and otherwise only to ListenBrainz')
    journal=open(i['real']['log']).read(); found=[f for f in os.walk(i['real']['root']) for n in f[2] if TOKEN.encode() in open(f[0]+'/'+n,'rb').read()]; say(TOKEN not in journal and not found, 'it is in no file of the server', found); await ctx.close()
    # Which copies on ListenBrainz's list are good enough: whole and younger than a day; and one on its way is followed.
    for opt,text,want in (('fresh','a copy from ten minutes ago is taken',0),('old','one from 30 hours ago is not',1),('period','nor one of a few months',1),('hold','one that is on its way is followed',0)):
        ctx,pg=await begin(opt); await follow(pg, "Story.status.step!==''||Story.status.state!=='waiting'", 8); await pg.wait_for_timeout(300)
        if opt=='hold': say(await pg.evaluate("Story.status.step")=='asking', 'one on its way: waiting for it', await pg.evaluate("JSON.stringify(Story.status)")); get('__story/export?completed')
        ok=await through(pg); say(ok and len(posts(pg))==want, text, [ok,len(posts(pg)),await pg.evaluate("JSON.stringify(Story.status)")]); await ctx.close()
    ctx,pg=await begin(); await follow(pg, "Story.status.step==='asking'", 8); get('__story/export?failed'); await pg.clock.fast_forward(31000); await pg.wait_for_timeout(500)
    a=await pg.evaluate("JSON.stringify(Story.status)"); [await pg.clock.fast_forward(130000) for _ in range(3)]; await pg.reload(); await until(pg, "document.querySelector('.shelf .card')"); await pg.clock.fast_forward(8000); await pg.wait_for_timeout(500); await pg.clock.fast_forward(130000); await pg.wait_for_timeout(300)
    b=await pg.evaluate("JSON.stringify(Story.status)"); say(len(posts(pg))==1, 'one that failed isn\'t asked for again by itself', len(posts(pg))); say(json.loads(a)['step']=='' and json.loads(a)['note']!='', 'and it is said', [a,b])
    await pg.evaluate("Story.again().then(()=>0)"); await pg.wait_for_timeout(400); say(len(posts(pg))==2, 'only when the listener tries again', len(posts(pg))); say(await through(pg), 'and then it works'); await ctx.close()

async def notices(pg):
    """What must not appear: the sign-in page, the offline line, a sheet."""
    return await pg.evaluate("({login:!document.querySelector('#login').hidden, offline:Offline.offline, bar:[...document.querySelectorAll('.offline-bar,.offline-note,#offline-bar')].some(e=>e.offsetHeight>0), sheet:!!document.querySelector('.sheet-wrap')})")
QUIET={'login':False,'offline':False,'bar':False,'sheet':False}
async def c8(p, br):
    get('__story?1&real=1&fast=10'); await asyncio.sleep(.5); ctx,pg=await signin(br, wait_file=False); await follow(pg, "Story.status.service===true"); await pg.evaluate("Story.start().then(()=>0)"); await follow(pg, "Story.ready()"); n=await pg.evaluate("Story.file.count")
    # Another Navidrome user on another device: told that it is somebody else's, and gets nothing.
    c2,p2=await signin(br, wait_file=False, user='eva', password='other'); await follow(p2, "Story.status.service!==null", 5); s=json.loads(await p2.evaluate("JSON.stringify(Story.status)"))
    say(s['owner'] is False and not await p2.evaluate("Story.ready()") and '/story/plays' not in stories(p2) and await p2.evaluate("S.copies()")==EMPTY, 'another user gets nothing', s); say(await notices(p2)==QUIET, 'and sees no notice', await notices(p2))
    say(await p2.evaluate("S.album('al0')") is None, 'an album page tells nothing there'); await c2.close()
    # Another name at ListenBrainz.
    await pg.evaluate("localStorage['mare.lb']=JSON.stringify({user:'nobody-there',token:'%s'})"%TOKEN); await pg.evaluate("Story.start().then(()=>0,()=>0)"); await asyncio.sleep(1.5); await follow(pg, "Story.status.state==='ok'"); s=json.loads(await pg.evaluate("JSON.stringify(Story.status)"))
    say(s['user']=='modren12' and s['state']=='ok' and s['note']!='', 'a name ListenBrainz doesn\'t know: the history stays, with a note', s)
    await pg.evaluate("localStorage['mare.lb']=JSON.stringify({user:'modren13',token:'%s'})"%TOKEN); await pg.evaluate("Story.start().then(()=>0)"); ok=await follow(pg, "Story.status.state==='ok'&&Story.status.user==='modren13'&&Story.file?.user==='modren13'")
    m=await pg.evaluate("Story.file?.count"); say(ok and 0<m<n, 'a name it knows: the other history takes its place', [n,m]); say(len(await pg.evaluate("S.copies()"))==1, 'one copy on this device', await pg.evaluate("S.copies()"))
    # The program is gone for a while; Navidrome refuses the sign-in for a while.
    get('__story/kill'); await pg.evaluate("Story.sync(true).then(()=>0,()=>0)"); say(await pg.evaluate("Story.ready()") and await notices(pg)==QUIET, 'the program is gone: the copy stays in use, nothing is said', await notices(pg))
    await pg.reload(); say(await until(pg, "Story.ready()"), 'also after a new start'); get('__story/again'); say(await follow(pg, "Story.status.service===true&&Story.status.state==='ok'"), 'and it is back')
    get('__lock?1'); get('__story/kill'); get('__story/again'); await asyncio.sleep(.6); await pg.evaluate("Story.sync(true).then(()=>0,()=>0)"); s=await pg.evaluate("JSON.stringify(Story.status)"); c=[l for l in get('__log') if l.startswith('STORY')][-1]
    q=await notices(pg); say(c.endswith('401') and q['login'] is False and q['sheet'] is False and await pg.evaluate("Story.ready()"), 'refused: later, no sign-in page because of it', [c,q,s]); get('__lock?0'); await asyncio.sleep(3); say(await follow(pg, "Story.status.service===true&&Story.status.state==='ok'"), 'and then it goes on')
    # The server answers with its own page (an older Caddyfile), then the program answers again.
    get('__story/kill'); await pg.route('**/story/*', lambda r: r.fulfill(status=200, content_type='text/html', body='<!DOCTYPE html><title>Maré</title>')); await pg.evaluate("Story.sync(true).then(()=>0,()=>0)"); say(await pg.evaluate("Story.ready()") and await notices(pg)==QUIET, 'a web page instead of an answer changes nothing', await pg.evaluate("JSON.stringify(Story.status)")); await pg.unroute('**/story/*')
    # Off on the server: every device drops its copy.
    get('__story/again'); await follow(pg, "Story.status.service===true"); await pg.evaluate("fetch('/story/stop',{method:'POST',headers:{Authorization:`Subsonic u=${API.user}&t=${API.token}&s=${API.salt}`}}).then(r=>r.json()).then(x=>x.state)")
    await pg.evaluate("Story.sync(true).then(()=>0)"); say(not await pg.evaluate("Story.ready()") and await pg.evaluate("S.copies()")==EMPTY, 'switched off from another device: the copy here goes', await pg.evaluate("[Story.status.state, S.keys(/story/)]")); await ctx.close()

async def pages(pg, since=None):
    """The pages that would show a history, one after the other; what they show of it."""
    out={}
    for h,sel in (('#/album/al0','.track'),('#/artist/ar1','.card'),('#/settings','#main h1'),('#/year/2024','.vbars'),('#/recent','#rp-body .track, #rp-body .rp-row, #rp-body a, #rp-body button')):
        await pg.evaluate("h=>{location.hash=h}", h); await until(pg, f"document.querySelector('#main {sel}')" if not sel.startswith('#') else f"document.querySelector('{sel}')", 12000); await pg.wait_for_timeout(350)
        out[h]=await pg.evaluate("document.querySelector('#main').innerText")
        out[h+' story']=await pg.evaluate("document.querySelectorAll('#main .story, #main [data-story]').length"); out[h+' links']=await pg.evaluate("[...document.querySelectorAll('#main a')].filter(a=>/^#\\/year\\/\\d+\\/\\d+/.test(a.getAttribute('href')||'')).length")
    return out
async def c9(p, br):
    for none,text in ((1,'404'),(502,'502, nobody there'),('html','the app\'s own page')):
        get(f'__story?1&none={none}'); ctx,pg=await signin(br, clock=True, wait_file=False); await pg.clock.fast_forward(6000); await pg.wait_for_timeout(600); a=stories(pg)
        say(len(a)==1 and await pg.evaluate("Story.status.service") is False, f'{text}: one look after the start, then it is known', a); g=await pages(pg)
        say(not any(v for k,v in g.items() if k.endswith((' story',' links'))), f'{text}: no page shows anything of it', {k:v for k,v in g.items() if k.endswith((' story',' links')) and v})
        say('last played' in g['#/album/al0'] and 'songs played' in g['#/album/al0'], f'{text}: the album page as in 1.11.0', re.sub(r'\s+',' ',g['#/album/al0'])[:200]); say(await notices(pg)==QUIET, f'{text}: no notice, no sign-in page', await notices(pg))
        await pg.reload(); await until(pg, "document.querySelector('.shelf .card')"); await pg.clock.fast_forward(6000); await pg.wait_for_timeout(500); await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(300); b=stories(pg); say(len(b)<=len(a), f'{text}: opened again within six hours, not a request more', b)
        await pg.clock.fast_forward(6*3600*1000+60000); await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(500); b2=stories(pg); say(len(b2)==len(b)+1, f'{text}: after six hours one more when Maré comes back on screen', b2[len(b):])
        say(not [u for t,m,u in pg.asked if 'export' in u or 'listen-count' in u], f'{text}: ListenBrainz isn\'t asked for anything new'); await ctx.close()
    get('__story?0'); ctx,pg=await signin(br, clock=True, wait_file=False); await pg.clock.fast_forward(6000); await pg.wait_for_timeout(500); g=await pages(pg); say(not any(v for k,v in g.items() if k.endswith((' story',' links'))) and await notices(pg)==QUIET, 'the mock without a history: the same'); await ctx.close()

async def c10(p, br):
    old={f'mare.hist.{y}':json.dumps({'v':v,'t':int(time.time()*1000)-3600000,'year':y,'current':y==2026,'plays':777,'durN':0,'durMs':0,'artists':{'Wrong Artist':700},'albums':{'Wrong Artist\u0001Wrong Album':700},'songs':{'Wrong Artist\u0001Wrong Song':700},'months':[777]+[0]*11,'days':[0]*7,'albumN':1,'busiestDay':[f'{y}-01-01',777]}) for y,v in ((2021,1),(2022,1),(2023,1),(2024,2),(2025,2),(2026,2))}
    old['mare.hist.day.2025-12-25']=json.dumps({'t':int(time.time()*1000)-1000,'v':[{'a':'Wrong Artist','t':'Wrong Song','r':'Wrong Album'}]*9})
    old['mare.moments']=json.dumps({'v':1,'t':int(time.time()*1000)-3600000,'slots':{f'{w}.{q}':{'plays':99,'artists':{'Wrong Artist':99},'albums':{'Wrong Artist\u0001Wrong Album':99},'songs':{'Wrong Artist\u0001Wrong Song':99}} for w in ('wd','we') for q in ('morning','afternoon','evening','night')}})
    get('__story?1'); ctx,pg=await signin(br, keep=old); await numbers(pg, 'Europe/Lisbon', 'over an older version\'s leftovers')
    left=await pg.evaluate("S.keys(/^mare\\.hist\\./).filter(k=>/Wrong/.test(localStorage[k]))"); say(left==[], 'the old summaries are gone', left)
    g=await pages(pg); say(not any('Wrong' in v for v in g.values() if isinstance(v,str)), 'nothing of them on a page', [k for k,v in g.items() if isinstance(v,str) and 'Wrong' in v])
    m=await pg.evaluate("Moments.load().then(m=>JSON.stringify(m))"); say('Wrong' not in m, 'Moments are worked out from the file', m[:160]); n=len(pg.asked); d=await pg.evaluate("Listens.day(new Date(2024,6,7)).then(l=>l.map(x=>[x.a,x.t,x.r]))"); e=[x for x in get('__story/expect?tz=Europe/Lisbon')['months']['2024/7']['songs']]
    say(len([x for x in d if x[2]=='Saudade (Remastered 2021)'])==8, 'a day of the past, from the file', d[:2]); say(not [u for t,m2,u in pg.asked[n:] if '/lb/' in u], 'without asking ListenBrainz')
    wd=await moments_want(pg); say(wd=='', 'Moments count the last 120 days as they are in the file', wd); await ctx.close()
    # Without the service they serve as before.
    get('__story?1&none=1'); ctx,pg=await signin(br, keep={k:v for k,v in old.items() if '.day.' not in k}, wait_file=False); n=len(pg.asked); s=await pg.evaluate("Listens.year(2024).then(s=>[s.plays,s.months[0]])"); say(s==[777,777] and not [u for t,m,u in pg.asked[n:] if '/listens' in u], 'without the service a finished year of 1.11 still serves', s); await ctx.close()
async def moments_want(pg):
    """Moments' plays per part of the week, against a plain count over the mock's plays."""
    r=await pg.evaluate("""(async()=>{ const m=await Moments.load(), now=Date.now()/1000, want={}; const f=Story.file; for(let i=0;i<f.at_.length;i++) if(f.at_[i]>=now-120*86400){ const k=Moments.slotFor(new Date(f.at_[i]*1000)); want[k]=(want[k]||0)+1 } const got=Object.fromEntries(Object.entries(m.slots).map(([k,s])=>[k,s.plays])); return [want,got] })()"""); return '' if r[0]==r[1] else str(r)

async def c11(p, br):
    get('__story?1'); ctx,pg=await signin(br, tz='Europe/Lisbon'); a=await pg.evaluate("S.album('al5')"); m=await pg.evaluate("(()=>{ const d=new Date(); return Story.month(d.getFullYear(),d.getMonth()+1).total })()"); t=int(time.time())
    # Played to its end on this device: Navidrome has been told, ListenBrainz's page is an hour away.
    await pg.evaluate("(async()=>{ const r=await API.call('getAlbum',{id:'al5'}); register(r.album.song); Player.scrobble('so5_2', true) })()"); await pg.wait_for_timeout(500); await pg.evaluate("API.bust?.()")
    b=await pg.evaluate("S.album('al5')"); say(b['total']==a['total']+1 and b['plays']['so5_2']==a['plays'].get('so5_2',0)+1 and abs(b['last']-t)<5, 'a play just made shows at once', [a['total'],b['total'],b['last']-t]); m2=await pg.evaluate("(()=>{ const d=new Date(); return Story.month(d.getFullYear(),d.getMonth()+1).total })()"); say(m2==m+1, 'also in this month', [m,m2])
    y=await pg.evaluate("Listens.year(new Date().getFullYear()).then(s=>s.months[new Date().getMonth()])"); say(y==m2, 'and in Your Year', [y,m2]); r=await pg.evaluate("Recent.listens().then(l=>l.slice(0,2).map(x=>x.title))"); say(r[0]=='Old Song 2', 'and in Recently Played', r)
    await pg.reload(); await until(pg, "Story.ready()"); await pg.evaluate("Catalog.ensure().then(()=>0)"); b=await pg.evaluate("S.album('al5')"); say(b['total']==a['total']+1, 'and after a new start'); say(len(await pg.evaluate("JSON.parse(localStorage['mare.story.new']||'[]')"))==1, 'it is on the short list', await pg.evaluate("localStorage['mare.story.new']"))
    get('__story/read'); await ready(pg); await pg.wait_for_timeout(300); await until(pg, f"Story.file.newest>={t-2}"); b=await pg.evaluate("S.album('al5')"); say(b['total']==a['total']+1, 'once the server has it, it counts once', [a['total'],b['total']]); say(await pg.evaluate("JSON.parse(localStorage['mare.story.new']||'[]').length")==0, 'and the short list is empty again', await pg.evaluate("localStorage['mare.story.new']||''"))
    # A play made while Navidrome was away is kept and counts too.
    n=b['total']; get('__gate?502'); await pg.evaluate("Player.scrobble('so5_3', true)"); await pg.wait_for_timeout(600); kept=await pg.evaluate("(store.get('scrobbleQueue')||[]).length"); get('__gate?0'); b=await pg.evaluate("API.call('getAlbum',{id:'al5'}).then(r=>S.plain(Story.album(r.album,r.album.song)))"); say(kept==1 and b['total']==n+1, 'one that waits for Navidrome counts too', [kept,n,b['total']])
    await pg.evaluate("Offline.setOffline?.(false); Player.flushScrobbles().then(()=>0)"); await pg.wait_for_timeout(300); b=await pg.evaluate("S.album('al5')"); say(b['total']==n+1, 'and once when it has been sent', [n,b['total']])
    # The next person on this device.
    say(len(await pg.evaluate("S.copies()"))==1, 'one copy, under this user\'s name', await pg.evaluate("S.copies()")); await pg.evaluate("UI.logout()"); await pg.wait_for_selector('#login-form input[name=user]:visible'); await pg.wait_for_timeout(700)
    left=await pg.evaluate("[S.keys(/^mare\\.(story(?!Asked)|hist|moments)/), Story.ready()]"); say(await pg.evaluate("S.copies()")==EMPTY and left==[[],False], 'signed out: nothing of it stays', [await pg.evaluate("S.copies()"), left])
    await login(pg, 'eva', 'other'); await pg.evaluate("Story.sync(true).then(()=>0,()=>0)"); say(not await pg.evaluate("Story.ready()") and await pg.evaluate("S.album('al0')") is None and await pg.evaluate("S.copies()")==EMPTY, 'the next user sees nothing of it', await pg.evaluate("JSON.stringify(Story.status)")); await ctx.close()
    # Another user signs in without signing out first (a refused sign-in): the copy belongs to the first one.
    get('__story?1'); ctx,pg=await signin(br); await pg.evaluate("s=>{ localStorage['mare.session']=s }", json.dumps({'base':'','user':'eva','token':hashlib.md5(b'otherpepper').hexdigest(),'salt':'pepper'}))
    await pg.reload(); await pg.wait_for_timeout(2500); say(not await pg.evaluate("Story.ready()"), 'a copy isn\'t opened for another user', await pg.evaluate("S.copies()")); await ctx.close()
    # ListenBrainz disconnected on this device: its copy goes (the server's stays when the listener says so).
    get('__story?1'); ctx,pg=await signin(br); await pg.evaluate("actions['lb-disconnect']()"); await pg.wait_for_timeout(500); b=await pg.evaluate("[...document.querySelectorAll('.sheet-wrap button')].map(b=>b.textContent.trim())"); print('            (asks:',b,')')
    if b: await pg.evaluate("document.querySelector('.sheet-wrap button').click()")
    say(await until(pg, "!Story.ready()", 3000) and await until(pg, "S.copies().then(c=>!c.length)", 3000), 'ListenBrainz disconnected: the copy here goes', await pg.evaluate("S.copies()")); await ctx.close()
    await offline(p, br)
async def offline(p, br):
    get('__story?1'); ctx,pg=await signin(br, sw=True); await until(pg, "navigator.serviceWorker.controller", 6000); e=get('__story/expect?tz=Europe/Lisbon'); await pages(pg); r=await pg.evaluate("caches.keys()"); a=await pg.evaluate("S.album('al0')")
    await pg.evaluate("navigator.serviceWorker.getRegistration().then(r=>r.update()).catch(()=>0)"); say('mare-story' in await pg.evaluate("caches.keys()"), 'the service worker leaves the copy alone', r)
    await ctx.set_offline(True)
    try: await pg.reload(); up=await until(pg, "window.Story&&Story.ready()", 8000)
    except Exception as x: up=False; print('            ',str(x)[:200])
    if up:
        b=await pg.evaluate("S.album('al0')") if await pg.evaluate("Catalog.data!==null||!!Catalog.load()") else None; say(b and b['total']==a['total'] and b['first']==a['first'], 'without a network: the same story', [a and a['total'], b and b['total']])
        n=len(pg.asked); y=await pg.evaluate("Listens.year(2023).then(s=>s.months)"); d=await pg.evaluate("Listens.day(new Date(2024,6,7)).then(l=>l.length)"); x=await pg.evaluate("Recent.listens().then(l=>l.length)"); z=await pg.evaluate("Moments.load().then(m=>Object.keys(m.slots).length)")
        say(y==e['years']['2023'] and d>0 and x>0 and z>0, 'Your Year, On This Day, Recently Played and Moments work', [y,d,x,z]); say(not [u for t,m,u in pg.asked if t>time.time()-3 and '/story/' in u and '8000' in u], 'the server isn\'t asked')
    else: say(False, 'without a network Maré opens with the history')
    await ctx.set_offline(False); await ctx.close()

async def c12(p, br):
    # Full: 5 million characters are taken before the history comes.
    get('__story?1'); fill="(()=>{ const x='x'.repeat(100000); let i=0; try{ for(;;i++) localStorage.setItem('other.'+i,x) }catch{} try{ for(let k=0;;k++) localStorage.setItem('more.'+k,'y'.repeat(500)) }catch{} })()"
    ctx,pg=await signin(br, wait_file=False); await pg.evaluate("Catalog.ensure().then(()=>0)"); await pg.evaluate("S.keys(/story/).forEach(k=>k==='mare.storyAsked'||localStorage.removeItem(k))"); await pg.evaluate(fill); ok=await ready(pg); say(ok, 'the browser\'s storage is full: the history is here all the same')
    a=await pg.evaluate("S.album('al0')"); say(bool(a) and a['total']>100, 'and tells its stories', a and a['total']); await pg.evaluate("Player.scrobble('so5_2', true)"); await pg.wait_for_timeout(300); say(await pg.evaluate("Story.ready()"), 'a play then breaks nothing')
    await pg.reload(); up=await until(pg, "Story.ready()", 9000); say(up, 'also after a new start', await pg.evaluate("S.keys(/^mare/)")); await ctx.close()
    # Nothing personal where it doesn't belong.
    get('__story?1'); ctx,pg=await signin(br); await pages(pg); await pg.evaluate("Player.scrobble('so5_2', true)"); await pg.evaluate("Story.sync(true).then(()=>0)"); s=json.loads(await pg.evaluate("localStorage['mare.session']")); secrets=[v for k,v in s.items() if isinstance(v,str) and len(v)>=6 and not v.startswith('http')]
    own=[x for x in pg.sent if '/story/' in x[0]]; say(own and not [u for u,h,b in own if urlparse(u).query], 'no question to the server\'s program has anything in its address', [u for u,h,b in own][:3])
    say(all(h.get('authorization','').startswith('Subsonic u=demo&t=') for u,h,b in own), 'the sign-in is in the header'); bad=[u for u,h,b in pg.sent if (TOKEN in u or any(x in u for x in secrets)) and '/rest/' not in u]; say(not bad, 'no token and no sign-in in any other address', bad[:3])
    pagesurl=await pg.evaluate("location.href"); say(TOKEN not in pagesurl and not any(x in pagesurl for x in secrets), 'nor in the page\'s own', pagesurl)
    log=await pg.evaluate("localStorage['mare.playlog']||''"); said=' '.join(pg.said)+log; say(not any(x in said for x in secrets+[TOKEN,'modren12']), 'no log line has a name or a sign-in', said[:200])
    d=await pg.evaluate("S.dump()"); mine={k:v for k,v in d.items() if k.startswith('mare.story')}; say(set(mine)<={'mare.story','mare.story.new','mare.story.export','mare.storyAsked'}, 'the storage has only what was agreed', sorted(mine)); say(set(json.loads(mine.get('mare.story','{}')))<={'rev','at','user','nav','got'}, 'about the copy: which, of when and whose', mine.get('mare.story'))
    say(not [k for k,v in d.items() if TOKEN in v and k!='mare.lb'] and not [k for k,v in d.items() if any(x in v for x in secrets) and k!='mare.session'], 'tokens and sign-ins only in their own place', [k for k,v in d.items() if TOKEN in v or any(x in v for x in secrets)])
    c=await pg.evaluate("S.copies()"); say(c and c[0][0]=='/story-file/demo', 'the copy is kept under the user it belongs to', c); t=await pg.evaluate("caches.open('mare-story').then(c=>c.keys().then(k=>c.match(k[0]))).then(async r=>[...r.headers].flat().join(' ')+(await r.text()))"); say(TOKEN not in t and not any(x in t for x in secrets), 'without a sign-in in it')
    say(not [x for x in get('__log') if any(y in x for y in secrets+[TOKEN])], 'nor in the server\'s list of calls'); await ctx.close()

async def main():
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required'])
        for n in ONLY:
            print(f'--- {n} ({NAME})', flush=True); t=time.time()
            try: await globals()['c'+n](p, br)
            except Exception as e: import traceback; traceback.print_exc(limit=-3, file=sys.stdout); say(False, f'case {n} ran to its end', repr(e)[:300])
            print(f'            ({time.time()-t:.0f} s)', flush=True)
        await br.close()
    get('__story?0'); [get(x) for x in ('__gate?0','__lock?0')]
    if problems: print(f'\n{len(problems)} PROBLEMS'); sys.exit(1)
    print('\nAll good')
asyncio.run(main())
