# 1.11.0, names that open something. The library is test/mock_names.py (who is credited where is written at its top).
# Each case prints ok / PROBLEM; the suite ends with an error when there is a problem.
#  1  the catalog (v 3): label and year of every album, people / labels / genres that lead somewhere, an older one stays in use
#  2  the catalog of a big library (3,000 albums, 40,000 songs) fits
#  3  credits on an album page: fixed order, links only where there is something to see, "and 6 more", All credits
#  4  the page of somebody who is only credited
#  5  "Also Credited On" on an artist's page; nothing on screen moves when it arrives; names the search has trouble with
#  6  label and year pages
#  7  phone: tap lines, the line under the title, no sideways scrolling, nothing moves
#  8  genre and decade pages show every album
#  9  Your Year: an album with guests counts all its plays
# 10  the older-style copy (iPhone 6)
# 11  what the last reviewers found: "A • B", ListenBrainz away, pages opened twice, Back with the keyboard, a turned iPad
import asyncio, sys, os, json, time, re
from urllib.request import urlopen
from urllib.parse import quote, unquote, urlparse, parse_qs
from playwright.async_api import async_playwright
from browser import launch, phone, tap, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:%s/'%os.environ.get('MARE_MOCK_PORT','8765'))
get=lambda path: json.loads(urlopen(B+path).read())
ONLY=[x for x in os.environ.get('CASES','1,2,3,4,5,6,7,8,9,10,11').split(',') if x]
problems=[]
def say(ok, text, extra=''):
    print(('ok      ' if ok else 'PROBLEM ')+text+(f'  [{str(extra)[:400]}]' if extra!='' else ''))
    if not ok: problems.append(text)
desk=dict(viewport={'width':1280,'height':800})

# What a page shows, whatever its markup: only text that is really on the page counts.
HELP=r"""window.T={
  vis(el){ if(!el) return ''; const w=document.createTreeWalker(el,4); let s='',n; while((n=w.nextNode())){ if(!n.data.trim()){ s+=' '; continue } const r=document.createRange(); r.selectNodeContents(n);
    if([...r.getClientRects()].some(x=>x.width&&x.height)&&getComputedStyle(n.parentElement).visibility!=='hidden') s+=n.data+' ' } return s.replace(/\s+/g,' ').replace(/ ([,.])/g,'$1').replace(/\/ (?=\S)/g,'/').trim() },
  shown(el){ const r=el.getBoundingClientRect(); return r.width>0&&r.height>0&&getComputedStyle(el).visibility!=='hidden' },
  rows(){ return [...document.querySelectorAll('.credits dt')].filter(T.shown).map(d=>{ const v=d.nextElementSibling; return {k:T.vis(d), v:T.vis(v), a:Object.fromEntries([...v.querySelectorAll('a')].filter(T.shown).map(a=>[T.vis(a),a.getAttribute('href')]))} }) },
  btn(re,root=document){ return [...root.querySelectorAll('button,[role=button],a')].filter(b=>T.shown(b)&&new RegExp(re,'i').test(T.vis(b)))[0] },
  sec(t){ const h=[...document.querySelectorAll('#main h2')].find(x=>T.vis(x).toLowerCase()===t.toLowerCase()); return h&&(h.closest('section')||h.parentElement) },
  cards(root){ return [...(root||document).querySelectorAll('.card')].filter(T.shown).map(c=>({id:(c.getAttribute('href')||'').split('/').pop(), t:T.vis(c)})) },
  snap(){ const m=document.querySelector('#main').getBoundingClientRect(), H=Math.min(innerHeight,m.bottom); T.s=[...document.querySelectorAll('#main *')].filter(e=>{ if(e.children.length&&e.tagName!=='A'&&e.tagName!=='BUTTON') return false; const r=e.getBoundingClientRect(); return r.width>0&&r.height>0&&r.bottom>Math.max(0,m.top)&&r.top<H })
      .map(e=>{ const r=e.getBoundingClientRect(); return {e,x:r.left,y:r.top,t:T.vis(e)} }); return T.s.length },
  moved(){ return T.s.filter(({e,x,y,t})=>{ if(e.isConnected){ const r=e.getBoundingClientRect(); return Math.abs(r.top-y)>1||Math.abs(r.left-x)>1 } const n=document.elementFromPoint(x+2,y+2); return !n||!T.vis(n).includes(t) }).map(({e,y,t})=>(t||e.tagName).slice(0,24)+' '+Math.round(y)+' -> '+Math.round(e.getBoundingClientRect().top)).slice(0,6) },
};"""

async def until(pg, js, ms=6000):
    try: await pg.wait_for_function(js, timeout=ms); return True
    except Exception: return False

# Signed in, on the library with names. catalog: read it now, as Maré does a few seconds after opening.
async def signin(br, catalog=True, lb=False, legacy=False, **kw):
    ctx=await br.new_context(service_workers='block', **(kw or desk)); pg=await ctx.new_page(); pg.asked=[]
    pg.on('pageerror', lambda e: 'due to access control checks' in str(e) or print('  page error:', e))
    pg.on('request', lambda r: '/rest/' in r.url and pg.asked.append(r.url))
    await ctx.add_init_script(HELP+("try{localStorage.setItem('mare.forceLegacy','1')}catch(e){}" if legacy else ''))
    await pg.goto(B)
    await pg.evaluate("localStorage.setItem('mare.lbAsked','true')")
    if lb: await pg.evaluate("localStorage.setItem('mare.lb', JSON.stringify({user:'modren12',token:'good'}))")
    await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.shelf .card')
    if catalog: await pg.evaluate("Catalog.ensure().then(()=>0)")
    return ctx, pg
async def shot(pg, path): await pg.wait_for_timeout(450); await pg.screenshot(path=path)   # (a new page slides in)
async def go(pg, hash, sel=None):
    """Opens a page and waits for it; False when what should be on it doesn't come."""
    await pg.evaluate("h=>{ const m=document.querySelector('#main'); if(location.hash===h) UI.render(); else { m.innerHTML=''; location.hash=h } }", hash)
    if sel is None: await pg.wait_for_timeout(300); return True
    return await until(pg, sel if '(' in sel else f"!!document.querySelector({json.dumps(sel)})")
def query(url):
    u=urlparse(url); return u.path.split('/')[-1].replace('.view',''), {k:v[0] for k,v in parse_qs(u.query, keep_blank_values=True).items()}
def calls(pg, name, since=0): return [q for m,q in map(query, pg.asked[since:]) if m==name]
credit_search=lambda q: q.get('query','').strip(' "')!=''
class Hold:
    """Keeps some calls waiting until release()."""
    def __init__(s, test): s.test=test; s.ev=asyncio.Event(); s.n=0
    async def on(s, pg, what='**/rest/search3*'):
        async def h(route):
            if s.test(query(route.request.url)[1]) and not s.ev.is_set(): s.n+=1; await s.ev.wait()
            try: await route.continue_()
            except Exception: pass
        s.pg=pg; s.h=h; s.what=what; await pg.route(what, h); return s
    def release(s): s.ev.set()
ids=lambda cards: [c['id'] for c in cards]
low=lambda x: x.lower()

