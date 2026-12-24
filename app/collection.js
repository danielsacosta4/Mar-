/* Maré — Round 4: the collection (library quality index, labels, spec sheets, Collection page) and star ratings.
   Loaded after extras.js; uses and wraps its bindings the same way. */
'use strict';

Object.assign(STROKE, {
  star: '<path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.2 1.1 6-5.4-2.9-5.4 2.9 1.1-6L3.2 9.6l6.1-.8z"/>',
  bars: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
});
FILL.starFill = '<path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.2 1.1 6-5.4-2.9-5.4 2.9 1.1-6L3.2 9.6l6.1-.8z"/>';

const khz = (hz) => +(hz / 1000).toFixed(1);
const fmtSize = (bytes) => {
  if (!bytes) return '';
  const gb = bytes / 1e9;
  return gb >= 1 ? `${gb.toFixed(gb >= 100 ? 0 : 1)} GB` : `${Math.round(bytes / 1e6)} MB`;
};
const hasGain = (s) => !!s.replayGain && (s.replayGain.trackGain != null || s.replayGain.albumGain != null);
const isLossless = (s) => qualityOf(s)?.cls !== 'lossy';

/* ================= Catalog: a small summary of every album's files ================= */
// Navidrome only reports quality per song, so Maré reads the song list once (500 at a time), keeps a summary per
// album in localStorage and reads again only after Navidrome has rescanned the library (or after a week).

// 1.9.2: 'played' and 'playCount' too, for Forgotten Favourites (smart.js). Navidrome leaves playCount out when it is 0,
// so rated entries always get one (playsKnown): an entry without it comes from an older catalog, plays unknown.
const RATED_KEEP = ['id', 'title', 'artist', 'artistId', 'album', 'albumId', 'coverArt', 'duration', 'track', 'discNumber', 'year', 'genre',
  'suffix', 'bitRate', 'bitDepth', 'samplingRate', 'replayGain', 'starred', 'userRating', 'musicBrainzId', 'played', 'playCount'];
// Catalog songs can be a week old: a song Navidrome sent during this visit (Subsonic songs carry isDir) keeps its own
// plays, stars and rating instead of taking the catalog's older ones.
const fromCatalog = (list) => list.map((s) => { const live = Songs.get(s.id); return live && 'isDir' in live ? live : register([s])[0]; });
const playsKnown = (s) => ({ ...Object.fromEntries(RATED_KEEP.filter((k) => s[k] != null).map((k) => [k, s[k]])), playCount: s.playCount || 0 });

// 1.11 (v 3): which names on an album page lead somewhere. Keeping everybody's credits could take a million characters
// or more, so only the ids of people found on two albums or more are kept: a link to the album you came from is no use.
// onTwo() collects the keys met on two different albums, each with the name it was met under.
const onTwo = () => {
  const first = new Map(), many = new Map();
  return { many, add(key, album, name) {
    const a = first.get(key);
    if (a === undefined) first.set(key, album);
    else if (a !== album && !many.has(key)) many.set(key, name);
  } };
};
// names.js is loaded later and knows which names say nothing ("n/a") and which Navidrome's search can't find.
const emptyName = (n) => typeof Names === 'undefined' ? !n || /^(n\/?a|none|unknown)$/i.test(n) : !n || Names.plain(n);
const findable = (n) => typeof Names === 'undefined' || !!Names.words(n);
// Navidrome keeps "ECM" and "Ecm" as one label or genre, so they are one here too.
const nameKey = (n) => String(n || '').trim().toLowerCase();

