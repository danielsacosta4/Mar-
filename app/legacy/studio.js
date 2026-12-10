"use strict";
var _a;
STROKE.studio = '<path d="M3.5 17.5a8.5 8.5 0 0 1 17 0"/><path d="m12 17.5 4.5-6"/><path d="M6 12.2 7.2 13M12 9v1.4M18 12.2l-1.2.8"/><path d="M3 21h18"/>';
const MareAudio = {
  ctx: null,
  tap: null,
  out: null,
  on: false,
  // Computers only, with Web Audio.
  allowed() {
    return !Player.volLocked && !document.documentElement.classList.contains("touch") && !!(window.AudioContext || window.webkitAudioContext);
  },
  // A stream from another address (a Navidrome URL typed at login) would reach Web Audio as silence: never route it.
  sameOrigin() {
    if (!API.base) return true;
    try {
      return new URL(API.base, location.href).origin === location.origin;
    } catch {
      return false;
    }
  },
  // Call inside the click, before anything else that needs it (full screen). Resolves true once the music goes
  // through the sound path, false when it can't (then nothing was changed).
  begin() {
    var _a2, _b;
    if (!this.allowed()) return Promise.resolve(false);
    if (!this.ctx) {
      try {
        this.ctx = new (window.AudioContext || window.webkitAudioContext)();
      } catch {
        return Promise.resolve(false);
      }
      (_b = (_a2 = this.ctx).addEventListener) == null ? void 0 : _b.call(_a2, "statechange", () => {
        if (this.on && this.ctx.state !== "running" && this.ctx.state !== "closed") {
          Player.note("sound path ".concat(this.ctx.state, ", restarting it"));
          this.ctx.resume().catch(() => {
          });
        }
      });
    }
    const ctx = this.ctx;
    const resumed = ctx.state === "running" ? Promise.resolve() : ctx.resume().catch(() => {
    });
    return Promise.race([resumed, new Promise((r) => setTimeout(r, 2e3))]).then(() => this.connect());
  },
  connect() {
    const ctx = this.ctx;
    if (!ctx || ctx.state !== "running") return false;
    if (this.on) return true;
    if (!this.sameOrigin()) return false;
    const tap = ctx.createGain();
    tap.channelCount = 2;
    tap.channelCountMode = "explicit";
    tap.channelInterpretation = "speakers";
    const out = ctx.createGain();
    tap.connect(out);
    out.connect(ctx.destination);
    this.tap = tap;
    this.out = out;
    Player.els.forEach((el) => {
      if (el._gain) return;
      try {
        const g = ctx.createGain();
        const src = ctx.createMediaElementSource(el);
        src.connect(g);
        g.connect(tap);
        el._gain = g;
      } catch (e) {
        Player.note("sound path: a player couldn't be routed (".concat(e.name || e, ")"));
      }
    });
    this.on = true;
    Player.applyVolume();
    Player.note("sound path on (Studio)");
    return true;
  },
  // Branch for the display: one per opening, so the display may disconnect it freely.
  branch() {
    const b = this.ctx.createGain();
    b.channelCount = 2;
    b.channelCountMode = "explicit";
    b.channelInterpretation = "speakers";
    this.tap.connect(b);
    return b;
  },
  set(param, v) {
    if (isFinite(v) && param.value !== v) param.value = v;
  }
};
{
  const P = Player, vol = P.applyVolume;
  P.applyVolume = function() {
    if (!MareAudio.on) return vol.apply(this, arguments);
    const real = this.els, v = this.vol;
    const stand = real.map((el) => ({ _song: el._song, _fade: el._fade, _offset: el._offset, _local: el._local, volume: 1 }));
    this.els = stand;
    this.vol = 1;
    let r;
    try {
      r = vol.apply(this, arguments);
    } finally {
      this.els = real;
      this.vol = v;
    }
    real.forEach((el, i) => {
      if (!el._gain) {
        el.volume = Math.max(0, Math.min(1, v * stand[i].volume));
        return;
      }
      if (el.volume !== 1) el.volume = 1;
      MareAudio.set(el._gain.gain, stand[i].volume);
    });
    MareAudio.set(MareAudio.out.gain, v);
    return r;
  };
  P.els.forEach((el) => el.addEventListener("play", () => {
    if (MareAudio.on && MareAudio.ctx.state !== "running") MareAudio.ctx.resume().catch(() => {
    });
  }));
}
const StudioHost = {
  box: null,
  lock: null,
  still: null,
  wakes: 0,
  available() {
    return MareAudio.allowed();
  },
  // Opened from a click or a key (both count as the listener's own action, which sound and full screen need).
  open() {
    var _a2, _b;
    if (this.box || !this.available()) return;
    const ready = MareAudio.begin();
    const box = document.createElement("div");
    box.className = "studio";
    box.id = "studio";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Studio");
    box.innerHTML = '<div class="studio-stage"></div><div class="studio-note" hidden></div>\n      <button class="studio-close" data-act="studio-close" aria-label="Close Studio" title="Close (Esc)">'.concat(icon("x"), "</button>");
    document.body.appendChild(box);
    this.box = box;
    this.fs = false;
    document.documentElement.classList.add("studio-on");
    const full = () => {
      var _a3, _b2;
      if (this.box !== box) return;
      try {
        const p = box.requestFullscreen ? box.requestFullscreen({ navigationUI: "hide" }) : (_a3 = box.webkitRequestFullscreen) == null ? void 0 : _a3.call(box);
        (_b2 = p == null ? void 0 : p.catch) == null ? void 0 : _b2.call(p, () => {
        });
      } catch {
      }
    };
    if (((_a2 = MareAudio.ctx) == null ? void 0 : _a2.state) === "running") full();
    else Promise.race([ready, new Promise((r) => setTimeout(r, 800))]).then(full);
    box.addEventListener("mousemove", () => this.moved());
    this.moved();
    this.wake();
    if ((_b = window.Atlas) == null ? void 0 : _b.spin) {
      this.atlasSpin = true;
      Atlas.spin = false;
    }
    Menu.close();
    this.start(box, ready);
  },
  async start(box, ready) {
    const [ok, loaded] = await Promise.all([ready, this.load()]);
    if (this.box !== box) return;
    const note = $(".studio-note", box);
    if (!loaded) {
      note.hidden = false;
      note.innerHTML = "<p>The Studio display couldn't be loaded. Check the connection and try again.</p>";
      return;
    }
    if (!ok) {
      note.hidden = false;
      note.innerHTML = "<p>".concat(MareAudio.sameOrigin() ? "The browser didn't let Mar\xE9 listen to the music, so the meters can't move." : "The meters only work when Mar\xE9 and Navidrome share one address (the music comes from another one).", "</p>\n        ").concat(MareAudio.sameOrigin() ? '<button class="btn" data-act="studio-retry">Try again</button>' : "");
      return;
    }
    note.hidden = true;
    this.node = MareAudio.branch();
    try {
      window.Studio.open({ el: $(".studio-stage", box), audio: { ctx: MareAudio.ctx, node: this.node }, info: () => this.info(), close: () => this.close() });
    } catch (e) {
      note.hidden = false;
      note.innerHTML = "<p>The Studio display stopped: ".concat(esc(e.message || e), "</p>");
    }
  },
  // The meters couldn't start: a click on "Try again" is a new chance to start the sound.
  retry() {
    if (!this.box) return;
    $(".studio-note", this.box).innerHTML = "<p>Starting\u2026</p>";
    this.start(this.box, MareAudio.begin());
  },
  close() {
    var _a2, _b, _c, _d, _e, _f, _g, _h, _i, _j, _k, _l;
    const box = this.box;
    if (!box || this.closing) return;
    this.closing = true;
    try {
      if (this.node) (_b = (_a2 = window.Studio) == null ? void 0 : _a2.close) == null ? void 0 : _b.call(_a2);
    } catch {
    }
    try {
      (_c = this.node) == null ? void 0 : _c.disconnect();
    } catch {
    }
    this.node = null;
    const fsEl = document.fullscreenElement || document.webkitFullscreenElement;
    if (fsEl === box) (_g = (_f = ((_d = document.exitFullscreen) == null ? void 0 : _d.call(document)) || ((_e = document.webkitExitFullscreen) == null ? void 0 : _e.call(document))) == null ? void 0 : _f.catch) == null ? void 0 : _g.call(_f, () => {
    });
    clearTimeout(this.still);
    (_k = (_i = (_h = this.lock) == null ? void 0 : _h.release) == null ? void 0 : (_j = _i.call(_h)).catch) == null ? void 0 : _k.call(_j, () => {
    });
    this.lock = null;
    box.remove();
    this.box = null;
    this.closing = false;
    document.documentElement.classList.remove("studio-on");
    if (this.atlasSpin) {
      this.atlasSpin = false;
      Atlas.spin = true;
      (_l = Atlas.turn) == null ? void 0 : _l.call(Atlas);
    }
  },
  // The pointer hides after 3 s without moving (and the close button with it).
  moved() {
    const box = this.box;
    if (!box) return;
    box.classList.remove("still");
    clearTimeout(this.still);
    this.still = setTimeout(() => box.classList.add("still"), 3e3);
  },
  // Keep the screen on. The browser drops the lock when the page is hidden: taken again when it is back.
  async wake() {
    var _a2;
    if (!this.box || this.lock || document.hidden || !navigator.wakeLock) return;
    this.wakes++;
    try {
      const l = await navigator.wakeLock.request("screen");
      if (!this.box) {
        l.release().catch(() => {
        });
        return;
      }
      this.lock = l;
      (_a2 = l.addEventListener) == null ? void 0 : _a2.call(l, "release", () => {
        if (this.lock === l) this.lock = null;
      });
    } catch {
    }
  },
  // The display bundle, fetched once (like hicheck.js).
  load() {
    if (window.Studio) return Promise.resolve(true);
    if (this.loading) return this.loading;
    const v = window.MARE_VERSION, get = (tag, attrs) => new Promise((res) => {
      const n = document.createElement(tag);
      Object.assign(n, attrs);
      n.onload = () => res(true);
      n.onerror = () => {
        n.remove();
        res(false);
      };
      document.head.appendChild(n);
    });
    this.loading = Promise.all([get("link", { rel: "stylesheet", href: "studio-display.css?v=".concat(v) }), get("script", { src: "studio-display.js?v=".concat(v) })]).then(([css, js]) => {
      const ok = css && js && !!window.Studio;
      if (!ok) this.loading = null;
      return ok;
    });
    return this.loading;
  },
  // The playing song, for the display. Kept cheap: the parts that don't change are worked out once per song.
  info() {
    var _a2;
    const s = Player.current();
    if (!s) return null;
    const pos = Player.pos();
    if (this.song !== s || this.idx !== Player.index || pos < this.lastPos - 5 && pos < 3) {
      this.song = s;
      this.idx = Player.index;
      this.seq = (this.seq || 0) + 1;
      this.cover = s.coverArt ? API.cover(s.coverArt, 600) : "";
      this.tint = this.tintOf(this.cover, () => this.song === s);
      const n = Player.queue[Player.index + 1];
      this.nextCover = (n == null ? void 0 : n.coverArt) ? API.cover(n.coverArt, 600) : "";
      if (this.nextCover) this.tintOf(this.nextCover, () => false);
    }
    this.lastPos = pos;
    const q = $(".p-quality"), tg = (_a2 = s.replayGain) == null ? void 0 : _a2.trackGain, lv = Player.gainFor ? Player.gainFor(Player.audio) : 1;
    return {
      id: s.id,
      seq: this.seq,
      title: s.title || "",
      artist: s.artist || "",
      album: s.album || "",
      year: s.year || null,
      dur: Player.dur(),
      pos,
      playing: !Player.audio.paused,
      quality: q && !q.hidden ? q.textContent.trim() : "",
      bits: s.bitDepth || null,
      rate: s.samplingRate || null,
      tint: this.tint,
      cover: this.cover,
      nextCover: this.nextCover,
      lufs: isFinite(tg) && lv > 0 ? -18 - tg + 20 * Math.log10(lv) : void 0
    };
  },
  // The album colour as '#rrggbb': at once when it is already known, else when worked out (set() then stores it).
  tintOf(src, still) {
    const hex = (rgb) => rgb && "#" + rgb.map((x) => x.toString(16).padStart(2, "0")).join("");
    if (!src) return null;
    if (tintCache.has(src)) return hex(tintCache.get(src));
    extractTint(src).then((rgb) => {
      if (still() && rgb) this.tint = hex(rgb);
    });
    return null;
  }
};
document.addEventListener("fullscreenchange", () => {
  const b = StudioHost.box;
  if (!b) return;
  if (document.fullscreenElement === b) StudioHost.fs = true;
  else if (StudioHost.fs) StudioHost.close();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && StudioHost.box) StudioHost.wake();
});
document.addEventListener("keydown", (e) => {
  if (StudioHost.box && e.key === "Escape") {
    e.preventDefault();
    e.stopPropagation();
    StudioHost.close();
    return;
  }
  if (e.key !== "s" && e.key !== "S") return;
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable || e.metaKey || e.ctrlKey || e.altKey || e.repeat) return;
  if (StudioHost.box) {
    StudioHost.close();
    return;
  }
  if ($("#app").hidden || !$("#menu").hidden || $(".sheet") || !StudioHost.available()) return;
  e.preventDefault();
  StudioHost.open();
}, true);
Object.assign(actions, {
  studio: () => StudioHost.open(),
  "studio-close": () => StudioHost.close(),
  "studio-retry": () => StudioHost.retry()
});
(_a = $(".np-meta .np-heart")) == null ? void 0 : _a.insertAdjacentHTML("beforebegin", '<button class="icon-btn np-studio" data-act="studio" aria-label="Studio" title="Studio (S)"'.concat(window.AudioContext || window.webkitAudioContext ? "" : " hidden", ">").concat(icon("studio"), "</button>"));
{
  const cur = actions["menu-current"];
  actions["menu-current"] = function(el) {
    var _a2;
    const r = cur.apply(this, arguments);
    const m = $("#menu");
    if (StudioHost.available() && Player.current() && !m.hidden && Menu.items && !Menu.items.some((x) => x.key === "studio")) {
      Menu.items.push({ key: "studio", label: "Studio", icon: "studio", run: () => StudioHost.open() });
      const add = () => m.insertAdjacentHTML("beforeend", '<button role="menuitem" data-mi="studio">'.concat(icon("studio"), "Studio</button>"));
      if ((_a2 = window.Sleep) == null ? void 0 : _a2.grow) Sleep.grow(el, add);
      else add();
    }
    return r;
  };
}
window.MareAudio = MareAudio;
window.StudioHost = StudioHost;
