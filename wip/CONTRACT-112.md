# Contract for 1.12.0 "Your history" (25 Dec 2026). It wins over DESIGN.md and CHANGES-v2.md; where it is silent, CHANGES-v2.md, then DESIGN.md.
Base: the git worktree /tmp/claude-0/s/486942762126/scratchpad/wt-story (1.11.0 names + 1.11.1 server program + the two empty scripts). /home/user/Mar- is READ ONLY.
What the listener gets: album pages say when an album was first played, most and last; the same on artist pages; a page for every month; Your Year, On This
Day, Moments and Recently Played answered from the file, at once, on every device. One tap: "Read my history".

## Files and who writes them
E  app/story.js          the file on this device, talking to the server program, all matching and counting. No HTML.
T  test/mock_story.py    history + /story/* + ListenBrainz's export in the mock (see Mock).  T  test/test_round22_story.py (numbers, end to end)
F  app/past.js    everything seen: album block, artist block, month page, the question, Settings line. + its styles at the end of app/app.css
F  test/test_round23_pages.py (pages)
Loaded after names.js, in this order: ... studio.js names.js story.js past.js. The coordinator has already added both to index.html, sw.js and build.sh.
Hooks in older files belong to E for timemachine.js / moments.js / recent.js / discover.js (disconnect), to F for app.js (View.album, View.artist) and names.js
(albumMeta). F calls Story only through the functions below; until E's file works F uses a stub of its own (never committed into app/).
iPhone 6 (iOS 12, Safari 12) must work: no BigInt, no DecompressionStream (the browser unpacks gzip by itself through fetch), no Array.at, no structuredClone,
typed arrays fine. `caches` may be missing (plain http): then the file is only kept in memory for this visit.

## A. story.js: the file
Story.file = null | { user, rev, at, partial, count, oldest, newest, artists[], albums[], songs[[artistNo, title, albumNo|-1, seconds]], at_: Float64Array (UNIX s,
oldest first), song_: Uint32Array }  after dropping doubles (below). Names are ListenBrainz's, untouched.
- Kept in Cache Storage 'mare-story' under /story-file/<encodeURIComponent(navidrome user)> with rev, at and LB user beside it (localStorage 'story' = { rev, at, user, nav,
  got: when fetched }). sw.js must neither touch /story/* requests nor delete that cache on activate. Signing out, another Navidrome user, state "off", or
  LB disconnected on this device -> the copy is dropped and nothing of it stays in memory. The page's own URL params never hold a sign-in.
- Story.load(): opens the copy (single flight) and prepares it in slices of at most ~8 ms (setTimeout between them), so a slow phone never stutters: 100,000 plays, CPU x4,
  no task over 50 ms. Called 1.5 s after start, and by a page that wants it. Resolves true/false.
- Story.sync(force): GET /story/state; when `rev` differs from ours GET /story/plays; else nothing. Runs 3 s after start (after load) and when Maré comes back on
  screen, but only when the last look is over 6 h ago (or force, or state was reading/waiting: then every 5 s while a page shows it, else at the next start). Never
  on a timer while music plays in the background. Offline.offline -> no call.
- Every /story call: header Authorization "Subsonic u=<urlencoded>&t=<token>&s=<salt>" (API's session values), timeout 15 s (plays 120 s), never through API.call (no offline
  notice, no sign-in screen, whatever comes back). Anything that isn't JSON of the right shape (404, 502, HTML from the app fallback) = "no service here". 401/429/503 = later.
- API.base set (Maré opened somewhere else than from its own server) -> no service.
- Doubles: the same artist + title again sooner than half its length (30 s when unknown) after the previous KEPT play of that song is dropped, once, when the file is opened.
- Recorded stretches: a gap of 60+ days without any play ends one; stretches under 50 plays don't count. Story.stretchOf(t) -> { from, to } | null.
- Plays this device has just sent (successful scrobble submissions, and the ones kept for later) since the file's newest: Story.heard(song, at), called from the place in app.js/
  discover.js where a submission succeeds; kept in memory + localStorage 'story.new' (max 200, dropped once the file's newest passes them). They count in everything
  below, so a play of a minute ago shows at once.

## B. story.js: the questions
Local time zone throughout. All answers are plain data; text is made by F. null = "say nothing" (page exactly as in 1.11.0).
Library albums come from Catalog.data.albums (id -> [name, artist, ...], see collection.js; version words via Navidrome's album.version are part of the name).
- Story.releaseOf(name, artist) (the ONE resolver, ledger release -> library album | null; used by album, month, year, moments): exact name -> without " (<album.version>)" ->
  without ONE trailing bracket or " - ..." that holds an edition word (remaster(ed), deluxe, expanded, anniversary, reissue, special/collector's/bonus/complete edition, hi-res, 24-bit,
  mono, stereo; edição, edición, remasterizado/a, aniversário/aniversario, reedição, reedición) and no live / acoustic / unplugged / demo / re-recorded / session / remix / ao vivo /
  en vivo / en directo / acústico / regravado / versão / versión / Taylor's Version word. Then equality of norm() (raw text when norm is empty), never a prefix. The artist: eachArtist() of
  the listen and of the album share the first artist of one; album artist "Various..." accepts any. Two library albums left -> null (and neither page tells a story).
  Two library albums whose names differ only by an edition: the exact name wins for its own, the bare name goes to the album with the bare name.
- Story.album(a, songs) -> null | {
    plays: Map(songId -> n)      per song max(file, Navidrome's playCount); the rows show these
    total                        sum of plays
    first: { at, sure }          at = UNIX s of the first play from this album; sure only when: the album came out (releaseDate/year) or was added (created, unless it was
                                 Navidrome's first scan: Growth's rule in collection.js) AFTER the start of the recorded stretch it lies in, and no song of it was played earlier from
                                 another release, and Navidrome doesn't count more plays than the file, and the file isn't partial, and Navidrome's own `played` isn't earlier
    most: { y, m, n } | null     only when clearly ahead: at least half an album (max(3, songs/2)) more than the next best month, and the plays lie in 2+ months
    last: at                     latest of file, Navidrome's played (album and songs), just heard
    back: years | 0              "You came back to it after N years": the gap before the latest run of plays is >= 2 years (rounded down), that run began within the last 60 days, no
                                 hole in the recording lies in the gap, no play from another release in the gap
    years: { from, n: [..] } | null   songs played per calendar year from the first recorded year to this one; null unless played in 3+ different years; years without any recording = null
    only: null | { kind: 'never' } | { kind: 'one', at } (one play in all) | { kind: 'month', y, m, n } (all plays in one month)
  }
  Which plays: a SET. Every play of a song of this album (its own artist + title: eachArtist share + norm(title) equal, exact title first when norm makes two songs of the album equal;
  Navidrome's title may carry a trailing bracket (subtitle): try without) whose release resolves to this album; each play counted once. 'never' only when file and Navidrome are both zero,
  from any release. Navidrome has plays but the file has none -> null. Plays without a release name count when the song is on only one library album.
- Story.artist(a, albums) -> null | { total, first {at, sure}, most, last, back, years, topAlbum: { id, name, n } | null, only }: every play where one of eachArtist(listen artist) is this
  artist; a joint credit is split only when the whole isn't itself a library artist. sure = the first play lies 60+ days after the start of its recorded stretch.
- Story.month(y, m) -> { total, year: [12 numbers; null = not there yet], albums: [{ key, name, artist, n, id|null }...] most first (guests added up: addUpAlbums), songs: [{ artist, title, n }...]
  top 60, first: [{ artist, at, album, artistId }...] artists heard for the first time ever in that month (none in the first 60 days of a recorded stretch, nor when any part of the credit was
  heard before; library artists only, oldest first), others: names of albums played that aren't in the library, most first }
- Story.months() -> Set of 'y/m' that have plays; Story.firstMonth / lastMonth.
- Speed: album() and artist() under 15 ms on a phone (CPU x4) with 100,000 plays after load (index by normalised title and artist built in load's slices); month() under 60 ms.

## C. What else uses it (E)
Listens.each / years / year / day: when Story.ready(), answered from the file for everything up to its newest second , and ListenBrainz is asked only for what came after `newest`
(one page, when online and the span reaches past it), so all four users (Your Year, On This Day, Moments, Recently Played) work offline and need no paging. The pages handed to onPage look
like ListenBrainz's ({ listened_at, track_metadata: { artist_name, track_name, release_name, additional_info: { duration_ms } } }). hist.<y> made from the file carry src: rev and are remade when
rev changes for the current year, or when they weren't made from the file; hist.* of before are deleted once the file is in use. Without the file: exactly as in 1.11.0.
matchAlbums (month, year, moments, on this day) uses Story.releaseOf first (no request) when the Catalog is there, else as today. Year page "plays" = the same list as the month pages:
the twelve columns must equal the twelve month pages, always.
LB.connected() checks in those four places become "connected or a file is loaded".
LB disconnect: asks (F's sheet) "Also stop and delete the history on your server?" when this user owns one.

## D. Switching on and keeping it going (E does the work, F shows it)
Story.status = { service: null (not looked yet) | false | true, state, done, count, oldest, newest, at, partial, need, note, user, enabled, owner: true|false (403 = false), admin, step }
every change -> window event 'story' (F redraws). Story.start() / stop() / again().
- start(): LB user from LB.cfg().user. POST /story/start {user}. need "export" -> the export dance, on this device while Maré is open, all through LB.base():
  GET /1/export/list -> reuse a completed one ONLY when it was made less than 24 h ago, covers everything (no start_time/end_time) and no copy has been read before (state waiting); a waiting /
  in_progress one is followed; else POST /1/export/ (400 "already requested" = follow the pending one). Save { id, asked } in localStorage 'story.export'. Look first after 30 s, then every 120 s, and
  at every start of Maré; failed -> say so, never ask again by itself. completed -> POST /story/start { user, export: id, token }. taken true -> done with it; false + need "export" -> once an
  hour again; false + "" -> forget it. The token goes nowhere else. Only when LB.cfg().user equals the server's user (any letters' case).
  After a copy that left partial true: always a new export, never from the list. Maré never asks for a second export by itself: only when the listener presses "Try again".
- step (for F): 'asking' (export asked for, not ready), 'handing', '' .
- stop(): POST /story/stop, then the local copy goes.

## E. past.js: what is seen (F)
Words are final: use them. Pictures to copy: memory/draw-album/*.png + story.css + story-draw.js, memory/draw-month/*.png + app/story.css + app/story.js (drawings: check everything).
1. Album block "Your history" (section.story): >= 981 px under "Your rating" in the coloured column, always; narrower: after the songs, before the liner notes. ONE element, moved by the page's
   width (matchMedia listener), no wait: drawn with the page when Story.ready(); when the file arrives later it is added only if nothing visible moves (its place is below the
   screen, or in the coloured column on computers), else at the next visit. Facts: First played "March 2019" or "March 2019 or before" when not sure; Played most "November 2021"
   (left out when null); Last played "3 December 2026"; Songs played "214". Dates link to #/year/2021/11. One line above when true: "You came back to it after 4 years." Cases:
   never "Not played yet."; one "You played one song from it, on 12 May 2024."; month "Played only in May 2024: 11 songs.". Columns per year (years != null), one ink, spoken as text.
   Partial file: every first date says "or before".
   With the block: rows show Story's plays (trackRows option plays), albumMeta loses "N songs played", album-foot loses "last played". Phone header line gets "first played 2019" only when sure:
   a button that scrolls to the block (scrollTop, 44 px touch area). Colours: lettering colour on the album colour; paper + rule after the songs. Also under the songs of a downloaded
   album opened offline (offlineItemView in extras.js).
2. Artist block "Your History": computers: first thing in the left column (#artist-bio column); phones: right after Top Songs (biography and Top Songs stay). Same facts + "Most played album" (link).
3. Month page #/year/2026/10 (View.year gets '2026/10'): link "Your 2026" above, title "October 2026" big, "177 songs played" ("so far" in the current month), "Play this month", the year's
   twelve columns with this month solid; Albums (12, phone 6 + "Show all 16"), "Also played: ..." for what isn't in the library, Songs (10 with plays), "First Heard This Month". Empty month:
   "Nothing played in February 2026." Future months: neither column nor link. In Your Year the twelve columns are links when Story.ready(); note ends "Choose a month to see what you played."
   Months before the file's start (partial): not linked. Without the file: Your Year exactly as in 1.11.0 and #/year/2026/10 shows "Your month" needs the history + the question's button.
   Month names through toLocaleDateString(undefined), as Your Year does today; one helper for all of them.
4. The question (sheet, through the app's sheet helper; close through done): once, 4 s after start, when service true, enabled, state off, LB connected with a token, never asked on this device
   (localStorage 'storyAsked'), no other sheet or Now Playing open, not offline. Heading "Your listening history". Text: "Maré can show when you first played an album, when you played it
   most, and when you last did. For that, your server copies your listening history from ListenBrainz and keeps it up to date. Only you can open it." Over 10,000 plays (listen-count asked first):
   "ListenBrainz will prepare a copy and send you one email about it. Your ListenBrainz token goes to your own server for that download and isn't kept there." Then "You can stop this and
   delete the history in Settings." Buttons "Not now" / "Read my history". After yes: toast "Reading your history. Maré will tell you when it is ready." Once ready (this device started
   it): toast "Your history is ready. Open any album."
5. Settings -> ListenBrainz group, line "Listening history": no service "Not available on this server."; off + button "Read my history"; reading "Reading: 3,000 of 8,412 plays." + Stop; waiting "ListenBrainz
   is preparing a copy of your history. You can close Maré; it carries on when you open it again." + Stop; ok "8,412 plays, since March 2019." + small "Last read today at 18:40." + the note when
   there is one + "Stop and delete"; ok + partial + need export: "The newest 10,000 plays, since March 2024." + "Try again"; failed: the note + "Try again"; other owner: "Another user of this
   server keeps their history here." (admin: + "Stop and delete"). Stop and delete asks first: "Stop and delete your listening history from your server? Your plays stay at ListenBrainz."
   Buttons "Cancel" / "Stop and delete".
6. Touch areas 44 px, hover only in @media (hover: hover), keyboard focus visible on the coloured column (lettering colour), dark edition, 320-1920 px, no sideways scroll, nothing jumps
   (scroll height above the viewport never changes after the first draw).

## Mock (T writes it first: a usable version within the first minutes, so E and F can use it)
test/mock_story.py, switched on in test/mock_server.py by GET /__story?1 (options: n=<plays>, state=off|reading|waiting|ok|failed, partial=1, owner=other, none=1 = 404 like today). Without the switch
/story/* answers 404 exactly as an unknown path does today, so every older suite is unchanged. It serves the REAL program's answers' shapes (header of build/mare-story.py), checks the
Authorization header like the mock's /rest does, counts calls in /__log. And REAL=1 starts build/mare-story.py itself (own scratch root, MARE_ROOT, MARE_LB = the mock's /lb, FAST) and passes /story/* on
to it: used by the end-to-end test. ListenBrainz's side in the same file: listen-count, listens (from the same plays), export/list, export/, export/<id>, download, delete with a token.
The history: believable, fixed seed, 2019-03 to today, plays of the mock's own 12 albums plus some that aren't in the library, with: an album heard every year; one with a gap of 4 years and back
this week; one played only in one month; one song once; one never; one released after the start (sure) and one old (or before); guests; an edition name; a live album; doubles; a hole of
90 days; plays without release; a joint credit; today's play. Export a dict EXPECT of what the pages must say, worked out by independent code (plain loops), not by story.js.
