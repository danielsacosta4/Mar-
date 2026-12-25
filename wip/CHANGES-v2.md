# Changes to DESIGN.md after three critics (server critic + drawings still to come). Owner's Navidrome is 0.64.1 (seen in ping, 24 Dec).
ORDER: 1.11.0 names (app only) -> 1.11.1 server program alone, unseen, /story/state answers "off", checked once on the owner's server -> 1.12.0 history (app only).
NUMBERS (one resolver "ledger release -> library album" used by album page, month page, Your Year):
- exact name (minus album.version) -> name without an EDITION ending (remaster, deluxe, expanded, anniversary, reissue, hi-res, edição...), never across live/acoustic/re-recorded in EN/PT/ES; equality only, no prefix rule; two library albums left -> no story on either.
- plays are a SET, each counted once per album. Doubles dropped once, when the file is opened. hist.* ignored and deleted when the file is in use.
- per song = larger of file and Navidrome; rows show that number; total = sum of rows. Last played = latest of file, Navidrome, just sent.
- FIRST PLAYED as a fact only if released/added after the history starts and no earlier play from another release and Navidrome's count isn't larger; else value "March 2019 or before".
- recorded stretches (gap of 60+ days without any play = hole; <50 plays ignored); no "came back" across a hole.
- PLAYED MOST only when clearly ahead. "Not played yet." only if everything is zero. Navidrome has plays but file none -> page as today.
WORDS: only extra line kept: "You came back to it after 4 years." Cut "Not played for", "New to you", "In your library since". "Played only in May 2024: 11 songs." "You played one song from it, on 12 May 2024." SONGS PLAYED 214. Month title "November 2021", link "All of 2021".
PLACE: >=981 px under Your rating; narrower after the songs. One element. No waiting: with the page if in memory, else added when it can't move anything on screen. Phone header "first played 2019" = button that scrolls (only when certain).
ARTIST PHONE: biography and Top Songs stay; Your History follows Top Songs (question to the owner disappears).
COLUMNS only when played in 3+ different years.
NAMES: link only those leading to 2+ albums (Catalog v3 keeps ids of people on 2+ albums, labels, years); thin underline; touch padding; header year/genre links on computers only. One grid "Credited On", each album once, roles under its title. One button "All credits"; stays open on Back; focus moves. restoreScroll stops at first touch.
CUT: names without searchable word (plain text unless album artist); drift figure; daily 30-day job; app sync on a timer (start/return, copy older than 6 h).
SERVER REFRESH: hourly listen-count; changed -> newest 1,000, replace from its oldest second on.
MOVED to 1.11.0: guest-album fix in Your Year (no extra requests, stop at 12).
SEAMS: 1.11.0 A collection.js Catalog v3; B app/names.js; C genre/decade paging + tests; coordinator adds hooks in app.js first. 1.12.0 D server; E story.js reading/matching; F blocks + month page. Mocks in test/mock_names.py, test/mock_story.py; /story/ answers 404 unless switched on. build.sh stops when the script lists differ.
EXPORT (>10,000 plays): only if the owner has more than 10,000 plays.
SERVER TEST (prove-service.json): works. 24-34 MB idle, 38 MB peak with SQLite + separate build process (582 MB if kept in memory). Rules: Authorization header "Subsonic u,t,s" (never own header, never URL: Caddy logs others on 502); POST to Navidrome; max 3 wrong questions per user in 25 s, good ones 5 min (else 5 wrong tries lock Navidrome sign-in = music stops); app treats 401/429 as "later", HTML answer = no service yet; version check before download (WebKit ignores ETag); SIGQUIT to Caddy before restart (5 s gap -> 0.03 s); unit prove-service/units/mare-story.service + mare-python helper; start with --no-block; no mount-based hardening; sw.js must leave the path alone. SIDE FINDING to fix in 1.11.1: Caddy writes /rest sign-ins (u,t,s) into the container journal whenever Navidrome is down.
OWNER (24 Dec): over 10,000 listens -> the export IS built, in the server step (1.11.1); fallback newest 10,000 with 'or before' dates.
SERVER CRITIC + DRAWINGS (24 Dec, final):
- 1.11.0 also carries the ONE Caddyfile change (its User-Agent changes with major.minor anyway, so Caddy restarts then): /story/* route, grace_period 1s, fixed User-Agent "Mare/1", sign-ins kept out of the journal, SIGQUIT before the restart. 1.11.1 and 1.12.0 leave Caddy alone. Until the service exists /story answers 502 = "not available".
- Python installed by a separate root oneshot mare-story-setup (dpkg --configure -a, DPkg::Lock::Timeout, 30 min limit, --no-block), retried hourly by mare-update while python3 is missing. NOT in ExecStartPre.
- install_story_local restarts the service only when program or unit changed; /story/state reports the program version.
- "reading since" written to disk before the first request; no full read twice within an hour; temp file + rename; reader catches and records every error. OOMScoreAdjust=500; ZIP to disk, line by line; 100,000-play test fails above 80 MB.
- Token: the APP asks LB for the export and checks on it through /lb while Maré is open; hands export number + token to the server only when it is ready, for the download only. After 3 days without a result: newest 10,000. Token only when this device's LB name equals the server's.
- Disconnecting LB asks: "Also stop and delete the history on your server?" Copy tied to the Navidrome user, deleted at sign-out; "off" makes every device drop its copy; the LB export deleted after download. A Navidrome admin can stop and delete, not read. Service does nothing while MARE_VERSION < 1.12.
- /story refusal never opens the sign-in screen.
- Pictures kept: album 3-in-a-row at 420-719 px; "Also Credited On" one grid with roles on the card; month masthead with columns beside the title, "Your 2026" link above; phone month: 6 covers + "Show all 16"; artist one column up to 1200 px (also fixes hidden names beside 5 stars); credits as a ruled list on phones. .chart-title accent fix (app.css:261).
- Artist page on phones: Your History AFTER Top Songs (not as drawn).
