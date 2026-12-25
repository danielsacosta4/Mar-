/* Maré — Round 3: quality badges, playlist editing, drag to reorder, downloads, big-library speed. Loaded last. */
'use strict';

Object.assign(STROKE, {
  download: '<path d="M12 4v11"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  grip: '<path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01" stroke-width="3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13 7 4 4"/>',
  cloudOff: '<path d="m3 3 18 18"/><path d="M17.5 17.5H7a4.5 4.5 0 0 1-1.1-8.9M9.5 5.6A6 6 0 0 1 19 10a4 4 0 0 1 1.7 6.9"/>',
});

/* ================= Sheets (dialogs) ================= */

const Sheet = {
  open({ title, body = '', ok = 'OK', cancel = 'Cancel', danger = false, input, onOk }) {
    return new Promise((resolve) => {
      const wrap = document.createElement('div');
      wrap.className = 'sheet-wrap';
      wrap.innerHTML = `<form class="sheet" role="dialog" aria-modal="true">
          <h2>${esc(title)}</h2>${body}
          ${input ? `<label>${esc(input.label)}<input name="v" value="${esc(input.value || '')}" placeholder="${esc(input.placeholder || '')}" autocomplete="off"></label>` : ''}
          <p class="sheet-error" role="alert"></p>
          <div class="sheet-actions"><button type="button" class="btn btn-ghost" data-close>${esc(cancel)}</button>
          <button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" type="submit">${esc(ok)}</button></div></form>`;
      const from = document.activeElement;
      document.body.appendChild(wrap);
      UI.block();
      const f = $('form', wrap);
      const done = (v) => { wrap.remove(); UI.block(); if (from && from.isConnected) from.focus({ preventScroll: true }); resolve(v); };
      $('[data-close]', wrap).onclick = () => done(null);
      wrap.addEventListener('click', (e) => { if (e.target === wrap) done(null); });
      wrap.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); done(null); } });
      f.onsubmit = async (e) => {
        e.preventDefault();
        const v = input ? f.v.value.trim() : true;
        if (input && !v) { $('.sheet-error', f).textContent = `${input.label} can't be empty.`; return; }
        if (onOk) {
          const btn = $('button[type="submit"]', f); btn.disabled = true;
          try { await onOk(v); } catch (err) { $('.sheet-error', f).textContent = err.message; btn.disabled = false; return; }
        }
        done(v);
      };
      // Focus at once, inside the tap: iOS only opens the keyboard for a focus that happens during the tap itself.
      const first = input ? f.v : $('button[type="submit"]', f);
      try { first.focus({ preventScroll: true }); } catch { first.focus(); }
      setTimeout(() => { if (document.activeElement !== first) first.focus(); }, 30);
      wrap._form = f; wrap._done = done;   // always close a sheet with this: it frees the page under it
    });
  },
};

/* ================= Quality badges ================= */

const LOSSLESS = new Set(['flac', 'alac', 'wav', 'aif', 'aiff', 'ape', 'wv', 'dsf', 'dff', 'tta']);
function qualityOf(s) {
  if (!s) return null;
  const suf = String(s.suffix || '').toLowerCase();
  const lossless = LOSSLESS.has(suf) || (suf === 'm4a' && s.bitDepth > 0 && s.bitRate > 500);
  const sr = s.samplingRate || 0, bd = s.bitDepth || 0;
  const fmt = suf === 'm4a' && lossless ? 'ALAC' : suf.toUpperCase();
  const detail = [fmt, bd && sr ? `${bd}-bit/${+(sr / 1000).toFixed(1)} kHz` : sr ? `${+(sr / 1000).toFixed(1)} kHz` : '', s.bitRate ? `${s.bitRate.toLocaleString()} kbps` : '']
    .filter(Boolean).join(' · ');
  if (lossless && (bd > 16 || sr > 48000)) return { label: 'Hi-Res Lossless', cls: 'hires', detail };
  if (lossless) return { label: 'Lossless', cls: 'lossless', detail };
  return { label: s.bitRate ? `${fmt} ${s.bitRate}` : fmt, cls: 'lossy', detail };
}
const badgeInner = (q) => `${q.cls !== 'lossy' ? '<svg viewBox="0 0 16 10" aria-hidden="true"><path d="M1 5h2M4 2v6M7 3.5v3M10 1v8M13 3v4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none"/></svg>' : ''}${esc(q.label)}`;
const badge = (q, extra = '') => q ? `<span class="qbadge ${q.cls}"${extra}>${badgeInner(q)}</span>` : '';

function albumQuality(songs) {
  const qs = songs.map(qualityOf).filter(Boolean);
  if (!qs.length) return null;
  if (qs.some((q) => q.cls === 'hires')) return { ...qs.find((q) => q.cls === 'hires'), label: 'Hi-Res Lossless' };
  if (qs.every((q) => q.cls === 'lossless')) return qs[0];
  return null;
}

// What you're hearing, in the player bar and Now Playing: "FLAC 24/96", or "Opus 128 · from FLAC 24/96" when converting.
const fileLabel = (s) => {
  const fmt = String(s.suffix || '').toUpperCase();
  if (s.bitDepth && s.samplingRate) return `${fmt} ${s.bitDepth}/${+(s.samplingRate / 1000).toFixed(1)}`;
  return s.bitRate ? `${fmt} ${s.bitRate}` : fmt;
};
const Quality = {
  sync(s) {
    const q = qualityOf(s);
    const spec = qualitySpec(Prefs.get('quality'));
    const offline = s && Offline.hasSong(s.id);
    // Phone playback: the song may be playing from a small copy saved on the device; say so.
    const a = Player.audio, copy = !!s && a._song === s && !!a._local && !offline;
    const cspec = copy ? Ahead.spec() : spec;
    const conv = copy ? !!cspec : !!s && Player.transcodes(s);
    $$('.np-quality, .p-quality').forEach((el) => {
      if (!q) { el.hidden = true; return; }
      el.hidden = false;
      const base = el.classList.contains('np-quality') ? 'np-quality' : 'p-quality';
      el.className = `${base} qbadge ${conv ? 'lossy conv' : q.cls}`;
      el.innerHTML = conv ? esc(`${specName(cspec)} · from ${fileLabel(s)}${copy ? ' · on this device' : ''}`) : `${badgeInner({ ...q, label: fileLabel(s) })}${offline ? ' · downloaded' : ''}`;
      el.title = conv ? `Converted to ${specName(cspec)} kbps from the original (${q.detail}). Click to change.` : `${q.detail}. Click to change the streaming quality.`;
    });
  },
  // Phone playback quality (iPhone / iPad), from the player's label or Settings. The copies were made at the old quality:
  // the playing song moves to the live stream at the same point FIRST, then the copies go (a copy pulled away while an
  // iPhone is still reading it piece by piece is heard as a stumble or a stop).
  async setPhone(k) {
    const now = Prefs.get('phoneQuality') || 'opus128';
    if (k === now) return;
    const a = Player.audio, cur = Player.current(), onCopy = !!cur && a._local && !Offline.hasSong(cur.id);
    Prefs.set('phoneQuality', k);
    const gone = Ahead.clear();   // forgets the list at once (so the moves below stream live); the files go meanwhile
    if (k === 'original') Player.setQuality('original');   // "live" means the files as they are
    else if (onCopy) Player.setQuality(Prefs.get('quality'));
    await gone; store.set('aheadTag', Ahead.tag());
    Ahead.run();
    toast(k === 'original' ? 'Streaming the original files live' : `Songs are saved on the phone as ${specName(qualitySpec(k))} kbps`);
    Quality.sync(Player.current());
  },
  // Quick picker; changing it applies to the song that's playing straight away.
  pick(anchor) {
    const s = Player.current();
    // iPhone / iPad with songs saved ahead: what you hear is the saved copy, so that is the quality to choose here
    // (the streaming quality below would only change the first seconds of the first song).
    if (Player.volLocked && Offline.supported && Ahead.on()) {
      const now = Prefs.get('phoneQuality') || 'opus128';
      const list = [['opus128', CAN_OPUS ? 'Opus 128 kbps' : 'MP3 320 kbps'], ...(CAN_OPUS ? [['high', 'MP3 320 kbps']] : []),
        ['original', `Original, streamed live${s ? ` (${fileLabel(s)})` : ''}`]];
      const ticked = list.some(([k]) => k === now) ? now : 'opus128';
      Menu.open(anchor, list.map(([k, l]) => ({ key: 'pq-' + k, label: `${k === ticked ? '✓ ' : '\u2003 '}${l}`, run: () => this.setPhone(k) })));
      return;
    }
    const cur = Prefs.get('quality');
    const opts = [['original', `Original${s ? ` (${fileLabel(s)})` : ''}`], ['opus128', 'Opus 128 kbps'], ['opus96', 'Opus 96 kbps'],
      ['high', 'MP3 320 kbps'], ['normal', 'MP3 192 kbps'], ['low', 'MP3 128 kbps']];
    Menu.open(anchor, opts.map(([k, l]) => ({ key: 'q-' + k, label: `${k === cur ? '✓ ' : '\u2003 '}${l}`, run: () => {
      Player.setQuality(k);
      toast(k === 'original' ? 'Playing the original files' : `Streaming as ${specName(qualitySpec(k))} kbps`);
    } })));
  },
};

