/* 背景で架空の試合の映像を流す。画面を開き終えてから読み、止めた選択は端末に残す。 */
(() => {
  'use strict';
  const key = 'collespo.ground';
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const tall = matchMedia('(max-aspect-ratio: 1/1)');
  const saved = () => { try { return localStorage.getItem(key); } catch (_) { return null; } };
  const save = value => { try { localStorage.setItem(key, value); } catch (_) { /* この画面の間だけ効く。 */ } };
  const start = () => {
    const box = document.createElement('div');
    box.className = 'site-ground';
    box.setAttribute('aria-hidden', 'true');
    const video = document.createElement('video');
    video.muted = video.loop = video.playsInline = true;
    video.preload = 'none';
    video.tabIndex = -1;
    box.append(video);
    document.body.prepend(box);
    // 見た目のファイルを読めなかった時に、映像が本文の中へ大きく出ないようにする。
    if (getComputedStyle(box).position !== 'fixed') { box.remove(); return; }
    document.documentElement.classList.add('has-ground');
    // 本文の側で余白を取っているページでは、ボタンと注記にも余白を付ける。
    document.documentElement.classList.toggle('ground-flush', parseFloat(getComputedStyle(document.body).paddingLeft) < 8);

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ground-toggle';
    const tools = document.querySelector('.theme-tools');
    if (tools) tools.prepend(button);

    const note = document.createElement('p');
    note.className = 'ground-note';
    note.textContent = '背景の試合の映像はAIで作った架空のものです';
    document.body.append(note);

    // 通信の節約や「動きを減らす」の設定では、止まった絵だけにする。ボタンで流せる。
    let playing = saved() ? saved() === 'on' : !(still.matches || navigator.connection?.saveData);
    // 次のページでも同じ映像を続きから流す（読み直しも減る）。
    let kept = {};
    try { kept = JSON.parse(sessionStorage.getItem(key)) || {}; } catch (_) { /* 最初から流す。 */ }
    // a は野球を1場面まぜた物、b と c はサッカーだけ。ページの種目に合う物から選ぶ。
    const path = location.pathname;
    const one = /^\/players\/./.test(path) && !/\/index\.html$/.test(path);
    const club = document.querySelector('a[href^="/clubs/"]');
    const picks = /^\/(soccer|clubs|football-competitions|watch-champions-league)/.test(path) || (one && club) ? ['b', 'c']
      : /^\/(standings|topics)/.test(path) || one ? ['a'] : ['a', 'b', 'c'];
    const same = picks.includes(kept.pick);
    const pick = same ? kept.pick : picks[Math.floor(Math.random()*picks.length)];
    if (!same) kept = {};
    window.addEventListener('pagehide', () => {
      try { sessionStorage.setItem(key, JSON.stringify({pick, shape, at: video.currentTime})); } catch (_) { /* 次は最初から。 */ }
    });
    let shape = '';
    const show = () => {
      const now = tall.matches ? 'tall' : 'wide';
      if (now !== shape) {
        shape = now;
        video.removeAttribute('src');
        video.classList.remove('on');
      }
      button.textContent = playing ? '背景を止める' : '背景を動かす';
      if (!playing || document.hidden) { video.pause(); return; }
      if (!video.getAttribute('src')) {
        video.src = `/bg/${shape}_${pick}.mp4`;
        if (kept.shape === shape && kept.at > 0) video.currentTime = kept.at;
        kept = {};
      }
      video.play().catch(() => { /* 省電力などで流せない時は止まった絵のまま。 */ });
    };
    video.addEventListener('playing', () => video.classList.add('on'));
    button.addEventListener('click', () => { playing = !playing; save(playing ? 'on' : 'off'); show(); });
    tall.addEventListener('change', show);
    document.addEventListener('visibilitychange', show);
    show();
  };
  if (document.readyState === 'complete') start();
  else window.addEventListener('load', start, {once: true});
})();
