/* Maré — 1.12: "Your history" on album and artist pages, a page for every month, the question whether your server may read the
   history, and its line in Settings. Everything comes from story.js. Loaded last. */
'use strict';

const WIDE = matchMedia('(min-width: 981px)');    // an album's coloured column stands beside its songs
const HALVES = matchMedia('(min-width: 1201px)');  // an artist's page has two halves

const Past = {
  open: null,        // the album or artist on the screen: { a, songs | albums, route, story: what the block says, or null }
  more: new Map(),   // what the "Show all" buttons of a month hold back: id -> [html]
  LEAD: 'Maré can show when you first played an album, when you played it most, and when you last did.',

  /* ---------- words ---------- */
  // Months and days as this browser writes them ("October 2026", "outubro de 2026"): all of them come from these two.
  month: (y, m, o = { month: 'long', year: 'numeric' }) => new Date(y, m - 1, 1).toLocaleDateString(undefined, o),
  day: (t, o = { day: 'numeric', month: 'long', year: 'numeric' }) => new Date(t * 1000).toLocaleDateString(undefined, o),
  short: (m) => Past.month(2000, m, { month: 'short' }).replace('.', '').slice(0, 3),
  of: (t) => { const d = new Date(t * 1000); return [d.getFullYear(), d.getMonth() + 1]; },
  // A date that opens its month; plain words when that page would have nothing to say (a play only Navidrome knows of).
  link: ([y, m], text) => (Story.months().has(`${y}/${m}`) ? `<a href="#/year/${y}/${m}">${esc(text)}</a>` : `<span>${esc(text)}</span>`),

  /* ---------- the block on an album and an artist ---------- */
  // Both are asked before their page is drawn: the rows and the line under the title say the same numbers as the block.
  album(a, songs) { return this.look({ a, songs }, () => Story.album(a, songs)); },
  artist(a, albums) { return this.look({ a, albums }, () => Story.artist(a, albums)); },
  look(page, ask) {
    this.open = { ...page, ask, route: UI.route, story: null };
    return this.open.story = this.ask(ask);
  },
  // (Whatever goes wrong in here, the album itself still opens.)
  ask(ask) { try { return Story.ready() ? ask() : null; } catch (e) { console.error(e); return null; } },
  storyOf(id) { return this.open && this.open.a.id === id ? this.open.story : null; },

  html(s, artist) {
    const line = (t) => `<p class="story-line">${t}</p>`, only = s.only;
    if (only?.kind === 'never') return line('Not played yet.');
    if (only?.kind === 'one') return line(`You played one ${artist ? 'of their songs' : 'song from it'}, on ${this.link(this.of(only.at), this.day(only.at))}.`);
    if (only) return line(`Played only in ${this.link([only.y, only.m], this.month(only.y, only.m))}: ${only.n.toLocaleString()} ${only.n === 1 ? 'song' : 'songs'}.`);
    const fact = (label, html, cls = '') => `<div${cls}><dt>${label}</dt><dd>${html}</dd></div>`, first = this.of(s.first.at);
    return `${s.back ? line(`You came back to ${artist ? 'them' : 'it'} after ${s.back} years.`) : ''}
      <dl class="story-facts">${fact('First played', this.link(first, this.month(...first)) + (s.first.sure ? '' : ' or before'))}
        ${s.most ? fact('Played most', this.link([s.most.y, s.most.m], this.month(s.most.y, s.most.m))) : ''}
        ${fact('Last played', this.link(this.of(s.last), this.day(s.last)))}
        ${s.topAlbum ? fact('Most played album', `<a class="story-album" href="#/album/${esc(s.topAlbum.id)}">${esc(s.topAlbum.name)}</a>`) : ''}
        ${fact('Songs played', s.total.toLocaleString(), ' class="story-all"')}</dl>
      ${s.years ? this.years(s.years) : ''}`;
  },
  // A column for each year, silent years too. Up to ten are all named; of more only the first, the best and the last (without
  // the best where the names would touch).
  years({ from, n }) {
    const max = Math.max(...n), best = n.indexOf(max), end = n.length - 1, far = Math.ceil(n.length / 10);
    const named = (i) => end < 10 || !i || i === end || (i === best && i >= far && end - i >= far);
    const says = (v) => (v == null ? 'not recorded' : v.toLocaleString());
    return `<div class="story-years" role="img" aria-label="Songs played per year: ${n.map((v, i) => `${from + i}, ${says(v)}`).join('; ')}">${n.map((v, i) =>
      `<span title="${from + i}: ${says(v)}${v == null ? '' : v === 1 ? ' song played' : ' songs played'}">${v ? `<i style="height:${Math.max(7, v / max * 100).toFixed(1)}%"></i>` : ''}${named(i) ? `<b>${from + i}</b>` : ''}</span>`).join('')}</div>`;
  },

  // Puts the block on the page that has just been drawn.
  show() {
    const { story, albums } = this.open, el = document.createElement('section');
    el.className = albums ? 'section story story-artist' : 'story';
    el.innerHTML = (albums ? '<div class="section-head"><h2>Your History</h2></div>' : '<h2 class="label" tabindex="-1">Your history</h2>') + this.html(story, !!albums);
    this.place(el);
    return el;
  },
  // Where it belongs at this width. It is one element that moves (a turned iPad, a narrower window).
  place(el) {
    const main = $('#main'), cols = $('.profile-cols', main), rate = $('.album-rate', main), liner = $('#liner', main);
    if (cols) cols.insertBefore(el, HALVES.matches ? cols.firstChild : null);
    else if (WIDE.matches && rate) rate.after(el);
    else if (liner) liner.before(el);
    else main.append(el);                       // a downloaded album, offline
  },
  // The history came after the page was drawn (Maré opened on this page). It is added only when nothing that can be seen moves for
  // it: in the coloured column, or further down than the screen. Otherwise the next visit shows it.
  late() {
    const o = this.open;
    if (!o || o.story || o.route !== UI.route) return;
    const main = $('#main'), box = main.getBoundingClientRect(), top = (el) => el.getBoundingClientRect().top;
    o.story = this.ask(o.ask);
    if (!o.story) return;
    const seen = $$('h1, h2, .detail-actions, .track, .album-foot, .credits-box, .liner-notes, .spec, .bio, .card', main)
      .map((el) => [el, top(el)]).filter(([, y]) => y > box.top - 60 && y < box.bottom);
    const el = this.show();
    if (seen.some(([x, y]) => Math.abs(top(x) - y) > 1)) { el.remove(); o.story = null; return; }
    if (!o.songs) return;
    // The other numbers of the page follow, each in the room it had.
    const meta = $('.sleeve-front .detail-meta', main), words = $('.meta-words', main), foot = $('.album-foot', main);
    const keep = (x, change) => { const h = x.offsetHeight; x.style.minHeight = h + 'px'; change(); return x.offsetHeight <= h; };
    if (words && !keep(meta, () => { words.outerHTML = albumMeta(o.a, o.songs); })) $('.meta-first', meta)?.remove();
    if (foot) keep(foot, () => $('.foot-last', foot)?.remove());
    $$('.track[data-song]', main).forEach((row) => {
      const n = o.story.plays.get(row.dataset.song);
      $('.t-plays', row)?.remove();
      if (n) $('.t-sub', row).insertAdjacentHTML('beforeend', `<span class="t-plays"> · ${plural(n, 'play')}</span>`);
    });
  },

  /* ---------- a month ---------- */
  // From the first month of the history to this one: these have a page to open.
  has(y, m) {
    const [fy, fm] = Story.firstMonth.split('/').map(Number), now = new Date(), at = y * 12 + m;
    return at >= fy * 12 + fm && at <= now.getFullYear() * 12 + now.getMonth() + 1;
  },
  // Your Year: its twelve columns open their months.
  columns(main) {
    const box = $('.vbars', main), y = +$('.mast-title', main)?.textContent, now = new Date();
    if (!box || !y) return;
    [...box.children].forEach((el, i) => {
      const n = $('.vbar-n', el).textContent || '0';
      if (y === now.getFullYear() && i > now.getMonth()) { $('i', el).remove(); el.removeAttribute('title'); }   // still to come
      if (!this.has(y, i + 1)) return;
      const a = document.createElement('a');
      a.className = el.className; a.title = el.title; a.href = `#/year/${y}/${i + 1}`; a.innerHTML = el.innerHTML;
      a.setAttribute('aria-label', `${this.month(y, i + 1)}, ${n} ${n === '1' ? 'play' : 'plays'}`);
      $('.vbar-l', a).textContent = this.short(i + 1);
      el.replaceWith(a);
    });
    box.classList.add('month-links');
    box.previousElementSibling.textContent += ' Choose a month to see what you played.';
  },

  async page(main, y, m) {
    const route = UI.route;
    if (!Story.ready()) {
      const wait = setTimeout(() => { if (UI.route === route) main.innerHTML = '<p class="section-note" role="status">Opening your history…</p>'; }, 400);
      const there = await Story.load();
      clearTimeout(wait);
      if (UI.route !== route) return;
      if (!there) { this.needed(main, y, m); return; }
    }
    const s = Story.month(y, m), name = this.month(y, m), now = new Date(), key = `${y}/${m}`, max = Math.max(1, ...s.year);
    const count = (n, w = 'song') => `${n.toLocaleString()} ${w}${n === 1 ? '' : 's'}`;
    const col = (n, i) => {
      const there = i + 1 === m, inner = `<i${n ? ` style="height:${(n / max * 100).toFixed(1)}%"` : ' hidden'}></i><span>${esc(this.short(i + 1))}</span>`;
      return n == null || !this.has(y, i + 1) ? `<span class="mcol${there ? ' on' : ''}">${inner}</span>`
        : `<a class="mcol${there ? ' on" aria-current="page' : ''}" href="#/year/${y}/${i + 1}" aria-label="${esc(this.month(y, i + 1))}, ${count(n, 'play')}" title="${count(n, 'play')}">${inner}</a>`;
    };
    // One size of letters for every month (the longest name of them fits), so nothing moves from one to the next.
    const longest = Math.max(...s.year.map((x, i) => this.month(y, i + 1).length));
    main.innerHTML = `<header class="month-mast" style="--letters:${longest}">
        <div><a class="month-year" href="#/year/${y}">Your ${y}</a><h1 class="cond">${esc(name)}</h1></div>
        <nav class="mcols" aria-label="Months of ${y}">${s.year.map(col).join('')}</nav>
        <div class="month-bar"></div>
        <div class="month-line">${s.total ? `<span>${count(s.total)} played${key === `${now.getFullYear()}/${now.getMonth() + 1}` ? ' so far' : ''}</span>
          <button data-act="play-month" data-id="${key}">Play this month</button>`
          : `<span>${Story.file.partial && !this.has(y, m) ? `Your history here starts in ${esc(this.month(...Story.firstMonth.split('/')))}.` : `Nothing played in ${esc(name)}.`}</span>`}</div>
      </header>`;
    if (!s.total) return;

    const albumsHere = s.albums.filter((x) => x.id).map((x) => {
      const [title, artist, coverArt] = Catalog.album(x.id);
      return albumCard({ id: x.id, name: title, artist, coverArt }).replace('<div class="card-title">', `<div class="card-when">${count(x.n)} played</div><div class="card-title">`);
    });
    const names = s.others.slice(0, 12).map(esc), left = s.others.length - names.length;
    if (left) names.push(`${left} more`);
    const also = names.length ? `<p class="also">Also played: ${names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0]}.</p>` : '';
    if (albumsHere.length || also) main.insertAdjacentHTML('beforeend', section('Albums', this.few(`month:${key}`, 'grid', albumsHere) + also));

    // The songs have to be looked up in the library, which can take a moment. What stands under them waits with them, so nothing moves.
    const [found, who] = await Promise.all([Offline.offline ? { songs: [] } : this.inLibrary(s.songs, 10), s.first.length ? Match.artists().catch(() => new Map()) : null]);
    if (UI.route !== route) return;
    if (found.songs.length) main.insertAdjacentHTML('beforeend', section('Songs', trackRows(found.songs, { art: true, numbers: 'index', plays: found.plays })));
    if (s.first.length) {
      const cover = new Map([...who.values()].map((a) => [a.id, a.coverArt]));
      main.insertAdjacentHTML('beforeend', section('First Heard This Month', this.few(`first:${key}`, 'firsts', s.first.map((x) => {
        const tag = x.artistId ? 'a' : 'div', pic = cover.get(x.artistId);
        return `<${tag} class="first"${x.artistId ? ` href="#/artist/${esc(x.artistId)}"` : ''}>${pic ? `<img loading="lazy" src="${esc(API.cover(pic, 120))}" alt="">` : '<span class="ph"></span>'}
          <span><span class="chart-title">${esc(x.artist)}</span><span class="chart-sub">${esc(this.day(x.at, { day: 'numeric', month: 'long' }))}${x.album ? `, with ${esc(x.album)}` : ''}</span></span></${tag}>`;
      }))));
    }
    markPlaying();
  },
  // The first twelve (six on phones), and a button for all of them.
  few(id, cls, list) {
    const all = list.length <= 6 || Names.open.has(id);
    if (!all) this.more.set(id, list);
    return `<div class="${cls} month-few${all ? '' : ' short'}">${(all ? list : list.slice(0, 12)).join('')}</div>${all ? ''
      : `<button class="btn month-all${list.length > 12 ? '' : ' phone'}" data-act="month-all" data-id="${esc(id)}">Show all ${list.length}</button>`}`;
  },
  // The most played songs that are in the library, up to `want`, with their plays (two spellings of one song count together).
  async inLibrary(list, want) {
    const plays = new Map(), songs = [];
    for (let i = 0; i < list.length && songs.length < want; i += want) {
      const part = list.slice(i, i + want);
      (await Match.many(part)).forEach((s, k) => { if (!s) return; if (!plays.has(s.id)) songs.push(s); plays.set(s.id, (plays.get(s.id) || 0) + part[k].n); });
    }
    return { plays, songs: songs.sort((a, b) => plays.get(b.id) - plays.get(a.id)).slice(0, want) };
  },
  // A month's page without the history: what it needs, and where that stands.
  needed(main, y, m) {
    main.innerHTML = `<a class="month-year" href="#/year/${y}">Your ${y}</a><h1 class="page-title anyname">${esc(this.month(y, m))}</h1>
      <div class="empty past-needed"><h3>Your month needs your listening history</h3><div class="past-line"></div></div>`;
    this.paint();
    Story.sync(true).then(() => this.paint());
  },

  /* ---------- the question, and the line that says what the history is doing ---------- */
  // Asked once on every device, a moment after Maré was opened, when the server can do it and nobody is busy with something else.
  busy: () => !!$('.sheet-wrap') || !$('#np').hidden || !$('#menu').hidden || Offline.offline || /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName || ''),
  async once() {
    const s = Story.status, fits = () => this.due && !store.get('storyAsked') && s.service && s.enabled && s.owner !== false && s.state === 'off' && LB.hasToken() && !this.busy();
    if (!fits() || this.asking) return;
    this.asking = true;
    const n = await this.count();
    this.asking = false;
    if (fits()) this.question(n);
  },
  // How many plays ListenBrainz has. undefined = it didn't say.
  count: () => LB.get(`user/${encodeURIComponent(LB.cfg().user)}/listen-count`).then((r) => r.payload.count).catch(() => undefined),
  async question(n) {
    store.set('storyAsked', true);
    const copy = 'ListenBrainz will prepare a copy and send you one email about it. Your ListenBrainz token goes to your own server for that download and isn\'t kept there.';
    const yes = await Sheet.open({ title: 'Your listening history', ok: 'Read my history', cancel: 'Not now', onOk: () => Story.start(), body: `<p class="sheet-lead">${this.LEAD}
        For that, your server copies your listening history from ListenBrainz and keeps it up to date. Only you can open it.</p>
      ${n > 10000 ? `<p>${copy}</p>` : n === undefined ? `<p>If you have more than 10,000 plays: ${copy}</p>` : ''}<p>You can stop this and delete the history in Settings.</p>` });
    if (yes) this.wait();
  },
  wait() {
    store.set('storyWait', true);                  // this device says when it is ready, even when Maré was closed meanwhile
    toast('Reading your history. Maré will tell you when it is ready.', 4000);
    this.news();
  },
  news() {
    if (!store.get('storyWait') || !(Story.ready() || Story.status.state === 'failed')) return;
    store.del('storyWait');
    setTimeout(() => toast(Story.ready() ? 'Your history is ready. Open any album.' : 'Your history couldn\'t be read. Settings says why.', 5000), 600);
  },
  // LB disconnect (discover.js): true = the server forgets the history too.
  leaving: () => Sheet.open({ title: 'Listening history', body: '<p>Also stop and delete the history on your server?</p>', ok: 'Stop and delete', cancel: 'Keep it', danger: true }).then(Boolean),

  // [what is said, small print, buttons]
  line() {
    const s = Story.status, n = (x) => x.toLocaleString(), btn = (act, text, cls = '') => `<button class="btn${cls}" data-act="${act}">${text}</button>`;
    const read = btn('story-read', 'Read my history', ' btn-primary'), again = btn('story-again', 'Try again'), stop = btn('story-stop', 'Stop'), del = btn('story-delete', 'Stop and delete', ' btn-ghost');
    if (s.service === false || s.enabled === false) return ['Not available on this server.'];
    if (s.service == null) return [Story.looking ? 'Asking your server…' : 'Your server isn\'t answering just now.'];
    if (s.owner === false) return ['Another user of this server keeps their history here.', '', s.admin ? del : ''];
    if (s.state === 'off') return LB.hasToken() ? [`${this.LEAD} Your server copies that from ListenBrainz.`, '', read] : ['Connect ListenBrainz with your token first.', '', btn('lb-connect', 'Connect')];
    if (s.state === 'reading') return [s.count ? `Reading: ${n(s.done)} of ${n(s.count)} plays.` : 'Reading your history…', s.note, stop];
    if (s.state === 'waiting') {
      return s.need === 'export' && !store.get('story.export') ? ['ListenBrainz is preparing a copy of your history. Another device asked for it, and it carries on when you open Maré there.', s.note, btn('story-here', 'Carry on here') + stop]
        : ['ListenBrainz is preparing a copy of your history. You can close Maré; it carries on when you open it again.', s.note, stop];
    }
    if (s.state === 'failed') return [s.note || 'Your history couldn\'t be read.', '', again + del];
    const at = new Date(s.at * 1000), day = (d) => d.toDateString(), when = day(at) === day(new Date()) ? 'today' : day(at) === day(new Date(Date.now() - DAY)) ? 'yesterday' : this.day(s.at, { day: 'numeric', month: 'long' });
    return [`${s.partial ? `The newest ${n(s.count)} plays` : `${n(s.count)} ${s.count === 1 ? 'play' : 'plays'}`}, since ${this.month(...this.of(s.oldest))}.`,
      `Last read ${when} at ${at.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}.${s.note ? ` ${s.note}` : ''}`, (s.need === 'export' ? again : '') + del];
  },
  // Draws it where it stands: in Settings, or on a month's page that needs the history.
  paint() {
    const box = $('#main .past-line');
    if (!box) return;
    if (box.closest('.past-needed') && Story.ready()) { UI.render(); return; }
    const [text, small, acts] = this.line(), html = `<div class="past-words"><p>${esc(text)}</p>${small ? `<p class="past-small">${esc(small)}</p>` : ''}</div>${acts ? `<div class="set-actions">${acts}</div>` : ''}`;
    if (this.drawn === html && box.firstChild) return;            // the button under the finger stays the same one
    // What is seen stays where it is when the line above it gets longer; and the keyboard stays on the line's button.
    const main = $('#main'), above = box.getBoundingClientRect().bottom < main.getBoundingClientRect().top, h = main.scrollHeight, had = box.contains(document.activeElement);
    box.innerHTML = this.drawn = html;
    if (above) { main.style.scrollBehavior = 'auto'; main.scrollTop += main.scrollHeight - h; main.style.scrollBehavior = ''; }
    if (had) $('button', box)?.focus({ preventScroll: true });
    this.follow();
  },
  // While the server is busy with it, the line follows every 5 seconds, as long as somebody can see it.
  follow() {
    clearTimeout(this.timer);
    if (!/^(reading|waiting)$/.test(Story.status.state)) return;
    this.timer = setTimeout(() => {
      if (!$('#main .past-line')) return;
      if (!document.hidden) Story.sync(true);
      this.follow();
    }, 5000);
  },
};