/* ================= Playlists ================= */

const Playlists = {
  async mine() {
    const r = await API.call('getPlaylists', {}, { cache: MIN });
    return (r.playlists?.playlist || []).filter((p) => p.owner === API.user && !p.readonly);
  },
  refresh() { API.bust(); UI.loadSidebarPlaylists(); },

  async create(name, songIds = []) {
    const r = await API.call('createPlaylist', { name, songId: songIds });
    this.refresh();
    return r.playlist;
  },

  async addTo(songs) {
    songs = (Array.isArray(songs) ? songs : [songs]).filter(Boolean);
    if (!songs.length) return;
    const list = await this.mine();
    const n = songs.length === 1 ? `“${songs[0].title}”` : plural(songs.length, 'song');
    const body = `<p>Add ${esc(n)} to:</p><div class="pl-pick">
      <button type="button" class="pl-opt pl-new" data-new>${icon('plus')}<span>New Playlist…</span></button>
      ${list.map((p) => `<button type="button" class="pl-opt" data-pl="${esc(p.id)}">${p.coverArt ? `<img src="${esc(API.cover(p.coverArt, 80))}" alt="">` : `<span class="pl-ph">${icon('playlist')}</span>`}<span>${esc(p.name)}<small>${plural(p.songCount || 0, 'song')}</small></span></button>`).join('')}
    </div>`;
    const sheet = Sheet.open({ title: 'Add to Playlist', body, ok: 'Done', cancel: 'Cancel' });
    const wrap = $$('.sheet-wrap').pop();
    $('button[type="submit"]', wrap).hidden = true;
    wrap.addEventListener('click', async (e) => {
      const b = e.target.closest('[data-pl], [data-new]');
      if (!b) return;
      wrap._done(null);
      try {
        if (b.dataset.new !== undefined) {
          const name = await Sheet.open({ title: 'New Playlist', input: { label: 'Name', placeholder: 'My playlist' }, ok: 'Create',
            onOk: (v) => this.create(v, songs.map((s) => s.id)) });
          if (name) toast(`Created “${name}”`);
        } else {
          // Skip songs the playlist already has (and repeats within the selection).
          const name = list.find((p) => p.id === b.dataset.pl)?.name || 'playlist';
          const have = new Set(((await API.call('getPlaylist', { id: b.dataset.pl })).playlist?.entry || []).map((e) => e.id));
          const fresh = songs.filter((s) => !have.has(s.id) && have.add(s.id));
          const dup = songs.length - fresh.length;
          if (!fresh.length) { toast(songs.length === 1 ? `“${songs[0].title}” is already in ${name}` : `Those songs are already in ${name}`); return; }
          await API.call('updatePlaylist', { playlistId: b.dataset.pl, songIdToAdd: fresh.map((s) => s.id) });
          this.refresh();
          toast(dup ? `Added ${plural(fresh.length, 'song')} to ${name}. ${dup} already there.` : `Added to ${name}`);
        }
      } catch (err) { toast(err.message); }
    });
    return sheet;
  },

  async rename(p) {
    const name = await Sheet.open({ title: 'Rename Playlist', input: { label: 'Name', value: p.name }, ok: 'Rename',
      onOk: (v) => API.call('updatePlaylist', { playlistId: p.id, name: v }) });
    if (name) { this.refresh(); toast('Playlist renamed'); UI.render(); }
  },

  async remove(p) {
    const ok = await Sheet.open({ title: `Delete “${p.name}”?`, body: '<p>The playlist is deleted from Navidrome. The songs stay in your library.</p>',
      ok: 'Delete', danger: true, onOk: () => API.call('deletePlaylist', { id: p.id }) });
    if (ok) { this.refresh(); toast('Playlist deleted'); location.hash = '#/playlists'; }
  },

  async setOrder(id, songIds) {
    await API.call('createPlaylist', { playlistId: id, songId: songIds });
    API.bust();
  },

  async removeIndex(id, i) {
    await API.call('updatePlaylist', { playlistId: id, songIndexToRemove: i });
    this.refresh();
  },
};

/* ================= Drag to reorder ================= */

function sortable(container, { item, handle, scroller, canDrop = () => true, onDrop }) {
  // iOS: keep a finger on the grip from scrolling the page instead of dragging the row.
  container.addEventListener('touchstart', (e) => { if (e.target.closest(handle)) e.preventDefault(); }, { passive: false });
  container.addEventListener('pointerdown', (e) => {
    const h = e.target.closest(handle);
    if (!h || !container.contains(h) || e.button > 0) return;
    const el = h.closest(item);
    const items = $$(item, container);
    const from = items.indexOf(el);
    if (from < 0) return;
    e.preventDefault();
    const sc = scroller || container;
    const rects = items.map((x) => x.getBoundingClientRect());
    const startY = e.clientY, startScroll = sc.scrollTop, hgt = rects[from].height;
    let to = from, lastY = e.clientY, raf = 0;
    UI.dragging = true;
    el.classList.add('dragging');
    container.classList.add('is-sorting');
    h.setPointerCapture(e.pointerId);
    const update = () => {
      const dScroll = sc.scrollTop - startScroll;
      const dy = lastY - startY + dScroll;
      el.style.transform = `translateY(${dy}px)`;
      // Positions are compared in the coordinates of the drag start, with scrolling folded into dy.
      const y = rects[from].top + hgt / 2 + dy;
      let t = 0;
      rects.forEach((r, i) => { if (i !== from && r.top + r.height / 2 < y) t++; });
      while (t !== from && !canDrop(t) && t < items.length - 1) t++;
      to = canDrop(t) ? t : from;
      items.forEach((x, i) => {
        if (i === from) return;
        let shift = 0;
        if (from < to && i > from && i <= to) shift = -hgt;
        if (from > to && i >= to && i < from) shift = hgt;
        x.style.transform = shift ? `translateY(${shift}px)` : '';
      });
    };
    const autoScroll = () => {
      const r = sc.getBoundingClientRect();
      const edge = 60;
      if (lastY < r.top + edge) sc.scrollTop -= 12; else if (lastY > r.bottom - edge) sc.scrollTop += 12;
      update();
      raf = requestAnimationFrame(autoScroll);
    };
    raf = requestAnimationFrame(autoScroll);
    const move = (ev) => { lastY = ev.clientY; };
    const up = () => {
      cancelAnimationFrame(raf);
      h.removeEventListener('pointermove', move);
      h.removeEventListener('pointerup', up);
      h.removeEventListener('pointercancel', up);
      items.forEach((x) => { x.style.transform = ''; });
      el.classList.remove('dragging');
      container.classList.remove('is-sorting');
      UI.dragging = false;
      // The release would otherwise count as a click on the row (play / jump).
      if (Math.abs(lastY - startY) > 4) {
        const stop = (ce) => { ce.stopPropagation(); ce.preventDefault(); };
        window.addEventListener('click', stop, { capture: true, once: true });
        setTimeout(() => window.removeEventListener('click', stop, { capture: true }), 300);
      }
      if (to !== from) onDrop(from, to);
    };
    h.addEventListener('pointermove', move);
    h.addEventListener('pointerup', up);
    h.addEventListener('pointercancel', up);
  });
}

