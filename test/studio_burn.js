/* Test only, never part of the app: served by test/mock_server.py at /__studio-burn (Maré's own page plus this file).
   Maré signs in to the mock by itself, plays an album and opens Studio, so the Studio design's burn-in checker
   (burncheck.py: loads one address with ?speed=N, then calls window.__studio.newSong(album, position) every few
   simulated minutes and skips samples while window.__burnBusy() is true) can run against Maré's real Studio:

     python3 burncheck.py http://127.0.0.1:<mock port>/__studio-burn --speed 10 --sim-min 60 --scenario evening

   ?speed reaches the display (build/studio.py lets it through); the music itself plays in real time. The mock's songs
   are made as long as their tags (/__real?1) so a song lasts 47–96 s instead of 8. */
'use strict';
(() => {
  const ALBUMS = ['al1', 'al2', 'al3'];   // three albums, three album colours (blue, yellow, teal covers)
  if (!localStorage.getItem('mare.session')) {
    // demo / secret, as Subsonic token auth: token = md5('secret' + salt)
    localStorage.setItem('mare.session', JSON.stringify({ base: '', user: 'demo', token: 'bae261e21c8f0fe30f1336a6fa04a380', salt: 'burn1' }));
    localStorage.setItem('mare.lbAsked', 'true');
    location.reload();
    return;
  }
  const log = (m) => { (window.__burnLog = window.__burnLog || []).push(`${Math.round(performance.now() / 1000)} s ${m}`); };
  async function play(i, pos) {
    const { songs } = await albumSongs(ALBUMS[((i % ALBUMS.length) + ALBUMS.length) % ALBUMS.length]);
    const k = Math.floor(Math.random() * songs.length), s = songs[k];
    Player.repeat = 'all';
    Player.playList(songs, k, { shuffle: false });
    const at = Math.max(0, Math.min(pos || 0, (s.duration || 60) - 12));
    if (at > 1) {
      const t0 = Date.now();
      while (Date.now() - t0 < 5000 && !(Player.current() === s && Player.audio.readyState >= 1)) await new Promise((r) => setTimeout(r, 100));
      Player.seek(at);
    }
    log(`playing ${s.id} from ${Math.round(at)} s`);
  }
  window.__studio = { newSong: (i, pos) => { play(i, pos).catch((e) => log('play failed: ' + e)); } };
  window.__burnBusy = () => !!(window.Studio && Studio.busy);
  async function start() {
    await fetch('/__real?1');
    await play(0, 0);
    StudioHost.open();
    log('Studio opened: ' + (MareAudio.ctx ? MareAudio.ctx.state : 'no sound path'));
  }
  addEventListener('load', () => setTimeout(() => start().catch((e) => log('start failed: ' + e)), 1500));
})();