async def c1(p, br):
    ctx,pg=await signin(br, catalog=False); n0=len(pg.asked)
    before=await pg.evaluate("[Catalog.named(), Catalog.person('p-rosa'), Catalog.genre('Fado'), Catalog.byLabel('Columbia').length, Catalog.byYear(1994).length, Catalog.labelCount('Columbia'), Catalog.yearCount(1994)]")
    say(before==[False,False,False,0,0,0,0], 'before the library has been read nothing leads anywhere', before)
    await pg.evaluate("Catalog.ensure().then(()=>0)"); songs=(await pg.evaluate("Catalog.data.songs"))
    q=[x for x in calls(pg,'search3',n0) if not credit_search(x)]
    say(len(q)==songs//500+1, 'read with as many questions as before: one per 500 songs', f'{len(q)} for {songs} songs')
    say(q[0].get('albumCount')=='500' and int(q[0].get('albumOffset') or 0)==0 and all(x.get('albumCount')=='0' for x in q[1:]), 'the albums come with the first one; asked no longer once fewer than 500 came', [(x.get('albumCount'),x.get('albumOffset')) for x in q])
    d=await pg.evaluate("Catalog.data"); A=d['albums']
    say(d['v']==3 and all(isinstance(d.get(k),list) for k in ('labels','people','genres','rated')) and len(A)==334, 'version 3, with labels, people and genres', [d['v'],len(A)])
    dur=sum(40+t*7 for t in range(1,9))
    say(A['al1'][:16]==['Night Drive','The Northern Lights','al1','FLAC',24,24,96000,96000,2300*dur,dur,2300*125*dur*40,8,8,0,0,'2024-03'], 'the 16 values from before are unchanged', A['al1'])
    lab=lambda i: [d['labels'][n] for n in A[i][17]]
    say([A[i][16] for i in ('n4','n12','n19','al2')]==[1994,1999,0,1983], 'the year is the one the album shows, 0 when it has none', [A[i][16] for i in ('n4','n12','n19','al2')])
    say([lab('n4'),lab('n15'),lab('n19'),lab('n9')]==[['Columbia/Legacy'],['Columbia','Glasswork'],[],[]], 'labels as tagged, "n/a" is none', [lab(i) for i in ('n4','n15','n19','n9')])
    want={'Valentim de Carvalho','Discos do Cais','Columbia/Legacy','Mirante','Edições Únicas','Columbia','Glasswork','100% Discos'}
    say(set(d['labels'])==want and len(d['labels'])==len(want), 'every label once', d['labels'])
    P=set(d['people']); yes={'p-rosa','p-vilar','p-vilarinho','p-ivo','p-nadir','p-lange','p-ryu','p-duarte','p-viz','p-verde','p-bjerg','p-ana','p-maestro','p-pia','p-c1','p-c6','p-v1','p-v5','p-e1','ar1','ar2'}; no={'p-solo','p-aero','p-vid','p-c2','p-v2','p-c7','c1','c3'}
    say(yes<=P and not (no&P), 'people found on two albums or more, and nobody else', {'missing':sorted(yes-P),'too many':sorted(no&P)})
    say('p-ryu' in P and 'p-aero' not in P, 'a name the search can\'t find only when Navidrome lists albums of theirs')
    say({'Fado','Ambient','R&B/Soul','Rock','Folk','Classical','Electronic','Pop'}<=set(d['genres']) and 'Cabaret' not in d['genres'], 'genres of two albums or more', d['genres'])
    r=await pg.evaluate("""({named:Catalog.named(), p:['p-rosa','p-lange','p-solo','p-aero','nobody'].map(x=>Catalog.person(x)), g:['Fado','Cabaret','Nope'].map(x=>Catalog.genre(x)), l:['Discos do Cais','Columbia','Columbia/Legacy','100% Discos','n/a','Nope'].map(x=>Catalog.labelCount(x)), y:[1994,2012,1987,1900].map(x=>Catalog.yearCount(x)),
      by:Catalog.byLabel('Discos do Cais'), y94:Catalog.byYear(1994), y90:Catalog.byYear(1990,1999).map(x=>x.id), none:[Catalog.byLabel('Nope'),Catalog.byYear(1900)]})""")
    say(r['named'] and r['p']==[True,True,False,False,False] and r['g']==[True,False,False], 'person() and genre() say who and what leads somewhere', [r['p'],r['g']])
    say(r['l']==[6,3,2,2,0,0] and r['y']==[2,1,31,0], 'albums per label and per year', [r['l'],r['y']])
    say(ids(r['by'])==['n5','n1','n2','n6','n3','n12'] and r['none']==[[],[]], 'a label\'s albums, newest first', ids(r['by']))
    say(ids(r['y94'])==['n10','n4'] and r['y94'][1]=={'id':'n4','name':'Sete Ondas (2019 Remaster)','artist':'Rosa Teles','coverArt':'n4','year':1994}, 'a year\'s albums, by artist, with what a card needs', r['y94'])
    say(r['y90']==['n12','al6','al5','n10','n4','n15','al4'], 'a stretch of years, newest first', r['y90'])
    # An upgrade: the catalog of 1.10 is in the browser when Maré opens.
    await pg.evaluate("()=>{ const d=JSON.parse(localStorage['mare.catalog']); d.v=2; delete d.labels; delete d.people; delete d.genres; for(const a of Object.values(d.albums)) a.length=16; localStorage['mare.catalog']=JSON.stringify(d) }")
    h=await Hold(lambda q: not credit_search(q) and q.get('songCount')=='500').on(pg); await pg.reload(); await pg.wait_for_selector('.shelf .card')
    r=await pg.evaluate("({v:Catalog.load()?.v, named:Catalog.named(), p:Catalog.person('p-rosa'), l:Catalog.byLabel('Columbia').length, tags:T.vis(Object.assign(document.querySelector('.qtags'),{})), al1:Catalog.tags('al1'), songs:Catalog.data?.songs})")
    say(r['v']==2 and not r['named'] and not r['p'] and r['l']==0, 'a catalog from before is kept, without names', r)
    say('24/96' in r['al1'] and r['tags']!='', 'its quality labels are on the cards', r['tags'])
    ok=await until(pg, "Catalog.progress!==null", 7000); say(ok, 'and it is read again by itself'); h.release()
    say(await until(pg, "Catalog.named() && Catalog.person('p-rosa')", 6000) and await pg.evaluate("JSON.parse(localStorage['mare.catalog']).v")==3, 'after that the names are there')
    n=len(pg.asked); await pg.evaluate("Catalog.ensure().then(()=>0)"); say(not [x for x in calls(pg,'search3',n) if not credit_search(x)], 'a fresh one isn\'t read again')
    await ctx.close()

async def c2(p, br):
    ctx,pg=await signin(br, catalog=False); await pg.evaluate("clearTimeout(0)")
    r=await pg.evaluate("""async()=>{
      // 3,000 albums, 40,000 songs, 700 labels, 6 credits a song out of 12,000 people, ids as long as Navidrome's
      const id=(p,n)=>p+String(n).padStart(21,'0'), N=40000, L=3000, call=API.call, count={q:0,al:0}; const of=(i)=>Math.floor(i*L/N);
      const person=(k)=>({id:id('p',k),name:'Person Number '+k});
      const song=(i)=>{ const a=of(i), art=person(20000+a%900); return {id:id('s',i),isDir:false,title:'Song '+i,album:'An Album With A Name '+a,albumId:id('a',a),coverArt:'al-'+id('a',a)+'_6512a',artist:art.name,artistId:art.id,artists:[art],albumArtists:[art],displayAlbumArtist:art.name,duration:200,suffix:'flac',bitRate:2300,bitDepth:24,samplingRate:96000,size:6e7,created:'2024-03-02T10:00:00Z',genre:'Rock',
        contributors:['composer','composer','lyricist','producer','engineer','performer'].map((role,k)=>({role,...(role==='performer'?{subRole:'bass'}:{}),artist:person((a*7+k*13+(k>3?a%5:i%3))%12000)}))} };
      const album=(a)=>{ const art=person(20000+a%900); return {id:id('a',a),name:'An Album With A Name '+a,artist:art.name,artistId:art.id,artists:[art],coverArt:'al-'+id('a',a)+'_6512a',year:1950+a%75,genres:[{name:'Rock'},{name:'Genre '+a%60}],recordLabels:[{name:'Record Label No '+a%700}]} };
      API.call=async(m,q,o)=>{ if(m==='getScanStatus') return {scanStatus:{scanning:false,count:N,lastScan:'x'}}; if(m!=='search3'||q.query!=='') return call.call(API,m,q,o);
        count.q++; const so=+q.songOffset||0, ao=+q.albumOffset||0, sc=Math.max(0,Math.min(q.songCount,N-so)), ac=Math.max(0,Math.min(+q.albumCount||0,L-ao)); if(+q.albumCount) count.al++;
        return {searchResult3:{song:Array.from({length:sc},(_,i)=>song(so+i)),album:Array.from({length:ac},(_,i)=>album(ao+i))}} };
      try{ localStorage.setItem('mare.other','x'.repeat(1500000)) }catch{}
      const t0=performance.now(); await Catalog.build({lastScan:'x',count:N}); const t=performance.now()-t0, d=Catalog.data;
      const all=JSON.stringify(d).length, old=JSON.stringify({...d,labels:undefined,people:undefined,genres:undefined,albums:Object.fromEntries(Object.entries(d.albums).map(([k,a])=>[k,a.slice(0,16)]))}).length;
      const kept=JSON.parse(localStorage['mare.catalog']||'null'); const l='Record Label No 5'; const t1=performance.now(); let n=0;
      for(let i=0;i<5000;i++){ n+=Catalog.person(id('p',i))+Catalog.labelCount('Record Label No '+i%700)+Catalog.yearCount(1950+i%75)+Catalog.genre('Rock') } const ms=performance.now()-t1;
      const o={count, all, old, kept:kept?.v, keptAlbums:Object.keys(kept?.albums||{}).length, people:d.people.length, labels:d.labels.length, l:Catalog.byLabel(l).length, y:Catalog.byYear(1950,2030).length, ms:Math.round(ms), t:Math.round(t)}; API.call=call; localStorage.removeItem('mare.other'); return o }""")
    say(r['kept']==3 and r['keptAlbums']==3000, 'a library of 3,000 albums and 40,000 songs is kept in the browser', f"{r['all']:,} characters")
    say(r['all']-r['old']<500000, 'what the names add', f"{r['all']-r['old']:,} characters on {r['old']:,}; {r['people']:,} people, {r['labels']} labels")
    say(r['count']=={'q':81,'al':7}, 'the same 81 questions as before, 7 of them also for albums', r['count'])
    say(r['l']==5 and r['y']==3000, 'all albums have their label and year', [r['l'],r['y']])
    say(r['ms']<400, 'asking about names is quick (worked out once)', f"20,000 questions in {r['ms']} ms"); await ctx.close()

ROWS12=['released','first released','label','genre','composer','lyrics','conductor','arranger','producer','engineer','mixed by','remixer','dj mix','director','violin','piano','cello','double bass']
def like(rows, want): return len(rows)==len(want) and all(low(r['k']).startswith(w) for r,w in zip(rows,want))
async def c3(p, br):
    ctx,pg=await signin(br)
    ok=await go(pg, '#/album/n12', '.credits dt'); rows=await pg.evaluate("T.rows()"); keys=[r['k'] for r in rows]
    say(ok and like(rows, ROWS12[:8]), 'the first 8 rows, in the fixed order', keys)
    say(rows and '1999' in rows[1]['v'] and '2009' in rows[0]['v'], 'released and first released', [r['v'] for r in rows[:2]])
    comp=rows[4] if len(rows)>4 else {'v':'','a':{}}
    say(comp['v'].startswith('Alda Pires, Bento Rua, Clara Nunes, Davi Torga') and 'Elsa' not in comp['v'] and 'and 6 more' in comp['v'], 'four names, then "and 6 more"', comp['v'])
    say(await pg.evaluate("[...document.querySelectorAll('.liner button')].filter(b=>T.shown(b)&&/all credits/i.test(T.vis(b))).length")==1, 'one button "All credits"')
    seen=set()
    for _ in range(4): await pg.evaluate("API.bust()"); await go(pg, '#/album/n12', '.credits dt'); seen.add(json.dumps(await pg.evaluate("T.rows()")))
    say(len(seen)==1, 'the same on every visit, although Navidrome shuffles the roles', f'{len(seen)} versions')
    say(comp['a']=={'Alda Pires':'#/artist/p-c1'}, 'only the composer with another album is a link', comp['a'])
    a=lambda i: rows[i]['a'] if len(rows)>i else {}
    say(list(a(1).values())==['#/from/1999'] and a(0)=={}, 'the date with the album\'s year leads to that year, the other doesn\'t', [a(0),a(1)])
    say([unquote(x) for x in a(2).values()]==['#/label/Discos do Cais'] and list(a(3).values())==['#/genre/Classical'], 'label and genre (also a single one) are links', [a(2),a(3)])
    # "and 6 more": everything opens, stays open, the focus goes on
    FOCUS="(()=>{ const f=document.activeElement; return f&&f!==document.body?T.vis(f):'' })()"
    await pg.evaluate("(T.btn('6 more')||document.body).click()"); await pg.wait_for_timeout(300); rows=await pg.evaluate("T.rows()"); f=await pg.evaluate(FOCUS)
    say(like(rows, ROWS12), 'opened: every row; instruments by number of songs, ties by name', [r['k'] for r in rows])
    say(len(rows)>4 and rows[4]['v'].endswith('Hugo Vale, Inês Lobo, Júlio Faia') and not await pg.evaluate("!!T.btn('\\\\d+ more|all credits')"), 'every name, and no button left', rows[4]['v'] if len(rows)>4 else '')
    say(f.startswith('Elsa Prado'), 'the focus is on the first new name', f)
    v=next((r for r in rows if r['k'].lower().startswith('violin')), {'a':{},'v':''}); say(sorted(v['a'])==['Vasco Cinco','Vasco Um'], 'violinists: only those with another album are links', v)
    await pg.evaluate("[...document.querySelectorAll('.credits a')].find(a=>T.vis(a)==='Alda Pires')?.click()"); say(await until(pg, "location.hash==='#/artist/p-c1' && document.querySelectorAll('#main .card').length===2"), 'a name opens that person', await pg.evaluate("location.hash"))
    await pg.go_back(); ok=await until(pg, "location.hash==='#/album/n12' && !!document.querySelector('.credits dt')"); await pg.wait_for_timeout(300); say(ok and len(await pg.evaluate("T.rows()"))==18, 'Back: still open')
    await pg.reload(); await pg.wait_for_selector('.credits dt'); say(len(await pg.evaluate("T.rows()"))==8, 'opened again another day: short')
    old=await pg.evaluate("T.rows().map(r=>r.v).join(' ')"); await pg.evaluate("(T.btn('all credits')||document.body).click()"); await pg.wait_for_timeout(300); f=await pg.evaluate(FOCUS)
    say(len(await pg.evaluate("T.rows()"))==18 and f!='' and f.split(',')[0] not in old, '"All credits" does the same', f)
    # Plain text where there is nothing more to see
    async def row(al, key):
        await go(pg, '#/album/'+al, '.credits dt'); await pg.evaluate("(T.btn('all credits')||{click(){}}).click()"); await pg.wait_for_timeout(100)
        return next((r for r in await pg.evaluate("T.rows()") if r['k'].lower().startswith(key)), {'v':None,'a':{'-':'row missing'}})
    r=await row('n9','label'); say(r['v']=='n/a' and r['a']=={}, 'a label "n/a" is plain text', r)
    r=await row('n9','producer'); say('[Unknown Artist]' in (r['v'] or '') and list(r['a'])==['Tomás Vilar'], 'so is [Unknown Artist]', r)
    r=await row('n9','choir'); say(r['a']=={} and (r['v'] or '').startswith('Coro dos Antigos'), 'and a name as long as a sentence', r)
    r=await row('n6','drums'); say(r['v']=='Vera Só' and r['a']=={}, 'and somebody on this album only', r)
    r=await row('n14','composer'); say('Børge Ærø' in (r['v'] or '') and r['a']=={'坂本龍一':'#/artist/p-ryu'}, 'a name the search can\'t find: a link only when the artist has albums', r)
    r=await row('n14','producer'); say(r['a']=={'Jørgen Lange':'#/artist/p-lange'}, 'Jørgen Lange is one', r)
    r=await row('n3','composer'); say(r['v']=='Lennon, McCartney' and r['a']=={}, 'composers without credits behind them stay as they are written', r)
    r=await row('n10','genre'); say(r['v']=='Rock, Cabaret' and list(r['a'])==['Rock'], 'a genre with one album is plain text', r)
    r=await row('n10','label'); say(r['a']=={}, 'so is a label with one album', r)
    r=await row('n10','released'); say(list(r['a'].values())==['#/from/1994'], 'a release date in the album\'s year is a link', r)
    r=await row('n15','label'); say(r['v']=='Columbia, Glasswork' and list(r['a'])==['Columbia'], 'two labels, one of them leads somewhere', r)
    r=await row('n17','label'); say([unquote(x) for x in r['a'].values()]==['#/label/100% Discos'], 'a label with a % sign', r)
    # The line under the title
    await go(pg, '#/album/n4', '.detail-meta'); m=await pg.evaluate("[...document.querySelectorAll('.sleeve-front .detail-meta a')].map(a=>[T.vis(a),a.getAttribute('href')])")
    say(m==[['1994','#/from/1994'],['Fado','#/genre/Fado']], 'year and genre under the title are links', m)
    await go(pg, '#/album/n3', '.detail-meta'); m=await pg.evaluate("[...document.querySelectorAll('.sleeve-front .detail-meta a')].map(a=>T.vis(a))"); t=await pg.evaluate("T.vis(document.querySelector('.detail-meta'))"); say(m==['Fado'] and t.startswith('2012 · Fado'), 'a year with one album isn\'t', [m,t])
    # Never while offline, never before the catalog is there
    J="async()=>{ const r=(await API.call('getAlbum',{id:'n12'})).album; const h=()=>/<a[\\s>]/.test(albumMeta(r,r.song)+creditsHtml(r,r.song)); const on=h(); Offline.offline=true; const off=h(); Offline.offline=false; const d=Catalog.data; Catalog.data={...d,v:2}; const v2=h(); Catalog.data=d; return [on,off,v2] }"
    r=await pg.evaluate(J); say(r==[True,False,False], 'no links while offline, nor before the library has been read', r)
    r=await pg.evaluate("""[['n/a','N/A','unknown','[Unknown Artist]','Various Artists','Various','x'.repeat(61)].map(Names.plain), ['Rosa Teles','x'.repeat(60),'Nadir'].map(Names.plain)]"""); say(all(r[0]) and not any(r[1]), 'names that say nothing', r)
    await shot(pg, f'{SP}/r20-credits.png'); await ctx.close()

async def cards_of(pg, title): return await pg.evaluate("t=>{ const s=T.sec(t); return s?T.cards(s):null }", title)
HEAD="T.vis(document.querySelector('#main h1')?.previousElementSibling)"   # the line above the name
async def c4(p, br):
    ctx,pg=await signin(br); h=await Hold(credit_search).on(pg); n=len(pg.asked)
    await go(pg, '#/artist/p-vilar'); await pg.wait_for_timeout(900); t=await pg.evaluate("T.vis(document.querySelector('#main'))")
    t=t.replace('Looking for the albums that name them…',''); say(h.n==1 and 'albums' not in t and 'Tomás Vilar' in t and 'Play' not in t and 'Radio' not in t, 'somebody who is only credited: the name at once, the rest when the search has answered', [h.n,t])
    h.release(); ok=await until(pg, "!!T.sec('Credited On')"); c=await cards_of(pg,'Credited On') or []
    say(ok and ids(c)==['n5','n1','n6','n9','n10'], '"Credited On": every album once, newest first, nothing that only has the name in a title', ids(c))
    say(low(await pg.evaluate(HEAD))=='producer, composer · 5 albums' and await pg.evaluate("T.vis(document.querySelector('#main h1'))")=='Tomás Vilar', 'the line above the name', await pg.evaluate(HEAD))
    g={x['id']:low(x['t']) for x in c}; songs=lambda t: re.findall(r'\d+ songs?\b', t)
    say(all(w in g.get(i,'') for i,w in (('n5','2022'),('n5','linha do sul'),('n5','duarte reis'),('n5','producer'),('n5','composer'),('n1','producer'),('n6','producer'),('n9','producer'),('n10','composer'))) and 'producer' not in g.get('n10','producer'), 'year, title, artist and what they did on each card', g.get('n5'))
    say(songs(g.get('n9',''))==['4 songs'] and not any(songs(g.get(i,'1 song')) for i in ('n5','n1','n6','n10')), 'the number of songs only when it isn\'t the whole album', {i:songs(x) for i,x in g.items()})
    say(not await pg.evaluate("!!T.btn('radio',document.querySelector('#main'))"), 'no Radio'); say(not await pg.evaluate("[...document.querySelectorAll('.profile-photo')].some(T.shown)"), 'no empty photo area')
    q=calls(pg,'search3',n); say(len([x for x in q if credit_search(x)])==1 and q[-1].get('songCount')=='500' and q[-1].get('artistCount')=='0' and q[-1].get('albumCount')=='0', 'one question', q[-1])
    await pg.evaluate("T.btn('^play$',document.querySelector('#main')).click()"); await until(pg, "Player.queue.length>1 && !Player.audio.paused"); r=await pg.evaluate("Player.queue.map(s=>s.id)")
    want=[f'so_{a}_{t}' for a,k in (('n5',8),('n1',8),('n6',8),('n9',4),('n10',8)) for t in range(1,k+1)]
    say(sorted(r)==sorted(want) and r!=want, 'Play: the songs they are credited on, shuffled', len(r)); await pg.evaluate("Player.toggle()")
    n=len(pg.asked); await go(pg, '#/albums', '.card'); await go(pg, '#/artist/p-vilar', "!!T.sec('Credited On')"); say(not [x for x in calls(pg,'search3',n) if credit_search(x)], 'opened again: remembered'); await shot(pg, f'{SP}/r20-producer.png')
    # A picture, and 34 albums
    ok=await go(pg, '#/artist/p-ivo', "!!T.sec('Credited On')"); c=await cards_of(pg,'Credited On') or []; b=await pg.evaluate("T.vis(T.btn('show all'))")
    say(await pg.evaluate("[...document.querySelectorAll('.profile-photo img')].some(T.shown)"), 'a picture when Navidrome has one'); k=await pg.evaluate(HEAD)
    say(len(c)==24 and b!='' and '34 albums' in k, '34 albums: 24, then "Show all"', [len(c),b,k])
    say(low(c[0]['t'] if c else '').count('guitar')==1 and '1 song' in (c[0]['t'] if c else ''), 'the instrument on the card', c[0]['t'] if c else '')
    await pg.evaluate("T.btn('show all').click()"); await pg.wait_for_timeout(300); c=await cards_of(pg,'Credited On'); y=[int(re.search(r'\b(19|20)\d\d\b',x['t']).group()) for x in c]
    say(len(c)==34 and len(set(ids(c)))==34 and y==sorted(y,reverse=True) and not await pg.evaluate("!!T.btn('show all')"), 'pressed: all of them, newest first', len(c))
    await pg.evaluate("document.querySelectorAll('#main .card')[30].click()"); await until(pg, "location.hash.startsWith('#/album/')"); await pg.go_back(); await until(pg, "!!T.sec('Credited On')"); await pg.wait_for_timeout(300); say(len(await cards_of(pg,'Credited On') or [])==34, 'Back: still all of them')
    # More songs than one answer holds
    n=len(pg.asked); ok=await go(pg, '#/artist/p-nadir', "!!T.sec('Credited On')"); q=[x for x in calls(pg,'search3',n) if credit_search(x)]; k=await pg.evaluate(HEAD)
    say('301 albums' in k and sorted(int(x.get('songOffset') or 0) for x in q)==[0,500], 'somebody on 604 songs: asked on, nothing missing', [k,[x.get('songOffset') for x in q]])
    # Names the search has trouble with
    for who,want in (('p-lange',['n15','n14']),('p-pia',['n18','n17']),('p-nwa',['n22','n21'])):
        await go(pg, '#/artist/'+who, "!!T.sec('Credited On')"); c=await cards_of(pg,'Credited On') or []; say(ids(c)==want, f'{who}: found all the same', ids(c))
    r=await pg.evaluate("['Tomás Vilar','Jørgen Lange','R.E.M.','坂本龍一','Børge Ærø','!!!'].map(Names.words)"); say(r==['"Tomás Vilar"','"Lange"','"R"','','',''], 'the question for a name', r); await ctx.close()

async def still(pg, h, hash, down, title='Also Credited On'):
    """Opens a page, waits until everything but the credits is there, scrolls, lets the credits in: what moved?"""
    await go(pg, hash, '#main h1'); await until(pg, "!!document.querySelector('#artist-disco') && !document.querySelector('.disco-wait')", 9000); await pg.wait_for_timeout(400)
    if down: await pg.evaluate("(()=>{ const m=document.querySelector('#main'); m.style.scrollBehavior='auto'; m.scrollTop=m.scrollHeight })()"); await pg.wait_for_timeout(300)
    there=await pg.evaluate("!!T.sec(%s)"%json.dumps(title)); n=await pg.evaluate("T.snap()"); h.release(); ok=await until(pg, "!!T.sec(%s)"%json.dumps(title)); await pg.wait_for_timeout(500); return {'early':there,'came':ok,'watched':n,'moved':await pg.evaluate("T.moved()")}
async def c5(p, br):
    # A page left before it was ready has nothing more to say
    ctx,pg=await signin(br)
    for bad in (True, False):
        await pg.evaluate("API.bust()"); ev=asyncio.Event()
        async def h(route):
            if not credit_search(query(route.request.url)[1]): await route.continue_(); return
            await ev.wait()
            try: await (route.fulfill(status=500, body='') if bad else route.continue_())
            except Exception: pass
        await pg.route('**/rest/search3*', h); await go(pg, '#/artist/p-vilar', '#main h1'); await go(pg, '#/home', '.shelf .card'); await pg.wait_for_timeout(500); ev.set(); await pg.wait_for_timeout(700); await pg.unroute('**/rest/search3*', h)
        r=await pg.evaluate("[T.shown(document.querySelector('.back-btn')), document.querySelector('.app').classList.contains('back-pad'), !!T.btn('try again'), document.querySelectorAll('.shelf .card').length>0]"); say(r==[False,False,False,True], 'left early, then '+('an error' if bad else 'the answer')+': the next page stays as it is', r)
    await ctx.close()
    ctx,pg=await signin(br); h=await Hold(credit_search).on(pg); r=await still(pg, h, '#/artist/p-rosa', False)
    say(not r['early'] and r['came'] and not r['moved'], 'an artist: nothing on screen moves when the credits arrive', r)
    c=await cards_of(pg,'Also Credited On') or []; g={x['id']:low(x['t']) for x in c}; songs=lambda t: re.findall(r'\d+ songs?\b', t)
    say(ids(c)==['n5','n6','n7'], '"Also Credited On": only albums of others, once each, newest first', ids(c))
    say('producer' in g.get('n5','') and not songs(g.get('n5','')) and 'composer' in g.get('n6','') and 'vocals' in g.get('n6','') and songs(g.get('n6',''))==['2 songs'], 'with what they did there', [g.get('n5'),g.get('n6')])
    say(re.search(r'\bartist\b', g.get('n7','')) and songs(g.get('n7',''))==['1 song'], '"Artist" when they only sing on a song', g.get('n7'))
    own=await pg.evaluate("[...document.querySelectorAll('#main .card')].map(c=>c.getAttribute('href').split('/').pop()).filter(x=>['n1','n2','n3','n4'].includes(x))"); say(sorted(own)==['n1','n2','n3','n4'] and '4 albums' in await pg.evaluate(HEAD) and await pg.evaluate("!!T.btn('radio',document.querySelector('#main'))"), 'the rest of the page as before: their own albums, Radio', [own, await pg.evaluate(HEAD)])
    await pg.evaluate("T.sec('Also Credited On')?.scrollIntoView()"); await pg.wait_for_timeout(300); await shot(pg, f'{SP}/r20-artist.png'); await ctx.close()
    ctx,pg=await signin(br); h=await Hold(credit_search).on(pg); r=await still(pg, h, '#/artist/ar1', True); say(r['came'] and not r['moved'], 'nor when the end of the page is on screen', r)
    c=await cards_of(pg,'Also Credited On') or []; say(ids(c)==['n8'], 'an artist who wrote one song for somebody else', c)
    await go(pg, '#/artist/p-vid', '#main .card'); await pg.wait_for_timeout(1200); say(not await pg.evaluate("!!T.sec('Also Credited On')"), 'nothing to add: no section')
    n=len(pg.asked); await go(pg, '#/artist/p-ryu', '#main .card'); await pg.wait_for_timeout(800); q=[x for x in calls(pg,'search3',n) if x.get('query','').strip(' "')=='']
    say(not q and await pg.evaluate("T.vis(document.querySelector('#main h1'))")=='坂本龍一', 'a name the search can\'t find: his own albums, and the library isn\'t searched for nothing', q)
    await go(pg, '#/artist/p-verde', "!!T.sec('Also Credited On')"); c=await cards_of(pg,'Also Credited On') or []; say(ids(c)==['n7','n19'], 'albums without a year come last', ids(c)); await ctx.close()

async def c6(p, br):
    ctx,pg=await signin(br, catalog=False); h=await Hold(lambda q: q.get('songCount')=='500' and not credit_search(q)).on(pg)
    await pg.evaluate("Catalog.ensure().then(()=>0); 0"); await go(pg, '#/label/Discos%20do%20Cais'); await pg.wait_for_timeout(300); t=await pg.evaluate("T.vis(document.querySelector('#main'))"); say('Reading your library' in t, 'opened while the library is read for the first time: it says so', t)
    h.release(); ok=await until(pg, "document.querySelectorAll('#main .card').length===6"); c=await pg.evaluate("T.cards(document.querySelector('#main'))")
    say(ok and 'Reading your library' not in await pg.evaluate("T.vis(document.querySelector('#main'))"), 'and it fills in when done', len(c)); k=await pg.evaluate(HEAD)
    say(low(k)=='label · 6 albums' and await pg.evaluate("T.vis(document.querySelector('#main h1'))")=='Discos do Cais', 'the line and the name', k)
    say(ids(c)==['n5','n1','n2','n6','n3','n12'] and all(w in c[0]['t'] for w in ('2022','Linha do Sul','Duarte Reis','FLAC')), 'its albums, newest first: year, title, artist, quality', c[:1]); await shot(pg, f'{SP}/r20-label.png')
    # From the credits, with names that need care in an address
    for al,name,want in (('n4','Columbia/Legacy',['n13','n4']),('n17','100% Discos',['n18','n17']),('n14','Columbia',['n15','n14','n16'])):
        await go(pg, '#/album/'+al, '.credits a'); await pg.evaluate("t=>[...document.querySelectorAll('.credits a')].find(a=>T.vis(a)===t)?.click()", name); await until(pg, "!location.hash.startsWith('#/album/') && !!document.querySelector('#main .card')")
        r=await pg.evaluate("[T.vis(document.querySelector('#main h1')), T.cards(document.querySelector('#main')).map(c=>c.id)]"); say(r==[name,want], f'{name}: opened from the credits', r)
    await go(pg, '#/album/n4', '.credits a'); await pg.wait_for_timeout(450); await pg.click('.sleeve-front .detail-meta a >> nth=0'); await until(pg, "location.hash==='#/from/1994' && !!document.querySelector('#main .card')"); r=await pg.evaluate(f"[{HEAD}, T.vis(document.querySelector('#main h1')), T.cards(document.querySelector('#main')).map(c=>c.id)]")
    say([low(r[0]),r[1],r[2]]==['year · 2 albums','1994',['n10','n4']], 'a year: also the remaster that Navidrome files under 2019', r)
    d=await pg.evaluate("(()=>{ const a=T.btn('the 1990s'); return a&&[a.getAttribute('href'),T.vis(a)] })()"); say(d and d[0]=='#/decade/1990', 'with a link to its decade', d); await shot(pg, f'{SP}/r20-year.png')
    await go(pg, '#/from/1987', '#main .card'); r=await pg.evaluate(f"[{HEAD}, document.querySelectorAll('#main .card').length]"); say(low(r[0])=='year · 31 albums' and r[1]==31, 'a year with 31', r)
    # Read again later: the page stays as it is
    h2=await Hold(lambda q: q.get('songCount')=='500' and not credit_search(q)).on(pg); await pg.evaluate("Catalog.build({lastScan:'later'}); 0"); await pg.wait_for_timeout(300); await go(pg, '#/label/Columbia'); await pg.wait_for_timeout(300)
    r=await pg.evaluate("[document.querySelectorAll('#main .card').length, T.vis(document.querySelector('#main'))]"); say(r[0]==3 and 'Reading' not in r[1], 'while the library is read again the page shows what is known', r); h2.release()
    await until(pg, "!Catalog.building"); await go(pg, '#/label/Nobody%20Knows'); await pg.wait_for_timeout(300); t=await pg.evaluate("T.vis(document.querySelector('#main'))"); say('Nobody Knows' in t and 'Reading' not in t and "Couldn't load" not in t, 'a label that isn\'t there', t)
    # Text from tags is only ever text
    r=await pg.evaluate('''async()=>{ const bad='<img src=x onerror="window.__ran=1">', c=(role,id,name)=>({role,artist:{id,name}}); const a={id:'n4',year:1994,genre:bad,genres:[{name:bad}],recordLabels:[{name:bad}],releaseDate:{},originalReleaseDate:{}}, s=[{id:'x',contributors:[c('producer','p-rosa',bad),c('performer','"><img src=x>','Name'),{role:'performer',subRole:bad,artist:{id:'p-ana',name:'Ana'}}]}];
      Catalog.data.labels.push(bad); Catalog.data.genres.push(bad); Catalog.data.people.push('"><img src=x>'); for(const i of ['n4','n5']) Catalog.data.albums[i][17]=[Catalog.data.labels.length-1]; Catalog.data={...Catalog.data};
      const d=document.createElement('div'); d.innerHTML=albumMeta(a,s)+creditsHtml(a,s); const links=d.querySelectorAll('a').length; location.hash='#/label/'+encodeURIComponent(bad); await new Promise(r=>setTimeout(r,500)); return {img:d.querySelectorAll('img').length, links, page:document.querySelectorAll('#main h1 img').length, cards:document.querySelectorAll('#main .card').length, ran:window.__ran||0} }''')
    say(r['img']==0 and r['page']==0 and r['ran']==0 and r['links']>=3 and r['cards']==2, 'names with HTML in them stay text, links included', r); await ctx.close()

LINES="""()=>{ const r=[...document.querySelectorAll('.credits a, .credits button, .liner button')].filter(e=>T.shown(e)&&getComputedStyle(e).pointerEvents!=='none').flatMap(e=>[...e.getClientRects()].filter(x=>x.width>2).map(x=>({y:(x.top+x.bottom)/2,t:T.vis(e)}))).sort((a,b)=>a.y-b.y);
  const l=[]; for(const x of r) if(!l.length||x.y-l[l.length-1].y>6) l.push(x); return {n:r.length, lines:l.length, close:l.slice(1).map((x,i)=>[l[i].t,x.t,Math.round(x.y-l[i].y)]).filter(x=>x[2]<40)} }"""
SIDE="(()=>{ const m=document.querySelector('#main'); return m.scrollWidth-m.clientWidth })()"
async def c7(p, br):
    for w in (390,360):   # (at 320 the row of buttons on album pages is 17 px too wide, since before 1.11)
        ctx,pg=await signin(br, **phone(p, w, 844 if w==390 else 640)); await go(pg, '#/album/n12', '.credits a')
        r=await pg.evaluate(LINES); await pg.evaluate("(T.btn('all credits')||{click(){}}).click()"); await pg.wait_for_timeout(300); o=await pg.evaluate(LINES)
        say(r['lines']>2 and o['lines']>r['lines'] and not r['close'] and not o['close'], f'{w} px: at least 40 px between two lines one can tap', [r,o])
        wide={}
        await pg.evaluate("document.querySelector('.credits').scrollIntoView()"); await pg.wait_for_timeout(200); await shot(pg, f'{SP}/r20-phone-credits-{w}.png')
        for hash,sel in (('#/album/n12','.credits a'),('#/album/n9','.credits dt'),('#/artist/p-vilar',"!!T.sec('Credited On')"),('#/label/Columbia%2FLegacy','#main .card'),('#/from/1994','#main .card'),('#/genre/R%26B%2FSoul','#main .card')):
            await go(pg, hash, sel); wide[hash]=await pg.evaluate(SIDE); await shot(pg, f"{SP}/r20-phone-{re.sub('[^a-z0-9]+','-',hash[2:].lower())}-{w}.png")
        say(all(x<=0 for x in wide.values()), f'{w} px: nothing scrolls sideways', wide)
        if w==390:
            await go(pg, '#/album/n4', '.credits a'); m=await pg.evaluate("""(()=>{ const e=document.querySelector('.sleeve-front .detail-meta'), a=[...e.querySelectorAll('a')]; const r=document.createRange(), n=document.createTreeWalker(e,4).nextNode(); r.selectNodeContents(n); if(n.length>=4) r.setEnd(n,4); const b=r.getBoundingClientRect(); return {t:T.vis(e), x:b.left+b.width/2, y:b.top+b.height/2, look:a.map(x=>getComputedStyle(x)).filter(c=>c.pointerEvents!=='none'||c.textDecorationLine!=='none'||c.borderBottomStyle!=='none').length} })()""")
            await tap(ctx, pg, m['x'], m['y']); await pg.wait_for_timeout(500); say(m['t'].startswith('1994 · Fado') and m['look']==0 and await pg.evaluate("location.hash")=='#/album/n4', 'year and genre under the title are text there: no tap, no line', m)
            await go(pg, '#/album/n12', '.credits a'); b=await pg.evaluate("(()=>{ const a=[...document.querySelectorAll('.credits a')].find(a=>T.vis(a)==='Alda Pires'); const m=document.querySelector('#main'); m.style.scrollBehavior='auto'; a.scrollIntoView(); m.scrollTop-=200; const r=a.getBoundingClientRect(); return [r.left+r.width/2,r.top+r.height/2] })()"); await pg.wait_for_timeout(300)
            await tap(ctx, pg, *b); say(await until(pg, "location.hash==='#/artist/p-c1'"), 'a tap on a name opens it', await pg.evaluate("location.hash"))
            h=await Hold(credit_search).on(pg); r=await still(pg, h, '#/artist/p-rosa', False); say(r['came'] and not r['moved'], 'an artist on the phone: nothing moves when the credits arrive', r)
        await ctx.close()
    ctx,pg=await signin(br, **{**phone(p, 390, 844), 'color_scheme':'dark'}); await go(pg, '#/album/n12', '.credits a'); await pg.evaluate("document.querySelector('.credits').scrollIntoView()"); await pg.wait_for_timeout(200); await shot(pg, f'{SP}/r20-phone-dark.png'); await ctx.close()

DOWN="(()=>{ const m=document.querySelector('#main'); m.style.scrollBehavior='auto'; m.scrollTop=m.scrollHeight })()"
# Presses a card in the middle of the screen, and where that card stands now.
PRESS="()=>{ const l=[...document.querySelectorAll('#main .card')].filter(a=>{ const y=a.getBoundingClientRect().top; return y>120&&y<innerHeight-200 }), a=l[l.length>>1], y=a.getBoundingClientRect().top; a.click(); return {h:a.getAttribute('href'),y} }"
WHERE="h=>{ const a=document.querySelector(`#main .card[href=\"${h}\"]`); return a&&a.getBoundingClientRect().top }"
async def whole(pg):
    """Down to the end of a long list; how many cards it began with."""
    k=await pg.evaluate("document.querySelectorAll('#main .card').length")
    for _ in range(60):
        if not await pg.evaluate("!!document.querySelector('#more')&&T.shown(document.querySelector('#more'))"): break
        await pg.evaluate(DOWN); await pg.wait_for_timeout(60)
    return k
async def c8(p, br):
    ctx,pg=await signin(br, catalog=False); n=len(pg.asked)
    await go(pg, '#/decade/1980', '#main .card'); q=calls(pg,'getAlbumList2',n); k=await whole(pg); c=await pg.evaluate("T.cards(document.querySelector('#main')).length"); say([x['type'] for x in q]==['byYear'] and c==120, 'a decade before the library has been read: Navidrome\'s list, as before', [c,q])
    await pg.evaluate("Catalog.ensure().then(()=>0)"); n=len(pg.asked); await go(pg, '#/albums','.card'); await go(pg, '#/decade/1980', '#main .card'); await pg.wait_for_timeout(500); k=await whole(pg); say(60<=k<=180, 'a long decade is drawn in steps', k); c=ids(await pg.evaluate("T.cards(document.querySelector('#main'))")); want=await pg.evaluate("Catalog.byYear(1980,1989).map(x=>x.id)")
    say(len(c)==304 and c==want and not [x for x in calls(pg,'getAlbumList2',n) if x['type']=='byYear'], 'after that every album of it, newest first', len(c))
    y=await pg.evaluate("ids=>ids.map(i=>Catalog.data.albums[i][16])", c); say(y==sorted(y,reverse=True) and set(y)==set(range(1980,1990)), 'from 1989 to 1980')
    await go(pg, '#/decade/1990', '#main .card'); c=ids(await pg.evaluate("T.cards(document.querySelector('#main'))")); await go(pg, '#/decade/2010', '#main .card'); e=ids(await pg.evaluate("T.cards(document.querySelector('#main'))")); say('n4' in c and 'n4' not in e, 'a record of 1994 reissued in 2019 is in the nineties', [c,e])
    await go(pg, '#/decade/1950'); say('Nothing from this decade yet' in await pg.evaluate("T.vis(document.querySelector('#main'))"), 'an empty decade')
    # Genre: 300 albums, in steps
    n=len(pg.asked); await go(pg, '#/genre/Ambient', '#main .card'); await pg.wait_for_timeout(900); q=calls(pg,'getAlbumList2',n); c=await pg.evaluate("document.querySelectorAll('#main .card').length"); say(c<300 and len(q)<=3 and all(int(x['size'])<=120 for x in q), 'a genre with 300 albums starts with some of them', [c,[(x['size'],x['offset']) for x in q]])
    for _ in range(20):
        if await pg.evaluate("document.querySelectorAll('#main .card').length")>=300: break
        await pg.evaluate(DOWN); await pg.wait_for_timeout(350)
    await pg.wait_for_timeout(300); c=await pg.evaluate("T.cards(document.querySelector('#main'))"); q=calls(pg,'getAlbumList2',n); t=[x['t'] for x in c]
    say(len(set(ids(c)))==300 and len(c)==300, 'and shows all of them on the way down', [len(c),len(set(ids(c)))]); say(t==sorted(t) and [int(x['offset']) for x in q]==[int(q[0]['size'])*i for i in range(len(q))], 'in order, each step asked for once', [x['offset'] for x in q])
    await pg.evaluate(DOWN); await pg.wait_for_timeout(500); k=len(calls(pg,'getAlbumList2',n)); await pg.evaluate(DOWN); await pg.wait_for_timeout(500); say(not await pg.evaluate("!!T.btn('load more')") and len(calls(pg,'getAlbumList2',n))==k<=len(q)+1, 'at the end nothing more is asked for', k)
    await pg.evaluate("(()=>{ const m=document.querySelector('#main'); m.scrollTop=m.scrollHeight*0.7 })()"); await pg.wait_for_timeout(300); p=await pg.evaluate(PRESS); await pg.wait_for_selector('.track'); await pg.go_back(); await until(pg, f"Math.abs(({WHERE})({json.dumps(p['h'])})-{p['y']})<=2", 5000); await pg.wait_for_timeout(400); z=await pg.evaluate(WHERE, p['h']); say(z is not None and abs(z-p['y'])<=2, 'Back from an album: it is where it was pressed', [p,z])
    n=len(pg.asked); await go(pg, '#/genre/Fado', '#main .card'); await pg.wait_for_timeout(300); c=ids(await pg.evaluate("T.cards(document.querySelector('#main'))")); say(sorted(c)==['al1','al11','al6','n1','n2','n3','n4'] and not await pg.evaluate("!!T.btn('load more')") and len(calls(pg,'getAlbumList2',n))==1, 'a small one in one go', c)
    await go(pg, '#/genre/R%26B%2FSoul', '#main .card'); r=await pg.evaluate("[T.vis(document.querySelector('#main h1')), document.querySelectorAll('#main .card').length]"); say(r==['R&B/Soul',2], 'a genre with a slash', r)
    await pg.evaluate("API.bust()"); h=await Hold(lambda q: q.get('genre')=='Ambient').on(pg, '**/rest/getAlbumList2*'); await go(pg, '#/genre/Ambient'); await go(pg, '#/genre/Folk', '#main .card'); h.release(); await pg.wait_for_timeout(700); c=ids(await pg.evaluate("T.cards(document.querySelector('#main'))")); say(sorted(c)==['n5','n8','n9'], 'another genre opened meanwhile: only its own albums', c)
    await go(pg, '#/genre/Nothing'); say('No albums in this genre' in await pg.evaluate("T.vis(document.querySelector('#main'))"), 'an empty genre'); await ctx.close()

async def c9(p, br):
    ctx,pg=await signin(br, lb=True); n=len(pg.asked); M="async([e,w])=>(await matchAlbums(e.map(([a,b,n])=>[a+'\\u0001'+b,n]),w)).map(x=>[x.album.id,x.plays])"
    r=await pg.evaluate(M, [[['Os Vidreiros','Casa de Vidro',11],['Rosa Teles','Casa de Vidro',9],['Rosa Teles feat. Ana Couto','Casa de Vidro',8],['Rosa Teles & Duarte Reis','Casa de Vidro',7]],12])
    say(r==[['n1',24],['n20',11]], 'an album with guests counts all its plays; the same title by somebody else stays apart', r); q=len(calls(pg,'search3',n)); say(q==1, 'without asking more', f'{q} question')
    r=await pg.evaluate(M, [[['Duarte Reis','Vozes',10],['Rosa Teles feat. X','Noites Frias',6],['Rosa Teles feat. Y','Noites Frias',5]],1]); say(r==[['n2',11]], 'added up first, then the most played', r)
    await pg.evaluate("API.bust()"); n=len(pg.asked); r=await pg.evaluate(M, [[[f'Estúdio {(i-1)%10+1}',f'Drift {i:03d}',40-i] for i in range(1,31)],12]); q=len(calls(pg,'search3',n)); say(len(r)==12 and q==12, 'it stops when there are enough', [len(r),q])
    r=await pg.evaluate(M, [[['Rosa Teles feat. X','Rua do Sol (Deluxe Edition)',5],['Rosa Teles','Rua do Sol',4],['Nobody','Rua do Sol',3]],12]); say(r==[['n3',9]], 'another spelling of the album is the same album, another artist isn\'t', r)
    r=await pg.evaluate("[['Ana & Bento','Ana & Carla'],['Ana','Ana feat. Carla'],['Ana & Bento','Bento']].map(([a,b])=>addUpAlbums([[a+'\\u0001Duets',9],[b+'\\u0001Duets',5]]).map(x=>x.plays))"); say(r==[[14],[14],[14]], 'one title, the first artist in both: together', r)
    r=await pg.evaluate("[['Ana\\u0001Vivo',9,'Ana\\u0001Vivo (Live)',5],['John Anderson\\u0001Hits',9,'Lynn Anderson\\u0001Hits',5],['A Banda feat. Zé\\u0001Hits',9,'Outros feat. Zé\\u0001Hits',5]].map(([a,m,b,n])=>addUpAlbums([[a,m],[b,n]]).map(x=>x.plays))"); say(r==[[9,5]]*3, 'studio and live, two people called Anderson, two artists with the same guest: apart', r)
    r=await pg.evaluate(M, [[['Rosa Teles & Duarte Reis','Rua do Sol (Live)',9],['Rosa Teles','Rua do Sol',4]],12]); say(r==[['n3',9]] or r==[['n3',4]], 'plays of a live version are not added to the studio album', r)
    n=len(pg.asked); await go(pg, '#/year/2025'); ok=await until(pg, "!!T.sec('Your Top Albums')", 20000); c=await cards_of(pg,'Your Top Albums') or []; g=[[x['id'],int(re.search(r'(\d+) plays?',x['t']).group(1))] for x in c]
    say(ok and g==[['n2',42],['n1',24],['d1',20],['n20',11]], 'Your Year: also an album with another guest on every song', g)
    say('42 times' in await pg.evaluate("T.vis(document.querySelector('#year-body .feature-quote'))"), 'and it is the album of the year', await pg.evaluate("T.vis(document.querySelector('#year-body .feature-text'))"))
    q=[x for x in calls(pg,'search3',n) if int(x.get('albumCount') or 0)]; say(len(q)<=40, 'Navidrome isn\'t asked more often than before', len(q)); await shot(pg, f'{SP}/r20-year-review.png'); await ctx.close()

async def c10(p, br):
    ctx,pg=await signin(br, legacy=True, **phone(p, 375, 667)); f=await pg.evaluate("[...document.querySelectorAll('script[src]')].map(e=>e.src).filter(x=>/legacy\\/names\\.js/.test(x)).length"); say(f==1, 'the older-style files are loaded')
    ok=await go(pg, '#/album/n12', '.credits a'); r=await pg.evaluate("T.rows()"); say(ok and like(r, ROWS12[:8]) and r[4]['a']=={'Alda Pires':'#/artist/p-c1'}, 'credits with links', [x['k'] for x in r])
    await pg.evaluate("(T.btn('6 more')||document.body).click()"); await pg.wait_for_timeout(300); o=await pg.evaluate(LINES); say(len(await pg.evaluate("T.rows()"))==18 and not o['close'], 'they open; lines to tap 40 px apart', o); await pg.evaluate("document.querySelector('.credits').scrollIntoView()"); await shot(pg, f'{SP}/r20-legacy-credits.png')
    wide={}
    for hash,sel,want in (('#/artist/p-vilar',"!!T.sec('Credited On')",5),('#/label/Discos%20do%20Cais','#main .card',6),('#/from/1994','#main .card',2),('#/decade/1980','#main .card',304),('#/genre/Folk','#main .card',3)):
        ok=await go(pg, hash, sel); wide[hash]=await pg.evaluate(SIDE); k=await whole(pg); r=await pg.evaluate("document.querySelectorAll('#main .card').length"); ok=ok and k<=180; say(ok and r==want, f'{unquote(hash)}', f'{r} albums'); await shot(pg, f"{SP}/r20-legacy-{re.sub('[^a-z0-9]+','-',hash[2:].lower())}.png")
    say(all(x<=0 for x in wide.values()), 'nothing scrolls sideways', wide); await ctx.close()

# What the last three reviewers proved
async def c11(p, br):
    ctx,pg=await signin(br, lb=True); M="async([e,w])=>(await matchAlbums(e.map(([a,b,n])=>[a+'\\u0001'+b,n]),w)).map(x=>[x.album.name+' / '+x.album.artist,x.plays])"
    r=await pg.evaluate("['Rosa Teles • Ana Couto','AC/DC • Ana'].map(eachArtist)"); say(r[0]==['rosa teles','ana couto'], "Navidrome's own way of writing several artists", r)
    r=await pg.evaluate("[['Taylor\\u00011989',30],['Taylor\\u00011989 (Taylor’s Version)',20],['Taylor\\u0001Red',5],['Taylor\\u0001Red (Deluxe Version)',4]]"); r=await pg.evaluate("e=>addUpAlbums(e).map(x=>x.plays)", r); say(r==[30,20,9], 'recorded again is another album; a deluxe version is not', r)
    # a library with an album by two people, and two albums called Greatest Hits
    await pg.evaluate("""()=>{ window.__m=Match.album; const lib=[['x1','Night','Plant & Krauss'],['x2','Greatest Hits','Queen'],['x3','Greatest Hits','David Bowie'],['x4','Duets','Ana & Bento']].map(([id,name,artist])=>({id,name,artist}));
      Match.album=async(name,artist)=>lib.find(a=>norm(a.name)===norm(name)&&sameArtist(a.artist,artist))||null }""")
    r=await pg.evaluate(M, [[['Plant feat. Ana','Night',30],['Plant & Krauss','Night',4]],12]); say(r==[['Night / Plant & Krauss',34]], 'a guest on a song of an album by two people', r)
    r=await pg.evaluate(M, [[['Queen & David Bowie','Greatest Hits',14],['Queen','Greatest Hits',12],['David Bowie','Greatest Hits',11]],12]); say(r==[['Greatest Hits / Queen',26],['Greatest Hits / David Bowie',11]], 'two albums of one name, with a song by both: both stay', r)
    r=await pg.evaluate(M, [[['Ana & Carla','Duets',30],['Ana & Bento','Duets',4]],12]); say(r==[['Duets / Ana & Bento',4]], 'duets with somebody else are not this album', r)
    await pg.evaluate("()=>{ Match.album=window.__m }")
    # A finished year stored by 1.10.1, and ListenBrainz away
    await go(pg, '#/year/2025'); await until(pg, "!!T.sec('Your Top Albums')", 20000); await go(pg, '#/library')
    await pg.evaluate("()=>{ const s=store.get('hist.2025'); s.v=1; delete s.albumN; store.set('hist.2025', s) }")
    await pg.route('**/lb/**', lambda r: r.abort()); await go(pg, '#/year/2025', '#year-body .feature-quote'); r=await pg.evaluate("[T.vis(document.querySelector('#main')).includes('Couldn\\'t'), store.get('hist.2025').v, !!T.sec('Your Top Songs'), T.vis(document.querySelector('#main')).includes('undefined')]")
    say(r==[False,1,True,False], 'ListenBrainz away: the year kept on the device still opens, and is read again another time', r); await pg.unroute('**/lb/**'); await ctx.close()
    # Left before the first answer and opened again; the order changed meanwhile
    ctx,pg=await signin(br)
    async def slow(route): await asyncio.sleep(.7); await route.continue_()
    for hash,want in (('#/albums',60),('#/songs',100),('#/playlists',None)):
        await go(pg, '#/library'); await pg.evaluate("API.bust()"); await pg.route('**/rest/**', slow)
        await pg.evaluate("h=>{location.hash=h}", hash); await pg.wait_for_timeout(150); await pg.evaluate("history.back()"); await pg.wait_for_timeout(100); await pg.evaluate("history.forward()"); await pg.wait_for_timeout(2300); await pg.unroute('**/rest/**', slow); await pg.wait_for_timeout(900)
        r=await pg.evaluate("()=>{ const l=[...document.querySelectorAll(location.hash==='#/songs'?'#main .track':'#main .card')].map((x,i)=>x.getAttribute('href')||x.dataset.list+' '+x.dataset.i); return [l.length, l.length-new Set(l).size, T.vis(document.querySelector('#main')).includes('Couldn')] }"); say(r[0]>0 and r[0]==(want or r[0]) and r[1]==0 and not r[2], f'{hash} left and opened again at once: nothing twice, no error', r)
    await go(pg, '#/library'); await pg.evaluate("API.bust()"); await pg.route('**/rest/getAlbumList2*', slow); await go(pg, '#/albums?sort=alphabeticalByName'); await pg.wait_for_timeout(150); await pg.evaluate("()=>{location.hash='#/albums?sort=alphabeticalByArtist'}"); await pg.wait_for_timeout(2500); await pg.unroute('**/rest/getAlbumList2*', slow)
    r=await pg.evaluate("[...document.querySelectorAll('#main .az-head')].map(x=>x.textContent)"); say(len(r)>1 and r==sorted(set(r)), 'another order chosen while the first list was still coming: one list', r)
    # Waiting for a person's albums says so; the cards can be played
    await pg.evaluate("API.bust()"); await pg.route('**/rest/search3*', slow); await pg.evaluate("()=>{location.hash='#/artist/p-vilar'}"); await pg.wait_for_timeout(350); a=await pg.evaluate("[document.querySelector('.detail-kicker')?.textContent.trim(), document.querySelector('#names-wait')?.textContent]"); ok=await until(pg, "/Looking for/.test(document.querySelector('#names-wait')?.textContent||'')", 3000); await until(pg, "!!T.sec('Credited On')", 8000); await pg.unroute('**/rest/search3*', slow)
    r=await pg.evaluate("[!!document.querySelector('#names-wait'), document.querySelectorAll('#main .card').length, document.querySelectorAll('#main .card .art-play').length]"); say(ok and a[0]=='' and r==[False,5,5], 'waiting for the credits: it says so, then five albums that can be played', [a,ok,r])
    # Back with the keyboard
    await go(pg, '#/label/Discos%20do%20Cais', '#main .card'); h=await pg.evaluate("()=>{ const a=document.querySelectorAll('#main .card')[2]; UI.byKey=true; a.focus(); return a.getAttribute('href') }"); await pg.keyboard.press('Enter'); await pg.wait_for_selector('.track'); await pg.wait_for_timeout(500); await pg.evaluate("history.back()"); await pg.wait_for_selector('#main .card'); await pg.wait_for_timeout(900)
    r=await pg.evaluate("document.activeElement&&document.activeElement.getAttribute('href')"); say(r==h, 'Back with the keyboard: on the album that was opened', [h,r]); await ctx.close()
    # Titles: a turned iPad, long words, a genre's button
    ctx,pg=await signin(br, viewport={'width':1133,'height':744}); FIT="(sel)=>{ const e=document.querySelector(sel), s=parseFloat(getComputedStyle(e).fontSize), r=document.createRange(); r.selectNodeContents(e); const w=e.textContent.split(/\\s+/).length; return {size:Math.round(s), lines:Math.round(e.getBoundingClientRect().height/(parseFloat(getComputedStyle(e).lineHeight)||s)), words:w} }"
    await go(pg, '#/album/n12', '.track'); await pg.wait_for_timeout(500); a=await pg.evaluate(FIT, '.sleeve-front h1'); await pg.set_viewport_size({'width':744,'height':1133}); await pg.wait_for_timeout(500); b=await pg.evaluate(FIT, '.sleeve-front h1'); await pg.set_viewport_size({'width':1133,'height':744}); await pg.wait_for_timeout(500); c=await pg.evaluate(FIT, '.sleeve-front h1')
    say(b['size']<a['size'] and b['lines']<=2 and c==a, 'the window turned and turned back: the title fits each time', [a,b,c]); await ctx.close()
    ctx,pg=await signin(br, **phone(p, 360, 780)); await go(pg, '#/genre/'+quote('Electroacoustic/Avantgarde',safe=''), '#main h1'); await pg.wait_for_timeout(600); r=await pg.evaluate("()=>{ const b=document.querySelector('#main .detail-actions .btn').getBoundingClientRect(), m=document.querySelector('#main'); return [m.scrollWidth-m.clientWidth, Math.round(b.right), innerWidth, Math.round(b.height)] }"); say(r[0]<=0 and r[1]<=r[2]-15, 'a very long genre on a small phone: the button stays inside the page', r)
    r=await pg.evaluate("()=>{ const e=document.querySelector('#main h1'), w=document.createTreeWalker(e,4), l=[]; let n; while(n=w.nextNode()){ const r=document.createRange(); r.selectNodeContents(n); l.push([n.data, new Set([...r.getClientRects()].map(x=>Math.round(x.top))).size]) } return l }"); say(r==[['Electroacoustic/',1],['Avantgarde',1]], 'its title goes on below after the slash, no word cut in two', r)
    # A name that can't be searched, with one album of its own
    await go(pg, '#/library'); ok=await pg.evaluate("Catalog.person('p-ryu')"); await go(pg, '#/artist/p-ryu', '#main .card'); await pg.wait_for_timeout(700); t=await pg.evaluate("T.vis(document.querySelector('#main'))"); say(ok and 'Other albums name them too' in t, 'a name Navidrome can\'t search says so on the artist\'s page', [ok, t[:80]]); await ctx.close()

async def main():
    print(f'== {NAME}')
    async with async_playwright() as p:
        br=await launch(p, args=['--autoplay-policy=no-user-gesture-required']); get('__names?1')
        for k in ONLY:
            print(f'-- case {k}'); t=time.time()
            try: await globals()['c'+k](p, br)
            except Exception as e: say(False, f'case {k} stopped', str(e).split('\n')[0][:200])
            for c in br.contexts: await c.close()
            print(f'   ({time.time()-t:.0f} s)')
        get('__names?0'); await br.close()
    print('\nPROBLEMS:' if problems else '\nround 20: all ok'); [print(' -', x) for x in problems]
    if problems: sys.exit(1)
if __name__=='__main__': asyncio.run(main())
