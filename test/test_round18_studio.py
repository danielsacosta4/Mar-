# 1.10.0: Studio (Maré's side). The full-screen meters run on computers only: the sound goes through Web Audio
# (player → own gain → tap → volume → speakers) from the first time Studio opens, and everything that sets the loudness
# (volume bar, levelling, crossfade, sleep timer fade) must work the same through it. The display is the real one,
# generated from the Studio design by build/studio.py (app/studio-display.js + .css): the checks measure the sound
# themselves, with analysers added by this test on MareAudio.tap (before the volume) and MareAudio.out (after it), and
# compare them with what the display measures (Studio.debug()). Also: the display draws, leaves only window.Studio and
# scoped styles behind, stops every animation frame on close, and never loads under iPhone rules.
# Runs: computer rules (1280x800), iPhone rules (volume can't be set) and a touch screen (phone viewport).
# Starts its own mock on port 8851 (MARE_MOCK_PORT) unless MARE_URL points at a running one. Screenshots to argv[1].
import asyncio, sys, os, json, subprocess, time, math
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone, NAME, WEBKIT
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True)
PORT=int(os.environ.get('MARE_MOCK_PORT','8851')); B=os.environ.get('MARE_URL',f'http://127.0.0.1:{PORT}/')
get=lambda path: json.loads(urlopen(B+path).read())
IPHONE="""
Object.defineProperty(HTMLMediaElement.prototype,'volume',{configurable:true,get(){return 1},set(){}});   // like iOS
"""
# Wake Lock: counted (headless browsers may not grant the real one).
WAKE="""
window.__wake=0; window.__wakeOff=0;
Object.defineProperty(navigator,'wakeLock',{configurable:true,value:{request:async(t)=>{ window.__wake++;
  const l=new EventTarget(); l.type=t; l.released=false;
  l.release=async()=>{ if(!l.released){ l.released=true; window.__wakeOff++; l.dispatchEvent(new Event('release')); } };
  return l; }}});
"""
# Page helpers: analysers on the tap and after the volume, average level over a while.
HELP="""
window.__rms=(an)=>{ const b=new Float32Array(an.fftSize); an.getFloatTimeDomainData(b); let s=0; for(const x of b) s+=x*x; return Math.sqrt(s/b.length); };
window.__ans=()=>{ if(window.__an) return; const c=MareAudio.ctx, t=c.createAnalyser(), o=c.createAnalyser(); t.fftSize=o.fftSize=2048;
  MareAudio.tap.connect(t); MareAudio.out.connect(o); window.__an={tap:t,out:o}; };
window.__meas=(ms=700)=>new Promise((r)=>{ __ans(); let t=0,o=0,n=0; const id=setInterval(()=>{ t+=__rms(__an.tap); o+=__rms(__an.out); n++; },40);
  setTimeout(()=>{ clearInterval(id); r({tap:t/n,out:o/n}); },ms); });
// the display's own momentary loudness (LUFS), highest over a while; -200 for silence
window.__lufs=(ms=600)=>new Promise((r)=>{ let m=-200; const id=setInterval(()=>{ const l=Studio.debug().loud; if(l&&isFinite(l.M)) m=Math.max(m,l.M); },30);
  setTimeout(()=>{ clearInterval(id); r(m); },ms); });
// share of the display's canvas that isn't black (sampled every 7th pixel)
window.__lit=()=>{ const c=document.querySelector('.studio-stage canvas'); if(!c||!c.width) return 0; const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
  let n=0,t=0; for(let i=0;i<d.length;i+=28){ t++; if(d[i]+d[i+1]+d[i+2]>24) n++; } return n/t; };
// requestAnimationFrame calls, counted from now on
window.__rafCount=()=>{ if(!window.__raf0){ window.__raf0=window.requestAnimationFrame; window.requestAnimationFrame=function(cb){ window.__rafN=(window.__rafN||0)+1; return window.__raf0.call(window,cb); }; } window.__rafN=0; };
window.__gains=()=>({g:Player.els.map(e=>e._gain?e._gain.gain.value:null), v:Player.els.map(e=>e.volume), out:MareAudio.out?MareAudio.out.gain.value:null, cur:Player.cur});
"""
problems=[]
def check(label, ok, extra=''):
    print(('  ok      ' if ok else '  FAIL    ')+label+(f'  {extra}' if extra else ''))
    if not ok: problems.append(label)
