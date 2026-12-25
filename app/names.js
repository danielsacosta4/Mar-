/* Maré — names that open something (1.11): the credits of an album, and the pages behind a person, a label and a year.
   Loaded last; wraps View.artist, so a person who is only credited (no albums of their own) gets a page as well. */
'use strict';

/* ================= Names ================= */

// Credits always stand in this order: Navidrome shuffles the roles in every answer. [role, on an album, on a person's page]
const ROLES = [['composer', 'Composer'], ['lyricist', 'Lyrics'], ['conductor', 'Conductor'], ['arranger', 'Arranger'], ['producer', 'Producer'],
  ['engineer', 'Engineer'], ['mixer', 'Mixed by', 'Mixing'], ['remixer', 'Remixer'], ['djmixer', 'DJ mix'], ['director', 'Director']];
const PLURAL = /^(composer|conductor|arranger|producer|engineer|remixer|director|performer)$/i;
// Letters Navidrome's search turns into plain ones in the question but not in the credits ("Jørgen" finds nobody), and
// Chinese, Japanese and Korean, which it can't take apart into words.
const UNFINDABLE = /[ÆÐØÞßæðøþŁłŒœẞ\u3005\u3007\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\u{20000}-\u{3ffff}]/u;

const Names = {
  open: new Set(),   // what was opened in full during this visit ('album:<id>', 'person:<id>'): Back finds it open
  album: null,       // the album whose credits are on the page: { a, songs, named }
  found: new Map(),  // the last few people looked up: id -> { t, songs }

  // The search for everything that carries a name in its credits: its words in quotes, so they have to stand together. A word
  // the search can't find is left out (whoever asks keeps only the songs with the right id). '' = it can't be searched for.
  words(name) {
    const runs = [];
    let run = null;
    for (const w of String(name || '').normalize('NFC').split(/[^\p{L}\p{M}\p{N}]+/u)) {
      if (!w) continue;
      if (UNFINDABLE.test(w)) run = null; else if (run) run.push(w); else runs.push(run = [w]);
    }
    const all = runs.flat(), size = (w) => new TextEncoder().encode(w).length;
    // Initials (N.W.A, R.E.M., Ry X): when all words are this short, Navidrome looks for the letters anywhere in the titles
    // instead (half the library, and never the credits). One of them alone, in quotes, is searched for properly.
    if (all.length > 1 && runs.every((r) => r.every((w, i) => size(w) + (i && i === r.length - 1 ? 1 : 0) <= 2))) {
      const rare = (w) => size(w) * 2 + !/^[aeiouy]/i.test(w);
      return `"${all.reduce((x, w) => rare(w) > rare(x) ? w : x)}"`;
    }
    return runs.map((r) => `"${r.join(' ')}"`).join(' ');
  },

  // Not a name anybody would follow: "n/a", "[Unknown Artist]", "Various Artists", or a whole sentence.
  plain(name) {
    const n = String(name || '').trim().replace(/^[[(<]\s*|\s*[\])>]$/g, '');
    return !n || n.length > 60 || /^(n\/a|n\.a\.?|none|null|no (label|artist)|not on label|unknown|unknown (artist|label|genre|composer|producer)|desconhecid[oa]|v\.?a\.?|v[aá]ri(ous|os)( (artists?|composers?|producers?|performers?|artistas|int[eé]rpretes|compositores))?)$/i.test(n);
  },

  // A name as a link when it leads to more than the album it stands on; plain words until the library has been read, and
  // offline (what lies behind it isn't on the device). kind: person | label | genre | year; key: the id, or the year.
  link(kind, name, key = name) {
    const leads = !Offline.offline && Catalog.named() && !this.plain(name) && (kind === 'person' ? Catalog.person(key)
      : kind === 'label' ? Catalog.labelCount(key) > 1 : kind === 'genre' ? Catalog.genre(key) : Catalog.yearCount(key) > 1);
    if (!leads) return esc(name);
    const page = { person: 'artist', label: 'label', genre: 'genre', year: 'from' }[kind];
    return `<a href="#/${page}/${esc(kind === 'person' ? key : encodeURIComponent(key))}">${esc(name)}</a>`;
  },

  // "Producer, composer, vocals"
  join: (roles) => roles.map((r, i) => i && r[1] === r[1]?.toLowerCase() ? r[0].toLowerCase() + r.slice(1) : r).join(', '),

  /* ---------- an album's credits ---------- */

  // [{ label, names: [html] }] in the order they are printed. Only what the files actually say.
  rows(a, songs) {
    const out = [];
    const date = (d) => d && d.year ? new Date(d.year, (d.month || 1) - 1, d.day || 1)
      .toLocaleDateString(undefined, d.day ? { day: 'numeric', month: 'long', year: 'numeric' } : d.month ? { month: 'long', year: 'numeric' } : { year: 'numeric' }) : '';
    const day = (label, d) => { const s = date(d); if (s) out.push({ label, names: [d.year === a.year ? this.link('year', s, a.year) : esc(s)] }); };
    const list = (label, kind, names) => { const l = [...new Set(names)].filter(Boolean); if (l.length) out.push({ label: l.length > 1 ? label + 's' : label, names: l.map((n) => this.link(kind, n)) }); };
    day('Released', a.releaseDate);
    if (a.originalReleaseDate?.year !== a.releaseDate?.year) day('First released', a.originalReleaseDate);
    list('Label', 'label', (a.recordLabels || []).map((l) => l.name));
    list('Genre', 'genre', a.genres?.length ? a.genres.map((g) => g.name) : [a.genre]);

    // Everybody else: known roles in their fixed order, then whoever played, the instrument heard on most songs first.
    const by = new Map();
    const add = (key, label, song, id, name) => {
      if (!name) return;
      if (!by.has(key)) by.set(key, { label, names: new Map(), songs: new Set(), rank: (ROLES.findIndex(([k]) => k === key) + 1) || 99 });
      const r = by.get(key);
      r.songs.add(song.id);
      if (!r.names.has(id || name)) r.names.set(id || name, id ? this.link('person', name, id) : esc(name));
    };
    for (const s of songs) {
      if (s.contributors?.length) {
        for (const c of s.contributors) { const r = this.role(c); if (r) add(r[0], r[1], s, c.artist?.id, c.artist?.name); }
      } else if (s.displayComposer) add('composer', 'Composer', s, '', s.displayComposer);
    }
    return out.concat([...by.values()].sort((x, y) => x.rank - y.rank || y.songs.size - x.songs.size || x.label.localeCompare(y.label))
      .map((r) => ({ label: r.names.size > 1 && PLURAL.test(r.label) ? r.label + 's' : r.label, names: [...r.names.values()] })));
  },

  // What somebody did: [key, on an album, on a person's page], or undefined for a role that isn't shown. Players come
  // with their instrument, in whatever capitals the file has.
  role(c) {
    const r = String(c.role || '').toLowerCase();
    if (r !== 'performer') return ROLES.find(([k]) => k === r);
    const sub = String(c.subRole || 'performer').trim(), low = sub.toLowerCase();
    return ROLES.find(([k, l]) => k === low || l.toLowerCase() === low) || ['play:' + low, sub.charAt(0).toUpperCase() + sub.slice(1)];
  },

  // "and 6 more" and "All credits" do the same: everything opens. The focus goes to the first name that is new after the
  // place that was pressed, and that place stays where it was on the screen (rows above it may have grown).
  openCredits(el) {
    const box = el.closest('.credits-box'), { a, songs } = this.album || {};
    if (!box || !a) return;
    const row = el.dataset.row ? +el.dataset.row : CREDITS, nth = el.dataset.row ? NAMES : 0, y = el.getBoundingClientRect().top;
    this.open.add('album:' + a.id);
    box.outerHTML = creditsHtml(a, songs);
    const now = $$('#liner .credits > div')[row], name = now && $$('.nm', now)[nth];
    if (!name) return;
    const m = $('#main');
    m.style.scrollBehavior = 'auto'; m.scrollTop += (nth ? name : now).getBoundingClientRect().top - y; m.style.scrollBehavior = '';
    const to = $('a', name) || name;
    if (to === name) name.tabIndex = -1;
    to.focus({ preventScroll: true });
  },

  // The library has just been read for the first time: the names on the open album become links (nothing moves).
  paint() {
    const x = this.album;
    if (!x || x.named || !Catalog.named() || UI.route.name !== 'album' || UI.route.id !== x.a.id) return;
    const meta = $('#main .sleeve-front .meta-words'), box = $('#liner .credits-box'), m = $('#main'), y = m.scrollTop;
    if (meta) meta.outerHTML = albumMeta(x.a, x.songs);
    if (box) box.outerHTML = creditsHtml(x.a, x.songs);
    m.style.scrollBehavior = 'auto'; m.scrollTop = y; m.style.scrollBehavior = '';   // Safari moves it while the block is being exchanged
  },

  /* ---------- a person: everything they are credited on ---------- */

  // Every song that names this person, whoever's album it is on. The search also finds the words in titles and in other
  // people's names, so only the id counts.
  async songs(id, name) {
    const had = this.found.get(id);
    if (had && Date.now() - had.t < 5 * MIN) return had.songs;
    // Credits in a writing the search can't find are out of reach; as a singer such a name is still found, whole.
    const query = this.words(name) || (/[\u3005\u3007\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]/.test(name) ? name : `"${String(name || '').replace(/"/g, '')}"`);
    const found = new Map(), them = (list) => !!list && list.some((p) => p.id === id);
    for (let offset = 0; query.length > 2 && offset < 10000; offset += 500) {
      const r = await API.call('search3', { query, songCount: 500, songOffset: offset, artistCount: 0, albumCount: 0 });
      const got = r.searchResult3?.song || [];
      for (const s of got) if (s.artistId === id || them(s.artists) || them(s.albumArtists) || (s.contributors || []).some((c) => c.artist?.id === id)) found.set(s.id, s);
      if (got.length < 500) break;
    }
    const songs = [...found.values()];
    this.found.set(id, { t: Date.now(), songs });
    if (this.found.size > 3) this.found.delete(this.found.keys().next().value);   // whole songs take room: only the last few people
    return songs;
  },

  // Those songs as albums, newest first: { list: [{ id, name, artist, coverArt, year, roles, songs }], roles }. What the
  // person does most comes first everywhere. songs = 0 when one of the roles covers the whole album.
  credits(songs, id, own = new Set()) {
    const by = new Map(), count = new Map();
    for (const s of songs) {
      if (!s.albumId || own.has(s.albumId)) continue;
      if (!by.has(s.albumId)) by.set(s.albumId, { s, roles: new Map() });
      const { roles } = by.get(s.albumId);
      const did = (s.contributors || []).filter((c) => c.artist?.id === id).map((c) => this.role(c)).filter(Boolean).map((r) => r[2] || r[1]);
      for (const r of did.length ? did : ['Artist']) { if (!roles.has(r)) roles.set(r, new Set()); roles.get(r).add(s.id); }
    }
    for (const { roles } of by.values()) {
      if (roles.size > 1) roles.delete('Artist');   // said only when singing is all they did there
      for (const r of roles.keys()) count.set(r, (count.get(r) || 0) + 1);
    }
    const place = (r) => (ROLES.findIndex(([, l, p]) => (p || l) === r) + 1) || 99;
    const most = (x, y) => count.get(y) - count.get(x) || place(x) - place(y) || x.localeCompare(y);
    const list = [...by].map(([albumId, { s, roles }]) => {
      const a = Catalog.album(albumId) || [], sets = [...roles.values()];
      return { id: albumId, name: a[0] || s.album || '', artist: a[1] || s.displayAlbumArtist || s.artist || '', coverArt: a[2] || s.coverArt, year: a[16] || s.year || 0,
        roles: [...roles.keys()].sort(most), songs: sets.some((x) => x.size >= (a[11] || 0)) ? 0 : new Set(sets.flatMap((x) => [...x])).size };
    }).sort((x, y) => y.year - x.year || x.artist.localeCompare(y.artist) || x.name.localeCompare(y.name));
    return { list, roles: [...count.keys()].sort(most) };
  },

  // Year, title, artist, and what they did there; the number of songs only when it isn't the whole album.
  card(x) {
    const roles = x.roles.length > 4 ? `${Names.join(x.roles.slice(0, 3))} and ${x.roles.length - 3} more` : Names.join(x.roles);
    return `<a class="card" href="#/album/${esc(x.id)}">
      <div class="art">${artImg(x.coverArt, 300)}
        <button class="art-play" data-act="play-album" data-id="${esc(x.id)}" aria-label="Play ${esc(x.name)}">${icon('play')}</button>
      </div>
      ${x.year ? `<div class="card-year">${x.year}</div>` : ''}
      <div class="card-title">${esc(x.name)}</div>
      <div class="card-sub">${esc(x.artist)}</div>
      <div class="card-role"><span>${esc(roles)}</span>${x.songs ? ` <span class="n">${plural(x.songs, 'song')}</span>` : ''}</div>
    </a>`;
  },
  grid(id, list) {
    const all = list.length <= CARDS || this.open.has('person:' + id);
    if (!all) this.rest = list.slice(CARDS);
    return grid(all ? list : list.slice(0, CARDS), this.card)
      + (all ? '' : `<div class="load-more"><button class="btn" data-act="all-cards" data-id="${esc(id)}">Show all ${list.length}</button></div>`);
  },

  // Somebody who is only ever credited: their own page, drawn when the search has answered.
  async person(main, a, route) {
    const pic = a.artistImageUrl || (a.coverArt ? API.cover(a.coverArt, 1200) : '');
    // The name stands at once, and stays where it is when the rest has been found.
    const head = (roles, list) => `<header class="profile${pic ? '' : ' no-photo'}">
        <div class="profile-text">
          <div class="detail-kicker">${roles ? esc(this.join(roles.slice(0, 3)) || 'Artist') : '&nbsp;'}${list.length ? ` · ${plural(list.length, 'album')}` : ''}</div>
          <h1${titleSize(a.name)}>${esc(a.name)}</h1>
          ${list.length ? `<div class="profile-acts"><button class="hero-play" data-act="play-artist" data-id="${esc(a.id)}" aria-label="Play the songs ${esc(a.name)} is credited on, shuffled">${icon('play')}Play</button></div>` : ''}
        </div>
        ${pic ? `<div class="profile-photo"><img src="${esc(pic)}" alt=""></div>` : ''}
      </header>`;
    main.innerHTML = `${head(null, [])}<p class="section-note names-none" id="names-wait" role="status"></p>`;
    fitTitle($('.profile h1', main));
    // (said only when it takes a moment, or it would flash)
    const wait = setTimeout(() => { const el = $('#names-wait'); if (el && UI.route === route) el.textContent = 'Looking for the albums that name them…'; }, 500);
    let songs;
    try { songs = await this.songs(a.id, a.name); } finally { clearTimeout(wait); }
    if (UI.route !== route) return;
    const { list, roles } = this.credits(songs, a.id);
    main.innerHTML = `${head(roles, list)}
      ${list.length ? section('Credited On', this.grid(a.id, list)) : `<p class="section-note names-none">${this.words(a.name)
        ? 'Nothing in your library names them any more.' : 'Navidrome can\'t search the credits for a name in this writing, so the albums that carry it can\'t be listed here.'}</p>`}`;
    fitTitle($('.profile h1', main));
    if (list.length) applyTint($('.profile', main), API.cover(list[0].coverArt, 300));
  },

  // Somebody with albums of their own: what they did on other people's, under their own discography. The parts below wait
  // for it, so nothing that can be seen is pushed down when it comes. When it takes too long they stop waiting, and it is
  // shown only if its place is still further down than the screen.
  async also(main, a) {
    const next = $('#artist-disco', main) || $('#artist-similar', main);
    if (!next) return;
    if (!this.words(a.name)) {
      // Known to be on other albums (the library's list says two or more), but there is no way to ask which.
      if (Catalog.person(a.id) && a.album.length < 2) next.insertAdjacentHTML('beforebegin', '<p class="section-note names-none">Other albums name them too, but Navidrome can\'t search the credits for a name in this writing, so they can\'t be listed here.</p>');
      return;
    }
    const box = document.createElement('div');
    box.id = 'artist-credits'; box.className = 'waiting';
    next.before(box);
    let late = false;
    const timer = setTimeout(() => { late = true; box.classList.remove('waiting'); }, 4000);
    try {
      const { list } = this.credits(await this.songs(a.id, a.name), a.id, new Set(a.album.map((x) => x.id)));
      if (list.length && box.isConnected && !(late && box.getBoundingClientRect().top < main.getBoundingClientRect().bottom)) {
        box.innerHTML = section('Also Credited On', this.grid(a.id, list));
        $('.section-head', box).insertAdjacentHTML('beforeend', `<span class="disco-count">${plural(list.length, 'album')} by others</span>`);
      }
    } catch { /* no answer: the page stays as it is */ }
    clearTimeout(timer);
    box.classList.remove('waiting');
  },

  /* ---------- a label, a year ---------- */

  // Both come from the catalog, without a request of their own. o: { kind, title, side, list(), card, none }
  page(main, o) {
    const route = UI.route;
    const draw = (count, body) => {
      const cls = titleSize(o.title).replace(/^ class="|"$/g, '');
      main.innerHTML = `<div class="page-head names-head"><div><div class="label">${o.kind}${count ? ` · ${plural(count, 'album')}` : ''}</div>
          <h1 class="page-title anyname ${cls}">${esc(o.title)}</h1></div>${o.side || ''}</div>${body}`;
      fitTitle($('.page-title', main));
    };
    const fill = () => {
      const l = o.list();
      draw(l.length, l.length ? '<div id="names-list"></div>' : `<div class="empty"><h3>${o.none}</h3></div>`);
      if (l.length) longGrid($('#names-list', main), l, o.card);
    };
    if (Catalog.named()) { fill(); return; }
    // The first time, the library still has to be read (it happens once, and after Navidrome finds new files).
    draw(0, '<p class="section-note" role="status">Reading your library…</p>');
    const wait = (text) => { $('.section-note', main).outerHTML = `<div class="names-wait"><p class="section-note" role="status">${esc(text)}</p><button class="btn" data-act="reload">Try again</button></div>`; };
    Catalog.ensure().then(() => { if (UI.route === route) Catalog.named() ? (fill(), UI.watchMore()) : wait('Your library can\'t be read just now. Navidrome may still be going through your music files.'); },
      (e) => { if (UI.route === route) wait(e.message || 'Your library couldn\'t be read.'); });
  },
};
// An album's card with its year above the title (a label, a decade).
Names.yearCard = (a) => albumCard(a).replace('<div class="card-title">', `${a.year ? `<div class="card-year">${a.year}</div>` : ''}<div class="card-title">`);
const NAMES = 4, CREDITS = 8, CARDS = 24;   // how much is shown at first: names in a row, rows of credits, cards