const Catalog = {
  data: null,              // { v: 3, at, scan, songs, albums: { id: [see build] }, rated: [song], labels: [name], people: [id], genres: [name] }
  building: null,
  progress: null,          // { done, total } while reading
  late: [],                // ratings given while reading
  // v 2 (before 1.11) lacks only the names: it stays in use until the library has been read again.
  load() {
    if (!this.data) {
      const d = store.get('catalog');
      this.data = d && (d.v === 2 || d.v === 3) ? d : null;
    }
    return this.data;
  },
  save() { return store.set('catalog', this.data); },
  album(id) { return this.load()?.albums[id] || null; },

  // Read again when Navidrome's last scan changed, or once a week. Only a whole read replaces what load() gives: one that
  // fails half way (or a page that is closed) changes nothing, and the next start tries again.
  async ensure() {
    if (this.building) return this.building;
    const st = await API.call('getScanStatus').then((r) => r.scanStatus || {}).catch(() => null);
    const d = this.load();
    if (st?.scanning) return d;
    const stale = !d || d.v < 3 || (st && st.lastScan && st.lastScan !== d.scan) || Date.now() - d.at > 7 * 24 * HOUR;
    return stale ? this.build(st) : d;
  },

  /* ---------- names that lead somewhere: true only for two albums or more, nothing at all before v 3 is there ---------- */
  named() { return this.load()?.v === 3; },
  person(id) { return !!this.index()?.people.has(id); },
  genre(name) { return !!this.index()?.genres.has(nameKey(name)); },
  labelCount(name) { return this.index()?.labels.get(nameKey(name))?.length || 0; },
  yearCount(y) { return this.index()?.years.get(+y)?.length || 0; },
  byLabel(name) { return this.list(this.index()?.labels.get(nameKey(name))); },
  // The year each album shows. (Navidrome's own list by year goes by the file's date: a remaster of 1975 is under 2015.)
  byYear(from, to = from) {
    const ids = [];
    this.index()?.years.forEach((l, y) => { if (y >= +from && y <= +to) ids.push(...l); });
    return this.list(ids);
  },
  // Newest first, then by artist and name.
  list(ids = []) {
    const { albums } = this.data || {};
    return ids.map((id) => { const a = albums[id]; return { id, name: a[0], artist: a[1], coverArt: a[2], year: a[16] }; })
      .sort((x, y) => y.year - x.year || x.artist.localeCompare(y.artist) || x.name.localeCompare(y.name));
  },
  // Worked out once for each catalog: an album page asks about every name on it.
  index() {
    if (!this.named()) return null;
    const d = this.data;
    if (this.ix?.of !== d) {
      const years = new Map(), labels = new Map(), names = d.labels.map(nameKey);
      const put = (map, k, id) => { const l = map.get(k); if (!l) map.set(k, [id]); else if (l[l.length - 1] !== id) l.push(id); };
      for (const [id, a] of Object.entries(d.albums)) {
        if (a[16]) put(years, a[16], id);
        for (const n of a[17]) put(labels, names[n], id);
      }
      this.ix = { of: d, years, labels, people: new Set(d.people), genres: new Set(d.genres.map(nameKey)) };
    }
    return this.ix;
  },

  build(st) {
    if (this.building) return this.building;
    this.late = [];
    this.building = (async () => {
      const albums = {}, rated = [];
      const size = 500;
      let offset = 0, total = 0, albumOffset = 0, albumCount = size;
      const labels = new Map(), facts = new Map();                    // label name -> number; album id -> [year, label numbers, cover]
      const people = onTwo(), genres = onTwo(), owners = new Set();   // owners: ids of album artists
      const met = (p, id) => { if (p && p.id) people.add(p.id, id, p.name || ''); };
      const own = (p, id) => { if (p && p.id) { met(p, id); owners.add(p.id); } };
      const kind = (name, id) => { if (name) genres.add(nameKey(name), id, name); };
      const readAlbum = (al) => {
        const nums = [];
        for (const { name } of al.recordLabels || []) {
          const n = String(name || '').trim();
          if (!labels.has(n)) { if (emptyName(n)) continue; labels.set(n, labels.size); }
          if (!nums.includes(labels.get(n))) nums.push(labels.get(n));
        }
        facts.set(al.id, [+al.year || 0, nums, al.coverArt]);
        for (const p of al.artists || []) own(p, al.id);
        own({ id: al.artistId, name: al.artist }, al.id);
        for (const g of al.genres || []) kind(g.name, al.id);
        kind(al.genre, al.id);
      };
      this.progress = { done: 0, total: st?.count || 0 };
      UI.collectionTick?.();
      for (;;) {
        // Labels and the year shown are only told per album. The albums come along in the same answers, without a request
        // more: each has at least one song, so they are through first.
        const r = await API.call('search3', { query: '', songCount: size, songOffset: offset, albumCount, ...(albumCount ? { albumOffset } : {}), artistCount: 0 });
        const songs = r.searchResult3?.song || [], more = r.searchResult3?.album || [];
        if (albumCount) { more.forEach(readAlbum); albumOffset += more.length; if (more.length < size) albumCount = 0; }
        for (const s of songs) {
          if (!s.albumId) continue;
          // [name, artist, cover, fmt, dMin, dMax, rMin, rMax, kbps·sec, secs, bytes, songs, tagged, lossy, rating, added 'YYYY-MM', year shown, label numbers]
          const a = albums[s.albumId] || (albums[s.albumId] = [s.album || '', s.displayAlbumArtist || s.artist || '', s.coverArt || s.albumId, '', 99, 0, 1e9, 0, 0, 0, 0, 0, 0, 0, 0, '', 0, []]);
          const fmt = String(s.suffix || '').toUpperCase();
          if (fmt && !a[3].split('/').includes(fmt)) a[3] = a[3] ? a[3] + '/' + fmt : fmt;
          if (s.bitDepth) { a[4] = Math.min(a[4], s.bitDepth); a[5] = Math.max(a[5], s.bitDepth); }
          if (s.samplingRate) { a[6] = Math.min(a[6], s.samplingRate); a[7] = Math.max(a[7], s.samplingRate); }
          const sec = s.duration || 0;
          a[8] += (s.bitRate || 0) * sec; a[9] += sec;
          a[10] += s.size || 0; a[11]++;
          if (s.created) { const m = String(s.created).slice(0, 7); if (!a[15] || m < a[15]) a[15] = m; }
          if (hasGain(s)) a[12]++;
          if (!isLossless(s)) a[13]++;
          if (s.userRating) rated.push(playsKnown(s));
          if (s.year > a[16]) a[16] = s.year;                         // stays only when the album itself wasn't told
          for (const c of s.contributors || []) met(c.artist, s.albumId);
          for (const p of s.artists || []) met(p, s.albumId);
          for (const p of s.albumArtists || []) own(p, s.albumId);
          if (!s.artists) met({ id: s.artistId, name: s.artist }, s.albumId);
          for (const g of s.genres || []) kind(g.name, s.albumId);
          kind(s.genre, s.albumId);
        }
        total += songs.length;
        offset += songs.length;
        this.progress = { done: total, total: Math.max(total, st?.count || 0) };
        UI.collectionTick?.();
        if (songs.length < size) break;
      }
      for (const [id, a] of Object.entries(albums)) {
        if (a[4] === 99) a[4] = 0;
        if (a[6] === 1e9) a[6] = 0;
        const f = facts.get(id);
        if (f) { a[16] = f[0]; a[17] = f[1]; if (f[2]) a[2] = f[2]; }   // its own cover: the one its other cards already show
      }
      // Somebody the search can't find (坂本龍一) leads somewhere only when Navidrome lists albums of theirs.
      const ids = [...people.many].filter(([id, name]) => owners.has(id) || findable(name)).map(([id]) => id);
      this.data = { v: 3, at: Date.now(), scan: st?.lastScan || '', songs: total, albums, rated, labels: [...labels.keys()], people: ids, genres: [...genres.many.values()] };
      for (const [s, n] of this.late) this.rate(s, n);
      await sleep(0);   // working it out and writing it down are two short jobs instead of one long one
      this.save();
      return this.data;
    })().finally(() => { this.building = null; this.progress = null; this.paint(); UI.collectionTick?.(); });
    return this.building;
  },

  // What a card shows: "24/96" + "FLAC", or "320k" + "MP3".
  label(id) {
    const a = this.album(id);
    if (!a || !a[11]) return null;
    const lossy = a[13] === a[11];
    const fmt = a[3].split('/')[0] || '';
    if (lossy) return { res: a[9] ? `${Math.round(a[8] / a[9])}k` : '', fmt, cls: 'lossy' };
    const hires = a[5] > 16 || a[7] > 48000;
    const res = a[5] && a[7] ? `${a[5]}/${khz(a[7])}` : a[7] ? `${khz(a[7])} kHz` : '';
    return { res, fmt, cls: hires ? 'hires' : 'lossless' };
  },
  tags(id) {
    const l = this.label(id);
    return l ? `${l.res ? `<span class="qtag ${l.cls}">${esc(l.res)}</span>` : ''}${l.fmt ? `<span class="qtag">${esc(l.fmt)}</span>` : ''}` : '';
  },
  // Fill the labels under cards that were drawn before the catalog was ready.
  paint(root = document) {
    if (!this.load()) return;
    $$('.qtags[data-qa]:empty', root).forEach((el) => { el.innerHTML = this.tags(el.dataset.qa); });
  },

  // Buckets for the Collection page (by each album's best resolution).
  bucket(a) {
    if (a[13] === a[11]) return 'lossy';
    if (a[7] > 96000) return 'b192';
    if (a[7] > 48000) return 'b96';
    if (a[5] > 16) return 'b48';
    return 'cd';
  },

  setRating(song, n) {
    if (this.building) this.late.push([song, n]);   // the read may already be past this song
    if (!this.load()) return;
    this.rate(song, n);
    this.save();
  },
  rate(song, n) {
    const d = this.data;
    d.rated = d.rated.filter((x) => x.id !== song.id);
    // A song as Navidrome sent it (Subsonic songs carry isDir) tells its plays; one from an older catalog doesn't.
    if (n) d.rated.push({ ...('isDir' in song ? playsKnown(song) : Object.fromEntries(RATED_KEEP.filter((k) => song[k] != null).map((k) => [k, song[k]]))), userRating: n });
  },
};

