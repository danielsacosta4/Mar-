/* Maré — 1.12: your listening history on this device. The file comes from the program on your own Maré server (build/mare-story.py), which
   keeps it once for every device. This file opens it, keeps it up to date and answers questions about it (when was this album first
   played?); what is seen of it is in past.js. Loaded after names.js. */
'use strict';

/* ================= Names: which release of the history is which album of the library ================= */

const Titles = {
  // A trailing bracket or " - …" that only says which edition it is ("(2011 Remaster)", " - Edição Especial"): the same album.
  EDITION: /remaster|deluxe|expanded|anivers[aá]ri[oa]|anniversary|reissue|\bbonus\b|\bhi-?res\b|\b24[- ]?bit|\bmono\b|\bstereo\b|\bedition\b|edi[cç][aã]o|edici[oó]n/i,
  // These make it another recording, whatever else is in the bracket.
  OTHER: /\blive\b|unplugged|acoustic|ac[uú]stico|\bdemos?\b|re-?recorded|regravad[oa]|\bsession|\bsesi[oó]n|\bremix|\binstrumental|ao vivo|en vivo|en directo|versão|versión|['’]s version/i,

  // Capitals, accents and signs don't count; everything that is written does. The text itself when nothing is left ("÷").
  flat(s) {
    const t = String(s || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/&/g, ' and ').replace(/[^\p{L}\p{N}]+/gu, ' ').trim().replace(/^the /, '');
    return t || String(s || '').trim().toLowerCase();
  },
  // [what stands before it, the trailing bracket or " - …"], or null.
  ending(s) {
    const m = /^(.*\S)\s*[([]([^()[\]]*)[)\]]\s*$/.exec(s || '') || /^(.*\S)\s+[-–]\s+(\S.*)$/.exec(s || '');
    return m && [m[1], m[2]];
  },
  // An album's name without its edition, for comparing. norm() drops "(Live)" as well, so those are compared as they are written.
  album(name) {
    const e = this.ending(name), s = e && this.EDITION.test(e[1]) && !this.OTHER.test(e[1]) ? e[0] : name;
    const asides = (String(s || '').match(/[([][^)\]]*[)\]]|\s[-–]\s.*$/g) || []).join(' ');
    return this.OTHER.test(asides) ? this.flat(s) : norm(s) || this.flat(s);
  },
  song: (title) => norm(title) || Titles.flat(title),
  // Everybody in a credit, the first one first.
  people(s) { const all = eachArtist(s); return all.length ? all : [this.flat(s)]; },
};

/* ================= The file and what this device adds to it ================= */