/* ================= Offline downloads ================= */

const AUDIO_CACHE = 'mare-audio', ART_CACHE = 'mare-art';
const Offline = {
  offline: false,
  supported: 'serviceWorker' in navigator && window.isSecureContext && 'caches' in window,
  jobs: new Map(),

  // Read once and kept in memory: this is asked several times a second while playing (it used to parse the whole index each time).
  db() { return (this._db ||= store.get('downloads') || { items: {}, songs: {} }); },
  save(d) { this._db = d; store.set('downloads', d); },
  // Local copy to play instead of streaming: a download, or (only when the server can't be reached) a song saved ahead.
  // These URLs are answered by the service worker; online streams no longer pass through it at all.
  localUrl(id) {
    if (!navigator.serviceWorker?.controller) return '';
    if (this.hasSong(id)) return `/offline/song/${encodeURIComponent(id)}`;
    // …or, on iPhone / iPad, whenever the copy is complete ("phone playback", see Ahead).
    if ((this.offline || navigator.onLine === false || window.Ahead?.phone()) && window.Ahead?.has(id)) return `/ahead/${encodeURIComponent(id)}`;
    return '';
  },
  has(key) { return !!this.db().items[key]; },
  hasSong(id) { return !!this.db().songs[id]; },
  count() { return Object.keys(this.db().items).length; },
  songs() { return register(Object.values(this.db().songs)); },

  // A song file that came in whole: not an error message (Navidrome answers those with "200 OK" too), not cut short.
  async sound(s, r, blob, q) {
    const type = r.headers.get('Content-Type') || '';
    if (!blob.size || /json|xml|text|html/i.test(type)) return false;
    if (!q || !Player.transcodesTo(s, q)) return !s.size || blob.size >= s.size * 0.97;   // the file itself (a little room for edited tags)
    return Ahead.whole(s, blob, q);
  },
  // A stored song turned out to be missing or unreadable: no longer offered, and its album says "Get the rest".
  forget(id) {
    const d = this.db();
    delete d.songs[id];
    for (const [key, it] of Object.entries(d.items)) if (it.songIds.includes(id)) { it.partial = true; setTimeout(() => this.paint(key)); }
    this.save(d);
    caches.open(AUDIO_CACHE).then((c) => c.delete(`/offline/song/${id}`)).catch(() => {});
  },

  slim(s) {
    const keep = ['id', 'title', 'artist', 'artistId', 'album', 'albumId', 'coverArt', 'duration', 'track', 'discNumber', 'year', 'genre', 'suffix', 'bitRate', 'bitDepth', 'samplingRate', 'replayGain', 'starred'];
    return Object.fromEntries(keep.filter((k) => s[k] != null).map((k) => [k, s[k]]));
  },

  async register() {
    if (!this.supported) return;
    try { await navigator.serviceWorker.register('sw.js'); } catch { /* ignore */ }
  },

  async download(kind, id) {
    if (!this.supported) {
      Sheet.open({ title: 'Downloads need the secure address', body: '<p>Open Maré through its HTTPS address (the one you set up in NPMplus) to download music for offline listening. Browsers only allow offline storage on secure sites.</p>', ok: 'OK', cancel: 'Close' });
      return;
    }
    const key = `${kind}:${id}`;
    if (this.jobs.has(key)) { toast('Already downloading'); return; }
    this.jobs.set(key, { done: 0, total: 0, bytes: 0 });
    this.paint(key);
    toast('Starting download…');
    let name, artist = '', coverArt, songs;
    if (kind === 'album') { const r = await albumSongs(id); name = r.album.name; artist = r.album.artist; coverArt = r.album.coverArt; songs = r.songs; }
    else if (kind === 'playlist') { const r = await API.call('getPlaylist', { id }); name = r.playlist.name; coverArt = r.playlist.coverArt; songs = register(r.playlist.entry || []); }
    else { this.jobs.delete(key); return; }
    if (!songs.length) { this.jobs.delete(key); this.paint(key); return; }
    toast(`Downloading ${name} · ${songs.length} song${songs.length === 1 ? '' : 's'}. You can keep browsing.`);
    // Ask to keep the storage, but don't wait for the answer: Firefox shows a question for it, and until it was
    // answered the download sat on "Starting…".
    try { navigator.storage?.persist?.().catch(() => {}); } catch { /* ignore */ }
    const job = { done: 0, total: songs.length, bytes: 0 };
    this.jobs.set(key, job);
    this.paint(key);
    const dq = qualitySpec(Prefs.get('dlQuality'));
    const audio = await caches.open(AUDIO_CACHE), art = await caches.open(ART_CACHE);
    const db = this.db();
    db.items[key] = { kind, id, name, artist, coverArt, songIds: songs.map((s) => s.id), date: Date.now(), partial: true };
    this.save(db);
    const covers = new Set([coverArt, ...songs.map((s) => s.coverArt)].filter(Boolean));
    await Promise.all([...covers].map(async (c) => {
      try { const r = await fetch(API.cover(c, 600)); if (r.ok) await art.put(`/offline/art/${c}`, r); } catch { /* ignore */ }
    }));
    let i = 0, failed = 0;
    const worker = async () => {
      while (i < songs.length) {
        const s = songs[i++];
        // (stored but not on the list: left from an attempt that failed, so fetch it again)
        if (!this.hasSong(s.id) || !(await audio.match(`/offline/song/${s.id}`))) {
          try {
            let r, blob;
            for (let n = 0; ; n++) {   // one more try for a song that comes in broken or cut short
              r = await fetch(API.stream(s.id, dq ? { format: dq.format, maxBitRate: dq.kbps } : null));
              if (!r.ok) throw new Error(r.status);
              blob = await r.blob();
              if (await this.sound(s, r, blob, dq)) break;
              if (n) throw new Error('not the whole song');
            }
            job.bytes += blob.size;
            await audio.put(`/offline/song/${s.id}`, new Response(blob, { headers: { 'Content-Type': r.headers.get('Content-Type') || 'audio/mpeg', 'Content-Length': blob.size } }));
          } catch { failed++; job.done++; this.paint(key); continue; }
        }
        const d = this.db(); d.songs[s.id] = this.slim(s); this.save(d);
        job.done++; this.paint(key);
      }
    };
    await Promise.all([worker(), worker()]);
    const d = this.db();
    if (d.items[key]) { d.items[key].partial = failed > 0; d.items[key].bytes = (d.items[key].bytes || 0) + job.bytes; }
    this.save(d);
    this.jobs.delete(key);
    this.paint(key);
    if (failed) toast(`${plural(failed, 'song')} of ${name} couldn't be downloaded. Press the button again to get the rest.`, 6000);
    else toast(`Downloaded ${name}`);
    if (UI.route.name === 'downloads') UI.render();
  },

  async removeItem(key) {
    const d = this.db();
    const it = d.items[key];
    if (!it) return;
    delete d.items[key];
    const still = new Set(Object.values(d.items).flatMap((x) => x.songIds));
    const audio = await caches.open(AUDIO_CACHE), art = await caches.open(ART_CACHE);
    for (const id of it.songIds) {
      if (still.has(id)) continue;
      await audio.delete(`/offline/song/${id}`);
      delete d.songs[id];
    }
    const covers = new Set(Object.values(d.items).map((x) => x.coverArt));
    if (it.coverArt && !covers.has(it.coverArt)) await art.delete(`/offline/art/${it.coverArt}`);
    this.save(d);
    this.paint(key);
    toast(`Removed ${it.name} from downloads`);
  },

  // Update every download button for this item.
  paint(key) {
    const job = this.jobs.get(key);
    const has = this.has(key), part = has && !!this.db().items[key].partial;
    $$(`[data-dl="${CSS.escape(key)}"]`).forEach((b) => {
      b.classList.toggle('on', has && !part && !job);
      b.innerHTML = job ? (job.total ? `<span class="dl-ring" style="--p:${Math.round((job.done / job.total) * 100)}%"></span>${job.done}/${job.total}` : `<span class="dl-ring" style="--p:0%"></span>Starting…`)
        : part ? `${icon('download')}Get the rest` : has ? `${icon('check')}Downloaded` : `${icon('download')}Download`;
      b.disabled = !!job;
    });
  },
  button(kind, id) {
    const key = `${kind}:${id}`;
    const b = `<button class="btn btn-dl" data-act="dl-toggle" data-dl="${esc(key)}"></button>`;
    setTimeout(() => this.paint(key));
    return b;
  },

  // why: 502 to 504 = the way to the server is fine, but Navidrome itself doesn't answer.
  setOffline(v, why) {
    if (this.offline === v) return;
    this.offline = v;
    document.body.classList.toggle('is-offline', v);
    let bar = $('#offline-bar');
    if (v && !bar) {
      bar = document.createElement('div');
      bar.id = 'offline-bar'; bar.className = 'offline-bar';
      bar.innerHTML = `${icon('cloudOff')}<span>${why && navigator.onLine !== false ? 'Navidrome isn\'t answering.' : 'You\'re offline.'} Your downloads still play.</span><a href="#/downloads">Downloads</a><button class="ob-close" aria-label="Hide">×</button>`;
      $('.ob-close', bar).onclick = () => bar.remove();
      document.body.appendChild(bar);
    }
    // Keep checking quietly, so the notice goes away by itself once the server answers again.
    clearInterval(this._retry);
    if (v) this._retry = setInterval(() => API.call('ping').catch(() => {}), Player.waitNet ? 5000 : 15000);
    if (!v) { bar?.remove(); Player.flushScrobbles(); Player.netBack(); }
  },
  // A song is waiting for the connection: check every 5 s instead of 15, so it carries on soon after it's back.
  hurry() {
    if (!this.offline) return;
    clearInterval(this._retry);
    this._retry = setInterval(() => API.call('ping').catch(() => {}), 5000);
  },
};

