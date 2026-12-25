/* Drawing only: invented stories, the real markup. The builder's Story.html(st) should give this markup. */
const HISTORY_FROM = 2019, NOW = 2026;
const STORIES = {
  al2: { head: ['first played', 2019], facts: [['First played', 'March 2019', '2019/3'], ['Played most', 'November 2021', '2021/11'], ['Last played', '3 December 2026', '2026/12'], ['In all', '214 songs played']],
    years: [23, 41, 67, 12, 0, 0, 38, 33] },
  al1: { head: ['first played', 2019], line: 'Back after 4 years.', facts: [['First played', 'June 2019', '2019/6'], ['Played most', 'August 2020', '2020/8'], ['Last played', '20 December 2026', '2026/12'], ['In all', '96 songs played']],
    years: [14, 52, 19, 3, 0, 0, 0, 8] },
  al3: { head: ['played since', 2019], facts: [['Since at least', 'January 2019', '2019/1'], ['Played most', 'February 2019', '2019/2'], ['Last played', '9 October 2026', '2026/10'], ['In all', '131 songs played']],
    years: [58, 24, 9, 17, 6, 0, 11, 6] },
  al5: { head: ['last played', 2024], only: 'One song from it, on <a href="#/year/2024/5">12 May 2024</a>.' },
  al6: { head: null, only: 'Not played yet. In your library since <span>4 October 2026</span>.' },
};
const storyHtml = (st) => {
  if (!st) return '';
  const top = st.years ? Math.max(...st.years) : 0, y0 = st.from || HISTORY_FROM;
  // Up to 10 years every year is named; beyond that only the first, the best and the last (the best not when it touches an end).
  const N = st.years ? st.years.length : 0, best = st.years ? st.years.indexOf(top) : -1;
  const named = (i) => N <= 10 || i === 0 || i === N - 1 || (i === best && i > 1 && i < N - 2);
  const cols = st.years && st.years.map((n, i) => `<span title="${y0 + i}: ${n} song${n === 1 ? '' : 's'} played"><i${n ? ` style="height:${Math.max(7, Math.round(n / top * 100))}%"` : ''}></i>${named(i) ? `<b>${y0 + i}</b>` : ''}</span>`).join('');
  return `<section class="story${st.only ? ' is-short' : ''}" aria-label="Your history">
    <h2 class="label">Your history</h2>
    ${st.line ? `<p class="story-line">${st.line}</p>` : ''}
    ${st.only ? `<p class="story-line">${st.only}</p>` : `<dl class="story-facts">${st.facts.map(([k, v, m]) => `<div${k === 'In all' ? ' class="story-all"' : ''}><dt>${k}</dt><dd>${m ? `<a href="#/year/${m}">${v}</a>` : v}</dd></div>`).join('')}</dl>`}
    ${cols ? `<div class="story-years" role="img" aria-label="Songs played per year: ${st.years.map((n, i) => `${y0 + i}, ${n}`).join('; ')}">${cols}</div>` : ''}
  </section>`;
};
/* The header line: year, genre and the hint are doors. */
const headLine = (a, genre) => [
  a.year && `<a href="#/from/${a.year}">${a.year}</a>`,
  genre && `<a href="#/genre/${encodeURIComponent(genre)}">${esc(genre)}</a>`,
  STORIES[a.id]?.head && `<button data-act="story-jump">${STORIES[a.id].head.join(' ')}</button>`,
].filter(Boolean).join(' · ');
