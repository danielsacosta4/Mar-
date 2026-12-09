/* Maré — 1.9.2: smart playlists ("Made from your library"). Four lists worked out from the library each time they are
   opened (nothing is saved in Navidrome): albums never played, albums added in the last 30 days, favourite songs not
   played for six months, and the year's most played songs. Four tiles on the Library page and a page for each
   (#/smart/<kind>). Loaded last; uses Catalog (collection.js), LB / Discover (discover.js). */
'use strict';

const Smart = {
  TTL: 5 * MIN,              // answers are kept this long in memory (the cards and the pages share them)
  DAY: 864e5,
  ALBUMS_TO_PLAY: 20,        // Play / Shuffle on an album list take this many albums
  KINDS: ['unplayed', 'added', 'forgotten', 'top'],
  info: {
    unplayed: {
      title: 'Never Played', sub: 'Albums you haven\'t played yet',
      about: 'Albums in your library you have never played, newest first.',
      empty: ['You\'ve played every album at least once.', 'Albums you add and haven\'t played yet will show up here.'],
      count: (n) => n ? `${plural(n, 'album')} you haven't played yet` : 'You\'ve played every album',
    },
    added: {
      title: 'Added in the Last 30 Days', sub: 'Albums added in the last month',
      about: 'Albums that arrived in your library this past month, newest first.',
      empty: ['Nothing new in the last 30 days.', 'Albums you add to Navidrome show up here for a month.'],
      count: (n) => n ? `${plural(n, 'album')} added in the last month` : 'Nothing new this month',
    },
    forgotten: {
      title: 'Forgotten Favourites', sub: 'Songs you love but haven\'t played in six months',
      about: 'Songs you hearted or gave 4 or 5 stars, not played for six months or more. The longest forgotten come first.',
      empty: ['No forgotten favourites.', 'Every song you hearted or rated 4 or 5 stars has been played in the last six months.'],
      count: (n) => n ? `${plural(n, 'song')} you love but haven't played in six months` : 'You keep all your favourites close',
    },
    top: {
      title: 'Your Year on Repeat', sub: 'Your most played songs this year',
      about: 'Your most played songs this year, from ListenBrainz.',
      aboutNd: 'Your most played songs, from Navidrome\'s play counts (all time: connect ListenBrainz in Settings to make it this year\'s).',
      empty: ['Nothing on repeat yet.', 'Play some music and your most played songs will show up here.'],
      count: (n, d) => n ? `Your ${n} most played songs${d?.source === 'lb' ? ' this year' : ''}` : 'Nothing on repeat yet',
    },
  },
  cache: new Map(),          // kind -> { at, p }

  get(kind) {
    const hit = this.cache.get(kind);
    if (hit && Date.now() - hit.at < this.TTL) return hit.p;
    const p = this[kind]();
    this.cache.set(kind, { at: Date.now(), p });
    // A failure, or an answer made without the catalog (still being read), isn't kept.
    p.then((d) => { if (d.partial && this.cache.get(kind)?.p === p) this.cache.delete(kind); },
      () => { if (this.cache.get(kind)?.p === p) this.cache.delete(kind); });
    return p;
  },

  /* ---------- the four lists ---------- */
  // Navidrome leaves out an album's playCount when it is 0.
  async unplayed() {
    const all = [];
    for (let off = 0; off < 100000; off += 500) {
      const page = await albums('alphabeticalByName', 500, off);
      all.push(...page);
      if (page.length < 500) break;
    }
    return { albums: all.filter((a) => !a.playCount).sort(this.newestFirst) };
  },

  async added() {
    const since = Date.now() - 30 * this.DAY, out = [];
    for (let off = 0; off < 10000; off += 100) {
      const page = await albums('newest', 100, off);
      const fresh = page.filter((a) => a.created && Date.parse(a.created) >= since);
      out.push(...fresh);
      if (page.length < 100 || fresh.length < page.length) break;
    }
    return { albums: out.sort(this.newestFirst) };
  },
  newestFirst: (a, b) => String(b.created || '').localeCompare(String(a.created || '')),

  // Hearted songs come from Navidrome as they are now; rated ones from the Catalog (read once a week or after a scan).
  // Navidrome leaves out playCount and played for a song never played. A catalog entry without playCount comes from a
  // catalog read before 1.9.2, which didn't keep plays: left out until the catalog is read again.
  async forgotten() {
    const cut = Date.now() - 182 * this.DAY;
    const [starred, cat] = await Promise.all([
      API.call('getStarred2', {}, { cache: 2 * MIN }).then((r) => r.starred2?.song || []),
      Catalog.load() || Promise.race([Catalog.ensure().catch(() => null), sleep(10000).then(() => null)]),
    ]);
    const by = new Map();
    for (const s of cat?.rated || []) if (s.userRating >= 4 && 'playCount' in s) by.set(s.id, s);
    for (const s of starred) by.set(s.id, s);
    // A song already had from Navidrome during this visit (Subsonic songs carry isDir) is fresher than the catalog's copy.
    for (const [id, s] of by) { const live = Songs.get(id); if (live && 'isDir' in live && !('isDir' in s)) by.set(id, live); }
    const when = (s) => (s.played ? Date.parse(s.played) || 0 : 0);
    const songs = [...by.values()]
      .filter((s) => (s.starred || s.userRating >= 4) && (s.played ? when(s) < cut : !s.playCount))
      .sort((a, b) => when(a) - when(b) || String(a.artist || '').localeCompare(String(b.artist || ''))
        || String(a.album || '').localeCompare(String(b.album || '')) || (a.discNumber || 1) - (b.discNumber || 1) || (a.track || 0) - (b.track || 0));
    return { songs: register(songs), partial: !cat };
  },

  // ListenBrainz knows this year's plays; without it, Navidrome's play counts (all time) from its most played albums.
  async top() {
    if (LB.connected()) {
      const list = await Discover.topSongsWithPlays('this_year', 50, 100).catch(() => []);
      if (list.length) return { songs: list.map((x) => x.song), plays: new Map(list.map((x) => [x.song.id, x.plays])), source: 'lb' };
    }
    const fav = await albums('frequent', 40);
    const all = (await Promise.all(fav.map((a) => albumSongs(a.id).then((x) => x.songs).catch(() => [])))).flat();
    const songs = all.filter((s) => s.playCount > 0).sort((a, b) => b.playCount - a.playCount).slice(0, 50);
    return { songs, source: 'navidrome' };
  },

  /* ---------- playing ---------- */
  async play(kind, shuffle) {
    if (!this.info[kind]) return;
    const d = await this.get(kind);
    let songs = d.songs || [];
    if (d.albums) {
      const pick = (shuffle ? shuffleArr(d.albums) : d.albums).slice(0, this.ALBUMS_TO_PLAY);
      songs = (await Promise.all(pick.map((a) => albumSongs(a.id).then((x) => x.songs).catch(() => [])))).flat();
    }
    if (!songs.length) { toast(this.info[kind].empty[0]); return; }
    Player.playList(songs, 0, { shuffle: !!shuffle });
  },

  /* ---------- drawing ---------- */
  covers(d, n = 4) {
    const seen = new Set(), out = [];
    for (const x of d.albums || d.songs || []) {
      const c = x.coverArt;
      if (!c || seen.has(c)) continue;
      seen.add(c); out.push(c);
      if (out.length >= n) break;
    }
    return out;
  },
  collage(d) {
    const c = this.covers(d);
    const order = c.length === 2 ? [0, 1, 1, 0] : [0, 1, 2, 3].map((k) => k % c.length);   // two covers: corner to corner
    return c.length ? order.map((k) => `<img src="${esc(API.cover(c[k], 300))}" alt="">`).join('') : '';
  },
  size(d) { return (d.albums || d.songs || []).length; },

  // The section on the Library page: drawn at once; covers, colours and counts arrive with the data.
  section() {
    return `<section class="section smart-sec"><div class="section-head"><h2>Made from your library</h2></div>
      <div class="mixes smart-mixes">${this.KINDS.map((k) => `<a class="mix" href="#/smart/${k}" data-kind="${k}">
        <div class="mix-collage"></div>
        <span class="mix-kicker">Smart</span>
        <span class="mix-title">${esc(this.info[k].title)}</span>
        <span class="mix-sub">${esc(this.info[k].sub)}</span>
      </a>`).join('')}</div></section>`;
  },
  fillCard(main, kind) {
    return this.get(kind).then((d) => {
      const el = $(`.smart-mixes .mix[data-kind="${kind}"]`, main);
      if (!el?.isConnected) return;
      $('.mix-collage', el).innerHTML = this.collage(d);
      $('.mix-sub', el).textContent = this.info[kind].count(this.size(d), d);
      const c = this.covers(d, 1)[0];
      if (c) extractTint(API.cover(c, 300)).then((rgb) => setColour(el, rgb, 'mix'));
    }).catch(() => {});
  },
  fillCards(main) {
    // The light ones first; the most played reads many albums (or matches ListenBrainz stats) the first time.
    return Promise.all(['unplayed', 'added', 'forgotten'].map((k) => this.fillCard(main, k))).then(() => this.fillCard(main, 'top'));
  },

  // Words after the artist in each song row ("12 plays this year", "last played March 2025").
  rowNotes(box, songs, text) {
    $$('.track[data-i]', box).forEach((row) => {
      const s = songs[+row.dataset.i], sub = $('.t-sub', row);
      if (!s || !sub) return;
      const t = text(s);
      let span = $('.t-plays', sub);
      if (!t) { span?.remove(); return; }
      if (!span) { span = document.createElement('span'); span.className = 't-plays'; sub.appendChild(span); }
      span.textContent = ' · ' + t;
    });
  },
};

