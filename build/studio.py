#!/usr/bin/env python3
"""Maré 1.10: builds Studio's display, app/studio-display.js + app/studio-display.css, from the Studio design.

The one command, from the repository root, whenever the design changes:

    python3 build/studio.py [DESIGN_DIR]

DESIGN_DIR is the design's folder (the one holding index.html, src/ and parts/); default $STUDIO_DESIGN, else DEFAULT
below. build/build.sh runs this same command first when STUDIO_DESIGN is set (STUDIO_DESIGN=<dir> build/build.sh 1.10.0);
without it build.sh only checks that both files are there. Python 3, standard library only. Nothing in DESIGN_DIR is
changed.

What it reads: the design's built page, DESIGN_DIR/index.html (one inline <script> holding every part, one <style>).
With --rebuild it first runs the design's own src/build.py into a scratch file (never over the design's index.html);
it warns when a file in src/ or parts/ is newer than index.html.

What it makes:
  studio-display.js   the whole display inside ONE function scope. It leaves exactly one global, window.Studio, whose
                      open({el, audio:{ctx, node}, info, close}) / close() are what app/studio.js calls; any other global
                      the design sets (window.__studio, __burnBusy, StudioMods…) is removed again once it has loaded.
                      Its standalone page start (sample songs, the generated groove, the demo's buttons and keys) never
                      runs: the start is cut out and its guard set. Of the URL switches only those harmless in Maré reach
                      it (?speed for the burn-in checker; ?inst ?lay ?flip ?n ?reduced to force a layout in tests).
                      An adapter (ADAPTER below) joins the design to Maré: the meters listen to Maré's node through the
                      design's AudioWorklet tap, loaded from a blob: URL (no extra file to cache or version), with a
                      ScriptProcessor fallback; every node it made is disconnected on close; info() is turned into what
                      the design reads (a loaded cover image instead of a URL, a tint always '#rrggbb', a year never
                      null, the song held back for at most 2 s until its cover and colour are ready so a station never
                      starts without them); the engine's position and play state follow Maré's player.
  studio-display.css  only the design rules for elements the display itself creates, each scoped under
                      `.studio .studio-stage` (Maré's Studio layer), so no Maré page can change. The demo page's own
                      rules (html/body, #studio, #bar, #toast, :root colours) are left out and listed.
                      Fonts: when the design's embedded fonts are byte for byte Maré's app/fonts files (they are, today),
                      they are not embedded again: the faces Maré's app.css doesn't already define (Archivo62/Archivo68,
                      fixed widths) get @font-face rules pointing at fonts/…, and the adapter waits for them before the
                      first frame. Otherwise the embedded fonts stay (and the build says so).

The build stops with a clear message when the design no longer has something the adapter relies on (names listed in
NEEDS), and prints a NOTE when the design's own A.attach changed since the adapter was written (ATTACH_SHA), so the
adapter's copy can be compared with it.
"""
import argparse, base64, hashlib, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
APP = os.path.join(REPO, 'app')
DEFAULT = '/tmp/claude-0/-home-user-Mar-/feb3dcbc-beba-5b7c-86bd-32995db823ca/scratchpad/dir/final'
FONT_FILES = {'archivo': 'archivo.woff2', 'newsreader': 'newsreader.woff2', 'newsreaderItalic': 'newsreader-italic.woff2'}
# URL switches that may reach the display inside Maré (everything else in Maré's address is hidden from it).
QUERY_KEEP = ['speed', 'inst', 'lay', 'flip', 'n', 'reduced']
# Top-level names of the design the adapter uses. If one disappears the adapter must be updated, so the build stops.
NEEDS = {
    'Studio': r'\bconst Studio = ', 'A (sound engine)': r'\bconst A = \{', 'E (engine state)': r'\bconst E = \{',
    'F (frame flags)': r'\bconst F = \{', 'Queue': r'\bconst Queue = ', 'TAP_SRC (worklet source)': r'\bconst TAP_SRC = ',
    'setupAnalysis()': r'\bfunction setupAnalysis\(', 'ST (test hooks)': r'\bconst ST = ', 'A.attach': r'\bA\.attach = ',
    'registerProcessor name studio-tap': r"registerProcessor\('studio-tap'",
}
# The design's A.attach when the adapter's own attach was written (sha256 of its text, first 16 hex digits).
ATTACH_SHA = '4d720ecc80bddf65'
# The design's standalone start, cut out (each pattern: what it looks like, what replaces it).
BOOT = [(r"if \(document\.readyState === 'loading'\) document\.addEventListener\('DOMContentLoaded', boot\); else setTimeout\(boot, 0\);",
         '/* (Maré: the design page\'s own start is cut out here by build/studio.py) */')]


