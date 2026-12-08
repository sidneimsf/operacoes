const auth = Shell.montar('solicitacoes-proposta', 'Solicitações de Proposta');

let config = null;
let solicitacao = null; // dados vindos do servidor (null = nova)
let diasSelecionados = new Set();

// ---------- utilidades ----------

function escaparHtml(texto) {
  return String(texto ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatarDataHora(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function opcoes(lista, vazio) {
  const primeira = vazio ? `<option value="">${escaparHtml(vazio)}</option>` : '';
  return primeira + lista.map((i) => `<option value="${i.chave}">${escaparHtml(i.label)}</option>`).join('');
}

function labelDe(lista, chave) {
  return (lista.find((i) => i.chave === chave) || {}).label || chave;
}

// erros de validacao do Pydantic (422) chegam como lista
function mensagemErro(erro, padrao) {
  const detalhe = erro && erro.detalhe;
  if (Array.isArray(detalhe)) {
    return detalhe.map((d) => String(d.msg || '').replace(/^Value error, /, '')).join(' · ') || padrao;
  }
  return detalhe || padrao;
}

function mostrarErro(texto) {
  const caixa = document.getElementById('sol-erro');
  caixa.textContent = texto || '';
  caixa.classList.toggle('visible', Boolean(texto));
}

function mostrarAvisos(avisos) {
  document.getElementById('sol-avisos').innerHTML = (avisos || [])
    .map((a) => `<div class="sol-aviso">${escaparHtml(a)}</div>`)
    .join('');
}

function valor(id) {
  return document.getElementById(id).value.trim();
}

// ---------- dias da semana ----------

function renderizarDias() {
  document.getElementById('sf-dias').innerHTML = config.dias_semana
    .map((d) => `<button type="button" class="prop-dia${diasSelecionados.has(d.chave) ? ' ativo' : ''}" data-dia="${d.chave}" title="${escaparHtml(d.label)}">${escaparHtml(d.curto)}</button>`)
    .join('');
}

// ---------- formulario ----------

function preencherFormulario(s) {
  document.getElementById('sf-cliente-nome').value = s.cliente_nome || '';
  document.getElementById('sf-cliente-empresa').value = s.cliente_empresa || '';
  document.getElementById('sf-cliente-cnpj').value = s.cliente_cnpj || '';
  document.getElementById('sf-cliente-telefone').value = s.cliente_telefone || '';
  document.getElementById('sf-cliente-email').value = s.cliente_email || '';
  document.getElementById('sf-origem').value = s.origem || 'manual';
  document.getElementById('sf-tipo-servico').value = s.tipo_servico || '';
  document.getElementById('sf-tipo-contrato').value = s.tipo_contrato || '';
  document.getElementById('sf-quantidade').value = s.quantidade_pessoas ?? '';
  document.getElementById('sf-endereco').value = s.endereco_local || '';
  document.getElementById('sf-cidade').value = s.cidade || '';
  document.getElementById('sf-turno').value = s.turno || '';
  document.getElementById('sf-horario-inicio').value = s.horario_inicio || '';
  document.getElementById('sf-horario-fim').value = s.horario_fim || '';
  document.getElementById('sf-data-inicio').value = s.data_inicio_desejada || '';
  document.getElementById('sf-descricao').value = s.descricao_atividades || '';
  document.getElementById('sf-observacoes').value = s.observacoes || '';
  diasSelecionados = new Set(s.dias_semana || []);
  renderizarDias();
  renderizarHistorico(s.historico_conversa);
}

function renderizarHistorico(historico) {
  const secao = document.getElementById('sf-secao-historico');
  if (historico === null || historico === undefined || (Array.isArray(historico) && historico.length === 0)) {
    secao.hidden = true;
    return;
  }
  secao.hidden = false;
  const caixa = document.getElementById('sf-historico');
  if (Array.isArray(historico)) {
    // formato esperado do agente: [{autor|role, texto|content, em|data}]
    caixa.innerHTML = historico
      .map((m) => {
        if (typeof m !== 'object' || m === null) return `<div class="sol-msg">${escaparHtml(m)}</div>`;
        const autor = m.autor || m.role || '';
        const texto = m.texto || m.content || m.mensagem || JSON.stringify(m);
        const quando = m.em || m.data || '';
        return `<div class="sol-msg"><div class="sol-msg-autor">${escaparHtml(autor)} <span>${escaparHtml(quando)}</span></div>${escaparHtml(texto)}</div>`;
      })
      .join('');
  } else {
    caixa.innerHTML = `<pre class="sol-msg">${escaparHtml(typeof historico === 'string' ? historico : JSON.stringify(historico, null, 2))}</pre>`;
  }
}

function dadosDoFormulario() {
  const nulo = (id) => valor(id) || null;
  const quantidade = valor('sf-quantidade');
  const dados = {
    origem: document.getElementById('sf-origem').value,
    cliente_nome: nulo('sf-cliente-nome'),
    cliente_empresa: nulo('sf-cliente-empresa'),
    cliente_cnpj: nulo('sf-cliente-cnpj'),
    cliente_telefone: nulo('sf-cliente-telefone'),
    cliente_email: nulo('sf-cliente-email'),
    tipo_servico: nulo('sf-tipo-servico'),
    tipo_contrato: nulo('sf-tipo-contrato'),
    quantidade_pessoas: quantidade ? Number(quantidade) : null,
    endereco_local: nulo('sf-endereco'),
    cidade: nulo('sf-cidade'),
    dias_semana: config.dias_semana.map((d) => d.chave).filter((d) => diasSelecionados.has(d)),
    turno: nulo('sf-turno'),
    horario_inicio: nulo('sf-horario-inicio'),
    horario_fim: nulo('sf-horario-fim'),
    data_inicio_desejada: nulo('sf-data-inicio'),
    descricao_atividades: nulo('sf-descricao'),
    observacoes: nulo('sf-observacoes'),
  };
  // so manda a situacao quando ela foi trocada no select
  const statusEscolhido = document.getElementById('sf-status').value;
  if (!solicitacao || statusEscolhido !== solicitacao.status) dados.status = statusEscolhido;
  return dados;
}

// ---------- painel lateral ----------

function atualizarPainel() {
  const s = solicitacao;
  const status = s ? s.status : 'novo';
  const statusAtual = document.getElementById('sol-status-atual');
  statusAtual.className = `sol-status-grande sol-status sol-status-${status}`;
  statusAtual.textContent = labelDe(config.status, status);

  // select: so as situacoes editaveis; a atual (aprovado/recusado/enviado) aparece travada
  const editaveis = config.status.filter((st) => config.status_editaveis.includes(st.chave));
  let html = opcoes(editaveis);
  if (!config.status_editaveis.includes(status)) {
    html = `<option value="${status}" disabled>${escaparHtml(labelDe(config.status, status))}</option>` + html;
  }
  const select = document.getElementById('sf-status');
  select.innerHTML = html;
  select.value = status;

  document.getElementById('sol-titulo').textContent = s ? `Solicitação nº ${s.id}` : 'Nova solicitação';
  document.getElementById('sol-subtitulo').textContent = s
    ? `criada em ${formatarDataHora(s.criado_em)}${s.criado_por ? ` por ${s.criado_por}` : ''} · ${s.origem_label}`
    : '';

  const validacao = document.getElementById('sol-validacao');
  if (s && s.validado_em) {
    const acao = s.status === 'recusado' ? 'Recusada' : 'Aprovada';
    validacao.innerHTML = `${acao} por <strong>${escaparHtml(s.validado_por || '—')}</strong> em ${formatarDataHora(s.validado_em)}`
      + (s.motivo_recusa ? `<div class="sol-motivo">Motivo: ${escaparHtml(s.motivo_recusa)}</div>` : '');
  } else {
    validacao.innerHTML = '';
  }

  document.getElementById('sol-faltando').innerHTML = s && s.campos_faltando.length
    ? `<strong>Falta preencher:</strong> ${escaparHtml(s.campos_faltando.join(', '))}`
    : '';

  // acoes so depois de salva
  document.getElementById('sol-acoes').hidden = !s;
  if (!s) return;
  const temProposta = Boolean(s.proposta_id);
  document.getElementById('sol-btn-gerar').hidden = temProposta || s.status === 'recusado';
  const link = document.getElementById('sol-link-proposta');
  link.hidden = !temProposta;
  if (temProposta) {
    link.href = `/proposta-comercial?id=${s.proposta_id}`;
    link.textContent = `Abrir proposta ${s.proposta_numero || ''}`.trim();
  }
  document.getElementById('sol-gerencia').hidden = !config.pode_validar || s.status === 'enviado';
  document.getElementById('sol-btn-aprovar').hidden = s.status === 'aprovado';
  document.getElementById('sol-btn-recusar').hidden = s.status === 'recusado';
  document.getElementById('sol-btn-salvar').disabled = s.status === 'enviado';
}

function aplicarSolicitacao(dados) {
  solicitacao = dados;
  preencherFormulario(dados);
  atualizarPainel();
}

// ---------- acoes ----------

async function salvar(evento) {
  evento.preventDefault();
  mostrarErro('');
  mostrarAvisos([]);
  const dados = dadosDoFormulario();
  if (!dados.cliente_nome && !dados.cliente_empresa && !dados.cliente_telefone) {
    mostrarErro('Informe pelo menos o nome, a empresa ou o telefone do cliente.');
    return;
  }
  const botao = document.getElementById('sol-btn-salvar');
  botao.disabled = true;
  try {
    const nova = !solicitacao;
    const resposta = nova
      ? await Shell.chamarApi('/solicitacoes-proposta-dados', { method: 'POST', body: dados })
      : await Shell.chamarApi(`/solicitacoes-proposta-dados/${solicitacao.id}`, { method: 'PATCH', body: dados });
    if (!resposta) return;
    aplicarSolicitacao(resposta);
    if (nova) history.replaceState(null, '', `/solicitacao-proposta?id=${resposta.id}`);
    mostrarAvisos(['Solicitação salva.']);
  } catch (erro) {
    mostrarErro(mensagemErro(erro, 'Não foi possível salvar a solicitação.'));
  } finally {
    botao.disabled = solicitacao ? solicitacao.status === 'enviado' : false;
  }
}

// grava o que estiver na tela antes de gerar/aprovar, para a acao usar os dados corrigidos
async function salvarAlteracoes() {
  const dados = dadosDoFormulario();
  delete dados.status;
  const resposta = await Shell.chamarApi(`/solicitacoes-proposta-dados/${solicitacao.id}`, { method: 'PATCH', body: dados });
  if (resposta) aplicarSolicitacao(resposta);
  return Boolean(resposta);
}

async function acaoSimples(caminho, mensagemPadrao) {
  mostrarErro('');
  mostrarAvisos([]);
  try {
    if (solicitacao.status !== 'enviado' && !(await salvarAlteracoes())) return null;
    return await Shell.chamarApi(caminho, { method: 'POST' });
  } catch (erro) {
    mostrarErro(mensagemErro(erro, mensagemPadrao));
    return null;
  }
}

async function gerarProposta() {
  const botao = document.getElementById('sol-btn-gerar');
  botao.disabled = true;
  const resposta = await acaoSimples(
    `/solicitacoes-proposta-dados/${solicitacao.id}/gerar-proposta`,
    'Não foi possível gerar a proposta.',
  );
  botao.disabled = false;
  if (!resposta) return;
  aplicarSolicitacao(resposta.solicitacao);
  mostrarAvisos([`Proposta ${resposta.proposta.numero} criada como rascunho. Revise os valores antes de enviar.`, ...resposta.avisos]);
}

async function aprovar() {
  const resposta = await acaoSimples(`/solicitacoes-proposta-dados/${solicitacao.id}/aprovar`, 'Não foi possível aprovar.');
  if (!resposta) return;
  aplicarSolicitacao(resposta);
  mostrarAvisos(['Solicitação aprovada.']);
}

function abrirModalRecusa() {
  document.getElementById('sol-recusa-motivo').value = '';
  document.getElementById('sol-recusa-erro').classList.remove('visible');
  document.getElementById('sol-modal-recusa').hidden = false;
  document.getElementById('sol-recusa-motivo').focus();
}

async function recusar(evento) {
  evento.preventDefault();
  const motivo = document.getElementById('sol-recusa-motivo').value.trim();
  const caixaErro = document.getElementById('sol-recusa-erro');
  if (!motivo) {
    caixaErro.textContent = 'Informe o motivo da recusa.';
    caixaErro.classList.add('visible');
    return;
  }
  try {
    const resposta = await Shell.chamarApi(`/solicitacoes-proposta-dados/${solicitacao.id}/recusar`, {
      method: 'POST',
      body: { motivo },
    });
    if (!resposta) return;
    document.getElementById('sol-modal-recusa').hidden = true;
    aplicarSolicitacao(resposta);
    mostrarAvisos(['Solicitação recusada.']);
  } catch (erro) {
    caixaErro.textContent = mensagemErro(erro, 'Não foi possível recusar.');
    caixaErro.classList.add('visible');
  }
}

// ---------- inicio ----------

async function iniciar() {
  const carregando = document.getElementById('sol-carregando');
  try {
    config = await Shell.chamarApi('/solicitacoes-proposta-dados/config');
  } catch (erro) {
    carregando.className = 'empty-state';
    carregando.textContent = erro.status === 403 ? 'Esta área é restrita à gerência.' : mensagemErro(erro, 'Não foi possível carregar.');
    return;
  }
  if (!config) return;

  document.getElementById('sf-origem').innerHTML = opcoes(config.origens);
  document.getElementById('sf-tipo-servico').innerHTML = opcoes(config.tipos_servico, '— Escolha —');
  document.getElementById('sf-tipo-contrato').innerHTML = opcoes(config.tipos_contrato, '— Escolha —');
  document.getElementById('sf-turno').innerHTML = opcoes(config.turnos, '— Escolha —');

  const id = new URLSearchParams(window.location.search).get('id');
  if (id) {
    try {
      const dados = await Shell.chamarApi(`/solicitacoes-proposta-dados/${encodeURIComponent(id)}`);
      if (!dados) return;
      aplicarSolicitacao(dados);
    } catch (erro) {
      carregando.className = 'empty-state';
      carregando.textContent = mensagemErro(erro, 'Não foi possível carregar a solicitação.');
      return;
    }
  } else {
    preencherFormulario({ origem: 'manual', dias_semana: [] });
    atualizarPainel();
  }

  document.getElementById('sf-dias').addEventListener('click', (evento) => {
    const botao = evento.target.closest('[data-dia]');
    if (!botao) return;
    const dia = botao.dataset.dia;
    if (diasSelecionados.has(dia)) diasSelecionados.delete(dia);
    else diasSelecionados.add(dia);
    renderizarDias();
  });
  document.querySelectorAll('.prop-atalho[data-atalho]').forEach((botao) =>
    botao.addEventListener('click', () => {
      diasSelecionados = new Set(botao.dataset.atalho ? botao.dataset.atalho.split(',') : []);
      renderizarDias();
    }));

  document.getElementById('sol-form').addEventListener('submit', salvar);
  document.getElementById('sol-btn-gerar').addEventListener('click', gerarProposta);
  document.getElementById('sol-btn-aprovar').addEventListener('click', aprovar);
  document.getElementById('sol-btn-recusar').addEventListener('click', abrirModalRecusa);
  document.getElementById('sol-recusa-form').addEventListener('submit', recusar);
  document.querySelectorAll('[data-fechar]').forEach((botao) =>
    botao.addEventListener('click', () => { document.getElementById(botao.dataset.fechar).hidden = true; }));

  carregando.hidden = true;
  document.getElementById('sol-form').hidden = false;
}

iniciar();