close=lambda a,b,tol=0.02: abs(a-b)<=tol

async def login(pg):
    await pg.goto(B); await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')

async def computer(p, br):
    ctx=await br.new_context(viewport={'width':1280,'height':800}); await ctx.add_init_script(WAKE)
    pg=await ctx.new_page(); errs=[]
    pg.on('pageerror', lambda e: errs.append(str(e)))
    await login(pg); await pg.reload(); await pg.wait_for_selector('.shelf .card'); await pg.wait_for_timeout(1500)   # service worker in control
    E=pg.evaluate
    await E(HELP)
    print(f'== computer rules ({NAME}): volLocked', await E("Player.volLocked"), '| touch', await E("document.documentElement.classList.contains('touch')"))
    async def log(n=6): return await E(f"(store.get('playlog')||[]).slice(0,{n}).map(x=>x.why)")
    async def play(ids, i=0):
        await E("async ([ids,i])=>{ for(const a of new Set(ids.map(x=>'al'+x.split('_')[0].slice(2)))) await albumSongs(a); Player.repeat='off'; Player.playList(ids.map(x=>Songs.get(x)), i, {shuffle:false}); }", [ids, i])
        await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)
    RG=10**(-7/20)   # album al1: album gain -7 dB, levelling "auto" while listening to the album

    print('-- before Studio')
    get('__real?1')   # songs as long as their tags (47 s and more) until the section after closing: the display checks take a while
    await E("Prefs.set('crossfade',0); Prefs.set('rg','auto'); Player.setVolume(1)")
    await pg.goto(B+'#/album/al1'); await pg.wait_for_selector('.track'); await pg.click('.track >> nth=0')
    await pg.wait_for_function("!Player.audio.paused && Player.pos()>0.2", timeout=15000)
    check('nothing routed before Studio is opened', await E("!MareAudio.ctx && !MareAudio.on && Player.els.every(e=>!e._gain)"))
    v=await E("Player.audio.volume"); check('levelling on the player itself as before', close(v,RG,0.005), f'{v:.4f}')
    await pg.click('.player .p-now', button='right'); await pg.wait_for_timeout(300)
    k=await E("[...document.querySelectorAll('#menu:not([hidden]) [data-mi]')].map(x=>x.dataset.mi)")
    check('the playing song\'s menu has "Studio"', 'studio' in k, str(k)); await E("Menu.close()")
    await pg.click('.p-now'); await pg.wait_for_selector('#np:not([hidden])'); await pg.wait_for_timeout(500)
    check('Now Playing has the Studio button', await pg.locator('.np-studio').is_visible())
    await pg.screenshot(path=f'{SP}/r18-np-button.png')

    print('-- open from Now Playing')
    keys0=await E("Object.keys(window)")
    await pg.click('.np-studio')
    await pg.wait_for_selector('#studio'); await pg.wait_for_timeout(1500)
    st=await E("({state:MareAudio.ctx&&MareAudio.ctx.state, on:MareAudio.on, note:!document.querySelector('.studio-note').hidden, noteText:document.querySelector('.studio-note').textContent.trim(), display:!!window.Studio, fs:document.fullscreenElement===document.querySelector('#studio')})")
    print('   ', st)
    if not st['on']:
        check('the sound couldn\'t be started: Studio says so instead of showing meters', st['note'] and 'meters' in st['noteText'], st['noteText'])
        check('…and nothing was routed, the music plays on as before', await E("Player.els.every(e=>!e._gain) && !Player.audio.paused && Math.abs(Player.audio.volume-%f)<0.005" % RG))
        await pg.keyboard.press('Escape'); await pg.wait_for_timeout(400)
        check('Esc closes it', await E("!document.querySelector('#studio') && !document.documentElement.classList.contains('studio-on')"))
        print(f'   (this browser\'s Web Audio doesn\'t run here: the rest of the computer checks need it)')
        problems.append(f'{NAME}: AudioContext not running, graph checks skipped')
        await ctx.close(); return errs
    check('the sound path is on and running', st['state']=='running' and st['on'] and not st['note'])
    await pg.wait_for_function("window.Studio && Studio.debug().frames>20", timeout=8000)
    dbg=await E("Studio.debug()")
    check('the display (generated from the design) was loaded and runs', st['display'] and dbg['open'] and dbg['frames']>20 and not dbg['errors'],
          f"frames {dbg['frames']}, tap {dbg['how']}, fonts {dbg['fonts']}, errors {dbg['errors']}")
    check('it listens to Maré\'s music, not its own demo groove', bool(dbg['loud']) and dbg['loud']['mode']=='audio' and bool(dbg['how']) and await E("!document.querySelector('#bStart')"), str(dbg['how']))
    new=sorted(set(await E("Object.keys(window)"))-set(keys0))
    check('it leaves one global behind: window.Studio', new==['Studio'], f"{new}, removed after loading: {dbg['removedGlobals']}")
    css=await E("[...document.styleSheets].filter(s=>(s.href||'').includes('studio-display.css')).flatMap(s=>[...s.cssRules].map(r=>r.cssText.slice(0,60)))")
    check('its styles only reach inside Studio (or add fonts)', bool(css) and all(x.startswith('.studio .studio-stage') or x.startswith('@font-face') for x in css), str(css))
    await pg.wait_for_timeout(1500)
    lit=await E("__lit()")
    check('it draws (the canvas is lit)', lit>0.004, f'{lit*100:.1f}% of the canvas lit')
    print('    full screen granted:', st['fs'], '(else a layer over the whole window)')
    box=await E("(()=>{const r=document.querySelector('#studio').getBoundingClientRect(); return [r.left,r.top,r.width,r.height,innerWidth,innerHeight]})()")
    check('it covers the whole window (or screen)', box[0]<=0 and box[1]<=0 and box[2]>=box[4] and box[3]>=box[5], str(box))
    check('Maré\'s pages under it are hidden', await E("document.documentElement.classList.contains('studio-on') && getComputedStyle(document.querySelector('#app')).visibility==='hidden'"))
    check('the screen is kept awake (wake lock asked)', await E("window.__wake")>=1)
    g=await E("__gains()")
    check('the players stay at volume 1; levelling moved to the player\'s gain', all(x==1 for x in g['v']) and close(g['g'][g['cur']],RG,0.005) and close(g['out'],1,0.001), str(g))
    m=await E("__meas()"); lu=await E("__lufs()"); ld=await E("Studio.debug().loud")
    check('the music reaches the tap and the speakers', m['tap']>0.01 and m['out']>0.01, str(m))
    # The mock plays a 440 Hz sine on both channels: momentary loudness = -0.691 + 10 log10(2 x mean square) (K-weighting
    # adds ~0.1 dB at 440 Hz), and its peak is the rms x 1.414.
    want=-0.691+10*math.log10(2*m['tap']**2) if m['tap']>0 else -200; tpw=20*math.log10(m['tap']*math.sqrt(2)) if m['tap']>0 else -200
    check('the display\'s loudness is what the tap carries (momentary, LUFS)', abs(lu-want)<1.5, f'display {lu:.1f}, expected {want:.1f} LUFS (tap rms {m["tap"]:.4f})')
    okI=isinstance(ld['I'],(int,float)) and isinstance(ld['tpMax'],(int,float)) and abs(ld['I']-want)<2 and abs(ld['tpMax']-tpw)<1.5
    check('…its integrated loudness and true peak are plausible', okI, f"I {ld['I']} LUFS, true peak {ld['tpMax']} dBTP (expected ~{want:.1f} / ~{tpw:.1f})")
    await pg.screenshot(path=f'{SP}/r18-studio.png')
    fps=await E("new Promise((r)=>{ const f0=Studio.debug().frames, t0=performance.now(); setTimeout(()=>r((Studio.debug().frames-f0)*1000/(performance.now()-t0)),1000); })")
    print(f'    display: {fps:.0f} frames a second here, {await E("Studio.debug().frameMs"):.1f} ms of work per frame')
    inf=await E("StudioHost.info()")
    await pg.wait_for_function("StudioHost.info() && StudioHost.info().tint", timeout=5000)
    inf=await E("StudioHost.info()")
    pq=await E("document.querySelector('.p-quality').textContent.trim()")
    okinfo=(inf['id']=='so1_1' and inf['title'] and inf['artist']=='The Northern Lights' and inf['album']=='Night Drive' and inf['year']==1979
            and inf['bits']==24 and inf['rate']==96000 and inf['quality']==pq and inf['playing'] and inf['dur']>0 and inf['pos']>0
            and 'getCoverArt' in inf['cover'] and 'size=600' in inf['cover'] and len(inf['tint'])==7 and inf['tint'].startswith('#'))
    check('song info: title, artist, album, year, bits/rate, quality as the player bar, dur/pos, cover (600), tint', okinfo, json.dumps({k:inf[k] for k in inf if k!='cover'}))
    await E("Player.toggle()"); await pg.wait_for_timeout(600)
    ld=await E("Studio.debug().loud"); m=await E("__meas(400)")
    check('paused: the level falls to nothing', (ld['rmsL'] is None or ld['rmsL']<-90) and m['tap']<1e-4, f"{ld['rmsL']} {m}")
    check('song info says paused', not (await E("StudioHost.info().playing")))
    await E("Player.toggle()"); await pg.wait_for_timeout(700)
    check('playing again: it moves again', (await E("__lufs(900)"))>-60)

    print('-- volume bar with the sound path')
    m1=await E("__meas()")
    await E("(()=>{const v=document.querySelector('.player .volume'); v.value=25; v.dispatchEvent(new Event('input'))})()"); await pg.wait_for_timeout(200)
    m2=await E("__meas()"); g=await E("__gains()")
    r=m2['out']/m2['tap'] if m2['tap'] else 0
    check('the volume bar sets the volume gain, the players stay at 1', close(g['out'],0.25,0.001) and all(x==1 for x in g['v']), str(g))
    # (the tap is only compared roughly: a song change or WebKit's chunked delivery can fall inside one of the windows)
    check('after the volume the music is 1/4 as loud; before it (the meters) not turned down', close(r,0.25,0.03) and m2['tap']>m1['tap']*0.5,f'ratio {r:.3f} tap {m1["tap"]:.4f}→{m2["tap"]:.4f}')
    await E("(()=>{const v=document.querySelector('.player .volume'); v.value=100; v.dispatchEvent(new Event('input'))})()")

    print('-- cursor, close with Esc')
    await pg.mouse.move(600,400); await pg.wait_for_timeout(300)
    check('the pointer shows after a move', not await E("document.querySelector('#studio').classList.contains('still')"))
    await pg.wait_for_timeout(3300)
    check('…and hides after 3 s still', await E("document.querySelector('#studio').classList.contains('still') && getComputedStyle(document.querySelector('#studio')).cursor==='none'"))
    await pg.mouse.move(620,420); await pg.wait_for_timeout(200)
    check('moving shows it again', not await E("document.querySelector('#studio').classList.contains('still')"))
    fr=await E("Studio.debug().frames"); await E("__rafCount()")
    await pg.keyboard.press('Escape'); await pg.wait_for_timeout(500)
    check('Esc closes Studio', await E("!document.querySelector('#studio') && !document.documentElement.classList.contains('studio-on') && !document.fullscreenElement"))
    dbg=await E("Studio.debug()"); await E("window.__rafN=0"); await pg.wait_for_timeout(1000); raf=await E("window.__rafN")
    check('the display was told to close: no animation frame runs any more, its tap is taken apart', fr>0 and not dbg['open'] and dbg['frames']==0 and dbg['how'] is None and raf==0
          and await E("Studio.debug().frames")==0, f"requestAnimationFrame calls in the second after closing: {raf}, frames {dbg['frames']}, tap {dbg['how']}")
    check('the wake lock was let go', await E("window.__wakeOff")>=1)
    check('Now Playing is still open under it (Esc didn\'t also close it)', await E("!document.querySelector('#np').hidden"))
    check('the music plays on through the sound path', await E("!Player.audio.paused && MareAudio.on && MareAudio.ctx.state==='running'") and (await E("__meas()"))['out']>0.01)

    print('-- after closing: next, previous, seek, quality')
    get('__real?0')   # back to the mock's 8 s songs (the crossfade below jumps near their end)
    i0=await E("Player.index"); await E("Player.next()")
    await pg.wait_for_function(f"Player.index==={i0+1} && !Player.audio.paused && Player.pos()>0.3", timeout=8000)
    m=await E("__meas()"); g=await E("__gains()")
    check('next: plays, heard, players at 1, levelling on its gain', m['out']>0.01 and all(x==1 for x in g['v']) and close(g['g'][g['cur']],RG,0.005), f'{m} {g}')
    await E("Player.prev()"); await pg.wait_for_function(f"Player.index==={i0} && !Player.audio.paused && Player.pos()>0.3", timeout=8000)
    check('previous: plays and is heard', (await E("__meas()"))['out']>0.01)
    p=await E("(async()=>{ const p0=Player.pos(); Player.seek(5); await new Promise(r=>setTimeout(r,250)); return [p0, Player.pos()]; })()")
    heard=(await E("__meas(300)"))['out']>0.01
    if WEBKIT and p[0]<4 and 6<=p[1]<7 and heard:
        # WebKit for Linux (GStreamer) only: through Web Audio, the reported position runs ~1.3 s ahead right after a seek,
        # then moves at normal speed (measured: without the sound path it doesn't). Safari on a Mac uses another engine.
        print(f'  NOTE    seek: jumps and is heard, position reported ~1.3 s ahead (WebKit for Linux through Web Audio)  {p[0]:.2f} → {p[1]:.2f}')
    else: check('seek: jumps and is heard', p[0]<4 and 5<=p[1]<6 and heard, f'{p[0]:.2f} → {p[1]:.2f}')
    await E("Player.setQuality('opus128')"); await pg.wait_for_timeout(1200)
    st=await E("({src:Player.audio.getAttribute('src'), paused:Player.audio.paused, v:Player.audio.volume})"); m=await E("__meas()")
    check('quality change: the converted stream plays through the sound path', 'format=opus' in st['src'] and not st['paused'] and st['v']==1 and m['out']>0.01, f'{st["paused"]} {m}')
    await E("Player.setQuality('original')"); await pg.wait_for_timeout(800)

    print('-- crossfade through the gains')
    await E("Prefs.set('crossfade',3); Prefs.set('rg','off')")
    await play(['so0_1','so2_1'])
    await E("""()=>{ window.__fadeLog=[]; const t0=performance.now(); clearInterval(window.__fl); window.__fl=setInterval(()=>{ const g=__gains();
        window.__fadeLog.push({t:performance.now()-t0, a:g.g[0], b:g.g[1], va:g.v[0], vb:g.v[1], cur:g.cur, fading:!!Player.fade, i:Player.index}); },50); }""")
    await E("Player.audio.currentTime = 4.2")
    await pg.wait_for_function("Player.index===1 && !Player.fade", timeout=10000); await pg.wait_for_timeout(300)
    fl=await E("clearInterval(window.__fl), window.__fadeLog")
    mid=[x for x in fl if x['fading'] and x['a'] is not None and 0.15<min(x['a'],x['b'])]
    eqp=all(close(x['a']**2+x['b']**2,1,0.12) for x in mid)
    end=fl[-1]; new=end['a'] if end['cur']==0 else end['b']
    check('crossfade: both gains blend (equal power) and the new song ends at full gain', len(mid)>=5 and eqp and close(new,1,0.001) and all(x['va']==1 and x['vb']==1 for x in fl),
          f'{len(mid)} blended samples, e.g. {[(round(x["a"],2),round(x["b"],2)) for x in mid[::max(1,len(mid)//4)]]}, end {new}')
    check('crossfade: the old player stopped afterwards', await E("Player.spare.paused"))
    await E("Prefs.set('crossfade',0); Prefs.set('rg','auto')")

    print('-- sleep timer fade through the gains')
    await play(['so1_3','so1_4','so1_5'])
    await E("Sleep.set(15)"); await E("Sleep.at=Date.now()+5000; Sleep.check()"); await pg.wait_for_timeout(150)
    g=await E("__gains()"); f=await E("Sleep.factor()"); want=await E("Player.gainFor(Player.audio)")*f
    check('half way into the fade: the player\'s gain = levelling × fade, player at 1', close(g['g'][g['cur']],want,0.03) and g['v'][g['cur']]==1 and 0.1<f<0.5, f'gain {g["g"][g["cur"]]:.3f} want {want:.3f} (fade {f:.2f})')
    await E("Sleep.at=Date.now()+1200")
    await pg.wait_for_function("Player.audio.paused && !Sleep.mode", timeout=6000)
    check('the timer stops the music', await E("Player.audio.paused"), str(await log(2)))
    g=await E("__gains()"); check('after it: the gain is back to the levelling alone', close(g['g'][g['cur']], await E("Player.gainFor(Player.audio)"), 0.005), str(g))
    await E("Player.toggle()"); await pg.wait_for_timeout(800)

    print('-- downloads and saved-ahead copies through the sound path')
    await E("fetch('/__real?1')")   # a download shorter than its song counts as half a song (1.10.1)
    await E("Offline.download('album','al2')")
    await pg.wait_for_function("Offline.has('album:al2') && !Offline.jobs.size", timeout=30000)
    await E("fetch('/__real?0')")
    await E("Prefs.set('dlQuality','original')")   # the mock's songs are shorter than their tags: a converted copy would be refused as cut
    await play(['so2_2'])
    st=await E("({src:Player.audio.getAttribute('src'), v:Player.audio.volume})"); m=await E("__meas()")
    check('a downloaded song plays from the device through the sound path', st['src'].startswith('/offline/song/') and m['out']>0.01 and st['v']==1, f'{st} {m}')
    await play(['so3_1','so3_2','so3_3'])
    ids=[]
    for _ in range(120):
        ids=await E("Ahead.list().map(k=>k.split('/').pop())")
        if [x for x in ids if x.startswith('so3_')]: break
        await pg.wait_for_timeout(250)
    sid=next((x for x in ids if x.startswith('so3_')), None)
    if sid:
        get('__down?1'); await E("Offline.setOffline(true)")
        await E("(id)=>{ Player.preId=null; Player.playList([Songs.get(id)],0,{shuffle:false}); }", sid); await pg.wait_for_timeout(1500)
        st=await E("(id)=>({src:Player.audio.getAttribute('src'), paused:Player.audio.paused, off:Offline.offline, local:Offline.localUrl(id), has:Ahead.has(id), ctl:!!navigator.serviceWorker.controller})", sid); m=await E("__meas()")
        check('a saved-ahead copy plays (offline) through the sound path', st['src'].startswith('/ahead/') and not st['paused'] and m['out']>0.01, f'{st} {m}')
        get('__down?0'); await E("Offline.setOffline(false)")
    else: check('a copy was saved ahead to try', False, str(ids))
    await E("Prefs.set('dlQuality','high')")

    print('-- open again: the S key, the menu, the close button')
    await play(['so1_1','so1_2'])
    await pg.keyboard.press('s'); await pg.wait_for_selector('#studio'); await pg.wait_for_timeout(1200)
    check('S opens Studio again (same sound path), the meters move', await E("Studio.debug().frames>5 && Player.els.every(e=>e._gain)") and (await E("__lufs(900)"))>-60)
    await pg.keyboard.press('s'); await pg.wait_for_timeout(400)
    check('S closes it', await E("!document.querySelector('#studio')"))
    await E("UI.closeNP && UI.closeNP()"); await pg.wait_for_timeout(500)
    await pg.click('.player .p-now', button='right', force=True); await pg.wait_for_timeout(300)
    await pg.click('#menu [data-mi=studio]'); await pg.wait_for_selector('#studio'); await pg.wait_for_timeout(1000)
    check('"Studio" in the song menu opens it', await E("Studio.debug().frames>5"))
    await pg.mouse.move(700,300); await pg.wait_for_timeout(200)
    await pg.click('.studio-close'); await pg.wait_for_timeout(400)
    check('the close button closes it', await E("!document.querySelector('#studio') && !Player.audio.paused"))
    check('no page errors', not errs, str(errs[:3]))
    await ctx.close(); return errs

