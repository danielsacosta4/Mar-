# 1.9.0: the server looks up where the artists are from, once for every device.
# Part 1 runs the job itself (build/mare-geo.py) against the mock Navidrome and MusicBrainz, in a scratch folder.
# Part 2 opens Maré with the job's file served as /geo.json: the globe must be complete at once and ask MusicBrainz
# nothing from the browser; and without that file, everything must be as before.
import asyncio, sys, os, json, hashlib, subprocess, tempfile, shutil
from urllib.request import urlopen
from urllib.parse import quote
from playwright.async_api import async_playwright
from browser import launch, phone, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')
HERE=os.path.dirname(os.path.abspath(__file__)); JOB=os.path.join(HERE,'..','build','mare-geo.py')
get=lambda path: json.loads(urlopen(B+path).read())
mbcount=lambda: len([x for x in get('__log') if x.startswith('MB ')])
async def login(pg):
    await pg.goto(B); await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')
async def main():
    problems=[]
    def check(label, ok, extra=''):
        print(('  ok      ' if ok else '  PROBLEM ')+label+(f'  {extra}' if extra else ''))
        if not ok: problems.append(label)
    R=tempfile.mkdtemp(prefix='mare-geo-'); OUT=os.path.join(R,'var/lib/mare/geo/geo.json'); os.makedirs(os.path.join(R,'etc'))
    def setup(token=None):
        open(os.path.join(R,'etc/mare.conf'),'w').write('NAVIDROME=%s\nMARE_VERSION=1.9.0\n' % B.rstrip('/'))
        open(os.path.join(R,'etc/mare-navidrome'),'w').write('NAV_USER=demo\nNAV_SALT=abc\nNAV_TOKEN=%s\n' % (token or hashlib.md5(b'secretabc').hexdigest()))
    def run():
        return subprocess.run([sys.executable, JOB], env=dict(os.environ, MARE_ROOT=R, MARE_MB=B+'mb', MARE_MB_GAP='0.02'), capture_output=True, text=True, timeout=120)
    read=lambda: json.load(open(OUT, encoding='utf-8'))
    WANT_A={"ar1":"PT","ar2":"NO","ar3":"PT","ar4":"US","ar5":"-"}
    WANT_P={"ar1":["c","Lisboa","area-lx"],"ar2":0,"ar3":["r","Algarve","area-alg"],"ar4":["c","Chicago","area-city"]}
    try:
        get('__geo?'); get('__mbbusy?0')
        print('== the job')
        os.remove(os.path.join(R,'etc/mare.conf')) if os.path.exists(os.path.join(R,'etc/mare.conf')) else None
        r=run(); check('no login saved: it does nothing and writes nothing', r.returncode==0 and not os.path.exists(OUT), r.stderr[:120])
        setup(); get('__mbbusy?1'); r=run(); d=read()
        check('MusicBrainz busy: nothing is recorded as "not found", the run says it will carry on', d['a']=={} and d['state']=='working' and d['pending']==5 and 'slow down' in d['note'], json.dumps(d)[:160])
        get('__mbbusy?0'); r=run(); d=read()
        check('countries: the same as the browser finds for these artists', d['a']==WANT_A, json.dumps(d['a']))
        check('towns and regions too', d['p']==WANT_P, json.dumps(d['p'], ensure_ascii=False))
        check('it says of itself: 5 artists, none waiting, finished', d['total']==5 and d['pending']==0 and d['state']=='ok' and d['note']=='' and d['v']==1 and len(d['at'])==20, str({k:d[k] for k in ('total','pending','state','at')}))
        n=mbcount(); r=run()
        check('a second run asks MusicBrainz nothing', mbcount()==n and read()['a']==WANT_A)
        d=read(); d['t']['ar5']-=31; json.dump(d, open(OUT,'w')); n=mbcount(); r=run()
        check('an artist that wasn\'t found is asked about again after a month, and only that one', 0<mbcount()-n<=2 and read()['a']==WANT_A, f'{mbcount()-n} questions')
        d=read(); d['a']['gone']='FR'; d['p']['gone']=0; d['p'].pop('ar1'); json.dump(d, open(OUT,'w')); n=mbcount(); r=run(); d=read()
        check('an artist no longer in the library is dropped; a missing town is filled in', 'gone' not in d['a'] and d['p']==WANT_P and mbcount()-n==1, f'{mbcount()-n} questions')
        setup(token='wrong'); r=run(); d=read()
        check('a refused login is reported, and what was found before is kept', d['state']=='failed' and 'refused the login' in d['note'] and d['a']==WANT_A, d['note'])
        open(os.path.join(R,'etc/mare.conf'),'w').write('NAVIDROME=http://127.0.0.1:9\nMARE_VERSION=1.9.0\n'); r=run(); d=read()
        check('Navidrome not answering is reported the same way', d['state']=='failed' and 'did not answer' in d['note'] and d['a']==WANT_A, d['note'])
        setup(); run(); good=json.dumps(read())
        check('with the login right again, the next run clears the failure', read()['state']=='ok')
        check('the file is readable by the web server and has no leftover temporary file', oct(os.stat(OUT).st_mode)[-3:]=='644' and os.listdir(os.path.dirname(OUT))==['geo.json'])

        print('== the app, reading the server\'s file')
        async with async_playwright() as p:
            br=await launch(p); errs=[]
            F=os.path.join(R,'served.json')
            def serve(obj): open(F,'w').write(obj if isinstance(obj,str) else json.dumps(obj)); get('__geo?'+quote(F))
            serve(good)
            ctx=await br.new_context(viewport={'width':1300,'height':900}); pg=await ctx.new_page()
            pg.on('pageerror', lambda e: errs.append(f'PAGEERR: {e}'))
            await login(pg); n=mbcount()
            await pg.goto(B+'#/collection'); await pg.wait_for_selector('.atlas .globe', timeout=20000)
            await pg.wait_for_function("/Looked up by your Maré server/.test(((document.querySelector('.atlas-note')||{}).textContent||''))", timeout=15000)
            note=(await pg.text_content('.atlas-note')).strip(); rows=await pg.eval_on_selector_all('.atlas-row', "e=>e.map(x=>x.querySelector('.atlas-name').textContent+' '+x.querySelector('.atlas-count').textContent)")
            check('a fresh browser shows the finished globe at once', note.startswith('3 countries · 4 artists placed · 1 not found on MusicBrainz. Looked up by your Maré server for all your devices (last run') and rows[:3]==['Portugal 2','Norway 1','United States 1'], f'{note[:120]} | {rows}')
            await pg.wait_for_timeout(1200)
            check('and asks MusicBrainz nothing itself', mbcount()==n and not await pg.evaluate("Geo.running"), f'{mbcount()-n} questions')
            check('the town count comes from the server too', (await pg.text_content('.atlas-places')).strip()=='MusicBrainz knows the town for 2 of 4 placed artists, and only the region for 1 more.')
            await pg.click('.atlas-row[data-c="-"]'); await pg.wait_for_timeout(300)
            check('no "Try them again" here: the server asks again monthly', await pg.locator('[data-act="atlas-retry"]').count()==0 and 'once a month' in await pg.text_content('.atlas-sel'))
            await pg.screenshot(path=f'{SP}/r13-globe-server.png')
            await pg.goto(B+'#/settings'); await pg.wait_for_function("/Maré server/.test(((document.querySelector('.geo-line')||{}).textContent||''))", timeout=10000)
            check('Settings says who does the lookups', (await pg.text_content('.geo-line')).startswith('Done by your Maré server for all your devices: 5 of 5 artists. Last run '), await pg.text_content('.geo-line'))
            await ctx.close()

            # the server is partway through: the page says so and follows along by itself
            serve({"v":1,"a":{"ar1":"PT","ar2":"NO"},"p":{"ar1":["c","Lisboa","area-lx"],"ar2":0},"areas":{},"t":{},"total":5,"pending":3,"state":"working","note":"","at":"2026-12-05T10:00:00Z"})
            ctx=await br.new_context(**phone(p, 390, 844)); pg=await ctx.new_page(); pg.on('pageerror', lambda e: errs.append(f'PAGEERR: {e}'))
            await login(pg); await pg.evaluate("Atlas.pollMs=400"); n=mbcount()
            await pg.goto(B+'#/collection'); await pg.wait_for_selector('.atlas .globe', timeout=20000)
            await pg.wait_for_function("/Your Maré server is finding out/.test(((document.querySelector('.atlas-note')||{}).textContent||''))", timeout=15000)
            note=(await pg.text_content('.atlas-note')).strip()
            check('phone, server still working: "2 of 5 so far", and the phone asks nothing', '2 of 5 so far' in note and mbcount()==n, note[:110])
            serve(good)
            await pg.wait_for_function("/Looked up by your Maré server/.test(((document.querySelector('.atlas-note')||{}).textContent||''))", timeout=10000)
            check('when the server finishes, the open page follows without a reload', (await pg.text_content('.atlas-note')).strip().startswith('3 countries · 4 artists placed'))
            await ctx.close()

            # this browser had done its own lookups before; the server has only started
            serve({"v":1,"a":{"ar1":"PT"},"p":{"ar1":["c","Lisboa","area-lx"]},"areas":{},"t":{},"total":5,"pending":4,"state":"working","note":"","at":"2026-12-05T10:00:00Z"})
            ctx=await br.new_context(viewport={'width':1300,'height':900}); pg=await ctx.new_page(); pg.on('pageerror', lambda e: errs.append(f'PAGEERR: {e}'))
            await login(pg)
            await pg.evaluate("localStorage.setItem('mare.geo', JSON.stringify({v:1,a:{ar1:'PT',ar2:'NO',ar3:'PT',ar4:'US',ar5:'-'},areas:{},p:{ar1:0,ar2:0,ar3:0,ar4:0}})); Geo.d=null")
            await pg.goto(B+'#/collection'); await pg.wait_for_selector('.atlas .globe', timeout=20000); await pg.wait_for_function("document.querySelectorAll('.atlas-row').length>=3", timeout=10000)
            rows=await pg.eval_on_selector_all('.atlas-row', "e=>e.map(x=>x.querySelector('.atlas-name').textContent+' '+x.querySelector('.atlas-count').textContent)")
            check('what this browser had found itself fills the gaps until the server is through', rows[:3]==['Portugal 2','Norway 1','United States 1'] and await pg.evaluate("Geo.data().p.ar1[1]")=='Lisboa', str(rows))
            # the server's login stopped working
            serve({**json.loads(good), "state":"failed", "note":"Navidrome refused the login \"demo\": Wrong username or password."})
            await pg.goto(B+'#/home'); await pg.goto(B+'#/collection'); await pg.wait_for_selector('.atlas .globe'); await pg.wait_for_function("/couldn't do its lookups/.test(((document.querySelector('.atlas-note')||{}).textContent||''))", timeout=10000)
            check('a failed run on the server is said plainly, with what it found before still shown', 'refused the login' in await pg.text_content('.atlas-note') and await pg.locator('.atlas-row').count()>=3)
            await pg.goto(B+'#/settings'); await pg.wait_for_function("/last run failed/.test(((document.querySelector('.geo-line')||{}).textContent||''))", timeout=10000)
            check('Settings says it too', 'refused the login' in await pg.text_content('.geo-line'))
            # the lookups are switched off on the server: this browser carries on by itself, as before 1.9.0
            get('__geo?'); await pg.evaluate("MB.gap=30; localStorage.removeItem('mare.geo'); Geo.d=null; Geo.server=null"); n=mbcount()
            await pg.goto(B+'#/home'); await pg.goto(B+'#/collection'); await pg.wait_for_selector('.atlas .globe')
            await pg.wait_for_function("!Geo.running && /placed/.test(((document.querySelector('.atlas-note')||{}).textContent||''))", timeout=30000)
            note=(await pg.text_content('.atlas-note')).strip()
            check('no file on the server: the browser does its own lookups as before', mbcount()-n>=5 and note.startswith('3 countries · 4 artists placed · 1 not found on MusicBrainz. Drag the globe') and await pg.evaluate("Geo.server")==False, f'{mbcount()-n} questions | {note[:90]}')
            await pg.goto(B+'#/settings'); await pg.wait_for_function("/each browser/.test(((document.querySelector('.geo-line')||{}).textContent||''))", timeout=10000)
            check('and Settings explains how to hand it to the server', 'Navidrome login' in await pg.text_content('.geo-line'))
            await ctx.close()
            if errs: problems.append('page errors: '+'; '.join(errs[:3]))
            await br.close()
        print('RESULT:', 'OK' if not problems else 'PROBLEMS: '+' | '.join(problems))
    finally:
        get('__geo?'); get('__mbbusy?0'); shutil.rmtree(R, ignore_errors=True)
asyncio.run(main())
