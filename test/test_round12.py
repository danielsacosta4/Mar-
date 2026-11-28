# 1.8.5: the globe zooms into the picked country. Countries are placed by hand (no lookups): Portugal, the USA,
# France, Brazil and Malta, which is too small for the whole-globe map and only exists on the detailed one.
import asyncio, sys, os, json
from urllib.request import urlopen
from playwright.async_api import async_playwright
from browser import launch, phone, NAME
SP=sys.argv[1] if len(sys.argv)>1 else 'test-output'; os.makedirs(SP, exist_ok=True); B=os.environ.get('MARE_URL','http://127.0.0.1:8765/')
GEO={"v":1,"a":{"ar1":"PT","ar2":"US","ar3":"FR","ar4":"MT","ar5":"BR"},"areas":{},"p":{"ar1":0,"ar2":0,"ar3":0,"ar4":0,"ar5":0}}
STATE="""(code)=>{ const el=document.querySelector(`.gl-c[data-c="${code}"]`), g=document.querySelector('.globe').getBoundingClientRect(), r=el.getBoundingClientRect();
  const w=Math.max(0,Math.min(r.right,g.right)-Math.max(r.left,g.left)), h=Math.max(0,Math.min(r.bottom,g.bottom)-Math.max(r.top,g.top));
  return { zoom:+Atlas.zoom.toFixed(2), fine:Atlas.fine, fill:+(Math.max(w,h)/g.width).toFixed(2), off:+(Math.hypot((r.left+r.right)/2-(g.left+g.right)/2,(r.top+r.bottom)/2-(g.top+g.bottom)/2)/g.width).toFixed(2),
    points:(el.getAttribute('d').match(/[ML]/g)||[]).length, out:!document.querySelector('.atlas-out').hidden, zoomed:document.querySelector('.globe').classList.contains('zoomed'), sel:(document.querySelector('.atlas-sel h3')||{}).textContent } }"""
async def login(pg):
    await pg.goto(B); await pg.fill('input[name=user]','demo'); await pg.fill('input[name=pass]','secret'); await pg.click('button[type=submit]')
    await pg.wait_for_selector('.sheet'); await pg.click('[data-close]'); await pg.wait_for_selector('.shelf .card')
