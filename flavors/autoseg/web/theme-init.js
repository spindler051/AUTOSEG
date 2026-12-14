(() => {
  'use strict';
  const root = document.documentElement;
  const publicKey = 'autoseg.public-catalogue.theme.v1';
  let pref = root.dataset.preferenciaTema || root.dataset.tema || 'auto';
  if (pref === 'auto') {
    try {
      const saved = localStorage.getItem(publicKey);
      if (saved === 'auto' || saved === 'claro' || saved === 'escuro') pref = saved;
    } catch (_error) {}
  }
  const dark = pref === 'escuro'
    || (pref === 'auto' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  root.dataset.tema = dark ? 'escuro' : 'claro';
  root.dataset.preferenciaTema = pref;
})();
