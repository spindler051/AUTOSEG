(() => {
  'use strict';

  const STORAGE_KEY = 'autoseg.public-catalogue.cart.v1';
  const MAX_LINES = 50;

  const THEME_KEY = 'autoseg.public-catalogue.theme.v1';
  const THEME_ORDER = ['auto', 'claro', 'escuro'];

  initPublicTheme();

  function applyPublicTheme(preference) {
    const root = document.documentElement;
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const dark = preference === 'escuro' ||
      (preference === 'auto' && media.matches);
    root.dataset.preferenciaTema = preference;
    root.dataset.tema = dark ? 'escuro' : 'claro';
    for (const button of document.querySelectorAll('[data-public-theme]')) {
      const label = button.querySelector('[data-public-theme-label]');
      const text = preference === 'auto' ? 'Auto' :
        (preference === 'claro' ? 'Claro' : 'Escuro');
      if (label) label.textContent = text;
      button.setAttribute('aria-label', `Tema: ${text}. Clique para alternar.`);
      button.setAttribute('title', `Tema: ${text}`);
    }
  }

  function initPublicTheme() {
    const root = document.documentElement;
    let preference = root.dataset.preferenciaTema || root.dataset.tema || 'auto';
    try {
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === 'auto' || saved === 'claro' || saved === 'escuro') {
        preference = saved;
      }
    } catch (_error) {}
    applyPublicTheme(preference);
    for (const button of document.querySelectorAll('[data-public-theme]')) {
      button.addEventListener('click', () => {
        const current = root.dataset.preferenciaTema || 'auto';
        const index = THEME_ORDER.indexOf(current);
        const next = THEME_ORDER[(index + 1) % THEME_ORDER.length];
        try { localStorage.setItem(THEME_KEY, next); } catch (_error) {}
        applyPublicTheme(next);
      });
    }
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const onSystemThemeChange = () => {
      if ((root.dataset.preferenciaTema || 'auto') === 'auto') {
        applyPublicTheme('auto');
      }
    };
    if (typeof media.addEventListener === 'function') {
      media.addEventListener('change', onSystemThemeChange);
    } else if (typeof media.addListener === 'function') {
      media.addListener(onSystemThemeChange);
    }
  }

  function readCart() {
    try {
      const parsed = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || '[]');
      if (!Array.isArray(parsed)) return [];
      return parsed.slice(0, MAX_LINES).filter((item) => item &&
        Number.isInteger(Number(item.serviceId)) &&
        typeof item.name === 'string' &&
        (item.mode === 'fixo' || item.mode === 'orcamento') &&
        Number.isInteger(Number(item.quantity)) &&
        Number.isInteger(Number(item.minQuantity)) &&
        Number.isInteger(Number(item.maxQuantity)));
    } catch (_error) {
      return [];
    }
  }

  function writeCart(items) {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(items.slice(0, MAX_LINES)));
      return true;
    } catch (_error) {
      window.alert('Não foi possível guardar o carrinho nesta aba do navegador.');
      return false;
    }
  }

  function money(cents) {
    return new Intl.NumberFormat('pt-BR', {
      style: 'currency', currency: 'BRL'
    }).format(cents / 100);
  }

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function selectedGroups(root) {
    const choices = [];
    let forceQuote = false;
    for (const group of root.querySelectorAll('[data-public-group]')) {
      const label = group.querySelector('legend')?.textContent?.trim() || 'Opção';
      const required = group.dataset.required === '1';
      forceQuote = forceQuote || group.dataset.forceQuote === '1';
      const freeInput = group.querySelector('[data-public-free-input]');
      if (freeInput) {
        const value = freeInput.value.trim();
        if (required && !value) {
          window.alert(`Preencha: ${label}.`);
          freeInput.focus();
          return null;
        }
        if (freeInput.dataset.publicFreeInput === 'integer' && value) {
          const numeric = Number(value);
          if (!Number.isSafeInteger(numeric) ||
              (freeInput.min !== '' && numeric < Number(freeInput.min)) ||
              (freeInput.max !== '' && numeric > Number(freeInput.max))) {
            window.alert(`Informe um número válido para: ${label}.`);
            freeInput.focus();
            return null;
          }
        }
        if (value) choices.push({ group: label, values: [value], additionalCents: 0 });
        continue;
      }
      const selected = Array.from(group.querySelectorAll('[data-public-option]:checked'));
      if (required && selected.length === 0) {
        window.alert(`Escolha uma opção em: ${label}.`);
        group.querySelector('input')?.focus();
        return null;
      }
      const minimum = Number(group.dataset.minChoices || 0);
      const maximum = Number(group.dataset.maxChoices || 0);
      if ((minimum > 0 && selected.length < minimum) ||
          (maximum > 0 && selected.length > maximum)) {
        window.alert(`Revise as escolhas em: ${label}.`);
        group.querySelector('input')?.focus();
        return null;
      }
      if (selected.length) {
        const values = selected.map((input) => ({
          label: input.parentElement?.querySelector('.pub-option-label')?.textContent?.trim()
            || input.parentElement?.querySelector('span')?.textContent?.trim() || '',
          additionalCents: Number(input.dataset.additionalCents || 0),
          requiresQuote: input.dataset.requiresQuote === '1'
        }));
        choices.push({ group: label, values });
        if (values.some((value) => value.requiresQuote)) forceQuote = true;
      }
    }
    return { choices, forceQuote };
  }

  function lineKey(item) {
    return `${item.serviceId}|${JSON.stringify(item.choices || [])}`;
  }

  function updateCount(items) {
    const count = items.reduce((sum, item) => sum + Number(item.quantity || 0), 0);
    for (const element of document.querySelectorAll('.pub-cart-count')) {
      element.textContent = count ? `(${count})` : '';
    }
  }

  function selectedExtras(root) {
    let extra = 0;
    let forceQuote = false;
    for (const group of root.querySelectorAll('[data-public-group]')) {
      if (group.dataset.forceQuote === '1') forceQuote = true;
      for (const input of group.querySelectorAll('[data-public-option]:checked')) {
        extra += Number(input.dataset.additionalCents || 0);
        if (input.dataset.requiresQuote === '1') forceQuote = true;
      }
    }
    return { extra, forceQuote };
  }

  function updatePublicImage(root) {
    const image = root.querySelector('[data-public-main-image]');
    if (!image) return;
    let chosen = '';
    for (const input of root.querySelectorAll('[data-public-option]:checked')) {
      if (input.dataset.optionImage) chosen = input.dataset.optionImage;
    }
    const next = chosen || image.dataset.defaultSrc || '';
    if (next && image.getAttribute('src') !== next) image.src = next;
  }

  function updatePublicPrice(root) {
    const target = root.querySelector('[data-public-price]');
    if (!target) return;
    if (root.dataset.priceMode !== 'fixo') {
      target.textContent = 'Sob orçamento';
      return;
    }
    const selected = selectedExtras(root);
    if (selected.forceQuote) {
      target.textContent = 'Sob orçamento';
      return;
    }
    const base = Number(root.dataset.basePriceCents || 0);
    target.textContent = money(base + selected.extra);
  }

  function addCurrentService(root) {
    const quantityInput = root.querySelector('#pub-quantity');
    const min = Number(root.dataset.quantityMin);
    const max = Number(root.dataset.quantityMax);
    const quantity = Number(quantityInput?.value);
    if (!Number.isSafeInteger(quantity) || quantity < min || quantity > max) {
      window.alert(`A quantidade deve ficar entre ${min} e ${max}.`);
      quantityInput?.focus();
      return;
    }
    const selected = selectedGroups(root);
    if (!selected) return;
    const mode = root.dataset.priceMode;
    const base = mode === 'fixo' ? Number(root.dataset.basePriceCents) : null;
    const quoteOnly = mode !== 'fixo' || selected.forceQuote;
    const extra = selected.choices.reduce((sum, group) => sum +
      (group.values || []).reduce((part, value) =>
        part + Number(value.additionalCents || 0), 0), 0);
    const item = {
      serviceId: Number(root.dataset.serviceId),
      name: root.dataset.serviceName || 'Serviço',
      category: root.dataset.category || '',
      mode: quoteOnly ? 'orcamento' : 'fixo',
      baseCents: quoteOnly ? null : base,
      additionalCents: quoteOnly ? 0 : extra,
      unit: root.dataset.unit || 'un',
      quantity,
      minQuantity: min,
      maxQuantity: max,
      choices: selected.choices
    };
    if (item.mode === 'fixo' && (!Number.isSafeInteger(item.baseCents) || item.baseCents < 0)) {
      window.alert('O valor deste serviço não está disponível.');
      return;
    }
    const items = readCart();
    const key = lineKey(item);
    const existing = items.find((line) => lineKey(line) === key);
    if (existing) {
      existing.quantity = Math.min(max, Number(existing.quantity) + quantity);
    } else if (items.length < MAX_LINES) {
      items.push(item);
    } else {
      window.alert('O carrinho atingiu o limite de itens.');
      return;
    }
    if (writeCart(items)) {
      updateCount(items);
      window.alert('Item adicionado ao carrinho desta aba.');
    }
  }

  function renderCart(root) {
    const items = readCart();
    root.replaceChildren();
    if (!items.length) {
      const empty = node('div', 'pub-cart-empty');
      empty.append(node('h3', '', 'Seu carrinho está vazio'));
      empty.append(node('p', '', 'Escolha um serviço para adicionar ao carrinho.'));
      const link = node('a', 'pub-button', 'Ver serviços');
      link.href = '/servicos';
      empty.append(link);
      root.append(empty);
      updateCount(items);
      return;
    }

    const lines = node('div', 'pub-cart-lines');
    let knownSubtotal = 0;
    let hasQuoteOnly = false;
    items.forEach((item, index) => {
      const article = node('article', 'pub-cart-line');
      const details = node('div');
      details.append(node('h3', '', item.name));
      if (item.category) details.append(node('p', '', item.category));
      for (const group of item.choices || []) {
        const selected = (group.values || []).map((value) =>
          typeof value === 'string' ? value : value.label).filter(Boolean).join(', ');
        if (selected) details.append(node('p', '', `${group.group}: ${selected}`));
      }
      const quoteOnly = item.mode !== 'fixo';
      const unitCents = Number(item.baseCents || 0) + Number(item.additionalCents || 0);
      if (quoteOnly) {
        hasQuoteOnly = true;
        details.append(node('p', 'pub-price', 'Sob orçamento'));
      } else {
        knownSubtotal += unitCents * Number(item.quantity);
        details.append(node('p', 'pub-price', `${money(unitCents)} / ${item.unit}`));
      }
      const controls = node('div', 'pub-cart-controls');
      const quantity = document.createElement('input');
      quantity.type = 'number';
      quantity.step = '1';
      quantity.min = String(item.minQuantity);
      quantity.max = String(item.maxQuantity);
      quantity.value = String(item.quantity);
      quantity.setAttribute('aria-label', `Quantidade de ${item.name}`);
      quantity.addEventListener('change', () => {
        const next = Number(quantity.value);
        if (!Number.isSafeInteger(next) || next < Number(item.minQuantity) ||
            next > Number(item.maxQuantity)) {
          quantity.value = String(item.quantity);
          window.alert(`A quantidade deve ficar entre ${item.minQuantity} e ${item.maxQuantity}.`);
          return;
        }
        const latest = readCart();
        if (latest[index]) {
          latest[index].quantity = next;
          if (writeCart(latest)) renderCart(root);
        }
      });
      controls.append(quantity);
      const remove = node('button', 'pub-remove', 'Remover');
      remove.type = 'button';
      remove.addEventListener('click', () => {
        const latest = readCart();
        latest.splice(index, 1);
        if (writeCart(latest)) renderCart(root);
      });
      controls.append(remove);
      article.append(details, controls);
      lines.append(article);
    });
    root.append(lines);

    const summary = node('section', 'pub-cart-summary');
    summary.append(node('h3', '', hasQuoteOnly ? 'Subtotal conhecido' : 'Subtotal previsto'));
    summary.append(node('strong', '', money(knownSubtotal)));
    if (hasQuoteOnly) {
      summary.append(node('p', '', 'Os itens sob orçamento não estão incluídos neste subtotal. '
        + 'Não há um total final calculado para esta seleção.'));
    } else {
      summary.append(node('p', '', 'Este valor é uma referência dos itens com preço fixo, '
        + 'não uma cobrança ou confirmação de pedido.'));
    }
    root.append(summary);
    updateCount(items);
  }


  function initRequestFlow() {
    const form = document.querySelector('[data-public-request-form]');
    if (!form) return;
    const contact = form.querySelector('[data-public-contact]');
    const start = form.querySelector('[data-public-request-start]');
    const next = form.querySelector('[data-public-request-continue]');
    const back = form.querySelector('[data-public-request-back]');
    if (!contact || !start || !next) return;
    next.addEventListener('click', () => {
      contact.hidden = false;
      start.hidden = true;
      contact.scrollIntoView({ behavior: 'smooth', block: 'start' });
      const name = contact.querySelector('input[name="nome"]');
      if (name) name.focus({ preventScroll: true });
    });
    if (back) back.addEventListener('click', () => {
      contact.hidden = true;
      start.hidden = false;
      start.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  function initPublicOsMemory() {
    const key = 'autoseg.public.request.os.v1';
    const receipt = document.querySelector('[data-public-receipt]');
    if (receipt) {
      const numeroOs = new URLSearchParams(location.search).get('os');
      if (numeroOs) {
        try { localStorage.setItem(key, numeroOs); } catch (_error) {}
      }
      return;
    }
    const status = document.querySelector('[data-public-status-page]');
    if (status && !new URLSearchParams(location.search).get('os')) {
      let numeroOs = '';
      try { numeroOs = localStorage.getItem(key) || ''; } catch (_error) {}
      if (/^(?:OS-)?[A-Za-z0-9-]{3,40}$/.test(numeroOs)) {
        location.replace('/acompanhar?os=' + encodeURIComponent(numeroOs));
      }
    }
  }


  function initCepLookup() {
    for (const input of document.querySelectorAll('[data-cep-input]')) {
      let lastCep = '';
      const unlock = (form) => {
        const box = form.querySelector('[data-address-fields]');
        if (!box) return;
        box.hidden = false;
        for (const field of box.querySelectorAll('input')) field.disabled = false;
      };
      const lookup = async () => {
        const cep = input.value.replace(/\D/g, '');
        if (cep.length !== 8) return;
        const form = input.closest('form');
        if (!form) return;
        unlock(form);
        if (cep === lastCep) return;
        lastCep = cep;
        try {
          const response = await fetch('/api/cep/' + cep, { headers: { 'Accept': 'application/json' } });
          const data = await response.json();
          if (!response.ok || !data.ok) return;
          const set = (selector, value) => {
            const field = form.querySelector(selector);
            if (field && value) field.value = value;
          };
          set('[name="endereco"]', data.street);
          set('[name="bairro"]', data.neighborhood);
          set('[name="cidade"]', data.city);
          set('[name="uf"]', data.state);
          const number = form.querySelector('[name="numero"]');
          if (number && !number.value) number.focus();
        } catch (_error) {}
      };
      input.addEventListener('input', () => { lookup(); });
      input.addEventListener('blur', () => { lookup(); });
    }
  }


  function initGeolocationAssist() {
    const unlockAddress = (form) => {
      const box = form.querySelector('[data-address-fields]');
      if (!box) return;
      box.hidden = false;
      for (const field of box.querySelectorAll('input')) field.disabled = false;
    };
    for (const input of document.querySelectorAll('[data-cep-input]')) {
      const form = input.closest('form');
      if (!form) continue;
      const button = form.querySelector('[data-use-location]');
      const status = form.querySelector('[data-location-status]');
      let asked = false;
      const say = (text) => { if (status) status.textContent = text; };
      const fill = async (lat, lon) => {
        say('Obtendo endereço pela localização…');
        try {
          const response = await fetch(`/api/localizacao/reverse?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`,
            { headers: { 'Accept': 'application/json' } });
          const data = await response.json();
          if (!response.ok || !data.ok) {
            say('Não foi possível obter o endereço. Digite o CEP.');
            return;
          }
          unlockAddress(form);
          const set = (selector, value) => {
            const field = form.querySelector(selector);
            if (field && value && !field.value) field.value = value;
          };
          set('[name="cep"]', data.postal_code);
          set('[name="endereco"]', data.street);
          set('[name="bairro"]', data.neighborhood);
          set('[name="cidade"]', data.city);
          say('Endereço preenchido pela localização. Confira e ajuste se precisar.');
          const number = form.querySelector('[name="numero"]');
          if (number && !number.value) number.focus();
        } catch (_error) {
          say('Não foi possível obter o endereço. Digite o CEP.');
        }
      };
      const ask = () => {
        if (!navigator.geolocation) {
          say('Localização indisponível neste navegador. Digite o CEP.');
          return;
        }
        say('Solicitando sua localização…');
        navigator.geolocation.getCurrentPosition(
          (position) => { fill(position.coords.latitude, position.coords.longitude); },
          () => { say('Localização não autorizada. Digite o CEP.'); },
          { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 }
        );
      };
      if (button) button.addEventListener('click', (event) => {
        event.preventDefault();
        asked = true;
        ask();
      });
      input.addEventListener('focus', () => {
        if (!asked) {
          asked = true;
          ask();
        }
      });
    }
  }


  function initPaymentHint() {
    const select = document.querySelector('[data-payment-method]');
    const hint = document.querySelector('[data-payment-hint]');
    if (!select || !hint) return;
    const messages = {
      'PIX': 'Você não precisa pagar agora. Pode pagar no final do serviço. O QR code será gerado para você pagar quando quiser.',
      'Boleto': 'Você não precisa pagar agora. Pode pagar no final do serviço. O boleto será gerado para você pagar quando quiser.',
      'Cartão de crédito': 'Você não precisa pagar agora. Pode pagar no final do serviço. O pagamento no cartão será combinado com a AUTOSEG.',
      'Transferência': 'Você não precisa pagar agora. Pode pagar no final do serviço. Os dados para transferência serão combinados com a AUTOSEG.',
      'Proprietário ou imobiliária': 'Você não precisa pagar agora. O pagamento ficará com o proprietário ou a imobiliária.'
    };
    const fallback = 'Você não precisa pagar agora. Pode pagar no final do serviço. O QR code ou boleto será gerado conforme a forma escolhida.';
    const update = () => { hint.textContent = messages[select.value] || fallback; };
    select.addEventListener('change', update);
    update();
  }


  const SUGGESTION_STOPWORDS = new Set([
    'a', 'as', 'o', 'os', 'um', 'uma', 'uns', 'umas', 'de', 'da', 'do', 'das', 'dos',
    'em', 'na', 'no', 'nas', 'nos', 'ao', 'aos', 'e', 'ou', 'mas', 'que', 'com',
    'sem', 'por', 'para', 'pra', 'pro', 'se', 'meu', 'minha', 'meus', 'minhas',
    'seu', 'sua', 'seus', 'suas', 'nosso', 'nossa', 'nao', 'na', 'sim', 'ta',
    'esta', 'estao', 'estou', 'tem', 'tenho', 'muito', 'mais', 'ja', 'so',
    'aqui', 'la', 'ai', 'eu', 'voce', 'ele', 'ela', 'isso', 'esse', 'essa',
    'preciso', 'quero', 'gostaria', 'fazer', 'faz', 'fazendo', 'pode', 'poderia',
    'estava', 'foi', 'era', 'ser', 'como', 'quando', 'onde', 'porque', 'tambem'
  ]);

  const SUGGESTION_CONCEPTS = [
    { key: 'portao', card: ['portao', 'portoes', 'motor', 'motorizacao', 'controle'],
      query: ['portao', 'portoes', 'motor', 'motorizacao', 'controle', 'deslizante', 'basculante',
        'correr', 'corredico', 'abre', 'abrir', 'abertura', 'fecha', 'fechar', 'fechamento',
        'barulho', 'emperrado', 'emperrada', 'travado', 'travada', 'parado', 'parada'] },
    { key: 'cabo', card: ['cabo', 'aco'],
      query: ['cabo', 'aco', 'rompido', 'rompida', 'estourado', 'estourada', 'arrebentou',
        'tensao', 'soltou', 'esteira'] },
    { key: 'interfone', card: ['interfone', 'interfones', 'porteiro', 'ramal', 'campainha'],
      query: ['interfone', 'interfones', 'porteiro', 'ramal', 'campainha', 'chamada', 'audio',
        'toca', 'tocar', 'mudo', 'muda', 'volume', 'baixo', 'zumbido', 'ruido', 'escuta',
        'escutar', 'atende', 'atender'] },
    { key: 'camera', card: ['camera', 'cameras', 'cftv', 'dvr', 'nvr', 'filmagem', 'monitoramento', 'gravador'],
      query: ['camera', 'cameras', 'cftv', 'dvr', 'nvr', 'filmagem', 'filmagens', 'imagem',
        'imagens', 'monitor', 'monitoramento', 'gravador', 'offline', 'visao', 'escura',
        'embacada', 'interferencia', 'gravando', 'gravar'] },
    { key: 'cerca', card: ['cerca', 'cercas', 'isolador', 'perimetro'],
      query: ['cerca', 'cercas', 'choque', 'estalo', 'estalando', 'curto', 'fuga', 'isolador',
        'isoladores', 'perimetro', 'muro', 'grade', 'cercamento'] },
    { key: 'porta', card: ['porta', 'portas', 'enrolar', 'rolo', 'fechadura'],
      query: ['porta', 'portas', 'enrolar', 'rolo', 'metalica', 'fechadura', 'automatica',
        'travando', 'travou'] },
    { key: 'nobreak', card: ['nobreak', 'fonte', 'bateria', 'energia'],
      query: ['nobreak', 'energia', 'fonte', 'bateria', 'apagao', 'queda', 'luz', 'desligou',
        'desligando', 'desliga', 'alimentacao', 'tomada'] },
    { key: 'alarme', card: ['alarme', 'alarmes', 'sensor', 'sensores', 'central'],
      query: ['alarme', 'alarmes', 'central', 'sensor', 'sensores', 'disparando', 'dispara',
        'disparou', 'setor', 'setores', 'acionamento', 'acionando', 'sirene'] },
    { key: 'caixa', card: ['caixa', 'caixinha', 'passagem', 'conector', 'conectores', 'emenda'],
      query: ['caixa', 'caixinha', 'passagem', 'conector', 'conectores', 'emenda', 'emendas',
        'infraestrutura', 'tubulacao'] },
    { key: 'instalacao', card: ['instalacao', 'instalar', 'instalando'],
      query: ['instalar', 'instalacao', 'colocar', 'novo', 'nova', 'montar', 'montagem',
        'instalando', 'instale'] },
    { key: 'manutencao', card: ['manutencao', 'revisao', 'revisar', 'conserto', 'corretiva', 'preventiva', 'defeito', 'problema'],
      query: ['manutencao', 'revisao', 'revisar', 'conserto', 'consertar', 'defeito', 'problema',
        'quebrado', 'quebrada', 'corretiva', 'preventiva', 'ajustar', 'ajuste', 'regular',
        'regulagem', 'programacao', 'programar'] },
    { key: 'cadastro', card: ['cadastro', 'cadastrar', 'telefone', 'telefones', 'numero'],
      query: ['cadastro', 'cadastrar', 'telefone', 'telefones', 'numero', 'numeros', 'registrar', 'incluir'] },
    { key: 'troca', card: ['troca', 'trocar', 'substituicao'],
      query: ['troca', 'trocar', 'substituir', 'substituicao', 'repor', 'reposicao'] }
  ];

  function normalizeSuggestionText(value) {
    return String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/ph/g, 'f').replace(/y/g, 'i').replace(/ck/g, 'k')
      .replace(/[^a-z0-9]+/g, ' ').trim();
  }

  function suggestionTokenMatches(token, term) {
    if (!token || !term) return false;
    return token === term || token === `${term}s` || token === `${term}es` ||
      term === `${token}s` || term === `${token}es`;
  }

  function fuzzyTokenSimilarity(a, b) {
    if (!a || !b || a.length < 4 || b.length < 4) return 0;
    const maxLen = Math.max(a.length, b.length);
    if (Math.abs(a.length - b.length) > Math.ceil(maxLen * 0.35)) return 0;
    let previous = Array.from({ length: b.length + 1 }, (_, index) => index);
    for (let i = 1; i <= a.length; i += 1) {
      const current = [i];
      for (let j = 1; j <= b.length; j += 1) {
        const cost = a[i - 1] === b[j - 1] ? 0 : 1;
        current[j] = Math.min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost);
      }
      previous = current;
    }
    const similarity = 1 - previous[b.length] / maxLen;
    const threshold = maxLen >= 9 ? 0.74 : maxLen >= 7 ? 0.80 : maxLen >= 5 ? 0.86 : 0.90;
    return similarity >= threshold ? similarity : 0;
  }

  function bestTokenSimilarity(token, tokens) {
    let best = 0;
    for (const candidate of tokens) {
      if (suggestionTokenMatches(token, candidate)) return 1;
      if (token.length >= 2 && candidate.startsWith(token)) {
        best = Math.max(best, 0.55 + 0.4 * (token.length / candidate.length));
      }
      const fuzzy = fuzzyTokenSimilarity(token, candidate);
      if (fuzzy > best) best = fuzzy;
    }
    return best;
  }

  const SUGGESTION_MODEL = (() => {
    const concepts = SUGGESTION_CONCEPTS.map((concept) => ({
      ...concept,
      cardTerms: concept.card.map(normalizeSuggestionText),
      queryTerms: concept.query.map(normalizeSuggestionText)
    }));
    return { concepts, conceptMap: new Map(concepts.map((concept) => [concept.key, concept])) };
  })();

  function prepareSuggestionItem(target, name, category, hint) {
    const normalizedName = normalizeSuggestionText(name || '');
    const normalizedCategory = normalizeSuggestionText(category || '');
    const normalizedHint = normalizeSuggestionText(hint || '');
    return {
      target,
      nameTokens: normalizedName.split(/\s+/).filter(Boolean),
      categoryTokens: normalizedCategory.split(/\s+/).filter(Boolean),
      hintTokens: normalizedHint.split(/\s+/).filter(Boolean),
      name: normalizedName,
      category: normalizedCategory,
      hint: normalizedHint
    };
  }

  function matchesConceptTokens(tokens, terms) {
    return tokens.some((token) => terms.some((term) => suggestionTokenMatches(token, term)));
  }

  function rankSuggestionItems(items, rawValue) {
    const raw = String(rawValue || '').trim();
    if (!raw) return null;
    const queryTokens = normalizeSuggestionText(raw).split(/\s+/)
      .filter((token) => token.length >= 2 && !SUGGESTION_STOPWORDS.has(token));
    if (!queryTokens.length) return null;
    const queryConcepts = new Map();
    for (const concept of SUGGESTION_MODEL.concepts) {
      const hits = queryTokens.filter((token) =>
        concept.queryTerms.some((term) => suggestionTokenMatches(token, term) ||
          (token.length >= 2 && term.startsWith(token)))).length;
      if (hits) queryConcepts.set(concept.key, Math.min(2, 1 + (hits - 1) * 0.5));
    }
    const scored = items.map((item) => {
      let score = 0;
      for (const token of queryTokens) {
        const nameMatch = bestTokenSimilarity(token, item.nameTokens);
        const hintMatch = bestTokenSimilarity(token, item.hintTokens);
        const categoryMatch = bestTokenSimilarity(token, item.categoryTokens);
        score += nameMatch * 3.2 + hintMatch * 1.5 + categoryMatch * 0.5;
      }
      for (const [key, weight] of queryConcepts) {
        const concept = SUGGESTION_MODEL.conceptMap.get(key);
        if (matchesConceptTokens(item.nameTokens, concept.cardTerms)) score += 4 * weight;
        else if (matchesConceptTokens(item.hintTokens, concept.cardTerms)) score += 2.5 * weight;
        else if (matchesConceptTokens(item.categoryTokens, concept.cardTerms)) score += 1 * weight;
      }
      const phrase = queryTokens.join(' ');
      if (phrase.length >= 4 && (item.name.includes(phrase) || item.hint.includes(phrase))) score += 3;
      return { ...item, score };
    });
    return scored.filter((item) => item.score >= 2.5)
      .sort((a, b) => b.score - a.score);
  }

  function applyRankedVisibility(items, matched, list, empty) {
    if (matched === null) {
      for (const item of items) {
        item.target.hidden = false;
        list.appendChild(item.target);
      }
      if (empty) empty.hidden = true;
      return;
    }
    const visible = new Set(matched.map((item) => item.target));
    for (const item of items) item.target.hidden = !visible.has(item.target);
    for (const item of matched) list.appendChild(item.target);
    if (empty) empty.hidden = matched.length > 0;
  }

  function initServiceSuggestionFilter() {
    const form = document.getElementById('request-form');
    const list = document.querySelector('[data-suggestion-list]');
    const empty = document.querySelector('[data-suggestion-empty]');
    if (!form || !list) return;
    const textarea = form.querySelector('textarea[name="descricao"]');
    if (!textarea) return;
    const cards = Array.from(list.querySelectorAll('.pub-service-pick')).map((card) => {
      const input = card.querySelector('input[data-pick-id]');
      return prepareSuggestionItem(card, input?.dataset.pickName,
        input?.dataset.pickCategory, input?.dataset.pickHint);
    });
    const apply = () => {
      applyRankedVisibility(cards, rankSuggestionItems(cards, textarea.value), list, empty);
    };
    let timer = 0;
    textarea.addEventListener('input', () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(apply, 90);
    });
    apply();
  }

  function initCatalogSearch() {
    const list = document.querySelector('[data-catalog-list]');
    if (!list) return;
    const empty = document.querySelector('[data-catalog-empty]');
    const searchInputs = Array.from(document.querySelectorAll(
      '.pub-nav-search input[name="q"], .pub-page-search input[name="q"]'));
    const cards = Array.from(list.querySelectorAll('.pub-card')).map((card) =>
      prepareSuggestionItem(card, card.dataset.searchName,
        card.dataset.searchCategory, card.dataset.searchHint));
    const query = (new URLSearchParams(window.location.search).get('q') || '').trim();
    const applyQuery = (value) => {
      applyRankedVisibility(cards, rankSuggestionItems(cards, value), list, empty);
    };
    const syncUrl = (value) => {
      const url = new URL(window.location.href);
      const clean = value.trim();
      if (clean) url.searchParams.set('q', clean);
      else url.searchParams.delete('q');
      window.history.replaceState({}, '', url.pathname + url.search);
    };
    for (const input of searchInputs) {
      if (input.value !== query) input.value = query;
      let timer = 0;
      input.addEventListener('input', () => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => {
          const value = input.value;
          for (const other of searchInputs) {
            if (other !== input && other.value !== value) other.value = value;
          }
          syncUrl(value);
          applyQuery(value);
        }, 2000);
      });
    }
    applyQuery(query);
  }


  function initAccountDraft() {
    const form = document.querySelector('form[action="/conta"][data-account-draft]');
    const STORAGE_KEY = 'autoseg.public.account.draft.v1';
    if (!form) {
      try { sessionStorage.removeItem(STORAGE_KEY); } catch (_error) {}
      return;
    }
    const fields = () => Array.from(form.querySelectorAll('input[name]'));
    const save = () => {
      try {
        const values = {};
        for (const field of fields()) {
          if (field.type === 'submit' || field.type === 'button') continue;
          if (field.value) values[field.name] = field.value;
        }
        sessionStorage.setItem(STORAGE_KEY, JSON.stringify(values));
      } catch (_error) {}
    };
    try {
      const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || 'null');
      if (saved && typeof saved === 'object') {
        for (const field of fields()) {
          if (typeof saved[field.name] === 'string' && !field.value) {
            field.value = saved[field.name];
          }
        }
      }
    } catch (_error) {}
    form.addEventListener('input', save);
    form.addEventListener('change', save);
  }


  function updateRequestPrices(form) {
    for (const card of form.querySelectorAll('[data-selected-id]')) {
      const target = card.querySelector('[data-request-price]');
      const totalTarget = card.querySelector('[data-request-total]');
      const image = card.querySelector('.request-selected-main img');
      if (image) {
        let chosenImage = '';
        for (const field of card.querySelectorAll('[data-request-option]')) {
          if (field.tagName !== 'SELECT') continue;
          for (const option of field.selectedOptions) {
            if (option.dataset.optionImage) chosenImage = option.dataset.optionImage;
          }
        }
        const nextImage = chosenImage || image.dataset.defaultSrc || '';
        if (nextImage && image.getAttribute('src') !== nextImage) image.src = nextImage;
      }
      if (!target || card.hidden) continue;
      if ((card.dataset.requestMode || 'orcamento') !== 'fixo') {
        target.textContent = 'Sob orçamento';
        if (totalTarget) totalTarget.textContent = 'Sob orçamento';
        continue;
      }
      let extra = 0;
      let quote = false;
      for (const field of card.querySelectorAll('[data-request-option]')) {
        if (field.dataset.forceQuote === '1') quote = true;
        if (field.tagName === 'SELECT') {
          for (const option of field.selectedOptions) {
            extra += Number(option.dataset.additionalCents || 0);
            if (option.dataset.requiresQuote === '1') quote = true;
          }
        } else if (field.matches('input[type="radio"]:checked,input[type="checkbox"]:checked')) {
          extra += Number(field.dataset.additionalCents || 0);
          if (field.dataset.requiresQuote === '1') quote = true;
        }
      }
      const base = Number(card.dataset.requestBaseCents || 0);
      const fee = Number(card.dataset.requestVisitFee || 0);
      target.textContent = quote ? 'Sob orçamento' : money(base + extra);
      if (totalTarget) {
        totalTarget.textContent = quote ? 'Sob orçamento' : money(base + extra + fee);
      }
    }
  }

  function initRequestSelection() {
    const form = document.getElementById('request-form');
    if (!form) return;
    const picks = Array.from(document.querySelectorAll('[data-pick-id]'));
    const cards = Array.from(document.querySelectorAll('[data-selected-id]'));
    const list = document.querySelector('[data-selected-list]');
    const title = document.querySelector('[data-request-title]');
    const lede = document.querySelector('[data-request-lede]');
    const alterWrap = document.querySelector('[data-alter-wrap]');
    const alter = document.querySelector('[data-alter-text]');
    const textarea = form.querySelector('textarea[name="descricao"]');
    const descTitle = document.querySelector('[data-description-title]');
    const descHelp = document.querySelector('[data-description-help]');
    const urgency = document.querySelector('[data-urgency-field]');
    const urgencySelected = document.querySelector('[data-urgency-slot="selected"]');
    const urgencyDescription = document.querySelector('[data-urgency-slot="description"]');
    if (!picks.length) return;
    let lastAuto = '';
    const checked = () => picks.filter((item) => item.checked);
    const names = () => checked().map((item) => item.dataset.pickName || '').filter(Boolean).join(', ');
    const sync = () => {
      const chosen = checked();
      const ids = new Set(chosen.map((item) => item.dataset.pickId));
      for (const card of cards) {
        const visible = ids.has(card.dataset.selectedId);
        card.hidden = !visible;
        for (const field of card.querySelectorAll('input,select,textarea')) {
          field.disabled = !visible;
        }
      }
      if (list) list.hidden = chosen.length === 0;
      const has = chosen.length > 0;
      if (!has && alter) alter.checked = false;
      const manual = Boolean(alter && alter.checked);
      const locked = has && !manual;
      if (title) title.textContent = has ? 'Solicitar serviço' : 'Olhe, o que você precisa?';
      if (lede) lede.textContent = has
        ? 'Confira o serviço selecionado e complete os dados do chamado.'
        : 'Descreva o serviço, informe a urgência e escolha os serviços sugeridos abaixo.';
      if (descTitle) descTitle.textContent = locked ? 'Texto livre' : 'Descreva o que você precisa';
      if (descHelp) descHelp.hidden = locked;
      if (alterWrap) alterWrap.hidden = !has;
      if (urgency) {
        const slot = has ? urgencySelected : urgencyDescription;
        if (slot && urgency.parentElement !== slot) slot.appendChild(urgency);
      }
      if (textarea) {
        textarea.hidden = locked;
        if (locked) {
          const auto = names();
          if (!textarea.value || textarea.value === lastAuto) textarea.value = auto;
          lastAuto = auto;
          textarea.readOnly = true;
        } else {
          if (!has && textarea.value === lastAuto) textarea.value = '';
          textarea.readOnly = false;
        }
      }
      updateRequestPrices(form);
    };
    for (const pick of picks) pick.addEventListener('change', sync);
    form.addEventListener('change', (evento) => {
      if (evento.target.closest?.('[data-selected-id]')) updateRequestPrices(form);
    });
    form.addEventListener('input', (evento) => {
      if (evento.target.closest?.('[data-selected-id]')) updateRequestPrices(form);
    });
    for (const remove of document.querySelectorAll('[data-remove-selected]')) {
      remove.addEventListener('click', () => {
        const pick = form.querySelector(`[data-pick-id="${remove.dataset.removeSelected}"]`);
        if (!pick) return;
        pick.checked = false;
        pick.dispatchEvent(new Event('change', { bubbles: true }));
      });
    }
    if (alter) alter.addEventListener('change', sync);
    if (textarea) textarea.addEventListener('input', () => {
      if (textarea.value !== lastAuto) lastAuto = '';
    });
    sync();
  }


  const REQUEST_DRAFT_KEY = 'autoseg.public.request.draft.v1';

  function initRequestDraft() {
    const form = document.getElementById('request-form');
    if (!form) return;
    const fields = () => Array.from(form.querySelectorAll('input[name], select[name], textarea[name]'));
    const readDraft = () => {
      try {
        const parsed = JSON.parse(sessionStorage.getItem(REQUEST_DRAFT_KEY) || 'null');
        return parsed && typeof parsed === 'object' ? parsed : null;
      } catch (_error) {
        return null;
      }
    };
    const saveDraft = () => {
      try {
        const entries = {};
        for (const field of fields()) {
          const key = field.name;
          if (field.type === 'checkbox' || field.type === 'radio') {
            if (!Array.isArray(entries[key])) entries[key] = [];
            entries[key].push({ value: field.value, checked: field.checked });
          } else if (field.type !== 'file' && field.type !== 'submit' && field.type !== 'button') {
            entries[key] = field.value;
          }
        }
        const step2 = form.querySelector('[data-request-step="2"]');
        sessionStorage.setItem(REQUEST_DRAFT_KEY, JSON.stringify({
          entries,
          step: step2 && !step2.hidden ? 2 : 1
        }));
      } catch (_error) {}
    };
    const restoreDraft = (draft) => {
      const entries = draft && draft.entries;
      if (!entries) return;
      for (const [key, saved] of Object.entries(entries)) {
        const nodes = Array.from(form.querySelectorAll(`[name="${key.replace(/"/g, '\\"')}"]`));
        if (!nodes.length) continue;
        if (Array.isArray(saved)) {
          nodes.forEach((field, index) => {
            const state = saved[index];
            if (!state || (field.type !== 'checkbox' && field.type !== 'radio')) return;
            field.checked = Boolean(state.checked);
          });
        } else if (nodes[0].type !== 'checkbox') {
          nodes[0].value = saved;
        }
      }
      // Re-run selection/urgency/description sync from the restored checkboxes.
      for (const pick of form.querySelectorAll('[data-pick-id]')) {
        pick.dispatchEvent(new Event('change', { bubbles: true }));
      }
      const alter = form.querySelector('[data-alter-text]');
      if (alter) alter.dispatchEvent(new Event('change', { bubbles: true }));
      const payment = form.querySelector('[data-payment-method]');
      if (payment) payment.dispatchEvent(new Event('change', { bubbles: true }));
      const condo = form.querySelector('[data-condo-toggle]');
      if (condo) condo.dispatchEvent(new Event('change', { bubbles: true }));
      const cep = form.querySelector('[data-cep-input]');
      const addressBox = form.querySelector('[data-address-fields]');
      if (addressBox && ((cep && cep.value.replace(/\D/g, '').length === 8) ||
          Array.from(addressBox.querySelectorAll('input')).some((input) => input.value))) {
        addressBox.hidden = false;
        for (const input of addressBox.querySelectorAll('input')) input.disabled = false;
      }
      if (cep && cep.value) cep.dispatchEvent(new Event('input', { bubbles: true }));
      if (Number(draft.step) === 2) {
        const step1 = form.querySelector('[data-request-step="1"]');
        const step2 = form.querySelector('[data-request-step="2"]');
        if (step1 && step2) { step1.hidden = true; step2.hidden = false; }
      }
    };
    restoreDraft(readDraft());
    form.addEventListener('input', saveDraft);
    form.addEventListener('change', saveDraft);
    for (const button of form.querySelectorAll('[data-request-next], [data-request-back]')) {
      button.addEventListener('click', () => { window.setTimeout(saveDraft, 0); });
    }
    form.addEventListener('submit', (event) => {
      if (event.defaultPrevented) return;
      try { sessionStorage.removeItem(REQUEST_DRAFT_KEY); } catch (_error) {}
    });
  }


  function initRequestSteps() {
    const form = document.getElementById('request-form');
    if (!form) return;
    const step1 = form.querySelector('[data-request-step="1"]');
    const step2 = form.querySelector('[data-request-step="2"]');
    if (!step1 || !step2) return;
    const show = (step) => {
      step1.hidden = step !== 1;
      step2.hidden = step !== 2;
      const top = form.closest('.pub-request') || form;
      top.scrollIntoView({ behavior: 'smooth', block: 'start' });
    };
    const advance = () => {
      const invalid = Array.from(step1.querySelectorAll('input,select,textarea'))
        .find((field) => !field.disabled && !field.hidden && !field.checkValidity());
      if (invalid) { invalid.reportValidity(); return; }
      show(2);
    };
    for (const next of form.querySelectorAll('[data-request-next]')) {
      next.addEventListener('click', advance);
    }
    const back = form.querySelector('[data-request-back]');
    if (back) back.addEventListener('click', () => show(1));
    form.addEventListener('submit', (event) => {
      if (!step1.hidden) { event.preventDefault(); advance(); }
    });
  }

  function initHomeRequestDialog() {
    const trigger = document.querySelector('[data-confirm-new-request]');
    const dialog = document.querySelector('[data-new-request-dialog]');
    if (!trigger || !dialog) return;
    if (typeof dialog.showModal === 'function') {
      trigger.addEventListener('click', (event) => {
        event.preventDefault();
        dialog.showModal();
      });
    }
    const close = dialog.querySelector('[data-close-new-request]');
    if (close) close.addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });
  }

  function initProviderRequestWarning() {
    const scope = document.querySelector('.public-site[data-provider-session="1"]');
    const dialog = document.querySelector('[data-provider-request-dialog]');
    if (!scope || !dialog) return;
    const continueLink = dialog.querySelector('[data-provider-request-continue]');
    scope.addEventListener('click', (event) => {
      const link = event.target.closest ? event.target.closest('a[href]') : null;
      if (!link) return;
      let url;
      try {
        url = new URL(link.getAttribute('href'), location.href);
      } catch (_error) {
        return;
      }
      if (url.origin !== location.origin || url.pathname !== '/pedido/novo') return;
      if (url.searchParams.get('provider_confirmed') === '1') return;
      event.preventDefault();
      url.searchParams.set('provider_confirmed', '1');
      if (continueLink) continueLink.href = url.pathname + url.search;
      if (typeof dialog.showModal === 'function') {
        dialog.showModal();
      } else {
        window.location.href = continueLink ? continueLink.href : url.href;
      }
    });
    const close = dialog.querySelector('[data-close-provider-request]');
    if (close) close.addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });
  }


  function initCondoFields() {
    const form = document.getElementById('request-form');
    if (!form) return;
    const toggle = form.querySelector('[data-condo-toggle]');
    const box = form.querySelector('[data-condo-fields]');
    const payment = form.querySelector('[data-payment-method]');
    const hint = form.querySelector('[data-condo-payment-hint]');
    const sync = () => {
      if (box && toggle) box.hidden = !toggle.checked;
      if (hint) {
        hint.hidden = !(payment && payment.value === 'Proprietário ou imobiliária'
          && toggle && !toggle.checked);
      }
    };
    if (toggle) toggle.addEventListener('change', sync);
    if (payment) payment.addEventListener('change', sync);
    sync();
  }

  function initSavedAddresses() {
    const form = document.getElementById('request-form');
    if (!form) return;
    const select = form.querySelector('[data-saved-address-select]');
    if (!select) return;
    const fieldNames = {
      cep: '[name="cep"]', endereco: '[name="endereco"]', numero: '[name="numero"]',
      complemento: '[name="complemento"]', bairro: '[name="bairro"]', cidade: '[name="cidade"]'
    };
    const field = (name) => form.querySelector(fieldNames[name]);
    const anyField = (name) => form.querySelector(`[name="${name}"]`);
    const unlock = () => {
      const box = form.querySelector('[data-address-fields]');
      if (!box) return;
      box.hidden = false;
      for (const input of box.querySelectorAll('input')) input.disabled = false;
    };
    const fill = (option) => {
      if (!option) return;
      const values = {
        cep: option.dataset.savedCep || '', endereco: option.dataset.savedStreet || '',
        numero: option.dataset.savedNumber || '', complemento: option.dataset.savedComplement || '',
        bairro: option.dataset.savedNeighborhood || '', cidade: option.dataset.savedCity || ''
      };
      for (const [name, value] of Object.entries(values)) {
        const input = field(name);
        if (input) input.value = value;
      }
      const toggle = form.querySelector('[data-condo-toggle]');
      const condoValues = {
        condo_type: option.dataset.savedCondoType || 'Condomínio',
        condo_name: option.dataset.savedCondoName || '',
        condo_cnpj: option.dataset.savedCondoCnpj || '',
        condo_email: option.dataset.savedCondoEmail || '',
        condo_contact_name: option.dataset.savedCondoContactName || '',
        condo_contact_phone: option.dataset.savedCondoContactPhone || ''
      };
      for (const [name, value] of Object.entries(condoValues)) {
        const input = anyField(name);
        if (input) input.value = value;
      }
      if (toggle) {
        toggle.checked = option.dataset.savedIsCondominium === '1';
        toggle.dispatchEvent(new Event('change', { bubbles: true }));
      }
      unlock();
    };
    const clear = () => {
      for (const input of Object.values(fieldNames).map(field)) {
        if (input) input.value = '';
      }
      for (const name of ['condo_name', 'condo_cnpj', 'condo_email',
        'condo_contact_name', 'condo_contact_phone']) {
        const input = anyField(name);
        if (input) input.value = '';
      }
      const toggle = form.querySelector('[data-condo-toggle]');
      if (toggle) {
        toggle.checked = false;
        toggle.dispatchEvent(new Event('change', { bubbles: true }));
      }
      const cep = field('cep');
      if (cep) cep.focus();
    };
    select.addEventListener('change', () => fill(select.selectedOptions[0]));
    const newAddress = form.querySelector('[data-request-new-address]');
    if (newAddress) newAddress.addEventListener('click', clear);
    const selected = select.selectedOptions[0];
    const hasAddress = ['cep', 'endereco', 'numero', 'bairro', 'cidade']
      .some((name) => (field(name)?.value || '').trim());
    if (selected && !hasAddress) fill(selected);
  }


  function initHeroOsStatus() {
    const title = document.getElementById('pub-home-title');
    if (!title || !title.dataset.osStatuses) return;
    let items;
    try {
      items = JSON.parse(title.dataset.osStatuses);
    } catch (_error) {
      return;
    }
    if (!Array.isArray(items) || !items.length) return;
    const SEEN_PREFIX = 'autoseg.public.os-status-cancel-seen.v1.';
    const CANCEL_HOLD_MS = 3 * 60 * 1000;
    const CYCLE_MS = 5000;
    const isCanceled = (item) => String(item.status || '').trim().toLowerCase() === 'cancelada';
    const label = (item) => `Status da ${item.number}: ${String(item.status || '').trim().toLowerCase()}`;
    const show = (item) => { title.textContent = label(item); };
    for (const item of items) {
      if (isCanceled(item)) continue;
      try { localStorage.removeItem(SEEN_PREFIX + item.number); } catch (_error) {}
    }
    const lockedCanceled = () => {
      const now = Date.now();
      for (const item of items) {
        if (!isCanceled(item)) continue;
        const key = SEEN_PREFIX + item.number;
        let seenAt = 0;
        try { seenAt = Number(localStorage.getItem(key) || 0) || 0; } catch (_error) {}
        if (!seenAt) {
          seenAt = now;
          try { localStorage.setItem(key, String(now)); } catch (_error) {}
        }
        const until = seenAt + CANCEL_HOLD_MS;
        if (until > now) return { item, until };
      }
      return null;
    };
    let index = 0;
    const step = () => {
      const locked = lockedCanceled();
      if (locked) {
        show(locked.item);
        index = (items.indexOf(locked.item) + 1) % items.length;
        window.setTimeout(step, Math.max(50, locked.until - Date.now()));
        return;
      }
      if (items.length > 1) {
        show(items[index % items.length]);
        index = (index + 1) % items.length;
        window.setTimeout(step, CYCLE_MS);
      } else {
        show(items[0]);
      }
    };
    const locked = lockedCanceled();
    if (locked) {
      show(locked.item);
      index = (items.indexOf(locked.item) + 1) % items.length;
      window.setTimeout(step, Math.max(50, locked.until - Date.now()));
      return;
    }
    show(items[0]);
    index = 1 % items.length;
    if (items.length > 1) window.setTimeout(step, CYCLE_MS);
  }


  function initThemeColor() {
    const meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) return;
    const sync = () => {
      const background = window.getComputedStyle(document.body).backgroundColor;
      if (background && background !== 'rgba(0, 0, 0, 0)' && background !== 'transparent') {
        meta.setAttribute('content', background);
      }
    };
    sync();
    if (window.MutationObserver) {
      const observer = new MutationObserver(sync);
      observer.observe(document.documentElement, {
        attributes: true, attributeFilter: ['data-tema']
      });
    }
  }


  function initFamilyCarousel() {
    const root = document.querySelector('[data-family-carousel]');
    if (!root) return;
    const track = root.querySelector('[data-family-track]');
    const dotsRoot = root.querySelector('[data-family-dots]');
    if (!track) return;
    const cards = Array.from(track.querySelectorAll('.pub-family'));
    if (cards.length < 2) return;
    const media = window.matchMedia ? window.matchMedia('(max-width: 620px)') : null;
    const CYCLE_MS = 2000;
    const PAUSE_MS = 15000;
    const SWIPE_THRESHOLD = 42;
    let index = 0;
    let timer = 0;
    let pausedUntil = 0;
    let drag = null;
    let blockClick = false;
    let blockClickTimer = 0;
    const dots = [];

    function isMobile() {
      return media ? media.matches : window.innerWidth <= 620;
    }

    function applyTransform(animate, dx) {
      if (!isMobile()) {
        track.style.transition = '';
        track.style.transform = '';
        for (const card of cards) {
          card.removeAttribute('aria-hidden');
          card.removeAttribute('tabindex');
        }
        return;
      }
      const width = root.clientWidth || (cards[0] ? cards[0].getBoundingClientRect().width : 1) || 1;
      track.style.transition = animate ? 'transform .36s ease' : 'none';
      track.style.transform = `translate3d(${(-index * width) + (dx || 0)}px, 0, 0)`;
      cards.forEach((card, i) => {
        if (i === index) {
          card.removeAttribute('aria-hidden');
          card.removeAttribute('tabindex');
        } else {
          card.setAttribute('aria-hidden', 'true');
          card.setAttribute('tabindex', '-1');
        }
      });
      dots.forEach((dot, i) => {
        dot.classList.toggle('pub-family-dot-active', i === index);
        if (i === index) dot.setAttribute('aria-current', 'true');
        else dot.removeAttribute('aria-current');
      });
    }

    function goTo(next, animate) {
      index = ((next % cards.length) + cards.length) % cards.length;
      applyTransform(animate);
    }

    function schedule(delay) {
      window.clearTimeout(timer);
      timer = 0;
      if (!isMobile()) return;
      timer = window.setTimeout(() => {
        timer = 0;
        if (!isMobile()) return;
        if (Date.now() < pausedUntil) {
          schedule(Math.max(50, pausedUntil - Date.now()));
          return;
        }
        index = (index + 1) % cards.length;
        applyTransform(true);
        schedule(CYCLE_MS);
      }, delay);
    }

    function pauseAuto() {
      if (!isMobile()) return;
      pausedUntil = Date.now() + PAUSE_MS;
      schedule(PAUSE_MS);
    }

    function removeDragListeners() {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('pointercancel', onPointerCancel);
    }

    function finishDrag(event, cancelled) {
      if (!drag || (event && event.pointerId !== drag.id)) return;
      const state = drag;
      drag = null;
      removeDragListeners();
      root.classList.remove('pub-family-dragging');
      if (!isMobile() || !state.axis) {
        applyTransform(true);
        return;
      }
      if (state.axis === 'y') {
        // Gesto vertical: só impede que o arrasto abra o card por engano.
        if (!cancelled) {
          blockClick = true;
          window.clearTimeout(blockClickTimer);
          blockClickTimer = window.setTimeout(() => { blockClick = false; }, 350);
        }
        applyTransform(true);
        return;
      }
      const dx = state.lastX - state.startX;
      if (!cancelled) {
        blockClick = true;
        window.clearTimeout(blockClickTimer);
        blockClickTimer = window.setTimeout(() => { blockClick = false; }, 350);
      }
      if (!cancelled && dx <= -SWIPE_THRESHOLD) goTo(index + 1, true);
      else if (!cancelled && dx >= SWIPE_THRESHOLD) goTo(index - 1, true);
      else applyTransform(true);
      if (!cancelled) pauseAuto();
    }

    function onPointerDown(event) {
      if (!isMobile() || drag) return;
      if (event.pointerType === 'mouse' && event.button !== 0) return;
      drag = {
        id: event.pointerId,
        startX: event.clientX,
        startY: event.clientY,
        lastX: event.clientX,
        axis: null
      };
      window.addEventListener('pointermove', onPointerMove, { passive: false });
      window.addEventListener('pointerup', onPointerUp);
      window.addEventListener('pointercancel', onPointerCancel);
    }

    function onPointerMove(event) {
      if (!drag || event.pointerId !== drag.id) return;
      const dx = event.clientX - drag.startX;
      const dy = event.clientY - drag.startY;
      if (!drag.axis) {
        if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
        drag.axis = Math.abs(dx) > Math.abs(dy) ? 'x' : 'y';
        if (drag.axis === 'x') root.classList.add('pub-family-dragging');
      }
      if (drag.axis !== 'x') return;
      if (event.cancelable) event.preventDefault();
      drag.lastX = event.clientX;
      applyTransform(false, drag.lastX - drag.startX);
    }

    function onPointerUp(event) { finishDrag(event, false); }
    function onPointerCancel(event) { finishDrag(event, true); }

    cards.forEach((card, i) => {
      if (!dotsRoot) return;
      const title = card.querySelector('h3')?.textContent?.trim()
        || `Área ${i + 1}`;
      const dot = document.createElement('button');
      dot.type = 'button';
      dot.className = 'pub-family-dot';
      dot.setAttribute('aria-label', `Ir para ${title}`);
      dot.addEventListener('click', () => {
        goTo(i, true);
        pauseAuto();
      });
      dotsRoot.appendChild(dot);
      dots.push(dot);
    });
    root.addEventListener('pointerdown', onPointerDown);
    root.addEventListener('click', (event) => {
      if (!blockClick) return;
      blockClick = false;
      window.clearTimeout(blockClickTimer);
      event.preventDefault();
      event.stopPropagation();
    }, true);
    track.addEventListener('dragstart', (event) => event.preventDefault());

    function syncMode() {
      if (!isMobile()) {
        window.clearTimeout(timer);
        timer = 0;
        pausedUntil = 0;
        if (drag) {
          drag = null;
          removeDragListeners();
          root.classList.remove('pub-family-dragging');
        }
        applyTransform(false);
        return;
      }
      applyTransform(false);
      if (!timer) schedule(CYCLE_MS);
    }

    if (media) {
      if (media.addEventListener) media.addEventListener('change', syncMode);
      else if (media.addListener) media.addListener(syncMode);
    }
    window.addEventListener('resize', () => {
      if (isMobile() && !drag) applyTransform(false);
    });
    syncMode();
  }


  function init() {
    initRequestFlow();
    initCepLookup();
    initGeolocationAssist();
    initPaymentHint();
    initRequestSelection();
    initRequestSteps();
    initRequestDraft();
    initServiceSuggestionFilter();
    initCatalogSearch();
    initAccountDraft();
    initHomeRequestDialog();
    initProviderRequestWarning();
    initSavedAddresses();
    initHeroOsStatus();
    initPublicOsMemory();
    initFamilyCarousel();
    initThemeColor();
    const service = document.querySelector('[data-public-service-form]');
    const addButton = document.querySelector('[data-public-add]');
    if (service) {
      updatePublicPrice(service);
      updatePublicImage(service);
      service.addEventListener('change', () => {
        updatePublicPrice(service);
        updatePublicImage(service);
      });
      service.addEventListener('input', () => {
        updatePublicPrice(service);
        updatePublicImage(service);
      });
      if (addButton) {
        addButton.addEventListener('click', () => addCurrentService(service));
      }
    }
    const cartRoot = document.querySelector('[data-public-cart]');
    if (cartRoot) renderCart(cartRoot);
    updateCount(readCart());
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