const Story = {
  BOX: 'mare-story',            // Cache Storage: the file, as it came
  LOOK: 6 * HOUR,               // how old the last look at the server may be
  FIRST: 30000, THEN: 120000,   // looking after ListenBrainz's copy: the first time, and from then on

  // { user, rev, at, partial, count, oldest, newest, artists, albums, songs: [[artist no., title, album no. or -1, seconds]],
  //   at_: seconds of every play, oldest first, song_: its song no. } and what open() and settle() work out from them.
  file: null,
  status: { service: null, state: 'off', done: 0, count: 0, oldest: 0, newest: 0, at: 0, partial: false, need: '', note: '', user: '', enabled: null, owner: null, admin: false, step: '' },
  turn: 0,                      // goes up when the copy is thrown away: what was still on its way then isn't wanted any more

  ready() { return !!this.file; },
  key: () => `/story-file/${encodeURIComponent(API.user)}`,
  told() { window.dispatchEvent(new Event('story')); },
  set(what) { Object.assign(this.status, what); this.told(); },
  // ListenBrainz was disconnected here, so this device keeps no copy, although the server still has the history.
  gone() { return !!store.get('story')?.gone && !LB.connected(); },

  // Opens the copy on this device. true when there is one.
  load() {
    if (this.file) return Promise.resolve(true);
    if (!this.loading) this.loading = this.open().catch(() => false).finally(() => { this.loading = null; });
    return this.loading;
  },
  async open() {
    const r = store.get('story'), turn = this.turn;
    if (!r || !r.rev || this.gone()) return false;
    if (r.nav !== API.user || API.base) { this.drop(); return false; }
    const res = window.caches && await (await caches.open(this.BOX)).match(this.key());
    if (!res) { store.set('story', { ...r, rev: '' }); return false; }     // the browser made room: it is fetched again
    const F = await this.prepare(JSON.parse(await res.text()));
    return this.use(F, turn);
  },

  // Long work in short pieces: `if (p = rest()) await p` gives the page its turn back after 8 ms. (Nobody is looking at a hidden page,
  // and there a pause can take a second.)
  pauses() {
    let t = performance.now();
    return () => document.hidden || performance.now() - t < 8 ? null : new Promise((r) => setTimeout(() => { t = performance.now(); r(); }));
  },
  // The plays as they came, and the ways to find them: by title, by artist.
  async prepare(d) {
    const rest = this.pauses(), { artists, albums, songs } = d, n = d.l.length / 2;
    const F = { user: d.user, rev: d.rev, at: d.at, partial: d.partial, count: d.count, oldest: d.oldest, newest: d.newest, artists, albums, songs,
      credits: [], byPerson: new Map(), byTitle: new Map(), songsOf: artists.map(() => []), rec: [], recs: new Map(), last: [] };
    let p;
    for (let i = 0; i < artists.length; i++) { if (!(i & 31) && (p = rest())) await p; this.meetArtist(F, i); }
    for (let i = 0; i < songs.length; i++) { if (!(i & 31) && (p = rest())) await p; this.meetSong(F, i); }
    // The same song again sooner than half its length is one play that was told twice (by two programs, or by one that stammered).
    const at = new Float64Array(n), song = new Uint32Array(n);
    let t = d.oldest, k = 0;
    for (let i = 0; i < n; i++) {
      if (!(i & 2047) && (p = rest())) await p;
      t += d.l[2 * i];
      const s = d.l[2 * i + 1];
      if (this.twice(F, s, t)) continue;
      F.last[F.rec[s]] = t; at[k] = t; song[k++] = s;
    }
    F.base = k;                                                            // the plays of the file itself; newer ones are put behind them
    if (p = rest()) await p;
    this.settle(F, at.subarray(0, k), song.subarray(0, k));
    return F;
  },
  twice(F, s, t, last = F.last[F.rec[s]]) { return last !== undefined && t - last < (F.songs[s][3] / 2 || 30); },
  meetArtist(F, i) {
    const name = F.artists[i], c = { whole: Titles.flat(name), all: Titles.people(name) };
    F.credits[i] = c;
    for (const k of new Set([c.whole, ...c.all])) { const l = F.byPerson.get(k); if (l) l.push(i); else F.byPerson.set(k, [i]); }
  },
  meetSong(F, i) {
    const [artist, title] = F.songs[i], k = Titles.song(title), l = F.byTitle.get(k), r = artist + '\u0001' + title;
    if (l) l.push(i); else F.byTitle.set(k, [i]);
    F.songsOf[artist].push(i);
    if (!F.recs.has(r)) F.recs.set(r, F.recs.size);
    F.rec[i] = F.recs.get(r);                                              // the same song from two releases is one recording
  },
  // What depends on the plays themselves: where those of each song are, the months, the recorded stretches, each artist's first one.
  settle(F, at, song) {
    const n = at.length, start = new Uint32Array(F.songs.length + 1), pos = new Uint32Array(n), first = new Int32Array(F.artists.length).fill(-1);
    for (let i = 0; i < n; i++) { start[song[i] + 1]++; const a = F.songs[song[i]][0]; if (first[a] < 0) first[a] = i; }
    for (let s = 0; s < F.songs.length; s++) start[s + 1] += start[s];
    const next = start.slice();
    for (let i = 0; i < n; i++) pos[next[song[i]]++] = i;
    // month_[i] = how many months after the first one; edge[m] = the first play of month m. In this device's time zone.
    const d = new Date((at[0] || 0) * 1000), m0 = d.getFullYear() * 12 + d.getMonth(), month = new Int16Array(n), edge = [0];
    for (let m = 0; edge[m] < n; m++) {
      edge.push(this.before(at, new Date(Math.floor((m0 + m + 1) / 12), (m0 + m + 1) % 12, 1) / 1000));
      month.fill(m, edge[m], edge[m + 1]);
    }
    // 60 days without any play: nothing was recorded then. A handful of plays (one wrong clock is enough) isn't a record of anything.
    const stretches = [];
    for (let i = 0, from = 0; i < n; i++) {
      if (i + 1 < n && at[i + 1] - at[i] < 60 * 86400) continue;
      if (i + 1 - from >= 50) stretches.push({ from: at[from], to: at[i] });
      from = i + 1;
    }
    Object.assign(F, { at_: at, song_: song, start, pos, first, m0, month_: month, edge, stretches, monthSet: null });
  },
  // How many plays there were before a moment.
  before(at, t) { let lo = 0, hi = at.length; while (lo < hi) { const mid = (lo + hi) >> 1; if (at[mid] < t) lo = mid + 1; else hi = mid; } return lo; },

  use(F, turn) {
    if (this.turn !== turn) return false;                                  // signed out, stopped or disconnected meanwhile
    this.file = F;
    this.join();
    // The year summaries of before were counted from ListenBrainz's pages. (Beside a copy with plays missing they are still needed.)
    if (!F.partial) try { Object.keys(localStorage).filter((k) => k.startsWith('mare.hist.')).forEach((k) => localStorage.removeItem(k)); } catch { /* not available */ }
    this.library();
    this.told();
    return true;
  },
  // Throws the copy away; gone = and keep it that way until ListenBrainz is connected here again.
  drop(gone) {
    this.turn++;
    const had = this.file;
    this.file = null; this.news = null; this.hits = null;
    store.del('story.new');
    if (gone) store.set('story', { gone: true }); else store.del('story');
    if (window.caches) caches.delete(this.BOX).catch(() => {});
    if (had) this.told();
  },

  /* ---------- plays newer than the file ---------- */
  // What this device just sent, and what ListenBrainz was asked for since: [{ at, artist, title, album, sec }].
  news: null,
  recent() { return this.news || (this.news = store.get('story.new') || []); },
  heard(song, at) {
    if (!song || !(this.file || store.get('story')?.rev)) return;
    this.recent().push({ at, artist: song.artist || '', title: song.title || '', album: song.album || '', sec: song.duration || 0 });
    this.join();
    store.set('story.new', this.news.slice(-200));
    if (this.file) this.told();
  },
  join() {
    const F = this.file;
    if (!F) return;
    this.news = this.recent().filter((p) => p.at > F.newest).sort((a, b) => a.at - b.at);
    const last = new Map(), at = [], song = [];
    for (const p of this.news) {
      const s = this.songNo(F, p);
      if (this.twice(F, s, p.at, last.get(F.rec[s]) || F.last[F.rec[s]])) continue;
      last.set(F.rec[s], p.at); at.push(p.at); song.push(s);
    }
    if (!at.length && F.at_.length === F.base) return;
    const both = (Kind, had, more) => { const all = new Kind(F.base + more.length); all.set(had.subarray(0, F.base)); all.set(more, F.base); return all; };
    this.settle(F, both(Float64Array, F.at_, at), both(Uint32Array, F.song_, song));
  },
  // The number of a song in the file; one that isn't there yet gets the next.
  songNo(F, p) {
    const no = (F.byTitle.get(Titles.song(p.title)) || []).find((i) => { const [a, t, b] = F.songs[i]; return t === p.title && F.artists[a] === p.artist && (b < 0 ? '' : F.albums[b]) === p.album; });
    if (no !== undefined) return no;
    let a = F.artists.indexOf(p.artist), b = p.album ? F.albums.indexOf(p.album) : -1;
    if (a < 0) { a = F.artists.push(p.artist) - 1; F.songsOf.push([]); this.meetArtist(F, a); }
    if (p.album && b < 0) b = F.albums.push(p.album) - 1;
    const i = F.songs.push([a, p.title, b, p.sec]) - 1;
    this.meetSong(F, i);
    return i;
  },
  // Asks ListenBrainz for what came after the file (other devices, the last hours): one page, at most once a minute.
  async fresh() {
    const F = this.file;
    if (Offline.offline || Date.now() - (this.asked || 0) < MIN) return;
    this.asked = Date.now();
    const list = await LB.get(`user/${encodeURIComponent(F.user)}/listens`, { min_ts: F.newest, count: 1000 }).then((r) => r?.payload?.listens || []).catch(() => []);
    if (this.file !== F || !list.length) return;
    const got = list.map((l) => {
      const m = l.track_metadata || {}, i = m.additional_info || {};
      return { at: l.listened_at, artist: m.artist_name || '', title: m.track_name || '', album: m.release_name || '', sec: Math.round((i.duration_ms || 0) / 1000) || i.duration || 0 };
    });
    // Its word goes before this device's own note of the same play (same second); a note it doesn't know yet stays.
    const known = new Set(got.map((p) => p.at)), n = F.at_.length;
    this.news = this.recent().filter((p) => ![-1, 0, 1].some((d) => known.has(p.at + d))).concat(got);
    this.join();
    store.set('story.new', this.news.slice(-200));
    if (F.at_.length !== n) this.told();
  },

  /* ---------- the library's albums ---------- */
  // Built once for each catalog, in short pieces; until it is there (or a new one is), the one before answers.
  hits: null,                   // { of, ids, exact: name -> [album], bare: name without its edition -> [album], known: release -> id | null, artists, scan }
  library() {
    const d = Catalog.load();
    if (d && this.hits?.of !== d && !this.sorting) this.sorting = this.sort(d).finally(() => { this.sorting = null; });
    return d ? this.hits : null;
  },
  async sort(d) {
    const rest = this.pauses(), turn = this.turn, L = { of: d, ids: new Set(), exact: new Map(), bare: new Map(), known: new Map(), artists: new Set(), scan: '' };
    const months = {};
    let p, n = 0;
    for (const id of Object.keys(d.albums)) {
      const a = d.albums[id];
      if (!(n++ & 31) && (p = rest())) await p;
      this.shelve(L, id, a[0], a[1]);
      if (a[15]) months[a[15]] = (months[a[15]] || 0) + 1;
    }
    // Navidrome's first scan isn't the day an album was bought: the same rule as Growth's in collection.js.
    const by = Object.keys(months).sort(), all = by.reduce((t, m) => t + months[m], 0);
    if (by.length && months[by[0]] >= all * 0.4 && months[by[0]] >= 3 * Math.max(1, ...by.slice(1).map((m) => months[m]))) L.scan = by[0];
    if (this.turn !== turn) return;
    this.hits = L;
    this.told();
    Match.artists().then((m) => { this.people = m; this.told(); }).catch(() => {});   // for links, and to know who is one artist
  },
  shelve(L, id, name, artist, version) {
    const x = { id, who: Titles.people(artist), any: /^v(arious|[aá]rios)\b/i.test(artist) };
    const put = (map, k) => { const l = map.get(k); if (!l) map.set(k, [x]); else if (!l.some((y) => y.id === id)) l.push(x); };
    L.ids.add(id); L.artists.add(Titles.flat(artist)); L.known.clear();
    put(L.exact, Titles.flat(name)); put(L.bare, Titles.album(name));
    // Navidrome shows "Rumours (Japan 1994)" but tells ListenBrainz "Rumours": the version is a tag of its own.
    if (version && name.endsWith(` (${version})`)) put(L.bare, Titles.album(name.slice(0, -version.length - 3)));
  },
  isArtist(k) { return !!(this.hits?.artists.has(k) || this.people?.has(k)); },

  // The one answer to "which album of the library is this release?", for every page. null = none, or two that it could be.
  releaseOf(name, artist) {
    const L = this.library();
    if (!L || !name) return null;
    const k = name + '\u0001' + artist, had = L.known.get(k);
    if (had !== undefined) return had;
    // Everybody the album is by has to be in the credit, or everybody in the credit but its guests has to be on the album:
    // "Duets" by A & C isn't the "Duets" by A & B.
    const who = Titles.people(artist), main = Titles.people(String(artist).split(/\s\(?(?:featuring|feat|ft|with)\b/i)[0]);
    const fits = (x) => x.any || x.who.every((p) => who.includes(p)) || main.every((p) => x.who.includes(p));
    let hit = (L.exact.get(Titles.flat(name)) || []).filter(fits);
    if (!hit.length) hit = (L.bare.get(Titles.album(name)) || []).filter(fits);
    const id = hit.length === 1 ? hit[0].id : null;
    L.known.set(k, id);
    return id;
  },
  // [["artist·release", plays], …] added up to albums, most plays first: { key, name, artist, n, id }.
  albumsOf(entries) {
    const out = new Map(), { albums } = Catalog.load() || {};
    for (const x of addUpAlbums(entries)) {
      const ids = x.of.map(([k]) => { const { artist, name } = splitKey(k); return this.releaseOf(name, artist); });
      const main = ids.find((id) => id) || null;                           // a guest's own songs go with the album they stand beside
      x.of.forEach(([k, n], i) => {
        const id = ids[i] || main, key = id || x.of[0][0], had = out.get(key);
        if (had) { had.n += n; return; }
        const { artist, name } = splitKey(key === id ? '' : key);
        out.set(key, { key, name: id ? albums[id]?.[0] || splitKey(k).name : name, artist: id ? albums[id]?.[1] || '' : artist, n, id });
      });
    }
    return [...out.values()].sort((a, b) => b.n - a.n);
  },

  /* ================= The questions ================= */

  stretchOf(t) { return this.file?.stretches.find((s) => s.from <= t && t <= s.to) || null; },
  // A joint credit is everybody's in it, unless the library has an artist of that name ("Simon & Garfunkel").
  credit(i) { const c = this.file.credits[i]; return c.all.length > 1 && this.isArtist(c.whole) ? [c.whole] : c.all; },
  playsOf(s) { const F = this.file; return F.pos.subarray(F.start[s], F.start[s + 1]); },

  // The facts about a set of plays (their places in the file, in order). half = half an album; last = when Navidrome last saw it;
  // rest = plays of the same songs from elsewhere; more = Navidrome counts more than there are here.
  facts(own, { half, last = 0, rest = [], more = false }) {
    const F = this.file, now = Date.now() / 1000, at = (i) => F.at_[own[i]], n = own.length, month = (m) => ({ y: Math.floor((F.m0 + m) / 12), m: (F.m0 + m) % 12 + 1 });
    const months = new Map(), years = new Map();
    for (const i of own) months.set(F.month_[i], (months.get(F.month_[i]) || 0) + 1);
    for (const [m, k] of months) { const { y } = month(m); years.set(y, (years.get(y) || 0) + k); }
    const [top, second] = [...months].sort((a, b) => b[1] - a[1]);
    const when = Math.max(last, at(n - 1)), d = new Date(when * 1000);
    const out = {
      total: n, first: { at: at(0), sure: false }, last: when, back: 0, years: null, only: null,
      most: second && top[1] - second[1] >= Math.max(3, half) ? { ...month(top[0]), n: top[1] } : null,
    };
    // Said only when nothing can be missing.
    if (!F.partial && !more && !second && d.getFullYear() * 12 + d.getMonth() === F.m0 + top[0]) out.only = n === 1 ? { kind: 'one', at: at(0) } : { kind: 'month', ...month(top[0]), n };
    // Away for two years or more, and back within the last 60 days.
    const i = own.findIndex((x) => F.at_[x] >= now - 60 * 86400);
    if (i > 0) {
      const a = at(i - 1), b = at(i), from = new Date(a * 1000), to = new Date(b * 1000), s = this.stretchOf(a);
      const whole = to.getFullYear() - from.getFullYear() - (new Date(from).setFullYear(to.getFullYear()) > to ? 1 : 0);
      if (whole >= 2 && s && s.to >= b && !rest.some((x) => F.at_[x] > a && F.at_[x] < b)) out.back = whole;
    }
    if (years.size >= 3 && F.stretches.length) {
      const year = (t) => new Date(t * 1000).getFullYear(), from = year(F.stretches[0].from);
      const recorded = (y) => F.stretches.some((s) => year(s.from) <= y && y <= year(s.to));
      out.years = { from, n: Array.from({ length: new Date().getFullYear() - from + 1 }, (_, k) => years.get(from + k) || (recorded(from + k) ? 0 : null)) };
    }
    return out;
  },
  NEVER: { total: 0, first: null, most: null, last: 0, back: 0, years: null, only: { kind: 'never' } },

  // a, songs: the album as Navidrome sent it.
  album(a, songs) {
    const F = this.file, L = F && this.library();
    if (!L || !songs || !songs.length) return null;
    // An album added today isn't in the catalog yet; and only here is its version known.
    if (!L.ids.has(a.id) || a.version && !L.seen?.has(a.id)) { this.shelve(L, a.id, a.name, a.artist, a.version); (L.seen = L.seen || new Set()).add(a.id); }
    if (this.releaseOf(a.name, a.artist) !== a.id) return null;            // two of that name: nobody can say whose plays they are
    const exact = new Map(), near = new Map();                             // title -> the album's songs
    const put = (map, k, s) => { const l = map.get(k); if (l) l.push(s); else map.set(k, [s]); };
    for (const s of songs) {
      const x = { s, who: Titles.people(s.artist), n: 0 }, e = Titles.ending(s.title);
      put(exact, Titles.song(s.title), x);
      if (e) put(near, Titles.song(e[0]), x);                              // Navidrome shows a subtitle in brackets, and doesn't tell ListenBrainz
    }
    // Every song of the file that is one of these, from any release.
    const found = [];
    for (const k of new Set([...exact.keys(), ...near.keys()])) for (const no of F.byTitle.get(k) || []) {
      const [artist, title, album, sec] = F.songs[no], who = F.credits[artist].all, by = (x) => x.who.some((p) => who.includes(p));
      let list = (exact.get(k) || []).filter(by);
      if (!list.length) list = (near.get(k) || []).filter(by);
      if (!list.length) continue;
      // "Dreams" and "Dreams (Demo)" look alike to norm(): the one written the same, else the same kind of recording, else the same length.
      const like = (x) => (x.s.title === title) * 4 + (version(x.s.title) === version(title)) * 2 - (sec ? Math.min(1, Math.abs((x.s.duration || 0) - sec) / 60) : 0);
      const x = list.reduce((p, q) => like(q) > like(p) ? q : p);
      found.push({ no, x, id: album < 0 ? '' : this.releaseOf(F.albums[album], F.artists[artist]) });
    }
    const own = [], rest = [], elsewhere = new Set(found.filter((f) => f.id && f.id !== a.id).map((f) => f.x));
    for (const f of found) {
      // A play that doesn't say from which release counts when the song isn't known from another album here.
      const mine = f.id === a.id || f.id === '' && !elsewhere.has(f.x) && !/^various\b/i.test(a.artist);
      const plays = this.playsOf(f.no);
      if (mine) f.x.n += plays.length;
      for (const i of plays) (mine ? own : rest).push(i);
    }
    own.sort((p, q) => p - q);
    // Navidrome's own count and date of each song. Both start at different times and miss different plays, so the larger one is true.
    const plays = new Map(), seen = (x) => (Date.parse(x.played || '') || 0) / 1000;
    let total = 0, more = false, last = seen(a), early = last || Infinity;
    for (const l of exact.values()) for (const { s, n } of l) {
      const nd = s.playCount || 0, t = seen(s);
      plays.set(s.id, Math.max(n, nd)); total += Math.max(n, nd);
      if (nd > n) more = true;
      if (t) { last = Math.max(last, t); early = Math.min(early, t); }
    }
    if (!own.length) return total || last || rest.length || F.partial ? null : { ...this.NEVER, plays };
    const out = { ...this.facts(own, { half: songs.length / 2, last, rest, more }), plays, total };
    const { at } = out.first, s = this.stretchOf(at);
    out.first.sure = !!s && !F.partial && !more && Math.floor(early) >= at && !rest.some((i) => F.at_[i] < at) && this.newSince(a, s.from, at);
    return out;
  },
  // Was this album new after the recording began? Then its first play can't be missing. It came out later, or it came into the library
  // later: not in Navidrome's first scan, and not after the play either (a file that was replaced says nothing).
  newSince(a, from, at) {
    const out = [a.originalReleaseDate, a.releaseDate, { year: a.year }].filter((d) => d && d.year).sort((p, q) => p.year - q.year || (q.month || 0) - (p.month || 0))[0];
    if (out && new Date(out.year, (out.month || 1) - 1, out.day || 1) / 1000 > from) return true;
    const added = (Date.parse(a.created || '') || 0) / 1000;
    return added > from && added < at + 86400 && String(a.created).slice(0, 7) !== this.hits.scan;
  },

  // a, albums: the artist and their albums as Navidrome sent them.
  artist(a, albums = []) {
    const F = this.file;
    if (!F || !this.library()) return null;
    const me = Titles.flat(a.name), hit = new Uint8Array(F.at_.length), by = new Map();
    let n = 0;
    for (const i of F.byPerson.get(me) || []) {
      if (F.credits[i].whole !== me && !this.credit(i).includes(me)) continue;
      for (const s of F.songsOf[i]) {
        const plays = this.playsOf(s), b = F.songs[s][2], id = b < 0 ? null : this.releaseOf(F.albums[b], F.artists[i]);
        for (const p of plays) hit[p] = 1;
        n += plays.length;
        if (id) by.set(id, (by.get(id) || 0) + plays.length);
      }
    }
    const last = Math.max(0, ...albums.map((x) => (Date.parse(x.played || '') || 0) / 1000)), nd = albums.reduce((t, x) => t + (x.playCount || 0), 0);
    if (!n) return nd || last || F.partial ? null : { ...this.NEVER, topAlbum: null };
    const own = new Uint32Array(n);
    for (let p = 0, k = 0; k < n; p++) if (hit[p]) own[k++] = p;
    const songs = albums.reduce((t, x) => t + (x.songCount || 0), 0) / (albums.length || 1) || 10;
    const out = this.facts(own, { half: songs / 2, last, more: nd > n }), s = this.stretchOf(out.first.at);
    out.first.sure = !!s && !F.partial && out.first.at >= s.from + 60 * 86400;
    const [top, second] = [...by].sort((p, q) => q[1] - p[1]);
    out.topAlbum = top && (!second || top[1] > second[1]) ? { id: top[0], name: Catalog.album(top[0])?.[0] || '', n: top[1] } : null;
    return out;
  },

  // m = 1 to 12.
  month(y, m) {
    const F = this.file;
    if (!F) return null;
    const now = new Date(), size = (o) => o >= 0 && o + 1 < F.edge.length ? F.edge[o + 1] - F.edge[o] : 0, o = y * 12 + m - 1 - F.m0;
    const lo = size(o) ? F.edge[o] : 0, hi = lo + size(o), albums = {}, songs = new Map();
    for (let i = lo; i < hi; i++) {
      const [artist, title, album] = F.songs[F.song_[i]], r = F.rec[F.song_[i]], x = songs.get(r);
      if (x) x.n++; else songs.set(r, { artist: F.artists[artist], title, n: 1 });
      if (album >= 0) { const k = F.artists[artist] + '\u0001' + F.albums[album]; albums[k] = (albums[k] || 0) + 1; }
    }
    const list = this.albumsOf(topOf(albums, 1e9));
    return {
      total: hi - lo,
      year: Array.from({ length: 12 }, (_, i) => y * 12 + i > now.getFullYear() * 12 + now.getMonth() ? null : size(y * 12 + i - F.m0)),
      albums: list, others: [...new Set(list.filter((x) => !x.id).map((x) => x.name))],
      songs: [...songs.values()].sort((p, q) => q.n - p.n).slice(0, 60),
      first: this.firstIn(lo, hi),
    };
  },
  // Artists of the library heard for the first time ever between two places in the file. When the recording had just begun nobody
  // can know that, nor with a copy that lacks the oldest plays.
  firstIn(lo, hi) {
    const F = this.file, out = new Map();
    if (F.partial) return [];
    const began = (k) => Math.min(...(F.byPerson.get(k) || []).filter((i) => F.credits[i].whole === k || this.credit(i).includes(k)).map((i) => F.first[i]).filter((i) => i >= 0));
    F.first.forEach((i, artist) => {
      if (i < lo || i >= hi) return;
      const at = F.at_[i], s = this.stretchOf(at), who = this.credit(artist);
      if (!s || at < s.from + 60 * 86400 || who.some((k) => began(k) < i)) return;
      for (const k of who) {
        if (!this.isArtist(k)) continue;
        const a = this.people?.get(k), album = F.songs[F.song_[i]][2];
        out.set(k, { artist: a?.name || F.artists[artist], at, album: album < 0 ? '' : F.albums[album], artistId: a?.id || null });
      }
    });
    return [...out.values()].sort((p, q) => p.at - q.at);
  },
  // 'y/m' of every month with plays that is whole (a copy that lacks the oldest plays begins in the middle of one).
  months() {
    const F = this.file;
    if (!F) return new Set();
    if (!F.monthSet) F.monthSet = new Set(F.edge.slice(0, -1).map((e, i) => F.edge[i + 1] > e && !(F.partial && !i) ? `${Math.floor((F.m0 + i) / 12)}/${(F.m0 + i) % 12 + 1}` : '').filter(Boolean));
    return F.monthSet;
  },
  get firstMonth() { return [...this.months()][0] || ''; },
  get lastMonth() { return [...this.months()].pop() || ''; },

  /* ---------- for the pages that read ListenBrainz's lists (timemachine.js, moments.js, recent.js) ---------- */
  // From here on the file knows everything. (Another ListenBrainz account connected on this device: then it isn't about these plays.)
  since() {
    const F = this.file, me = LB.cfg().user;
    return !F || me && me.toLowerCase() !== F.user.toLowerCase() ? Infinity : F.partial ? F.oldest : 0;
  },
  // Plays between two moments, the newest first, a thousand at a time and in ListenBrainz's own form.
  async each(from, to, onPage) {
    if (to > this.file.newest + 1) await this.fresh();
    const F = this.file, rest = this.pauses();
    if (!F) return;
    const lo = this.before(F.at_, from), { at_, song_ } = F;
    for (let hi = this.before(at_, to); hi > lo; hi -= 1000) {
      const page = [];
      for (let i = hi - 1; i >= Math.max(lo, hi - 1000); i--) {
        const [artist, title, album, sec] = F.songs[song_[i]];
        page.push({ listened_at: at_[i], track_metadata: { artist_name: F.artists[artist], track_name: title, ...(album < 0 ? {} : { release_name: F.albums[album] }), additional_info: sec ? { duration_ms: sec * 1000 } : {} } });
      }
      onPage(page);
      const p = rest();
      if (p) await p;
    }
  },

  /* ================= The program on the server ================= */

  // One question. Never through API.call: whatever comes back, the music, the sign-in and the offline notice have nothing to do with it.
  // Answers { code, json }; null = not now.
  async ask(what, send, timeout = 15000) {
    if (Offline.offline || !API.user) return null;
    const ac = typeof AbortController === 'function' ? new AbortController() : null, timer = ac && setTimeout(() => ac.abort(), timeout);
    const Authorization = `Subsonic u=${encodeURIComponent(API.user)}&t=${API.token}&s=${API.salt}`;
    try {
      const res = await fetch('/story/' + what, { method: send ? 'POST' : 'GET', headers: { Authorization, ...(send ? { 'Content-Type': 'application/json' } : {}) }, ...(send ? { body: JSON.stringify(send) } : {}), ...(ac ? { signal: ac.signal } : {}) });
      const text = await res.text();
      let json = null;
      try { json = JSON.parse(text); } catch { /* the app's own page, or a proxy's */ }
      if ([401, 429, 503].includes(res.status)) return null;
      return { code: res.status, json, text };
    } catch { return null; } finally { clearTimeout(timer); }
  },

  // Looks at the server when the last look is too old, when something was going on there, or when a page asks (force).
  sync(force) {
    const r = store.get('story'), busy = r?.wait || ['reading', 'waiting'].includes(this.status.state) || store.get('story.export');
    const at = Math.max(this.looked || 0, r?.rev && r.nav === API.user ? r.look || 0 : 0);
    if (!force && !busy && Date.now() - at < this.LOOK) return Promise.resolve();
    if (!this.looking) this.looking = this.look().catch(() => {}).finally(() => { this.looking = null; });
    return this.looking;
  },
  async look() {
    await this.load();
    if (API.base) { this.set({ service: false }); return; }                // opened from another place than its own server
    const r = await this.ask('state');
    if (r) await this.took(r);
  },
  async took({ code, json }) {
    this.looked = Date.now();
    if (code === 403 && json?.error) {
      this.set({ service: true, enabled: true, owner: false, admin: !!json.admin, state: 'off', user: '', need: '', note: '', step: '' });
      return this.drop();
    }
    if (code !== 200 || typeof json?.state !== 'string' || typeof json.rev !== 'string') { this.set({ service: false }); return; }
    const { state, done, count, oldest, newest, rev, at, partial, need, note, user } = json, turn = this.turn;
    let { enabled } = this.status;
    if (state !== 'off') enabled = true;
    else if (enabled === null) { const h = await this.ask('health'); if (h?.json) enabled = !!h.json.enabled; }
    this.set({ service: true, owner: true, admin: false, state, done, count, oldest, newest, at, partial, need, note, user, enabled });
    if (state === 'off') { store.del('story.export'); if (!this.gone()) this.drop(); return; }
    if (this.turn !== turn) return;
    const had = store.get('story') || {};
    if (!this.gone()) {
      const mine = had.nav === API.user && !had.gone;
      store.set('story', { ...(mine ? had : {}), nav: API.user, user, look: Date.now(), wait: state === 'reading' || state === 'waiting' });
      if (rev && rev !== (mine && had.rev)) await this.fetch(turn);
    }
    if (this.started && state === 'reading') { clearTimeout(this.again_); this.again_ = setTimeout(() => { if (!document.hidden) this.sync(true); }, 10000); }   // "Maré will tell you when it is ready"
    this.copying();
  },
  async fetch(turn) {
    const r = await this.ask('plays', null, 120000), d = r?.json;
    if (r?.code !== 200 || d?.v !== 1 || !d.rev || ![d.artists, d.albums, d.songs, d.l].every(Array.isArray)) return;
    const F = await this.prepare(d);
    if (!this.use(F, turn)) return;
    // Without Cache Storage (plain http) the file is there for this visit only.
    let kept = false;
    try { if (window.caches) { await (await caches.open(this.BOX)).put(this.key(), new Response(r.text, { headers: { 'Content-Type': 'application/json' } })); kept = true; } } catch { /* no room */ }
    if (this.turn === turn) store.set('story', { ...store.get('story'), rev: kept ? d.rev : '', at: d.at, user: d.user, got: Date.now() });
    else if (window.caches) caches.delete(this.BOX).catch(() => {});
  },

  /* ---------- on, off, again ---------- */
  // Says what the server's refusal means to the listener.
  async tell(what, send) {
    const r = await this.ask(what, send);
    if (r?.code === 200 && r.json?.state) return r;
    if (r) await this.took(r.code === 403 ? r : { code: 0 });
    throw new ApiError(!r ? 'Your Maré server isn\'t answering. Try again in a moment.' : r.code === 403 ? 'Another user of this server keeps their history here.'
      : r.code === 507 ? 'Your server can\'t save this: its disk is full.' : 'Your Maré server can\'t do this at the moment.', r?.code || 0);
  },
  async start(anew = false) {
    const { user } = LB.cfg();
    if (!user) throw new ApiError('Connect ListenBrainz first.');
    const r = await this.tell('start', { user });
    this.started = true;
    store.set('story.export', { anew });                                   // this device looks after the copy, if one is needed
    await this.took(r);
  },
  // "Try again": the copy that ListenBrainz made before was no use, so a new one.
  again() { return this.start(true); },
  async stop() {
    const r = await this.tell('stop', {});
    store.del('story.export');
    await this.took(r);
  },
  // ListenBrainz is disconnected on this device; everywhere = the server forgets the history too.
  async leave(everywhere) { if (everywhere) await this.stop(); store.del('story.export'); this.drop(true); },

  /* ---------- more than 10,000 plays: a copy made by ListenBrainz ---------- */
  // This device asks for it, looks now and then whether it is ready (while Maré is open), and hands its number to the server.
  // story.export = { anew, id, asked, next: not before, failed }.
  async copying() {
    const s = this.status, lb = LB.cfg(), x = store.get('story.export');
    clearTimeout(this.timer);
    if (!x || this.copy || s.owner !== true) return;
    if (s.need !== 'export') { if (s.state === 'ok') store.del('story.export'); return; }
    if (x.failed) { this.set({ state: s.rev ? 'ok' : 'failed', note: x.failed, step: '' }); return; }
    if (!lb.token || lb.user.toLowerCase() !== s.user.toLowerCase()) return;
    if (!document.hidden && !Offline.offline && !(x.next > Date.now())) {
      this.copy = this.copyStep(x, lb).catch(() => { x.next = Date.now() + this.THEN; }).finally(() => { this.copy = null; });
      const over = await this.copy;
      if (!store.get('story.export')) return;                              // stopped meanwhile
      if (over) { store.del('story.export'); this.set({ step: '' }); return; }
      store.set('story.export', x);
      if (x.failed) return this.copying();
    }
    this.timer = setTimeout(() => this.copying(), Math.max(1000, (x.next || 0) - Date.now()));
  },
  // One step. true = there is nothing more to do here.
  async copyStep(x, lb) {
    const ask = async (path, post) => {
      const res = await fetch(`${LB.base()}/1/export/${path}`, { method: post ? 'POST' : 'GET', headers: { Authorization: 'Token ' + lb.token } });
      if (res.status === 401) { x.failed = 'ListenBrainz didn\'t accept your token. Connect ListenBrainz again, then try again.'; return null; }
      if (res.status === 429 || res.status >= 500) throw new Error('later');
      return res.ok ? res.json() : { code: res.status };
    };
    const wait = (ms) => { x.next = Date.now() + ms; };
    this.set({ step: 'asking' });
    if (!x.id) {
      const list = await ask('list');
      if (!list) return false;
      const all = (e) => !e.start_time && !e.end_time, going = list.find((e) => e.status === 'waiting' || e.status === 'in_progress');
      // One that is ready will do when it is fresh and has everything, and when no copy was read before: that one lacked plays too.
      const done = !x.anew && !this.file && list.find((e) => e.status === 'completed' && all(e) && Date.now() - Date.parse(e.created) < DAY);
      if (going && !all(going)) { wait(this.THEN); return false; }         // of a few months, for somebody else: only one at a time
      const e = going || done || await ask('', true);
      if (!e) return false;
      if (!e.export_id) { wait(this.THEN); return false; }                 // "already requested": the list says which, next time
      Object.assign(x, { id: e.export_id, asked: Date.now() });
      if (e !== done) { wait(this.FIRST); return false; }
    }
    const e = await ask(String(x.id));
    if (!e) return false;
    if (e.status === 'failed' || e.code === 404) { x.failed = 'ListenBrainz couldn\'t prepare the copy of your history.'; return false; }
    if (e.status !== 'completed') { wait(this.THEN); return false; }
    this.set({ step: 'handing' });
    const r = await this.ask('start', { user: this.status.user, export: x.id, token: lb.token });
    if (!r?.json?.state) { wait(this.THEN); return false; }
    if (r.json.taken || r.json.need !== 'export') { this.started = true; store.del('story.export'); await this.took(r); return true; }
    wait(HOUR);                                                            // not now, it says: once an hour again
    return false;
  },
};
window.Story = Story;

/* ================= When ================= */
{
  const on = Discover.onStart;
  Discover.onStart = () => {
    on();
    setTimeout(() => Story.load(), 1500);
    setTimeout(() => Story.sync(), 3000);
  };
  document.addEventListener('visibilitychange', () => { if (!document.hidden && API.user) Story.sync().then(() => Story.copying()); });
  // Signing out takes the copy along.
  const clear = API.clear.bind(API);
  API.clear = () => { Story.drop(); store.del('story.export'); clear(); };
}
