"use strict";
function albumMeta(a, songs) {
  var _a;
  const genre = a.genre || ((_a = songs.find((s) => s.genre)) == null ? void 0 : _a.genre);
  const plays = songs.reduce((t, s) => t + (s.playCount || 0), 0);
  return esc([a.year, genre, plays && "".concat(plural(plays, "song"), " played")].filter(Boolean).join(" \xB7 "));
}
function creditsHtml(a, songs) {
  var _a, _b, _c, _d;
  const out = [];
  const date = (d) => d && d.year ? new Date(d.year, (d.month || 1) - 1, d.day || 1).toLocaleDateString(void 0, d.day ? { day: "numeric", month: "long", year: "numeric" } : d.month ? { month: "long", year: "numeric" } : { year: "numeric" }) : "";
  const rel = date(a.releaseDate), orig = date(a.originalReleaseDate);
  if (rel) out.push(["Released", rel]);
  if (orig && a.originalReleaseDate.year !== ((_a = a.releaseDate) == null ? void 0 : _a.year)) out.push(["First released", orig]);
  const labels = (a.recordLabels || []).map((l) => l.name).filter(Boolean);
  if (labels.length) out.push([labels.length > 1 ? "Labels" : "Label", labels.join(", ")]);
  const genres = (a.genres || []).map((g) => g.name).filter(Boolean);
  if (genres.length > 1) out.push(["Genres", genres.join(", ")]);
  const names = {
    composer: "Composer",
    lyricist: "Lyrics",
    arranger: "Arranger",
    conductor: "Conductor",
    producer: "Producer",
    engineer: "Engineer",
    mixer: "Mixed by",
    remixer: "Remixer",
    director: "Director",
    djmixer: "DJ mix"
  };
  const roles = /* @__PURE__ */ new Map();
  const add = (label, name) => {
    if (!name) return;
    if (!roles.has(label)) roles.set(label, /* @__PURE__ */ new Set());
    roles.get(label).add(name);
  };
  for (const s of songs) {
    if ((_b = s.contributors) == null ? void 0 : _b.length) {
      for (const c of s.contributors) {
        const r = String(c.role || "").toLowerCase();
        if (r === "performer") add(c.subRole ? c.subRole.charAt(0).toUpperCase() + c.subRole.slice(1) : "Performer", (_c = c.artist) == null ? void 0 : _c.name);
        else if (names[r]) add(names[r], (_d = c.artist) == null ? void 0 : _d.name);
      }
    } else if (s.displayComposer) add("Composer", s.displayComposer);
  }
  for (const [label, set] of [...roles].slice(0, 12)) {
    const list = [...set];
    out.push([list.length > 1 && /er$/.test(label) ? label + "s" : label, list.length > 5 ? "".concat(list.slice(0, 4).join(", "), " and ").concat(list.length - 4, " more") : list.join(", ")]);
  }
  return out.length ? '<dl class="credits">'.concat(out.map(([k, v]) => "<div><dt>".concat(esc(k), "</dt><dd>").concat(esc(v), "</dd></div>")).join(""), "</dl>") : "";
}