/* ================= Album labels on cards ================= */

const qtagsHtml = (id) => `<div class="qtags" data-qa="${esc(id)}">${Catalog.load() ? Catalog.tags(id) : ''}</div>`;
// eslint-disable-next-line no-func-assign
albumCard = ((orig) => function (a) { return orig(a).replace(/<\/a>\s*$/, `${qtagsHtml(a.id)}</a>`); })(albumCard);
// eslint-disable-next-line no-func-assign
discCard = ((orig) => function (a) { return orig(a).replace(/<\/a>\s*$/, `${qtagsHtml(a.id)}</a>`); })(discCard);

/* ================= Spec sheet on album pages ================= */

function specSheet(songs) {
  if (!songs.length) return '';
  const rows = [];
  const fmts = [...new Set(songs.map((s) => qualityOf(s)?.cls === 'lossless' && String(s.suffix).toLowerCase() === 'm4a' ? 'ALAC' : String(s.suffix || '').toUpperCase()).filter(Boolean))];
  if (fmts.length) rows.push(['Format', fmts.join(', ')]);
  const ds = songs.map((s) => s.bitDepth).filter(Boolean), rs = songs.map((s) => s.samplingRate).filter(Boolean);
  const range = (arr, f) => { const lo = Math.min(...arr), hi = Math.max(...arr); return lo === hi ? f(lo) : `${f(lo)}–${f(hi)}`; };
  if (ds.length || rs.length) rows.push(['Resolution', [ds.length && range(ds, (v) => v) + '-bit', rs.length && range(rs, khz) + ' kHz'].filter(Boolean).join(' / ')]);
  const secs = songs.reduce((t, s) => t + (s.bitRate ? s.duration || 0 : 0), 0);
  if (secs) rows.push(['Bitrate', `${Math.round(songs.reduce((t, s) => t + (s.bitRate || 0) * (s.duration || 0), 0) / secs).toLocaleString()} kbps average`]);
  const bytes = songs.reduce((t, s) => t + (s.size || 0), 0);
  if (bytes) rows.push(['Size', fmtSize(bytes)]);
  const tagged = songs.filter(hasGain).length;
  rows.push(['Volume tags', tagged === songs.length ? 'Tagged' : tagged ? `Partly tagged (${tagged} of ${songs.length})` : 'Not tagged', tagged < songs.length]);
  const spec = qualitySpec(Prefs.get('quality'));
  const conv = spec && songs.some((s) => Player.transcodes(s));
  rows.push(['You hear', conv ? `Converted to ${specName(spec)} kbps (streaming setting)` : 'The original files, untouched']);
  return `<section class="spec"><div class="label">Your copy</div><dl>${rows.map(([k, v, warn]) =>
    `<div><dt>${esc(k)}</dt><dd${warn ? ' class="warn"' : ''}>${esc(v)}</dd></div>`).join('')}</dl></section>`;
}

/* ================= Ratings ================= */

const Rating = {
  stars(n, attrs) {
    return `<span class="stars" role="group" aria-label="Rating" ${attrs}>${[1, 2, 3, 4, 5].map((k) =>
      `<button class="star${k <= n ? ' on' : ''}" data-act="rate" data-n="${k}" aria-label="${k} star${k > 1 ? 's' : ''}">${icon(k <= n ? 'starFill' : 'star')}</button>`).join('')}</span>`;
  },
  text: (n) => n ? '★'.repeat(n) : '',

  async set(kind, id, n) {
    await API.call('setRating', { id, rating: n });
    API.bust();
    if (kind === 'song') {
      const s = Songs.get(id);
      if (s) { s.userRating = n || undefined; Catalog.setRating(s, n); }
      $$(`.track[data-song="${CSS.escape(id)}"] .t-rating`).forEach((el) => { el.textContent = Rating.text(n); });
    }
    $$(`.stars[data-kind="${kind}"][data-id="${CSS.escape(id)}"]`).forEach((el) => { el.outerHTML = Rating.stars(n, `data-kind="${kind}" data-id="${esc(id)}"`); });
    if (kind === 'song' && Player.current()?.id === id) Rating.syncNP();
    toast(n ? `Rated ${'★'.repeat(n)}` : 'Rating removed');
  },

  // Stars for the playing song: under the title in Now Playing and in the player bar.
  syncNP() {
    const s = Player.current();
    if (!$('.np-rate')) $('.np-text')?.insertAdjacentHTML('beforeend', '<div class="np-rate"></div>');
    const key = s ? `${s.id}:${s.userRating || 0}` : '';
    $$('.np-rate, .p-rate').forEach((box) => {
      if (box.dataset.key === key) return;
      box.dataset.key = key;
      box.innerHTML = s ? Rating.stars(s.userRating || 0, `data-kind="song" data-id="${esc(s.id)}"`) : '';
    });
  },
};

Object.assign(actions, {
  rate: (el) => {
    const box = el.closest('.stars');
    const n = +el.dataset.n;
    const cur = box.querySelectorAll('.star.on').length;
    Menu.close();
    return Rating.set(box.dataset.kind, box.dataset.id, n === cur ? 0 : n);   // tapping the current rating clears it
  },
  'mix-top': async () => {
    const d = Catalog.load() || await Catalog.ensure();   // plays at once, also while the library is being read again
    const rated = (d?.rated || []).slice();
    const best = rated.filter((s) => s.userRating === 5);
    const list = best.length >= 10 ? best : rated.filter((s) => s.userRating >= 4);
    if (!list.length) { toast('Rate some songs with 4 or 5 stars first'); return; }
    Player.playList(fromCatalog(list), 0, { shuffle: true });
  },
});

