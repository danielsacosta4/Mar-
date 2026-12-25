/* Throw-away drawing: Your Year's columns as links, the month page, the question, the Settings line. */
'use strict';
window.MARE_VERSION = '1.12.0';
const OutThere = [['Lena Ostrow', 'Night Bus Home'], ['Grupo Maresia', 'Ao Vivo em Braga'], ['DJ Corvin', 'Warehouse Tape 4'], ['Sister Lowell', 'Hymns for the Late Shift']];
const longMonth = (m) => new Date(2000, m - 1, 1).toLocaleDateString(undefined, { month: 'long' });
{
  const orig = View.year;
  View.year = async (main, params, id) => {
    if (id && id.includes('/')) return monthPage(main, ...id.split('/').map(Number));
    await orig(main, params, id);
    const y = +(id || $('.mast-title', main)?.textContent), box = $$('.vbars', main)[0];
    if (!box) return;
    box.classList.add('month-links');
    $$('.vbar', box).forEach((el, i) => {
      const n = $('.vbar-n', el).textContent || '0';
      const a = document.createElement('a');
      a.className = el.className; a.href = `#/year/${y}/${i + 1}`; a.innerHTML = el.innerHTML; $('.vbar-l', a).textContent = MONTHS[i].replace('.', '').slice(0, 3);
      a.setAttribute('aria-label', `${longMonth(i + 1)} ${y}, ${n} plays`);
      el.replaceWith(a);
    });
    const note = box.previousElementSibling;
    note.textContent += ' Choose a month to see what you played.';
  };
}
async function monthPage(main, y, m) {
  const s = await Listens.year(y), name = longMonth(m), max = Math.max(...s.months);
  const from = new Date(y, m - 1, 1) / 1000, to = new Date(y, m, 1) / 1000, all = [];
  await Listens.each(from, to, (p) => all.push(...p));
  const al = {}, so = {}, first = {};
  all.forEach((l) => { const t = l.track_metadata, k = t.artist_name + '\u0001' + t.release_name, q = t.artist_name + '\u0001' + t.track_name;
    al[k] = (al[k] || 0) + 1; so[q] = (so[q] || 0) + 1;
    if (!first[t.artist_name] || first[t.artist_name].at > l.listened_at) first[t.artist_name] = { at: l.listened_at, rel: t.release_name }; });
  const albums = await matchAlbums(topOf(al, 40), 40);
  const top = topOf(so, 10), songs = await Match.many(top.map(([k]) => { const { artist, name: title } = splitKey(k); return { artist, title }; }));
  const plays = new Map(); songs.forEach((x, i) => x && plays.set(x.id, top[i][1]));
  const list = songs.filter(Boolean);
  const NEW = ['Inês Falk', 'Anna Lindqvist Trio', 'Halden', 'Palmares', 'Duarte & Lis', 'Oku Senda'];
  const firsts = (await Promise.all(NEW.map(async (n) => ({ n, a: await Match.artist(n), ...first[n] })))).filter((x) => x.a).sort((a, b) => a.at - b.at);
  const card = (x) => albumCard(x.album).replace('<div class="card-title">', `<div class="card-when">${plural(x.plays, 'song')} played</div><div class="card-title">`);
  const more = albums.slice(12), now = new Date(), isNow = y === now.getFullYear() && m === now.getMonth() + 1;
  const listed = (a) => a.length < 2 ? a.join('') : `${a.slice(0, -1).join(', ')} and ${a[a.length - 1]}`;
  main.innerHTML = `
    <header class="month-mast">
      <div><a class="month-year" href="#/year/${y}">Your ${y}</a><h1 class="cond">${esc(name)}</h1></div>
      <nav class="mcols" aria-label="Months of ${y}">${s.months.map((n, i) => `<a class="mcol${i + 1 === m ? ' on' : ''}" href="#/year/${y}/${i + 1}" aria-label="${longMonth(i + 1)} ${y}, ${plural(n, 'play')}"${i + 1 === m ? ' aria-current="page"' : ''}><b>${n}</b><i style="height:${(n / max) * 100}%"></i><span>${esc(MONTHS[i].replace('.', '').slice(0, 3))}</span></a>`).join('')}</nav>
      <div class="month-bar"></div>
      <div class="month-line"><span>${plural(all.length, 'song')} played${isNow ? ' so far' : ''}</span><a href="#" data-act="play-list" data-list="${newList(list)}">Play this month</a></div>
    </header>
    <section class="section"><div class="section-head"><h2>Albums</h2></div><div class="grid month-grid${albums.length > 6 ? ' short' : ''}">${albums.slice(0, 12).map(card).join('')}</div>
      <button class="btn month-all">Show all ${albums.length}</button>
      ${more.length ? `<p class="also rest">Also played: ${listed(more.map((x) => `<a href="#/album/${esc(x.album.id)}">${esc(x.album.name)}</a>`))}.</p>` : ''}
      ${isNow ? '' : `<p class="also">Played, but not in your library: ${OutThere.map(([a, r]) => `<em>${esc(r)}</em> by ${esc(a)}`).join(', ')}.</p>`}</section>
    <section class="section"><div class="section-head"><h2>Songs</h2></div>${trackRows(list, { art: true, numbers: 'index', plays })}</section>
    ${isNow ? '' : `<section class="section"><div class="section-head"><h2>First Heard This Month</h2></div><div class="firsts">${firsts.map((x) => `<a class="first" href="#/artist/${esc(x.a.id)}"><img src="${esc(API.cover(x.a.coverArt, 120))}" alt=""><span><span class="chart-title">${esc(x.n)}</span><span class="chart-sub">${esc(new Date(x.at * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'long' }))}, with ${esc(x.rel)}</span></span></a>`).join('')}</div></section>`}`;
  Catalog.paint?.();
}

