(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const tabs = Array.from(document.querySelectorAll('#svc-tabs .os-tab'));
  const panels = tabs.map(t => document.getElementById(t.getAttribute('aria-controls')));
  const layout = $('#svc-layout'), actions = $('#svc-actions'), form = $('#form-servico');
  if (!tabs.length || !form) return;
  const KEY = 'autoseg:svc-aba:' + location.pathname;
  const slugs = ['servico', 'catalogo', 'valores', 'relatorio', 'opcoes'];
  let atual = 0;

  function ativar(i, foco) {
    atual = i;
    panels.forEach((p, k) => {
      if (!p) return;
      p.hidden = k !== i;
      p.setAttribute('aria-hidden', k === i ? 'false' : 'true');
    });
    tabs.forEach((t, k) => {
      t.classList.toggle('active', k === i);
      t.setAttribute('aria-selected', k === i ? 'true' : 'false');
      t.tabIndex = k === i ? 0 : -1;
    });
    const opcoes = tabs[i] && tabs[i].getAttribute('aria-controls') === 'svc-panel-5';
    layout.classList.toggle('wide', opcoes);
    actions.hidden = opcoes;
    try { sessionStorage.setItem(KEY, String(i)); } catch (_) {}
    if (foco) tabs[i].focus();
  }
  tabs.forEach((t, i) => t.addEventListener('click', () => ativar(i)));
  $('#svc-tabs').addEventListener('keydown', e => {
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    let d = null;
    if (e.key === 'ArrowRight') d = (i + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') d = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') d = 0;
    else if (e.key === 'End') d = tabs.length - 1;
    if (d === null) return;
    e.preventDefault(); ativar(d, true);
  });
  let ini = slugs.indexOf(location.hash.slice(1));
  if (ini < 0) { try { const s = parseInt(sessionStorage.getItem(KEY), 10); if (s >= 0 && s < tabs.length) ini = s; } catch (_) {} }
  ativar(ini < 0 ? 0 : ini);

  form.addEventListener('invalid', e => {
    const p = e.target.closest && e.target.closest('.os-panel');
    const i = panels.indexOf(p);
    if (i >= 0 && i !== atual) ativar(i);
  }, true);

  const note = $('#svc-note');
  const base = note ? note.textContent : '';
  form.addEventListener('input', () => {
    if (actions) actions.classList.add('dirty');
    if (note) note.textContent = 'Alterações não salvas · ' + base.replace(/^.*? · /, '');
  });

  const val = id => (document.getElementById(id) || {}).value || '';
  const set = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };
  const brl = v => {
    const n = Number(String(v).replace(/[^\d,.-]/g, '').replace(/\.(?=\d{3}\b)/g, '').replace(',', '.'));
    return isNaN(n) ? 'R$ 0,00' : n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
  };
  function atualizar() {
    const nome = val('c_nome').trim() || 'Sem nome';
    const cat = val('public_category').trim();
    const fixo = val('c_public_price_mode') === 'fixo';
    const un = val('c_quantity_unit').trim() || 'un';
    const qtd = `${val('c_min_quantity') || 1} – ${val('c_max_quantity') || 1} ${un}`;
    set('tk-nome', nome); set('tk-cat', cat || 'Sem categoria');
    set('tk-modo', fixo ? 'Preço fixo' : 'Sob orçamento');
    set('tk-preco', brl(val('c_preco_servico'))); set('tk-qtd', qtd);
    const pubEl = $('#c_published');
    const pub = Boolean(pubEl && pubEl.checked);
    const st = $('#tk-status');
    if (st) {
      st.className = 'os-status ' + (pub ? 'status--concluida' : 'status--pendente');
      st.innerHTML = '<i class="dot"></i>' + (pub ? 'Publicado' : 'Rascunho');
    }
    set('pv-nome', nome); set('pv-cat', cat); set('pv-desc', val('c_descricao'));
    set('pv-preco', fixo ? 'Preço fixo' : 'Sob orçamento'); set('pv-qtd', qtd);
  }
  ['c_nome','c_descricao','public_category','c_public_price_mode','c_quantity_unit','c_min_quantity','c_max_quantity','c_preco_servico','c_published','c_public_visit_fee_included']
    .forEach(id => { const el = document.getElementById(id); if (el) { el.addEventListener('input', atualizar); el.addEventListener('change', atualizar); } });
  atualizar();

  const foto = $('#foto-publica'), box = $('#pv-photo');
  if (foto && box) foto.addEventListener('change', () => {
    const f = foto.files && foto.files[0];
    if (!f || !f.type.startsWith('image/')) { box.style.backgroundImage = ''; box.classList.remove('has-img'); return; }
    box.style.backgroundImage = 'url("' + URL.createObjectURL(f) + '")'; box.classList.add('has-img');
  });
  const removerFoto = document.querySelector('[name="remover_foto_publica"]');
  if (removerFoto && box) removerFoto.addEventListener('change', () => {
    if (removerFoto.checked && !(foto && foto.files && foto.files.length)) {
      box.style.backgroundImage = ''; box.classList.remove('has-img');
    }
  });
})();