// Song menu: a row of stars at the top.
{
  const prev = songMenu;
  // eslint-disable-next-line no-func-assign
  songMenu = function (anchor, s) {
    prev(anchor, s);
    const m = $('#menu'), before = m.offsetHeight;
    m.insertAdjacentHTML('afterbegin', `<div class="menu-stars">${Rating.stars(s.userRating || 0, `data-kind="song" data-id="${esc(s.id)}"`)}</div><hr>`);
    // The stars make the menu taller: when it opened upwards (from the player at the bottom) or now reaches past
    // the screen, lift it by that much so it doesn't cover what was tapped.
    const r = anchor?.getBoundingClientRect?.(), top = parseFloat(m.style.top) || 0, grew = m.offsetHeight - before;
    if (r && grew > 0 && (top < r.top || top + m.offsetHeight > innerHeight - 8)) m.style.top = Math.max(8, top - grew) + 'px';
  };
}

// Now Playing: stars under the title.
{
  const sync = UI.syncPlayer.bind(UI);
  UI.syncPlayer = function () { sync(); Rating.syncNP(); };
}

// Keys 1–5 rate the song that's playing; 0 clears.
document.addEventListener('keydown', (e) => {
  if ((/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== 'range') || e.metaKey || e.ctrlKey || e.altKey) return;
  const s = Player.current();
  if (!s || !/^[0-5]$/.test(e.key)) return;
  run(() => Rating.set('song', s.id, +e.key));
});

/* ================= Right-click (and long-press) menus ================= */
// The same menus as the "…" buttons, opened where you clicked. Albums, artists and playlists get their own.

function menuAt(x, y) {
  const m = $('#menu');
  if (m.hidden) return;
  const w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(x, innerWidth - w - 8)) + 'px';
  m.style.top = Math.max(8, Math.min(y, innerHeight - h - 8)) + 'px';
}
const starsRow = (kind, id, n) => `<div class="menu-stars">${Rating.stars(n, `data-kind="${kind}" data-id="${esc(id)}"`)}</div><hr>`;

// The menu's download line: also offers the songs a download is still missing.
const dlChoice = (kind, id) => {
  const it = Offline.db().items[kind + ':' + id], whole = it && !it.partial;
  return { label: whole ? 'Downloaded' : it ? 'Get the rest' : 'Download', icon: 'download', run: () => whole ? toast('Already downloaded') : Offline.download(kind, id) };
};
const CardMenus = {
  async album(el, id) {
    const songs = () => albumSongs(id).then((x) => x.songs);
    Menu.open(el, [
      { key: 'play', label: 'Play', icon: 'play', run: async () => Player.playList(await songs(), 0, { shuffle: false }) },
      { key: 'shuffle', label: 'Shuffle', icon: 'shuffle', run: async () => Player.playList(await songs(), 0, { shuffle: true }) },
      '-',
      { key: 'next', label: 'Play Next', icon: 'playNext', run: async () => { Player.playNext(await songs()); toast('Album plays next'); } },
      { key: 'queue', label: 'Add to Queue', icon: 'addQueue', run: async () => { Player.addToQueue(await songs()); toast('Album added to queue'); } },
      { key: 'radio', label: 'Start Radio', icon: 'radio', run: async () => window.Radio.start('album', (await albumSongs(id)).album) },
      { key: 'addpl', label: 'Add to Playlist…', icon: 'playlist', run: async () => Playlists.addTo(await songs()) },
      '-',
      { key: 'dl', ...dlChoice('album', id) },
      { key: 'open', label: 'Go to Album', icon: 'album', run: () => { location.hash = '#/album/' + id; } },
    ]);
    $('#menu').insertAdjacentHTML('afterbegin', starsRow('album', id, 0));
    // The card doesn't know the rating; fill it in when the album answers.
    const a = await albumSongs(id).then((x) => x.album).catch(() => null);
    const box = $('#menu .menu-stars');
    if (a && box && !$('#menu').hidden) box.innerHTML = Rating.stars(a.userRating || 0, `data-kind="album" data-id="${esc(id)}"`);
  },
  artist(el, id) {
    Menu.open(el, [
      { key: 'shuffle', label: 'Shuffle', icon: 'shuffle', run: () => actions['play-artist']({ dataset: { id } }) },
      { key: 'radio', label: 'Start Radio', icon: 'radio', run: () => actions['radio-artist']({ dataset: { id } }) },
      { key: 'open', label: 'Go to Artist', icon: 'artist', run: () => { location.hash = '#/artist/' + id; } },
    ]);
  },
  playlist(el, id) {
    Menu.open(el, [
      { key: 'play', label: 'Play', icon: 'play', run: () => actions['play-playlist']({ dataset: { id } }) },
      { key: 'shuffle', label: 'Shuffle', icon: 'shuffle', run: () => actions['shuffle-playlist']({ dataset: { id } }) },
      { key: 'queue', label: 'Add to Queue', icon: 'addQueue', run: async () => { Player.addToQueue(await playlistSongs(id)); toast('Playlist added to queue'); } },
      { key: 'dl', ...dlChoice('playlist', id) },
      { key: 'open', label: 'Open Playlist', icon: 'playlist', run: () => { location.hash = '#/playlist/' + id; } },
    ]);
  },
};

// Returns true when it opened a menu for what's under the pointer.
function contextMenuFor(target, x, y) {
  let el;
  if ((el = target.closest('.track'))) {
    const more = $('.t-more', el);
    if (!more) return false;
    actions['menu-song'](more);
  } else if ((el = target.closest('.q-item'))) {
    const s = Player.queue[+el.dataset.i];
    if (!s) return false;
    songMenu(el, s);
  } else if ((el = target.closest('.p-now, .np-meta'))) {
    if (!Player.current()) return false;
    actions['menu-current'](el);
  } else if ((el = target.closest('.chart-row[data-song]'))) {
    const s = Songs.get(el.dataset.song);
    if (!s) return false;
    songMenu(el, s);
  } else if ((el = target.closest('a.card[href^="#/album/"], a.chart-row[href^="#/album/"], a.art[href^="#/album/"], a.top-result[href^="#/album/"]'))) {
    CardMenus.album(el, decodeURIComponent(el.getAttribute('href').split('/')[2]));
  } else if ((el = target.closest('a.card[href^="#/artist/"]'))) {
    CardMenus.artist(el, decodeURIComponent(el.getAttribute('href').split('/')[2]));
  } else if ((el = target.closest('a.card[href^="#/playlist/"]'))) {
    CardMenus.playlist(el, decodeURIComponent(el.getAttribute('href').split('/')[2]));
  } else return false;
  menuAt(x, y);
  return true;
}

document.addEventListener('contextmenu', (e) => {
  if (e.target.closest('input, textarea, #menu')) return;
  if (contextMenuFor(e.target, e.clientX, e.clientY)) e.preventDefault();
});

