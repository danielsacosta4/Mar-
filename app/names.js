/* Maré — names that open something (1.11): the credits of an album, and the pages behind a person, a label and a year.
   Loaded last; wraps View.artist, so a person who is only credited (no albums of their own) gets a page as well. */
'use strict';

// The line under an album's title: year, genre, songs played. (HTML)
function albumMeta(a, songs) {
  const genre = a.genre || songs.find((s) => s.genre)?.genre;
  const plays = songs.reduce((t, s) => t + (s.playCount || 0), 0);
  return esc([a.year, genre, plays && `${plural(plays, 'song')} played`].filter(Boolean).join(' · '));
}

// Credits, the way the back of a sleeve prints them. Only what the files actually say.
function creditsHtml(a, songs) {
  const out = [];
  const date = (d) => d && d.year ? new Date(d.year, (d.month || 1) - 1, d.day || 1)
    .toLocaleDateString(undefined, d.day ? { day: 'numeric', month: 'long', year: 'numeric' } : d.month ? { month: 'long', year: 'numeric' } : { year: 'numeric' }) : '';
  const rel = date(a.releaseDate), orig = date(a.originalReleaseDate);
  if (rel) out.push(['Released', rel]);
  if (orig && a.originalReleaseDate.year !== a.releaseDate?.year) out.push(['First released', orig]);
  const labels = (a.recordLabels || []).map((l) => l.name).filter(Boolean);
  if (labels.length) out.push([labels.length > 1 ? 'Labels' : 'Label', labels.join(', ')]);
  const genres = (a.genres || []).map((g) => g.name).filter(Boolean);
  if (genres.length > 1) out.push(['Genres', genres.join(', ')]);
  const names = {
    composer: 'Composer', lyricist: 'Lyrics', arranger: 'Arranger', conductor: 'Conductor', producer: 'Producer',
    engineer: 'Engineer', mixer: 'Mixed by', remixer: 'Remixer', director: 'Director', djmixer: 'DJ mix',
  };
  const roles = new Map();
  const add = (label, name) => { if (!name) return; if (!roles.has(label)) roles.set(label, new Set()); roles.get(label).add(name); };
  for (const s of songs) {
    if (s.contributors?.length) {
      for (const c of s.contributors) {
        const r = String(c.role || '').toLowerCase();
        if (r === 'performer') add(c.subRole ? c.subRole.charAt(0).toUpperCase() + c.subRole.slice(1) : 'Performer', c.artist?.name);
        else if (names[r]) add(names[r], c.artist?.name);
      }
    } else if (s.displayComposer) add('Composer', s.displayComposer);
  }
  for (const [label, set] of [...roles].slice(0, 12)) {
    const list = [...set];
    out.push([list.length > 1 && /er$/.test(label) ? label + 's' : label, list.length > 5 ? `${list.slice(0, 4).join(', ')} and ${list.length - 4} more` : list.join(', ')]);
  }
  return out.length ? `<dl class="credits">${out.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>` : '';
}