View.downloads = async (main) => {
  const d = Offline.db();
  const items = Object.entries(d.items).sort((a, b) => b[1].date - a[1].date);
  let usage = '';
  try {
    const est = await navigator.storage?.estimate?.();
    if (est?.usage) usage = `${est.usage >= 1e9 ? (est.usage / 1e9).toFixed(est.usage > 1e10 ? 0 : 1) + ' GB' : Math.max(1, Math.round(est.usage / 1e6)) + ' MB'} used on this device`;
  } catch { /* ignore */ }
  const nSongs = Object.keys(d.songs).length;
  main.innerHTML = `<div class="page-head"><h1 class="page-title">Downloads</h1>
      ${nSongs ? `<div class="detail-actions"><button class="btn btn-primary" data-act="dl-shuffle">${icon('shuffle')}Shuffle downloads</button></div>` : ''}</div>
    <p class="section-note">${nSongs ? `${plural(nSongs, 'song')} ready offline${usage ? ` · ${usage}` : ''}` : ''}</p>
    ${!Offline.supported ? '<div class="lb-connect"><div><h3>Downloads need the secure address</h3><p>Open Maré through its HTTPS address to download music for offline listening.</p></div></div>' : ''}
    ${items.length ? `<div class="grid">${items.map(([key, it]) => `<div class="card dl-card">
        <a href="${it.kind === 'album' ? '#/album/' : '#/playlist/'}${esc(it.id)}" data-dl-open="${esc(key)}"><div class="art">${artImg(it.coverArt, 300)}
          <button class="art-play" data-act="dl-play" data-key="${esc(key)}" aria-label="Play ${esc(it.name)}">${icon('play')}</button></div>
          <div class="card-title">${esc(it.name)}</div></a>
        <div class="card-sub">${esc(it.artist || (it.kind === 'playlist' ? 'Playlist' : ''))} · ${plural(it.songIds.length, 'song')}${it.partial ? ' · incomplete' : ''}</div>
        <button class="dl-remove" data-act="dl-remove" data-key="${esc(key)}">${icon('trash')}Remove</button>
      </div>`).join('')}</div>`
      : `<div class="empty"><h3>Nothing downloaded yet</h3><p>Use the Download button on any album or playlist to keep it on this device.</p></div>`}`;
};

/* Offline: albums and playlists open from the download list instead of the server. */
function offlineItemView(main, key) {
  const it = Offline.db().items[key];
  if (!it) return false;
  const songs = it.songIds.map((id) => Offline.db().songs[id]).filter(Boolean);
  const past = it.kind === 'album' && Past.album({ ...it, year: Catalog.album(it.id)?.[16] }, songs);   // your history with it (past.js)
  main.innerHTML = `<header class="detail"><div class="art">${artImg(it.coverArt, 600)}</div><div>
      <div class="detail-kicker">${it.kind === 'album' ? 'Album' : 'Playlist'} · Downloaded</div><h1>${esc(it.name)}</h1>
      <div class="detail-artist">${esc(it.artist || '')}</div><div class="detail-meta">${plural(songs.length, 'song')}</div>
      <div class="detail-actions"><button class="btn btn-primary" data-act="dl-play" data-key="${esc(key)}">${icon('play')}Play</button></div></div></header>
    ${trackRows(songs, { art: it.kind !== 'album', numbers: it.kind === 'album' ? 'track' : 'index', plays: past?.plays })}`;
  if (past) Past.show();
  markPlaying();
  return true;
}

/* ================= Hooks into the app ================= */

// API: notice when the server can't be reached.
(() => {
  const call = API.call.bind(API);
  API.call = async (method, extra, opts = {}) => {
    // While the server is away nothing waits long for it: pages say so instead of staying empty.
    if (Offline.offline && method !== 'ping' && !opts.timeout) opts = { ...opts, timeout: 8000 };
    try { const r = await call(method, extra, opts); Offline.setOffline(!!r?.fromMemory || navigator.onLine === false); return r; }
    catch (e) { if (e.gone) Offline.setOffline(true, e.code); throw e; }
  };
})();
window.addEventListener('online', () => API.call('ping').catch(() => {}));
window.addEventListener('offline', () => Offline.setOffline(true));
document.addEventListener('visibilitychange', () => { if (!document.hidden && Offline.offline) API.call('ping').catch(() => {}); });

// Render: offline fallback, auto "load more", page decorations.
(() => {
  const render = UI.render.bind(UI);
  UI.render = async function () {
    const r = this.parse();
    if (Offline.offline && !['downloads', 'settings'].includes(r.name)) {
      this.route = r;
      const main = $('#main');
      const key = r.name === 'album' ? `album:${r.id}` : r.name === 'playlist' ? `playlist:${r.id}` : null;
      if (key) { main.scrollTop = 0; if (offlineItemView(main, key)) { this.backButton?.(r, main, true); return; } }
    }
    const wasOffline = Offline.offline;
    const drawn = render(), route = this.route;
    await drawn;
    if (this.route !== route) return;   // left before it was ready
    // Offline, a page seen before opens from memory; one that can't be shown makes way for the downloads.
    if (wasOffline && Offline.offline && this.route.name === r.name && this.route.id === r.id && Offline.count()
      && ($('#main > .empty [data-act="reload"]') || (r.name === 'home' && !$('#main img, #main .track')))) { location.hash = '#/downloads'; return; }
    // The page failed because the server couldn't be reached (the device itself may look online):
    // now that we know, show the downloaded copy instead of the error.
    if (!wasOffline && Offline.offline && $('#main > .empty [data-act="reload"]')) return UI.render();
    UI.watchMore();
    decorate(this.route);
  };
  // Long lists: presses "Load more" when it comes near.
  UI.watchMore = () => {
    const more = $('#more');
    UI._io?.disconnect(); UI._io = null;   // the last page's "load more" watcher (each page used to leave one behind)
    if (more && 'IntersectionObserver' in window) {
      const io = UI._io = new IntersectionObserver((es) => { if (es[es.length - 1].isIntersecting && !more.hidden && !more.disabled) more.click(); }, { root: $('#main'), rootMargin: '800px' });
      io.observe(more);
      const prev = more.onclick;
      more.onclick = async () => {
        const list = $('#main'), h = list.scrollHeight;
        more.disabled = true;
        // Watched anew after each step: the watcher only tells when the button comes into sight, not that it still is.
        // Only when something was added, so a server that doesn't answer isn't asked again and again.
        try { await prev(); } finally { more.disabled = false; if (UI._io === io && list.scrollHeight > h) { io.unobserve(more); io.observe(more); } }
      };
    }
  };
})();

