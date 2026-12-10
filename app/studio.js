/* Maré 1.10: Studio, the full-screen meters to leave running on a big screen while music plays (computers only).
   This file is Maré's side: the sound path the meters listen to (MareAudio), opening and closing the full-screen
   page, keeping the screen awake, and the playing song's details. The display itself (one large instrument per song,
   loudness, true peak, correlation…) is a separate bundle, studio-display.js + studio-display.css, GENERATED from the
   Studio design by build/studio.py and fetched the first time Studio is opened.

   The display bundle defines window.Studio:

     Studio.open({ el, audio: { ctx, node }, info, close })
       el     an empty element that fills the screen (black, inside Maré's full-screen layer); draw everything in it
       audio  ctx  = the AudioContext (always 'running' when open() is called; never suspend or close it)
              node = an AudioNode carrying the music after crossfade, volume levelling (ReplayGain) and the sleep
                     timer's fade, but BEFORE the listener's volume; stereo (2 channels, 'speakers'). It is a branch
                     made for this opening only: connect it to analysers / worklets freely, and disconnect it
                     (node.disconnect()) on close. Never connect anything audible to ctx.destination.
       info   () => songInfo or null (nothing in the queue). Cheap: called every frame.
              songInfo = { id, seq, title, artist, album, year, dur, pos, playing, quality, bits, rate, tint, cover,
                           nextCover, lufs }
                seq        changes whenever a song starts (also the same song again: repeat, twice in the queue)
                dur / pos  seconds (Player.dur() / Player.pos(): right for converted streams too)
                playing    true while the music plays
                quality    the player bar's label, e.g. 'FLAC 24/96' or 'Opus 128 · from FLAC 24/96' ('' unknown)
                bits, rate the file's bit depth and sample rate (null when Navidrome doesn't say)
                tint       the album colour as '#rrggbb' (null until worked out, a moment after a song starts)
                cover      the large cover URL Now Playing uses ('' without one); nextCover the next song's (to fetch early)
                lufs       the loudness the song should have at the node, from its ReplayGain track gain and the levelling
                           applied (-18 LUFS reference); undefined without volume tags
       close  () => void: ask Maré to close Studio (it then calls Studio.close())
     Studio.close()    stop drawing, cancel timers / animation frames, disconnect what was connected to node.
     Studio.busy       true during a song change (the burn-in checker doesn't sample then); Studio.debug() for tests.

   Sound path, made once, the first time Studio opens (inside that click: browsers only start sound on a click):
     each of Player's two players → its own gain (crossfade × levelling × sleep fade) → tap → volume → speakers
   From then on Player.applyVolume() sets those gains and leaves the players' own volume at 1 (Safari ignores a
   player's volume once it goes through Web Audio). Never on iPhone / iPad (Player.volLocked: iOS silences Web Audio
   in the background) nor on phones and tablets (.touch). If the browser doesn't let the sound start, nothing is
   connected and Studio shows a note instead of the meters. Once connected it stays until the page is reloaded. */
'use strict';

STROKE.studio = '<path d="M3.5 17.5a8.5 8.5 0 0 1 17 0"/><path d="m12 17.5 4.5-6"/><path d="M6 12.2 7.2 13M12 9v1.4M18 12.2l-1.2.8"/><path d="M3 21h18"/>';