// Long-press on touch screens (iOS doesn't send contextmenu for links).
{
  let timer = null, start = null, fired = false;
  document.addEventListener('touchstart', (e) => {
    if (e.touches.length !== 1 || e.target.closest?.('.grip, .scrubber')) return; // grips and progress bars drag, they don't open menus
    const t = e.touches[0];
    start = { x: t.clientX, y: t.clientY, target: e.target };
    fired = false;
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (!start) return;
      fired = contextMenuFor(start.target, start.x, start.y);
      if (fired && navigator.vibrate) navigator.vibrate(10);
    }, 520);
  }, { passive: true });
  const cancel = () => { clearTimeout(timer); start = null; };
  document.addEventListener('touchmove', (e) => {
    const t = e.touches[0];
    if (start && t && Math.hypot(t.clientX - start.x, t.clientY - start.y) > 10) cancel();
  }, { passive: true });
  document.addEventListener('touchend', (e) => { cancel(); if (fired) { e.preventDefault(); fired = false; } });
  document.addEventListener('touchcancel', cancel);
  // A long-press shouldn't also count as a tap.
  document.addEventListener('click', (e) => { if (fired) { e.preventDefault(); e.stopPropagation(); fired = false; } }, true);
}

/* ================= Collection page ================= */

const BUCKETS = [['b192', '24-bit · above 96 kHz'], ['b96', '24-bit · 88.2–96 kHz'], ['b48', '24-bit · 44.1–48 kHz'], ['cd', 'CD quality · 16-bit'], ['lossy', 'Lossy (MP3, AAC…)']];
const FILTERS = {
  hires: ['Hi-res albums', (a) => Catalog.bucket(a).startsWith('b')],
  cd: ['CD-quality albums', (a) => Catalog.bucket(a) === 'cd'],
  lossy: ['Albums with lossy files', (a) => a[13] > 0],
  untagged: ['Albums missing volume tags', (a) => a[12] < a[11]],
  ...Object.fromEntries(BUCKETS.map(([k, l]) => [k, [l, (a) => Catalog.bucket(a) === k]])),
};