function decorate(route) {
  const main = $('#main');
  if (route.name === 'album' && route.id) {
    const acts = $('.detail-actions', main);
    // One order on every page: Play, Shuffle, Favorite, Download, and "…" last.
    if (acts && !$('[data-dl]', acts)) {
      const more = $('[data-act="menu-album"]', acts);
      if (more) more.insertAdjacentHTML('beforebegin', Offline.button('album', route.id)); else acts.insertAdjacentHTML('beforeend', Offline.button('album', route.id));
    }
    const songs = Lists.get($('.tracks .track', main)?.dataset.list) || [];
    const q = albumQuality(songs);
    const meta = $('.detail-meta', main);
    if (q && meta && !$('.qbadge', meta)) meta.insertAdjacentHTML('beforeend', ` ${badge(q, ` title="${esc(q.detail)}"`)}`);
  }
  if (route.name === 'playlist' && route.id) decoratePlaylist(main, route.id);
  if (route.name === 'playlists') {
    const head = $('.page-title', main);
    if (head && !$('[data-act="pl-new"]', main)) {
      head.outerHTML = `<div class="page-head"><h1 class="page-title">Playlists</h1><button class="btn btn-primary" data-act="pl-new">${icon('plus')}New Playlist</button></div>`;
    }
  }
}

async function decoratePlaylist(main, id) {
  const acts = $('.detail-actions', main);
  if (!acts) return;
  acts.insertAdjacentHTML('beforeend', Offline.button('playlist', id));
  const r = await API.call('getPlaylist', { id }).catch(() => null);
  const p = r?.playlist;
  if (!p || UI.route.id !== id) return;
  const owned = p.owner === API.user && !p.readonly;
  Playlists.current = owned ? p : null;
  if (!owned) return;
  acts.insertAdjacentHTML('beforeend', `<button class="btn btn-more" data-act="pl-menu" aria-label="Edit playlist">${icon('more')}</button>`);
  const tracks = $('.tracks', main);
  if (!tracks) return;
  tracks.classList.add('sortable');
  $$('.track', tracks).forEach((row) => row.insertAdjacentHTML('afterbegin', `<span class="grip" aria-label="Drag to reorder">${icon('grip')}</span>`));
  sortable(tracks, {
    item: '.track', handle: '.grip', scroller: $('#main'),
    onDrop: async (from, to) => {
      const list = Lists.get($('.track', tracks).dataset.list);
      const ids = list.map((s) => s.id);
      const [m] = ids.splice(from, 1); ids.splice(to, 0, m);
      try { await Playlists.setOrder(id, ids); toast('Order saved'); } catch (e) { toast(e.message); }
      UI.render();
    },
  });
}

// Song menu: add to playlist, remove from this playlist.
const _songMenu = songMenu;
// eslint-disable-next-line no-func-assign
songMenu = function (anchor, s) {
  _songMenu(anchor, s);
  const extra = [{ key: 'addpl', label: 'Add to Playlist…', icon: 'playlist', run: () => Playlists.addTo(s) }];
  const p = Playlists.current;
  if (p && UI.route.name === 'playlist' && UI.route.id === p.id && anchor.closest('.tracks')) {
    const i = +anchor.dataset.i;
    extra.push({ key: 'rmpl', label: 'Remove from Playlist', icon: 'trash', run: async () => { await Playlists.removeIndex(p.id, i); toast('Removed from playlist'); UI.render(); } });
  }
  Menu.items.splice(3, 0, ...extra);
  Menu.open(anchor, Menu.items);
};

// Album menu: add album to playlist / download.
(() => {
  const orig = actions['menu-album'];
  actions['menu-album'] = async (el) => {
    orig(el);
    Menu.items.push('-', { key: 'addpl', label: 'Add to Playlist…', icon: 'playlist', run: async () => Playlists.addTo((await albumSongs(el.dataset.id)).songs) });
    Menu.open(el, Menu.items);
  };
})();

// Up Next: drag to reorder, save as playlist, clear.
(() => {
  const orig = UI.renderQueue.bind(UI);
  UI.renderQueue = function () {
    if (UI.dragging) return;
    orig();
    const box = $('#np-queue');
    if (!box || !Player.queue.length) return;
    const h = $('h3', box);
    if (h) h.outerHTML = `<div class="q-head"><h3>Up Next</h3><div>
        <button class="q-btn" data-act="q-save">${icon('plus')}Save<span class="q-long">as Playlist</span></button>
        ${Player.index < Player.queue.length - 1 ? `<button class="q-btn" data-act="q-clear">Clear</button>` : ''}</div></div>`;
    $$('.q-item', box).forEach((row) => {
      const i = +row.dataset.i;
      if (i > Player.index) row.insertAdjacentHTML('afterbegin', `<span class="grip q-grip" aria-label="Drag to reorder">${icon('grip')}</span>`);
      else row.insertAdjacentHTML('afterbegin', '<span class="grip q-grip off"></span>');
    });
    if (!box._sortable) {
      box._sortable = true;
      sortable(box, {
        item: '.q-item', handle: '.q-grip:not(.off)', scroller: box,
        canDrop: (t) => { const first = +$('.q-item', box).dataset.i; return first + t > Player.index; },
        onDrop: (from, to) => { const first = +$('.q-item', box).dataset.i; Player.move(first + from, first + to); },
      });
    }
  };
})();

// Now Playing: quality badge.
(() => {
  const sync = UI.syncPlayer.bind(UI);
  UI.syncPlayer = function () { sync(); Quality.sync(Player.current()); };
})();

