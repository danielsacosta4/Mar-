/* STAND-IN for the Studio display: replaced by the real display bundle (built from the studio project). It implements
   the same window.Studio interface (see the top of studio.js) with the least possible: the song's title and one level
   bar fed from audio.node, so Maré's side can be tested end to end. */
'use strict';
(() => {
  let st = null;
  window.Studio = {
    standIn: true,
    open({ el, audio, info, close }) {
      this.close();
      const an = audio.ctx.createAnalyser();
      an.fftSize = 2048;
      audio.node.connect(an);
      el.innerHTML = '<div class="sd"><p class="sd-q"></p><h1 class="sd-title"></h1><p class="sd-sub"></p><div class="sd-bar"><i></i></div><p class="sd-db"></p></div>';
      const buf = new Float32Array(an.fftSize), $ = (s) => el.querySelector(s);
      st = { an, node: audio.node, raf: 0, level: 0, frames: 0, close };
      let last = '';
      const frame = () => {
        an.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length), db = rms > 0 ? 20 * Math.log10(rms) : -Infinity;
        st.level = rms; st.frames++;
        $('.sd-bar i').style.width = `${Math.max(0, Math.min(100, (db + 60) / 60 * 100))}%`;
        $('.sd-db').textContent = isFinite(db) ? `${db.toFixed(1)} dBFS` : 'silence';
        const s = info(), key = s ? `${s.id}|${s.quality}|${s.tint}` : '';
        if (key !== last) {
          last = key;
          $('.sd-title').textContent = s ? s.title : 'Nothing playing';
          $('.sd-sub').textContent = s ? [s.artist, s.album, s.year].filter(Boolean).join(' · ') : '';
          $('.sd-q').textContent = s ? s.quality : '';
          if (s?.tint) el.style.setProperty('--sd-tint', s.tint);
        }
        st.raf = requestAnimationFrame(frame);
      };
      frame();
    },
    close() {
      if (!st) return;
      cancelAnimationFrame(st.raf);
      try { st.node.disconnect(st.an); } catch { /* already */ }
      st = null;
    },
    level() { return st ? st.level : 0; },
    frames() { return st ? st.frames : 0; },
  };
})();