def die(msg):
    sys.exit('build/studio.py: ' + msg)


def find_block(text, start):
    """index just past the } closing the first { at or after start"""
    j = text.index('{', start); depth = 0
    for k in range(j, len(text)):
        if text[k] == '{': depth += 1
        elif text[k] == '}':
            depth -= 1
            if depth == 0: return k + 1
    die('unbalanced braces after offset %d' % start)


def page_parts(html):
    scripts = [m.group(1) for m in re.finditer(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, re.S)]
    if not scripts: die('no inline <script> in the design page')
    js = max(scripts, key=len).strip()
    if js.startswith('{') and js.endswith('}'): js = js[1:-1]   # the design wraps everything in one block
    js = js.replace('<\\/script', '</script')
    css = '\n'.join(m.group(1) for m in re.finditer(r'<style[^>]*>(.*?)</style>', html, re.S))
    return js, css


def css_rules(css):
    """top-level rules as (prelude, body); @media and other blocks come back whole with their inner text as body"""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    out, i = [], 0
    while True:
        j = css.find('{', i)
        if j < 0: break
        end = find_block(css, j)
        out.append((css[i:j].strip(), css[j + 1:end - 1].strip()))
        i = end
    return out


def build_css(css, js_classes, font_faces):
    kept, dropped = [], []

    def scope(prelude):
        sels = [s.strip() for s in prelude.split(',')]
        ok = all(any(re.search(r'\.%s(?![\w-])' % re.escape(c), s) for c in js_classes) and not re.search(r'#|^(html|body|:root)\b|^\*', s) for s in sels)
        return ', '.join('.studio .studio-stage ' + s for s in sels) if ok else None

    for prelude, body in css_rules(css):
        if prelude.startswith('@media'):
            inner = []
            for p2, b2 in css_rules(body):
                s = scope(p2)
                if s: inner.append('  %s { %s }' % (s, b2))
                else: dropped.append('%s { %s }' % (prelude, p2))
            if inner: kept.append('%s {\n%s\n}' % (prelude, '\n'.join(inner)))
        elif prelude.startswith('@'):
            dropped.append(prelude)
        else:
            s = scope(prelude)
            if s: kept.append('%s { %s }' % (s, body))
            else: dropped.append(prelude)
    head = ['/* GENERATED by build/studio.py from the Studio design. Do not edit by hand: re-run build/studio.py.',
            '   Only rules for what the display draws into, scoped to Maré\'s Studio layer (.studio .studio-stage). */']
    return '\n'.join(head + font_faces + kept) + '\n', kept, dropped