async def phoneish(p, br, kind):
    opts=phone(p, 390, 844)
    try: ctx=await br.new_context(**opts)
    except Exception:
        opts.pop('is_mobile', None); ctx=await br.new_context(**opts)   # Firefox has no "mobile" mode
    if kind=='iphone': await ctx.add_init_script(IPHONE)
    await ctx.add_init_script(WAKE)
    pg=await ctx.new_page(); E=pg.evaluate
    await login(pg); await pg.reload(); await pg.wait_for_selector('.shelf .card'); await pg.wait_for_timeout(800)
    vl=await E("Player.volLocked"); touch=await E("document.documentElement.classList.contains('touch')")
    print(f'== {kind} ({NAME}): volLocked {vl} | touch {touch}')
    if kind=='touch' and (vl or not touch):
        print('   (this browser doesn\'t report a touch screen here: skipped)'); await ctx.close(); return
    await pg.goto(B+'#/album/al1'); await pg.wait_for_selector('.track'); await pg.click('.track >> nth=0'); await pg.wait_for_timeout(1200)
    await E("UI.openNP('art')"); await pg.wait_for_timeout(600)
    check(f'{kind}: no Studio button in Now Playing', await pg.locator('.np-studio').count()==1 and not await pg.locator('.np-studio').is_visible())
    await E("actions['menu-current'](document.querySelector('.np-more-big'))"); await pg.wait_for_timeout(300)
    k=await E("[...document.querySelectorAll('#menu:not([hidden]) [data-mi]')].map(x=>x.dataset.mi)")
    check(f'{kind}: no "Studio" in the song menu', bool(k) and 'studio' not in k, str(k)); await E("Menu.close()")
    await E("UI.closeNP()"); await pg.wait_for_timeout(500)
    await pg.keyboard.press('s'); await E("actions.studio()"); await pg.wait_for_timeout(500)
    check(f'{kind}: neither S nor the action opens it; no sound path is ever made', await E("!document.querySelector('#studio') && !MareAudio.ctx && Player.els.every(e=>!e._gain) && window.__wake===0"))
    check(f'{kind}: the display is never even fetched', await E("!window.Studio && !performance.getEntriesByType('resource').some(e=>/studio-display/.test(e.name))"))
    await ctx.close()

async def main():
    mock=None
    try: urlopen(B, timeout=2).read()
    except Exception:
        root=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','app')
        mock=subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),'mock_server.py'), root], env=dict(os.environ, MARE_MOCK_PORT=str(PORT)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try: urlopen(B, timeout=1).read(); break
            except Exception: time.sleep(0.2)
    try:
        async with async_playwright() as p:
            # WebKit for Linux only runs Web Audio with a sound server, which browser.py keeps from it (its players' clocks stop
            # with PulseAudio's null sink). STUDIO_WEBKIT_PULSE=1 lets it reach PulseAudio, to test the sound path in WebKit.
            br=await (p.webkit.launch() if WEBKIT and os.environ.get('STUDIO_WEBKIT_PULSE') else launch(p, args=['--autoplay-policy=no-user-gesture-required']))
            await computer(p, br)
            await phoneish(p, br, 'iphone')
            await phoneish(p, br, 'touch')
            await br.close()
    finally:
        if mock: mock.terminate()
    print('RESULT:', 'all ok' if not problems else f'{len(problems)} PROBLEM(S): '+'; '.join(problems))
asyncio.run(main())