// Settings: playback options.
(() => {
  const orig = View.settings;
  View.settings = async (main, ...rest) => {
    await orig(main, ...rest);
    const box = $('.settings', main);
    if (!box) return;
    const cf = Prefs.get('crossfade');
    const locked = Player.volLocked;
    box.insertAdjacentHTML('afterbegin', `
      <h2 class="set-group">Playback</h2>
      ${locked ? `<div class="set-row"><div><h3>Crossfade and volume levelling</h3><p>Not on iPhone and iPad: web apps can't change the volume there. Songs always play without gaps, and the side buttons set the volume.</p></div></div>` : `
      <div class="set-row"><div><h3>Crossfade</h3><p>Blend the end of one song into the next. Songs always play without gaps.</p></div>
        <div class="set-actions set-range"><input type="range" min="0" max="12" step="1" value="${cf}" data-pref="crossfade" aria-label="Crossfade seconds"><output>${cf ? cf + ' s' : 'Off'}</output></div></div>
      <div class="set-row"><div><h3>Keep albums gapless</h3><p>Don't crossfade between songs from the same album, so live albums and mixes flow as intended.</p></div>
        <label class="switch"><input type="checkbox" data-pref="smartFade" ${Prefs.get('smartFade') ? 'checked' : ''}><span></span></label></div>
      <div class="set-row"><div><h3>Volume levelling</h3><p>Evens out loud and quiet songs using ReplayGain tags. Automatic uses album levels when you play an album and song levels otherwise.</p></div>
        <div class="set-actions"><select class="select" data-pref="rg">${[['auto', 'Automatic'], ['track', 'Song'], ['album', 'Album'], ['off', 'Off']].map(([v, l]) => `<option value="${v}"${Prefs.get('rg') === v ? ' selected' : ''}>${l}</option>`).join('')}</select></div></div>`}
      <div class="set-row"><div><h3>Streaming quality</h3><p>Original plays your files as they are (lossless and hi-res stay intact). The others are converted by Navidrome to save data on mobile: Opus sounds as good as MP3 at about half the size and keeps albums gapless${CAN_OPUS ? '' : ' (this device can\'t play Opus, so it gets MP3 instead)'}.</p></div>
        <div class="set-actions"><select class="select" data-pref="quality">${[['original', 'Original'], ['opus128', 'Opus 128'], ['opus96', 'Opus 96'], ['high', 'MP3 320'], ['normal', 'MP3 192'], ['low', 'MP3 128']].map(([v, l]) => `<option value="${v}"${Prefs.get('quality') === v ? ' selected' : ''}>${l}</option>`).join('')}</select></div></div>
      <div class="set-row"><div><h3>Download quality</h3><p>Original keeps lossless files (large: an album can be 1–2 GB in hi-res). Opus 128 is about half the size of MP3 320 at the same sound quality.</p></div>
        <div class="set-actions"><select class="select" data-pref="dlQuality">${[['opus128', 'Opus 128'], ['high', 'MP3 320'], ['original', 'Original']].map(([v, l]) => `<option value="${v}"${Prefs.get('dlQuality') === v ? ' selected' : ''}>${l}</option>`).join('')}</select></div></div>
      <div class="set-row"><div><h3>Save the next songs ahead</h3><p>${!Offline.supported ? 'Needs the secure (HTTPS) address, like downloads.' : locked
        ? 'On iPhone and iPad, Maré saves the playing song and the next 3 on this device and plays them from there, so a weak connection can\'t stop a song and the next one starts without loading. The last 12 are kept. Turn this off to stream every song live.'
        : 'While a song plays, the next 3 are saved on this device one at a time, so the music keeps going if the connection drops. They are saved at your download quality and only played when the connection is gone; the last 10 are kept.'}</p></div>
        <label class="switch"><input type="checkbox" data-pref="ahead" ${Ahead.on() ? 'checked' : ''} ${Offline.supported ? '' : 'disabled'}><span></span></label></div>
      ${locked && Offline.supported ? `<div class="set-row"><div><h3>Phone playback quality</h3><p>The quality of those saved songs. Opus 128 sounds the same as your files through the phone's speaker or Bluetooth earbuds and is 4–8 MB a song. Original streams your files live as before (large, and nothing is saved to play from).</p></div>
        <div class="set-actions"><select class="select" data-pref="phoneQuality">${[['opus128', CAN_OPUS ? 'Opus 128' : 'MP3 320 (no Opus here)'], ['high', 'MP3 320'], ['original', 'Original (live)']].map(([v, l]) => `<option value="${v}"${(Prefs.get('phoneQuality') || 'opus128') === v ? ' selected' : ''}>${l}</option>`).join('')}</select></div></div>` : ''}
      <div class="set-row"><div><h3>Playback log</h3><p>Why each song changed, newest first. If a song ever skips by itself, the reason shows up here.</p></div>
        <div class="set-actions"><button class="btn" data-playlog>Show</button><button class="btn" data-diag>Copy diagnostics</button></div></div>
      <div class="playlog" hidden></div>
      <h2 class="set-group">Maré</h2>
      <div class="set-row"><div><h3>Updates</h3><p class="upd-line">Version ${esc(window.MARE_VERSION)}.</p></div>
        <div class="set-actions"><button class="btn" data-reload hidden>Reload</button></div></div>
      <div class="set-row"><div><h3>Globe lookups</h3><p class="geo-line">Where your artists are from, on the Collection page.</p></div></div>
      <h2 class="set-group">Account</h2>`);
    updateStatus(box);
    geoStatus(box);
    $('[data-playlog]', box).addEventListener('click', (e) => {
      const out = $('.playlog', box);
      out.hidden = !out.hidden;
      e.currentTarget.textContent = out.hidden ? 'Show' : 'Hide';
      const log = store.get('playlog') || [];
      out.innerHTML = log.length ? log.map((l) => `<div class="pl-row"><b>${esc(l.why)}</b><span>${esc(l.title)} · ${esc(l.artist || '')}</span><i>${new Date(l.t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })} · ${esc(l.fmt || '')} · at ${fmtTime(l.pos)} of ${fmtTime(l.dur)}${l.tag && Math.abs(l.tag - l.dur) > 2 ? ' (tag says ' + fmtTime(l.tag) + ')' : ''}</i></div>`).join('') : '<p class="muted">Nothing recorded yet.</p>';
    });
    $('[data-diag]', box).addEventListener('click', async () => {
      const text = diagnostics();
      try { await navigator.clipboard.writeText(text); toast('Diagnostics copied. Paste them in your message.'); }
      catch { const out = $('.playlog', box); out.hidden = false; out.innerHTML = `<textarea class="diag-text" readonly>${esc(text)}</textarea>`; $('.diag-text', out).select(); toast('Select all and copy the text below'); }
    });
    const rng = $('[data-pref="crossfade"]', box);
    const paint = () => rng.style.setProperty('--p', (rng.value / 12) * 100 + '%');
    if (rng) { paint(); rng.addEventListener('input', paint); }
    box.addEventListener('input', (e) => {
      const el = e.target.closest('[data-pref]');
      if (!el) return;
      const k = el.dataset.pref;
      const v = el.type === 'checkbox' ? el.checked : el.type === 'range' ? +el.value : el.value;
      if (k === 'phoneQuality') { Quality.setPhone(v); return; }   // same as the player's quality label
      Prefs.set(k, v);
      if (k === 'crossfade') el.nextElementSibling.textContent = v ? `${v} s` : 'Off';
      if (k === 'rg') Player.applyVolume();
      if (k === 'quality') Player.setQuality(v);
      if (k === 'ahead') { if (v) Ahead.run(); else Ahead.clear(); }
    });
  };
})();

/* ================= Big libraries: artists A–Z ================= */

View.artists = async (main) => {
  main.innerHTML = `<h1 class="page-title">Artists</h1><div id="artist-grid">${skeletonShelf()}</div>`;
  const r = await API.call('getArtists', {}, { cache: 5 * MIN });
  if (UI.route.name !== 'artists') return;
  const groups = (r.artists?.index || []).filter((g) => g.artist?.length);
  if (!groups.length) { $('#artist-grid').outerHTML = '<div class="empty"><h3>No artists yet</h3></div>'; return; }
  const box = $('#artist-grid');
  box.innerHTML = `<nav class="az" aria-label="Jump to letter">${groups.map((g) => `<a href="#" data-az="${esc(g.name)}">${esc(g.name)}</a>`).join('')}</nav><div class="az-groups"></div>`;
  const out = $('.az-groups', box);
  // Render in slices so huge libraries stay responsive.
  let gi = 0;
  const step = () => {
    if (UI.route.name !== 'artists') return;
    const t0 = performance.now();
    while (gi < groups.length && performance.now() - t0 < 12) {
      const g = groups[gi++];
      out.insertAdjacentHTML('beforeend', `<section class="az-group" id="az-${esc(g.name)}"><h2 class="az-head">${esc(g.name)}</h2>${grid(g.artist, artistCard)}</section>`);
    }
    if (gi < groups.length) requestAnimationFrame(step);
  };
  step();
  box.addEventListener('click', (e) => {
    const a = e.target.closest('[data-az]');
    if (!a) return;
    e.preventDefault();
    const go = () => { const el = document.getElementById('az-' + a.dataset.az); if (el) $('#main').scrollTo({ top: el.offsetTop - 10, behavior: 'smooth' }); else setTimeout(go, 50); };
    go();
  });
};

/* ================= Actions ================= */

Object.assign(actions, {
  'quality-info': (el) => Quality.pick(el),
  'pl-new': async () => {
    let created;
    const name = await Sheet.open({ title: 'New Playlist', input: { label: 'Name', placeholder: 'My playlist' }, ok: 'Create', onOk: async (v) => { created = await Playlists.create(v); } });
    if (name) { toast(`Created “${name}”`); if (created?.id) location.hash = '#/playlist/' + created.id; else UI.render(); }
  },
  'pl-menu': (el) => {
    const p = Playlists.current;
    if (!p) return;
    Menu.open(el, [
      { key: 'rename', label: 'Rename', icon: 'edit', run: () => Playlists.rename(p) },
      { key: 'delete', label: 'Delete Playlist', icon: 'trash', run: () => Playlists.remove(p) },
    ]);
  },
  'q-save': async () => {
    const songs = Player.queue.slice();
    const name = await Sheet.open({ title: 'Save Queue as Playlist', input: { label: 'Name', value: Radio.label() || `Queue ${new Date().toLocaleDateString()}` }, ok: 'Save',
      onOk: (v) => Playlists.create(v, songs.map((s) => s.id)) });
    if (name) toast(`Saved “${name}”`);
  },
  'q-clear': () => { Player.clearUpcoming(); toast('Up Next cleared'); },
  'dl-toggle': async (el) => {
    const [kind, id] = el.dataset.dl.split(':');
    if (Offline.has(el.dataset.dl) && !Offline.db().items[el.dataset.dl].partial && !Offline.jobs.has(el.dataset.dl)) {
      const ok = await Sheet.open({ title: 'Remove download?', body: '<p>It stays in your library; it just won\'t play offline on this device.</p>', ok: 'Remove', danger: true });
      if (ok) Offline.removeItem(el.dataset.dl);
    } else return Offline.download(kind, id);
  },
  'dl-remove': async (el) => { await Offline.removeItem(el.dataset.key); UI.render(); },
  'dl-play': (el) => {
    const it = Offline.db().items[el.dataset.key];
    if (!it) return;
    const songs = it.songIds.map((id) => Offline.db().songs[id]).filter(Boolean);
    Player.playList(songs, 0, { shuffle: false });
  },
  'dl-shuffle': () => Player.playList(Offline.songs(), 0, { shuffle: true }),
});

