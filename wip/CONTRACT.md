# Contract for the builders (24 Dec 2026). It wins over DESIGN.md; CHANGES-v2.md explains the reasons.
Repo (names, 1.11.0): /home/user/Mar-  .  Server program (1.11.1): build/mare-story.py there.
House rules: CLAUDE.md. Static vanilla JS, no framework. The app must also survive esbuild safari12 (iPhone 6): no :has(), no IndexedDB, no flex-gap-only
spacing that breaks the layout, no scrollIntoView options. Hover fills only inside @media (hover: hover). Close sheets only through their done/_done.
Outside text only through esc()/plainText(). Comments: English, short, say WHY. Never git commit, push, stash, checkout or switch branches: the
coordinator does. Never touch app/legacy/ or mare.sh by hand (build/build.sh makes them; only the coordinator runs it in /home/user/Mar-).
Never contact the owner's servers (*.servidorcasinha.com), never ListenBrainz/MusicBrainz for the owner's account. No e-mails. Test servers: own ports,
stop only processes you started (by pid). Checks that take long: split them and run side by side; aim at about a minute each. Never weaken a test.
Playwright is installed (test/browser.py picks the browser). Look at every picture you take (Read it), deviceScaleFactor 1 is enough.

## A. Catalog v3 (app/collection.js:38-104)
Catalog.data = { v:3, at, scan, songs, albums, rated, labels:[name…], people:[id…], genres:[name…] }
- build(): the same search3 calls also ask albumCount:500 + albumOffset (stop asking for albums once fewer than 500 came). No extra requests.
- albums[id] keeps its 16 fields; new a[16] = year shown (album.year, 0 when unknown), a[17] = label numbers (index into labels), [] when none.
- people = ids found on 2 or more DIFFERENT albums, in contributors[].artist.id, artists[].id, albumArtists[].id (album's own artist included).
  A person whose name has no searchable word (Names.words(name) === '') only when they are album artist of something.
- labels = every label in the library as tagged (names with n/a-like values dropped, see Names.plain); genres = names on 2+ albums.
- load() accepts v 2 and v 3 (v 2 keeps working for quality labels, smart.js, hicheck.js, Growth …); ensure() treats v < 3 as stale.
- Reading: Catalog.named() -> true when data is v 3. Catalog.person(id), Catalog.genre(name) -> true when it leads to 2+ albums.
  Catalog.byLabel(name), Catalog.byYear(from, to = from) -> [{ id, name, artist, coverArt, year }] newest first, then by artist and name.
  Catalog.labelCount(name), Catalog.yearCount(y). All of them false / 0 / [] when not named(). Work out the counts once per data object.
- Size: a library of 3,000 albums and 40,000 songs must still fit; measure the characters added.
## B. app/names.js (loaded last), its styles in app/app.css, the pages #/label/<name> and #/from/<year>
Globals: albumMeta(a, songs), creditsHtml(a, songs) (both called by View.album), Names, View.label, View.from, a wrapper around View.artist.
Names.words(name) -> the quoted search3 query (split on anything that is not a letter or digit; drop words holding Æ Ð Ø Þ ß æ ð ø þ Ł ł Œ œ ẞ or
CJK characters; '' when nothing is left). Names.plain(name) -> true for n/a, unknown, [Unknown Artist], Various…, names over 60 characters.
Names.link(...) -> <a> or plain text. A link only when it leads to 2+ albums (Catalog), never while offline (Offline.offline), plain until named().
- Credits: fixed order Released, First released, Label, Genre(s) (also a single one), Composer, Lyrics, Conductor, Arranger, Producer, Engineer,
  Mixed by, Remixer, DJ mix, Director, then instruments / performers by number of songs (ties by name). Navidrome shuffles ROLES on every call;
  people inside one role keep their order. First 4 names, then "and 6 more"; after 8 rows one button "All credits". Both do the same: everything
  opens, stays open on Back during this visit, focus moves to the first new name. displayComposer (no contributors) stays plain text.
  The Released / First released date whose year equals a.year links to #/from/<a.year>.
- Header line: year and genre are links on computers only (on .touch they take no taps and look like text). At least 40 px between tap lines on touch.
- Person = #/artist/<id>. getArtist says albumCount 0 -> a page of its own, drawn only when the search has answered: line "Producer, composer · 5
  albums", name, Play (shuffled credited songs), no Radio, no photo area unless Navidrome has a picture, section "Credited On". An artist with albums:
  the page as today, then "Also Credited On" for albums that aren't in their own discography (roles there; "Artist" when they only sing on a song).
  One grid, newest first, each album once, the role(s) on the card, "2 songs" in grey only when it isn't the whole album (rule in draw-names.json),
  24 cards then "Show all" (stays open on Back). Search: search3 songCount 500 (page on with songOffset), artistCount 0, albumCount 0; keep only songs
  where the id is in contributors / artists / albumArtists. Cached like other reads (API.call cache). Nothing on screen may jump when it arrives.
- Label page: "Label · 12 albums", name, grid (year, title, artist, quality tags). Year page: "Year · 12 albums", the year, link "The 1970s".
  While the Catalog is being read for the first time: "Reading your library…" and it fills in when done; only then.
- Drawings and styles to reuse: memory/draw-names/ (names.css, app/names.js, *.png, rejected: credits by role), memory/draw-album/story.css (links,
  credits as a ruled list on phones, All credits), draw-*.json (decisions, problems). They are drawings: check everything, the contract wins.
## C. Lists and Your Year, mock and tests
- View.genre (app.js) shows every album of the genre: draws in steps like View.albums (load-more watcher), not all requests at once. View.decade: from
  Catalog.byYear when named(), all of them, newest first; else today's byYear request.
- matchAlbums (timemachine.js; also used by moments.js): add up entries with the same normalised album name and a shared artist first (no requests),
  then match, stop when enough. An album with guests ("Rosa Teles", "Rosa Teles feat. X") then counts all its plays.
- test/mock_names.py, switched on in test/mock_server.py by GET /__names?1: contributors on songs (roles shuffled on every answer), recordLabels, genres[],
  artists[] / albumArtists[], a credit-only producer, an artist who also produced others, a compilation guest, Jørgen/坂本龍一-like names, one 300-album
  genre, 30+ albums of one person, an album with 14 roles, "Columbia/Legacy", a year where byYear and the shown year differ. Off = exactly today's mock.
- test/test_round20.py (CASES=…; prints ok / PROBLEM lines like test_round19; add it to test/run.sh): everything under A, B, C above, also legacy.
## D. build/mare-story.py (1.11.1, finished 25 Dec 2026; in /home/user/Mar- on the working branch)
The comment at the top of build/mare-story.py is the interface, and it wins. What the app must know besides:
- health: `age` grows while the history is off; that is no fault. enabled = MARE_VERSION >= 1.12.
- need "export": ask ListenBrainz for a NEW export (POST /1/export/), wait until it is ready, hand over its number + token with start. After a copy that left
  `partial` true NEVER take an older one from ListenBrainz's list: two old copies that lack the same plays would be taken for the whole history.
- start with an export: taken true = on its way. taken false + need "" = not needed. taken false + need "export" = keep it, hand it over again in an hour.
- At most three exports are taken in an hour. The program deletes an export at ListenBrainz after reading it.
- partial can be true with need "": a small history, or a reading that is on its way. Then only say that some are missing; there is nothing to do.
- a note can stand beside "ok" (the history stays and is shown). In "waiting" it is about the last try: "What went wrong at the last try: ...".
- a name change: state "reading", `user` stays the old name until ListenBrainz has answered; an unknown name leaves the old history as it was.
- 401: Navidrome refused this sign-in; 429: too many wrong ones, wait 25 s; 503: Navidrome is away; 507: disk full, nothing was changed; 409: too old.
- three days in "waiting": then the newest 10,000 plays, partial true, need "export".
## E. Installer for D (build/mare.sh.in, build/build.sh, test/test_selfupdate.sh; in the worktree)
- mare-story travels inside mare.sh like mare-geo. install_story_local (from apply_local, after the health check) and push_story (host command): program, unit
  mare-story.service (User=mare, Restart=always, RestartSec=30s, StartLimitIntervalSec=0, NoNewPrivileges, OOMScoreAdjust=500, LogLevelMax=notice, StateDirectory;
  no mount-based hardening), root oneshot mare-story-setup.service (dpkg --configure -a; apt-get with DPkg::Lock::Timeout and Acquire timeouts; 30 min limit;
  checks that /usr/bin/python3 exists; then enables and starts mare-story). Everything started with --no-block: an update never waits for it and never fails because of it.
- mare-update retries mare-story-setup hourly while python3 is missing. The service is restarted only when program or unit changed. A roll-back to an older release
  leaves a harmless service (it checks MARE_VERSION). The Caddyfile already has the /story/* route: do not change caddyfile().