View.smart = async (main, params, kind) => {
  const info = Smart.info[kind];
  if (!info) {
    main.innerHTML = '<div class="empty"><h3>There is no such list</h3><p><a href="#/library">Back to the Library</a></p></div>';
    return;
  }
  const isAlbums = kind === 'unplayed' || kind === 'added';
  main.innerHTML = `<header class="detail smart-detail" data-kind="${kind}">
      <div class="art smart-art skel"></div>
      <div>
        <div class="detail-kicker">Made from your library</div>
        <h1${titleSize(info.title)}>${esc(info.title)}</h1>
        <div class="detail-meta" id="smart-meta">${esc(kind === 'top' && !LB.connected() ? info.aboutNd : info.about)}</div>
        <div class="detail-actions">
          <button class="btn btn-primary" data-act="smart-play" data-kind="${kind}">${icon('play')}Play</button>
          <button class="btn" data-act="smart-shuffle" data-kind="${kind}">${icon('shuffle')}Shuffle</button>
        </div>
      </div>
    </header>
    <div id="smart-body" class="smart-body">${isAlbums ? skeletonShelf() : '<p class="section-note smart-wait">Working it out…</p>'}</div>`;
  const d = await Smart.get(kind);
  if (UI.route.name !== 'smart' || UI.route.id !== kind) return;
  // The answer is usually ready (the Library tiles asked for it), so the list arrives while the page is still gliding
  // back to the top, and Safari stops that glide halfway: the page opened scrolled down. Jump to the top instead
  // (not when going back: then the page returns to where it was).
  const toTop = () => { if (UI.backTo) return; main.style.scrollBehavior = 'auto'; main.scrollTop = 0; main.style.scrollBehavior = ''; };
  const n = Smart.size(d), body = $('#smart-body', main), art = $('.smart-art', main);
  art.classList.remove('skel');
  art.innerHTML = Smart.collage(d);
  const about = kind === 'top' && d.source !== 'lb' ? info.aboutNd : info.about;
  const secs = (d.albums || d.songs || []).reduce((t, x) => t + (x.duration || 0), 0);
  $('#smart-meta', main).textContent = `${about} ${plural(n, isAlbums ? 'album' : 'song')}${n ? ' · ' + fmtLong(secs) : ''}.`;
  $$('[data-act^="smart-"]', main).forEach((b) => { b.disabled = !n; });
  const c = Smart.covers(d, 1)[0];
  if (c) applyTint($('.detail', main), API.cover(c, 300));
  if (!n) {
    body.innerHTML = `<div class="empty"><h3>${esc(info.empty[0])}</h3><p>${esc(info.empty[1])}</p></div>`;
    toTop();
    return;
  }
  if (isAlbums) {
    const MAX = 500;
    body.innerHTML = grid(d.albums.slice(0, MAX)) + (n > MAX ? `<p class="section-note">Showing the newest ${MAX} of ${n}.</p>` : '');
  } else {
    body.innerHTML = trackRows(d.songs, { art: true, numbers: 'index' });
    const month = (iso) => new Date(iso).toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
    if (kind === 'top' && d.plays) Smart.rowNotes(body, d.songs, (s) => d.plays.has(s.id) ? `${plural(d.plays.get(s.id), 'play')} this year` : '');
    if (kind === 'forgotten') Smart.rowNotes(body, d.songs, (s) => s.played ? `last played ${month(s.played)}` : 'never played');
  }
  window.Catalog?.paint(body);
  markPlaying();
  toTop();
};

