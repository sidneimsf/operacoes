const auth = Shell.montar('simulador-agente', 'Simulador do agente');

let config = null;
let conversa = null; // conversa aberta (dados do servidor)
let ocupado = false; // enviando mensagem ou rodando cenario

const DIAS_LABEL = { seg: 'Seg', ter: 'Ter', qua: 'Qua', qui: 'Qui', sex: 'Sex', sab: 'Sáb', dom: 'Dom' };
const SERVICOS_LABEL = {
  limpeza: 'Limpeza / conservação', portaria: 'Portaria', zeladoria: 'Zeladoria', recepcao: 'Recepção',
  jardinagem: 'Jardinagem', manutencao: 'Manutenção predial', outros: 'Outro',
};

const TURNOS_LABEL = { manha: 'Manhã', tarde: 'Tarde', noite: 'Noite', integral: 'Integral', personalizado: 'Personalizado' };
const ESTADO_LABEL = {
  '(confirmada)': 'Cliente confirmou', '(etapa)': 'Etapa final', '(pessoa_fisica)': 'Pessoa física',
  '(pediu_atendente)': 'Pediu atendente', '(cancelada)': 'Cancelou', horario_fim: 'Horário (fim)',
};

// campos mostrados no painel "O que o agente anotou"
const CAMPOS = [
  ['cliente_nome', 'Nome'],
  ['cliente_empresa', 'Empresa / condomínio'],
  ['cliente_telefone', 'Telefone'],
  ['tipo_servico', 'Serviço', (v) => SERVICOS_LABEL[v] || v],
  ['cidade', 'Cidade'],
  ['endereco_local', 'Endereço'],
  ['tipo_contrato', 'Contrato', (v) => (v === 'continuo' ? 'Contínuo (mensal)' : 'Pontual')],
  ['dias_semana', 'Dias', (v) => (v.length ? v.map((d) => DIAS_LABEL[d] || d).join(', ') : null)],
  ['horario_inicio', 'Horário', (v, d) => `${v} às ${d.horario_fim || '?'}`],
  ['turno', 'Turno', (v) => TURNOS_LABEL[v] || v],
  ['quantidade_pessoas', 'Profissionais'],
  ['descricao_atividades', 'Atividades'],
  ['data_inicio_desejada', 'Início', (v) => v.split('-').reverse().join('/')],
  ['cliente_email', 'E-mail'],
  ['cliente_cnpj', 'CNPJ'],
];

// ---------- utilidades ----------