View.collection = async (main, params, filter) => {
  const draw = () => {
    if (UI.route.name !== 'collection') return;
    const d = Catalog.load();
    const p = Catalog.progress;
    const reading = p ? `<p class="section-note" id="coll-progress">Reading your library… ${p.done.toLocaleString()}${p.total ? ` of ${p.total.toLocaleString()}` : ''} songs</p>` : '';
    if (filter && FILTERS[filter] && d) {
      const [title, test] = FILTERS[filter];
      const list = Object.entries(d.albums).filter(([, a]) => test(a))
        .map(([id, a]) => ({ id, name: a[0], artist: a[1], coverArt: a[2] }))
        .sort((x, y) => x.artist.localeCompare(y.artist) || x.name.localeCompare(y.name));
      main.innerHTML = `<div class="page-head"><h1 class="page-title">${esc(title)}</h1><a class="btn" href="#/collection">${icon('bars')}Collection</a></div>
        ${filter === 'untagged' && list.length ? '<p class="section-note">These albums play without volume levelling. Adding ReplayGain tags (for example with rsgain on the server) fixes that.</p>' : ''}
        ${list.length ? grid(list) : '<div class="empty"><h3>None</h3><p>Nothing in your library matches.</p></div>'}`;
      return;
    }
    if (!d) {
      main.innerHTML = `<h1 class="page-title">Collection</h1>${reading || '<p class="section-note">Reading your library…</p>'}`;
      return;
    }
    const all = Object.values(d.albums).filter((a) => a[11]);
    const n = all.length || 1;
    const count = (f) => all.filter(FILTERS[f][1]).length;
    const hires = count('hires'), cd = count('cd'), lossy = count('lossy'), untagged = count('untagged');
    const bytes = all.reduce((t, a) => t + a[10], 0);
    const per = BUCKETS.map(([k, l]) => [k, l, all.filter((a) => Catalog.bucket(a) === k).length]);
    const max = Math.max(1, ...per.map((x) => x[2]));
    const pct = (v) => `${Math.round((v / n) * 100)}%`;
    main.innerHTML = `<h1 class="page-title">Collection</h1>
      ${reading}
      <div class="tiles">
        <a class="tile" href="#/collection/hires"><span class="label">Hi-res albums</span><b>${hires.toLocaleString()}</b><span>${pct(hires)} of your albums</span></a>
        <a class="tile" href="#/collection/cd"><span class="label">CD quality</span><b>${cd.toLocaleString()}</b><span>${pct(cd)}</span></a>
        <a class="tile" href="#/collection/lossy"><span class="label">Lossy files</span><b>${lossy.toLocaleString()}</b><span>${lossy ? 'albums with MP3, AAC or similar' : 'none, all lossless'}</span></a>
        <a class="tile${untagged ? ' warn' : ''}" href="#/collection/untagged"><span class="label">Volume tags</span><b>${untagged ? untagged.toLocaleString() : 'All'}</b><span>${untagged ? `albums missing them (${pct(untagged)})` : 'every album is tagged'}</span></a>
      </div>
      ${Growth.html(all)}
      <div id="coll-atlas"></div>
      ${section('By resolution', `<div class="res-bars">${per.map(([k, l, v]) => `<a class="res-row" href="#/collection/${k}">
          <span class="res-label">${esc(l)}</span><span class="res-bar"><i style="width:${(v / max) * 100}%"></i></span><span class="res-n">${v.toLocaleString()}</span></a>`).join('')}</div>`)}
      <p class="coll-foot">${all.length.toLocaleString()} albums · ${d.songs.toLocaleString()} songs${bytes ? ` · ${fmtSize(bytes)}` : ''} · read ${esc(new Date(d.at).toLocaleDateString(undefined, { day: 'numeric', month: 'long' }))}
        <button class="btn btn-link" data-act="coll-reread">Read again</button></p>
      <div id="coll-rated"></div>`;
    window.Atlas?.mount($('#coll-atlas'));   // the globe (atlas.js)
    const top = (d.rated || []).filter((s) => s.userRating >= 4).sort((x, y) => y.userRating - x.userRating).slice(0, 20);
    if (top.length) {
      $('#coll-rated').innerHTML = `<section class="section"><div class="section-head"><h2>Your Top Rated Songs</h2><a href="#" data-act="mix-top">Play your 5-star songs</a></div>${trackRows(fromCatalog(top), { art: true, numbers: 'index' })}</section>`;
      markPlaying();
    }
  };
  UI.collectionTick = draw;   // redraw as the reading progresses
  draw();
  if (!Catalog.building) Catalog.ensure().then(draw).catch((e) => toast(e.message));
};
/* Collection growth (1.5.10): when each album arrived, from the date Navidrome first saw its files. */
const Growth = {
  metric: 'albums',
  METRICS: { albums: ['Albums', () => 1, (v) => v.toLocaleString()], songs: ['Songs', (a) => a[11], (v) => v.toLocaleString()], size: ['Storage', (a) => a[10], (v) => fmtSize(v) || '0 MB'] },
  monthName: (m) => new Date(m + '-15').toLocaleDateString(undefined, { month: 'long', year: 'numeric' }),
  html(all) {
    const dated = all.filter((a) => a[15]);
    if (dated.length < 2) return '';
    const [label, val, fmt] = this.METRICS[this.metric];
    // Every month from the first to now, so quiet months show as flat.
    const first = dated.reduce((m, a) => (a[15] < m ? a[15] : m), '9999');
    const now = new Date(), end = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
    const months = [];
    for (let [y, mo] = first.split('-').map(Number); `${y}-${String(mo).padStart(2, '0')}` <= end; mo === 12 ? (y++, mo = 1) : mo++) months.push(`${y}-${String(mo).padStart(2, '0')}`);
    const add = Object.fromEntries(months.map((m) => [m, 0])), addN = Object.fromEntries(months.map((m) => [m, 0]));
    for (const a of dated) { add[a[15]] += val(a); addN[a[15]]++; }
    // A first month far bigger than any other is the day Navidrome first scanned the library, not real buying: start from it.
    const rest = months.slice(1).map((m) => addN[m]);
    const base = months.length > 1 && addN[months[0]] >= dated.length * 0.4 && addN[months[0]] >= 3 * Math.max(1, ...rest);
    let total = 0;
    const pts = months.map((m) => (total += add[m]));
    const W = innerWidth < 760 ? 380 : 720, H = innerWidth < 760 ? 200 : 220, P = 8, n = months.length, top = Math.max(1, total);
    const lo = base ? pts[0] * 0.9 : 0;                  // keep the growth after the starting point visible
    const x = (i) => P + (n === 1 ? (W - 2 * P) / 2 : (i * (W - 2 * P)) / (n - 1));
    const y = (v) => H - 30 - ((v - lo) / Math.max(1, top - lo)) * (H - 50);
    const barMax = Math.max(1, ...months.slice(base ? 1 : 0).map((m) => add[m]));
    const bw = Math.max(2, Math.min(18, (W - 2 * P) / n - 3));
    const line = pts.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    const bars = months.map((m, i) => (i === 0 && base) || !add[m] ? '' : `<rect class="g-bar" x="${(x(i) - bw / 2).toFixed(1)}" y="${(H - 22 - (add[m] / barMax) * 34).toFixed(1)}" width="${bw.toFixed(1)}" height="${((add[m] / barMax) * 34).toFixed(1)}"/>`).join('');
    const hits = months.map((m, i) => `<rect class="g-hit" x="${(x(i) - (W / n) / 2).toFixed(1)}" y="0" width="${(W / n).toFixed(1)}" height="${H}"><title>${esc(this.monthName(m))}: ${i === 0 && base ? 'starting point, ' : add[m] ? '+' : ''}${esc(fmt(add[m]))}${i === 0 && base ? '' : ' added'} · ${esc(fmt(pts[i]))} total</title></rect>`).join('');
    const ticks = months.map((m, i) => (i === 0 || i === n - 1 || m.endsWith('-01')) && (i === 0 || i === n - 1 || Math.abs(i - (n - 1)) > n / 12) ? `<text class="g-tick" x="${x(i).toFixed(1)}" y="${H - 6}" text-anchor="${i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}">${m.endsWith('-01') && i && i !== n - 1 ? m.slice(0, 4) : esc(new Date(m + '-15').toLocaleDateString(undefined, { month: 'short', year: 'numeric' }))}</text>` : '').join('');
    const later = months.slice(base ? 1 : 0).filter((m) => add[m]);
    const best = later.sort((a, b) => add[b] - add[a])[0];
    const note = base
      ? `Started with ${fmt(pts[0])}${this.metric === 'size' ? '' : ' ' + label.toLowerCase()} in ${this.monthName(months[0])}, when Navidrome first scanned your library. ${best ? `Since then: +${fmt(total - pts[0])}. Biggest month: ${this.monthName(best)} (+${fmt(add[best])}).` : 'Nothing added since.'}`
      : best ? `Biggest month: ${this.monthName(best)} (+${fmt(add[best])}).` : '';
    const chips = Object.entries(this.METRICS).map(([k, [l]]) => `<button class="chip${k === this.metric ? ' on' : ''}" data-act="growth-metric" data-m="${k}">${l}</button>`).join('');
    return section('Your Collection Over Time', `<div class="chips growth-chips">${chips}</div><p class="section-note">${esc(note)}</p>
      <svg class="growth" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)} in your collection over time">
        <path class="g-area" d="${line}L${x(n - 1).toFixed(1)},${H - 22}L${x(0).toFixed(1)},${H - 22}Z"/><path class="g-line" d="${line}"/>${bars}${hits}${ticks}</svg>`);
  },
};
actions['growth-metric'] = (el) => { Growth.metric = el.dataset.m; UI.collectionTick?.(); };
actions['coll-reread'] = async () => { await Catalog.build(await API.call('getScanStatus').then((r) => r.scanStatus).catch(() => null)); };

// Navigation: Collection under Library.
{
  const nav = $('.side-nav');
  if (nav && !$('[data-nav="collection"]', nav)) {
    const after = $('[data-nav="playlists"]', nav);
    after?.insertAdjacentHTML('afterend', `<a href="#/collection" data-nav="collection"><span class="ico">${icon('bars')}</span>Collection</a>`);
  }
  const lib = View.library;
  View.library = async (main) => {
    const p = lib(main);
    const links = $('.lib-links', main);
    if (links && !$('[href="#/collection"]', links)) $('[href="#/playlists"]', links)?.insertAdjacentHTML('afterend', `<a href="#/collection"><span class="ico">${icon('bars')}</span>Collection</a>`);
    return p;
  };
}

window.Catalog = Catalog;
window.Rating = Rating;


/* ================= Scan library (1.5.7) ================= */
// Asks Navidrome to look for new files, follows the scan, then refreshes what Maré knows about the library.

