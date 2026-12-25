# Unfinished work, 25 Dec 2026 (stopped because the owner asked). Delete this folder before a release.
1.11.0 is live on main (`0a2fb30`; 1.10.1 before it = `ccba389`). Its installation on the owner's server was not seen yet: read /update.json.

## 1.11.1 (the server program): built, 228 checks ok on Python 3.11-3.13. The last two checkers were stopped half way. What their runs showed, NOT yet repaired or judged:
- Power cut within ~30 s after the update: mare-story, mare-story-setup and both units can be left EMPTY (0 bytes), and the hourly check then says "current" and never repairs them
  (/story stays 502 until the next release; music and app are fine). Idea: sync -f in put(), and let the hourly check reinstall files that are empty.
- Many old plays coming in late (85 into a history of 9,000; 120 into 12,500): after 30 days they are still missing and `partial` says false. Is the 1% tolerance too wide?
- ListenBrainz sends odd answers for its older pages (400, {"payload": null}): new plays then arrive up to 24 h late instead of within the hour.
- Seen right: the update 1.11.0 -> 1.11.1 -> 1.12.0 under a real systemd, Python missing, apt cut off at any moment and finished by the next hourly check, Caddy never restarted for it.
- Not reached: memory with 256 MB while importing, crash loop, journal content, going back and forward again.

## 1.12.0 (Your history): CONTRACT-112.md says what to build, build-notes.md is what the builders told each other.
- app/story.js (E): written, 24 of 25 albums and all 92 months right in the independent test. Open: points 1 and 2 of T's last note, the hooks in timemachine.js / moments.js / recent.js / discover.js.
- app/past.js, app.js, names.js, extras.js (F): first version of the blocks and the month page. Open: the styles in app.css, pictures, test/test_round23_pages.py.
- test/mock_story.py, test/test_round22_story.py (T): work; cases after 1 not run yet.
- Afterwards: three attackers (numbers, pages, old data and speed), all suites in three browsers, rehearsal, CLAUDE.md, preview for the owner. Live only on "push it live".