/* ================= Hooks into the app ================= */

{
  const orig = View.year;
  View.year = async (main, params, id) => {
    const [, y, m] = /^(\d{4})\/(\d{1,2})$/.exec(id || '') || [];
    if (m > 0 && m < 13) { await Past.page(main, +y, +m); return; }
    const route = UI.route;
    await orig(main, params, id && id.split('/')[0]);
    if (UI.route === route && Story.ready()) Past.columns(main);
  };
}

{
  const orig = View.settings;
  View.settings = async (main, ...rest) => {
    const route = UI.route;
    await orig(main, ...rest);
    const lb = $('[data-act="lb-connect"]', main)?.closest('.set-row');
    if (!lb || UI.route !== route) return;
    lb.insertAdjacentHTML('afterend', '<div class="set-row past-row"><h3>Listening history</h3><div class="past-line"></div></div>');
    const asked = Story.sync(true);
    Past.paint();
    asked.then(() => Past.paint());
  };
}

{
  const on = Discover.onStart;
  Discover.onStart = () => { on(); setTimeout(() => { Past.due = true; Past.once(); }, 4000); };
  // Something about the history changed: it was opened, read, stopped, or the server said what it is doing.
  window.addEventListener('story', () => { Past.news(); Past.paint(); Past.late(); Past.once(); });
  const move = () => { const el = $('#main .story'); if (el) Past.place(el); };
  WIDE.addListener(move); HALVES.addListener(move);              // (addEventListener for these came with Safari 14)
}