def font_plan(js, mare_css):
    """('app', js_without_fonts, css @font-face lines, preload specs) when the embedded fonts are Maré's own files,
    else ('embedded', js, [], preload specs)"""
    m = re.search(r'^const STUDIO_FONTS = (\{.*?\});\s*$', js, re.M)
    faces = []   # (family, font key, descriptors) of every FontFace the design registers
    var_key = dict(re.findall(r'\b(\w+) = buf\(STUDIO_FONTS\.(\w+)\)', js))
    for fam, var, desc in re.findall(r"new FontFace\('([^']+)',\s*(\w+)(?:\.slice\(0\))?,\s*\{([^}]*)\}\)", js):
        d = dict(re.findall(r"(\w+):\s*'([^']*)'", desc))
        faces.append((fam, var_key.get(var), d))
    preload = []
    for fam, _, d in faces:
        w = d.get('weight', '400').split()[-1]
        preload.append(('%s %s 100px "%s"' % (d.get('style', 'normal'), w, fam)).strip())
    if not m:
        return 'none', js, [], preload
    fonts = json.loads(m.group(1))
    same = set(fonts) <= set(FONT_FILES)
    for k, b64 in fonts.items():
        p = os.path.join(APP, 'fonts', FONT_FILES.get(k, '-'))
        same = same and os.path.isfile(p) and hashlib.sha256(base64.b64decode(b64)).digest() == hashlib.sha256(open(p, 'rb').read()).digest()
    if not same or any(k is None for _, k, _ in faces):
        return 'embedded', js, [], preload
    js = js[:m.start()] + '/* (Maré: STUDIO_FONTS removed by build/studio.py: the same files are app/fonts/, see studio-display.css) */' + js[m.end():]
    have = set(re.findall(r'font-family:\s*"?([\w ]+?)"?\s*;', mare_css))
    css = []
    for fam, key, d in faces:
        if fam in have: continue   # Maré's app.css already has this family from the same file
        css.append('@font-face { font-family: "%s"; src: url(fonts/%s) format("woff2"); font-weight: %s; font-stretch: %s; font-style: %s; font-display: block; }'
                   % (fam, FONT_FILES[key], d.get('weight', '400'), d.get('stretch', '100%'), d.get('style', 'normal')))
    return 'app', js, css, preload


PROLOGUE = r'''/* GENERATED by build/studio.py from the Studio design (%(src)s, sha256 %(sha)s).
   Do not edit by hand: change the design, then re-run build/studio.py. Maré's side is app/studio.js.
   Everything is inside this one function; it leaves only window.Studio (see the adapter at the end). */
(() => {
const MARE_KEYS0__ = new Set(Object.keys(window));
/* globals the design sets, as they were before it (put back afterwards: a page may already have its own, e.g. a test's) */
const MARE_SAVED__ = %(assigned)s.map((k) => [k, Object.prototype.hasOwnProperty.call(window, k), window[k]]);
/* The design reads test switches from the address; in Maré only these reach it. */
const location = new Proxy(window.location, { get(t, p) {
  if (p === 'search') { const q = new URLSearchParams(t.search), k = new URLSearchParams(); for (const n of %(keep)s) if (q.has(n)) k.set(n, q.get(n)); const s = k.toString(); return s ? '?' + s : ''; }
  const v = Reflect.get(t, p); return typeof v === 'function' ? v.bind(t) : v; } });
'''

