"use strict";
const Recent = {
  DAYS: 7,
  // today and the six days before it
  MAX: 500,
  // rows at most (after repeats are folded together)
  // Midnight (local time) of the day `back` days before today.
  dayStart(back = 0, now = /* @__PURE__ */ new Date()) {
    return new Date(now.getFullYear(), now.getMonth(), now.getDate() - back).getTime() / 1e3;
  },
  // Every listen of the last 7 days, newest first: { at, artist, title }.
  async listens() {
    const from = this.dayStart(this.DAYS - 1), to = Math.floor(Date.now() / 1e3) + 1;
    const out = [];
    await Listens.each(from, to, (page) => {
      for (const l of page) {
        const m = l.track_metadata || {};
        if (m.track_name) out.push({ at: l.listened_at, artist: m.artist_name || "", title: m.track_name });
      }
    });
    return out.sort((a, b) => b.at - a.at);
  },
  // The same song played several times in a row becomes one row ("played 3 times", at the time of the latest play).
  fold(listens) {
    const out = [];
    for (const l of listens) {
      const k = Match.key(l), last = out[out.length - 1];
      if (last && last.key === k) {
        last.times++;
        continue;
      }
      out.push({ ...l, key: k, times: 1 });
    }
    return out.slice(0, this.MAX);
  },
  // The songs the page showed last time, kept on this device (localStorage mare.recentSongs, a week): opening the page
  // again finds them without asking the server for each one. Plays and favourites are left out (they change; the server
  // leaves them out when there are none, so an old value would stick).
  KEEP: [
    "id",
    "title",
    "artist",
    "artistId",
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
    "musicBrainzId"
  ],
  remembered() {
    const d = store.get("recentSongs");
    if (!d || Date.now() - d.t > 7 * 864e5) return;
    register((d.songs || []).filter((x) => (x == null ? void 0 : x.id) && !Songs.has(x.id)));
  },
  remember(songs) {
    const seen = /* @__PURE__ */ new Set(), out = [];
    for (const x of songs) {
      if (seen.has(x.id)) continue;
      seen.add(x.id);
      out.push(Object.fromEntries(this.KEEP.filter((k) => x[k] != null).map((k) => [k, x[k]])));
    }
    store.set("recentSongs", { t: Date.now(), songs: out });
  },
  group(at) {
    if (at >= this.dayStart(0)) return "Today";
    if (at >= this.dayStart(1)) return "Yesterday";
    return "This Week";
  },
  // "21:40" today and yesterday; "Mon 21:40" earlier in the week. In the browser's own language and clock.
  when(at, group) {
    const d = new Date(at * 1e3), t = d.toLocaleTimeString(void 0, { hour: "2-digit", minute: "2-digit" });
    return group === "This Week" ? "".concat(d.toLocaleDateString(void 0, { weekday: "short" }), " ").concat(t) : t;
  }
};
const skeletonRows = (n) => '<div class="rp-skel">'.concat('<div class="rp-skel-row"><div class="skel"></div><div><i class="skel"></i><i class="skel"></i></div></div>'.repeat(n), "</div>");
View.recent = async (main) => {
  var _a, _b;
  const route = UI.route;
  main.innerHTML = '<div class="page-head rp-headline"><h1 class="page-title">Recently Played</h1>\n      <div class="detail-actions" id="rp-actions"></div></div>\n    <p class="section-note" id="rp-note">'.concat(LB.connected() ? "Reading your week from ListenBrainz\u2026" : "", '</p>\n    <div id="rp-body">').concat(skeletonRows(8), "</div>");
  const here = () => UI.route === route && main.isConnected && $("#rp-body", main);
  const note = (t) => {
    const n = $("#rp-note", main);
    if (n) n.textContent = t;
  };
  let why = "";
  if (LB.connected()) {
    try {
      const listens = await Recent.listens();
      if (!here()) return;
      const rows = Recent.fold(listens);
      const uniq = [...new Map(rows.map((r) => [r.key, r])).values()];
      if (uniq.length) note("Finding ".concat(plural(uniq.length, "song"), " in your library\u2026"));
      const found = /* @__PURE__ */ new Map(), t0 = Date.now();
      Recent.remembered();
      const hits = await Match.many(uniq, { onProgress: (d, n) => {
        if (here() && n > 8) note("Finding ".concat(plural(n, "song"), " in your library\u2026 ").concat(d, " of ").concat(n));
      } });
      uniq.forEach((r, i) => found.set(r.key, hits[i]));
      if (!here()) return;
      const shown = rows.filter((r) => found.get(r.key)).map((r) => ({ ...r, song: found.get(r.key), group: Recent.group(r.at) }));
      const missing = rows.filter((r) => !found.get(r.key)).reduce((t, r) => t + r.times, 0);
      const shaky = (Match.failedAt || 0) >= t0;
      const missNote = !missing ? "" : shaky ? " Your server didn't answer for some songs, so they aren't shown." : " ".concat(missing === 1 ? "1 play of a song" : "".concat(missing, " plays of songs"), " not in your library ").concat(missing === 1 ? "isn't" : "aren't", " shown.");
      if (shown.length) {
        Recent.remember(shown.map((r) => r.song));
        Recent.draw(main, shown, "Your last ".concat(Recent.DAYS, " days, from ListenBrainz.").concat(missNote));
        return;
      }
      why = !listens.length ? "ListenBrainz has no plays from you this week." : shaky ? "Couldn't reach your server to find this week's songs in your library." : "None of the songs you played this week are in your library.".concat(missNote);
    } catch (e) {
      if (!here()) return;
      why = "Couldn't read ListenBrainz (".concat(e.message || e, ").");
    }
  }
  const list = await albums("recent", 30).catch(() => null);
  if (!here()) return;
  const lead = why || "Albums you played lately, from your server.";
  const tail = LB.connected() ? "" : ' Connect ListenBrainz in <a href="#/settings">Settings</a> to see every song.';
  $("#rp-note", main).innerHTML = esc(lead) + tail;
  $("#rp-body", main).innerHTML = (list == null ? void 0 : list.length) ? section("Recently Played Albums", grid(list)) : '<div class="empty"><h3>Nothing yet</h3><p>'.concat(list ? "Play something and it will show up here." : "Couldn't reach your server.", "</p></div>");
  (_b = (_a = window.Catalog) == null ? void 0 : _a.paint) == null ? void 0 : _b.call(_a);
};
Recent.draw = (main, shown, text) => {
  var _a;
  $("#rp-note", main).textContent = text;
  const body = $("#rp-body", main);
  body.innerHTML = trackRows(shown.map((r) => r.song), { art: true });
  const tracks = $(".tracks", body);
  tracks.classList.add("rp-list");
  const listId = (_a = $(".track", tracks)) == null ? void 0 : _a.dataset.list;
  $("#rp-actions", main).innerHTML = '<button class="btn btn-primary" data-act="recent-play" data-list="'.concat(listId, '">').concat(icon("play"), "Play All</button>");
  const counts = {};
  shown.forEach((r) => {
    counts[r.group] = (counts[r.group] || 0) + r.times;
  });
  let last = "";
  $$(".track", tracks).forEach((row) => {
    var _a2;
    const r = shown[+row.dataset.i];
    if (r.group !== last) {
      last = r.group;
      row.insertAdjacentHTML("beforebegin", '<div class="rp-head" data-group="'.concat(esc(r.group), '"><span class="cond">').concat(esc(r.group), '</span><span class="label">').concat(plural(counts[r.group], "play"), "</span></div>"));
    }
    row.dataset.group = r.group;
    const sub = $(".t-sub", row);
    if (!sub) return;
    (_a2 = $(".t-plays", sub)) == null ? void 0 : _a2.remove();
    sub.insertAdjacentHTML("afterbegin", '<span class="t-when">'.concat(esc(Recent.when(r.at, r.group)), "</span>").concat(r.times > 1 ? '<span class="t-times" aria-label="played '.concat(r.times, ' times"> \xB7 <span class="tt-long">played ').concat(r.times, ' times</span><span class="tt-short">\xD7').concat(r.times, "</span></span>") : "", '<span class="t-dot"> \xB7 </span>'));
  });
  markPlaying();
};
actions["recent-play"] = (el) => {
  const list = Lists.get(el.dataset.list);
  if (list == null ? void 0 : list.length) Player.playList(list, 0, { shuffle: false });
};
{
  STROKE.history = '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>';
  const nav = $(".side-nav");
  const fav = nav && $('[data-nav="favorites"]', nav);
  if (fav && !$('[data-nav="recent"]', nav)) fav.insertAdjacentHTML("afterend", '<a href="#/recent" data-nav="recent"><span class="ico">'.concat(icon("history"), "</span>Recently Played</a>"));
  const lib = View.library;
  View.library = async (main) => {
    const p = lib(main);
    const f = $('.lib-links [href="#/favorites"]', main);
    if (f && !$('.lib-links [href="#/recent"]', main)) f.insertAdjacentHTML("afterend", '<a href="#/recent"><span class="ico">'.concat(icon("history"), "</span>Recently Played</a>"));
    return p;
  };
  const home = View.home;
  View.home = async (main, ...rest) => {
    const out = await home(main, ...rest);
    const h = [...$$("#home-rest .section-head", main)].find((x) => {
      var _a;
      return ((_a = $("h2", x)) == null ? void 0 : _a.textContent) === "Recently Played";
    });
    const all = h && $(":scope > a", h);
    if (all && !$('[href="#/recent"]', h)) all.outerHTML = '<span class="head-links"><a href="#/recent"><span class="hl-long">Song by song</span><span class="hl-short">Songs</span></a>'.concat(all.outerHTML, "</span>");
    return out;
  };
}
window.Recent = Recent;
