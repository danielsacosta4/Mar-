# "Albums with a memory": the merged design (by the planner, from three designs and two experiments)

Owner's decision, final: THEIR SERVER reads the listening history, once for all devices. One person, not a developer.
Sources beside this file: facts-*.json, design-*.json, prove-*.json (experiments on a real Navidrome 0.64.2/0.66.0 and the live LB API).

## Two releases, so that the part without a server change can go first
- **1.11.0 "Names that lead somewhere"**: app only. No installer change, nothing for the owner to do.
- **1.12.0 "Your history"**: the server program, album/artist stories, month pages.

## 1.11.0 Names that lead somewhere
1. Album credits (creditsHtml): fixed order (Released, Label, Genre also when single, Composer, Lyrics, Conductor, Arranger, Producer,
   Engineer, Mixed by, Remixer, DJ mix, Director, then instruments by number of songs); every name a link; first 4 names, "and 6 more"
   is a button that opens the row; after 8 rows "All credits". Plain text for n/a, Various..., [Unknown Artist], names over 60 characters.
   Header line: year and genre become links.
2. A person = #/artist/<id> (Navidrome uses one id for artist and credits). After the page is drawn: one search3 (name split on
   non-letters, words with the 14 special letters dropped, rest quoted, songCount 500), kept only where the id matches; section
   "Also Credited On" by role, newest first, 24 then "Show all". Credit-only person (getArtist: albumCount 0): line "Producer,
   composer · 5 albums", Play plays the credited songs, no Radio, no "Not in Your Library". Names with no searchable word (e.g. 坂本龍一):
   collected in memory during the Catalog read, only those.
3. Labels and years: Catalog v3 keeps year shown and label numbers per album (asks albumCount 500 in the search3 calls it already
   makes); accepts v2 while it re-reads. Pages #/label/<name> and #/from/<year> (with a link to the decade). No extra requests.
4. Genre page pages through to the end (today it stops at 120 albums); decade page takes its albums from the Catalog by the year shown.

## 1.12.0 Your history
**Server: ONE program, ONE service.** build/mare-story.py -> /usr/local/bin/mare-story, mare-story.service (User=mare, always on,
127.0.0.1:7345, Restart with a long pause). It reads LB hourly in a thread and answers the app. Python 3 is probably missing in the
container (the globe job was never set up there): the unit installs it itself before starting (root step), quietly retrying.
Caddy: handle /story/* -> that port. No other route changes. Installed by the hourly self-update (install_story_local, called from
apply_local after the health check) and by the host command.
- App -> server: sign-in (Navidrome u/t/s) in a header or body, never in the address; checked with Navidrome's ping, a yes remembered
  1 h in memory. Only the Navidrome user who turned it on can read, change or delete it.
- Turning it on: one tap in a sheet shown once (and in Settings): "Your Maré server reads your ListenBrainz history once and keeps it up to
  date for all your devices. Only you can open it." Buttons "Not now" / "Read my history". The app sends the LB user name.
- First read: listen-count first. Up to 10,000: pages of 1,000, 1.2 s apart. Above: LB's export, as LB asks since Sept 2026: needs
  the LB token, sent by the app in the body, kept in memory only, never written; the export id is saved; after a restart the app sends
  the token again by itself. LB e-mails the owner once. Unknown how long it takes: no promise, only "waiting". If it fails: newest
  10,000 by pages, stories say "since at least", Settings offers "Try again".
- Nothing is shown until the read is complete.
- Refresh: hourly, forward with min_ts from 3 days before the newest play; once a day the last 30 days; repeats dropped by
  second + recording_msid. listen-count drift is shown in Settings with "Read again".
- File: /var/lib/mare/story (700/600, never served by Caddy): every play exactly as LB has it, compact:
  {v, user, at, count, oldest, artists[], albums[], songs[[artist, title, album, seconds]], l[seconds since previous, song no, ...]}
  about 116 KB gzip for 20,000 plays, 504 KB for 100,000. All rules (matching, duplicates, time zone) live in the app.
**App: app/story.js.** Story.load() from Cache Storage 'mare-story' after start, Story.sync() 3 s later and hourly; typed arrays; index by
artist. Listens.each(from, to) takes everything it can from it and asks LB only for what came after, so Your Year, On This Day, Moments and
Recently Played get faster and work offline; without the file they work as today.
- Matching for an album page, no requests: each song's own artist + title (norm, raw text if norm is empty) against the ledger; the
  play counts for this album when its release name is this album: exact, then without album.version's " (...)", then norm/sameAlbum;
  never across live / remix / acoustic / demo / re-recorded; exact only when the library has two albums that norm to the same name.
  Plays of the same songs from other releases are said separately. In doubt: nothing.
- Double scrobbles (same song again sooner than half its length, 30 s when unknown) are not counted.
**Album page block "Your history"**: FIRST PLAYED March 2019 / PLAYED MOST November 2021 / LAST PLAYED 3 December 2026 / IN ALL 214 songs played;
dates link to the month page; one column per year when the history covers 3+ calendar years, one ink, spoken as text. Computer: coloured column
under "Your rating" (after the songs from ~1618 px). Phone: after the songs, before the notes; header line "1979 · Fado · first played 2019".
One line above when true: "Not played for 4 years." / "Back after 4 years." / "New to you this month." Special cases: "Not played yet. In your
library since 4 October 2026." / "One song from it, on 12 May 2024." / "All of it in May 2024: 11 songs played." / SINCE AT LEAST when the first
play is within 60 days of the start of the whole history. The old "N songs played" and "last played" go away when the block shows.
Drawn together with the page (wait at most 150 ms), otherwise left out until the next opening: nothing jumps.
**Artist page**: same block at the top of the left half (computer), directly under the header (phone, biography moves below Top Songs: owner's yes
pending), plus MOST PLAYED ALBUM.
**Month page #/year/2026/10** from Your Year's columns: "Your 2026" link, title, plays; the twelve columns with this month marked; Albums (12);
Songs (10) with "Play this month"; First Heard This Month; "Also played" for what isn't in the library; empty and current month worded.
**Settings line** "Listening history": off / reading / waiting for ListenBrainz / kept since ... / failed + Try again / Stop and delete.
**Fixed along the way**: Your Year loses plays of albums with guests (matchAlbums).

## Not in it
Now Playing, player, menu, playback: untouched. Rankings, percentages, hours. Navidrome's own dated history (needs the password). Globe lookups on
the server. Merging label spellings.
## Tests
test_round20 (links; mock with credits, shuffled roles, 300-album genre), test_round21 (stories, months, offline, time zones), test_round21_server
(the real program in a scratch root: refused sign-ins leak nothing, small/large/failed export, late and deleted plays), test_selfupdate (service
installed, second update keeps the data, rollback), test_legacy (iPhone 6), real Navidrome credit search, upgrade rehearsal with real Caddy.
