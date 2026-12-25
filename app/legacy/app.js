"use strict";
var _a, _b;
window.MARE_VERSION = "1.11.1";
try {
  if (window.MARE_V && window.MARE_V !== window.MARE_VERSION && sessionStorage.getItem("mare.mix") !== window.MARE_VERSION) {
    sessionStorage.setItem("mare.mix", window.MARE_VERSION);
    location.reload();
  }
} catch {
}
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (s) => String(s != null ? s : "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fmtTime = (sec) => {
  sec = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  return h ? "".concat(h, ":").concat(String(m).padStart(2, "0"), ":").concat(String(s).padStart(2, "0")) : "".concat(m, ":").concat(String(s).padStart(2, "0"));
};
const fmtLong = (sec) => {
  const m = Math.round((sec || 0) / 60);
  if (m < 60) return "".concat(m, " minute").concat(m === 1 ? "" : "s");
  const h = Math.floor(m / 60), r = m % 60;
  return "".concat(h, " hour").concat(h === 1 ? "" : "s").concat(r ? ", ".concat(r, " min") : "");
};
const plural = (n, w) => "".concat(n, " ").concat(w).concat(n === 1 ? "" : "s");
const shuffleArr = (arr) => {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
};
const spread = (songs) => {
  var _a2;
  const pool = songs.slice(), out = [], left = /* @__PURE__ */ new Map();
  pool.forEach((s) => left.set(s.artist, (left.get(s.artist) || 0) + 1));
  while (pool.length) {
    const last = (_a2 = out[out.length - 1]) == null ? void 0 : _a2.artist;
    let most = null;
    left.forEach((n, a) => {
      if (a !== last && (most === null || n > left.get(most))) most = a;
    });
    let i = most !== null && left.get(most) * 2 > pool.length ? pool.findIndex((s2) => s2.artist === most) : pool.findIndex((s2) => s2.artist !== last);
    if (i < 0) i = 0;
    const s = pool.splice(i, 1)[0];
    left.set(s.artist, left.get(s.artist) - 1);
    out.push(s);
  }
  return out;
};
const shuffled = (songs) => spread(shuffleArr(songs));
const favourUnheard = (songs, n) => {
  const now = Date.now(), DAY = 864e5;
  const weight = (s) => {
    const t = s.played ? Date.parse(s.played) : 0;
    if (!t) return 4;
    const days = (now - t) / DAY;
    return days > 180 ? 3 : days > 30 ? 2 : days > 7 ? 1 : days > 1 ? 0.25 : 0.1;
  };
  return songs.map((s) => ({ s, k: Math.random() ** (1 / weight(s)) })).sort((a, b) => b.k - a.k).slice(0, n).map((x) => x.s);
};
const playedFrom = (n, when = "", have = "You") => n === 1 ? "".concat(have, " played a song from it once").concat(when, ".") : "".concat(have, " played songs from it ").concat(n.toLocaleString(), " times").concat(when, ".");
const dayOrder = (list) => {
  const day = (/* @__PURE__ */ new Date()).toDateString();
  const h = (s) => {
    let x = 2166136261;
    for (let i = 0; i < s.length; i++) x = Math.imul(x ^ s.charCodeAt(i), 16777619);
    x ^= x >>> 15;
    return Math.imul(x, 2246822519) >>> 0;
  };
  return list.map((a) => [h(day + a.id), a]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
};
const debounce = (fn, ms) => {
  let t;
  return (...a) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...a), ms);
  };
};
const store = {
  get(k, d = null) {
    try {
      const v = localStorage.getItem("mare." + k);
      return v == null ? d : JSON.parse(v);
    } catch {
      return d;
    }
  },
  // Browsers give a site about 5 million characters. When they are used up, make room by forgetting answers that can be
  // asked for again; if that isn't enough, say so (up to 1.10.0 it was silent, and the queue was gone after a reload).
  set(k, v) {
    const key = "mare." + k;
    let s;
    try {
      s = JSON.stringify(v);
      localStorage.setItem(key, s);
      return true;
    } catch {
    }
    if (s === void 0) return false;
    this.sweep(!AGAIN.some(([p]) => k.startsWith(p)));
    try {
      localStorage.setItem(key, s);
      return true;
    } catch {
    }
    if (!AGAIN.some(([p]) => k.startsWith(p)) && !this.said) {
      this.said = true;
      toast("This browser's storage for Mar\xE9 is full: your latest changes may be gone after a reload.", 8e3);
    }
    return false;
  },
  del(k) {
    try {
      localStorage.removeItem("mare." + k);
    } catch {
    }
  },
  // Forget remembered answers that are too old to be used (all: every one of them). Runs a while after each start.
  sweep(all) {
    let n = 0;
    try {
      for (const key of Object.keys(localStorage)) {
        const hit = AGAIN.find(([p]) => key.startsWith("mare." + p));
        if (!hit) continue;
        const m = all ? null : /"t":(\d+)/.exec((localStorage.getItem(key) || "").slice(0, 40));
        if (all || !m || Date.now() - m[1] > hit[1] * 864e5) {
          localStorage.removeItem(key);
          n++;
        }
      }
    } catch {
    }
    return n;
  }
};
const AGAIN = [["lbc.", 2], ["hist.day.", 7], ["m.", 30], ["mb.artist.", 30], ["mb.rg.", 7]];
const plainText = (html) => {
  const d = new DOMParser().parseFromString(String(html || ""), "text/html");
  d.querySelectorAll("a, script, style, template, noscript").forEach((x) => x.remove());
  return (d.body ? d.body.textContent : "").replace(/\s+/g, " ").trim();
};
const md5 = (() => {
  const K = Array.from({ length: 64 }, (_, i) => Math.floor(Math.abs(Math.sin(i + 1)) * 4294967296) | 0);
  const S = [
    7,
    12,
    17,
    22,
    7,
    12,
    17,
    22,
    7,
    12,
    17,
    22,
    7,
    12,
    17,
    22,
    5,
    9,
    14,
    20,
    5,
    9,
    14,
    20,
    5,
    9,
    14,
    20,
    5,
    9,
    14,
    20,
    4,
    11,
    16,
    23,
    4,
    11,
    16,
    23,
    4,
    11,
    16,
    23,
    4,
    11,
    16,
    23,
    6,
    10,
    15,
    21,
    6,
    10,
    15,
    21,
    6,
    10,
    15,
    21,
    6,
    10,
    15,
    21
  ];
  return (str) => {
    const bytes = new TextEncoder().encode(str);
    const len = bytes.length, n = ((len + 8 >> 6) + 1) * 16, w = new Uint32Array(n);
    for (let i = 0; i < len; i++) w[i >> 2] |= bytes[i] << i % 4 * 8;
    w[len >> 2] |= 128 << len % 4 * 8;
    w[n - 2] = len * 8 >>> 0;
    w[n - 1] = Math.floor(len / 536870912) >>> 0;
    let a0 = 1732584193, b0 = 4023233417 | 0, c0 = 2562383102 | 0, d0 = 271733878;
    for (let o = 0; o < n; o += 16) {
      let A = a0, B = b0, C = c0, D = d0;
      for (let i = 0; i < 64; i++) {
        let F, g;
        if (i < 16) {
          F = B & C | ~B & D;
          g = i;
        } else if (i < 32) {
          F = D & B | ~D & C;
          g = (5 * i + 1) % 16;
        } else if (i < 48) {
          F = B ^ C ^ D;
          g = (3 * i + 5) % 16;
        } else {
          F = C ^ (B | ~D);
          g = 7 * i % 16;
        }
        F = F + A + K[i] + w[o + g] | 0;
        A = D;
        D = C;
        C = B;
        B = B + (F << S[i] | F >>> 32 - S[i]) | 0;
      }
      a0 = a0 + A | 0;
      b0 = b0 + B | 0;
      c0 = c0 + C | 0;
      d0 = d0 + D | 0;
    }
    return [a0, b0, c0, d0].map((x) => {
      let s = "";
      for (let j = 0; j < 4; j++) s += (x >>> j * 8 & 255).toString(16).padStart(2, "0");
      return s;
    }).join("");
  };
})();
const STROKE = {
  home: '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  album: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/>',
  artist: '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z"/><path d="M18.5 11v1a6.5 6.5 0 0 1-13 0v-1"/><path d="M12 18.5V21"/>',
  song: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  playlist: '<path d="M3 6h13M3 12h9M3 18h9"/><path d="M20 4v11"/><circle cx="17.5" cy="16.5" r="2.5"/>',
  library: '<path d="M4 4v16M8 6v14M12 6v14"/><path d="m16 6 4 14"/>',
  heart: '<path d="M12 20s-7.5-4.6-9.2-9.4C1.6 7.2 3.8 4 7.2 4c2 0 3.6 1.1 4.8 2.8C13.2 5.1 14.8 4 16.8 4c3.4 0 5.6 3.2 4.4 6.6C19.5 15.4 12 20 12 20Z"/>',
  shuffle: '<path d="M16 3h5v5"/><path d="M4 20 21 3"/><path d="M21 16v5h-5"/><path d="m15 15 6 6"/><path d="m4 4 5 5"/>',
  repeat: '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
  repeat1: '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/><path d="M11 10h1.5v5"/>',
  queue: '<path d="M3 6h18M3 12h18M3 18h11"/>',
  volume: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/>',
  volumeLow: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  back: '<path d="m15 5-7 7 7 7"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
  playNext: '<path d="M3 6h12M3 12h8M3 18h8"/><path d="m15 13 6 3.5-6 3.5z"/>',
  addQueue: '<path d="M3 6h14M3 12h10M3 18h7"/><path d="M18 14v7M14.5 17.5h7"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  radio: '<circle cx="12" cy="12" r="2"/><path d="M16.24 7.76a6 6 0 0 1 0 8.49M7.76 16.24a6 6 0 0 1 0-8.49M19.07 4.93a10 10 0 0 1 0 14.14M4.93 19.07a10 10 0 0 1 0-14.14"/>',
  lyrics: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z"/><path d="M9 10h6M9 14h4"/>',
  sparkle: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>'
};
const FILL = {
  play: '<path d="M7 4.6v14.8a1 1 0 0 0 1.5.126l12.3-7.4a1 1 0 0 0 0-1.72L8.5 3.74A1 1 0 0 0 7 4.6z"/>',
  pause: '<rect x="6" y="4" width="4.2" height="16" rx="1.2"/><rect x="13.8" y="4" width="4.2" height="16" rx="1.2"/>',
  next: '<path d="M2.5 6.6v10.8a.8.8 0 0 0 1.25.66L11.5 13v4.4a.8.8 0 0 0 1.25.66l8.3-5.4a.8.8 0 0 0 0-1.33l-8.3-5.4a.8.8 0 0 0-1.25.67V11L3.75 5.94a.8.8 0 0 0-1.25.66z"/>',
  prev: '<path d="M21.5 6.6v10.8a.8.8 0 0 1-1.25.66L12.5 13v4.4a.8.8 0 0 1-1.25.66l-8.3-5.4a.8.8 0 0 1 0-1.33l8.3-5.4a.8.8 0 0 1 1.25.67V11l7.75-5.06a.8.8 0 0 1 1.25.66z"/>',
  more: '<circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/>',
  heartFill: '<path d="M12 20s-7.5-4.6-9.2-9.4C1.6 7.2 3.8 4 7.2 4c2 0 3.6 1.1 4.8 2.8C13.2 5.1 14.8 4 16.8 4c3.4 0 5.6 3.2 4.4 6.6C19.5 15.4 12 20 12 20Z"/>'
};
const icon = (name) => FILL[name] ? '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'.concat(FILL[name], "</svg>") : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'.concat(STROKE[name] || "", "</svg>");
const heartIcon = (on) => icon(on ? "heartFill" : "heart");
function paintIcons(root = document) {
  $$("[data-icon]", root).forEach((el) => {
    el.innerHTML = icon(el.dataset.icon);
  });
}
const API = {
  base: "",
  user: "",
  token: "",
  salt: "",
  CLIENT: "Mare",
  load() {
    const s = store.get("session");
    if (!s) return false;
    Object.assign(this, s);
    return true;
  },
  save() {
    store.set("session", { base: this.base, user: this.user, token: this.token, salt: this.salt });
  },
  clear() {
    store.del("session");
    store.del("front");
    this.user = this.token = this.salt = "";
    try {
      caches.delete("mare-pages");
    } catch {
    }
  },
  params(extra = {}) {
    const p = new URLSearchParams({ u: this.user, t: this.token, s: this.salt, v: "1.16.1", c: this.CLIENT, f: "json" });
    for (const [k, v] of Object.entries(extra)) {
      if (v == null || v === "") continue;
      if (Array.isArray(v)) v.forEach((x) => p.append(k, x));
      else p.append(k, v);
    }
    return p;
  },
  url(method, extra) {
    return "".concat(this.base, "/rest/").concat(method, "?").concat(this.params(extra));
  },
  cache: /* @__PURE__ */ new Map(),
  // timeout (ms): give up when no answer arrives in time (a ping has 4 s: a server that doesn't answer counts as gone).
  async call(method, extra = {}, { cache = 0, timeout = method === "ping" ? 4e3 : 0 } = {}) {
    const url = this.url(method, extra);
    const key = method + JSON.stringify(extra);
    if (cache) {
      const hit = this.cache.get(key);
      if (hit && Date.now() - hit.t < cache) return hit.v;
    }
    let res, timer;
    const ac = timeout && typeof AbortController === "function" ? new AbortController() : null;
    if (ac) timer = setTimeout(() => ac.abort(), timeout);
    try {
      res = await fetch(url, { headers: { Accept: "application/json" }, ...ac ? { signal: ac.signal } : {} });
    } catch {
      clearTimeout(timer);
      throw gone("Can't reach the server. Check your connection.");
    }
    if (!res.ok) {
      clearTimeout(timer);
      if (GONE.includes(res.status)) throw gone("Navidrome isn't answering. It may be restarting.", res.status);
      throw new ApiError("Server returned ".concat(res.status, "."), res.status);
    }
    let json;
    try {
      json = await res.json();
    } catch (e) {
      if (e && e.name === "AbortError") throw gone("Can't reach the server. Check your connection.");
      throw e;
    } finally {
      clearTimeout(timer);
    }
    const body = json["subsonic-response"];
    if (!body || body.status !== "ok") {
      const err = (body == null ? void 0 : body.error) || {};
      if ((err.code === 40 || err.code === 41) && !this.signing) {
        SignIn.refused(err.code);
        throw new ApiError("Navidrome turned your sign-in away. Mar\xE9 tries again in a moment.", err.code);
      }
      throw new ApiError(err.message || "Request failed.", err.code);
    }
    if (SignIn.at && !res.headers.get("X-Mare-Offline") && method === "ping") SignIn.accepted();
    if (res.headers.get("X-Mare-Offline")) Object.defineProperty(body, "fromMemory", { value: true });
    else if (cache) {
      for (const [k, x] of this.cache) if (Date.now() - x.t > 30 * MIN) this.cache.delete(k);
      this.cache.set(key, { t: Date.now(), v: body });
    }
    return body;
  },
  bust() {
    this.cache.clear();
  },
  cover(id, size = 300) {
    return id ? this.url("getCoverArt", { id, size }) : "";
  },
  stream(id, extra) {
    return this.url("stream", { id, ...extra || {} });
  },
  async login(base, user, pass) {
    const was = { base: this.base, user: this.user, token: this.token, salt: this.salt };
    this.base = (base || "").trim().replace(/\/+$/, "");
    this.user = user.trim();
    this.salt = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");
    this.token = md5(pass + this.salt);
    this.signing = true;
    try {
      await this.call("ping", {}, { timeout: 3e4 });
    } catch (e) {
      Object.assign(this, was);
      throw e;
    } finally {
      this.signing = false;
    }
    if (was.user && (was.user !== this.user || (was.base || "") !== this.base)) {
      this.save();
      store.del("player");
      store.del("catalog");
      store.del("front");
      this.other = true;
      return;
    }
    this.save();
  }
};
class ApiError extends Error {
  constructor(msg, code) {
    super(msg);
    this.code = code;
  }
}
const GONE = [502, 503, 504];
const gone = (msg, code = 0) => Object.assign(new ApiError(msg, code), { gone: true });
const SignIn = {
  at: 0,
  tries: 0,
  WAIT: 25e3,
  refused(code) {
    if (this.at) return;
    this.at = Date.now();
    this.tries = 0;
    if (code === 41) {
      this.ask();
      return;
    }
    let bar = $("#signin-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "signin-bar";
      bar.className = "offline-bar";
      bar.innerHTML = '<span role="status">Navidrome turned your sign-in away. Trying again in a moment.</span><button class="ob-link">Sign in</button>';
      $(".ob-link", bar).onclick = () => this.ask();
      document.body.appendChild(bar);
    }
    this.again();
  },
  again() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      if (!this.at) return;
      API.call("ping").catch((e) => {
        if (!this.at) return;
        if ((e.code === 40 || e.code === 41) && ++this.tries >= 2) this.ask();
        else this.again();
      });
    }, this.WAIT);
  },
  accepted() {
    var _a2;
    this.at = 0;
    clearTimeout(this.timer);
    (_a2 = $("#signin-bar")) == null ? void 0 : _a2.remove();
    Player.netBack();
    if ($('#main > .empty [data-act="reload"]')) UI.render();
  },
  // It stays refused (the password was changed): ask for it. The music, the queue and the place in it are kept.
  ask() {
    var _a2;
    this.asked = true;
    clearTimeout(this.timer);
    $("#np").hidden = true;
    UI.block();
    (_a2 = $("#signin-bar")) == null ? void 0 : _a2.remove();
    showLogin("Navidrome doesn't accept your sign-in any more. Sign in again; your queue is kept.");
  }
};
const MIN = 60 * 1e3;
const albums = async (type, size = 30, offset = 0, extra = {}) => {
  var _a2;
  return ((_a2 = (await API.call("getAlbumList2", { type, size, offset, ...extra }, { cache: type === "random" ? 0 : 2 * MIN })).albumList2) == null ? void 0 : _a2.album) || [];
};
const Songs = /* @__PURE__ */ new Map();
const SLIM = [
  "id",
  "title",
  "artist",
  "artistId",
  "displayArtist",
  "album",
  "albumId",
  "coverArt",
  "duration",
  "track",
  "discNumber",
  "year",
  "genre",
  "suffix",
  "bitRate",
  "bitDepth",
  "samplingRate",
  "replayGain",
  "starred",
  "userRating",
  "played",
  "playCount",
  "musicBrainzId",
  "size",
  "isDir"
];
const slimSong = (s) => Object.fromEntries(SLIM.filter((k) => s[k] != null).map((k) => [k, s[k]]));
const Lists = /* @__PURE__ */ new Map();
let listSeq = 0;
function register(songs) {
  return (songs || []).map((s) => {
    const prev = Songs.get(s.id);
    const merged = prev ? Object.assign(prev, s) : s;
    Songs.set(s.id, merged);
    return merged;
  });
}
function newList(songs) {
  const id = "l" + ++listSeq;
  Lists.set(id, register(songs));
  if (Lists.size > 40) Lists.delete(Lists.keys().next().value);
  return id;
}
const tintCache = /* @__PURE__ */ new Map();
function extractTint(src) {
  if (!src) return Promise.resolve(null);
  if (tintCache.has(src)) return Promise.resolve(tintCache.get(src));
  let id = "";
  try {
    const u = new URL(src, location.href);
    id = u.searchParams.get("id") ? "".concat(u.searchParams.get("id")) : "";
  } catch {
  }
  const saved = id && (store.get("tints") || {})[id];
  if (saved) {
    tintCache.set(src, saved);
    return Promise.resolve(saved);
  }
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      try {
        const N = 32;
        const c = document.createElement("canvas");
        c.width = c.height = N;
        const ctx = c.getContext("2d", { willReadFrequently: true });
        ctx.drawImage(img, 0, 0, N, N);
        const d = ctx.getImageData(0, 0, N, N).data;
        const buckets = Array.from({ length: 12 }, () => [0, 0, 0, 0]);
        const all = [0, 0, 0, 0];
        for (let i = 0; i < d.length; i += 4) {
          const R = d[i], G = d[i + 1], B = d[i + 2];
          const max = Math.max(R, G, B), min = Math.min(R, G, B);
          all[0] += R;
          all[1] += G;
          all[2] += B;
          all[3]++;
          const sat = max ? (max - min) / max : 0, val = max / 255;
          if (sat < 0.3 || val < 0.2) continue;
          let h;
          if (max === R) h = ((G - B) / (max - min) + 6) % 6;
          else if (max === G) h = (B - R) / (max - min) + 2;
          else h = (R - G) / (max - min) + 4;
          const k = Math.floor(h * 2) % 12, w = sat * val;
          const bk = buckets[k];
          bk[0] += R * w;
          bk[1] += G * w;
          bk[2] += B * w;
          bk[3] += w;
        }
        const best = buckets.reduce((a, b) => b[3] > a[3] ? b : a);
        const rgb = best[3] > all[3] * 0.08 ? [best[0] / best[3], best[1] / best[3], best[2] / best[3]] : [all[0] / all[3], all[1] / all[3], all[2] / all[3]];
        const out = rgb.map((v) => Math.round(Math.min(255, Math.max(0, v))));
        tintCache.set(src, out);
        if (id) {
          const all2 = store.get("tints") || {}, keys = Object.keys(all2);
          if (keys.length > 600) keys.slice(0, 200).forEach((k) => delete all2[k]);
          all2[id] = out;
          store.set("tints", all2);
        }
        resolve(out);
      } catch {
        resolve(null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = src;
  });
}
function inkOn(rgb) {
  const lin = (v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const L = 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]);
  return (L + 0.05) / 0.0566 >= 1.05 / (L + 0.05) ? "dark" : "light";
}
const INK = { dark: "17, 17, 17", light: "250, 248, 243" };
function setColour(el, rgb, name = "tint") {
  if (!el || !rgb) return;
  const ink = inkOn(rgb);
  el.style.setProperty("--".concat(name), rgb.join(", "));
  el.style.setProperty("--".concat(name === "tint" ? "on-tint" : name + "-on"), INK[ink]);
  if (name === "tint") el.dataset.ink = ink;
}
async function applyTint(el, src) {
  setColour(el, await extractTint(src));
}
function toast(msg, ms = 1800) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove("show"), ms);
}
const artImg = (id, size, alt = "") => id ? '<img loading="lazy" src="'.concat(esc(API.cover(id, size)), '" alt="').concat(esc(alt), '">') : '<div class="art-fallback">'.concat(icon("song"), "</div>");
function albumCard(a) {
  return '<a class="card" href="#/album/'.concat(esc(a.id), '">\n    <div class="art">').concat(artImg(a.coverArt, 300), '\n      <button class="art-play" data-act="play-album" data-id="').concat(esc(a.id), '" aria-label="Play ').concat(esc(a.name), '">').concat(icon("play"), '</button>\n    </div>\n    <div class="card-title">').concat(esc(a.name), '</div>\n    <div class="card-sub">').concat(esc(a.artist || ""), "</div>\n  </a>");
}
function artistCard(a) {
  return '<a class="card card-round" href="#/artist/'.concat(esc(a.id), '">\n    <div class="art">').concat(a.coverArt ? artImg(a.coverArt, 300) : '<div class="art-fallback">'.concat(icon("artist"), "</div>"), '\n      <button class="art-play" data-act="play-artist" data-id="').concat(esc(a.id), '" aria-label="Play ').concat(esc(a.name), '">').concat(icon("play"), '</button>\n    </div>\n    <div class="card-title">').concat(esc(a.name), "</div>\n  </a>");
}
function playlistCard(p) {
  return '<a class="card" href="#/playlist/'.concat(esc(p.id), '">\n    <div class="art">').concat(artImg(p.coverArt, 300), '\n      <button class="art-play" data-act="play-playlist" data-id="').concat(esc(p.id), '" aria-label="Play ').concat(esc(p.name), '">').concat(icon("play"), '</button>\n    </div>\n    <div class="card-title">').concat(esc(p.name), '</div>\n    <div class="card-sub">').concat(plural(p.songCount || 0, "song"), "</div>\n  </a>");
}
function section(title, body, link) {
  return '<section class="section">\n    <div class="section-head"><h2>'.concat(esc(title), "</h2>").concat(link ? '<a href="'.concat(esc(link), '">See all</a>') : "", "</div>\n    ").concat(body, "\n  </section>");
}
const shelf = (items, card = albumCard) => items.length ? '<div class="shelf">'.concat(items.map(card).join(""), "</div>") : "";
const grid = (items, card = albumCard) => '<div class="grid">'.concat(items.map(card).join(""), "</div>");
function longGrid(el, items, card = albumCard) {
  let n = 60;
  el.outerHTML = '<div id="album-grid" class="grid">'.concat(items.slice(0, n).map((x) => card(x)).join(""), '</div>\n    <div class="load-more"><button class="btn" id="more"').concat(items.length > n ? "" : " hidden", ">Load more</button></div>");
  $("#more").onclick = () => {
    $("#album-grid").insertAdjacentHTML("beforeend", items.slice(n, n += 60).map((x) => card(x)).join(""));
    $("#more").hidden = n >= items.length;
  };
}
function trackRows(songs, { art = false, album = true, numbers = "track", discs = false, sides = false, into = null, plays = null } = {}) {
  const grow = !!into && Lists.has(into);
  const listId = grow ? into : newList(songs);
  const list = Lists.get(listId), from = grow ? list.length : 0;
  if (grow) {
    list.push(...register(songs));
    Lists.delete(listId);
    Lists.set(listId, list);
  }
  const row = (s, i) => {
    const num = numbers === "track" ? s.track || i + 1 : i + 1;
    const heard = plays ? plays.get(s.id) : s.playCount;
    const lead = art ? '<img class="t-thumb" loading="lazy" src="'.concat(esc(API.cover(s.coverArt, 80)), '" alt="">') : '<span class="t-num" data-num="'.concat(num, '">').concat(num, "</span>");
    return '<div class="track" data-act="play-row" data-list="'.concat(listId, '" data-i="').concat(i, '" data-song="').concat(esc(s.id), '">\n      ').concat(lead, '\n      <div class="t-main">\n        <div class="t-title"><span class="t-name">').concat(esc(s.title), '</span><span class="t-rating">').concat(s.userRating ? "\u2605".repeat(s.userRating) : "", '</span></div>\n        <div class="t-sub">').concat(s.artistId ? '<a href="#/artist/'.concat(esc(s.artistId), '" data-stop>').concat(esc(s.artist), "</a>") : esc(s.artist || "")).concat(heard ? '<span class="t-plays"> \xB7 '.concat(plural(heard, "play"), "</span>") : "", "</div>\n      </div>\n      ").concat(art && album ? '<a class="t-album" href="#/album/'.concat(esc(s.albumId), '" data-stop>').concat(esc(s.album || ""), "</a>") : "", '\n      <button class="t-heart').concat(s.starred ? " on" : "", '" data-act="star" data-id="').concat(esc(s.id), '" aria-label="Favorite">').concat(heartIcon(!!s.starred), '</button>\n      <span class="t-dur">').concat(fmtTime(s.duration), '</span>\n      <button class="t-more" data-act="menu-song" data-id="').concat(esc(s.id), '" data-list="').concat(listId, '" data-i="').concat(i, '" aria-label="More">').concat(icon("more"), "</button>\n    </div>");
  };
  const multiDisc = (discs || sides) && new Set(list.map((s) => s.discNumber || 1)).size > 1;
  if (sides) {
    const groups = sideGroups(list, multiDisc);
    return '<div class="tracks sides'.concat(groups.length === 2 ? " two" : "", '">').concat(groups.map((g) => '<div class="side">'.concat(groups.length > 1 ? '<div class="side-head"><span class="cond">'.concat(esc(g.name), '</span><span class="label">').concat(Math.round(g.items.reduce((t, x) => t + (x.s.duration || 0), 0) / 60), " min</span></div>") : "").concat(g.items.map((x) => row(x.s, x.i)).join(""), "</div>")).join(""), "</div>");
  }
  let html = "";
  let lastDisc = null;
  list.forEach((s, i) => {
    if (i < from) return;
    if (multiDisc && (s.discNumber || 1) !== lastDisc) {
      lastDisc = s.discNumber || 1;
      html += '<div class="disc-label">Disc '.concat(lastDisc, "</div>");
    }
    html += row(s, i);
  });
  return '<div class="tracks'.concat(art ? " with-art" : "").concat(art && !album ? " no-album" : "", '">').concat(html, "</div>");
}
const accented = (t) => /[\u0300-\u036f]/.test(String(t || "").normalize("NFD"));
const titles = /* @__PURE__ */ new Set();
let titleWidth = window.innerWidth, titleTimer = 0;
window.addEventListener("resize", () => {
  clearTimeout(titleTimer);
  titleTimer = setTimeout(() => {
    if (window.innerWidth !== titleWidth) {
      titleWidth = window.innerWidth;
      [...titles].forEach((el) => fitTitle(el));
    }
  }, 120);
});
function fitTitle(el) {
  if (!el) return;
  titles.forEach((x) => {
    if (!x.isConnected) titles.delete(x);
  });
  if (!el.isConnected) return;
  titles.add(el);
  if (!el.children.length && /\S\/\S/.test(el.textContent)) el.innerHTML = esc(el.textContent).replace(/\//g, "/<wbr>");
  const fit = () => {
    el.style.fontSize = "";
    const size = parseFloat(getComputedStyle(el).fontSize), room = el.clientWidth;
    const free = { overflowWrap: "normal", hyphens: "manual", width: "min-content", maxWidth: "none", flex: "none" };
    Object.assign(el.style, free);
    const word = el.getBoundingClientRect().width;
    for (const k in free) el.style[k] = "";
    if (word > room) el.style.fontSize = Math.max(28, Math.floor(size * room / word) - 1) + "px";
  };
  fit();
  if (document.fonts && document.fonts.status !== "loaded") document.fonts.ready.then(() => el.isConnected && fit());
}
const titleSize = (t) => {
  const n = String(t || "").length, c = [n > 48 ? "h-xlong" : n > 24 ? "h-long" : "", accented(t) ? "h-acc" : ""].filter(Boolean).join(" ");
  return c ? ' class="'.concat(c, '"') : "";
};
function sideGroups(list, multiDisc) {
  const items = list.map((s, i) => ({ s, i }));
  if (multiDisc) {
    const by = /* @__PURE__ */ new Map();
    items.forEach((x) => {
      const d = x.s.discNumber || 1;
      if (!by.has(d)) by.set(d, []);
      by.get(d).push(x);
    });
    return [...by].map(([d, g]) => ({ name: "Disc ".concat(d), items: g }));
  }
  if (items.length < 4) return [{ name: "", items }];
  const total = list.reduce((t, s) => t + (s.duration || 0), 0);
  let acc = 0, cut = 1, best = Infinity;
  for (let k = 1; k < items.length; k++) {
    acc += list[k - 1].duration || 0;
    const diff = Math.abs(total / 2 - acc);
    if (diff < best) {
      best = diff;
      cut = k;
    }
  }
  return [{ name: "Side A", items: items.slice(0, cut) }, { name: "Side B", items: items.slice(cut) }];
}
function markPlaying() {
  const cur = Player.current();
  const paused = Player.audio.paused;
  $$(".chart-row[data-song]").forEach((row) => row.classList.toggle("is-playing", !!cur && row.dataset.song === cur.id));
  $$(".track").forEach((row) => {
    const on = !!cur && row.dataset.song === cur.id;
    row.classList.toggle("is-playing", on);
    row.classList.toggle("paused", on && paused);
    const num = $(".t-num", row);
    if (num) num.innerHTML = on ? '<span class="eq"><i></i><i></i><i></i></span>' : num.dataset.num;
  });
}
const skeletonShelf = () => '<div class="shelf">'.concat('<div><div class="art skel"></div></div>'.repeat(6), "</div>");
const Prefs = {
  defaults: { crossfade: 0, smartFade: true, rg: "auto", quality: "original", dlQuality: "high" },
  get(k) {
    const p = store.get("prefs") || {};
    return k in p ? p[k] : this.defaults[k];
  },
  set(k, v) {
    const p = store.get("prefs") || {};
    p[k] = v;
    store.set("prefs", p);
  }
};
const CAN_OPUS = (() => {
  try {
    return !!new Audio().canPlayType('audio/ogg; codecs="opus"');
  } catch {
    return false;
  }
})();
const QUALITIES = {
  original: null,
  opus128: { format: "opus", kbps: 128, mp3: 320 },
  opus96: { format: "opus", kbps: 96, mp3: 192 },
  high: { format: "mp3", kbps: 320 },
  normal: { format: "mp3", kbps: 192 },
  low: { format: "mp3", kbps: 128 }
};
function qualitySpec(key) {
  const q = QUALITIES[key];
  if (!q) return null;
  return q.format === "opus" && !CAN_OPUS ? { format: "mp3", kbps: q.mp3 } : q;
}
const specName = (q) => "".concat(q.format === "opus" ? "Opus" : "MP3", " ").concat(q.kbps);
const Player = {
  els: [new Audio(), new Audio()],
  cur: 0,
  get audio() {
    return this.els[this.cur];
  },
  get spare() {
    return this.els[1 - this.cur];
  },
  vol: 1,
  volLocked: false,
  preId: null,
  fade: null,
  gapTimer: null,
  queue: [],
  index: -1,
  order: null,
  // order: original queue before shuffling
  shuffle: false,
  repeat: "off",
  // off | all | one
  scrobbled: false,
  nowPlayingSent: false,
  playedSec: 0,
  lastTick: 0,
  current() {
    return this.queue[this.index] || null;
  },
  // Converted streams can't be seeked by the browser (no byte ranges), so a converted song starts from a position
  // with timeOffset and the element remembers that offset (el._offset). pos()/dur() hide this from the rest.
  transcodes(song) {
    var _a2, _b2;
    const q = qualitySpec(Prefs.get("quality"));
    if (!q || !song || ((_b2 = (_a2 = window.Offline) == null ? void 0 : _a2.localUrl) == null ? void 0 : _b2.call(_a2, song.id))) return false;
    return this.transcodesTo(song, q);
  },
  // Navidrome passes a file through untouched when it's already in that format at or below that bitrate.
  transcodesTo(song, q) {
    return !(String(song.suffix || "").toLowerCase() === q.format && song.bitRate && song.bitRate <= q.kbps);
  },
  src(song, offset = 0) {
    var _a2, _b2;
    const local = (_b2 = (_a2 = window.Offline) == null ? void 0 : _a2.localUrl) == null ? void 0 : _b2.call(_a2, song.id);
    if (local) return local;
    const q = qualitySpec(Prefs.get("quality"));
    return API.stream(song.id, q ? { format: q.format, maxBitRate: q.kbps, ...offset >= 1 ? { timeOffset: Math.floor(offset) } : {} } : null);
  },
  setSrc(el, song, offset = 0) {
    if (el === this.audio) this.ownPause = Date.now();
    el._song = song;
    el._offset = offset >= 1 && this.transcodes(song) ? Math.floor(offset) : 0;
    el.src = this.src(song, el._offset);
    el._local = !el.src.includes("/rest/");
    el._want = offset >= 1 && !el._offset ? offset : null;
    el._go = false;
  },
  // The server can't be reached: play this song's saved copy, else the next song that has one, else stop.
  offlineFallback(song) {
    var _a2, _b2;
    const has = (s) => {
      var _a3, _b3;
      return !!((_b3 = (_a3 = window.Offline) == null ? void 0 : _a3.localUrl) == null ? void 0 : _b3.call(_a3, s.id));
    };
    const a = this.audio;
    if (!a._go) {
      this.waitNet = { id: song.id, p: this.pos(), at: Date.now(), quiet: true };
      return;
    }
    if (has(song)) {
      const p2 = this.pos();
      this.note("offline: playing the saved copy");
      this.reload(song, p2 >= 1 ? p2 : 0);
      return;
    }
    const p = this.pos();
    this.ownPause = Date.now();
    a.pause();
    this.waitNet = { id: song.id, p, at: Date.now() };
    this.note("offline: paused, carrying on when the connection is back");
    toast("The connection dropped. The song carries on when it's back.");
    clearTimeout(this._netJump);
    this._netJump = setTimeout(() => {
      var _a3, _b3, _c, _d;
      const w = this.waitNet;
      if (!w || ((_a3 = this.current()) == null ? void 0 : _a3.id) !== w.id || !this.audio.paused || !(((_b3 = window.Offline) == null ? void 0 : _b3.offline) || navigator.onLine === false)) return;
      const i = this.queue.findIndex((s, k) => k > this.index && has(s));
      if (i > 0 && ((_d = (_c = window.Sleep) == null ? void 0 : _c.ends) == null ? void 0 : _d.call(_c)) && window.Sleep.blocks({ song: this.queue[i], i })) {
        this.note("still offline after 30 s: the sleep timer ends the music here");
        return;
      }
      if (i > 0) {
        this.note("still offline after 30 s: playing the next saved song");
        this.index = i;
        this.load(true);
      } else toast("You're offline and the next songs aren't saved on this device.");
    }, 3e4);
    (_b2 = (_a2 = window.Offline) == null ? void 0 : _a2.hurry) == null ? void 0 : _b2.call(_a2);
  },
  // The server answers again: carry on with the song the connection took away (never after a pause the listener made:
  // toggle(), load() and the lock-screen buttons forget waitNet).
  netBack() {
    var _a2;
    const w = this.waitNet;
    this.waitNet = null;
    clearTimeout(this._netJump);
    if (!w || ((_a2 = this.current()) == null ? void 0 : _a2.id) !== w.id || !this.audio.paused) return;
    if (w.quiet || Date.now() - w.at > 30 * MIN) {
      if (this.audio.error) {
        this.setSrc(this.audio, this.current(), w.p);
        if (this.audio._want) this.restore(this.audio, this.current(), w.p);
      }
      return;
    }
    this.note("connection back, carrying on");
    this.reload(this.current(), w.p);
  },
  // play() with a Playback log line when iOS (or the browser) refuses it, so a silent "nothing happened" leaves a trace.
  start(el = this.audio) {
    if (el.error && el._song && el === this.audio) {
      const s = el._song, p2 = this.pos();
      this.setSrc(el, s, p2);
      if (el._want) this.restore(el, s, p2);
    }
    el._go = true;
    const p = el.play();
    if (p && p.catch) p.catch((e) => {
      if (!e || e.name === "AbortError" || el !== this.audio) return;
      this.note("play refused: ".concat(e.name).concat(e.message ? " (".concat(String(e.message).slice(0, 80), ")") : "", " (").concat(document.hidden ? "locked" : "open", ")"));
    });
    return p;
  },
  // What the element is playing, for the Playback log (no token): quality, start point, how much has arrived.
  diag(el = this.audio) {
    const src = el.getAttribute("src") || "";
    let what = "original";
    if (src.startsWith("/offline/")) what = "downloaded copy";
    else if (src.startsWith("/ahead/")) what = "saved copy";
    else {
      try {
        const q = new URL(src, location.href).searchParams;
        if (q.get("format")) what = "".concat(q.get("format"), " ").concat(q.get("maxBitRate"));
      } catch {
      }
    }
    const b = el.buffered, end = b.length ? b.end(b.length - 1) + (el._offset || 0) : 0;
    return "".concat(what).concat(el._offset ? ", from ".concat(el._offset, " s") : "", ", loaded to ").concat(Math.round(end), " s, state ").concat(el.readyState, "/").concat(el.networkState);
  },
  pos(el = this.audio) {
    const t = el.currentTime || 0;
    return el._want != null && (t < 1 || el.error) ? el._want : t + (el._offset || 0);
  },
  dur(el = this.audio) {
    const s = el._song || (el === this.audio ? this.current() : null), d = el.duration;
    if ((el._offset || s && this.transcodes(s)) && (s == null ? void 0 : s.duration)) return s.duration;
    return d && isFinite(d) ? d : (s == null ? void 0 : s.duration) || 0;
  },
  // Where the song really ends, for starting the next one on time. Navidrome gives whole seconds, rounded down, so a
  // converted song would lose its last moment. Its true length is known once it has all arrived; until then allow a
  // second more (if the next song hasn't been started by then, the "ended" event does it).
  end(el = this.audio) {
    const s = el._song, d = this.dur(el);
    if (!(el._offset || s && this.transcodes(s)) || !(s == null ? void 0 : s.duration)) return d;
    const real = el.duration + (el._offset || 0);
    return isFinite(real) && real > d - 2 && real < d + 3 ? real : d + 1;
  },
  seek(t, el = this.audio) {
    var _a2, _b2;
    const s = el._song;
    if (!s) return;
    t = Math.max(0, Math.min(t, (this.dur(el) || t + 1) - 0.5));
    if (el === this.audio && this.waitNet) this.waitNet.p = t;
    if (el.error) {
      el._want = t;
      this.onTime(true);
      return;
    }
    el._want = null;
    if (!el._local && ((_b2 = (_a2 = window.Offline) == null ? void 0 : _a2.localUrl) == null ? void 0 : _b2.call(_a2, s.id))) {
      const playing = !el.paused;
      this.setSrc(el, s);
      this.restore(el, s, t);
      if (playing) this.start(el);
      this.onTime(true);
    } else if (this.transcodes(s)) {
      const playing = !el.paused;
      this.setSrc(el, s, t);
      if (playing) this.start(el);
      this.onTime(true);
    } else if (el._offset) {
      const playing = !el.paused;
      this.setSrc(el, s);
      this.restore(el, s, t);
      if (playing) this.start(el);
    } else el.currentTime = t;
  },
  // Change streaming quality; the song that's playing switches straight away, at the same point.
  setQuality(q) {
    Prefs.set("quality", q);
    if (this.preId) {
      const sp = this.spare;
      sp.pause();
      sp.removeAttribute("src");
      sp._song = null;
      this.preId = null;
    }
    const a = this.audio, s = this.current();
    if (s && a.getAttribute("src")) {
      const t = this.pos(), playing = !a.paused;
      this.stopFade();
      this.setSrc(a, s, t);
      if (!a._offset && t > 0.5) this.restore(a, s, t);
      if (playing) this.start(a);
    }
    this.sync();
  },
  init() {
    var _a2, _b2, _c, _d;
    try {
      const t = new Audio();
      t.volume = 0.5;
      this.volLocked = t.volume !== 0.5;
    } catch {
      this.volLocked = true;
    }
    const root = document.documentElement;
    root.classList.toggle("vol-locked", this.volLocked);
    root.classList.toggle("touch", this.volLocked || !!(window.matchMedia && matchMedia("(pointer: coarse)").matches));
    try {
      if (navigator.audioSession) navigator.audioSession.type = "playback";
    } catch {
    }
    document.addEventListener("visibilitychange", () => {
      var _a3;
      if (!this.volLocked) return;
      if (document.hidden) {
        if (this.audio.paused && this.sysPaused && Date.now() - (this.sysAt || 0) < 1500) this.interrupt();
        return;
      }
      if (this.resumeOnShow || this.interrupted && ((_a3 = navigator.audioSession) == null ? void 0 : _a3.state) !== "interrupted") {
        this.afterInterruption(true);
        return;
      }
      if (this.audio.paused) return;
      if (this.lockedNudge) {
        this.lastReload = 0;
        this.refresh("back on screen after headphones, reconnecting");
      } else if (this.sessionOff()) this.refresh("sound was off after unlocking, reconnecting");
    });
    const session = navigator.audioSession;
    if (session && session.addEventListener && this.volLocked) session.addEventListener("statechange", () => {
      if (session.state === "interrupted") {
        if (!this.audio.paused || this.sysPaused && Date.now() - (this.sysAt || 0) < 3e3) this.interrupt();
      } else if (this.interrupted) this.afterInterruption();
    });
    this.els.forEach((el) => {
      el.preload = "auto";
      el._fade = 1;
      const mine = (fn) => (e) => {
        if (el === this.audio) fn(e);
      };
      el.addEventListener("play", mine(() => {
        this.sync();
        if (!el.paused) el._go = true;
        if (this.sysPaused && this.volLocked) {
          this.sysPaused = false;
          this.refresh("resumed after headphones");
        }
        if (this.interrupted && !this.audio.paused) {
          this.interrupted = 0;
          this.resumeOnShow = false;
        }
      }));
      el.addEventListener("pause", mine(() => {
        var _a3;
        this.sync();
        this.persist();
        if (this.volLocked && !el.ended && Date.now() - (this.ownPause || 0) > 800) {
          this.sysPaused = true;
          this.sysAt = Date.now();
          this.note("paused by headphones or system (".concat(document.hidden ? "locked" : "open", ")"));
          if (((_a3 = navigator.audioSession) == null ? void 0 : _a3.state) === "interrupted" || document.hidden) this.interrupt();
        }
      }));
      el.addEventListener("playing", mine(() => this.onPlaying()));
      ["waiting", "stalled"].forEach((ev) => el.addEventListener(ev, mine(() => {
        if (this.volLocked && !el._local && (document.hidden || ev === "stalled")) this.note("".concat(ev).concat(document.hidden ? " while locked" : "", " (").concat(this.diag(el), ")"));
      })));
      el.addEventListener("timeupdate", mine(() => this.onTime()));
      el.addEventListener("durationchange", mine(() => this.onTime(true)));
      el.addEventListener("ended", mine(() => this.onEnded()));
      el.addEventListener("error", (e) => {
        var _a3, _b3, _c2, _d2, _e, _f;
        if (el !== this.audio) {
          if (this.preId) {
            this.preId = null;
            this.preBad = Date.now();
            API.call("ping").catch(() => {
            });
          }
          return;
        }
        if (!this.current() || !el.getAttribute("src")) return;
        const code = ((_a3 = el.error) == null ? void 0 : _a3.code) || "", song = el._song;
        this.note("error ".concat(code, " (").concat(this.diag(el), ")"));
        if (el._local && (el.getAttribute("src") || "").startsWith("/ahead/") && navigator.onLine !== false && !((_b3 = window.Offline) == null ? void 0 : _b3.offline)) {
          (_c2 = window.Ahead) == null ? void 0 : _c2.forget(song.id);
          this.note("saved copy unreadable, streaming instead");
          return this.reload(song, this.pos());
        }
        if (el._local && (el.getAttribute("src") || "").startsWith("/offline/") && navigator.onLine !== false && !((_d2 = window.Offline) == null ? void 0 : _d2.offline)) {
          (_f = (_e = window.Offline) == null ? void 0 : _e.forget) == null ? void 0 : _f.call(_e, song.id);
          this.note("downloaded copy unreadable, streaming instead");
          const p = this.pos(), go = el._go;
          this.setSrc(el, song, p);
          if (el._want) this.restore(el, song, p);
          if (go) this.start(el);
          return;
        }
        API.call("ping").catch(() => {
        }).then(() => {
          var _a4, _b4, _c3;
          if (el !== this.audio || el._song !== song) return;
          if ((_b4 = (_a4 = window.Sleep) == null ? void 0 : _a4.justStopped) == null ? void 0 : _b4.call(_a4)) {
            this.note("the sleep timer has just stopped the music: not resuming");
            return;
          }
          const offline = ((_c3 = window.Offline) == null ? void 0 : _c3.offline) || navigator.onLine === false || SignIn.at;
          if (offline) return this.offlineFallback(song);
          if (!el._go) return;
          if (this.resume("error ".concat(code, ", resuming"), true)) return;
          this.failed = (Date.now() - (this.failedAt || 0) < 6e4 ? this.failed || 0 : 0) + 1;
          this.failedAt = Date.now();
          if (this.failed >= 3) {
            this.ownPause = Date.now();
            el.pause();
            el._go = false;
            toast("Several songs in a row couldn't be played. Check the connection to Navidrome.");
            this.note("stopped after 3 failed songs");
            return;
          }
          toast("This track can't be played. Skipping.");
          if (document.hidden) this.next(true, "skipped after error");
          else setTimeout(() => this.next(true, "skipped after error"), 800);
        });
      });
    });
    const saved = store.get("player");
    if (saved) {
      this.queue = register(saved.queue || []);
      this.index = Math.min((_a2 = saved.index) != null ? _a2 : -1, this.queue.length - 1);
      this.shuffle = !!saved.shuffle;
      this.repeat = saved.repeat || "off";
      this.order = saved.orderIds ? saved.orderIds.map((id) => Songs.get(id)).filter(Boolean) : saved.order ? register(saved.order) : null;
      this.vol = (_b2 = saved.volume) != null ? _b2 : 1;
      if (this.current()) {
        const a = this.audio;
        const pt = store.get("ptime"), t = ((pt == null ? void 0 : pt.id) === this.current().id ? pt.time : saved.time) || 0;
        this.setSrc(a, this.current(), t);
        this.applyVolume();
        if (a._want) a.addEventListener("loadedmetadata", () => {
          if (a._want !== t) return;
          a._want = null;
          if (t < a.duration - 2) a.currentTime = t;
        }, { once: true });
      }
    }
    (_d = (_c = window.Radio) == null ? void 0 : _c.restore) == null ? void 0 : _d.call(_c);
    window.addEventListener("pagehide", () => this.persist());
    setInterval(() => {
      if (!this.audio.paused) this.persist();
    }, 15e3);
    setInterval(() => this.tick(), 100);
    this.setupMediaSession();
    this.sync();
  },
  // The queue is only written when it changed; the position every 15 s goes to its own tiny key.
  persist() {
    var _a2;
    store.set("ptime", { id: (_a2 = this.current()) == null ? void 0 : _a2.id, time: this.pos() });
    const sig = "".concat(this.index, ":").concat(this.shuffle, ":").concat(this.repeat, ":").concat(this.vol, ":").concat(this.queue.map((x) => x.id).join());
    if (sig === this.savedSig) return;
    this.savedSig = sig;
    const from = Math.max(0, Math.min(this.index - 100, this.queue.length - 1e3));
    const keep = this.queue.slice(from, from + 1e3), here = new Set(keep.map((s) => s.id));
    store.set("player", {
      queue: keep.map(slimSong),
      index: this.index - from,
      orderIds: this.order ? this.order.filter((s) => here.has(s.id)).map((s) => s.id) : null,
      shuffle: this.shuffle,
      repeat: this.repeat,
      volume: this.vol,
      time: this.pos()
    });
  },
  /* ---------- volume & levelling ---------- */
  gainFor(el) {
    var _a2, _b2, _c, _d;
    const s = el._song, mode = Prefs.get("rg");
    const rg = s == null ? void 0 : s.replayGain;
    if (mode === "off" || !rg) return 1;
    let album = mode === "album";
    if (mode === "auto") {
      const i = this.queue.indexOf(s);
      const nb = [this.queue[i - 1], this.queue[i + 1]].filter(Boolean);
      album = nb.length > 0 && nb.every((n) => n.albumId && n.albumId === s.albumId);
    }
    const gain = album ? (_a2 = rg.albumGain) != null ? _a2 : rg.trackGain : (_b2 = rg.trackGain) != null ? _b2 : rg.albumGain;
    const peak = album ? (_c = rg.albumPeak) != null ? _c : rg.trackPeak : (_d = rg.trackPeak) != null ? _d : rg.albumPeak;
    if (gain == null) return 1;
    let lin = Math.pow(10, gain / 20);
    if (peak > 0) lin = Math.min(lin, 1 / peak);
    return Math.min(1, lin);
  },
  applyVolume() {
    if (this.volLocked) return;
    this.els.forEach((el) => {
      var _a2;
      el.volume = Math.max(0, Math.min(1, this.vol * this.gainFor(el) * ((_a2 = el._fade) != null ? _a2 : 1)));
    });
  },
  setVolume(v) {
    this.vol = Math.max(0, Math.min(1, v));
    this.applyVolume();
  },
  /* ---------- queue ---------- */
  // shuffle: true = shuffle, false = play in order (turns shuffle off), undefined = keep current mode
  playList(songs, start2 = 0, { shuffle, keepRadio } = {}) {
    var _a2;
    if (!keepRadio) (_a2 = window.Radio) == null ? void 0 : _a2.clear();
    songs = register(songs).filter(Boolean);
    if (!songs.length) {
      toast("Nothing to play here yet.");
      return;
    }
    if (shuffle) {
      this.shuffle = true;
      this.order = songs.slice();
      this.queue = shuffled(songs);
      this.index = 0;
    } else if (this.shuffle && shuffle !== false) {
      this.order = songs.slice();
      const first = songs[start2];
      this.queue = spread([first, ...shuffleArr(songs.filter((_, i) => i !== start2))]);
      this.index = 0;
    } else {
      this.shuffle = false;
      this.order = null;
      this.queue = songs.slice();
      this.index = start2;
    }
    this.load(true);
  },
  resetTrackState() {
    this.scrobbled = false;
    this.nowPlayingSent = false;
    this.playedSec = 0;
    this.lastTick = 0;
  },
  stopFade() {
    if (!this.fade) return;
    clearInterval(this.fade.timer);
    const old = this.fade.old;
    old.pause();
    old.removeAttribute("src");
    old._song = null;
    this.audio._fade = 1;
    this.fade = null;
    this.applyVolume();
  },
  load(autoplay) {
    var _a2;
    const s = this.current();
    if (!s) return;
    this.stopFade();
    clearTimeout(this.gapTimer);
    this.gapTimer = null;
    this.resetTrackState();
    this.waitNet = null;
    clearTimeout(this._netJump);
    this.waitRadio = false;
    const a = this.audio;
    if (!this.volLocked && this.preId === s.id && this.spare.getAttribute("src")) {
      a.pause();
      a.removeAttribute("src");
      a._song = null;
      this.cur = 1 - this.cur;
    } else {
      this.setSrc(a, s);
    }
    this.preId = null;
    this.audio._fade = 1;
    this.applyVolume();
    if (autoplay) this.start();
    this.sync();
    this.persist();
    (_a2 = window.Radio) == null ? void 0 : _a2.maybeRefill();
  },
  peekNext() {
    if (this.repeat === "one") return null;
    let i = this.index + 1;
    if (i >= this.queue.length) {
      if (this.repeat !== "all") return null;
      i = 0;
    }
    const s = this.queue[i];
    return s ? { song: s, i } : null;
  },
  fadeFor(cur, nxt) {
    const cf = Prefs.get("crossfade");
    if (!cf || this.volLocked || !cur || !nxt) return 0;
    if (Prefs.get("smartFade") && cur.albumId && cur.albumId === nxt.albumId) return 0;
    return Math.min(cf, this.dur() / 3);
  },
  // Keeps a short log of why the song changed (Settings > Playback log), to explain unexpected skips.
  note(why) {
    const s = this.current();
    if (!s) return;
    const log = store.get("playlog") || [];
    log.unshift({ t: Date.now(), title: s.title, artist: s.artist, fmt: s.suffix, pos: Math.round(this.pos()), dur: Math.round(this.dur()), tag: s.duration || 0, why });
    store.set("playlog", log.slice(0, 60));
  },
  // Runs every 100 ms: preloads the next song and starts it on time.
  tick() {
    const a = this.audio;
    if (this.volLocked) return;
    if (a.paused || this.fade || !this.current()) return;
    const d = this.end();
    if (!d) return;
    const rem = d - this.pos();
    const nx = this.peekNext();
    if (!nx) return;
    if (this.preId !== nx.song.id && rem < 40 && Date.now() - (this.preBad || 0) > 5e3) {
      const sp = this.spare;
      sp._fade = 0;
      this.setSrc(sp, nx.song);
      sp.load();
      this.preId = nx.song.id;
      this.applyVolume();
    }
    if (this.preId !== nx.song.id || this.spare.readyState < 3) return;
    const fade = this.fadeFor(this.current(), nx.song);
    if (fade > 0) {
      if (rem <= fade) this.advance(nx.i, fade);
      return;
    }
    if (rem < 0.6 && !this.gapTimer) {
      const ms = Math.max(0, (rem - 0.04) * 1e3 / (a.playbackRate || 1));
      this.gapTimer = setTimeout(() => {
        this.gapTimer = null;
        if (!this.audio.paused && this.preId === nx.song.id) this.advance(nx.i, 0);
      }, ms);
    }
  },
  advance(i, fade) {
    var _a2;
    const old = this.audio;
    this.note(fade > 0 ? "crossfade" : "end of song");
    this.finishScrobble();
    this.cur = 1 - this.cur;
    this.index = i;
    this.preId = null;
    this.resetTrackState();
    const a = this.audio;
    a.currentTime = 0;
    if (fade > 0) {
      a._fade = 0;
      old._fade = 1;
      const t0 = performance.now();
      this.fade = { old, timer: setInterval(() => {
        const k = Math.min(1, (performance.now() - t0) / (fade * 1e3));
        a._fade = Math.sin(k * Math.PI / 2);
        old._fade = Math.cos(k * Math.PI / 2);
        this.applyVolume();
        if (k >= 1) this.stopFade();
      }, 40) };
    } else {
      a._fade = 1;
      old.pause();
      old.removeAttribute("src");
      old._song = null;
    }
    this.applyVolume();
    this.start(a);
    this.sync();
    this.persist();
    (_a2 = window.Radio) == null ? void 0 : _a2.maybeRefill();
  },
  toggle() {
    if (!this.current()) return;
    this.interrupted = 0;
    this.resumeOnShow = false;
    this.waitNet = null;
    clearTimeout(this._netJump);
    this.waitRadio = false;
    if (this.audio.paused) {
      this.sysPaused = false;
      this.start();
    } else {
      this.ownPause = Date.now();
      this.stopFade();
      this.audio.pause();
      this.audio._go = false;
    }
  },
  // iPhone: the sound was taken by a call, Siri or an alarm while a song was playing.
  interrupt() {
    if (this.interrupted) return;
    this.interrupted = Date.now();
    this.resumeOnShow = false;
    this.note("interrupted by a call or another app (".concat(document.hidden ? "locked" : "open", ")"));
  },
  // ...and it's over: carry on where the song stopped. Not when it was long ago (music starting by itself an hour
  // later is a surprise, not a favour), and not when iOS has already started it again.
  afterInterruption(shown) {
    const at = this.interrupted || Date.now(), since = Date.now() - at;
    this.interrupted = 0;
    this.resumeOnShow = false;
    if (!this.current() || !this.audio.paused) return;
    if (since > 15 * MIN) {
      this.note("the interruption ended after more than 15 min: staying paused");
      return;
    }
    this.sysPaused = false;
    this.lastReload = 0;
    this.refresh(shown ? "resumed after a call, back on screen" : "resumed after a call");
    clearTimeout(this._callCheck);
    this._callCheck = setTimeout(() => {
      if (!this.audio.paused || !this.current()) return;
      this.note("couldn't start by itself after the call (".concat(document.hidden ? "locked" : "open", ")"));
      if (document.hidden) {
        this.resumeOnShow = true;
        this.interrupted = at;
        this.sysPaused = true;
      }
    }, 2500);
  },
  // Reload the playing song at the same point and keep playing (reconnects iOS audio after a headphone resume).
  refresh(why, tries = 0) {
    var _a2;
    const s = this.current(), a = this.audio;
    if (!s) return;
    const p = this.pos(), st = (_a2 = navigator.audioSession) == null ? void 0 : _a2.state, where = "".concat(document.hidden ? "locked" : "open").concat(st ? ", sound " + st : "");
    this.ownPause = Date.now();
    if (tries === 0 && Date.now() - (this.lastReload || 0) < 1e4) {
      this.note("".concat(why, " (").concat(where, "): just reloaded, play only"));
      this.start(a);
      return;
    }
    this.lastReload = Date.now();
    this.lockedNudge = document.hidden;
    this.note("".concat(why, " (").concat(where, ")"));
    this.reload(s, p);
    clearTimeout(this._check);
    if (tries > 1) return;
    this._check = setTimeout(() => {
      if (this.current() !== s || a.paused || a.readyState < 3) return;
      const stuck = this.pos() < p + 1;
      if (!stuck && !this.sessionOff()) return;
      this.note("no sound after resume (".concat(stuck ? "not moving" : "sound " + navigator.audioSession.state, "), pause + play"));
      this.ownPause = Date.now();
      a.pause();
      if (document.hidden) this.start(a);
      else setTimeout(() => this.start(a), 300);
    }, 3e3);
  },
  // Load the song again at the same point (also used after a dropped stream).
  reload(s, p) {
    const a = this.audio;
    this.setSrc(a, s, p);
    if (!a._offset && p > 0.5) this.restore(a, s, p);
    this.start(a);
  },
  // iOS ignores a position set too early: set it again on each step of loading until it sticks.
  restore(a, s, p) {
    const evs = ["loadedmetadata", "loadeddata", "canplay", "playing"];
    let done = false;
    const id = a._put = (a._put || 0) + 1;
    a._want = p;
    const mine = () => !done && a._song === s && a._put === id && a._want != null;
    const off = () => evs.forEach((e) => a.removeEventListener(e, put));
    const put = () => {
      if (!mine()) return off();
      try {
        a.currentTime = p;
      } catch {
      }
      if (Math.abs(a.currentTime - p) < 2) {
        done = true;
        a._want = null;
        off();
      }
    };
    evs.forEach((e) => a.addEventListener(e, put));
    setTimeout(() => {
      if (!mine() || a.error) return;
      put();
      if (!done) {
        off();
        a._want = null;
        this.note("couldn't keep position (".concat(Math.round(p), " s)"));
      }
    }, 8e3);
  },
  sessionOff() {
    var _a2;
    const st = (_a2 = navigator.audioSession) == null ? void 0 : _a2.state;
    return !!st && st !== "active";
  },
  next(auto = false, why) {
    var _a2;
    if (!this.queue.length) return;
    this.note(why || (auto ? "ended" : "next tapped"));
    if (this.index < this.queue.length - 1) {
      this.index++;
      this.load(true);
    } else if (auto && this.repeat !== "all" && ((_a2 = window.Radio) == null ? void 0 : _a2.state)) {
      this.waitRadio = true;
      this.note("end of the queue, waiting for the radio to add songs");
      window.Radio.maybeRefill();
    } else if (this.repeat === "all" || !auto) {
      this.index = 0;
      this.load(this.repeat === "all" || !auto);
      if (!auto && this.repeat !== "all") {
        this.ownPause = Date.now();
        this.audio.pause();
        this.audio._go = false;
      }
    } else {
      this.ownPause = Date.now();
      this.audio.pause();
      this.audio._go = false;
      this.seek(0);
      this.sync();
    }
  },
  prev() {
    if (!this.queue.length) return;
    if (this.pos() > 3 || this.index === 0) {
      this.seek(0);
      return;
    }
    this.note("previous tapped");
    this.index--;
    this.load(true);
  },
  seekFraction(f) {
    const d = this.dur();
    if (d) {
      this.stopFade();
      clearTimeout(this.gapTimer);
      this.gapTimer = null;
      this.seek(f * d);
    }
  },
  jump(i) {
    if (this.queue[i]) {
      this.note("queue tap");
      this.index = i;
      this.load(true);
    }
  },
  playNext(songs) {
    songs = register(Array.isArray(songs) ? songs : [songs]);
    if (!this.current()) {
      this.playList(songs);
      return;
    }
    this.queue.splice(this.index + 1, 0, ...songs);
    if (this.order) this.order.push(...songs);
    this.sync();
    this.persist();
  },
  addToQueue(songs) {
    songs = register(Array.isArray(songs) ? songs : [songs]);
    if (!this.current()) {
      this.playList(songs);
      return;
    }
    this.queue.push(...songs);
    if (this.order) this.order.push(...songs);
    this.sync();
    this.persist();
    if (this.waitRadio && songs.length && this.audio.ended) {
      this.waitRadio = false;
      this.note("the radio added songs, carrying on");
      this.index++;
      this.load(true);
    }
  },
  removeAt(i) {
    if (i === this.index) return;
    const [s] = this.queue.splice(i, 1);
    if (i < this.index) this.index--;
    if (this.order && s) {
      const j = this.order.indexOf(s);
      if (j >= 0) this.order.splice(j, 1);
    }
    this.sync();
    this.persist();
  },
  move(from, to) {
    if (from === to || !this.queue[from]) return;
    const [s] = this.queue.splice(from, 1);
    this.queue.splice(to, 0, s);
    if (from === this.index) this.index = to;
    else if (from < this.index && to >= this.index) this.index--;
    else if (from > this.index && to <= this.index) this.index++;
    this.sync();
    this.persist();
  },
  clearUpcoming() {
    var _a2;
    this.queue = this.queue.slice(0, this.index + 1);
    if (this.order) this.order = this.queue.slice();
    (_a2 = window.Radio) == null ? void 0 : _a2.clear();
    this.sync();
    this.persist();
  },
  toggleShuffle() {
    const cur = this.current();
    if (!this.shuffle) {
      this.shuffle = true;
      this.order = this.queue.slice();
      const rest = this.queue.filter((_, i) => i !== this.index);
      this.queue = cur ? spread([cur, ...shuffleArr(rest)]) : shuffled(rest);
      this.index = cur ? 0 : -1;
    } else {
      this.shuffle = false;
      if (this.order) {
        this.queue = this.order;
        this.index = cur ? Math.max(0, this.queue.indexOf(cur)) : -1;
      }
      this.order = null;
    }
    toast(this.shuffle ? "Shuffle on" : "Shuffle off");
    this.sync();
    this.persist();
  },
  cycleRepeat() {
    this.repeat = { off: "all", all: "one", one: "off" }[this.repeat];
    toast({ off: "Repeat off", all: "Repeat all", one: "Repeat one" }[this.repeat]);
    this.sync();
    this.persist();
  },
  scrobble(id, submission) {
    const params = { id, submission, ...submission ? { time: Date.now() } : {} };
    API.call("scrobble", params).catch(() => {
      if (!submission) return;
      const q = store.get("scrobbleQueue") || [];
      q.push(params);
      store.set("scrobbleQueue", q.slice(-500));
    });
  },
  // One at a time, taking each off the list only once it has arrived; what was added meanwhile stays.
  async flushScrobbles() {
    if (this.flushing) return;
    this.flushing = true;
    try {
      for (let q = store.get("scrobbleQueue") || []; q.length; q = store.get("scrobbleQueue") || []) {
        try {
          await API.call("scrobble", q[0]);
        } catch (e) {
          if (e.gone || e.code === 40 || e.code === 41 || !(e.code < 100)) break;
        }
        store.set("scrobbleQueue", (store.get("scrobbleQueue") || []).slice(1));
      }
    } finally {
      this.flushing = false;
    }
  },
  onPlaying() {
    const s = this.current();
    if (s && !this.nowPlayingSent) {
      this.nowPlayingSent = true;
      this.scrobble(s.id, false);
    }
  },
  finishScrobble() {
    const s = this.current();
    const d = this.dur();
    if (s && !this.scrobbled && d > 30 && this.playedSec >= Math.min(d / 2, 240) - 1) {
      this.scrobbled = true;
      this.scrobble(s.id, true);
    }
  },
  onTime(force) {
    var _a2;
    const a = this.audio;
    const d = this.dur();
    const t = this.pos();
    if (!a.paused && this.lastTick && t > this.lastTick && t - this.lastTick < 2) this.playedSec += t - this.lastTick;
    this.lastTick = t;
    const s = this.current();
    if (s && !this.scrobbled && d > 30 && this.playedSec >= Math.min(d / 2, 240)) {
      this.scrobbled = true;
      this.scrobble(s.id, true);
    }
    (_a2 = window.Lyrics) == null ? void 0 : _a2.onTime(t);
    if (UI.scrubbing && !force) return;
    if (document.hidden && !force) {
      if (Date.now() - (this.posAt || 0) > 5e3) this.positionState(t, d);
      return;
    }
    const p = d ? Math.min(100, t / d * 100) : 0;
    $$(".scrubber").forEach((r) => {
      r.value = Math.round(p * 10);
      r.style.setProperty("--p", p + "%");
    });
    $$(".p-cur").forEach((e) => {
      e.textContent = fmtTime(t);
    });
    $$(".p-dur").forEach((e) => {
      e.textContent = fmtTime(d);
    });
    $(".p-mini-progress span").style.width = p + "%";
    if (force || Date.now() - (this.posAt || 0) > 1e3) this.positionState(t, d);
  },
  positionState(t, d) {
    this.posAt = Date.now();
    if ("mediaSession" in navigator && d && navigator.mediaSession.setPositionState) {
      try {
        navigator.mediaSession.setPositionState({ duration: d, position: Math.min(t, d), playbackRate: 1 });
      } catch {
      }
    }
  },
  // Reload the playing song at the point it stopped, when that was mid-song (a dropped or cut-short stream).
  // Up to 3 times per song, and only if it got further than last time; returns false when it gave up.
  // again: the server has just answered, so one more try is allowed even without progress (once per song).
  resume(why, again) {
    var _a2;
    const s = this.current(), p = this.pos(), d = (s == null ? void 0 : s.duration) || 0, cut = ((_a2 = this.cut) == null ? void 0 : _a2.id) === (s == null ? void 0 : s.id) ? this.cut : this.cut = { id: s == null ? void 0 : s.id, n: 0, p: -9 };
    if (!(s && d > 20 && p >= 1 && p < d - 3)) return false;
    if (cut.n < 3 && p > cut.p + 1) cut.n++;
    else if (again && !cut.again) cut.again = true;
    else return false;
    cut.p = p;
    this.note(why);
    const a = this.audio;
    this.reload(s, p);
    return true;
  },
  onEnded() {
    var _a2, _b2;
    const a = this.audio, s = this.current(), p = this.pos();
    if (s && a._local && (a.getAttribute("src") || "").startsWith("/ahead/") && s.duration > 20 && p < s.duration - 3 && !((_a2 = window.Offline) == null ? void 0 : _a2.offline) && navigator.onLine !== false) {
      (_b2 = window.Ahead) == null ? void 0 : _b2.forget(s.id, true);
      this.note("saved copy ended early at ".concat(Math.round(p), " s, carrying on live"));
      this.reload(s, p);
      return;
    }
    if (this.repeat !== "one" && this.resume("cut off early, resuming (".concat(this.diag(), ")"))) return;
    this.finishScrobble();
    if (this.repeat === "one") {
      this.audio.currentTime = 0;
      this.load(true);
      return;
    }
    this.next(true);
  },
  sync() {
    UI.syncPlayer();
  },
  setupMediaSession() {
    if (!("mediaSession" in navigator)) return;
    const ms = navigator.mediaSession;
    const h = {
      play: () => {
        if (this.volLocked) this.note("lock screen / headphones: play (".concat(document.hidden ? "locked" : "open", ")"));
        this.interrupted = 0;
        this.resumeOnShow = false;
        this.waitNet = null;
        if (this.sysPaused && this.volLocked) {
          this.sysPaused = false;
          this.refresh("resumed after headphones");
        } else this.start();
      },
      // Locked iPhone: taking an earbud out arrives here (not as a plain pause), so treat it like the headphone pause
      // and reconnect the sound on the next play. A lock-screen pause tap gets the same harmless reload.
      pause: () => {
        this.ownPause = Date.now();
        this.stopFade();
        this.audio.pause();
        this.audio._go = false;
        this.waitNet = null;
        if (this.volLocked) {
          this.sysPaused = true;
          this.sysAt = 0;
          this.note("paused from lock screen or headphones (".concat(document.hidden ? "locked" : "open", ")"));
        }
      },
      previoustrack: () => this.prev(),
      nexttrack: () => this.next(false, "headset / media key"),
      seekto: (e) => {
        if (e.seekTime != null) this.seek(e.seekTime);
      }
    };
    for (const [k, fn] of Object.entries(h)) {
      try {
        ms.setActionHandler(k, fn);
      } catch {
      }
    }
  }
};
async function albumSongs(id) {
  const r = await API.call("getAlbum", { id }, { cache: 5 * MIN });
  return { album: r.album, songs: register(r.album.song || []) };
}
async function artistSongs(id) {
  const r = await API.call("getArtist", { id }, { cache: 5 * MIN });
  const list = r.artist.album || [];
  const all = await Promise.all(list.map((a) => albumSongs(a.id).then((x) => x.songs).catch(() => [])));
  return all.flat();
}
async function playlistSongs(id) {
  const r = await API.call("getPlaylist", { id });
  return register(r.playlist.entry || []);
}
async function randomSongs(extra = {}) {
  var _a2;
  const r = await API.call("getRandomSongs", { size: 100, ...extra });
  return register(((_a2 = r.randomSongs) == null ? void 0 : _a2.song) || []);
}
async function toggleStar(id, kind = "song") {
  var _a2;
  const s = Songs.get(id);
  const on = kind === "song" ? !(s == null ? void 0 : s.starred) : !UI.starredAlbums.has(id);
  const param = kind === "album" ? { albumId: id } : kind === "artist" ? { artistId: id } : { id };
  try {
    await API.call(on ? "star" : "unstar", param);
    if (kind === "song" && s) s.starred = on ? (/* @__PURE__ */ new Date()).toISOString() : void 0;
    if (kind === "album") {
      if (on) UI.starredAlbums.add(id);
      else UI.starredAlbums.delete(id);
    }
    API.bust();
    $$('[data-act="star"][data-id="'.concat(CSS.escape(id), '"], [data-act="star-album"][data-id="').concat(CSS.escape(id), '"]')).forEach((b) => {
      b.classList.toggle("on", on);
      if (b.classList.contains("t-heart")) b.innerHTML = heartIcon(on);
      else if (b.dataset.act === "star-album") b.innerHTML = "".concat(heartIcon(on)).concat(on ? "Favorited" : "Favorite");
    });
    if (((_a2 = Player.current()) == null ? void 0 : _a2.id) === id) UI.syncPlayer();
    toast(on ? "Added to Favorites" : "Removed from Favorites");
  } catch (e) {
    toast(e.message);
  }
}
async function run(fn) {
  try {
    await fn();
  } catch (e) {
    toast(e.message || "Something went wrong.");
  }
}
const Menu = {
  el: null,
  open(anchor, items) {
    var _a2;
    const m = $("#menu");
    m.innerHTML = items.map((it) => it === "-" ? "<hr>" : '<button role="menuitem" data-mi="'.concat(it.key, '">').concat(it.icon ? icon(it.icon) : "").concat(esc(it.label), "</button>")).join("");
    if (m.hidden) this.from = document.activeElement;
    m.hidden = false;
    this.items = items;
    const r = anchor.getBoundingClientRect();
    const mw = m.offsetWidth, mh = m.offsetHeight;
    let x = r.right - mw, y = r.bottom + 6;
    if (x < 8) x = 8;
    if (y + mh > innerHeight - 8) y = Math.max(8, r.top - mh - 6);
    m.style.left = x + "px";
    m.style.top = y + "px";
    (_a2 = m.querySelector("button")) == null ? void 0 : _a2.focus({ preventScroll: true });
  },
  close() {
    const m = $("#menu"), inside = m.contains(document.activeElement), from = this.from;
    m.hidden = true;
    this.items = null;
    this.from = null;
    if (inside && from && from.isConnected) from.focus({ preventScroll: true });
  },
  // Up and down arrows walk through the choices.
  step(d) {
    var _a2;
    const b = $$("button", $("#menu")), i = b.indexOf(document.activeElement);
    (_a2 = b[(i + d + b.length) % b.length]) == null ? void 0 : _a2.focus();
  },
  pick(key) {
    var _a2;
    const it = (_a2 = this.items) == null ? void 0 : _a2.find((x) => x !== "-" && x.key === key);
    this.close();
    if (it) run(it.run);
  }
};
function songMenu(anchor, s) {
  var _a2, _b2, _c, _d, _e, _f;
  const at = ((_a2 = anchor.closest) == null ? void 0 : _a2.call(anchor, "[data-list][data-i]")) || ((_c = (_b2 = anchor.closest) == null ? void 0 : _b2.call(anchor, ".track")) == null ? void 0 : _c.querySelector("[data-list][data-i]"));
  const qi = (_e = (_d = anchor.closest) == null ? void 0 : _d.call(anchor, ".q-item")) == null ? void 0 : _e.dataset.i, list = at && Lists.get(at.dataset.list);
  const items = [
    { key: "play", label: "Play", icon: "play", run: () => {
      if (qi != null) Player.jump(+qi);
      else if (list) Player.playList(list, +at.dataset.i);
      else Player.playList([s]);
    } },
    { key: "next", label: "Play Next", icon: "playNext", run: () => {
      Player.playNext(s);
      toast("Playing next");
    } },
    { key: "queue", label: "Add to Queue", icon: "addQueue", run: () => {
      Player.addToQueue(s);
      toast("Added to queue");
    } },
    { key: "radio", label: "Start Radio", icon: "radio", run: () => window.Radio.start("song", s) },
    "-",
    { key: "star", label: s.starred ? "Remove from Favorites" : "Add to Favorites", icon: "heart", run: () => toggleStar(s.id) },
    "-"
  ];
  if (s.albumId) items.push({ key: "album", label: "Go to Album", icon: "album", run: () => UI.go("#/album/" + s.albumId) });
  if (s.artistId) items.push({ key: "artist", label: "Go to Artist", icon: "artist", run: () => UI.go("#/artist/" + s.artistId) });
  if (items[items.length - 1] === "-") items.pop();
  if ((_f = anchor.closest) == null ? void 0 : _f.call(anchor, ".player, .np-meta, .np-controls")) items.shift();
  Menu.open(anchor, items);
}
const View = {};
View.home = async (main) => {
  var _a2, _b2, _c;
  const today = /* @__PURE__ */ new Date();
  main.innerHTML = '<header class="masthead">\n      <h1 class="mast-title cond">Mar\xE9</h1>\n      <div class="mast-issue"><span class="label" id="mast-kicker">From your library</span><span class="when" id="mast-when">'.concat(esc(today.toLocaleDateString(void 0, { weekday: "long", day: "numeric", month: "long", year: "numeric" })), '</span></div>\n    </header>\n    <section class="front skel-front" id="front"><div class="feature"><div class="art skel"></div></div><div class="chart"></div></section>\n    <div class="mixes" id="mixes">').concat('<div class="mix skel"></div>'.repeat(3), '</div>\n    <div id="home-discover"></div>\n    <div id="home-rest">').concat(section("Recently Played", skeletonShelf())).concat(section("Recently Added", skeletonShelf()), "</div>");
  (_a2 = window.Discover) == null ? void 0 : _a2.home($("#home-discover")).catch(() => {
  });
  const weekly = ((_b2 = window.Discover) == null ? void 0 : _b2.weekly) ? window.Discover.weekly().catch(() => null) : Promise.resolve(null);
  const pRecent = albums("recent", 24).catch(() => []), pNewest = albums("newest", 24).catch(() => []), pFrequent = albums("frequent", 60).catch(() => []);
  const homeRoute = UI.route, saved = store.get("front");
  if (saved == null ? void 0 : saved.lists) {
    if ((_c = saved.w) == null ? void 0 : _c.songs) register(saved.w.songs.map((x) => x.song));
    renderFront(saved.w, saved.lists);
  }
  Promise.all([weekly, pRecent, pNewest, pFrequent]).then(([w, recent2, newest2, frequent2]) => {
    if (UI.route !== homeRoute) return;
    const lists = { recent: recent2, newest: newest2, frequent: frequent2 };
    renderFront(w, lists);
    store.set("front", { w, lists: { recent: recent2.slice(0, 24), newest: newest2.slice(0, 8), frequent: frequent2.slice(0, 30) } });
  });
  const [recent, newest, frequent, random, starred, genres, highest] = await Promise.all([
    pRecent,
    pNewest,
    pFrequent,
    albums("random", 24).catch(() => []),
    albums("starred", 24).catch(() => []),
    API.call("getGenres", {}, { cache: 10 * MIN }).then((r) => {
      var _a3;
      return ((_a3 = r.genres) == null ? void 0 : _a3.genre) || [];
    }).catch(() => []),
    albums("highest", 24).then((l) => l.filter((a) => a.userRating)).catch(() => [])
  ]);
  if (UI.route.name !== "home") return;
  const recentIds = new Set(recent.map((a) => a.id));
  const rediscover = dayOrder(frequent.filter((a) => !recentIds.has(a.id))).slice(0, 18);
  const pick4 = (arr) => shuffleArr(arr.filter((a) => a.coverArt)).slice(0, 4);
  const mixDefs = [
    { key: "mix-library", title: "Shuffle your library", sub: "Never ends, and leans towards what you haven't heard lately", covers: pick4(random.length ? random : newest) },
    { key: "mix-favorites", title: "Your Favorites", sub: "Songs you've hearted, shuffled", covers: pick4(starred.length ? starred : frequent) },
    { key: "mix-new", title: "Fresh in the library", sub: "The latest albums you've added", covers: pick4(newest) }
  ];
  $("#mixes").innerHTML = mixDefs.map((m) => '<button class="mix" data-act="'.concat(m.key, '">\n      <div class="mix-collage">').concat((m.covers.length ? Array.from({ length: 4 }, (_, k) => m.covers[k % m.covers.length]) : []).map((a) => '<img src="'.concat(esc(API.cover(a.coverArt, 120)), '" alt="">')).join(""), '</div>\n      <span class="mix-kicker">Mix</span>\n      <span class="mix-title">').concat(esc(m.title), '</span>\n      <span class="mix-sub">').concat(esc(m.sub), "</span>\n    </button>")).join("");
  $$("#mixes .mix").forEach((el, i) => {
    const c = mixDefs[i].covers[0];
    if (c) extractTint(API.cover(c.coverArt, 300)).then((rgb) => setColour(el, rgb, "mix"));
  });
  const topGenres = genres.slice().sort((a, b) => (b.albumCount || 0) - (a.albumCount || 0)).slice(0, 18);
  const decades = [];
  const yearNow = (/* @__PURE__ */ new Date()).getFullYear();
  for (let d = Math.floor(yearNow / 10) * 10; d >= 1950; d -= 10) decades.push(d);
  let html = "";
  if (recent.length) html += section("Recently Played", shelf(recent), "#/albums?sort=recent");
  if (newest.length) html += section("Recently Added", shelf(newest), "#/albums?sort=newest");
  if (highest.length) {
    html += '<section class="section"><div class="section-head"><h2>Top Rated</h2><span class="head-links"><a href="#" data-act="mix-top">Play your 5-star songs</a><a href="#/albums?sort=highest">See all</a></span></div>'.concat(shelf(highest), "</section>");
  }
  if (frequent.length) html += section("On Repeat", shelf(frequent.slice(0, 24)), "#/albums?sort=frequent");
  if (rediscover.length >= 4) html += section("Rediscover", shelf(rediscover));
  if (random.length) html += section("Something Different", shelf(random), "#/albums?sort=random");
  if (starred.length) html += section("Favorite Albums", shelf(starred), "#/favorites");
  if (topGenres.length) html += section("Genres", '<div class="chips">'.concat(topGenres.map((g) => '<a class="chip" href="#/genre/'.concat(encodeURIComponent(g.value), '">').concat(esc(g.value), "</a>")).join(""), "</div>"));
  html += section("Decades", '<div class="chips">'.concat(decades.map((d) => '<a class="chip" href="#/decade/'.concat(d, '">').concat(d, "s</a>")).join(""), "</div>"));
  if (!recent.length && !newest.length) html = '<div class="empty"><h3>Your library is empty</h3><p>Add music to Navidrome and run a scan, then come back here.</p></div>';
  $("#home-rest").innerHTML = html;
};
function renderFront(w, { recent, newest, frequent }) {
  const box = $("#front");
  if (!box) return;
  const fmtDay = (ts, opts) => new Date(ts * 1e3).toLocaleDateString(void 0, opts);
  let album, kicker, quote, strip = "", chartTitle, chart = "";
  if (w && (w.album || w.songs.length)) {
    const last = w.range === "week";
    $("#mast-kicker").textContent = last ? "Your last week in music" : "Your week in music";
    if (w.from && w.to) {
      const a = fmtDay(w.from, { day: "numeric", month: "long" }), b = fmtDay(w.to - 1, { day: "numeric", month: "long", year: "numeric" });
      $("#mast-when").textContent = "".concat(a, " \u2013 ").concat(b);
    }
    album = w.album;
    kicker = last ? "Your album of last week" : "Your album of the week";
    if (album && w.albumPlays) quote = playedFrom(w.albumPlays, last ? " last week" : " this week");
    const span = last ? "last week" : "this week";
    const cells = [
      w.listens != null && [w.listens.toLocaleString(), "plays ".concat(span)],
      w.artists != null && [w.artists.toLocaleString(), w.artists === 1 ? "artist" : "artists"],
      w.releases != null && [w.releases.toLocaleString(), w.releases === 1 ? "album" : "albums"],
      w.genre && [w.genre, "your top genre"]
    ].filter(Boolean);
    if (cells.length) strip = '<div class="feature-strip">'.concat(cells.map(([n, l]) => "<div><b>".concat(esc(n), "</b>").concat(esc(l), "</div>")).join(""), "</div>");
    if (w.songs.length) {
      chartTitle = "Your top ".concat(w.songs.length === 1 ? "song" : w.songs.length, " ").concat(span);
      const listId = newList(w.songs.map((x) => x.song));
      chart = w.songs.map((x, i) => '<button class="chart-row" data-act="play-row" data-list="'.concat(listId, '" data-i="').concat(i, '" data-song="').concat(esc(x.song.id), '">\n          <span class="chart-no">').concat(i + 1, '</span><img loading="lazy" src="').concat(esc(API.cover(x.song.coverArt, 120)), '" alt="">\n          <span><span class="chart-title">').concat(esc(x.song.title), '</span><span class="chart-sub">').concat(esc(x.song.artist || "")).concat(x.plays ? " \xB7 ".concat(plural(x.plays, "play")) : "", "</span></span></button>")).join("");
    }
  }
  if (!album) {
    const top = new Set(frequent.slice(0, 30).map((a) => a.id));
    album = recent.find((a) => top.has(a.id)) || recent[0] || frequent[0] || newest[0];
    if (!album) {
      box.remove();
      return;
    }
    if (!kicker) kicker = top.has(album.id) ? "On heavy rotation" : recent.includes(album) ? "Recently played" : "New in the library";
    if (!quote) quote = album.playCount ? playedFrom(album.playCount, " so far", "You've") : "Waiting for its first spin.";
  }
  if (!chart) {
    const list = frequent.filter((a) => a.playCount).slice(0, 5);
    if (list.length) {
      chartTitle = "Your most played albums";
      chart = list.map((a, i) => '<a class="chart-row" href="#/album/'.concat(esc(a.id), '"><span class="chart-no">').concat(i + 1, '</span>\n          <img loading="lazy" src="').concat(esc(API.cover(a.coverArt, 120)), '" alt="">\n          <span><span class="chart-title">').concat(esc(a.name), '</span><span class="chart-sub">').concat(esc(a.artist || ""), " \xB7 ").concat(plural(a.playCount, "play"), "</span></span></a>")).join("");
    }
  }
  box.classList.remove("skel-front");
  box.innerHTML = '<div class="feature">\n      <a class="art" href="#/album/'.concat(esc(album.id), '">').concat(artImg(album.coverArt, 600, album.name).replace('loading="lazy"', 'fetchpriority="high"'), '</a>\n      <div class="feature-text">\n        <span class="label">').concat(esc(kicker), '</span>\n        <h2 class="feature-title cond').concat(accented(album.name) ? " h-acc" : "", '"><a href="#/album/').concat(esc(album.id), '">').concat(esc(album.name), "</a></h2>\n        ").concat(album.artistId ? '<a class="feature-by" href="#/artist/'.concat(esc(album.artistId), '">') : '<span class="feature-by">').concat(esc(album.artist || "")).concat(album.year ? " \xB7 ".concat(album.year) : "").concat(album.artistId ? "</a>" : "</span>", '\n        <p class="feature-quote">').concat(esc(quote || ""), '</p>\n        <button class="btn btn-primary" data-act="play-album" data-id="').concat(esc(album.id), '">').concat(icon("play"), "Play the album</button>\n      </div>\n      ").concat(strip, '\n    </div>\n    <div class="chart">').concat(chart ? '<span class="label">'.concat(esc(chartTitle), "</span>").concat(chart) : '<span class="label">Your chart</span><p class="front-note">Play some music and your most played albums will show up here.</p>', "</div>");
  applyTint($(".feature", box), API.cover(album.coverArt, 300));
  fitTitle($(".feature-title", box));
  markPlaying();
}
View.albums = async (main, params) => {
  const sorts = [
    ["newest", "Recently Added"],
    ["recent", "Recently Played"],
    ["frequent", "Most Played"],
    ["highest", "Top Rated"],
    ["alphabeticalByName", "Title"],
    ["alphabeticalByArtist", "Artist"],
    ["random", "Random"]
  ];
  const sort = sorts.some(([k]) => k === params.get("sort")) ? params.get("sort") : store.get("albumSort") || "newest";
  main.innerHTML = '<div class="page-head"><h1 class="page-title">Albums</h1>\n    <select class="select" id="album-sort" aria-label="Sort albums">'.concat(sorts.map(([k, l]) => '<option value="'.concat(k, '"').concat(k === sort ? " selected" : "", ">").concat(l, "</option>")).join(""), '</select></div>\n    <div id="album-grid" class="grid"></div><div class="load-more"><button class="btn" id="more" hidden>Load more</button></div>');
  $("#album-sort").onchange = (e) => {
    store.set("albumSort", e.target.value);
    location.hash = "#/albums?sort=" + e.target.value;
  };
  const byLetter = sort === "alphabeticalByName" ? (a) => a.name : sort === "alphabeticalByArtist" ? (a) => a.artist : null;
  let letter = null;
  let offset = 0;
  const size = 60, route = UI.route;
  const more = async () => {
    const list = await albums(sort, size, offset);
    if (UI.route !== route) return;
    $("#album-grid").insertAdjacentHTML("beforeend", list.map((a) => {
      const l = byLetter && firstLetter(byLetter(a));
      const head = l && l !== letter ? '<h2 class="az-head">'.concat(esc(letter = l), "</h2>") : "";
      return head + albumCard(a);
    }).join(""));
    offset += list.length;
    $("#more").hidden = list.length < size || sort === "random";
    if (!offset) $("#album-grid").outerHTML = '<div class="empty"><h3>No albums yet</h3></div>';
  };
  $("#more").onclick = () => run(more);
  await more();
};
const firstLetter = (s) => {
  const c = String(s || "").replace(/^(the|a|an)\s+/i, "").normalize("NFKD").trim().charAt(0).toUpperCase();
  return /[A-Z]/.test(c) ? c : "#";
};
View.album = async (main, params, id) => {
  main.innerHTML = '<div class="sleeve"><div class="sleeve-front"><div class="art skel"></div></div><div class="sleeve-back"></div></div>';
  const { album: a, songs } = await albumSongs(id);
  if (UI.route.id !== id) return;
  const starred = !!a.starred;
  if (starred) UI.starredAlbums.add(a.id);
  else UI.starredAlbums.delete(a.id);
  const total = songs.reduce((t, s) => t + (s.duration || 0), 0);
  main.innerHTML = '<article class="sleeve">\n      <header class="sleeve-front">\n        <div class="art">'.concat(artImg(a.coverArt, 600, a.name), '</div>\n        <div>\n          <div class="detail-kicker">').concat(a.isCompilation ? "Compilation" : "Album", "</div>\n          <h1").concat(titleSize(a.name), ">").concat(esc(a.name), "</h1>\n          ").concat(a.artistId ? '<a class="detail-artist" href="#/artist/'.concat(esc(a.artistId), '">').concat(esc(a.artist), "</a>") : '<div class="detail-artist">'.concat(esc(a.artist || ""), "</div>"), '\n          <div class="detail-meta">').concat(albumMeta(a, songs), "</div>\n          ").concat(typeof Rating !== "undefined" ? '<div class="album-rate"><span class="label">Your rating</span>'.concat(Rating.stars(a.userRating || 0, 'data-kind="album" data-id="'.concat(esc(a.id), '"')), "</div>") : "", '\n        </div>\n      </header>\n      <div class="sleeve-back">\n        <div class="detail-actions">\n          <button class="btn btn-primary" data-act="play-album" data-id="').concat(esc(a.id), '">').concat(icon("play"), 'Play</button>\n          <button class="btn" data-act="shuffle-album" data-id="').concat(esc(a.id), '">').concat(icon("shuffle"), 'Shuffle</button>\n          <button class="btn btn-fav').concat(starred ? " on" : "", '" data-act="star-album" data-id="').concat(esc(a.id), '">').concat(heartIcon(starred)).concat(starred ? "Favorited" : "Favorite", '</button>\n          <button class="btn btn-more" data-act="menu-album" data-id="').concat(esc(a.id), '" aria-label="More">').concat(icon("more"), "</button>\n        </div>\n        ").concat(trackRows(songs, { sides: true }), '\n        <p class="album-foot">').concat(plural(songs.length, "song"), ", ").concat(fmtLong(total)).concat(a.played ? " \xB7 last played ".concat(esc(new Date(a.played).toLocaleDateString(void 0, { day: "numeric", month: "long", year: "numeric" }))) : "", '</p>\n        <div class="liner" id="liner">').concat(creditsHtml(a, songs)).concat(typeof specSheet === "function" ? specSheet(songs) : "", '</div>\n      </div>\n    </article>\n    <div id="album-more"></div>');
  if (UI.vt) $(".sleeve-front .art", main).style.viewTransitionName = "cover";
  applyTint($(".sleeve-front", main), API.cover(a.coverArt, 300));
  fitTitle($(".sleeve-front h1", main));
  markPlaying();
  API.call("getAlbumInfo2", { id }, { cache: 30 * MIN }).then((r) => {
    var _a2;
    const box = $("#liner");
    const text = plainText((_a2 = r.albumInfo) == null ? void 0 : _a2.notes);
    if (text && box && UI.route.id === id) box.insertAdjacentHTML("afterbegin", '<p class="liner-notes">'.concat(esc(text), "</p>"));
  }).catch(() => {
  });
  if (a.artistId) {
    API.call("getArtist", { id: a.artistId }, { cache: 5 * MIN }).then((r) => {
      const others = (r.artist.album || []).filter((x) => x.id !== a.id);
      if (others.length && UI.route.id === id) $("#album-more").innerHTML = section("More by ".concat(a.artist), shelf(others), "#/artist/".concat(a.artistId));
    }).catch(() => {
    });
  }
};
View.artists = async (main) => {
  var _a2;
  main.innerHTML = '<h1 class="page-title">Artists</h1><div id="artist-grid">'.concat(skeletonShelf(), "</div>");
  const r = await API.call("getArtists", {}, { cache: 5 * MIN });
  if (UI.route.name !== "artists") return;
  const list = (((_a2 = r.artists) == null ? void 0 : _a2.index) || []).flatMap((i) => i.artist || []);
  $("#artist-grid").outerHTML = list.length ? grid(list, artistCard) : '<div class="empty"><h3>No artists yet</h3></div>';
};
View.artist = async (main, params, id) => {
  var _a2;
  main.innerHTML = '<header class="profile"><div class="profile-text"></div><div class="profile-photo skel"></div></header>';
  const r = await API.call("getArtist", { id }, { cache: 5 * MIN });
  if (UI.route.id !== id) return;
  const a = r.artist;
  const list = (a.album || []).slice().sort((x, y) => (y.year || 0) - (x.year || 0));
  const heroSrc = a.artistImageUrl || (a.coverArt ? API.cover(a.coverArt, 1200) : "") || (list[0] ? API.cover(list[0].coverArt, 1200) : "");
  const typeOf = (x) => {
    var _a3;
    return String(((_a3 = x.releaseTypes) == null ? void 0 : _a3[0]) || "").toLowerCase();
  };
  const groups = [["album", "Albums"], ["ep", "EPs"], ["single", "Singles"], ["live", "Live"], ["compilation", "Compilations"]];
  let disco = "";
  if (list.some((x) => {
    var _a3;
    return (_a3 = x.releaseTypes) == null ? void 0 : _a3.length;
  })) {
    const used = /* @__PURE__ */ new Set();
    for (const [k, title] of groups) {
      const g = list.filter((x) => typeOf(x) === k);
      g.forEach((x) => used.add(x));
      if (g.length) disco += section(title, grid(g, discCard));
    }
    const rest = list.filter((x) => !used.has(x));
    if (rest.length) disco += section(disco ? "Other releases" : "Discography", grid(rest, discCard));
  } else disco = section("Discography", grid(list, discCard));
  main.innerHTML = '<header class="profile">\n      <div class="profile-text">\n        <div class="detail-kicker">Artist \xB7 '.concat(plural(list.length, "album"), "</div>\n        <h1").concat(titleSize(a.name), ">").concat(esc(a.name), '</h1>\n        <div class="profile-acts">\n          <button class="hero-play" data-act="play-artist" data-id="').concat(esc(a.id), '" aria-label="Play ').concat(esc(a.name), ', shuffled">').concat(icon("play"), 'Play</button>\n          <button class="hero-radio" data-act="radio-artist" data-id="').concat(esc(a.id), '">').concat(icon("radio"), 'Radio</button>\n        </div>\n      </div>\n      <div class="profile-photo">').concat(heroSrc ? '<img src="'.concat(esc(heroSrc), '" alt="">') : "", '</div>\n    </header>\n    <div class="profile-cols"><div id="artist-bio"></div><div id="artist-top"></div></div>\n    ').concat(disco, '\n    <div id="artist-similar"></div>');
  applyTint($(".profile", main), API.cover(a.coverArt || ((_a2 = list[0]) == null ? void 0 : _a2.coverArt), 300));
  API.call("getTopSongs", { artist: a.name, count: 10 }, { cache: 30 * MIN }).then((t) => {
    var _a3;
    const songs = ((_a3 = t.topSongs) == null ? void 0 : _a3.song) || [];
    if (songs.length && UI.route.id === id) $("#artist-top").innerHTML = section("Top Songs", trackRows(songs.slice(0, 10), { art: true, numbers: "index" }));
    markPlaying();
  }).catch(() => {
  });
  API.call("getArtistInfo2", { id, count: 12 }, { cache: 30 * MIN }).then((info) => {
    if (UI.route.id !== id) return;
    const i = info.artistInfo2 || {};
    const sim = i.similarArtist || [];
    if (sim.length) $("#artist-similar").innerHTML = section("Similar Artists in Your Library", shelf(sim, artistCard));
    if (i.biography) {
      const text = plainText(i.biography);
      if (text) {
        $("#artist-bio").innerHTML = section("Profile", '<p class="bio'.concat(text.length > 700 ? " clamped" : "", '">').concat(esc(text), "</p>").concat(text.length > 700 ? '<button class="bio-more" data-act="bio-more">Read more</button>' : ""));
      }
    }
  }).catch(() => {
  });
};
function discCard(a) {
  return '<a class="card" href="#/album/'.concat(esc(a.id), '">\n    <div class="art">').concat(artImg(a.coverArt, 300), '\n      <button class="art-play" data-act="play-album" data-id="').concat(esc(a.id), '" aria-label="Play ').concat(esc(a.name), '">').concat(icon("play"), "</button>\n    </div>\n    ").concat(a.year ? '<div class="card-year">'.concat(a.year, "</div>") : "", '\n    <div class="card-title">').concat(esc(a.name), "</div>\n  </a>");
}
View.songs = async (main) => {
  main.innerHTML = '<div class="page-head"><h1 class="page-title">Songs</h1>\n    <button class="btn btn-primary" data-act="mix-library">'.concat(icon("shuffle"), 'Shuffle all</button></div>\n    <div id="song-list"></div><div class="load-more"><button class="btn" id="more" hidden>Load more</button></div>');
  let offset = 0, listId = null;
  const size = View.songs.size || 100, route = UI.route;
  const more = async () => {
    var _a2, _b2;
    const r = await API.call("search3", { query: "", songCount: size, songOffset: offset, albumCount: 0, artistCount: 0 });
    if (UI.route !== route) return;
    const songs = ((_a2 = r.searchResult3) == null ? void 0 : _a2.song) || [];
    $("#song-list").insertAdjacentHTML("beforeend", trackRows(songs, { art: true, numbers: "index", into: listId }));
    listId = ((_b2 = $("#song-list .tracks:last-child .track")) == null ? void 0 : _b2.dataset.list) || listId;
    offset += songs.length;
    $("#more").hidden = songs.length < size;
    markPlaying();
  };
  $("#more").onclick = () => run(more);
  await more();
};
View.playlists = async (main) => {
  var _a2;
  const route = UI.route;
  main.innerHTML = '<h1 class="page-title">Playlists</h1><div id="pl"></div>';
  const r = await API.call("getPlaylists", {}, { cache: MIN });
  if (UI.route !== route) return;
  const list = ((_a2 = r.playlists) == null ? void 0 : _a2.playlist) || [];
  $("#pl").outerHTML = list.length ? grid(list, playlistCard) : '<div class="empty"><h3>No playlists yet</h3><p>Playlists you make in Navidrome show up here.</p></div>';
};
View.playlist = async (main, params, id) => {
  main.innerHTML = '<div class="detail"><div class="art skel"></div><div></div></div>';
  const r = await API.call("getPlaylist", { id });
  if (UI.route.id !== id) return;
  const p = r.playlist;
  const songs = p.entry || [];
  main.innerHTML = '<header class="detail">\n      <div class="art">'.concat(artImg(p.coverArt, 600, p.name), '</div>\n      <div>\n        <div class="detail-kicker">Playlist</div>\n        <h1').concat(titleSize(p.name), ">").concat(esc(p.name), '</h1>\n        <div class="detail-meta">').concat(esc(p.comment || "")).concat(p.comment ? " \xB7 " : "").concat(plural(songs.length, "song"), ", ").concat(fmtLong(p.duration), '</div>\n        <div class="detail-actions">\n          <button class="btn btn-primary" data-act="play-playlist" data-id="').concat(esc(p.id), '">').concat(icon("play"), 'Play</button>\n          <button class="btn" data-act="shuffle-playlist" data-id="').concat(esc(p.id), '">').concat(icon("shuffle"), "Shuffle</button>\n        </div>\n      </div>\n    </header>\n    ").concat(songs.length ? trackRows(songs, { art: true, numbers: "index" }) : '<div class="empty"><h3>This playlist is empty</h3></div>');
  applyTint($(".detail", main), API.cover(p.coverArt, 300));
  markPlaying();
};
View.favorites = async (main) => {
  main.innerHTML = '<h1 class="page-title">Favorites</h1><div id="fav"></div>';
  const r = await API.call("getStarred2");
  if (UI.route.name !== "favorites") return;
  const s = r.starred2 || {};
  const songs = s.song || [], al = s.album || [], ar = s.artist || [];
  al.forEach((a) => UI.starredAlbums.add(a.id));
  let html = "";
  if (songs.length) html += section("Songs", '<div class="detail-actions" style="margin-bottom:6px">\n      <button class="btn btn-primary" data-act="mix-favorites">'.concat(icon("shuffle"), "Shuffle favorites</button></div>\n      ").concat(trackRows(songs, { art: true, numbers: "index" })));
  if (al.length) html += section("Albums", shelf(al));
  if (ar.length) html += section("Artists", shelf(ar, artistCard));
  $("#fav").innerHTML = html || '<div class="empty"><h3>No favorites yet</h3><p>Tap the heart on any song or album to save it here.</p></div>';
  markPlaying();
};
View.genre = async (main, params, name) => {
  name = decodeURIComponent(name);
  const route = UI.route;
  main.innerHTML = '<div class="page-head"><h1 class="page-title anyname '.concat(titleSize(name).replace(/^ class="|"$/g, ""), '">').concat(esc(name), '</h1>\n    <div class="detail-actions"><button class="btn btn-primary" data-act="radio-genre" data-id="').concat(esc(name), '">').concat(icon("radio")).concat(esc(name), ' Radio</button></div></div>\n    <div id="album-grid" class="grid"></div><div class="load-more"><button class="btn" id="more" hidden>Load more</button></div>');
  fitTitle($(".page-title", main));
  let offset = 0;
  const size = 60;
  const more = async () => {
    const list = await albums("byGenre", size, offset, { genre: name });
    if (UI.route !== route) return;
    $("#album-grid").insertAdjacentHTML("beforeend", list.map((a) => albumCard(a)).join(""));
    offset += list.length;
    $("#more").hidden = list.length < size;
    if (!offset) $("#album-grid").outerHTML = '<div class="empty"><h3>No albums in this genre</h3></div>';
  };
  $("#more").onclick = () => run(more);
  await more();
};
View.decade = async (main, params, start2) => {
  const from = parseInt(start2, 10) || 2e3, to = from + 9, route = UI.route;
  main.innerHTML = '<div class="page-head"><h1 class="page-title">The '.concat(from, 's</h1>\n    <div class="detail-actions"><button class="btn btn-primary" data-act="radio-decade" data-id="').concat(from, '">').concat(icon("radio")).concat(from, 's Radio</button></div></div><div id="d"></div>');
  const list = Catalog.named() ? Catalog.byYear(from, to) : shuffleArr(await albums("byYear", 200, 0, { fromYear: from, toYear: to })).slice(0, 120);
  if (UI.route !== route) return;
  if (list.length) longGrid($("#d"), list, Names.yearCard);
  else $("#d").outerHTML = '<div class="empty"><h3>Nothing from this decade yet</h3></div>';
};
View.library = async (main) => {
  main.innerHTML = '<h1 class="page-title">Library</h1>\n    <nav class="lib-links">\n      <a href="#/playlists"><span class="ico">'.concat(icon("playlist"), '</span>Playlists</a>\n      <a href="#/artists"><span class="ico">').concat(icon("artist"), '</span>Artists</a>\n      <a href="#/albums"><span class="ico">').concat(icon("album"), '</span>Albums</a>\n      <a href="#/songs"><span class="ico">').concat(icon("song"), '</span>Songs</a>\n      <a href="#/favorites"><span class="ico">').concat(icon("heart"), '</span>Favorites</a>\n      <a href="#/settings"><span class="ico">').concat(icon("settings"), '</span>Settings</a>\n    </nav>\n    <div id="lib-recent">').concat(section("Recently Added", skeletonShelf()), "</div>");
  const list = await albums("newest", 24);
  if (UI.route.name !== "library") return;
  $("#lib-recent").innerHTML = list.length ? section("Recently Added", grid(list), "#/albums?sort=newest") : "";
};
View.search = async (main, params) => {
  const q = params.get("q") || "";
  main.innerHTML = '<form class="search-big" id="search-form" role="search">\n      <span class="ico">'.concat(icon("search"), '</span>\n      <input type="search" name="q" value="').concat(esc(q), '" placeholder="Artists, albums, songs" aria-label="Search" autocomplete="off">\n    </form><div id="results"></div>');
  const input = $("#search-form input");
  const go = debounce((v) => {
    history.replaceState(null, "", "#/search" + (v ? "?q=" + encodeURIComponent(v) : ""));
    UI.route.params = new URLSearchParams(v ? "q=" + v : "");
    run(() => searchResults(v));
  }, 250);
  input.addEventListener("input", (e) => go(e.target.value.trim()));
  $("#search-form").onsubmit = (e) => {
    e.preventDefault();
    input.blur();
  };
  if (!q) setTimeout(() => input.focus(), 50);
  await searchResults(q);
};
async function searchResults(q) {
  var _a2;
  const box = $("#results");
  if (!box) return;
  if (!q) {
    const genres = await API.call("getGenres", {}, { cache: 10 * MIN }).then((r2) => {
      var _a3;
      return ((_a3 = r2.genres) == null ? void 0 : _a3.genre) || [];
    }).catch(() => []);
    if (!$("#results")) return;
    const top2 = genres.slice().sort((a, b) => (b.albumCount || 0) - (a.albumCount || 0)).slice(0, 30);
    box.innerHTML = top2.length ? section("Browse by Genre", '<div class="chips">'.concat(top2.map((g) => '<a class="chip" href="#/genre/'.concat(encodeURIComponent(g.value), '">').concat(esc(g.value), "</a>")).join(""), "</div>")) : "";
    return;
  }
  const r = await API.call("search3", { query: q, artistCount: 12, albumCount: 18, songCount: 30 });
  if ((((_a2 = $("#search-form input")) == null ? void 0 : _a2.value.trim()) || "") !== q) return;
  const res = r.searchResult3 || {};
  const fold = (x) => String(x || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  const fq = fold(q);
  const rank = (name) => {
    const n = fold(name);
    return n === fq ? 0 : n.startsWith(fq) ? 1 : (" " + n).includes(" " + fq) ? 2 : 3;
  };
  const order = (list, name) => list.map((x, i) => ({ x, i, r: rank(name(x)) })).sort((a, b) => a.r - b.r || (b.x.playCount || 0) - (a.x.playCount || 0) || a.i - b.i).map((o) => o.x);
  const ar = order(res.artist || [], (a) => a.name), al = order(res.album || [], (a) => a.name), so = order(res.song || [], (s) => s.title);
  if (!ar.length && !al.length && !so.length) {
    box.innerHTML = '<div class="empty"><h3>No results for \u201C'.concat(esc(q), "\u201D</h3><p>Check the spelling or try a shorter search.</p></div>");
    return;
  }
  const top = [
    ar[0] && { kind: "artist", v: ar[0], r: rank(ar[0].name) },
    al[0] && { kind: "album", v: al[0], r: rank(al[0].name) },
    so[0] && { kind: "song", v: so[0], r: rank(so[0].title) }
  ].filter(Boolean).sort((a, b) => a.r - b.r)[0];
  const t = top.v;
  const topHtml = '<a class="top-result" href="'.concat(top.kind === "artist" ? "#/artist/" + esc(t.id) : top.kind === "album" ? "#/album/" + esc(t.id) : "#/album/" + esc(t.albumId), '">\n      <div class="art').concat(top.kind === "artist" ? '" style="border-radius:50%' : "", '">').concat(t.coverArt || top.kind !== "artist" ? artImg(t.coverArt, 200) : '<div class="art-fallback">'.concat(icon("artist"), "</div>"), "</div>\n      <div><h3>").concat(esc(t.name || t.title), "</h3><p>").concat(top.kind === "artist" ? "Artist" : top.kind === "album" ? "Album \xB7 " + esc(t.artist) : "Song \xB7 " + esc(t.artist), "</p></div>\n    </a>");
  box.innerHTML = '<div class="search-split">\n      '.concat(section("Top Result", topHtml), "\n      ").concat(so.length ? section("Songs", trackRows(so.slice(0, 6), { art: true, album: false, numbers: "index" })) : "<div></div>", "\n    </div>\n    ").concat(ar.length ? section("Artists", shelf(ar, artistCard)) : "", "\n    ").concat(al.length ? section("Albums", shelf(al)) : "", "\n    ").concat(so.length > 6 ? section("More Songs", trackRows(so.slice(6), { art: true, numbers: "index" })) : "");
  markPlaying();
}
const UI = {
  route: { name: "", id: null, params: new URLSearchParams() },
  scrubbing: false,
  starredAlbums: /* @__PURE__ */ new Set(),
  npView: "art",
  parse() {
    const raw = location.hash.replace(/^#\/?/, "") || "home";
    const [path, qs = ""] = raw.split("?");
    const [name, ...rest] = path.split("/");
    return { name: name || "home", id: rest.join("/") || null, params: new URLSearchParams(qs) };
  },
  async render() {
    const r = this.parse();
    const view = View[r.name] || View.home;
    this.route = r;
    Menu.close();
    const main = $("#main");
    $$("[data-nav]").forEach((a) => {
      const n = a.dataset.nav;
      const active = n === r.name || n === "library" && !["home", "search"].includes(r.name) && a.closest(".tabbar") || n === "playlists" && r.name === "playlist" || n === "albums" && r.name === "album" && !a.closest(".tabbar") || n === "artists" && r.name === "artist" && !a.closest(".tabbar");
      a.classList.toggle("active", !!active);
    });
    main.style.scrollBehavior = "auto";
    main.scrollTop = 0;
    main.style.scrollBehavior = "";
    this.backButton(r, main);
    const path = r.name + "/" + (r.id || "");
    const turned = path !== this.lastPath;
    this.lastPath = path;
    const img = this.coverFrom;
    this.coverFrom = null;
    let p;
    const start2 = () => {
      p = this.route === r ? view(main, r.params, r.id) : Promise.resolve();
      return p;
    };
    if (img && img.isConnected && r.name === "album" && document.startViewTransition && !Player.volLocked && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      img.style.viewTransitionName = "cover";
      this.vt = true;
      const vt = document.startViewTransition(async () => {
        start2();
        await Promise.race([p.catch(() => {
        }), new Promise((res) => setTimeout(res, 320))]);
        const art = $(".sleeve-front .art", main);
        if (art) art.style.viewTransitionName = "cover";
      });
      vt.finished.finally(() => {
        this.vt = false;
        $$('[style*="view-transition-name"]').forEach((e) => {
          e.style.viewTransitionName = "";
        });
      });
      await vt.updateCallbackDone.catch(() => {
      });
    } else {
      if (turned) {
        main.classList.remove("turn");
        void main.offsetWidth;
        main.classList.add("turn");
      }
      start2();
    }
    try {
      await p;
      if (this.route !== r) return;
      this.backButton(r, main, true);
      this.restoreScroll();
    } catch (e) {
      if (this.route !== r) return;
      main.innerHTML = '<div class="empty"><h3>Couldn\'t load this page</h3><p>'.concat(esc(e.message), '</p><button class="btn" data-act="reload">Try again</button></div>');
    }
  },
  // Phone: a back arrow on every page that isn't one of the three tabs. Pages that open with a colour header to the
  // top edge (album, artist, playlist) carry it on that header; the others make room for it above their title.
  trail: [location.hash],
  scrolls: {},
  backTo: null,
  pressed: null,
  // Where the page on screen is scrolled to, and the link that was pressed on it (or the one in the middle of the screen)
  // with its height: rows that haven't been seen yet only have a guessed height, so the number alone lands beside it.
  place(next) {
    const m = $("#main"), box = m.getBoundingClientRect(), links = 'a[href^="#/"]';
    let a = this.pressed;
    this.pressed = null;
    if (!a || !m.contains(a) || a.getAttribute("href") !== next) {
      const mid = m.scrollTop && document.elementFromPoint(box.left + box.width * 0.3, box.top + box.height / 2);
      const el = mid && m.contains(mid) && mid.closest("".concat(links, ", .card, .track"));
      a = el ? el.matches(links) ? el : $(links, el) : null;
    }
    const href = a && a.getAttribute("href");
    return { top: m.scrollTop, href, nth: a ? this.links(href).indexOf(a) : 0, y: a ? a.getBoundingClientRect().top : 0 };
  },
  links: (href) => $$("#main a[href]").filter((x) => x.getAttribute("href") === href),
  // Going back: scroll to where the page was. Long lists draw (and load more) in steps, so keep trying for a moment.
  restoreScroll() {
    const to = this.backTo, m = $("#main"), t0 = Date.now(), h = location.hash;
    this.backTo = null;
    const keys = this.byKey;
    if (!to || !to.top && !keys) return;
    let calm = 0, own = false;
    const mine = () => {
      own = true;
    };
    for (const ev of ["touchstart", "wheel", "pointerdown", "keydown"]) m.addEventListener(ev, mine, { once: true, passive: true });
    const step = () => {
      if (own || location.hash !== h) return;
      const link = to.href ? this.links(to.href)[to.nth] : null;
      let y = link && to.top ? m.scrollTop + link.getBoundingClientRect().top - to.y : to.top;
      if (Math.abs(y - to.top) > Math.max(m.clientHeight, to.top * 0.15)) y = to.top;
      const off = y - m.scrollTop;
      if (Math.abs(off) > 1) {
        m.style.scrollBehavior = "auto";
        m.scrollTop = y;
        m.style.scrollBehavior = "";
      }
      calm = Math.abs(off) > 1 ? 0 : calm + 1;
      if (keys && link && calm === 1 && (!document.activeElement || document.activeElement === document.body || document.activeElement === m)) link.focus({ preventScroll: true });
      if (calm < 8 && Date.now() - t0 < 3e3) setTimeout(step, calm ? 80 : 30);
    };
    step();
  },
  backButton(r, main, drawn) {
    const b = $(".back-btn"), app = $(".app");
    if (!b || !app) return;
    const root = ["home", "library", "search"].includes(r.name);
    b.hidden = root;
    const first = drawn && main.firstElementChild;
    const bleeds = first ? parseFloat(getComputedStyle(first).marginTop) < 0 : ["album", "artist", "playlist", "lb"].includes(r.name);
    app.classList.toggle("back-pad", !root && !bleeds);
    app.classList.toggle("back-away", false);
  },
  syncPlayer() {
    var _a2;
    const s = Player.current();
    const a = Player.audio;
    const playing = !a.paused;
    $$(".p-toggle, .p-mini-toggle").forEach((b) => {
      b.innerHTML = icon(playing ? "pause" : "play");
      b.setAttribute("aria-label", playing ? "Pause" : "Play");
    });
    $$(".p-shuffle").forEach((b) => {
      b.innerHTML = icon("shuffle");
      b.classList.toggle("on", Player.shuffle);
      b.setAttribute("aria-pressed", Player.shuffle);
    });
    $$(".p-repeat").forEach((b) => {
      b.innerHTML = icon(Player.repeat === "one" ? "repeat1" : "repeat");
      b.classList.toggle("on", Player.repeat !== "off");
    });
    $$(".p-heart, .np-heart").forEach((b) => {
      b.innerHTML = heartIcon(!!(s == null ? void 0 : s.starred));
      b.classList.toggle("on", !!(s == null ? void 0 : s.starred));
      b.hidden = !s;
    });
    $$(".volume").forEach((v) => {
      v.value = Math.round(Player.vol * 100);
      v.style.setProperty("--p", Player.vol * 100 + "%");
    });
    $("#np").classList.toggle("is-paused", !playing);
    $("#app").classList.toggle("idle", !s);
    const key = s ? s.id : "";
    if (this.lastSong !== key) {
      this.lastSong = key;
      const art = s ? API.cover(s.coverArt, 600) : "";
      $(".p-art").src = s ? API.cover(s.coverArt, 120) : "";
      $(".p-title").textContent = s ? s.title : "Not playing";
      $(".p-artist").textContent = s ? s.artist || "" : "";
      $(".np-art").src = art;
      $(".np-bg img").src = art;
      $(".np-title").textContent = s ? s.title : "";
      $(".np-title").classList.toggle("h-acc", !!s && accented(s.title));
      const npA = $(".np-artist");
      npA.textContent = s ? "".concat(s.artist || "").concat(s.album ? " \u2014 " + s.album : "").concat(s.playCount ? " \xB7 " + plural(s.playCount, "play") : "") : "";
      npA.href = (s == null ? void 0 : s.artistId) ? "#/artist/" + s.artistId : "#";
      applyTint($("#np"), art);
      (_a2 = window.Lyrics) == null ? void 0 : _a2.onSong(s);
      document.title = s ? "".concat(s.title, " \xB7 ").concat(s.artist || "") : "Mar\xE9";
      if ("mediaSession" in navigator && s) {
        const abs = (u) => new URL(u, location.href).href;
        navigator.mediaSession.metadata = new MediaMetadata({
          title: s.title,
          artist: s.artist || "",
          album: s.album || "",
          artwork: [256, 512].map((n) => ({ src: abs(API.cover(s.coverArt, n)), sizes: "".concat(n, "x").concat(n), type: "image/jpeg" }))
        });
      }
    }
    if ("mediaSession" in navigator) navigator.mediaSession.playbackState = s ? playing ? "playing" : "paused" : "none";
    this.renderQueue();
    markPlaying();
  },
  renderQueue() {
    var _a2;
    const box = $("#np-queue");
    if ($("#np").hidden) return;
    const q = Player.queue, cur = Player.index;
    if (!q.length) {
      box.innerHTML = '<h3>Up Next</h3><p class="hint">Your queue is empty.</p>';
      return;
    }
    const start2 = Math.max(0, cur - 2);
    const shown = q.slice(start2, start2 + 150);
    const radio = (_a2 = window.Radio) == null ? void 0 : _a2.label();
    box.innerHTML = '<h3>Up Next</h3><p class="hint">'.concat(radio ? "Playing ".concat(esc(radio), " \xB7 more songs are added as you listen") : "".concat(Player.shuffle ? "Shuffling \xB7 " : "").concat(plural(q.length - cur - 1, "song"), " after this one"), "</p>") + shown.map((s, k) => {
      const i = start2 + k;
      return '<div class="q-item'.concat(i === cur ? " current" : "").concat(i < cur ? " past" : "", '" data-act="jump" data-i="').concat(i, '">\n          <img loading="lazy" src="').concat(esc(API.cover(s.coverArt, 88)), '" alt="">\n          <div class="t-main"><div class="t-title">').concat(esc(s.title), '</div><div class="t-sub">').concat(esc(s.artist || ""), "</div></div>\n          ").concat(i > cur ? '<button class="q-remove" data-act="q-remove" data-i="'.concat(i, '" aria-label="Remove from queue">').concat(icon("x"), "</button>") : "<span></span>", "\n        </div>");
    }).join("");
    const curEl = $(".q-item.current", box);
    if (curEl && this.queueJustOpened) {
      box.scrollTop = curEl.offsetTop - 60;
      this.queueJustOpened = false;
    }
  },
  openNP(view) {
    var _a2;
    const np = $("#np");
    if (!Player.current()) return;
    np.classList.remove("closing");
    np.hidden = false;
    this.setNPView(view || this.npView);
    this.queueJustOpened = true;
    this.renderQueue();
    if (window.Lyrics) {
      window.Lyrics.pending = false;
      window.Lyrics.onSong(Player.current());
    }
    if (!((_a2 = history.state) == null ? void 0 : _a2.np)) history.pushState({ np: true }, "", location.hash);
    if (!np.contains(document.activeElement)) this.npFrom = document.activeElement;
    this.block();
    np.focus({ preventScroll: true });
  },
  // What lies under Now Playing or a sheet can't be reached with the keyboard or a screen reader while that is open.
  block() {
    const sheet = !!$(".sheet-wrap"), np = $("#np");
    $("#app").inert = sheet || !np.hidden && !np.classList.contains("closing");
    np.inert = sheet;
  },
  // Open a page from Now Playing (its links, Go to Album / Artist): it closes, and its own history step becomes the new
  // page, so Back returns to the page underneath instead of to a Now Playing that is no longer shown. Already on that
  // page: Now Playing just closes.
  go(hash) {
    var _a2;
    if ($("#np").hidden || !((_a2 = history.state) == null ? void 0 : _a2.np)) {
      location.hash = hash;
      return;
    }
    if (location.hash === hash) {
      this.closeNP();
      return;
    }
    history.replaceState(null, "", hash);
    onHash();
  },
  closeNP(fromPop) {
    var _a2;
    const np = $("#np");
    if (np.hidden) return;
    np.classList.add("closing");
    this.block();
    const from = this.npFrom;
    this.npFrom = null;
    if (from && from.isConnected && from !== document.body) from.focus({ preventScroll: true });
    else if (np.contains(document.activeElement)) document.activeElement.blur();
    setTimeout(() => {
      np.hidden = true;
      np.classList.remove("closing");
    }, 230);
    if (!fromPop && ((_a2 = history.state) == null ? void 0 : _a2.np)) history.back();
  },
  setNPView(v) {
    var _a2;
    this.npAsked = v;
    if (v === "art" && matchMedia("(min-width: 1001px)").matches) v = this.npSide || "queue";
    if (v !== "art") this.npSide = v;
    this.npView = v;
    $("#np").classList.toggle("view-queue", v === "queue");
    $("#np").classList.toggle("view-lyrics", v === "lyrics");
    if (v === "lyrics") (_a2 = window.Lyrics) == null ? void 0 : _a2.onTime(Player.pos(), true);
    $$(".np-tab").forEach((t) => t.classList.toggle("active", t.dataset.view === v));
  },
  logout() {
    Player.els.forEach((el) => {
      el.pause();
      el.removeAttribute("src");
    });
    API.clear();
    store.del("player");
    store.del("catalog");
    location.hash = "#/home";
    location.reload();
  },
  async loadSidebarPlaylists() {
    var _a2;
    try {
      const r = await API.call("getPlaylists", {}, { cache: MIN });
      const list = ((_a2 = r.playlists) == null ? void 0 : _a2.playlist) || [];
      $("#side-playlists").innerHTML = list.slice(0, 30).map((p) => '<a href="#/playlist/'.concat(esc(p.id), '" title="').concat(esc(p.name), '">').concat(esc(p.name), "</a>")).join("");
    } catch {
    }
  }
};
const actions = {
  "play-row": async (el) => {
    const list = Lists.get(el.dataset.list);
    if (list) Player.playList(list, +el.dataset.i);
  },
  "play-album": async (el) => {
    const { songs } = await albumSongs(el.dataset.id);
    Player.playList(songs, 0, { shuffle: false });
  },
  "shuffle-album": async (el) => {
    const { songs } = await albumSongs(el.dataset.id);
    Player.playList(songs, 0, { shuffle: true });
  },
  "play-artist": async (el) => {
    toast("Playing this artist, shuffled\u2026");
    Player.playList(await artistSongs(el.dataset.id), 0, { shuffle: true });
  },
  "play-playlist": async (el) => {
    Player.playList(await playlistSongs(el.dataset.id), 0, { shuffle: false });
  },
  "shuffle-playlist": async (el) => {
    Player.playList(await playlistSongs(el.dataset.id), 0, { shuffle: true });
  },
  // Endless: a "radio" of the whole library that keeps refilling, skips what this session already played, keeps
  // artists apart and leans towards songs not heard lately (see Radio kind "library" in discover.js).
  "mix-library": async () => {
    if (window.Radio) return window.Radio.start("library");
    Player.playList(await randomSongs(), 0, { shuffle: true });
  },
  "mix-favorites": async () => {
    var _a2;
    const r = await API.call("getStarred2");
    const songs = ((_a2 = r.starred2) == null ? void 0 : _a2.song) || [];
    if (songs.length) Player.playList(songs, 0, { shuffle: true });
    else Player.playList(await randomSongs(), 0, { shuffle: true });
  },
  "mix-new": async () => {
    const list = await albums("newest", 12);
    const all = (await Promise.all(list.map((a) => albumSongs(a.id).then((x) => x.songs).catch(() => [])))).flat();
    Player.playList(all, 0, { shuffle: true });
  },
  "mix-genre": async (el) => {
    Player.playList(await randomSongs({ genre: el.dataset.id }), 0, { shuffle: true });
  },
  "mix-decade": async (el) => {
    const f = +el.dataset.id;
    Player.playList(await randomSongs({ fromYear: f, toYear: f + 9 }), 0, { shuffle: true });
  },
  star: (el) => toggleStar(el.dataset.id),
  "star-album": (el) => toggleStar(el.dataset.id, "album"),
  "star-current": () => {
    const s = Player.current();
    if (s) return toggleStar(s.id);
  },
  "menu-song": (el) => {
    const s = Songs.get(el.dataset.id);
    if (s) songMenu(el, s);
  },
  "menu-current": (el) => {
    const s = Player.current();
    if (s) songMenu(el, s);
  },
  "menu-album": (el) => Menu.open(el, [
    { key: "next", label: "Play Next", icon: "playNext", run: async () => {
      Player.playNext((await albumSongs(el.dataset.id)).songs);
      toast("Album plays next");
    } },
    { key: "queue", label: "Add to Queue", icon: "addQueue", run: async () => {
      Player.addToQueue((await albumSongs(el.dataset.id)).songs);
      toast("Album added to queue");
    } },
    { key: "radio", label: "Start Radio", icon: "radio", run: async () => window.Radio.start("album", (await albumSongs(el.dataset.id)).album) }
  ]),
  toggle: () => Player.toggle(),
  next: () => Player.next(),
  prev: () => Player.prev(),
  shuffle: () => Player.toggleShuffle(),
  repeat: () => Player.cycleRepeat(),
  "open-np": () => UI.openNP("art"),
  "open-queue": () => UI.openNP("queue"),
  "close-np": () => UI.closeNP(),
  // Phone: the arrow at the top left. Back through the pages opened in this visit; with none, up to the Library.
  // After a page was opened from Now Playing, Now Playing's own history step is still there (same address, nothing to
  // see): step over it, so one tap goes back.
  back: () => {
    var _a2;
    if (UI.trail.length <= 1) {
      location.hash = "#/library";
      return;
    }
    if (((_a2 = history.state) == null ? void 0 : _a2.np) && $("#np").hidden) history.go(-2);
    else history.back();
  },
  "np-view": (el) => UI.setNPView(el.dataset.view),
  jump: (el) => Player.jump(+el.dataset.i),
  "q-remove": (el) => Player.removeAt(+el.dataset.i),
  logout: () => UI.logout(),
  reload: () => UI.render(),
  "bio-more": (el) => {
    const b = el.previousElementSibling;
    b == null ? void 0 : b.classList.toggle("clamped");
    el.textContent = (b == null ? void 0 : b.classList.contains("clamped")) ? "Read more" : "Show less";
  }
};
document.addEventListener("click", (e) => {
  UI.pressed = e.target.closest('a[href^="#/"]');
  const a = e.target.closest('a[href^="#/album/"]');
  UI.coverFrom = a && !e.target.closest("[data-act]") ? $(".art img", a) || (a.matches(".art") ? $("img", a) : null) : null;
}, true);
document.addEventListener("click", (e) => {
  const mi = e.target.closest("[data-mi]");
  if (mi) {
    Menu.pick(mi.dataset.mi);
    return;
  }
  if (!e.target.closest("#menu")) Menu.close();
  if (e.target.closest("[data-stop]")) return;
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const fn = actions[el.dataset.act];
  if (!fn) return;
  e.preventDefault();
  e.stopPropagation();
  run(() => fn(el));
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Tab") UI.byKey = true;
}, true);
for (const ev of ["mousedown", "touchstart"]) document.addEventListener(ev, () => {
  UI.byKey = false;
}, { capture: true, passive: true });
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== "range";
  if (e.key === "Escape") {
    if (!$("#menu").hidden) Menu.close();
    else UI.closeNP();
    return;
  }
  if (e.key === "Enter" && e.target.matches(".p-now")) {
    UI.openNP("art");
    return;
  }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (!$("#menu").hidden && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    Menu.step(e.key === "ArrowDown" ? 1 : -1);
    return;
  }
  if (e.key === " " && UI.byKey && e.target.closest('button, [role="button"]')) {
    if (e.target.matches(".p-now")) {
      e.preventDefault();
      UI.openNP("art");
    }
    return;
  }
  if (e.key === " " && !e.target.closest("#menu, .sheet-wrap")) {
    e.preventDefault();
    if (!e.repeat) Player.toggle();
  } else if (e.key === "ArrowRight" && e.shiftKey) Player.next();
  else if (e.key === "ArrowLeft" && e.shiftKey) Player.prev();
  else if (e.key === "/") {
    e.preventDefault();
    const i = $("#side-search input");
    if (i && i.offsetParent) i.focus();
    else location.hash = "#/search";
  }
});
function wireRanges() {
  $$(".scrubber").forEach((r) => {
    const preview = () => {
      const f = r.value / 1e3, d = Player.dur();
      r.style.setProperty("--p", f * 100 + "%");
      $$(".p-cur").forEach((x) => {
        x.textContent = fmtTime(f * d);
      });
    };
    r.addEventListener("input", () => {
      UI.scrubbing = true;
      preview();
    });
    const done = () => {
      if (!UI.scrubbing) return;
      UI.scrubbing = false;
      Player.seekFraction(r.value / 1e3);
    };
    r.addEventListener("change", done);
    const follow = (e) => {
      const t = e.touches[0], b = r.getBoundingClientRect();
      if (!t || !b.width) return;
      e.preventDefault();
      r.value = Math.round(Math.max(0, Math.min(1, (t.clientX - b.left) / b.width)) * 1e3);
      UI.scrubbing = true;
      preview();
    };
    r.addEventListener("touchstart", follow, { passive: false });
    r.addEventListener("touchmove", follow, { passive: false });
    ["pointerup", "pointercancel", "touchend", "touchcancel", "blur"].forEach((ev) => r.addEventListener(ev, () => setTimeout(done, 0)));
  });
  $$(".volume").forEach((v) => {
    v.addEventListener("input", () => {
      Player.setVolume(v.value / 100);
      UI.syncPlayer();
    });
    v.addEventListener("change", () => Player.persist());
  });
}
$("#side-search").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = e.target.q.value.trim();
  location.hash = "#/search" + (q ? "?q=" + encodeURIComponent(q) : "");
});
$("#side-search input").addEventListener("input", debounce((e) => {
  const q = e.target.value.trim();
  if (q.length < 2) return;
  const h = "#/search?q=" + encodeURIComponent(q);
  if (UI.route.name === "search" && location.hash !== h) {
    history.replaceState(history.state, "", h);
    UI.trail[UI.trail.length - 1] = h;
    onHash();
  } else location.hash = h;
}, 400));
function onHash() {
  if (!$("#np").hidden) {
    $("#np").hidden = true;
    UI.block();
  }
  const t = UI.trail, h = location.hash;
  UI.scrolls[t[t.length - 1]] = UI.place(h);
  const back = t.length > 1 && t[t.length - 2] === h;
  if (back) t.pop();
  else if (t[t.length - 1] !== h) t.push(h);
  UI.backTo = back ? UI.scrolls[h] || null : null;
  UI.navs = (UI.navs || 0) + 1;
  UI.render();
}
window.addEventListener("hashchange", onHash);
$("#np").addEventListener("click", (e) => {
  const a = e.target.closest('a[href^="#/"]');
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
  e.preventDefault();
  UI.go(a.getAttribute("href"));
});
(_b = (_a = matchMedia("(min-width: 1001px)")).addEventListener) == null ? void 0 : _b.call(_a, "change", () => {
  if (!$("#np").hidden) UI.setNPView(UI.npAsked || UI.npView);
});
window.addEventListener("popstate", (e) => {
  var _a2;
  if (!((_a2 = e.state) == null ? void 0 : _a2.np)) UI.closeNP(true);
});
window.addEventListener("resize", () => Menu.close());
$("#main").addEventListener("scroll", () => {
  Menu.close();
  const away = $("#main").scrollTop > 48, app = $(".app");
  if (app && app.classList.contains("back-away") !== away) app.classList.toggle("back-away", away);
}, { passive: true });
(() => {
  const np = $("#np");
  let y0 = null, dy = 0;
  np.addEventListener("touchstart", (e) => {
    if (e.target.closest("input, .np-queue, .np-lyrics")) {
      y0 = null;
      return;
    }
    y0 = e.touches[0].clientY;
    dy = 0;
  }, { passive: true });
  np.addEventListener("touchmove", (e) => {
    if (y0 == null) return;
    dy = Math.max(0, e.touches[0].clientY - y0);
    np.style.transform = "translateY(".concat(dy, "px)");
  }, { passive: true });
  np.addEventListener("touchend", () => {
    if (y0 == null) return;
    np.style.transform = "";
    if (dy > 120) UI.closeNP();
    y0 = null;
  });
})();
function showLogin(msg) {
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#login-error").textContent = msg || "";
  const f = $("#login-form");
  if (API.base) f.server.value = API.base;
  f.user.focus();
}
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const btn = $('button[type="submit"]', f);
  btn.disabled = true;
  btn.textContent = "Signing in\u2026";
  $("#login-error").textContent = "";
  try {
    await API.login(f.server.value, f.user.value, f.pass.value);
    f.pass.value = "";
    if (API.other) {
      location.reload();
      return;
    }
    const again = !!SignIn.at;
    SignIn.at = 0;
    SignIn.asked = false;
    start();
    if (again) {
      Player.netBack();
      if ($("#main > .empty")) UI.render();
    }
  } catch (err) {
    $("#login-error").textContent = err.code === 40 ? "Wrong username or password." : err.message;
  } finally {
    btn.disabled = false;
    btn.textContent = "Sign in";
  }
});
function start() {
  var _a2, _b2;
  $("#login").hidden = true;
  $("#app").hidden = false;
  paintIcons();
  $$(".np-close").forEach((b) => {
    b.innerHTML = icon("down");
  });
  $$(".back-btn").forEach((b) => {
    b.innerHTML = icon("back");
  });
  $$(".np-more").forEach((b) => {
    b.innerHTML = icon("more");
  });
  $$('[data-act="prev"]').forEach((b) => {
    b.innerHTML = icon("prev");
  });
  $$('[data-act="next"]').forEach((b) => {
    b.innerHTML = icon("next");
  });
  $$('[data-act="open-queue"]').forEach((b) => {
    b.innerHTML = icon("queue");
  });
  if (!start.done) {
    Player.init();
    wireRanges();
    start.done = true;
  }
  UI.syncPlayer();
  UI.loadSidebarPlaylists();
  UI.render();
  (_b2 = (_a2 = window.Discover) == null ? void 0 : _a2.onStart) == null ? void 0 : _b2.call(_a2);
  if (window.Catalog) setTimeout(() => window.Catalog.ensure().catch(() => {
  }), 4e3);
  setTimeout(() => {
    store.sweep();
    Player.flushScrobbles();
  }, 3e3);
}
{
  const fix = () => {
    var _a2;
    const ios = navigator.standalone === true, up = innerHeight > innerWidth;
    const typing = /^(INPUT|TEXTAREA)$/.test(((_a2 = document.activeElement) == null ? void 0 : _a2.tagName) || "");
    const gap = ios && up && !typing ? Math.max(0, Math.min(200, screen.height - innerHeight)) : 0;
    document.documentElement.style.setProperty("--ios-gap", gap + "px");
  };
  fix();
  for (const e of ["resize", "orientationchange", "pageshow", "focusout"]) addEventListener(e, () => setTimeout(fix, 100));
}
(async function boot() {
  if (document.readyState === "loading") await new Promise((r) => document.addEventListener("DOMContentLoaded", r, { once: true }));
  if (!API.load()) {
    showLogin();
    return;
  }
  const ping = API.call("ping");
  await Promise.race([ping.catch(() => {
  }), new Promise((r) => setTimeout(r, 1200))]);
  start();
  if (SignIn.asked) SignIn.ask();
})();