/* The question asked once. big: more than 10,000 plays (ListenBrainz makes a file of them and sends an e-mail). */
function storySheet(big) {
  const wrap = document.createElement('div');
  wrap.className = 'sheet-wrap';
  wrap.innerHTML = `<div class="sheet story-sheet" role="dialog" aria-modal="true" aria-labelledby="st-h">
      <h2 id="st-h">Your listening history</h2>
      <p class="sheet-lead">Maré can show when you first played an album, when you played it most, and when you last did.</p>
      <p>For that, your Maré server reads your ListenBrainz history once and keeps it up to date for all your devices. Only you can open it.</p>
      ${big ? '<p>You have more than 10,000 plays, so ListenBrainz first packs them into a file and sends you one e-mail about it. Your server uses your ListenBrainz token for this once and doesn\u2019t keep it.</p>' : ''}
      <p class="sheet-hint">You can stop this and delete the history in Settings.</p>
      <div class="sheet-actions"><button type="button" class="btn btn-ghost">Not now</button><button class="btn btn-primary">Read my history</button></div>
    </div>`;
  document.body.appendChild(wrap);
}
const STORY = {
  reading: ['<b>Reading: 3,000 of 8,412 plays.</b> Your Maré server does this once, by itself. You can close this page.', '<button class="btn">Stop</button>'],
  kept: ['<b>8,412 plays, since March 2019.</b> Kept on your Maré server for all your devices. Last read today at 18:40.', '<button class="btn">Stop and delete</button>'],
  failed: ['<b>Not read yet.</b> ListenBrainz stopped answering after 3,000 of 8,412 plays. Your server tries again every hour.', '<button class="btn">Try again</button>'],
};
function storyRow(state) {
  $$('.story-row').forEach((e) => e.remove());
  const at = $('.geo-line').closest('.set-row');
  at.insertAdjacentHTML('beforebegin', `<div class="set-row story-row${state === 'failed' ? ' bad' : ''}"><div><h3>Listening history</h3><p>${STORY[state][0]}</p></div><div class="set-actions">${STORY[state][1]}</div></div>`);
}