const MareAudio = {
  ctx: null, tap: null, out: null, on: false,
  // Computers only, with Web Audio.
  allowed() {
    return !Player.volLocked && !document.documentElement.classList.contains('touch') && !!(window.AudioContext || window.webkitAudioContext);
  },
  // A stream from another address (a Navidrome URL typed at login) would reach Web Audio as silence: never route it.
  sameOrigin() {
    if (!API.base) return true;
    try { return new URL(API.base, location.href).origin === location.origin; } catch { return false; }
  },
  // Call inside the click, before anything else that needs it (full screen). Resolves true once the music goes
  // through the sound path, false when it can't (then nothing was changed).
  begin() {
    if (!this.allowed()) return Promise.resolve(false);
    if (!this.ctx) {
      try { this.ctx = new (window.AudioContext || window.webkitAudioContext)(); } catch { return Promise.resolve(false); }
      // Maré never suspends it; if the browser does, start it again (with the players routed here it is the only way to hear them).
      this.ctx.addEventListener?.('statechange', () => {
        if (this.on && this.ctx.state !== 'running' && this.ctx.state !== 'closed') { Player.note(`sound path ${this.ctx.state}, restarting it`); this.ctx.resume().catch(() => {}); }
      });
    }
    const ctx = this.ctx;
    const resumed = ctx.state === 'running' ? Promise.resolve() : ctx.resume().catch(() => {});
    return Promise.race([resumed, new Promise((r) => setTimeout(r, 2000))]).then(() => this.connect());
  },
  connect() {
    const ctx = this.ctx;
    if (!ctx || ctx.state !== 'running') return false;
    if (this.on) return true;
    if (!this.sameOrigin()) return false;
    const tap = ctx.createGain();
    tap.channelCount = 2; tap.channelCountMode = 'explicit'; tap.channelInterpretation = 'speakers';
    const out = ctx.createGain();
    tap.connect(out); out.connect(ctx.destination);
    this.tap = tap; this.out = out;
    // Each player once (a player can only ever be routed once). One that refuses keeps playing on its own.
    Player.els.forEach((el) => {
      if (el._gain) return;
      try {
        const g = ctx.createGain();
        const src = ctx.createMediaElementSource(el);
        src.connect(g); g.connect(tap);
        el._gain = g;
      } catch (e) { Player.note(`sound path: a player couldn't be routed (${e.name || e})`); }
    });
    this.on = true;
    Player.applyVolume();
    Player.note('sound path on (Studio)');
    return true;
  },
  // Branch for the display: one per opening, so the display may disconnect it freely.
  branch() {
    const b = this.ctx.createGain();
    b.channelCount = 2; b.channelCountMode = 'explicit'; b.channelInterpretation = 'speakers';
    this.tap.connect(b);
    return b;
  },
  set(param, v) { if (isFinite(v) && param.value !== v) param.value = v; },
};

/* Volume through the sound path. Every layer of applyVolume (levelling and crossfade in app.js, the sleep timer's fade
   in sleep.js, any later one) still runs as before, on stand-ins for the two players with the listener's volume at 1:
   what each layer leaves in a stand-in's volume is that player's own factor. That goes to the player's gain, the
   listener's volume to the volume gain, and the real players stay at 1. Same loudness as before, to the multiplication. */
{
  const P = Player, vol = P.applyVolume;
  P.applyVolume = function () {
    if (!MareAudio.on) return vol.apply(this, arguments);
    const real = this.els, v = this.vol;
    const stand = real.map((el) => ({ _song: el._song, _fade: el._fade, _offset: el._offset, _local: el._local, volume: 1 }));
    this.els = stand; this.vol = 1;
    let r;
    try { r = vol.apply(this, arguments); } finally { this.els = real; this.vol = v; }
    real.forEach((el, i) => {
      if (!el._gain) { el.volume = Math.max(0, Math.min(1, v * stand[i].volume)); return; }
      if (el.volume !== 1) el.volume = 1;
      MareAudio.set(el._gain.gain, stand[i].volume);
    });
    MareAudio.set(MareAudio.out.gain, v);
    return r;
  };
  // Should the browser ever pause the sound path, a play starts it again.
  P.els.forEach((el) => el.addEventListener('play', () => { if (MareAudio.on && MareAudio.ctx.state !== 'running') MareAudio.ctx.resume().catch(() => {}); }));
}