function escaparHtml(texto) {
  return String(texto ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// *negrito* do WhatsApp (depois de escapar)
function formatarMensagem(texto) {
  return escaparHtml(texto).replace(/\*([^*\n]+)\*/g, '<strong>$1</strong>');
}

function formatarHora(iso) {
  if (!iso) return '';
  return new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
}

function formatarDataHora(iso) {
  if (!iso) return '';
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

function mensagemErro(erro, padrao) {
  const detalhe = erro && erro.detalhe;
  if (Array.isArray(detalhe)) {
    return detalhe.map((d) => String(d.msg || '').replace(/^Value error, /, '')).join(' · ') || padrao;
  }
  return detalhe || padrao;
}

function mostrarErro(texto) {
  const caixa = document.getElementById('sim-erro');
  caixa.textContent = texto || '';
  caixa.classList.toggle('visible', Boolean(texto));
}

function esperar(ms) {
  return new Promise((resolver) => setTimeout(resolver, ms));
}

function formatarValor(valor) {
  if (valor === null || valor === undefined || valor === '') return '—';
  if (Array.isArray(valor)) return valor.join(', ') || '—';
  if (typeof valor === 'boolean') return valor ? 'sim' : 'não';
  return String(valor);
}

// ---------- conversa aberta ----------

function definirOcupado(valor) {
  ocupado = valor;
  const podeEscrever = Boolean(conversa) && !valor;
  document.getElementById('sim-texto').disabled = !podeEscrever;
  document.getElementById('sim-btn-enviar').disabled = !podeEscrever;
  document.getElementById('sim-btn-nova').disabled = valor;
  document.getElementById('sim-btn-cenario').disabled = valor;
}

function renderizarConversa() {
  const titulo = document.getElementById('sim-chat-titulo');
  const sub = document.getElementById('sim-chat-sub');
  const caixa = document.getElementById('sim-mensagens');
  if (!conversa) {
    titulo.textContent = 'Nenhuma conversa aberta';
    sub.textContent = 'Clique em "+ Nova conversa" ou abra uma da lista.';
    caixa.innerHTML = '';
    renderizarDados();
    return;
  }
  titulo.textContent = `Conversa nº ${conversa.id} · ${conversa.telefone || ''}`;
  const situacao = [conversa.etapa_label ? `Etapa: ${conversa.etapa_label}` : null];
  if (conversa.cenario_nome) situacao.push(`Cenário: ${conversa.cenario_nome}`);
  sub.textContent = situacao.filter(Boolean).join(' · ');

  if (!conversa.mensagens.length) {
    caixa.innerHTML = '<div class="sim-vazio sim-vazio-chat">Mande a primeira mensagem como cliente (ex.: "Oi, quero um orçamento").</div>';
  } else {
    caixa.innerHTML = conversa.mensagens
      .map((m) => `
        <div class="sim-balao sim-balao-${m.autor === 'cliente' ? 'cliente' : 'agente'}">
          <div class="sim-balao-texto">${formatarMensagem(m.texto)}</div>
          <div class="sim-balao-hora">${formatarHora(m.em)}</div>
        </div>`)
      .join('');
  }
  caixa.scrollTop = caixa.scrollHeight;
  renderizarDados();
}

function renderizarDados() {
  const caixa = document.getElementById('sim-dados');
  const solicitacao = document.getElementById('sim-solicitacao');
  const secaoVerificacao = document.getElementById('sim-secao-verificacao');
  if (!conversa) {
    caixa.innerHTML = '<div class="sim-vazio">—</div>';
    solicitacao.innerHTML = '';
    secaoVerificacao.hidden = true;
    return;
  }
  const dados = conversa.dados || {};
  caixa.innerHTML = CAMPOS.map(([campo, rotulo, formatar]) => {
    const valor = dados[campo];
    const vazio = valor === null || valor === undefined || valor === '' || (Array.isArray(valor) && !valor.length);
    const texto = vazio ? '—' : (formatar ? formatar(valor, dados) : valor);
    return `<div class="sim-dado${vazio ? ' sim-dado-vazio' : ''}"><span>${escaparHtml(rotulo)}</span><strong>${escaparHtml(texto ?? '—')}</strong></div>`;
  }).join('');

  const marcas = [];
  if (conversa.confirmada) marcas.push('<span class="sim-marca sim-marca-ok">Cliente confirmou</span>');
  if (conversa.pediu_atendente) marcas.push('<span class="sim-marca sim-marca-alerta">Pediu atendente</span>');
  if (conversa.cancelada) marcas.push('<span class="sim-marca sim-marca-erro">Cancelou</span>');
  const notas = conversa.observacoes ? `<div class="sim-notas">${escaparHtml(conversa.observacoes)}</div>` : '';
  const link = conversa.solicitacao_id
    ? `<a class="btn-ghost" href="/solicitacao-proposta?id=${conversa.solicitacao_id}" target="_blank" rel="noopener">Abrir solicitação nº ${conversa.solicitacao_id} (${escaparHtml(conversa.solicitacao_status_label || '')}) ↗</a>`
    : '<div class="sim-vazio">A solicitação é criada assim que o cliente informar algum dado.</div>';
  solicitacao.innerHTML = `${marcas.length ? `<div class="sim-marcas">${marcas.join('')}</div>` : ''}${notas}${link}`;

  if (conversa.verificacao) {
    secaoVerificacao.hidden = false;
    const total = conversa.verificacao.length;
    const certos = conversa.verificacao.filter((v) => v.ok).length;
    document.getElementById('sim-verificacao').innerHTML = `
      <div class="sim-placar ${certos === total ? 'sim-placar-ok' : 'sim-placar-erro'}">${certos} de ${total} conferem</div>
      ${conversa.verificacao.map((v) => `
        <div class="sim-check ${v.ok ? 'sim-check-ok' : 'sim-check-erro'}">
          <span>${v.ok ? '✓' : '✗'} ${escaparHtml(rotuloCampo(v.campo))}</span>
          ${v.ok ? '' : `<small>esperado: ${escaparHtml(formatarValor(v.esperado))} · obtido: ${escaparHtml(formatarValor(v.obtido))}</small>`}
        </div>`).join('')}`;
  } else {
    secaoVerificacao.hidden = true;
  }
}

function rotuloCampo(campo) {
  const definicao = CAMPOS.find(([chave]) => chave === campo);
  return definicao ? definicao[1] : (ESTADO_LABEL[campo] || campo);
}

async function abrirConversa(id) {
  if (ocupado) return;
  mostrarErro('');
  try {
    conversa = await Shell.chamarApi(`/simulador-agente-dados/conversas/${id}`);
  } catch (erro) {
    mostrarErro(mensagemErro(erro, 'Não foi possível abrir a conversa.'));
    return;
  }
  if (!conversa) return;
  renderizarConversa();
  definirOcupado(false);
  marcarNaLista();
}

async function novaConversa(cenario) {
  mostrarErro('');
  const corpo = { telefone: document.getElementById('sim-telefone').value.trim() || null, cenario: cenario || null };
  const criada = await Shell.chamarApi('/simulador-agente-dados/conversas', { method: 'POST', body: corpo });
  if (!criada) return null;
  conversa = criada;
  renderizarConversa();
  return criada;
}

async function enviarTexto(texto) {
  const resposta = await Shell.chamarApi(`/simulador-agente-dados/conversas/${conversa.id}/mensagens`, {
    method: 'POST',
    body: { texto },
  });
  if (!resposta) return;
  conversa = resposta.conversa;
  renderizarConversa();
  if (resposta.aviso) mostrarErro(resposta.aviso);
}

// ---------- acoes ----------

async function aoEnviar(evento) {
  evento.preventDefault();
  if (!conversa || ocupado) return;
  const campo = document.getElementById('sim-texto');
  const texto = campo.value.trim();
  if (!texto) return;
  mostrarErro('');
  definirOcupado(true);
  try {
    await enviarTexto(texto);
    campo.value = '';
  } catch (erro) {
    mostrarErro(mensagemErro(erro, 'Não foi possível enviar a mensagem.'));
  } finally {
    definirOcupado(false);
    campo.focus();
    carregarLista();
  }
}

async function aoNovaConversa() {
  if (ocupado) return;
  definirOcupado(true);
  try {
    await novaConversa(null);
  } catch (erro) {
    mostrarErro(mensagemErro(erro, 'Não foi possível criar a conversa.'));
  } finally {
    definirOcupado(false);
    document.getElementById('sim-texto').focus();
    carregarLista();
  }
}

// cria uma conversa e manda as mensagens do roteiro uma a uma, como se fosse o cliente
async function aoRodarCenario() {
  if (ocupado) return;
  const chave = document.getElementById('sim-cenario').value;
  const cenario = config.cenarios.find((c) => c.chave === chave);
  if (!cenario) return;
  definirOcupado(true);
  try {
    const criada = await novaConversa(chave);
    if (!criada) return;
    for (const texto of criada.cenario_mensagens || []) {
      await enviarTexto(texto);
      await esperar(350);
    }
  } catch (erro) {
    mostrarErro(mensagemErro(erro, 'O cenário parou no meio.'));
  } finally {
    definirOcupado(false);
    carregarLista();
  }
}

async function apagarConversa(id) {
  if (ocupado) return;
  if (!window.confirm('Apagar esta conversa de teste e a solicitação de teste criada por ela?')) return;
  try {
    await Shell.chamarApi(`/simulador-agente-dados/conversas/${id}`, { method: 'DELETE' });
  } catch (erro) {
    mostrarErro(mensagemErro(erro, 'Não foi possível apagar a conversa.'));
    return;
  }
  if (conversa && conversa.id === id) {
    conversa = null;
    renderizarConversa();
    definirOcupado(false);
  }
  carregarLista();
}

// ---------- lista de conversas ----------

async function carregarLista() {
  const caixa = document.getElementById('sim-lista');
  let conversas;
  try {
    conversas = await Shell.chamarApi('/simulador-agente-dados/conversas');
  } catch (erro) {
    caixa.innerHTML = `<div class="sim-vazio">${escaparHtml(mensagemErro(erro, 'Não foi possível carregar.'))}</div>`;
    return;
  }
  if (!conversas) return;
  if (!conversas.length) {
    caixa.innerHTML = '<div class="sim-vazio">Nenhuma conversa de teste ainda.</div>';
    return;
  }
  caixa.innerHTML = conversas
    .map((c) => `
      <div class="sim-item" data-id="${c.id}">
        <button type="button" class="sim-item-abrir" data-abrir="${c.id}">
          <strong>nº ${c.id} · ${escaparHtml(c.cliente || c.telefone || 'sem nome')}</strong>
          <small>${escaparHtml(formatarDataHora(c.atualizado_em))} · ${escaparHtml(c.etapa_label || 'Início')}${c.cenario_nome ? ' · cenário' : ''}${c.usuario ? ` · ${escaparHtml(c.usuario)}` : ''}</small>
        </button>
        <button type="button" class="btn-ghost prop-btn-mini prop-btn-perigo" data-apagar="${c.id}" title="Apagar">Apagar</button>
      </div>`)
    .join('');
  marcarNaLista();
}

function marcarNaLista() {
  document.querySelectorAll('.sim-item').forEach((item) => {
    item.classList.toggle('ativo', Boolean(conversa) && Number(item.dataset.id) === conversa.id);
  });
}

// ---------- inicio ----------

async function iniciar() {
  try {
    config = await Shell.chamarApi('/simulador-agente-dados/config');
  } catch (erro) {
    const caixa = document.getElementById('sim-erro-geral');
    caixa.textContent = erro.status === 403 ? 'Esta área é restrita à gerência.' : mensagemErro(erro, 'Não foi possível carregar.');
    caixa.hidden = false;
    return;
  }
  if (!config) return;
  document.getElementById('sim-tela').hidden = false;
  document.getElementById('sim-telefone').value = config.telefone_padrao;
  document.getElementById('sim-cenario').innerHTML = config.cenarios
    .map((c) => `<option value="${escaparHtml(c.chave)}">${escaparHtml(c.nome)} (${c.total_mensagens} msg)</option>`)
    .join('');

  document.getElementById('sim-form').addEventListener('submit', aoEnviar);
  document.getElementById('sim-texto').addEventListener('keydown', (evento) => {
    if (evento.key === 'Enter' && !evento.shiftKey) {
      evento.preventDefault();
      document.getElementById('sim-form').requestSubmit();
    }
  });
  document.getElementById('sim-btn-nova').addEventListener('click', aoNovaConversa);
  document.getElementById('sim-btn-cenario').addEventListener('click', aoRodarCenario);
  document.getElementById('sim-lista').addEventListener('click', (evento) => {
    const abrir = evento.target.closest('[data-abrir]');
    if (abrir) abrirConversa(Number(abrir.dataset.abrir));
    const apagar = evento.target.closest('[data-apagar]');
    if (apagar) apagarConversa(Number(apagar.dataset.apagar));
  });

  renderizarConversa();
  carregarLista();
}

iniciar();