// The line under an album's title: year, genre, songs played. On computers the first two are links; under a thumb they
// would stand too close together, and the credits have them as well. With your history on the page (past.js) the songs played
// are said there; where that stands after the songs, the year it began leads to it.
function albumMeta(a, songs) {
  const genre = a.genre || songs.find((s) => s.genre)?.genre, past = Past.storyOf(a.id);
  const plays = past ? 0 : songs.reduce((t, s) => t + (s.playCount || 0), 0);
  const first = past?.first?.sure ? `<span class="meta-first"> · <button data-act="to-story">first played ${Past.of(past.first.at)[0]}</button></span>` : '';
  const word = (kind, v) => v && (document.documentElement.classList.contains('touch') ? esc(v) : Names.link(kind, v));
  return `<span class="meta-words">${[word('year', a.year), word('genre', genre), plays && `<span class="meta-plays">${plural(plays, 'song')} played</span>`].filter(Boolean).join(' · ')}${first}</span>`;
}

// Credits, the way the back of a sleeve prints them. (One name or one row more than fits is simply shown: a button that
// hides a single thing takes as much room as the thing.)
function creditsHtml(a, songs) {
  Names.album = { a, songs, named: Catalog.named() };
  const rows = Names.rows(a, songs), open = Names.open.has('album:' + a.id);
  if (!rows.length) return '';
  const cut = !open && rows.length > CREDITS + 1;
  const row = ({ label, names }, i) => {
    const some = !open && names.length > NAMES + 1, list = some ? names.slice(0, NAMES) : names;
    const html = list.map((n, k) => `<span class="nm">${n}${k < list.length - 1 ? ',' : ''}</span>`).join(' ')
      + (some ? ` <span class="nm">and <button data-act="all-credits" data-row="${i}" aria-label="${names.length - NAMES} more: ${esc(label)}">${names.length - NAMES} more</button></span>` : '');
    return `<div><dt>${esc(label)}</dt><dd${list.length > 1 && /<(a|button) /.test(html) ? ' class="doors"' : ''}>${html}</dd></div>`;
  };
  return `<div class="credits-box"><dl class="credits">${(cut ? rows.slice(0, CREDITS) : rows).map(row).join('')}</dl>${cut ? '<button class="credits-all" data-act="all-credits">All credits</button>' : ''}</div>`;
}

