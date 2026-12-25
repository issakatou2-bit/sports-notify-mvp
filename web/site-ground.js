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

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ground-toggle';
    const tools = document.querySelector('.theme-tools');
    if (tools) tools.prepend(button);

    // 通信の節約や「動きを減らす」の設定では、止まった絵だけにする。ボタンで流せる。
    let playing = saved() ? saved() === 'on' : !(still.matches || navigator.connection?.saveData);
    const pick = Math.random() < .5 ? 'a' : 'b';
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
      if (!video.getAttribute('src')) video.src = `/bg/${shape}_${pick}.mp4`;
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