ADAPTER = r'''
/* ======================================================================================================================
   Maré adapter (written by build/studio.py, not part of the design). Joins the design's Studio to app/studio.js.
   ====================================================================================================================== */
{
  const inner = Studio, FONTS = %(fonts)s, FALLBACK_TINT = '#7d7b76', HOLD = 2000;
  ST.booted = true;                      /* the design page's own start (boot) never runs in Maré */
  let host = null, token = 0, started = false, quiet = false, nodes = null, frames = 0, shown = null, waitKey = '', waitAt = 0;
  const imgs = new Map(), tapReady = new WeakMap(), removed = [];
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  /* covers as loaded pictures (the design draws and reads them); the last few kept */
  function image(url) {
    let r = imgs.get(url);
    if (r) return r;
    const img = new Image(); r = { img, done: false, ok: false };
    img.onload = () => { r.done = r.ok = true; }; img.onerror = () => { r.done = true; };
    img.src = url; imgs.set(url, r);
    if (imgs.size > 8) imgs.delete(imgs.keys().next().value);
    return r;
  }
  const isTint = (t) => typeof t === 'string' && /^#[0-9a-f]{6}$/i.test(t);
  /* Maré's song info -> what the design reads. A new song is held back (the old one stays) until its cover and colour are
     ready, at most HOLD ms: a station takes both when it starts and keeps them. */
  function info() {
    frames++;
    const s = host && host.info ? host.info() : null;
    let out;
    if (!s) out = shown ? Object.assign({}, shown.info, { playing: false }) : { id: '-', seq: 0, title: 'Nothing playing', artist: '', album: '', year: '', dur: 0, pos: 0, playing: false, tint: FALLBACK_TINT, cover: null };
    else {
      if (s.nextCover) image(s.nextCover);
      const key = s.id + ':' + s.seq, rec = s.cover ? image(s.cover) : null;
      const ready = (!rec || rec.done) && (isTint(s.tint) || !rec || !rec.ok);
      if (shown && key !== shown.key && !ready) {
        if (waitKey !== key) { waitKey = key; waitAt = performance.now(); }
        if (performance.now() - waitAt < HOLD) out = Object.assign({}, shown.info, { playing: !!s.playing });
      }
      if (!out) {
        out = Object.assign({}, s, { seq: s.seq == null ? 0 : s.seq, title: s.title || '', artist: s.artist || '', album: s.album || '', year: s.year || '',
          dur: +s.dur || 0, pos: +s.pos || 0, playing: !!s.playing, tint: isTint(s.tint) ? s.tint : FALLBACK_TINT, cover: rec && rec.ok ? rec.img : null });
        delete out.nextCover;
        if (!shown || shown.key !== key) shown = { key, info: out }; else shown.info = out;
      }
    }
    E.playing = !!out.playing; E.pos = out.pos;   /* the engine's clock and play state follow Maré's player */
    return out;
  }
  /* The meters listen to Maré's node through the design's worklet tap (from a blob: URL, once per AudioContext), else a
     ScriptProcessor. Replaces the design's A.attach so that everything made here can be taken apart on close. */
  A.attach = function (c, node) {
    const my = nodes = { node, sink: c.createGain(), tap: null, how: '' };
    my.sink.gain.value = 0; my.sink.connect(c.destination);   /* silent: only there so the browser runs the tap */
    this.ctx = c; E.mode = 'audio'; E.sr = c.sampleRate; setupAnalysis(E.sr); F.gap = true; Queue.length = 0;
    const push = (x) => { if (nodes === my) Queue.push(x); };
    let p = tapReady.get(c);
    if (!p) {
      p = (async () => {
        if (!c.audioWorklet || !window.AudioWorkletNode) throw new Error('no AudioWorklet');
        const url = URL.createObjectURL(new Blob([TAP_SRC], { type: 'application/javascript' }));
        try { await c.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
      })();
      tapReady.set(c, p);
    }
    p.then(() => {
      const t = new AudioWorkletNode(c, 'studio-tap', { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1], channelCount: 2, channelCountMode: 'explicit', channelInterpretation: 'speakers' });
      t.port.onmessage = (e) => push(e.data); my.how = 'AudioWorklet'; return t;
    }).catch((e) => {
      const t = c.createScriptProcessor(1024, 2, 1);
      t.channelCount = 2; t.channelCountMode = 'explicit';
      t.onaudioprocess = (ev) => { const ib = ev.inputBuffer; push([new Float32Array(ib.getChannelData(0)), new Float32Array(ib.numberOfChannels > 1 ? ib.getChannelData(1) : ib.getChannelData(0))]); };
      my.how = 'ScriptProcessor (' + (e && e.message || e) + ')'; return t;
    }).then((t) => {
      my.tap = t;
      if (nodes !== my) { take(my); return; }
      node.connect(t); t.connect(my.sink);
    }).catch((e) => { ST.errors.push('tap: ' + (e && e.message || e)); });
  };
  function take(my) {
    if (!my) return;
    const t = my.tap;
    try { if (t) my.node.disconnect(t); } catch (e) { /* not connected */ }
    if (t) {
      try { t.disconnect(); } catch (e) { /* already */ }
      if (t.port) { t.port.onmessage = null; try { t.port.close(); } catch (e) { /* closed */ } }
      if ('onaudioprocess' in t) t.onaudioprocess = null;
    }
    try { my.sink.disconnect(); } catch (e) { /* already */ }
  }
  /* before the first frame: the fonts, and the first song's cover and colour (each at most 2.5 s) */
  async function ready(o, my) {
    const fonts = FONTS.length && document.fonts ? Promise.all(FONTS.map((f) => document.fonts.load(f).catch(() => null))) : null;
    const s = o.info && o.info(), cover = s && s.cover ? image(s.cover) : null;
    const pic = new Promise((r) => { const t0 = performance.now(), go = () => my !== token || (!cover || cover.done) && (!s || !s.cover || isTint((o.info() || {}).tint)) || performance.now() - t0 > HOLD ? r() : setTimeout(go, 50); go(); });
    await Promise.race([Promise.all([fonts, typeof FontsReady !== 'undefined' ? FontsReady : null, pic]), wait(2500)]);
  }
  const api = {
    /* app/studio.js: open({ el, audio: { ctx, node }, info, close }) / close(). See the top of app/studio.js. */
    open(o) {
      api.close();
      host = o; frames = 0; shown = null; waitKey = '';
      const my = ++token;
      ready(o, my).then(() => {
        if (my !== token || !host) return;
        started = true;
        inner.open({ el: o.el, audio: o.audio, info, close: () => { if (!quiet && host && host.close) host.close(); } });
      }).catch((e) => { ST.errors.push('open: ' + (e && e.stack || e)); console.error('Studio display', e); });
    },
    close() {
      token++;
      if (started) { started = false; quiet = true; try { inner.close(); } catch (e) { ST.errors.push('close: ' + e); } finally { quiet = false; } }
      const my = nodes; nodes = null; take(my); Queue.length = 0;
      host = null; shown = null; frames = 0;
    },
    get busy() { return !!inner.busy; },   /* mid song change (the burn-in checker doesn't sample then) */
    get station() { return inner.station; },
    /* for tests and the diagnostics */
    debug() {
      return { frames, open: started, how: nodes ? nodes.how : null, errors: ST.errors.slice(-5), loud: ST.loud ? ST.loud() : null,
        meters: ST.meters ? ST.meters() : null, station: inner.station, frameMs: ST.frameCost || 0, removedGlobals: removed.slice(), fonts: '%(fontmode)s', design: '%(sha)s' };
    },
  };
  /* only window.Studio stays */
  for (const [k, had, v] of MARE_SAVED__) { if (had) window[k] = v; else if (k in window) { removed.push(k); try { delete window[k]; } catch (e) { window[k] = undefined; } } }
  for (const k of Object.keys(window)) if (!MARE_KEYS0__.has(k) && k !== 'Studio') { removed.push(k); try { delete window[k]; } catch (e) { window[k] = undefined; } }
  window.Studio = api;
}
})();
'''