const Scan = {
  busy: false,
  status() { return API.call('getScanStatus').then((r) => r.scanStatus || {}).catch(() => null); },
  async run(btn) {
    if (this.busy) return;
    this.busy = true;
    const label = btn?.textContent;
    const set = (t) => { if (btn?.isConnected) btn.textContent = t; };
    try {
      let st = await this.status();
      const before = st?.count ?? null;
      if (!st?.scanning) { set('Starting…'); st = (await API.call('startScan')).scanStatus || st; }
      // Finished only when two checks in a row say so: one check that fails (or answers in the gap before the scan
      // starts) used to end it early, while Navidrome was still scanning. A few failed checks in a row: give up.
      const t0 = Date.now();
      let idle = 0, fails = 0, last = st;
      while (Date.now() - t0 < 20 * MIN && idle < 2 && fails < 5) {
        if (last?.scanning) set(last.count ? `Scanning… ${Number(last.count).toLocaleString()} songs` : 'Scanning…');
        await sleep(1500);
        st = await this.status();
        if (!st) { fails++; continue; }
        fails = 0; last = st;
        idle = st.scanning ? 0 : idle + 1;
      }
      if (fails >= 5) throw new Error('lost contact with Navidrome while it was scanning');
      st = last;
      API.bust();
      Catalog.ensure().catch(() => {});
      const now = st?.count;
      const diff = before != null && now != null ? now - before : 0;
      toast(diff > 0 ? `Scan finished: ${plural(diff, 'new song')}. ${Number(now).toLocaleString()} in your library.`
        : diff < 0 ? `Scan finished: ${plural(-diff, 'song')} no longer found. ${Number(now).toLocaleString()} in your library.`
        : `Scan finished. Nothing new found${now != null ? `: ${Number(now).toLocaleString()} songs.` : '.'}`);
      UI.render();
    } catch (e) {
      toast(e.code === 50 ? 'Navidrome only lets an admin account start a scan.' : `Couldn't scan: ${e.message || 'unknown error'}`);
    } finally { this.busy = false; set(label); }
  },
};
actions['scan-library'] = (el) => Scan.run(el);