/* ================= Pages ================= */

// The name in the address. Piece by piece, so a % typed by hand ("100% Discos") does no harm.
const unhash = (s) => String(s || '').replace(/(%[0-9a-f]{2})+/gi, (x) => { try { return decodeURIComponent(x); } catch { return x; } });

View.label = async (main, params, id) => {
  const name = unhash(id);
  Names.page(main, { kind: 'Label', title: name, list: () => Catalog.byLabel(name), none: 'No albums from this label', card: Names.yearCard });
};

View.from = async (main, params, id) => {
  const year = parseInt(id, 10) || 0, ten = Math.floor(year / 10) * 10;
  Names.page(main, { kind: 'Year', title: String(year || unhash(id)), list: () => (year ? Catalog.byYear(year) : []), none: 'No albums from this year', card: albumCard,
    side: year ? `<a class="credits-all" href="#/decade/${ten}">The ${ten}s</a>` : '' });
};

{
  const orig = View.artist;
  View.artist = async (main, params, id) => {
    const route = UI.route;
    main.innerHTML = '<header class="profile"><div class="profile-text"></div><div class="profile-photo skel"></div></header>';
    const a = (await API.call('getArtist', { id }, { cache: 5 * MIN })).artist;
    if (UI.route !== route) return;
    if (!a.album?.length) { await Names.person(main, a, route); return; }
    await orig(main, params, id);
    if (UI.route === route && !$('#artist-credits', main)) Names.also(main, a);
  };
}

{
  const bust = API.bust.bind(API);
  API.bust = () => { Names.found.clear(); bust(); };
}

{
  const paint = Catalog.paint.bind(Catalog);
  Catalog.paint = (root) => { paint(root); Names.paint(); };
}

Object.assign(actions, {
  'all-credits': (el) => Names.openCredits(el),
  'all-cards': (el) => {
    const box = el.closest('.load-more'), cards = box.previousElementSibling, n = cards.children.length;
    Names.open.add('person:' + el.dataset.id);
    cards.insertAdjacentHTML('beforeend', Names.rest.map(Names.card).join(''));
    box.remove();
    cards.children[n]?.focus({ preventScroll: true });
  },
});
// "Play" and the menus of somebody without albums of their own: the songs they are credited on.
{
  const own = artistSongs;
  artistSongs = async (id) => {
    const songs = await own(id);
    if (songs.length) return songs;
    const { artist } = await API.call('getArtist', { id }, { cache: 5 * MIN });
    return register(await Names.songs(artist.id, artist.name));
  };
}
window.Names = Names;