const StudioHost = {
  box: null, lock: null, still: null, wakes: 0,
  available() { return MareAudio.allowed(); },

  // Opened from a click or a key (both count as the listener's own action, which sound and full screen need).
  open() {
    if (this.box || !this.available()) return;
    const ready = MareAudio.begin();   // first: the sound must be started inside the click
    const box = document.createElement('div');
    box.className = 'studio'; box.id = 'studio';
    box.setAttribute('role', 'dialog'); box.setAttribute('aria-label', 'Studio');
    box.innerHTML = `<div class="studio-stage"></div><div class="studio-note" hidden></div>
      <button class="studio-close" data-act="studio-close" aria-label="Close Studio" title="Close (Esc)">${icon('x')}</button>`;
    document.body.appendChild(box);
    this.box = box; this.fs = false;
    document.documentElement.classList.add('studio-on');
    // Full screen once the sound has started: Safari's engine never starts the sound when full screen is asked for in
    // the same click before it (measured). The click still counts a moment later; if it doesn't, Studio simply stays a
    // layer over the whole window.
    const full = () => {
      if (this.box !== box) return;
      try {
        const p = box.requestFullscreen ? box.requestFullscreen({ navigationUI: 'hide' }) : box.webkitRequestFullscreen?.();
        p?.catch?.(() => {});
      } catch { /* refused */ }
    };
    if (MareAudio.ctx?.state === 'running') full();
    else Promise.race([ready, new Promise((r) => setTimeout(r, 800))]).then(full);
    box.addEventListener('mousemove', () => this.moved());
    this.moved();
    this.wake();
    if (window.Atlas?.spin) { this.atlasSpin = true; Atlas.spin = false; }   // the globe needn't turn under it
    Menu.close();
    this.start(box, ready);
  },

  async start(box, ready) {
    const [ok, loaded] = await Promise.all([ready, this.load()]);
    if (this.box !== box) return;
    const note = $('.studio-note', box);
    if (!loaded) { note.hidden = false; note.innerHTML = '<p>The Studio display couldn\'t be loaded. Check the connection and try again.</p>'; return; }
    if (!ok) {
      note.hidden = false;
      note.innerHTML = `<p>${MareAudio.sameOrigin() ? 'The browser didn\'t let Maré listen to the music, so the meters can\'t move.' : 'The meters only work when Maré and Navidrome share one address (the music comes from another one).'}</p>
        ${MareAudio.sameOrigin() ? '<button class="btn" data-act="studio-retry">Try again</button>' : ''}`;
      return;
    }
    note.hidden = true;
    this.node = MareAudio.branch();
    try {
      window.Studio.open({ el: $('.studio-stage', box), audio: { ctx: MareAudio.ctx, node: this.node }, info: () => this.info(), close: () => this.close() });
    } catch (e) { note.hidden = false; note.innerHTML = `<p>The Studio display stopped: ${esc(e.message || e)}</p>`; }
  },

  // The meters couldn't start: a click on "Try again" is a new chance to start the sound.
  retry() {
    if (!this.box) return;
    $('.studio-note', this.box).innerHTML = '<p>Starting…</p>';
    this.start(this.box, MareAudio.begin());
  },

  close() {
    const box = this.box;
    if (!box || this.closing) return;
    this.closing = true;
    try { if (this.node) window.Studio?.close?.(); } catch { /* the display's own problem */ }
    try { this.node?.disconnect(); } catch { /* already */ }
    this.node = null;
    const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
    if (fsEl === box) (document.exitFullscreen?.() || document.webkitExitFullscreen?.())?.catch?.(() => {});
    clearTimeout(this.still);
    this.lock?.release?.().catch?.(() => {}); this.lock = null;
    box.remove();
    this.box = null; this.closing = false;
    document.documentElement.classList.remove('studio-on');
    if (this.atlasSpin) { this.atlasSpin = false; Atlas.spin = true; Atlas.turn?.(); }
  },

  // The pointer hides after 3 s without moving (and the close button with it).
  moved() {
    const box = this.box;
    if (!box) return;
    box.classList.remove('still');
    clearTimeout(this.still);
    this.still = setTimeout(() => box.classList.add('still'), 3000);
  },

  // Keep the screen on. The browser drops the lock when the page is hidden: taken again when it is back.
  async wake() {
    if (!this.box || this.lock || document.hidden || !navigator.wakeLock) return;
    this.wakes++;
    try {
      const l = await navigator.wakeLock.request('screen');
      if (!this.box) { l.release().catch(() => {}); return; }
      this.lock = l;
      l.addEventListener?.('release', () => { if (this.lock === l) this.lock = null; });
    } catch { /* refused (battery saver, not allowed): the screen may sleep */ }
  },

  // The display bundle, fetched once (like hicheck.js).
  load() {
    if (window.Studio) return Promise.resolve(true);
    if (this.loading) return this.loading;
    const v = window.MARE_VERSION, get = (tag, attrs) => new Promise((res) => {
      const n = document.createElement(tag);
      Object.assign(n, attrs);
      n.onload = () => res(true);
      n.onerror = () => { n.remove(); res(false); };
      document.head.appendChild(n);
    });
    this.loading = Promise.all([get('link', { rel: 'stylesheet', href: `studio-display.css?v=${v}` }), get('script', { src: `studio-display.js?v=${v}` })])
      .then(([css, js]) => { const ok = css && js && !!window.Studio; if (!ok) this.loading = null; return ok; });
    return this.loading;
  },

  // The playing song, for the display. Kept cheap: the parts that don't change are worked out once per song.
  info() {
    const s = Player.current();
    if (!s) return null;
    const pos = Player.pos();
    // seq: a new number each time a song starts, even the same one again (repeat one, or twice in a row in the queue)
    if (this.song !== s || this.idx !== Player.index || (pos < this.lastPos - 5 && pos < 3)) {
      this.song = s; this.idx = Player.index; this.seq = (this.seq || 0) + 1;
      this.cover = s.coverArt ? API.cover(s.coverArt, 600) : '';   // the same picture Now Playing shows
      this.tint = this.tintOf(this.cover, () => this.song === s);
      const n = Player.queue[Player.index + 1];
      this.nextCover = n?.coverArt ? API.cover(n.coverArt, 600) : '';
      if (this.nextCover) this.tintOf(this.nextCover, () => false);   // worked out ahead, so the next song starts with it
    }
    this.lastPos = pos;
    const q = $('.p-quality'), tg = s.replayGain?.trackGain, lv = Player.gainFor ? Player.gainFor(Player.audio) : 1;
    return {
      id: s.id, seq: this.seq, title: s.title || '', artist: s.artist || '', album: s.album || '', year: s.year || null,
      dur: Player.dur(), pos, playing: !Player.audio.paused,
      quality: q && !q.hidden ? q.textContent.trim() : '',
      bits: s.bitDepth || null, rate: s.samplingRate || null, tint: this.tint, cover: this.cover, nextCover: this.nextCover,
      lufs: isFinite(tg) && lv > 0 ? -18 - tg + 20 * Math.log10(lv) : undefined,
    };
  },
  // The album colour as '#rrggbb': at once when it is already known, else when worked out (set() then stores it).
  tintOf(src, still) {
    const hex = (rgb) => rgb && '#' + rgb.map((x) => x.toString(16).padStart(2, '0')).join('');
    if (!src) return null;
    if (tintCache.has(src)) return hex(tintCache.get(src));
    extractTint(src).then((rgb) => { if (still() && rgb) this.tint = hex(rgb); });
    return null;
  },
};

