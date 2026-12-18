(() => {
  'use strict';
  const $=(s,r=document)=>r.querySelector(s);
  const tabs=[...document.querySelectorAll('#cl-tabs .os-tab')];
  const panels=tabs.map(t=>document.getElementById(t.getAttribute('aria-controls')));
  const form=$('#form-cliente'), actions=$('#cl-actions');
  if(!form)return;
  const KEY='autoseg:cl-aba:'+location.pathname, slugs=['identificacao','endereco','contatos','observacoes','avancado'];
  let atual=0;
  function ativar(i,foco){
    atual=i;
    panels.forEach((p,k)=>{p.hidden=k!==i;p.setAttribute('aria-hidden',k===i?'false':'true');});
    tabs.forEach((t,k)=>{t.classList.toggle('active',k===i);t.setAttribute('aria-selected',k===i?'true':'false');t.tabIndex=k===i?0:-1;});
    actions.hidden=Boolean(tabs[i]&&tabs[i].getAttribute('aria-controls')==='cl-panel-5');   // "Avançado" tem formulários próprios
    try{sessionStorage.setItem(KEY,String(i));}catch(_){}
    if(foco)tabs[i].focus();
  }
  tabs.forEach((t,i)=>t.addEventListener('click',()=>ativar(i)));
  $('#cl-tabs').addEventListener('keydown',e=>{
    const i=tabs.indexOf(document.activeElement); if(i<0)return; let d=null;
    if(e.key==='ArrowRight')d=(i+1)%tabs.length; else if(e.key==='ArrowLeft')d=(i-1+tabs.length)%tabs.length;
    else if(e.key==='Home')d=0; else if(e.key==='End')d=tabs.length-1;
    if(d===null)return; e.preventDefault(); ativar(d,true);
  });
  let ini=slugs.indexOf(location.hash.slice(1));
  if(ini<0){try{const s=parseInt(sessionStorage.getItem(KEY),10);if(s>=0&&s<tabs.length)ini=s;}catch(_){}}
  if(ini<0||ini>=tabs.length)ini=0;
  ativar(ini);
  form.addEventListener('invalid',e=>{const i=panels.indexOf(e.target.closest&&e.target.closest('.os-panel'));if(i>=0&&i!==atual)ativar(i);},true);

  const note=$('#cl-note'), base=note?note.textContent:'';
  form.addEventListener('input',()=>{if(actions)actions.classList.add('dirty');if(note)note.textContent='Alterações não salvas · '+base.replace(/^.*? · /,'');});

  const v=id=>((document.getElementById(id)||{}).value||'').trim();
  const set=(id,t)=>{const el=document.getElementById(id);if(el)el.textContent=t||'—';};
  function atualizar(){
    const pj=v('c_tipo_pessoa')==='Jurídica', tipo=pj?'Pessoa jurídica':'Pessoa física';
    const nome=v('c_nome')||'Sem nome', cid=[v('c_cidade'),v('c_uf')].filter(Boolean).join('/');
    set('tk-nome',nome); set('tk-tipo',tipo); set('tk-doc',v('c_documento')); set('tk-tel',v('c_telefone')); set('tk-cid',cid);
    const st=v('c_status'), el=$('#tk-status');
    if(el){el.className='os-status '+({Ativo:'status--concluida',Inativo:'status--cancelada',Prospect:'status--pendente'}[st]||'');el.innerHTML='<i class="dot"></i>'+st;}
    set('sm-nome',nome); const sf=document.getElementById('sm-fant'); if(sf) sf.textContent=v('c_nome_fantasia');
    set('sm-tipo',tipo); set('sm-doc',v('c_documento')); set('sm-tel',v('c_telefone')); set('sm-mail',v('c_email'));
    const rua=[v('c_endereco'),v('c_numero')].filter(Boolean).join(', ');
    set('sm-end',[rua,v('c_complemento'),v('c_bairro'),cid,v('c_cep')].filter(Boolean).join(' · '));
    set('sm-sind',[v('c_sindico_nome'),v('c_sindico_telefone')].filter(Boolean).join(' · '));
    set('sm-adm',[v('c_administradora'),v('c_administradora_telefone')].filter(Boolean).join(' · '));
  }
  form.addEventListener('input',atualizar); form.addEventListener('change',atualizar); atualizar();
})();
