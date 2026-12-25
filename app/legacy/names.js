"use strict";
const ROLES = [
  ["composer", "Composer"],
  ["lyricist", "Lyrics"],
  ["conductor", "Conductor"],
  ["arranger", "Arranger"],
  ["producer", "Producer"],
  ["engineer", "Engineer"],
  ["mixer", "Mixed by", "Mixing"],
  ["remixer", "Remixer"],
  ["djmixer", "DJ mix"],
  ["director", "Director"]
];
const PLURAL = /^(composer|conductor|arranger|producer|engineer|remixer|director|performer)$/i;
const UNFINDABLE = /[ÆÐØÞßæðøþŁłŒœẞ\u3005\u3007\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\u{20000}-\u{3ffff}]/u;
const Names = {
  open: /* @__PURE__ */ new Set(),
  // what was opened in full during this visit ('album:<id>', 'person:<id>'): Back finds it open
  album: null,
  // the album whose credits are on the page: { a, songs, named }
  found: /* @__PURE__ */ new Map(),
  // the last few people looked up: id -> { t, songs }
  // The search for everything that carries a name in its credits: its words in quotes, so they have to stand together. A word
  // the search can't find is left out (whoever asks keeps only the songs with the right id). '' = it can't be searched for.
  words(name) {
    const runs = [];
    let run = null;
    for (const w of String(name || "").normalize("NFC").split(/[^\p{L}\p{M}\p{N}]+/u)) {
      if (!w) continue;
      if (UNFINDABLE.test(w)) run = null;
      else if (run) run.push(w);
      else runs.push(run = [w]);
    }
    const all = runs.flat(), size = (w) => new TextEncoder().encode(w).length;
    if (all.length > 1 && runs.every((r) => r.every((w, i) => size(w) + (i && i === r.length - 1 ? 1 : 0) <= 2))) {
      const rare = (w) => size(w) * 2 + !/^[aeiouy]/i.test(w);
      return '"'.concat(all.reduce((x, w) => rare(w) > rare(x) ? w : x), '"');
    }
    return runs.map((r) => '"'.concat(r.join(" "), '"')).join(" ");
  },
  // Not a name anybody would follow: "n/a", "[Unknown Artist]", "Various Artists", or a whole sentence.
  plain(name) {
    const n = String(name || "").trim().replace(/^[[(<]\s*|\s*[\])>]$/g, "");
    return !n || n.length > 60 || /^(n\/a|n\.a\.?|none|null|no (label|artist)|not on label|unknown|unknown (artist|label|genre|composer|producer)|desconhecid[oa]|v\.?a\.?|v[aá]ri(ous|os)( (artists?|composers?|producers?|performers?|artistas|int[eé]rpretes|compositores))?)$/i.test(n);
  },
  // A name as a link when it leads to more than the album it stands on; plain words until the library has been read, and
  // offline (what lies behind it isn't on the device). kind: person | label | genre | year; key: the id, or the year.
  link(kind, name, key = name) {
    const leads = !Offline.offline && Catalog.named() && !this.plain(name) && (kind === "person" ? Catalog.person(key) : kind === "label" ? Catalog.labelCount(key) > 1 : kind === "genre" ? Catalog.genre(key) : Catalog.yearCount(key) > 1);
    if (!leads) return esc(name);
    const page = { person: "artist", label: "label", genre: "genre", year: "from" }[kind];
    return '<a href="#/'.concat(page, "/").concat(esc(kind === "person" ? key : encodeURIComponent(key)), '">').concat(esc(name), "</a>");
  },
  // "Producer, composer, vocals"
  join: (roles) => roles.map((r, i) => {
    var _a;
    return i && r[1] === ((_a = r[1]) == null ? void 0 : _a.toLowerCase()) ? r[0].toLowerCase() + r.slice(1) : r;
  }).join(", "),
  /* ---------- an album's credits ---------- */
  // [{ label, names: [html] }] in the order they are printed. Only what the files actually say.
  rows(a, songs) {
    var _a, _b, _c, _d, _e, _f;
    const out = [];
    const date = (d) => d && d.year ? new Date(d.year, (d.month || 1) - 1, d.day || 1).toLocaleDateString(void 0, d.day ? { day: "numeric", month: "long", year: "numeric" } : d.month ? { month: "long", year: "numeric" } : { year: "numeric" }) : "";
    const day = (label, d) => {
      const s = date(d);
      if (s) out.push({ label, names: [d.year === a.year ? this.link("year", s, a.year) : esc(s)] });
    };
    const list = (label, kind, names) => {
      const l = [...new Set(names)].filter(Boolean);
      if (l.length) out.push({ label: l.length > 1 ? label + "s" : label, names: l.map((n) => this.link(kind, n)) });
    };
    day("Released", a.releaseDate);
    if (((_a = a.originalReleaseDate) == null ? void 0 : _a.year) !== ((_b = a.releaseDate) == null ? void 0 : _b.year)) day("First released", a.originalReleaseDate);
    list("Label", "label", (a.recordLabels || []).map((l) => l.name));
    list("Genre", "genre", ((_c = a.genres) == null ? void 0 : _c.length) ? a.genres.map((g) => g.name) : [a.genre]);
    const by = /* @__PURE__ */ new Map();
    const add = (key, label, song, id, name) => {
      if (!name) return;
      if (!by.has(key)) by.set(key, { label, names: /* @__PURE__ */ new Map(), songs: /* @__PURE__ */ new Set(), rank: ROLES.findIndex(([k]) => k === key) + 1 || 99 });
      const r = by.get(key);
      r.songs.add(song.id);
      if (!r.names.has(id || name)) r.names.set(id || name, id ? this.link("person", name, id) : esc(name));
    };
    for (const s of songs) {
      if ((_d = s.contributors) == null ? void 0 : _d.length) {
        for (const c of s.contributors) {
          const r = this.role(c);
          if (r) add(r[0], r[1], s, (_e = c.artist) == null ? void 0 : _e.id, (_f = c.artist) == null ? void 0 : _f.name);
        }
      } else if (s.displayComposer) add("composer", "Composer", s, "", s.displayComposer);
    }
    return out.concat([...by.values()].sort((x, y) => x.rank - y.rank || y.songs.size - x.songs.size || x.label.localeCompare(y.label)).map((r) => ({ label: r.names.size > 1 && PLURAL.test(r.label) ? r.label + "s" : r.label, names: [...r.names.values()] })));
  },
  // What somebody did: [key, on an album, on a person's page], or undefined for a role that isn't shown. Players come
  // with their instrument, in whatever capitals the file has.
  role(c) {
    const r = String(c.role || "").toLowerCase();
    if (r !== "performer") return ROLES.find(([k]) => k === r);
    const sub = String(c.subRole || "performer").trim(), low = sub.toLowerCase();
    return ROLES.find(([k, l]) => k === low || l.toLowerCase() === low) || ["play:" + low, sub.charAt(0).toUpperCase() + sub.slice(1)];
  },
  // "and 6 more" and "All credits" do the same: everything opens. The focus goes to the first name that is new after the
  // place that was pressed, and that place stays where it was on the screen (rows above it may have grown).
  openCredits(el) {
    const box = el.closest(".credits-box"), { a, songs } = this.album || {};
    if (!box || !a) return;
    const row = el.dataset.row ? +el.dataset.row : CREDITS, nth = el.dataset.row ? NAMES : 0, y = el.getBoundingClientRect().top;
    this.open.add("album:" + a.id);
    box.outerHTML = creditsHtml(a, songs);
    const now = $$("#liner .credits > div")[row], name = now && $$(".nm", now)[nth];
    if (!name) return;
    const m = $("#main");
    m.style.scrollBehavior = "auto";
    m.scrollTop += (nth ? name : now).getBoundingClientRect().top - y;
    m.style.scrollBehavior = "";
    const to = $("a", name) || name;
    if (to === name) name.tabIndex = -1;
    to.focus({ preventScroll: true });
  },
  // The library has just been read for the first time: the names on the open album become links (nothing moves).
  paint() {
    const x = this.album;
    if (!x || x.named || !Catalog.named() || UI.route.name !== "album" || UI.route.id !== x.a.id) return;
    const meta = $("#main .sleeve-front .meta-words"), box = $("#liner .credits-box"), m = $("#main"), y = m.scrollTop;
    if (meta) meta.outerHTML = albumMeta(x.a, x.songs);
    if (box) box.outerHTML = creditsHtml(x.a, x.songs);
    m.style.scrollBehavior = "auto";
    m.scrollTop = y;
    m.style.scrollBehavior = "";
  },
  /* ---------- a person: everything they are credited on ---------- */
  // Every song that names this person, whoever's album it is on. The search also finds the words in titles and in other
  // people's names, so only the id counts.
  async songs(id, name) {
    var _a;
    const had = this.found.get(id);
    if (had && Date.now() - had.t < 5 * MIN) return had.songs;
    const query = this.words(name) || (/[\u3005\u3007\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]/.test(name) ? name : '"'.concat(String(name || "").replace(/"/g, ""), '"'));
    const found = /* @__PURE__ */ new Map(), them = (list) => !!list && list.some((p) => p.id === id);
    for (let offset = 0; query.length > 2 && offset < 1e4; offset += 500) {
      const r = await API.call("search3", { query, songCount: 500, songOffset: offset, artistCount: 0, albumCount: 0 });
      const got = ((_a = r.searchResult3) == null ? void 0 : _a.song) || [];
      for (const s of got) if (s.artistId === id || them(s.artists) || them(s.albumArtists) || (s.contributors || []).some((c) => {
        var _a2;
        return ((_a2 = c.artist) == null ? void 0 : _a2.id) === id;
      })) found.set(s.id, s);
      if (got.length < 500) break;
    }
    const songs = [...found.values()];
    this.found.set(id, { t: Date.now(), songs });
    if (this.found.size > 3) this.found.delete(this.found.keys().next().value);
    return songs;
  },
  // Those songs as albums, newest first: { list: [{ id, name, artist, coverArt, year, roles, songs }], roles }. What the
  // person does most comes first everywhere. songs = 0 when one of the roles covers the whole album.
  credits(songs, id, own = /* @__PURE__ */ new Set()) {
    const by = /* @__PURE__ */ new Map(), count = /* @__PURE__ */ new Map();
    for (const s of songs) {
      if (!s.albumId || own.has(s.albumId)) continue;
      if (!by.has(s.albumId)) by.set(s.albumId, { s, roles: /* @__PURE__ */ new Map() });
      const { roles } = by.get(s.albumId);
      const did = (s.contributors || []).filter((c) => {
        var _a;
        return ((_a = c.artist) == null ? void 0 : _a.id) === id;
      }).map((c) => this.role(c)).filter(Boolean).map((r) => r[2] || r[1]);
      for (const r of did.length ? did : ["Artist"]) {
        if (!roles.has(r)) roles.set(r, /* @__PURE__ */ new Set());
        roles.get(r).add(s.id);
      }
    }
    for (const { roles } of by.values()) {
      if (roles.size > 1) roles.delete("Artist");
      for (const r of roles.keys()) count.set(r, (count.get(r) || 0) + 1);
    }
    const place = (r) => ROLES.findIndex(([, l, p]) => (p || l) === r) + 1 || 99;
    const most = (x, y) => count.get(y) - count.get(x) || place(x) - place(y) || x.localeCompare(y);
    const list = [...by].map(([albumId, { s, roles }]) => {
      const a = Catalog.album(albumId) || [], sets = [...roles.values()];
      return {
        id: albumId,
        name: a[0] || s.album || "",
        artist: a[1] || s.displayAlbumArtist || s.artist || "",
        coverArt: a[2] || s.coverArt,
        year: a[16] || s.year || 0,
        roles: [...roles.keys()].sort(most),
        songs: sets.some((x) => x.size >= (a[11] || 0)) ? 0 : new Set(sets.flatMap((x) => [...x])).size
      };
    }).sort((x, y) => y.year - x.year || x.artist.localeCompare(y.artist) || x.name.localeCompare(y.name));
    return { list, roles: [...count.keys()].sort(most) };
  },
  // Year, title, artist, and what they did there; the number of songs only when it isn't the whole album.
  card(x) {
    const roles = x.roles.length > 4 ? "".concat(Names.join(x.roles.slice(0, 3)), " and ").concat(x.roles.length - 3, " more") : Names.join(x.roles);
    return '<a class="card" href="#/album/'.concat(esc(x.id), '">\n      <div class="art">').concat(artImg(x.coverArt, 300), '\n        <button class="art-play" data-act="play-album" data-id="').concat(esc(x.id), '" aria-label="Play ').concat(esc(x.name), '">').concat(icon("play"), "</button>\n      </div>\n      ").concat(x.year ? '<div class="card-year">'.concat(x.year, "</div>") : "", '\n      <div class="card-title">').concat(esc(x.name), '</div>\n      <div class="card-sub">').concat(esc(x.artist), '</div>\n      <div class="card-role"><span>').concat(esc(roles), "</span>").concat(x.songs ? ' <span class="n">'.concat(plural(x.songs, "song"), "</span>") : "", "</div>\n    </a>");
  },
  grid(id, list) {
    const all = list.length <= CARDS || this.open.has("person:" + id);
    if (!all) this.rest = list.slice(CARDS);
    return grid(all ? list : list.slice(0, CARDS), this.card) + (all ? "" : '<div class="load-more"><button class="btn" data-act="all-cards" data-id="'.concat(esc(id), '">Show all ').concat(list.length, "</button></div>"));
  },
  // Somebody who is only ever credited: their own page, drawn when the search has answered.
  async person(main, a, route) {
    const pic = a.artistImageUrl || (a.coverArt ? API.cover(a.coverArt, 1200) : "");
    const head = (roles2, list2) => '<header class="profile'.concat(pic ? "" : " no-photo", '">\n        <div class="profile-text">\n          <div class="detail-kicker">').concat(roles2 ? esc(this.join(roles2.slice(0, 3)) || "Artist") : "&nbsp;").concat(list2.length ? " \xB7 ".concat(plural(list2.length, "album")) : "", "</div>\n          <h1").concat(titleSize(a.name), ">").concat(esc(a.name), "</h1>\n          ").concat(list2.length ? '<div class="profile-acts"><button class="hero-play" data-act="play-artist" data-id="'.concat(esc(a.id), '" aria-label="Play the songs ').concat(esc(a.name), ' is credited on, shuffled">').concat(icon("play"), "Play</button></div>") : "", "\n        </div>\n        ").concat(pic ? '<div class="profile-photo"><img src="'.concat(esc(pic), '" alt=""></div>') : "", "\n      </header>");
    main.innerHTML = "".concat(head(null, []), '<p class="section-note names-none" id="names-wait" role="status"></p>');
    fitTitle($(".profile h1", main));
    const wait = setTimeout(() => {
      const el = $("#names-wait");
      if (el && UI.route === route) el.textContent = "Looking for the albums that name them\u2026";
    }, 500);
    let songs;
    try {
      songs = await this.songs(a.id, a.name);
    } finally {
      clearTimeout(wait);
    }
    if (UI.route !== route) return;
    const { list, roles } = this.credits(songs, a.id);
    main.innerHTML = "".concat(head(roles, list), "\n      ").concat(list.length ? section("Credited On", this.grid(a.id, list)) : '<p class="section-note names-none">'.concat(this.words(a.name) ? "Nothing in your library names them any more." : "Navidrome can't search the credits for a name in this writing, so the albums that carry it can't be listed here.", "</p>"));
    fitTitle($(".profile h1", main));
    if (list.length) applyTint($(".profile", main), API.cover(list[0].coverArt, 300));
  },
  // Somebody with albums of their own: what they did on other people's, under their own discography. The parts below wait
  // for it, so nothing that can be seen is pushed down when it comes. When it takes too long they stop waiting, and it is
  // shown only if its place is still further down than the screen.
  async also(main, a) {
    const next = $("#artist-disco", main) || $("#artist-similar", main);
    if (!next) return;
    if (!this.words(a.name)) {
      if (Catalog.person(a.id) && a.album.length < 2) next.insertAdjacentHTML("beforebegin", "<p class=\"section-note names-none\">Other albums name them too, but Navidrome can't search the credits for a name in this writing, so they can't be listed here.</p>");
      return;
    }
    const box = document.createElement("div");
    box.id = "artist-credits";
    box.className = "waiting";
    next.before(box);
    let late = false;
    const timer = setTimeout(() => {
      late = true;
      box.classList.remove("waiting");
    }, 4e3);
    try {
      const { list } = this.credits(await this.songs(a.id, a.name), a.id, new Set(a.album.map((x) => x.id)));
      if (list.length && box.isConnected && !(late && box.getBoundingClientRect().top < main.getBoundingClientRect().bottom)) {
        box.innerHTML = section("Also Credited On", this.grid(a.id, list));
        $(".section-head", box).insertAdjacentHTML("beforeend", '<span class="disco-count">'.concat(plural(list.length, "album"), " by others</span>"));
      }
    } catch {
    }
    clearTimeout(timer);
    box.classList.remove("waiting");
  },
  /* ---------- a label, a year ---------- */
  // Both come from the catalog, without a request of their own. o: { kind, title, side, list(), card, none }
  page(main, o) {
    const route = UI.route;
    const draw = (count, body) => {
      const cls = titleSize(o.title).replace(/^ class="|"$/g, "");
      main.innerHTML = '<div class="page-head names-head"><div><div class="label">'.concat(o.kind).concat(count ? " \xB7 ".concat(plural(count, "album")) : "", '</div>\n          <h1 class="page-title anyname ').concat(cls, '">').concat(esc(o.title), "</h1></div>").concat(o.side || "", "</div>").concat(body);
      fitTitle($(".page-title", main));
    };
    const fill = () => {
      const l = o.list();
      draw(l.length, l.length ? '<div id="names-list"></div>' : '<div class="empty"><h3>'.concat(o.none, "</h3></div>"));
      if (l.length) longGrid($("#names-list", main), l, o.card);
    };
    if (Catalog.named()) {
      fill();
      return;
    }
    draw(0, '<p class="section-note" role="status">Reading your library\u2026</p>');
    const wait = (text) => {
      $(".section-note", main).outerHTML = '<div class="names-wait"><p class="section-note" role="status">'.concat(esc(text), '</p><button class="btn" data-act="reload">Try again</button></div>');
    };
    Catalog.ensure().then(
      () => {
        if (UI.route === route) Catalog.named() ? (fill(), UI.watchMore()) : wait("Your library can't be read just now. Navidrome may still be going through your music files.");
      },
      (e) => {
        if (UI.route === route) wait(e.message || "Your library couldn't be read.");
      }
    );
  }
};
Names.yearCard = (a) => albumCard(a).replace('<div class="card-title">', "".concat(a.year ? '<div class="card-year">'.concat(a.year, "</div>") : "", '<div class="card-title">'));
const NAMES = 4, CREDITS = 8, CARDS = 24;
function albumMeta(a, songs) {
  var _a;
  const genre = a.genre || ((_a = songs.find((s) => s.genre)) == null ? void 0 : _a.genre);
  const plays = songs.reduce((t, s) => t + (s.playCount || 0), 0);
  const word = (kind, v) => v && (document.documentElement.classList.contains("touch") ? esc(v) : Names.link(kind, v));
  return '<span class="meta-words">'.concat([word("year", a.year), word("genre", genre), plays && '<span class="meta-plays">'.concat(plural(plays, "song"), " played</span>")].filter(Boolean).join(" \xB7 "), "</span>");
}
function creditsHtml(a, songs) {
  Names.album = { a, songs, named: Catalog.named() };
  const rows = Names.rows(a, songs), open = Names.open.has("album:" + a.id);
  if (!rows.length) return "";
  const cut = !open && rows.length > CREDITS + 1;
  const row = ({ label, names }, i) => {
    const some = !open && names.length > NAMES + 1, list = some ? names.slice(0, NAMES) : names;
    const html = list.map((n, k) => '<span class="nm">'.concat(n).concat(k < list.length - 1 ? "," : "", "</span>")).join(" ") + (some ? ' <span class="nm">and <button data-act="all-credits" data-row="'.concat(i, '" aria-label="').concat(names.length - NAMES, " more: ").concat(esc(label), '">').concat(names.length - NAMES, " more</button></span>") : "");
    return "<div><dt>".concat(esc(label), "</dt><dd").concat(list.length > 1 && /<(a|button) /.test(html) ? ' class="doors"' : "", ">").concat(html, "</dd></div>");
  };
  return '<div class="credits-box"><dl class="credits">'.concat((cut ? rows.slice(0, CREDITS) : rows).map(row).join(""), "</dl>").concat(cut ? '<button class="credits-all" data-act="all-credits">All credits</button>' : "", "</div>");
}
const unhash = (s) => String(s || "").replace(/(%[0-9a-f]{2})+/gi, (x) => {
  try {
    return decodeURIComponent(x);
  } catch {
    return x;
  }
});
View.label = async (main, params, id) => {
  const name = unhash(id);
  Names.page(main, { kind: "Label", title: name, list: () => Catalog.byLabel(name), none: "No albums from this label", card: Names.yearCard });
};
View.from = async (main, params, id) => {
  const year = parseInt(id, 10) || 0, ten = Math.floor(year / 10) * 10;
  Names.page(main, {
    kind: "Year",
    title: String(year || unhash(id)),
    list: () => year ? Catalog.byYear(year) : [],
    none: "No albums from this year",
    card: albumCard,
    side: year ? '<a class="credits-all" href="#/decade/'.concat(ten, '">The ').concat(ten, "s</a>") : ""
  });
};
{
  const orig = View.artist;
  View.artist = async (main, params, id) => {
    var _a;
    const route = UI.route;
    main.innerHTML = '<header class="profile"><div class="profile-text"></div><div class="profile-photo skel"></div></header>';
    const a = (await API.call("getArtist", { id }, { cache: 5 * MIN })).artist;
    if (UI.route !== route) return;
    if (!((_a = a.album) == null ? void 0 : _a.length)) {
      await Names.person(main, a, route);
      return;
    }
    await orig(main, params, id);
    if (UI.route === route && !$("#artist-credits", main)) Names.also(main, a);
  };
}
{
  const bust = API.bust.bind(API);
  API.bust = () => {
    Names.found.clear();
    bust();
  };
}
{
  const paint = Catalog.paint.bind(Catalog);
  Catalog.paint = (root) => {
    paint(root);
    Names.paint();
  };
}
Object.assign(actions, {
  "all-credits": (el) => Names.openCredits(el),
  "all-cards": (el) => {
    var _a;
    const box = el.closest(".load-more"), cards = box.previousElementSibling, n = cards.children.length;
    Names.open.add("person:" + el.dataset.id);
    cards.insertAdjacentHTML("beforeend", Names.rest.map(Names.card).join(""));
    box.remove();
    (_a = cards.children[n]) == null ? void 0 : _a.focus({ preventScroll: true });
  }
});
{
  const own = artistSongs;
  artistSongs = async (id) => {
    const songs = await own(id);
    if (songs.length) return songs;
    const { artist } = await API.call("getArtist", { id }, { cache: 5 * MIN });
    return register(await Names.songs(artist.id, artist.name));
  };
}
window.Names = Names;