/* Navigation links for Downloads */
(() => {
  const side = $('.side-nav');
  if (side && !$('[data-nav="downloads"]', side)) side.insertAdjacentHTML('beforeend', `<a href="#/downloads" data-nav="downloads"><span class="ico">${icon('download')}</span>Downloads</a>`);
  const lib = View.library;
  View.library = async (main) => {
    const p = lib(main);
    const links = $('.lib-links', main);
    if (links && !$('[href="#/downloads"]', links)) links.insertAdjacentHTML('beforeend', `<a href="#/downloads"><span class="ico">${icon('download')}</span>Downloads</a>`);
    return p;
  };
})();

Offline.register();
if (navigator.onLine === false) Offline.setOffline(true);
window.Offline = Offline;
window.Playlists = Playlists;

// Settings → Updates: what the container's own updater last did (update.json, written by mare-update every hour).
async function updateStatus(box) {
  const line = $('.upd-line', box), btn = $('[data-reload]', box), v = window.MARE_VERSION;
  if (!line) return;
  btn.onclick = () => location.reload();
  let j = null;
  try { const r = await fetch('update.json?' + Date.now(), { cache: 'no-store' }); if (r.ok) j = await r.json(); } catch { /* no updater here */ }
  if (!line.isConnected) return;
  if (!j || !j.state) { line.textContent = `Version ${v}. Updates are installed by running the update command on the Proxmox host.`; return; }
  const when = j.checked ? new Date(j.checked).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
  const text = {
    current: `Maré updates itself. Last checked ${when}: up to date.`,
    updated: `Maré updates itself. Updated on ${when}.`,
    failed: `${j.note || 'The last update failed.'} (${when})`,
    pinned: 'Kept on this version on purpose. Run the plain update command on the Proxmox host to follow new releases again.',
    off: 'Automatic updates are switched off. Run the update command on the Proxmox host to update.',
    offline: `Maré updates itself. ${j.note || 'It could not reach GitHub'} (${when}); it tries again every hour.`,
  }[j.state] || '';
  if (j.installed && j.installed !== v) { line.textContent = `Version ${j.installed} is installed; this window still shows ${v}. Reload to use the new one.`; btn.hidden = false; }
  else line.textContent = `Version ${v}. ${text}`;
}

