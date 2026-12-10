const Shell = (() => {
  const ICONS = {
    dashboard: '<path d="M4 13h6V4H4v9Zm0 7h6v-5H4v5Zm10 0h6V11h-6v9Zm0-16v5h6V4h-6Z"/>',
    clientes: '<path d="M4 21V6l7-3 7 3v15M4 21h16M4 21v-2M20 21v-2M9 21v-4h4v4M9 10h.01M13 10h.01M9 14h.01M13 14h.01"/>',
    colaboradores: '<path d="M17 21v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2M10 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM21 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
    ponto: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/>',
    documentos: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/>',
    uniformes: '<path d="m6 4-3 3 3 4h2v9h8v-9h2l3-4-3-3-4 2h-2L6 4Z"/>',
    ocorrencias: '<path d="M12 3 2 20h20L12 3Z"/><path d="M12 10v4M12 17h.01"/>',
    avisos: '<path d="M3 11v3a1 1 0 0 0 1 1h2l5 4V6L6 10H4a1 1 0 0 0-1 1Z"/><path d="M16 8a5 5 0 0 1 0 8M19 5a9 9 0 0 1 0 14"/>',
    agendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/><circle cx="8" cy="14.5" r="1"/><circle cx="12" cy="14.5" r="1"/><circle cx="16" cy="14.5" r="1"/>',
    'visita-comercial': '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
    supervisao: '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    vagas: '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>',
    usuarios: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/>',
    asos: '<path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2"/><path d="M9 3h6v4H9z"/><path d="m9 14 2 2 4-4"/>',
    veiculos: '<path d="M5 17h14M5 17a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm14 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4ZM5 17V9l2-4h10l2 4v8"/><path d="M5 12h14"/>',
    permissoes: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
    relatorios: '<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
    'custos-diarios': '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18"/><circle cx="8" cy="14" r="1.5"/>',
    estoque: '<path d="M21 8 12 3 3 8l9 5 9-5Z"/><path d="M3 8v8l9 5 9-5V8"/><path d="M12 13v8"/>',
    'mapa-servico': '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8 7h6a4 4 0 0 1 4 4v2a4 4 0 0 1-4 4H8"/>',
    crm: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21l7.8-7.5 1-1.1a5.5 5.5 0 0 0 0-7.8Z"/><path d="M3.5 12h4l2-3 3 6 2-3h6"/>',
    'mapa-clientes': '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2Z"/><path d="M9 4v14M15 6v14"/>',
    'retorno-documentos': '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z"/><path d="M14 3v5h5"/><path d="m9 14 2 2 4-4"/>',
    gerencia: '<path d="M4 4h16v16H4z"/><path d="M4 9h16M9 9v11M13 13h4M13 17h4"/>',
    'proposta-comercial': '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h4"/>',
    'solicitacoes-proposta': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 9h8M8 13h5"/>',
    'simulador-agente': '<rect x="6" y="2" width="12" height="20" rx="2"/><path d="M10 6h4M9 11h6M9 15h4"/>',
    empresas: '<path d="M3 21h18M6 21V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v16M9 8h1M13 8h1M9 12h1M13 12h1M9 16h1M13 16h1M14 21v-6h4a1 1 0 0 1 1 1v5"/>',
  };

  // A ordem de exibicao e' calculada em ordenarMenu(): Painel fixo no topo,
  // os demais em ordem alfabetica, cada submenu logo abaixo do seu menu principal.
  const NAV_ITEMS_ORIGINAL = [
    { key: 'dashboard', label: 'Painel', href: '/dashboard', fixoNoTopo: true },
    { key: 'clientes', label: 'Clientes', href: '/clientes' },
    { key: 'mapa-clientes', label: 'Mapa de Clientes', href: '/mapa-clientes', submenu: true, pai: 'clientes' },
    { key: 'colaboradores', label: 'Colaboradores', href: '/colaboradores' },
    { key: 'retorno-documentos', label: 'Retorno de Documentos', href: '/retorno-documentos', submenu: true, pai: 'colaboradores' },
    { key: 'ocorrencias', label: 'Ocorrências', href: '/ocorrencias' },
    { key: 'avisos', label: 'Avisos', href: '/avisos' },
    { key: 'vagas', label: 'Vagas Abertas', href: '/vagas' },
    { key: 'agendar', label: 'Agenda', href: '/agendar' },
    { key: 'supervisao', label: 'Supervisão', href: '/supervisao' },
    { key: 'visita-comercial', label: 'Visita Comercial', href: '/visita-comercial' },
    { key: 'custos-diarios', label: 'Custos Diários', href: '/custos-diarios' },
    { key: 'asos', label: 'ASOs', href: '/asos', moduloPermissao: 'asos' },
    { key: 'veiculos', label: 'Veículos', href: '/veiculos', moduloPermissao: 'veiculos' },
    { key: 'crm', label: 'CRM', href: '/crm', moduloPermissao: 'crm' },
    { key: 'relatorios', label: 'Relatórios', href: '/relatorios', moduloPermissao: 'relatorios' },
    { key: 'estoque', label: 'Estoque', href: '/estoque', moduloPermissao: 'estoque' },
    { key: 'mapa-servico', label: 'Mapa de Serviço', href: '/mapa-servico', moduloPermissao: 'mapa_servico' },
    { key: 'usuarios', label: 'Usuários', href: '/usuarios', moduloPermissao: 'usuarios' },
    { key: 'permissoes', label: 'Permissões', href: '/permissoes', apenasSuperAdmin: true },
    // fixo por e-mail no backend (eh_gerencia); so aparece depois que /minhas-permissoes confirma
    { key: 'gerencia', label: 'Gerência', href: '/gerencia', moduloPermissao: 'gerencia', ocultoPorPadrao: true },
    // submenu da Gerencia; modulo "propostas" - por padrao so administradores (liberavel em Permissoes)
    { key: 'proposta-comercial', label: 'Proposta Comercial', href: '/proposta-comercial', moduloPermissao: 'propostas', ocultoPorPadrao: true, submenu: true, pai: 'gerencia' },
    // pedidos de proposta (manual hoje, WhatsApp no futuro); mesmo modulo "propostas"
    { key: 'solicitacoes-proposta', label: 'Solicitações de Proposta', href: '/solicitacoes-proposta', moduloPermissao: 'propostas', ocultoPorPadrao: true, submenu: true, pai: 'gerencia' },
    // conversa de teste com o agente que vai atender o WhatsApp; mesmo modulo "propostas"
    { key: 'simulador-agente', label: 'Simulador do agente', href: '/simulador-agente', moduloPermissao: 'propostas', ocultoPorPadrao: true, submenu: true, pai: 'gerencia' },
  ];

  function ordenarMenu(itens) {
    const porNome = (a, b) => a.label.localeCompare(b.label, 'pt-BR', { sensitivity: 'base' });
    const fixos = itens.filter((item) => item.fixoNoTopo);
    const principais = itens.filter((item) => !item.fixoNoTopo && !item.pai).sort(porNome);
    const resultado = [...fixos];
    principais.forEach((principal) => {
      resultado.push(principal);
      itens.filter((item) => item.pai === principal.key).sort(porNome).forEach((filho) => resultado.push(filho));
    });
    // subitem cujo menu principal nao existe na lista: nao some, vai para o fim
    itens.forEach((item) => { if (!resultado.includes(item)) resultado.push(item); });
    return resultado;
  }

  const NAV_ITEMS = ordenarMenu(NAV_ITEMS_ORIGINAL);

  function classesNavItem(item, paginaAtiva) {
    return `nav-item${item.submenu ? ' nav-subitem' : ''}${item.fixoNoTopo ? ' nav-item-destaque' : ''}${item.key === paginaAtiva ? ' active' : ''}`;
  }

  let paginaAtivaMenu = null;
  // menus principais com o submenu aberto; todos comecam recolhidos, exceto o da pagina atual
  const submenusAbertos = new Set();
  const ICONE_SETA = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg>';

  // Coloca a seta (>) ao lado de cada menu principal que tem submenu e
  // esconde os subitens recolhidos. Chamado de novo depois que o ajuste
  // por permissoes adiciona/remove itens.
  function aplicarSubmenus() {
    const hrefPorChave = {};
    NAV_ITEMS.forEach((item) => { hrefPorChave[item.key] = item.href; });

    const paisComFilhos = new Set();
    NAV_ITEMS.forEach((item) => {
      if (!item.pai) return;
      const linkFilho = document.querySelector(`.nav-item[href="${item.href}"]`);
      if (!linkFilho) return;
      const linkPai = document.querySelector(`.nav-item[href="${hrefPorChave[item.pai]}"]`);
      if (!linkPai) {
        // sem o menu principal (sem permissao), o subitem fica sempre visivel
        linkFilho.classList.remove('nav-subitem-recolhido');
        return;
      }
      paisComFilhos.add(item.pai);
      linkFilho.classList.toggle('nav-subitem-recolhido', !submenusAbertos.has(item.pai));
    });

    paisComFilhos.forEach((chavePai) => {
      const linkPai = document.querySelector(`.nav-item[href="${hrefPorChave[chavePai]}"]`);
      let botao = linkPai.querySelector('.nav-toggle');
      if (!botao) {
        linkPai.insertAdjacentHTML('beforeend', `<button type="button" class="nav-toggle">${ICONE_SETA}</button>`);
        botao = linkPai.querySelector('.nav-toggle');
        botao.addEventListener('click', (evento) => {
          // o botao fica dentro do link: nao deixa navegar
          evento.preventDefault();
          evento.stopPropagation();
          if (submenusAbertos.has(chavePai)) submenusAbertos.delete(chavePai);
          else submenusAbertos.add(chavePai);
          aplicarSubmenus();
        });
      }
      const aberto = submenusAbertos.has(chavePai);
      botao.classList.toggle('aberto', aberto);
      botao.setAttribute('aria-expanded', aberto ? 'true' : 'false');
      const rotulo = aberto ? 'Recolher submenu' : 'Mostrar submenu';
      botao.title = rotulo;
      botao.setAttribute('aria-label', rotulo);
    });
  }

  function autenticacao() {
    const bruto = localStorage.getItem('operacoes_auth');
    if (!bruto) {
      window.location.href = '/login';
      return null;
    }
    return JSON.parse(bruto);
  }

  function sair() {
    localStorage.removeItem('operacoes_auth');
    window.location.href = '/login';
  }

  async function chamarApi(caminho, opcoes = {}) {
    const auth = autenticacao();
    if (!auth) return null;

    const cabecalhos = { Authorization: `Bearer ${auth.access_token}` };
    if (opcoes.body) {
      cabecalhos['Content-Type'] = 'application/json';
    }

    const resposta = await fetch(caminho, {
      method: opcoes.method || 'GET',
      headers: cabecalhos,
      body: opcoes.body ? JSON.stringify(opcoes.body) : undefined,
    });

    if (resposta.status === 401) {
      sair();
      return null;
    }

    if (!resposta.ok) {
      const erro = new Error(`Falha ao chamar ${caminho}: ${resposta.status}`);
      erro.status = resposta.status;
      try {
        erro.detalhe = (await resposta.json()).detail;
      } catch (_) {
        // resposta sem corpo JSON, sem problema
      }
      throw erro;
    }

    if (resposta.status === 204) {
      return true;
    }

    return resposta.json();
  }

  function linkWhatsApp(telefone) {
    const digitos = telefone.replace(/\D/g, '');
    const comCodigoPais = digitos.startsWith('55') ? digitos : `55${digitos}`;
    return `https://wa.me/${comCodigoPais}`;
  }

  function formatarCpf(cpf) {
    if (!cpf) return '';
    const digitos = cpf.replace(/\D/g, '');
    if (digitos.length !== 11) return cpf;
    return `${digitos.slice(0, 3)}.${digitos.slice(3, 6)}.${digitos.slice(6, 9)}-${digitos.slice(9)}`;
  }

  function icone(chave) {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[chave] || ''}</svg>`;
  }

  async function ajustarMenuConformePermissoes() {
    try {
      const permissoes = await chamarApi('/minhas-permissoes');
      if (!permissoes) return;

      NAV_ITEMS.forEach((item) => {
        try {
          if (!item.moduloPermissao) return;
          const link = document.querySelector(`.nav-item[href="${item.href}"]`);
          const temAcesso = !!permissoes[item.moduloPermissao];

          if (temAcesso && !link) {
            // usuario tem permissao (override liberado) mas o item estava escondido - adiciona na posicao certa da ordem do menu
            const novoLinkHtml = `
              <a class="${classesNavItem(item, paginaAtivaMenu)}" href="${item.href}">
                ${icone(item.key)}
                <span>${item.label}</span>
              </a>
            `;
            // entra antes do proximo item (na ordem do menu) que ja esta na tela
            const proximo = NAV_ITEMS.slice(NAV_ITEMS.indexOf(item) + 1)
              .map((outro) => document.querySelector(`.nav-item[href="${outro.href}"]`))
              .find(Boolean);
            if (proximo) {
              proximo.insertAdjacentHTML('beforebegin', novoLinkHtml);
            } else {
              document.querySelector('.sidebar-nav').insertAdjacentHTML('beforeend', novoLinkHtml);
            }
          } else if (!temAcesso && link) {
            // usuario nao tem permissao (override bloqueado) mesmo sendo do escritorio - remove
            link.remove();
          }
        } catch (erroItem) {
          // um item com problema nao pode travar o ajuste dos demais
        }
      });
      aplicarSubmenus();
    } catch (erro) {
      // silencioso: se falhar, mantem o comportamento padrao (baseado no papel)
    }
  }

  // Tema claro/escuro: a escolha fica salva no navegador de cada pessoa
  const CHAVE_TEMA = 'operacoes_tema';
  const ICONE_LUA = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>';
  const ICONE_SOL = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';

  const ICONE_CHAVE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="7.5" cy="15.5" r="4.5"/><path d="M10.7 12.3 21 2M16 7l3 3M18.5 4.5l2 2"/></svg>';

  function temaAtual() {
    return document.documentElement.getAttribute('data-tema') === 'escuro' ? 'escuro' : 'claro';
  }

  function aplicarTema(tema) {
    if (tema === 'escuro') {
      document.documentElement.setAttribute('data-tema', 'escuro');
    } else {
      document.documentElement.removeAttribute('data-tema');
    }
  }

  function atualizarBotaoTema() {
    const botao = document.getElementById('btn-tema');
    if (!botao) return;
    const escuro = temaAtual() === 'escuro';
    botao.innerHTML = escuro ? ICONE_SOL : ICONE_LUA;
    const rotulo = escuro ? 'Mudar para o tema claro' : 'Mudar para o tema escuro';
    botao.title = rotulo;
    botao.setAttribute('aria-label', rotulo);
  }

  function alternarTema() {
    const novo = temaAtual() === 'escuro' ? 'claro' : 'escuro';
    aplicarTema(novo);
    try { localStorage.setItem(CHAVE_TEMA, novo); } catch (e) { /* sem storage: vale so nesta pagina */ }
    atualizarBotaoTema();
  }

  // aplica o tema salvo assim que o shell.js carrega, antes de desenhar a tela
  try { aplicarTema(localStorage.getItem(CHAVE_TEMA)); } catch (e) { /* ignora */ }

  function montar(paginaAtiva, tituloTopbar) {
    const auth = autenticacao();
    if (!auth) return null;
    paginaAtivaMenu = paginaAtiva;
    const itemAtivo = NAV_ITEMS.find((item) => item.key === paginaAtiva);
    if (itemAtivo && itemAtivo.pai) submenusAbertos.add(itemAtivo.pai);

    const itensVisiveis = NAV_ITEMS.filter((item) => {
      if (item.apenasSuperAdmin) return !!auth.super_admin;
      if (item.ocultoPorPadrao) return false;
      if (item.moduloPermissao) return auth.papel === 'escritorio';
      return true;
    });

    const linksHtml = itensVisiveis
      .map((item) => `
        <a class="${classesNavItem(item, paginaAtiva)}" href="${item.href}">
          ${icone(item.key)}
          <span>${item.label}</span>
        </a>
      `)
      .join('');

    const sidebarHtml = `
      <div class="sidebar">
        <div class="wordmark-block">
          <img src="/static/logo-starsul.png" alt="Grupo Star Sul" class="sidebar-logo">
          <div class="app-name">operações</div>
        </div>
        <nav class="sidebar-nav">${linksHtml}</nav>
      </div>
    `;

    const appShell = document.getElementById('app-shell');
    appShell.insertAdjacentHTML('afterbegin', sidebarHtml);
    aplicarSubmenus();

    const linkAtivo = document.querySelector('.nav-item.active');
    if (linkAtivo) {
      linkAtivo.scrollIntoView({ block: 'nearest', inline: 'center' });
    }

    document.getElementById('topbar-title').textContent = tituloTopbar;
    document.getElementById('topbar-title').insertAdjacentHTML(
      'afterend',
      '<button class="btn-abrir-chamado" id="btn-abrir-chamado">+ Abrir chamado</button>'
    );

    const userInfoHtml = `
      <div class="user-info">
        <span id="user-nome">${auth.nome}</span>
        <span class="papel-badge">${auth.papel}</span>
        <button class="btn-ghost btn-tema" id="btn-tema" type="button"></button>
        <button class="btn-ghost btn-tema" id="btn-alterar-senha" type="button" title="Alterar minha senha" aria-label="Alterar minha senha">${ICONE_CHAVE}</button>
        <button class="btn-ghost" id="btn-sair">Sair</button>
      </div>
    `;
    document.getElementById('topbar').insertAdjacentHTML('beforeend', userInfoHtml);
    document.getElementById('btn-sair').addEventListener('click', sair);
    document.getElementById('btn-alterar-senha').addEventListener('click', abrirModalAlterarSenha);
    atualizarBotaoTema();
    document.getElementById('btn-tema').addEventListener('click', alternarTema);

    montarModalChamado();
    document.getElementById('btn-abrir-chamado').addEventListener('click', abrirModalChamado);
    atualizarBadgeAvisos();
    atualizarBadgeOcorrencias();
    atualizarBadgeVisitasComerciais();
    setInterval(() => {
      atualizarBadgeOcorrencias();
      atualizarBadgeVisitasComerciais();
    }, 60000);
    ajustarMenuConformePermissoes();

    return auth;
  }

  async function atualizarBadge(caminhoApi, hrefMenu) {
    try {
      const resultado = await chamarApi(caminhoApi);
      if (!resultado) return;

      const link = document.querySelector(`.nav-item[href="${hrefMenu}"]`);
      if (!link) return;

      const badgeExistente = link.querySelector('.nav-badge');
      if (badgeExistente) badgeExistente.remove();

      if (resultado.total > 0) {
        link.insertAdjacentHTML(
          'beforeend',
          `<span class="nav-badge">${resultado.total > 9 ? '9+' : resultado.total}</span>`
        );
      }
    } catch (erro) {
      // silencioso: o balaozinho e' um extra, nao pode quebrar a navegacao
    }
  }

  function atualizarBadgeAvisos() {
    return atualizarBadge('/avisos-dados/nao-lidos', '/avisos');
  }

  function atualizarBadgeOcorrencias() {
    return atualizarBadge('/chamados-dados/nao-vistos', '/ocorrencias');
  }

  function atualizarBadgeVisitasComerciais() {
    return atualizarBadge('/visitas-comerciais-dados/nao-vistas', '/visita-comercial');
  }

  let clientesChamadoCache = [];
  let colaboradoresChamadoCache = [];

  // ---------- Alterar a propria senha ----------

  function montarModalAlterarSenha() {
    const html = `
      <div class="modal-overlay" id="senha-modal-overlay" hidden>
        <div class="modal" style="max-width: 420px;">
          <div class="modal-header">
            <h3>Alterar minha senha</h3>
            <button class="modal-close" id="senha-modal-fechar" aria-label="Fechar">&times;</button>
          </div>
          <form id="senha-form" novalidate>
            <div class="field">
              <label for="senha-atual">Senha atual</label>
              <input type="password" id="senha-atual" autocomplete="current-password" required>
            </div>
            <div class="field">
              <label for="senha-nova">Nova senha</label>
              <input type="password" id="senha-nova" autocomplete="new-password" minlength="8" required placeholder="Pelo menos 8 caracteres">
            </div>
            <div class="field">
              <label for="senha-confirmar">Confirme a nova senha</label>
              <input type="password" id="senha-confirmar" autocomplete="new-password" minlength="8" required>
            </div>
            <label class="mostrar-senha"><input type="checkbox" id="senha-mostrar"> Mostrar senhas</label>
            <p class="texto-ajuda" style="margin: 10px 0 16px;">Ao trocar a senha, você continua conectado aqui, mas sai automaticamente dos outros aparelhos.</p>
            <div class="error-message" id="senha-modal-erro"></div>
            <div class="error-message sucesso-message" id="senha-modal-sucesso"></div>
            <button type="submit" class="btn-primary" id="senha-modal-enviar">Alterar senha</button>
          </form>
        </div>
      </div>
    `;
    document.body.insertAdjacentHTML('beforeend', html);
    const overlay = document.getElementById('senha-modal-overlay');
    document.getElementById('senha-modal-fechar').addEventListener('click', () => { overlay.hidden = true; });
    overlay.addEventListener('click', (evento) => {
      if (evento.target === overlay) overlay.hidden = true;
    });
    document.getElementById('senha-mostrar').addEventListener('change', (evento) => {
      ['senha-atual', 'senha-nova', 'senha-confirmar'].forEach((id) => {
        document.getElementById(id).type = evento.target.checked ? 'text' : 'password';
      });
    });
    document.getElementById('senha-form').addEventListener('submit', enviarAlterarSenha);
  }

  function abrirModalAlterarSenha() {
    if (!document.getElementById('senha-modal-overlay')) montarModalAlterarSenha();
    document.getElementById('senha-form').reset();
    ['senha-atual', 'senha-nova', 'senha-confirmar'].forEach((id) => { document.getElementById(id).type = 'password'; });
    document.getElementById('senha-modal-erro').classList.remove('visible');
    document.getElementById('senha-modal-sucesso').classList.remove('visible');
    document.getElementById('senha-modal-enviar').hidden = false;
    document.getElementById('senha-modal-overlay').hidden = false;
    document.getElementById('senha-atual').focus();
  }

  async function enviarAlterarSenha(evento) {
    evento.preventDefault();
    const erroBox = document.getElementById('senha-modal-erro');
    const sucessoBox = document.getElementById('senha-modal-sucesso');
    const botao = document.getElementById('senha-modal-enviar');
    erroBox.classList.remove('visible');

    const senhaAtual = document.getElementById('senha-atual').value;
    const novaSenha = document.getElementById('senha-nova').value;
    const confirmarSenha = document.getElementById('senha-confirmar').value;
    let problema = null;
    if (!senhaAtual) problema = 'Informe a sua senha atual.';
    else if (novaSenha.length < 8) problema = 'A nova senha deve ter pelo menos 8 caracteres.';
    else if (novaSenha !== confirmarSenha) problema = 'A confirmação não confere com a nova senha.';
    else if (novaSenha === senhaAtual) problema = 'A nova senha precisa ser diferente da atual.';
    if (problema) {
      erroBox.textContent = problema;
      erroBox.classList.add('visible');
      return;
    }

    botao.disabled = true;
    botao.textContent = 'Alterando...';
    try {
      const resposta = await chamarApi('/auth/alterar-senha', {
        method: 'POST',
        body: { senha_atual: senhaAtual, nova_senha: novaSenha, confirmar_senha: confirmarSenha },
      });
      if (resposta === null) return;
      // token novo: as sessoes antigas (inclusive a deste aparelho) deixaram de valer
      localStorage.setItem('operacoes_auth', JSON.stringify(resposta));
      document.getElementById('senha-form').reset();
      sucessoBox.textContent = 'Senha alterada com sucesso.';
      sucessoBox.classList.add('visible');
      botao.hidden = true;
      setTimeout(() => { document.getElementById('senha-modal-overlay').hidden = true; }, 1800);
    } catch (erro) {
      erroBox.textContent = erro.detalhe || 'Não foi possível alterar a senha agora.';
      erroBox.classList.add('visible');
    } finally {
      botao.disabled = false;
      botao.textContent = 'Alterar senha';
    }
  }

  function montarModalChamado() {
    const html = `
      <div class="modal-overlay" id="chamado-modal-overlay" hidden>
        <div class="modal">
          <div class="modal-header">
            <h3>Abrir chamado</h3>
            <button class="modal-close" id="chamado-modal-fechar" aria-label="Fechar">&times;</button>
          </div>
          <form id="chamado-form">
            <div class="field">
              <label for="chamado-cliente-busca">Cliente</label>
              <div class="busca-select">
                <input type="text" id="chamado-cliente-busca" placeholder="Digite pra buscar, ou deixe em branco pro Escritório ADM..." autocomplete="off" required>
                <input type="hidden" id="chamado-cliente-id">
                <div class="busca-select-resultados" id="chamado-cliente-resultados" hidden></div>
              </div>
            </div>
            <div class="field">
              <label for="chamado-colaborador-busca">Colaborador (opcional, se o assunto for de alguém específico)</label>
              <div class="busca-select">
                <input type="text" id="chamado-colaborador-busca" placeholder="Digite pra buscar, ou deixe em branco..." autocomplete="off">
                <input type="hidden" id="chamado-colaborador-id">
                <div class="busca-select-resultados" id="chamado-colaborador-resultados" hidden></div>
              </div>
            </div>
            <div class="field">
              <label for="chamado-tipo">Tipo de chamado</label>
              <select id="chamado-tipo" required></select>
            </div>
            <div class="field">
              <label for="chamado-prioridade">Prioridade</label>
              <select id="chamado-prioridade" required></select>
            </div>
            <div class="field">
              <label for="chamado-responsavel">Responsável</label>
              <select id="chamado-responsavel" required></select>
            </div>
            <div class="field">
              <label for="chamado-descricao">Descrição</label>
              <textarea id="chamado-descricao" rows="4" required placeholder="Detalhe o que precisa ser feito..."></textarea>
            </div>
            <div class="error-message" id="chamado-modal-erro"></div>
            <button type="submit" class="btn-primary" id="chamado-modal-enviar">Abrir chamado</button>
          </form>
        </div>
      </div>
    `;
    document.body.insertAdjacentHTML('beforeend', html);

    document.getElementById('chamado-modal-fechar').addEventListener('click', fecharModalChamado);
    document.getElementById('chamado-modal-overlay').addEventListener('click', (evento) => {
      if (evento.target.id === 'chamado-modal-overlay') fecharModalChamado();
    });

    const inputBuscaCliente = document.getElementById('chamado-cliente-busca');
    inputBuscaCliente.addEventListener('input', () => {
      document.getElementById('chamado-cliente-id').value = '';
      renderizarResultadosBusca(clientesChamadoCache, inputBuscaCliente.value, 'chamado-cliente-resultados');
    });
    inputBuscaCliente.addEventListener('focus', () => renderizarResultadosBusca(clientesChamadoCache, inputBuscaCliente.value, 'chamado-cliente-resultados'));
    document.getElementById('chamado-cliente-resultados').addEventListener('click', (evento) => {
      const item = evento.target.closest('.busca-select-item');
      if (!item) return;
      document.getElementById('chamado-cliente-id').value = item.dataset.id;
      inputBuscaCliente.value = item.dataset.nome;
      document.getElementById('chamado-cliente-resultados').hidden = true;
    });

    const inputBuscaColaborador = document.getElementById('chamado-colaborador-busca');
    inputBuscaColaborador.addEventListener('input', () => {
      document.getElementById('chamado-colaborador-id').value = '';
      renderizarResultadosBusca(colaboradoresChamadoCache, inputBuscaColaborador.value, 'chamado-colaborador-resultados');
    });
    inputBuscaColaborador.addEventListener('focus', () => renderizarResultadosBusca(colaboradoresChamadoCache, inputBuscaColaborador.value, 'chamado-colaborador-resultados'));
    document.getElementById('chamado-colaborador-resultados').addEventListener('click', (evento) => {
      const item = evento.target.closest('.busca-select-item');
      if (!item) return;
      document.getElementById('chamado-colaborador-id').value = item.dataset.id;
      inputBuscaColaborador.value = item.dataset.nome;
      document.getElementById('chamado-colaborador-resultados').hidden = true;
    });

    document.addEventListener('click', (evento) => {
      if (!evento.target.closest('.busca-select')) {
        document.querySelectorAll('.busca-select-resultados').forEach((el) => { el.hidden = true; });
      }
    });

    document.getElementById('chamado-form').addEventListener('submit', enviarChamado);
  }

  function renderizarResultadosBusca(lista, termo, idResultados) {
    const resultadosBox = document.getElementById(idResultados);
    const termoNormalizado = termo.trim().toLowerCase();
    const filtrados = termoNormalizado
      ? lista.filter((c) => c.nome.toLowerCase().includes(termoNormalizado))
      : lista;

    if (filtrados.length === 0) {
      resultadosBox.innerHTML = '<div class="busca-select-vazio">Nada encontrado.</div>';
    } else {
      resultadosBox.innerHTML = filtrados
        .slice(0, 50)
        .map(
          (c) => `
          <div class="busca-select-item" data-id="${c.id}" data-nome="${c.nome}">
            ${c.empresa ? `<span class="busca-select-grupo">${c.empresa}</span>` : ''}
            ${c.nome}
          </div>
        `
        )
        .join('');
    }
    resultadosBox.hidden = false;
  }

  async function abrirModalChamado() {
    const erroBox = document.getElementById('chamado-modal-erro');
    erroBox.classList.remove('visible');
    document.getElementById('chamado-form').reset();
    document.getElementById('chamado-cliente-id').value = '';
    document.getElementById('chamado-colaborador-id').value = '';

    const [clientes, colaboradores, tiposEStatus, pessoas] = await Promise.all([
      chamarApi('/clientes-dados'),
      chamarApi('/colaboradores-dados'),
      chamarApi('/chamados-tipos'),
      chamarApi('/pessoas?apenas_responsavel_chamado=true'),
    ]);

    // "ESCRITÓRIO ADM" sempre por primeiro na lista, pra ficar visível de cara
    clientesChamadoCache = [
      ...clientes.filter((c) => c.nome === 'ESCRITÓRIO ADM').map((c) => ({ id: c.id, nome: c.nome, empresa: null })),
      ...clientes.filter((c) => c.nome !== 'ESCRITÓRIO ADM').map((c) => ({ id: c.id, nome: c.nome, empresa: c.empresa_nome })),
    ];
    colaboradoresChamadoCache = colaboradores.map((c) => ({ id: c.id, nome: c.nome, empresa: c.empresa_nome }));

    const selectTipo = document.getElementById('chamado-tipo');
    selectTipo.innerHTML = tiposEStatus.tipos
      .map((t) => `<option value="${t.chave}">${t.label}</option>`)
      .join('');

    const selectPrioridade = document.getElementById('chamado-prioridade');
    selectPrioridade.innerHTML = tiposEStatus.prioridades
      .map((p) => `<option value="${p.chave}"${p.chave === 'normal' ? ' selected' : ''}>${p.label}</option>`)
      .join('');

    const selectResponsavel = document.getElementById('chamado-responsavel');
    selectResponsavel.innerHTML = pessoas
      .map((p) => `<option value="${p.id}">${p.nome} (${p.papel === 'escritorio' ? 'Escritório' : 'Supervisor'})</option>`)
      .join('');

    document.getElementById('chamado-modal-overlay').hidden = false;
  }

  function fecharModalChamado() {
    document.getElementById('chamado-modal-overlay').hidden = true;
  }

  async function enviarChamado(evento) {
    evento.preventDefault();
    const erroBox = document.getElementById('chamado-modal-erro');
    const botao = document.getElementById('chamado-modal-enviar');
    erroBox.classList.remove('visible');

    const clienteIdValor = document.getElementById('chamado-cliente-id').value;
    if (!clienteIdValor) {
      erroBox.textContent = 'Escolha um cliente na lista de busca (ou o Escritório ADM, pra assuntos internos).';
      erroBox.classList.add('visible');
      return;
    }

    const colaboradorIdValor = document.getElementById('chamado-colaborador-id').value;

    const corpo = {
      cliente_id: Number(clienteIdValor),
      colaborador_id: colaboradorIdValor ? Number(colaboradorIdValor) : null,
      tipo: document.getElementById('chamado-tipo').value,
      prioridade: document.getElementById('chamado-prioridade').value,
      responsavel_id: Number(document.getElementById('chamado-responsavel').value),
      descricao: document.getElementById('chamado-descricao').value,
    };

    botao.disabled = true;
    botao.textContent = 'Abrindo...';

    try {
      await chamarApi('/chamados-dados', { method: 'POST', body: corpo });
      window.location.href = '/ocorrencias';
    } catch (erro) {
      erroBox.textContent = erro.detalhe || 'Não foi possível abrir o chamado. Tente novamente.';
      erroBox.classList.add('visible');
      botao.disabled = false;
      botao.textContent = 'Abrir chamado';
    }
  }

  return { montar, chamarApi, sair, autenticacao, icone, atualizarBadgeAvisos, atualizarBadgeOcorrencias, atualizarBadgeVisitasComerciais, linkWhatsApp, formatarCpf };
})();

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/service-worker.js').catch(() => {
      // se falhar, o sistema continua funcionando normal pelo navegador
    });
  });
}
