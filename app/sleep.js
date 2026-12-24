/* Maré — 1.9.2: Sleep timer. From the playing song's "…" menu: stop the music after 15–60 minutes (on computers it
   fades out over the last 10 s), or at the end of this song / this album (the song is never cut: Maré stops at the next
   song change, with the next song loaded and paused, so play carries on from there later). A moon with the time left
   shows in the player bar and in Now Playing. Kept in memory only: a reload clears it. Loaded last. */
'use strict';

STROKE.moon = '<path d="M20.5 14.2A8.5 8.5 0 1 1 9.8 3.5a6.8 6.8 0 0 0 10.7 10.7z"/>';

const Sleep = {
  FADE: 10,           // seconds of fading out at the end of a minutes timer (computers)
  mode: null,         // null | 'min' | 'song' | 'album'
  at: 0,              // minutes timer: when the music stops (Date.now() time)
  ending: false,      // inside Player.onEnded (repeat one + "end of this song")
  stoppedAt: 0,       // when the timer last stopped the music (cleared by the next play)
  _paused: false,     // what the last check saw: was the music paused?
  _t: null,

  ends() { return this.mode === 'song' || this.mode === 'album'; },
  left() { return this.mode === 'min' ? Math.max(0, this.at - Date.now()) : 0; },

  // The volume factor of the fade (1 = none). iPhone/iPad can't set the volume: they just pause at the time.
  factor() {
    if (this.mode !== 'min' || Player.volLocked) return 1;
    const k = Math.min(1, this.left() / (this.FADE * 1000));
    return k * k;
  },

  // Does the limit stop the music before this next song ({ song, i } from peekNext)? "End of this album": a song from
  // another album, none, or the queue starting over (Repeat All on a queue of one album).
  blocks(nx) {
    if (this.mode === 'song') return true;
    if (this.mode !== 'album') return false;
    const c = Player.current();
    return !nx?.song || !c?.albumId || nx.song.albumId !== c.albumId || nx.i <= Player.index;
  },
  // Just stopped the music: a recovery already on its way (an error being checked, a skip after it) must not start it
  // again. Over at the next play.
  justStopped() { return !!this.stoppedAt && Date.now() - this.stoppedAt < 10000; },

  // "23 min", "end of song"…
  short() {
    if (this.mode === 'song') return 'end of song';
    if (this.mode === 'album') return 'end of album';
    const ms = this.left();
    return ms >= 60000 ? `${Math.ceil(ms / 60000)} min` : `${Math.max(1, Math.ceil(ms / 1000))} s`;
  },
  sentence() {
    if (this.mode === 'song') return 'Music stops after this song';
    if (this.mode === 'album') return 'Music stops after this album';
    return `Music stops in ${this.short()}`;
  },

  // song: the song the menu was opened for.
  set(what, song) {
    const P = Player, c = P.current();
    if (!c) return;
    clearTimeout(this._t); this._t = null;
    this._paused = P.audio.paused;
    // Chosen while that song was already crossfading into the next one: the end it meant is now.
    if (typeof what !== 'number' && song && song !== c && P.fade?.old?._song === song && (what === 'song' || song.albumId !== c.albumId)) {
      this.mode = what;
      P.note(`sleep timer: set for the end of this ${what} during the crossfade, stopping now`);
      P.stopFade(); clearTimeout(P.gapTimer); P.gapTimer = null;
      this.forgetResumes();
      P.ownPause = Date.now(); P.audio.pause(); P.audio._go = false; P.seek(0); P.sync();
      this.done();
      return;
    }
    if (typeof what === 'number') {
      this.mode = 'min'; this.at = Date.now() + what * MIN;
      toast(`Music will stop in ${what} min`);
      Player.note(`sleep timer: set for ${what} min`);
      this.loop();
    } else {
      this.mode = what; this.at = 0;
      toast(what === 'song' ? 'Music will stop after this song' : 'Music will stop after this album');
      Player.note(`sleep timer: set for the end of this ${what}`);
      // Desktop may have scheduled the gapless switch to the next song already: undo that.
      if (this.blocks(Player.peekNext())) { clearTimeout(Player.gapTimer); Player.gapTimer = null; }
    }
    Player.applyVolume();
    this.paint();
  },

  off() {
    if (!this.mode) return;
    Player.note('sleep timer: turned off');
    this.clear();
    toast('Sleep timer off');
  },

  clear() {
    clearTimeout(this._t); this._t = null;
    this.mode = null; this.at = 0;
    Player.applyVolume();   // the fade (if any) is over: full volume again
    this.paint();
  },

  // Minutes timer: once a second, ten times a second during the fade.
  loop() {
    clearTimeout(this._t);
    if (this.mode !== 'min') return;
    this.check();
    if (this.mode !== 'min') return;
    this._t = setTimeout(() => this.loop(), this.left() > (this.FADE + 1) * 1000 ? 1000 : 100);
  },
  // Also called on every timeupdate of the player (a hidden page's timers may be slowed down).
  check() {
    if (this.mode !== 'min') return;
    if (this.left() > 0) {
      this._paused = Player.audio.paused;
      if (!Player.volLocked && this.left() <= this.FADE * 1000 + 200) Player.applyVolume();
      this.paint();
      return;
    }
    const P = Player, was = this._paused;
    this._paused = P.audio.paused;
    // Paused by the listener (or the phone) when the time ran out: nothing to stop, and nothing starts again by itself.
    // The same when the time ran out unseen while paused (the computer asleep, the page frozen) and the listener has
    // just pressed play: that play is theirs, after the timer.
    if (P.audio.paused || was) {
      P.note(`sleep timer: time ran out while paused${P.audio.paused ? '' : ' (seen at the next play)'}`);
      this.forgetResumes();
      if (P.audio.paused) this.stoppedAt = Date.now();
      this.clear();
      return;
    }
    P.note('sleep timer: time is up, paused');
    P.ownPause = Date.now();
    P.stopFade(); clearTimeout(P.gapTimer); P.gapTimer = null;
    P.audio.pause(); P.audio._go = false;
    this.done();
  },

  // "End of this song / album": called instead of the automatic move to the next song. The next song is loaded and
  // left paused (or, at the end of the queue, the last one waits at its start).
  stopAt(nx) {
    const P = Player;
    P.note(`sleep timer: stopped at the end of the ${this.mode}`);
    this.forgetResumes();
    if (nx) { P.index = nx.i; P.load(false); }
    else { P.ownPause = Date.now(); P.audio.pause(); P.audio._go = false; P.seek(0); P.sync(); }
    P.ownPause = Date.now();
    this.done();
  },

  // Nothing carries on by itself after the timer: not the radio waiting for songs, not a dropped connection, not a call.
  forgetResumes() {
    const P = Player;
    P.waitRadio = false; P.waitNet = null; clearTimeout(P._netJump);
    P.interrupted = 0; P.resumeOnShow = false; clearTimeout(P._callCheck);
  },

  done() {
    this.stoppedAt = Date.now();
    this.clear();
    toast('Sleep timer: music paused');
  },

  // The moon in the player bar, the mini player (phones) and Now Playing.
  badges() {
    if (!$('.p-sleep')) $('.p-dur', $('.p-scrub'))?.insertAdjacentHTML('afterend', '<button class="sleep-badge p-sleep" data-act="sleep-menu" hidden></button>');
    if (!$('.np-sleep')) $('.np-times .p-dur')?.insertAdjacentHTML('beforebegin', '<button class="sleep-badge np-sleep" data-act="sleep-menu" hidden></button>');
    if (!$('.mini-sleep')) $('.p-now .p-art')?.insertAdjacentHTML('afterend', '<button class="sleep-badge mini-sleep" data-act="sleep-menu" hidden></button>');
    return $$('.sleep-badge');
  },
  paint() {
    const on = !!this.mode, text = on ? this.short() : '';
    if (!on && !$('.sleep-badge')) return;
    const label = on ? `Sleep timer: ${this.mode === 'min' ? text + ' left' : text}` : '';
    this.badges().forEach((b) => {
      if (b.hidden === !on && b.dataset.t === text) return;
      b.hidden = !on; b.dataset.t = text;
      b.innerHTML = on ? `${icon('moon')}<b>${esc(text)}</b>` : '';
      if (on) b.setAttribute('aria-label', label); else b.removeAttribute('aria-label');
    });
    $('.np-times')?.classList.toggle('sleeping', on);
  },

  // Add to the open menu without it covering what was tapped: when it opened upwards (from the player at the bottom) or
  // now reaches past the screen, lift it by what it grew (like the stars row in collection.js).
  grow(anchor, add) {
    const m = $('#menu'), before = m.offsetHeight;
    add();
    const r = anchor?.getBoundingClientRect?.(), top = parseFloat(m.style.top) || 0, grew = m.offsetHeight - before;
    if (r && grew > 0 && (top < r.top || top + m.offsetHeight > innerHeight - 8)) m.style.top = Math.max(8, top - grew) + 'px';
  },

  // The sleep menu: the choices, and when a timer is on, how long is left and a way to turn it off.
  menu(anchor) {
    const s = Player.current();
    if (!s) return;
    const items = [15, 30, 45, 60].map((n) => ({ key: 'sl-' + n, label: `${n} min`, run: () => this.set(n) }));
    items.push({ key: 'sl-song', label: 'End of this song', run: () => this.set('song', s) });
    if (s.albumId) items.push({ key: 'sl-album', label: 'End of this album', run: () => this.set('album', s) });
    if (this.mode) items.push('-', { key: 'sl-off', label: 'Turn Off Sleep Timer', icon: 'x', run: () => this.off() });
    Menu.open(anchor, items);
    // A heading says what this menu is (and, with a timer on, how long is left).
    this.grow(anchor, () => $('#menu').insertAdjacentHTML('afterbegin', `<div class="sleep-head">${icon('moon')}<span>${esc(this.mode ? this.sentence() : 'Sleep timer')}</span></div><hr>`));
  },
};