// Who looks up where the artists are from: the Maré server once for every device (1.9.0), or each browser for itself.
async function geoStatus(box) {
  const line = $('.geo-line', box);
  if (!line || !window.Geo) return;
  await Geo.sync();
  if (!line.isConnected) return;
  const srv = Geo.server;
  if (!srv) { line.textContent = 'Done in each browser by itself. Your Maré server can do them once for all your devices: run the install command on the Proxmox host again and give it a Navidrome login when it asks.'; return; }
  const when = srv.at ? new Date(srv.at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
  const done = Math.max(0, (srv.total || 0) - (srv.pending || 0));
  line.textContent = srv.state === 'failed' ? `Your Maré server does them, but its last run failed: ${srv.note || 'no reason given.'} (${when})`
    : `Done by your Maré server for all your devices: ${done.toLocaleString()} of ${(srv.total || 0).toLocaleString()} artists${srv.pending ? ', still going' : ''}. Last run ${when}.`;
}

// Everything worth knowing about playback problems on this device, as plain text to paste (no passwords or tokens).
function diagnostics() {
  const a = Player.audio, sizes = {};
  try { for (const k of Object.keys(localStorage)) sizes[k] = (localStorage.getItem(k) || '').length; } catch { /* ignore */ }
  const big = Object.entries(sizes).sort((x, y) => y[1] - x[1]).slice(0, 6).map(([k, n]) => `${k.replace('mare.', '')} ${Math.round(n / 1024)} KB`).join(', ');
  const lines = [
    `Maré ${window.MARE_VERSION} · ${new Date().toISOString()}`,
    `Device: ${navigator.userAgent}`,
    `Home Screen app: ${navigator.standalone === true || matchMedia('(display-mode: standalone)').matches} · iPhone/iPad mode: ${Player.volLocked} · Opus: ${CAN_OPUS} · sound: ${navigator.audioSession?.state || 'n/a'}`,
    `Streaming: ${Prefs.get('quality')} · downloads: ${Prefs.get('dlQuality')} · save ahead: ${Ahead.on()} · offline now: ${!!Offline.offline}`,
    `Now: ${Player.current() ? `${Player.current().title} (${Player.current().suffix || '?'})` : 'nothing'} · ${a.paused ? 'paused' : 'playing'} at ${Math.round(Player.pos())} s · ${Player.diag()}`,
    `Storage: ${big}`,
    '', 'Playback log (newest first):',
    ...(store.get('playlog') || []).map((l) => `${new Date(l.t).toLocaleString()} | ${l.why} | ${l.title} · ${l.artist || ''} | ${l.fmt || ''} | at ${l.pos}/${l.dur} s (tag ${l.tag})`),
  ];
  return lines.join('\n');
}

/* ================= Songs saved ahead =================
   Computer: while a song plays, the next 3 of the queue are saved one at a time (after the playing song has loaded),
   and only played when the server can't be reached.
   iPhone / iPad ("phone playback"): the playing song and the next 3 are saved as small converted copies and PLAYED from
   those copies as soon as they are complete. Streaming big originals live left nothing to fall back on when the
   connection hiccuped mid-song, and a loading gap between songs is when a locked iPhone puts a web app to sleep.
   The service worker serves the copies from the "mare-ahead" cache. */
const Ahead = {
  CACHE: 'mare-ahead', NEXT: 3,
  busy: false, since: 0, set: null,
  on() { return Prefs.get('ahead') !== false && Offline.supported; },
  // Phone playback: iPhone / iPad, unless the owner chose to keep streaming the originals there.
  phone() { return Player.volLocked && this.on() && Prefs.get('phoneQuality') !== 'original'; },
  keep() { return this.phone() ? 12 : 10; },
  key(id) { return `/ahead/${id}`; },
  // Phone: the phone playback quality (Opus 128 unless changed). Computer: the download quality.
  spec() { return qualitySpec(this.phone() ? Prefs.get('phoneQuality') || 'opus128' : Prefs.get('dlQuality')); },
  // The copies were made at one quality; when that changes they are thrown away.
  tag() { const q = this.spec(); return q ? `${q.format}${q.kbps}` : 'original'; },
  list() { return store.get('ahead') || []; },
  has(id) { return (this.set ||= new Set(this.list())).has(this.key(id)); },   // asked many times a second: kept in memory
  remember(l) { store.set('ahead', l); this.set = new Set(l); },
  // The playing song has loaded far enough that saving the next ones won't compete with it. The phone doesn't wait:
  // its copies are small, and the playing song's own copy is the first one it wants.
  ready() {
    const a = Player.audio, d = Player.dur(), b = a.buffered;
    if (Offline.offline || !Player.current()) return false;
    if (this.phone() || Date.now() - this.since > 30000) return true;
    return !!(b.length && d && b.end(b.length - 1) + (a._offset || 0) >= d - 2);
  },
  // The list says which copies exist; storage is the truth (iOS may empty it, an older release deleted it on update).
  // Copies that are listed but gone are forgotten, so a song never starts from a missing copy.
  async check(cache) {
    try {
      const there = new Set((await cache.keys()).map((r) => new URL(r.url).pathname));
      const l = this.list(), keep = l.filter((k) => there.has(k));
      if (keep.length !== l.length) this.remember(keep);
    } catch { /* ignore */ }
  },
  // Fetch a copy, giving up when no data arrives for 15 s (walking from Wi-Fi to mobile data can leave a download hanging
  // forever, and it held up every song after it).
  async fetchCopy(url) {
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    let timer;
    const arm = () => { clearTimeout(timer); if (ac) timer = setTimeout(() => ac.abort(), 15000); };
    arm();
    try {
      const r = await fetch(url, ac ? { signal: ac.signal } : {});
      if (!r.ok) return null;
      const type = r.headers.get('Content-Type') || 'audio/mpeg';
      if (!r.body || !r.body.getReader) return { type, blob: await r.blob() };
      const rd = r.body.getReader(), parts = [];
      for (;;) { const { done, value } = await rd.read(); if (done) break; parts.push(value); arm(); }
      return { type, blob: new Blob(parts, { type }) };
    } catch { return ac && ac.signal.aborted ? 'stuck' : null; } finally { clearTimeout(timer); }
  },
  // How long a copy really is, in seconds, when that can be read from the file: an Ogg Opus file says it in its last
  // page (granule position at 48 kHz, minus the pre-skip). null when it can't be told.
  async length(blob) {
    try {
      const head = new Uint8Array(await blob.slice(0, 64).arrayBuffer()), magic = String.fromCharCode(head[0], head[1], head[2], head[3]);
      const u32 = (o) => head[o] + head[o + 1] * 256 + head[o + 2] * 65536 + head[o + 3] * 16777216;
      if (magic === 'RIFF') return u32(28) ? (blob.size - 44) / u32(28) : null;   // WAV: bytes after the header / bytes per second
      if (magic !== 'OggS') return null;
      const at = 27 + head[26];   // the first packet, after the page header and its segment table: "OpusHead"
      const skip = String.fromCharCode(...head.slice(at, at + 8)) === 'OpusHead' ? head[at + 10] | (head[at + 11] << 8) : 0;
      const tail = new Uint8Array(await blob.slice(Math.max(0, blob.size - 65536)).arrayBuffer());
      for (let i = tail.length - 27; i >= 0; i--) {
        if (tail[i] !== 0x4f || tail[i + 1] !== 0x67 || tail[i + 2] !== 0x67 || tail[i + 3] !== 0x53 || tail[i + 4] !== 0) continue;
        let g = 0;
        for (let k = 7; k >= 0; k--) g = g * 256 + tail[i + 6 + k];
        if (g <= 0 || g > 48000 * 86400) continue;   // a page that ends no packet says -1
        return Math.max(0, g - skip) / 48000;
      }
    } catch { /* ignore */ }
    return null;
  },
  // A copy shorter than its song (Navidrome's converter stopped early, the connection closed "cleanly") is not kept.
  async whole(s, blob, q) {
    const d = s.duration || 0;
    if (!q || d < 20) return true;
    const len = await this.length(blob);
    if (len != null) return len >= d - 3;
    // No length in the file (MP3): by size. A converted MP3 has a steady bitrate; leave room for quiet passages. (A file
    // that already is an MP3 below that bitrate comes as it is.)
    const kbps = String(s.suffix || '').toLowerCase() === q.format && s.bitRate ? Math.min(q.kbps, s.bitRate) : q.kbps;
    return blob.size >= d * kbps * 125 * 0.7;
  },
  bad: {},   // song id -> copies that came out short (one more try, then that song streams live)
  async run() {
    if (this.busy || !this.on() || !this.ready()) return;
    if (store.get('aheadTag') !== this.tag()) { await this.clear(); store.set('aheadTag', this.tag()); }
    const from = this.phone() ? Player.index : Player.index + 1;
    const want = Player.queue.slice(from, Player.index + 1 + this.NEXT);
    const d = Offline.db();
    this.busy = true;
    try {
      const cache = await caches.open(this.CACHE);
      await this.check(cache);
      for (const s of want) {
        if (d.songs[s.id] || this.has(s.id) || (this.bad[s.id] || 0) >= 2) continue;
        if (!this.on() || Offline.offline) break;
        const q = this.spec(), tag = this.tag();
        const got = await this.fetchCopy(API.stream(s.id, q ? { format: q.format, maxBitRate: q.kbps } : null));
        if (got === 'stuck') { this.bad[s.id] = (this.bad[s.id] || 0) + 1; continue; }   // stuck twice: that song streams live
        if (!got || !got.blob.size) continue;   // no connection: tried again on the next round
        const blob = got.blob;
        if (tag !== this.tag()) break;   // the quality was changed while this one was on its way: not that copy
        if (!(await this.whole(s, blob, q))) { this.bad[s.id] = (this.bad[s.id] || 0) + 1; continue; }
        await cache.put(this.key(s.id), new Response(blob, { headers: { 'Content-Type': got.type, 'Content-Length': blob.size } }));
        const l = this.list().filter((k) => k !== this.key(s.id)); l.push(this.key(s.id));
        // Forget the oldest, but never the playing song or one of the songs coming up.
        const keepNow = new Set(Player.queue.slice(Player.index, Player.index + 1 + this.NEXT).map((x) => this.key(x.id)));
        while (l.length > this.keep()) { const i = l.findIndex((k) => !keepNow.has(k)); if (i < 0) break; await cache.delete(l.splice(i, 1)[0]); }
        this.remember(l);
      }
    } catch { /* connection trouble: try again later */ } finally { this.busy = false; }
  },
  async clear() { store.del('ahead'); this.set = new Set(); this.bad = {}; try { await caches.delete(this.CACHE); } catch { /* ignore */ } },
  // A copy that turned out to be gone (iOS may clear storage) or short: stop offering it. short = it ended early, so
  // it counts as a bad copy (one more is fetched; if that one is short too, the song streams live).
  forget(id, short) {
    if (short) this.bad[id] = (this.bad[id] || 0) + 1;
    this.remember(this.list().filter((k) => k !== this.key(id)));
    caches.open(this.CACHE).then((c) => c.delete(this.key(id))).catch(() => {});
  },

  // Phone playback: a song that stopped moving is rescued, checked once a second while playing. A live song (weak
  // connection) carries on from its saved copy when that has arrived, otherwise the stream is reloaded at the same
  // point. A song playing from its copy is reloaded from it once; if it sticks again, it carries on live.
  watch: { id: null, pos: -1, still: 0, acted: 0, local: 0 },
  stallCheck() {
    const a = Player.audio, s = Player.current(), w = this.watch;
    if (!this.phone() || !s || a.paused || a.ended || UI.scrubbing) { w.still = 0; return; }
    const p = Player.pos();
    if (w.id !== s.id) { w.id = s.id; w.pos = p; w.still = 0; w.local = 0; return; }
    if (Math.abs(p - w.pos) > 0.05) { w.pos = p; w.still = 0; return; }
    if (++w.still < 5 || Date.now() - w.acted < 10000) return;
    w.acted = Date.now(); w.still = 0;
    if (a._local && !Offline.hasSong(s.id)) {
      if (w.local++ === 0) { Player.note(`stalled on the saved copy, reloading it (${Player.diag()})`); Player.reload(s, p); }
      else { Player.note(`stalled on the saved copy again, carrying on live (${Player.diag()})`); this.forget(s.id, true); Player.reload(s, p); }
    } else if (a._local) Player.reload(s, p);   // a download: nothing else to play it from
    else if (this.has(s.id)) { Player.note(`stalled, carrying on from the saved copy (${Player.diag()})`); Player.reload(s, p); }
    else Player.resume(`stalled, reloading (${Player.diag()})`);
  },
};
{
  const playing = Player.onPlaying.bind(Player);
  Player.onPlaying = function () { Ahead.since = Date.now(); playing(); setTimeout(() => Ahead.run(), Ahead.phone() ? 800 : 3000); };
  setInterval(() => { if (!Player.audio.paused && (Ahead.phone() || Player.index < Player.queue.length - 1)) Ahead.run(); }, 10000);
  setInterval(() => Ahead.stallCheck(), 1000);
  if (Offline.supported) caches.open(Ahead.CACHE).then((c) => Ahead.check(c)).catch(() => {});
}
window.Ahead = Ahead;