def main():
    ap = argparse.ArgumentParser(description='Build app/studio-display.js and .css from the Studio design.')
    ap.add_argument('design', nargs='?', default=os.environ.get('STUDIO_DESIGN') or DEFAULT, help='the design folder (default: $STUDIO_DESIGN, else %(default)s)')
    ap.add_argument('--rebuild', action='store_true', help="run the design's src/build.py into a scratch file first and use that")
    ap.add_argument('--out', default=APP, help='where to write the two files (default: app/)')
    a = ap.parse_args()
    D = os.path.abspath(a.design)
    page = os.path.join(D, 'index.html')
    if a.rebuild:
        tmp = tempfile.NamedTemporaryFile(suffix='.html', delete=False); tmp.close()
        r = subprocess.run([sys.executable, os.path.join(D, 'src', 'build.py'), '--out', tmp.name], capture_output=True, text=True)
        print('design build:', (r.stdout + r.stderr).strip()[-400:])
        if r.returncode: die("the design's src/build.py failed")
        page = tmp.name
    elif not os.path.isfile(page):
        die('no index.html in %s (give the design folder, or --rebuild)' % D)
    else:
        t = os.path.getmtime(page)
        newer = [os.path.relpath(os.path.join(dp, f), D) for sub in ('src', 'parts') for dp, _, fs in os.walk(os.path.join(D, sub))
                 for f in fs if f.endswith('.js') and not f.startswith('old-') and os.path.getmtime(os.path.join(dp, f)) > t + 1]
        if newer: print('NOTE: newer than the design\'s index.html: %s (run with --rebuild to build from them)' % ', '.join(newer[:6]))
    html = open(page, encoding='utf-8').read()
    sha = hashlib.sha256(html.encode()).hexdigest()[:16]
    js, css = page_parts(html)

    missing = [n for n, rx in NEEDS.items() if not re.search(rx, js)]
    if missing: die('the design no longer has: %s. Update the adapter in build/studio.py.' % ', '.join(missing))
    i = re.search(NEEDS['A.attach'], js).start()
    att = hashlib.sha256(js[i:find_block(js, i)].encode()).hexdigest()[:16]
    if att != ATTACH_SHA:
        print('NOTE: the design\'s A.attach changed (%s, adapter written against %s): compare it with the adapter\'s A.attach in build/studio.py.' % (att, ATTACH_SHA))
    for rx, rep in BOOT:
        js, n = re.subn(rx, lambda _m: rep, js)
        if n != 1: die("the design's standalone start (%s) wasn't found exactly once (%d): update BOOT in build/studio.py" % (rx[:40], n))
    if not re.search(r'if \(ST\.booted\) return', js): die("the design's boot() no longer checks ST.booted: update the adapter")
    leftover = re.findall(r'(?:DOMContentLoaded[\'"],\s*boot|setTimeout\(boot\b|(?<!function )\bboot\(\))', js)
    if leftover: die('the design still starts itself somewhere: %s' % leftover)

    mare_css = open(os.path.join(APP, 'app.css'), encoding='utf-8').read()
    fontmode, js, faces, preload = font_plan(js, mare_css)
    js_classes = set(c for grp in re.findall(r"className\s*=\s*'([\w\s-]+)'", js) for c in grp.split())
    js_classes |= set(re.findall(r"classList\.(?:add|toggle)\('([\w-]+)'", js)) - {'idle'}
    out_css, kept, dropped = build_css(css, js_classes, faces)

    src = os.path.relpath(page, REPO) if not a.rebuild else os.path.join(os.path.basename(D), 'src (rebuilt)')
    out_js = (PROLOGUE % {'src': os.path.basename(D) + '/index.html' if not a.rebuild else src, 'sha': sha, 'keep': json.dumps(QUERY_KEEP),
                         'assigned': json.dumps(sorted(set(re.findall(r'\bwindow\.(\w+)\s*=(?!=)', js)) - {'Studio'}))}
              + js.strip() + '\n' + ADAPTER % {'fonts': json.dumps(preload), 'fontmode': fontmode, 'sha': sha})
    jp, cp = os.path.join(a.out, 'studio-display.js'), os.path.join(a.out, 'studio-display.css')
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as t: t.write(out_js); tn = t.name
    r = subprocess.run(['node', '--check', tn], capture_output=True, text=True); os.unlink(tn)
    if r.returncode: die('the result does not parse:\n' + r.stderr[-1500:])
    open(jp, 'w', encoding='utf-8').write(out_js); open(cp, 'w', encoding='utf-8').write(out_css)
    if a.rebuild: os.unlink(page)
    print('design   %s (sha256 %s)' % (D, sha))
    print('fonts    %s%s' % (fontmode, {'app': ': Maré\'s app/fonts files, %d extra @font-face' % len(faces), 'embedded': ': the design\'s fonts differ from app/fonts, kept embedded (they are added to the page while Studio is loaded)', 'none': ''}[fontmode]))
    print('css      kept %d rule(s) for %s; left out (demo page): %s' % (len(kept), ', '.join(sorted(js_classes)) or '-', '; '.join(dropped) or '-'))
    show = lambda f: os.path.relpath(f, REPO) if os.path.abspath(f).startswith(REPO + os.sep) else os.path.abspath(f)
    print('wrote    %s %d bytes, %s %d bytes' % (show(jp), len(out_js.encode()), show(cp), len(out_css.encode())))


if __name__ == '__main__':
    main()