async def main():
    problems=[]
    def check(label, ok, extra=''):
        print(('  ok      ' if ok else '  PROBLEM ')+label+(f'  {extra}' if extra else ''))
        if not ok: problems.append(label)
    async with async_playwright() as p:
        br=await launch(p); errs=[]
        async def open_globe(ctx, block_detail=False):
            pg=await ctx.new_page(); pg.on('pageerror', lambda e: errs.append(f'PAGEERR: {e}'))
            if block_detail: await pg.route('**/globe-lib-50.js*', lambda r: r.abort())
            await login(pg); await pg.evaluate(f"localStorage.setItem('mare.geo', {json.dumps(json.dumps(GEO))}); Geo.d=null")
            await pg.goto(B+'#/collection'); await pg.wait_for_selector('.atlas .globe', timeout=20000); await pg.wait_for_timeout(900)
            await pg.evaluate("document.querySelector('.atlas').scrollIntoView()"); await pg.wait_for_timeout(300)
            return pg
        async def settled(pg, want_fine=True):
            await pg.wait_for_function("!Atlas.flying", timeout=8000)
            if want_fine: await pg.wait_for_function("Atlas.fine", timeout=8000)
            await pg.wait_for_timeout(150)
        print('== computer')
        ctx=await br.new_context(viewport={'width':1300,'height':900}); pg=await open_globe(ctx)
        s0=await pg.evaluate(STATE,'PT')
        check('opens on the whole globe, no "Whole globe" button', s0['zoom']==1 and not s0['out'] and not s0['zoomed'] and not await pg.evaluate("!!window.MareGlobe50"), str(s0))
        await pg.click('.atlas-row[data-c="PT"]'); await settled(pg); s=await pg.evaluate(STATE,'PT')
        check('picking Portugal from the list zooms in on it', s['zoom']>8 and 0.5<=s['fill']<=0.9 and s['off']<0.12 and s['zoomed'] and s['out'] and s['sel']=='Portugal', str(s))
        check('and it is drawn from the detailed map (many more points than the coarse outline)', s['fine'] and s['points']>4*max(1,s0['points']), f"{s0['points']} -> {s['points']} points")
        await pg.locator('.atlas-globe').screenshot(path=f'{SP}/r12-portugal.png')
        # drag: the map follows the pointer
        g=await pg.locator('.globe').bounding_box(); cx=g['x']+g['width']/2; cy=g['y']+g['height']/2
        b0=await pg.locator('.gl-c[data-c="PT"]').bounding_box()
        await pg.mouse.move(cx,cy); await pg.mouse.down(); await pg.mouse.move(cx+60,cy+40,steps=6); await pg.mouse.up(); await settled(pg)
        b1=await pg.locator('.gl-c[data-c="PT"]').bounding_box(); dx=round(b1['x']-b0['x']); dy=round(b1['y']-b0['y'])
        check('dragging while zoomed moves the map with the pointer, both ways', 45<=dx<=75 and 28<=dy<=52, f'moved {dx},{dy} for a drag of 60,40')
        await pg.click('.atlas-row[data-c="US"]'); await settled(pg); s=await pg.evaluate(STATE,'US')
        check('the USA: its main part fills the frame (not centred between Alaska and Hawaii)', 1.5<s['zoom']<3.5 and s['fill']>=0.6 and s['sel']=='United States', str(s))
        await pg.locator('.atlas-globe').screenshot(path=f'{SP}/r12-usa.png')
        await pg.click('.atlas-row[data-c="FR"]'); await settled(pg); s=await pg.evaluate(STATE,'FR')
        check('France: flies straight there, to the mainland (not Guiana)', s['zoom']>5 and await pg.evaluate("Atlas.rot[0]<0 && Atlas.rot[0]>-10 && Atlas.rot[1]<-40"), f"{s} rot {await pg.evaluate('Atlas.rot.map(Math.round)')}")
        await pg.click('.atlas-row[data-c="MT"]'); await settled(pg); s=await pg.evaluate(STATE,'MT')
        check('Malta (only on the detailed map) can be picked and is drawn', s['zoom']>20 and s['points']>5 and s['fill']>0.04 and s['off']<0.15 and s['sel']=='Malta', str(s))
        await pg.locator('.atlas-globe').screenshot(path=f'{SP}/r12-malta.png')
        await pg.click('.atlas-out'); await settled(pg, False); s=await pg.evaluate(STATE,'PT')
        check('"Whole globe" goes back out', s['zoom']==1 and not s['out'] and not s['zoomed'], str(s))
        rim=await pg.evaluate("+document.querySelector('.gl-rim').getAttribute('r')===Atlas.R")
        check('the rim of the globe is back', rim)
        # click a shaded country on the globe itself, then Esc
        # a point that really is on Brazil (near the edge of the globe the middle of its box can be sea)
        pt=await pg.evaluate("""()=>{ const el=document.querySelector('.gl-c[data-c="BR"]'), r=el.getBoundingClientRect();
          for(let i=1;i<10;i++) for(let j=1;j<10;j++){ const x=r.left+r.width*i/10, y=r.top+r.height*j/10; if(document.elementFromPoint(x,y)===el) return [x,y]; } return null }""")
        print('  Brazil on the whole globe: a point on it', pt and [round(pt[0]),round(pt[1])], '| globe faces', await pg.evaluate("Atlas.rot.map(Math.round)"))
        await pg.mouse.click(pt[0], pt[1]); await settled(pg); s=await pg.evaluate(STATE,'BR')
        check('a click on Brazil on the globe zooms to it', s['zoom']>1.5 and s['sel']=='Brazil', str(s))
        await pg.keyboard.press('Escape'); await settled(pg, False)
        check('Esc goes back out', await pg.evaluate("Atlas.zoom")==1)
        await pg.goto(B+'#/home'); await pg.goto(B+'#/collection'); await pg.wait_for_selector('.atlas .globe'); await pg.wait_for_timeout(600)
        check('coming back to Collection starts on the whole globe', await pg.evaluate("Atlas.zoom")==1 and await pg.locator('.atlas-out').is_hidden())
        await ctx.close()

        print("== the detailed map can not be fetched")
        ctx=await br.new_context(viewport={'width':1300,'height':900}, service_workers='block'); pg=await open_globe(ctx, block_detail=True)
        await pg.click('.atlas-row[data-c="PT"]'); await settled(pg, False); await pg.wait_for_timeout(500); s=await pg.evaluate(STATE,'PT')
        check('zoom still works, on the coarse map', s['zoom']>8 and 0.4<=s['fill']<=0.95 and not s['fine'] and s['points']>3, str(s))
        await pg.click('.atlas-out'); await settled(pg, False)
        check('and back out', await pg.evaluate("Atlas.zoom")==1)
        await ctx.close()

        print('== phone')
        ctx=await br.new_context(**phone(p, 390, 844), color_scheme='dark'); pg=await open_globe(ctx)
        await pg.click('.atlas-row[data-c="PT"]'); await settled(pg); s=await pg.evaluate(STATE,'PT')
        g=await pg.locator('.globe').bounding_box(); o=await pg.locator('.atlas-out').bounding_box()
        check('zooms on a phone too, inside the screen', s['zoom']>8 and 0.5<=s['fill']<=0.9 and g['x']>=0 and g['x']+g['width']<=390 and not await pg.evaluate("document.documentElement.scrollWidth>innerWidth"), str(s))
        await pg.wait_for_timeout(700); g=await pg.locator('.globe').bounding_box(); o=await pg.locator('.atlas-out').bounding_box()
        check('picked from the list under the globe: the page scrolls the globe back into view', g['y']>=-2 and g['y']+g['height']<=844, f"globe at {round(g['y'])}..{round(g['y']+g['height'])}")
        check('the "Whole globe" button is inside the frame and big enough for a thumb', o['x']>=g['x'] and o['y']>=g['y'] and o['height']>=36, str(o))
        check('a finger can move the zoomed map up and down', await pg.evaluate("getComputedStyle(document.querySelector('.globe')).touchAction")=='none')
        await pg.screenshot(path=f'{SP}/r12-phone.png')
        await pg.click('.atlas-out'); await settled(pg, False)
        check('whole globe again: an up/down drag scrolls the page', await pg.evaluate("getComputedStyle(document.querySelector('.globe')).touchAction")=='pan-y')
        await ctx.close()
        if errs: problems.append('page errors: '+'; '.join(errs[:3]))
        print('RESULT:', 'OK' if not problems else 'PROBLEMS: '+' | '.join(problems))
        await br.close()
asyncio.run(main())