document.addEventListener('fullscreenchange', () => {
  const b = StudioHost.box;
  if (!b) return;
  if (document.fullscreenElement === b) StudioHost.fs = true;
  else if (StudioHost.fs) StudioHost.close();   // Esc (or the browser) left full screen: Studio goes with it
});
document.addEventListener('visibilitychange', () => { if (!document.hidden && StudioHost.box) StudioHost.wake(); });
// Esc closes Studio before anything under it sees the key; S opens and closes it.
document.addEventListener('keydown', (e) => {
  if (StudioHost.box && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); StudioHost.close(); return; }
  if (e.key !== 's' && e.key !== 'S') return;
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable || e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
  if (StudioHost.box) { StudioHost.close(); return; }
  if ($('#app').hidden || !$('#menu').hidden || $('.sheet') || !StudioHost.available()) return;
  e.preventDefault();
  StudioHost.open();
}, true);

Object.assign(actions, {
  studio: () => StudioHost.open(),
  'studio-close': () => StudioHost.close(),
  'studio-retry': () => StudioHost.retry(),
});

// Now Playing: a button beside the heart (computers only: app.css hides it on phones and tablets).
$('.np-meta .np-heart')?.insertAdjacentHTML('beforebegin', `<button class="icon-btn np-studio" data-act="studio" aria-label="Studio" title="Studio (S)"${window.AudioContext || window.webkitAudioContext ? '' : ' hidden'}>${icon('studio')}</button>`);

// The playing song's "…" menu (also the player bar's right-click): "Studio", after the sleep timer.
{
  const cur = actions['menu-current'];
  actions['menu-current'] = function (el) {
    const r = cur.apply(this, arguments);
    const m = $('#menu');
    if (StudioHost.available() && Player.current() && !m.hidden && Menu.items && !Menu.items.some((x) => x.key === 'studio')) {
      Menu.items.push({ key: 'studio', label: 'Studio', icon: 'studio', run: () => StudioHost.open() });
      const add = () => m.insertAdjacentHTML('beforeend', `<button role="menuitem" data-mi="studio">${icon('studio')}Studio</button>`);
      if (window.Sleep?.grow) Sleep.grow(el, add); else add();
    }
    return r;
  };
}

window.MareAudio = MareAudio;
window.StudioHost = StudioHost;