Object.assign(actions, {
  'smart-play': (el) => Smart.play(el.dataset.kind, false),
  'smart-shuffle': (el) => Smart.play(el.dataset.kind, true),
});

{
  // The Library page: the four tiles under the links, filled once the page itself has loaded.
  const lib = View.library;
  View.library = async (main) => {
    const p = lib(main);
    const links = $('.lib-links', main);
    if (links && !$('.smart-sec', main)) links.insertAdjacentHTML('afterend', Smart.section());
    p.catch(() => {}).finally(() => { if (UI.route.name === 'library') Smart.fillCards(main); });
    return p;
  };

  // Phone back arrow: the page opens with a colour header to the top edge (like a playlist), so the arrow sits on it
  // from the start instead of the title jumping when the list arrives.
  const back = UI.backButton;
  UI.backButton = function (r, main, drawn) {
    back.call(this, r, main, drawn);
    if (r.name === 'smart' && !drawn) $('.app')?.classList.remove('back-pad');
  };

  // Right-click / long-press on a tile: Play, Shuffle, Open.
  const menuFor = contextMenuFor;
  contextMenuFor = function (target, x, y) {
    const el = target.closest?.('a.mix[href^="#/smart/"]');
    if (!el) return menuFor(target, x, y);
    const kind = el.dataset.kind;
    Menu.open(el, [
      { key: 'play', label: 'Play', icon: 'play', run: () => Smart.play(kind, false) },
      { key: 'shuffle', label: 'Shuffle', icon: 'shuffle', run: () => Smart.play(kind, true) },
      { key: 'open', label: 'Open', icon: 'playlist', run: () => { location.hash = '#/smart/' + kind; } },
    ]);
    menuAt(x, y);
    return true;
  };
}

window.Smart = Smart;