Object.assign(actions, {
  // From an album's title to its history, further down on a phone.
  'to-story': () => {
    const main = $('#main'), el = $('.story', main);
    main.scrollTop += el.getBoundingClientRect().top - main.getBoundingClientRect().top - 16;
    $('h2', el).focus({ preventScroll: true });
  },
  'play-month': async (el) => {
    toast('Finding that month\'s songs in your library…');
    const { songs } = await Past.inLibrary(Story.month(...el.dataset.id.split('/').map(Number)).songs, 60);
    if (songs.length) Player.playList(songs, 0, { shuffle: false });
    else toast('None of that month\'s songs are in your library');
  },
  'month-all': (el) => {
    const { id } = el.dataset, box = el.previousElementSibling, held = [...box.children].findIndex((x) => !x.offsetHeight), n = held < 0 ? box.children.length : held;
    Names.open.add(id);
    box.classList.remove('short');
    box.insertAdjacentHTML('beforeend', Past.more.get(id).slice(box.children.length).join(''));
    el.remove();
    Catalog.paint();
    box.children[n].focus({ preventScroll: true });
  },
  'story-read': async () => Past.question(await Past.count()),
  'story-here': () => Story.start(),
  'story-again': async () => { await Story.again(); Past.wait(); },
  'story-stop': async () => { await Story.stop(); store.del('storyWait'); toast('Stopped. Your server kept nothing.'); },
  'story-delete': () => Sheet.open({ title: 'Listening history', ok: 'Stop and delete', cancel: 'Cancel', danger: true,
    body: '<p>Stop and delete your listening history from your server? Your plays stay at ListenBrainz.</p>', onOk: () => Story.stop() })
    .then((yes) => { if (yes) { store.del('storyWait'); toast('Your history was deleted from your server.'); } }),
});
window.Past = Past;