/* ---------- the player ---------- */
{
  const P = Player;

  // Desktop plays gaplessly: tick() loads the next song early and switches to it on time. Past the limit it must not,
  // so the song simply ends and onEnded → next(true) stops below.
  const tick = P.tick;
  P.tick = function () {
    if (Sleep.ends() && !this.volLocked && this.current()) {
      const nx = this.peekNext();
      if (nx && Sleep.blocks(nx)) { clearTimeout(this.gapTimer); this.gapTimer = null; return; }
    }
    return tick.apply(this, arguments);
  };

  const next = P.next;
  P.next = function (auto = false, why) {
    if (auto && Sleep.justStopped()) { this.note(`${why || 'ended'}: not moving on, the sleep timer has just stopped the music`); return; }
    if (auto && Sleep.ends() && this.queue.length) {
      const nx = this.peekNext();
      if (Sleep.blocks(nx)) { Sleep.stopAt(nx); return; }
    }
    return next.apply(this, arguments);
  };

  // Repeat one + "end of this song / album": onEnded starts the same song again with load(true); load it paused instead
  // (with Repeat One the album never ends, so its end is the end of this song).
  const ended = P.onEnded;
  P.onEnded = function () {
    Sleep.ending = true;
    try { return ended.apply(this, arguments); } finally { Sleep.ending = false; }
  };
  const load = P.load;
  P.load = function (autoplay) {
    if (autoplay && Sleep.ending && Sleep.ends() && this.repeat === 'one') {
      this.note('sleep timer: stopped at the end of the song (repeat one)');
      Sleep.forgetResumes();
      load.call(this, false);
      this.ownPause = Date.now();
      Sleep.done();
      return;
    }
    return load.apply(this, arguments);
  };

  // The fade: on top of the volume, the levelling and the crossfade (el._fade stays the crossfade's).
  const vol = P.applyVolume;
  P.applyVolume = function () {
    const r = vol.apply(this, arguments);
    const f = this.volLocked ? 1 : Sleep.factor();
    if (f < 1) this.els.forEach((el) => { el.volume = Math.max(0, Math.min(1, el.volume * f)); });
    return r;
  };

  // The listener plays again: the timer's stop is over.
  P.els.forEach((el) => el.addEventListener('play', () => { if (el === P.audio) Sleep.stoppedAt = 0; }));

  const time = P.onTime;
  P.onTime = function () {
    const r = time.apply(this, arguments);
    if (Sleep.mode === 'min') Sleep.check();
    return r;
  };
}

/* ---------- the menu entry: only in the playing song's "…" menu ---------- */
{
  const cur = actions['menu-current'];
  Object.assign(actions, {
    'menu-current': function (el) {
      const r = cur.apply(this, arguments);
      const m = $('#menu');
      if (Player.current() && !m.hidden && Menu.items && !Menu.items.some((x) => x.key === 'sleep')) {
        Menu.items.push('-', { key: 'sleep', label: 'Sleep Timer…', icon: 'moon', run: () => Sleep.menu(el) });
        Sleep.grow(el, () => m.insertAdjacentHTML('beforeend', `<hr><button role="menuitem" data-mi="sleep">${icon('moon')}Sleep Timer…</button>`));
      }
      return r;
    },
    'sleep-menu': (el) => Sleep.menu(el),
  });
}

Sleep.badges();
window.Sleep = Sleep;