{
  const orig = View.settings;
  View.settings = async (main, ...rest) => {
    await orig(main, ...rest);
    const box = $('.settings', main);
    if (!box || $('[data-act="scan-library"]', box)) return;
    box.insertAdjacentHTML('afterbegin', `<h2 class="set-group">Library</h2>
      <div class="set-row"><div><h3>Scan library</h3><p>Look for new music in your folders. Added albums appear in Maré as soon as Navidrome finishes.</p></div>
        <div class="set-actions"><button class="btn" data-act="scan-library">Scan library</button></div></div>
      ${Player.volLocked ? '' : `<div class="set-row"><div><h3>Check a sample of hi-res albums</h3><p>Takes 20 albums labelled hi-res, reads the start of one song from each, and measures two things a label can't show: whether the sound really goes above CD range, and whether a 24-bit file uses its extra bits. A measuring tool for now. It downloads about 15 MB per album and takes a minute or two.</p></div>
        <div class="set-actions"><button class="btn" data-act="hi-check">Check 20 albums</button></div></div>
      <div class="hc" id="hicheck" hidden></div>`}`);
  };
}
// The measuring itself lives in hicheck.js, fetched only when the button is pressed.
actions['hi-check'] = async () => {
  const box = $('#hicheck');
  if (!box) return;
  if (!window.HiCheck) {
    try {
      await new Promise((res, rej) => { const s = document.createElement('script'); s.src = `hicheck.js?v=${window.MARE_VERSION}`; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
    } catch { toast('Couldn\'t load the checking tool. Check the connection and try again.'); return; }
  }
  window.HiCheck.run(box);
};

window.Scan = Scan;

/* ================= Ratings to ListenBrainz and MusicBrainz =================
   ListenBrainz has no stars, only Love: a 5-star song is loved, and unloved when it loses its fifth star.
   MusicBrainz gets the exact stars (0–100, 20 per star) through OAuth with an application the owner registers.
   Songs are found by Navidrome's MusicBrainz ID, else by ListenBrainz's artist + title lookup (cached). */
const RateSync = {
  mb() { return store.get('mbauth') || {}; },
  mbOn() { return !!this.mb().refresh; },
  redirect() { return location.origin + location.pathname; },
  oauth() { return API.base ? 'https://musicbrainz.org/oauth2' : '/mbo'; },

  async mbid(s) {
    if (s.musicBrainzId) return s.musicBrainzId;
    const map = store.get('rmbid') || {};
    if (s.id in map) return map[s.id];
    let r = null;
    try { r = await LB.get('metadata/lookup/', { artist_name: s.artist, recording_name: s.title, release_name: s.album }); }
    catch (e) { if (e.code === 0 || e.code === 429) throw e; }
    map[s.id] = r?.recording_mbid || null;
    store.set('rmbid', map);
    return map[s.id];
  },

  async love(mbid, on) {
    const tk = LB.cfg().token;
    if (!tk) return false;
    const res = await fetch(`${LB.base()}/1/feedback/recording-feedback`, {
      method: 'POST', headers: { Authorization: 'Token ' + tk, 'Content-Type': 'application/json' },
      body: JSON.stringify({ recording_mbid: mbid, score: on ? 1 : 0 }),
    });
    if (!res.ok) throw new ApiError(`ListenBrainz returned ${res.status}.`, res.status);
    return true;
  },

  async token() {
    const c = this.mb();
    if (c.access && c.exp > Date.now() + 60000) return c.access;
    const t = await this.grant({ grant_type: 'refresh_token', refresh_token: c.refresh });
    return t.access_token;
  },
  async grant(fields) {
    const c = this.mb();
    const res = await fetch(`${this.oauth()}/token`, {
      method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ ...fields, client_id: c.client, client_secret: c.secret }),
    });
    const t = await res.json().catch(() => ({}));
    if (!res.ok || !t.access_token) throw new ApiError(t.error_description || 'MusicBrainz didn\'t accept the sign-in.', res.status);
    store.set('mbauth', { ...this.mb(), access: t.access_token, refresh: t.refresh_token || c.refresh, exp: Date.now() + (t.expires_in || 3600) * 1000 });
    return t;
  },
  // pairs: [[recording MBID, stars 0–5], …]
  async rate(pairs) {
    const tk = await this.token();
    for (let i = 0; i < pairs.length; i += 50) {
      const xml = `<metadata xmlns="http://musicbrainz.org/ns/mmd-2.0#"><recording-list>${pairs.slice(i, i + 50)
        .map(([id, n]) => `<recording id="${esc(id)}"><user-rating>${n * 20}</user-rating></recording>`).join('')}</recording-list></metadata>`;
      const res = await fetch(`${MB.base()}/rating?client=${encodeURIComponent('Mare-' + window.MARE_VERSION)}`, {
        method: 'POST', headers: { Authorization: 'Bearer ' + tk, 'Content-Type': 'application/xml; charset=UTF-8' }, body: xml,
      });
      if (!res.ok) throw new ApiError(`MusicBrainz returned ${res.status}.`, res.status);
      if (i + 50 < pairs.length) await sleep(1100);
    }
  },

  // After rating one song in Maré.
  async song(s, n, prev) {
    const lb = LB.cfg().token && (n === 5 || prev === 5);
    if (!lb && !this.mbOn()) return;
    const id = await this.mbid(s);
    if (!id) { toast(`Couldn't find “${s.title}” on MusicBrainz, so the rating stays in Navidrome only`); return; }
    if (lb) await this.love(id, n === 5);
    if (this.mbOn()) await this.rate([[id, n]]);
  },

  // Settings: every rated song in the library.
  async all(btn) {
    if (!Catalog.load()) { btn.disabled = true; btn.textContent = 'Reading your library…'; await Catalog.ensure().catch(() => {}); btn.disabled = false; btn.textContent = 'Send all'; }
    const rated = (Catalog.load()?.rated || []).filter((s) => s.userRating);
    if (!rated.length) { toast('No rated songs yet (or the library is still being read)'); return; }
    const label = btn.textContent;
    btn.disabled = true;
    let sent = 0, missing = 0;
    const pairs = [];
    try {
      for (const [i, s] of rated.entries()) {
        btn.textContent = `Finding songs… ${i + 1}/${rated.length}`;
        const id = await this.mbid(s);
        if (!id) { missing++; continue; }
        if (s.userRating === 5 && LB.cfg().token) await this.love(id, true);
        pairs.push([id, s.userRating]);
        sent++;
        if (!s.musicBrainzId) await sleep(250);   // ListenBrainz lookups: be gentle
      }
      if (this.mbOn() && pairs.length) { btn.textContent = 'Sending stars to MusicBrainz…'; await this.rate(pairs); }
      const loved = rated.filter((s) => s.userRating === 5).length;
      toast(`Sent ${sent} of ${rated.length} ratings${LB.cfg().token ? ` (${loved} loved on ListenBrainz)` : ''}.${missing ? ` ${missing} not found on MusicBrainz.` : ''}`);
    } catch (e) { toast(e.message); } finally { btn.disabled = false; btn.textContent = label; }
  },

  connect(form) {
    const client = form.client.value.trim(), secret = form.secret.value.trim();
    if (!client || !secret) { toast('Paste both the client ID and the client secret'); return; }
    const state = Math.random().toString(36).slice(2);
    store.set('mbauth', { client, secret, state });
    location.href = 'https://musicbrainz.org/oauth2/authorize?' + new URLSearchParams({
      response_type: 'code', client_id: client, redirect_uri: this.redirect(), scope: 'rating profile', state, access_type: 'offline',
    });
  },
  // Back from MusicBrainz with ?code=…
  async finish() {
    const q = new URLSearchParams(location.search), code = q.get('code'), c = this.mb();
    if (!code || !c.state || q.get('state') !== c.state) return;
    history.replaceState(null, '', this.redirect() + '#/settings');
    try {
      await this.grant({ grant_type: 'authorization_code', code, redirect_uri: this.redirect() });
      const me = await fetch(`${this.oauth()}/userinfo`, { headers: { Authorization: 'Bearer ' + this.mb().access } }).then((r) => r.json()).catch(() => ({}));
      store.set('mbauth', { ...this.mb(), state: '', user: me.sub || '' });
      toast('MusicBrainz connected. Your stars will be sent there too.');
    } catch (e) { toast(e.message); }
    if (UI.route?.name === 'settings') UI.render();
  },
};
RateSync.finish();
{
  const set = Rating.set.bind(Rating);
  Rating.set = async (kind, id, n) => {
    const s = kind === 'song' ? Songs.get(id) : null, prev = s?.userRating || 0;
    await set(kind, id, n);
    if (s) RateSync.song(s, n, prev).catch((e) => toast(e.message));
  };
}
Object.assign(actions, {
  'rate-sync-all': (el) => RateSync.all(el),
  'mb-disconnect': () => { store.del('mbauth'); toast('MusicBrainz disconnected'); UI.render(); },
});
{
  const orig = View.settings;
  View.settings = async (main, ...rest) => {
    await orig(main, ...rest);
    const box = $('.settings', main);
    if (!box || $('.rate-sync', box)) return;
    const c = RateSync.mb(), lb = !!LB.cfg().token;
    const html = `<h2 class="set-group rate-sync">Ratings</h2>
      <div class="set-row"><div><h3>ListenBrainz</h3><p>${lb ? 'Songs you rate 5 stars are marked as Loved on ListenBrainz, which helps your recommendations. Taking the fifth star away removes the Love.' : 'Add your ListenBrainz token to send your 5-star songs there as Loved.'}</p></div></div>
      <div class="set-row"><div><h3>MusicBrainz</h3>${RateSync.mbOn()
        ? `<p>Connected${c.user ? ` as <b>${esc(c.user)}</b>` : ''}. Every star rating you give is also sent to MusicBrainz (public ratings).</p></div>
        <div class="set-actions"><button class="btn" data-act="mb-disconnect">Disconnect</button></div></div>`
        : `<p>Send your exact stars to MusicBrainz. One-time setup: on <a href="https://musicbrainz.org/account/applications" target="_blank" rel="noopener">musicbrainz.org → Applications</a>, register an application of type <b>Web Application</b> with this callback URL: <code>${esc(RateSync.redirect())}</code>. Then paste its client ID and secret here.</p>
          <form class="mb-form"><input class="input" name="client" placeholder="Client ID" autocomplete="off"><input class="input" name="secret" placeholder="Client secret" autocomplete="off"><button class="btn btn-primary">Connect</button></form></div></div>`}
      <div class="set-row"><div><h3>Send all my ratings</h3><p>Sends every song you've already rated (also ones rated in Navidrome itself). Songs are matched by artist and title, so a few may not be found.</p></div>
        <div class="set-actions"><button class="btn" data-act="rate-sync-all">Send all</button></div></div>`;
    const acct = [...$$('.set-group', box)].find((h) => h.textContent === 'Account');
    if (acct) acct.insertAdjacentHTML('beforebegin', html); else box.insertAdjacentHTML('beforeend', html);
    const f = $('.mb-form', box);
    if (f) f.addEventListener('submit', (e) => { e.preventDefault(); RateSync.connect(f); });
  };
}
window.RateSync = RateSync;
