const parametrosUrl = new URLSearchParams(window.location.search);
const clienteId = parametrosUrl.get('id');

const auth = Shell.montar('clientes', 'Cliente');

function escaparHtml(texto) {
  const div = document.createElement('div');
  div.textContent = texto;
  return div.innerHTML;
}

function hojeIso() {
  const agora = new Date();
  agora.setMinutes(agora.getMinutes() - agora.getTimezoneOffset());
  return agora.toISOString().slice(0, 10);
}

function formatarDataBR(isoString) {
  const [ano, mes, dia] = isoString.split('-');
  return `${dia}/${mes}/${ano}`;
}

let TIPOS = [];
let STATUS = [];
let PRIORIDADES = [];

function labelTipo(chave) {
  const encontrado = TIPOS.find((t) => t.chave === chave);
  return encontrado ? encontrado.label : chave;
}

function labelPrioridade(chave) {
  const encontrado = PRIORIDADES.find((p) => p.chave === chave);
  return encontrado ? encontrado.label : chave;
}

function labelStatus(chave) {
  const encontrado = STATUS.find((s) => s.chave === chave);
  return encontrado ? encontrado.label : chave;
}

function formatarDataCurta(isoString) {
  const data = new Date(isoString);
  return data.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
}

function formatarDataCompleta(isoString) {
  const data = new Date(isoString);
  return data.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

function renderizarResumo(chamados) {
  const agora = new Date();
  const esteMes = chamados.filter((c) => {
    const data = new Date(c.criado_em);
    return data.getMonth() === agora.getMonth() && data.getFullYear() === agora.getFullYear();
  });
  const emAberto = chamados.filter((c) => c.status !== 'finalizado');

  document.getElementById('kpi-resumo').innerHTML = `
    <div class="kpi-card"><div class="label">atendimentos este mês</div><div class="value">${esteMes.length}</div></div>
    <div class="kpi-card"><div class="label">total no histórico</div><div class="value">${chamados.length}</div></div>
    <div class="kpi-card"><div class="label">em aberto agora</div><div class="value">${emAberto.length}</div></div>
  `;
}

function renderizarTimeline(chamados) {
  const container = document.getElementById('timeline');

  if (chamados.length === 0) {
    container.innerHTML = '<div class="empty-state">Nenhum atendimento registrado para este cliente ainda.</div>';
    return;
  }

  container.innerHTML = chamados
    .map(
      (c) => `
      <div class="timeline-item">
        <div class="data-col">${formatarDataCurta(c.criado_em)}</div>
        <div class="conteudo">
          <div class="linha-topo">
            <span class="tipo-label">${labelTipo(c.tipo)}</span>
            <span class="priority-badge ${c.prioridade}">${labelPrioridade(c.prioridade)}</span>
            <span class="status-badge ${c.status}">${labelStatus(c.status)}</span>
          </div>
          <div class="descricao">${c.descricao}</div>
          <div class="meta">Atendido por ${c.responsavel_nome || 'não atribuído'} · aberto por ${c.aberto_por}</div>
        </div>
      </div>
    `
    )
    .join('');
}

const DIAS_PADRAO = ['segunda', 'terca', 'quarta', 'quinta', 'sexta', 'sabado'];
const DIAS_LABEL = {
  segunda: 'Segunda', terca: 'Terça', quarta: 'Quarta', quinta: 'Quinta',
  sexta: 'Sexta', sabado: 'Sábado', domingo: 'Domingo',
};
const TURNOS_LABEL = { manha: 'Manhã', tarde: 'Tarde', noite: 'Noite' };

// Troca agendada: o vinculo antigo vale ate a vespera de data_fim; o novo comeca em data_inicio
function avisoAgendaHorario(registro) {
  const [, mes, dia] = (registro.situacao === 'agendado' ? registro.data_inicio : registro.data_fim || '').split('-');
  if (registro.situacao === 'agendado') return `<span class="agenda">a partir de ${dia}/${mes}</span>`;
  if (registro.situacao === 'saindo') return `<span class="agenda">sai em ${dia}/${mes}</span>`;
  return '';
}

function celulaHorarioHtml(registros, campoNome, dia, turno) {
  const lista = (registros || []).slice().sort((a, b) => a.hora_inicio.localeCompare(b.hora_inicio));
  const itensHtml = lista
    .map(
      (registro) => `
      <div class="horario-celula${registro.situacao === 'agendado' ? ' agendado' : ''}" data-horario-id="${registro.id}">
        <span class="nome">${registro[campoNome]}</span>
        <span class="hora">${registro.hora_inicio}-${registro.hora_fim}</span>
        ${avisoAgendaHorario(registro)}
      </div>
    `
    )
    .join('');

  const dicaAdicionar = lista.length === 0
    ? '<span class="horario-celula-vazia">+</span>'
    : '<span class="horario-add-mais">+ adicionar outro</span>';

  return `<td data-dia="${dia}" data-turno="${turno}">${itensHtml}${dicaAdicionar}</td>`;
}

function montarGradeSemanal(horarios, campoNome) {
  const diasComDados = new Set(horarios.map((h) => h.dia_semana));
  const dias = [...DIAS_PADRAO];
  if (diasComDados.has('domingo')) dias.push('domingo');

  const porDiaTurno = {};
  horarios.forEach((h) => {
    const chave = `${h.dia_semana}_${h.turno}`;
    if (!porDiaTurno[chave]) porDiaTurno[chave] = [];
    porDiaTurno[chave].push(h);
  });

  const headerCols = dias.map((d) => `<th>${DIAS_LABEL[d]}</th>`).join('');
  const linhaManha = dias.map((d) => celulaHorarioHtml(porDiaTurno[`${d}_manha`], campoNome, d, 'manha')).join('');
  const linhaTarde = dias.map((d) => celulaHorarioHtml(porDiaTurno[`${d}_tarde`], campoNome, d, 'tarde')).join('');
  const linhaNoite = dias.map((d) => celulaHorarioHtml(porDiaTurno[`${d}_noite`], campoNome, d, 'noite')).join('');

  return `
    <table class="horario-grid">
      <thead><tr><th></th>${headerCols}</tr></thead>
      <tbody>
        <tr><td>Manhã</td>${linhaManha}</tr>
        <tr><td>Tarde</td>${linhaTarde}</tr>
        <tr><td>Noite</td>${linhaNoite}</tr>
      </tbody>
    </table>
  `;
}

let horariosAtuais = [];
let colaboradoresAgrupadosCache = null;
let colaboradoresListaPlanaCache = [];
let celulaEmEdicao = null;

async function carregarColaboradoresAgrupados() {
  if (colaboradoresAgrupadosCache) return colaboradoresAgrupadosCache;
  const [empresas, colaboradores] = await Promise.all([
    Shell.chamarApi('/empresas'),
    Shell.chamarApi('/colaboradores-dados?incluir_posto_vago=true'),
  ]);
  colaboradoresAgrupadosCache = empresas.map((e) => ({
    empresa: e.nome,
    colaboradores: colaboradores.filter((c) => c.empresa_id === e.id),
  }));
  return colaboradoresAgrupadosCache;
}

function montarModalHorario() {
  const html = `
    <div class="modal-overlay" id="horario-modal-overlay" hidden>
      <div class="modal">
        <div class="modal-header">
          <h3 id="horario-modal-titulo">Horário</h3>
          <button class="modal-close" id="horario-modal-fechar" aria-label="Fechar">&times;</button>
        </div>
        <form id="horario-form">
          <div class="field">
            <label for="horario-colaborador-busca">Colaborador</label>
            <div class="busca-select">
              <input type="text" id="horario-colaborador-busca" placeholder="Digite pra buscar o colaborador..." autocomplete="off" required>
              <input type="hidden" id="horario-colaborador-id">
              <div class="busca-select-resultados" id="horario-colaborador-resultados" hidden></div>
            </div>
          </div>
          <div class="field">
            <label for="horario-hora-inicio">Início</label>
            <input type="time" id="horario-hora-inicio" required>
          </div>
          <div class="field">
            <label for="horario-hora-fim">Fim</label>
            <input type="time" id="horario-hora-fim" required>
          </div>
          <div class="field" id="horario-data-mudanca-campo" style="display: none;">
            <label for="horario-data-mudanca">Data da troca / saída</label>
            <input type="date" id="horario-data-mudanca">
            <div class="meta" style="margin-top: 4px;">Ao trocar o colaborador ou remover o horário, o vínculo anterior é encerrado nesta data e fica guardado no histórico. Pode ser uma data futura: até lá o mapa continua mostrando o colaborador atual.</div>
          </div>
          <div class="error-message" id="horario-modal-erro"></div>
          <div style="display: flex; gap: 10px;">
            <button type="submit" class="btn-primary" id="horario-modal-enviar" style="flex: 1;">Salvar</button>
            <button type="button" class="btn-ghost" id="horario-modal-remover" hidden>Remover</button>
          </div>
        </form>
      </div>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);

  document.getElementById('horario-modal-fechar').addEventListener('click', fecharModalHorario);
  document.getElementById('horario-modal-overlay').addEventListener('click', (evento) => {
    if (evento.target.id === 'horario-modal-overlay') fecharModalHorario();
  });
  document.getElementById('horario-form').addEventListener('submit', salvarHorario);
  document.getElementById('horario-modal-remover').addEventListener('click', removerHorarioAtual);

  const inputBuscaColab = document.getElementById('horario-colaborador-busca');
  inputBuscaColab.addEventListener('input', () => {
    document.getElementById('horario-colaborador-id').value = '';
    renderizarResultadosBuscaColaborador(inputBuscaColab.value);
  });
  inputBuscaColab.addEventListener('focus', () => renderizarResultadosBuscaColaborador(inputBuscaColab.value));
  document.getElementById('horario-colaborador-resultados').addEventListener('click', (evento) => {
    const item = evento.target.closest('.busca-select-item');
    if (!item) return;
    document.getElementById('horario-colaborador-id').value = item.dataset.id;
    inputBuscaColab.value = item.dataset.nome;
    document.getElementById('horario-colaborador-resultados').hidden = true;
  });
  document.addEventListener('click', (evento) => {
    if (!evento.target.closest('.busca-select')) {
      const resultados = document.getElementById('horario-colaborador-resultados');
      if (resultados) resultados.hidden = true;
    }
  });
}

function renderizarResultadosBuscaColaborador(termo) {
  const resultadosBox = document.getElementById('horario-colaborador-resultados');
  const termoNormalizado = termo.trim().toLowerCase();
  const filtrados = termoNormalizado
    ? colaboradoresListaPlanaCache.filter((c) => c.nome.toLowerCase().includes(termoNormalizado))
    : colaboradoresListaPlanaCache;

  if (filtrados.length === 0) {
    resultadosBox.innerHTML = '<div class="busca-select-vazio">Nenhum colaborador encontrado.</div>';
  } else {
    resultadosBox.innerHTML = filtrados
      .slice(0, 50)
      .map(
        (c) => `
        <div class="busca-select-item" data-id="${c.id}" data-nome="${c.nome}">
          <span class="busca-select-grupo">${c.empresa}</span>
          ${c.nome}
        </div>
      `
      )
      .join('');
  }
  resultadosBox.hidden = false;
}

async function abrirModalHorario(dia, turno, horarioId) {
  celulaEmEdicao = { dia, turno, horarioId: horarioId ? Number(horarioId) : null };

  const erroBox = document.getElementById('horario-modal-erro');
  erroBox.classList.remove('visible');
  document.getElementById('horario-modal-titulo').textContent = `${DIAS_LABEL[dia]} · ${TURNOS_LABEL[turno]}`;

  const grupos = await carregarColaboradoresAgrupados();
  colaboradoresListaPlanaCache = grupos.flatMap((g) => g.colaboradores.map((c) => ({ id: c.id, nome: c.nome, empresa: g.empresa })));

  const inputBusca = document.getElementById('horario-colaborador-busca');
  const inputId = document.getElementById('horario-colaborador-id');
  inputBusca.value = '';
  inputId.value = '';
  document.getElementById('horario-colaborador-resultados').hidden = true;

  const botaoRemover = document.getElementById('horario-modal-remover');

  if (celulaEmEdicao.horarioId) {
    const registro = horariosAtuais.find((h) => h.id === celulaEmEdicao.horarioId);
    inputId.value = registro.colaborador_id;
    inputBusca.value = registro.colaborador_nome;
    document.getElementById('horario-hora-inicio').value = registro.hora_inicio;
    document.getElementById('horario-hora-fim').value = registro.hora_fim;
    botaoRemover.hidden = false;
    document.getElementById('horario-data-mudanca-campo').style.display = '';
    const inicioVinculo = registro.data_inicio || '';
    document.getElementById('horario-data-mudanca').value = inicioVinculo > hojeIso() ? inicioVinculo : hojeIso();
    document.getElementById('horario-data-mudanca').min = inicioVinculo;
  } else {
    document.getElementById('horario-data-mudanca-campo').style.display = 'none';
    document.getElementById('horario-hora-inicio').value = '';
    document.getElementById('horario-hora-fim').value = '';
    botaoRemover.hidden = true;
  }

  document.getElementById('horario-modal-overlay').hidden = false;
}

function fecharModalHorario() {
  document.getElementById('horario-modal-overlay').hidden = true;
}

async function salvarHorario(evento) {
  evento.preventDefault();
  const erroBox = document.getElementById('horario-modal-erro');
  erroBox.classList.remove('visible');

  const colaboradorIdValor = document.getElementById('horario-colaborador-id').value;
  if (!colaboradorIdValor) {
    erroBox.textContent = 'Escolha um colaborador na lista de busca.';
    erroBox.classList.add('visible');
    return;
  }

  const corpo = {
    colaborador_id: Number(colaboradorIdValor),
    hora_inicio: document.getElementById('horario-hora-inicio').value,
    hora_fim: document.getElementById('horario-hora-fim').value,
  };

  try {
    if (celulaEmEdicao.horarioId) {
      const dataMudanca = document.getElementById('horario-data-mudanca').value;
      if (dataMudanca) corpo.data_mudanca = dataMudanca;
      await Shell.chamarApi(`/horarios-servico/${celulaEmEdicao.horarioId}`, { method: 'PATCH', body: corpo });
    } else {
      await Shell.chamarApi('/horarios-servico', {
        method: 'POST',
        body: {
          cliente_id: Number(clienteId),
          dia_semana: celulaEmEdicao.dia,
          turno: celulaEmEdicao.turno,
          ...corpo,
        },
      });
    }
    fecharModalHorario();
    carregarMapaServicos();
    carregarHistoricoEquipe();
  } catch (erro) {
    erroBox.textContent = erro.detalhe || 'Não foi possível salvar agora.';
    erroBox.classList.add('visible');
  }
}

async function removerHorarioAtual() {
  if (!celulaEmEdicao.horarioId) return;
  if (!confirm('Remover esse horário da agenda? O vínculo fica guardado no histórico.')) return;

  const dataSaida = document.getElementById('horario-data-mudanca').value;
  const parametro = dataSaida ? `?data_fim=${dataSaida}` : '';
  try {
    await Shell.chamarApi(`/horarios-servico/${celulaEmEdicao.horarioId}${parametro}`, { method: 'DELETE' });
    fecharModalHorario();
    carregarMapaServicos();
    carregarHistoricoEquipe();
  } catch (erro) {
    alert(erro.detalhe || 'Não foi possível remover agora.');
  }
}

async function carregarMapaServicos() {
  const container = document.getElementById('mapa-servicos');
  try {
    const horarios = await Shell.chamarApi(`/clientes-dados/${clienteId}/horarios`);
    if (horarios === null) return;
    horariosAtuais = horarios;
    container.innerHTML = montarGradeSemanal(horarios, 'colaborador_nome');
  } catch (erro) {
    container.innerHTML = '<div class="empty-state">Não foi possível carregar o mapa de serviços agora.</div>';
  }
}

let clienteAtual = null;
let empresasCache = [];
let supervisoresCache = [];

function montarModalEditarCliente() {
  const html = `
    <div class="modal-overlay" id="editar-cliente-modal-overlay" hidden>
      <div class="modal">
        <div class="modal-header">
          <h3>Editar cliente</h3>
          <button class="modal-close" id="editar-cliente-modal-fechar" aria-label="Fechar">&times;</button>
        </div>
        <form id="editar-cliente-form">
          <div class="field">
            <label for="editar-cliente-empresa">Empresa</label>
            <select id="editar-cliente-empresa" required></select>
          </div>
          <div class="field">
            <label for="editar-cliente-nome">Nome</label>
            <input type="text" id="editar-cliente-nome" required>
          </div>
          <div class="field">
            <label for="editar-cliente-status">Status do cliente</label>
            <select id="editar-cliente-status">
              <option value="true">Ativo</option>
              <option value="false">Inativo</option>
            </select>
          </div>
          <div class="field">
            <label for="editar-cliente-cnpj">CNPJ</label>
            <input type="text" id="editar-cliente-cnpj">
          </div>
          <div class="field">
            <label for="editar-cliente-municipio">Município</label>
            <input type="text" id="editar-cliente-municipio">
          </div>
          <div class="field">
            <label for="editar-cliente-endereco">Endereço</label>
            <input type="text" id="editar-cliente-endereco">
          </div>
          <div class="field">
            <label for="editar-cliente-bairro">Bairro</label>
            <input type="text" id="editar-cliente-bairro">
          </div>
          <div class="field">
            <label for="editar-cliente-cidade">Cidade</label>
            <input type="text" id="editar-cliente-cidade">
          </div>
          <div class="field">
            <label for="editar-cliente-uf">UF</label>
            <input type="text" id="editar-cliente-uf" maxlength="2" placeholder="SC">
          </div>
          <div class="field">
            <label for="editar-cliente-cep">CEP</label>
            <input type="text" id="editar-cliente-cep" placeholder="00000-000">
          </div>
          <div class="field">
            <label for="editar-cliente-responsavel-nome">Responsável no local</label>
            <input type="text" id="editar-cliente-responsavel-nome">
          </div>
          <div class="field">
            <label for="editar-cliente-responsavel-telefone">Telefone do responsável</label>
            <input type="text" id="editar-cliente-responsavel-telefone">
          </div>
          <div class="field">
            <label for="editar-cliente-supervisor">Supervisor responsável</label>
            <select id="editar-cliente-supervisor"><option value="">Sem supervisor definido</option></select>
          </div>
          <div class="field">
            <label for="editar-cliente-senha-acesso">Senha de acesso ao local</label>
            <input type="text" id="editar-cliente-senha-acesso" placeholder="Deixe em branco se não houver">
          </div>
          <div class="field">
            <label for="editar-cliente-observacoes">Observações (particularidades)</label>
            <textarea id="editar-cliente-observacoes" rows="3" placeholder="Ex: Chave fica dentro da zeladoria"></textarea>
          </div>
          <div class="field">
            <label for="editar-cliente-chave-acesso">Chave / tag / cartão de acesso</label>
            <input type="text" id="editar-cliente-chave-acesso" placeholder="Ex: TAG, com o porteiro, etc.">
          </div>
          <div class="error-message" id="editar-cliente-modal-erro"></div>
          <button type="submit" class="btn-primary" id="editar-cliente-modal-enviar">Salvar alterações</button>
        </form>
      </div>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);

  document.getElementById('editar-cliente-modal-fechar').addEventListener('click', () => {
    document.getElementById('editar-cliente-modal-overlay').hidden = true;
  });
  document.getElementById('editar-cliente-modal-overlay').addEventListener('click', (evento) => {
    if (evento.target.id === 'editar-cliente-modal-overlay') {
      document.getElementById('editar-cliente-modal-overlay').hidden = true;
    }
  });
  document.getElementById('editar-cliente-form').addEventListener('submit', salvarEdicaoCliente);
}

async function abrirModalEditarCliente() {
  document.getElementById('editar-cliente-modal-erro').classList.remove('visible');
  document.getElementById('editar-cliente-empresa').innerHTML = empresasCache
    .map((e) => `<option value="${e.id}" ${e.id === clienteAtual.empresa_id ? 'selected' : ''}>${e.nome}</option>`)
    .join('');
  document.getElementById('editar-cliente-nome').value = clienteAtual.nome;
  document.getElementById('editar-cliente-status').value = clienteAtual.ativo ? 'true' : 'false';
  document.getElementById('editar-cliente-cnpj').value = clienteAtual.cnpj || '';
  document.getElementById('editar-cliente-municipio').value = clienteAtual.municipio || '';
  document.getElementById('editar-cliente-endereco').value = clienteAtual.endereco || '';
  document.getElementById('editar-cliente-bairro').value = clienteAtual.bairro || '';
  document.getElementById('editar-cliente-cidade').value = clienteAtual.cidade || '';
  document.getElementById('editar-cliente-uf').value = clienteAtual.uf || '';
  document.getElementById('editar-cliente-cep').value = clienteAtual.cep || '';
  document.getElementById('editar-cliente-responsavel-nome').value = clienteAtual.responsavel_nome || '';
  document.getElementById('editar-cliente-responsavel-telefone').value = clienteAtual.responsavel_telefone || '';
  document.getElementById('editar-cliente-senha-acesso').value = clienteAtual.senha_acesso || '';
  document.getElementById('editar-cliente-observacoes').value = clienteAtual.observacoes || '';
  document.getElementById('editar-cliente-chave-acesso').value = clienteAtual.chave_acesso || '';
  document.getElementById('editar-cliente-supervisor').innerHTML =
    '<option value="">Sem supervisor definido</option>' +
    supervisoresCache.map((s) => `<option value="${s.id}" ${s.id === clienteAtual.supervisor_id ? 'selected' : ''}>${s.nome}</option>`).join('');
  document.getElementById('editar-cliente-modal-overlay').hidden = false;
}

async function salvarEdicaoCliente(evento) {
  evento.preventDefault();
  const erroBox = document.getElementById('editar-cliente-modal-erro');
  const botao = document.getElementById('editar-cliente-modal-enviar');
  erroBox.classList.remove('visible');

  const corpo = {
    empresa_id: Number(document.getElementById('editar-cliente-empresa').value),
    nome: document.getElementById('editar-cliente-nome').value,
    ativo: document.getElementById('editar-cliente-status').value === 'true',
    cnpj: document.getElementById('editar-cliente-cnpj').value || null,
    municipio: document.getElementById('editar-cliente-municipio').value || null,
    endereco: document.getElementById('editar-cliente-endereco').value || null,
    bairro: document.getElementById('editar-cliente-bairro').value || null,
    cidade: document.getElementById('editar-cliente-cidade').value || null,
    uf: document.getElementById('editar-cliente-uf').value || null,
    cep: document.getElementById('editar-cliente-cep').value || null,
    responsavel_nome: document.getElementById('editar-cliente-responsavel-nome').value || null,
    responsavel_telefone: document.getElementById('editar-cliente-responsavel-telefone').value || null,
    senha_acesso: document.getElementById('editar-cliente-senha-acesso').value || null,
    observacoes: document.getElementById('editar-cliente-observacoes').value || null,
    chave_acesso: document.getElementById('editar-cliente-chave-acesso').value || null,
    supervisor_id: document.getElementById('editar-cliente-supervisor').value ? Number(document.getElementById('editar-cliente-supervisor').value) : null,
  };

  botao.disabled = true;
  botao.textContent = 'Salvando...';

  try {
    clienteAtual = await Shell.chamarApi(`/clientes-dados/${clienteId}`, { method: 'PATCH', body: corpo });
    document.getElementById('editar-cliente-modal-overlay').hidden = true;
    renderizarHeaderCliente();
  } catch (erro) {
    erroBox.textContent = erro.detalhe || 'Não foi possível salvar agora.';
    erroBox.classList.add('visible');
  } finally {
    botao.disabled = false;
    botao.textContent = 'Salvar alterações';
  }
}

function escaparAtributo(texto) {
  return String(texto).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
}

function renderizarCampoAcesso(valor, idBase) {
  if (!valor) return '<span class="acesso-vazio">Não informado</span>';
  const upper = valor.toUpperCase();
  if (upper === 'SIM') return '<span class="acesso-vazio">Possui (sem detalhe registrado)</span>';
  if (upper === 'NÃO' || upper === 'NAO') return '<span class="acesso-vazio">Não possui</span>';
  return `
    <span class="valor-oculto" id="${idBase}" data-valor="${escaparAtributo(valor)}" data-oculto="true">••••••••</span>
    <button type="button" class="btn-olho" data-target="${idBase}" aria-label="Mostrar">👁</button>
  `;
}

const ICONE_COPIAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
const ICONE_CHECK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>';
const ICONE_ROTA = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="10" r="3"/><path d="M12 21c-4-4.5-7-8.2-7-11a7 7 0 0 1 14 0c0 2.8-3 6.5-7 11Z"/></svg>';
const ICONE_WHATSAPP = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12.04 2c-5.52 0-10 4.48-10 10 0 1.77.46 3.45 1.27 4.9L2 22l5.25-1.38a9.94 9.94 0 0 0 4.79 1.22h.01c5.52 0 10-4.48 10-10s-4.48-9.84-10.01-9.84zm0 18.1a8.3 8.3 0 0 1-4.24-1.16l-.3-.18-3.12.82.83-3.04-.2-.31a8.26 8.26 0 0 1-1.28-4.43c0-4.58 3.73-8.3 8.32-8.3 4.58 0 8.3 3.72 8.3 8.3 0 4.58-3.72 8.3-8.31 8.3zm4.55-6.22c-.25-.12-1.47-.72-1.7-.81-.23-.08-.39-.12-.56.13-.17.25-.64.81-.79.97-.14.17-.29.19-.54.06-.25-.12-1.04-.38-1.99-1.22-.73-.66-1.23-1.46-1.37-1.71-.14-.25-.02-.38.11-.51.11-.11.25-.29.37-.43.12-.15.16-.25.24-.42.08-.17.04-.31-.02-.43-.06-.12-.56-1.36-.77-1.86-.2-.49-.41-.42-.56-.43-.14-.01-.31-.01-.48-.01-.17 0-.43.06-.66.31-.23.25-.86.85-.86 2.06 0 1.22.89 2.4 1.01 2.56.12.17 1.75 2.68 4.25 3.75.59.26 1.06.41 1.42.52.6.19 1.14.16 1.57.1.48-.07 1.47-.6 1.68-1.19.21-.58.21-1.08.14-1.19-.06-.1-.23-.16-.48-.28z"/></svg>';

function copiarTexto(texto, botao) {
  navigator.clipboard.writeText(texto).then(() => {
    const original = botao.innerHTML;
    botao.innerHTML = ICONE_CHECK;
    botao.style.color = 'var(--success)';
    setTimeout(() => {
      botao.innerHTML = original;
      botao.style.color = '';
    }, 1500);
  });
}

function renderizarHeaderCliente() {
  const c = clienteAtual;
  document.getElementById('topbar-title').textContent = c.nome;

  const enderecoCompleto = [c.endereco, c.bairro, c.cidade, c.uf, c.cep].filter(Boolean).join(', ');

  const itens = [];
  if (enderecoCompleto) {
    itens.push({
      label: 'Endereço',
      largo: true,
      valor: `${enderecoCompleto} <a class="btn-icone-acao" href="https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(enderecoCompleto)}" target="_blank" rel="noopener" title="Traçar rota no Google Maps">${ICONE_ROTA}</a>`,
    });
  }
  if (c.responsavel_nome) itens.push({ label: 'Responsável no local', valor: c.responsavel_nome });
  if (c.responsavel_telefone) {
    itens.push({
      label: 'Telefone do responsável',
      valor: `${c.responsavel_telefone} <button class="btn-icone-acao btn-copiar-contato" data-valor="${c.responsavel_telefone}" title="Copiar telefone">${ICONE_COPIAR}</button> <a class="btn-icone-acao" href="${Shell.linkWhatsApp(c.responsavel_telefone)}" target="_blank" rel="noopener" title="Abrir no WhatsApp" style="color: #25D366;">${ICONE_WHATSAPP}</a>`,
    });
  }
  itens.push({ label: 'Supervisor', valor: c.supervisor_nome || 'Não definido' });

  const gridHtml = itens
    .map((item) => `<div class="info-item${item.largo ? ' info-item-largo' : ''}"><span class="info-label">${item.label}</span><span class="info-value">${item.valor}</span></div>`)
    .join('');

  const linhaAcesso = `
    <div class="acesso-info">
      <span class="acesso-item"><strong>Senha:</strong> ${renderizarCampoAcesso(c.senha_acesso, 'valor-senha-acesso')}</span>
      <span class="acesso-item"><strong>Chave/Tag:</strong> ${renderizarCampoAcesso(c.chave_acesso, 'valor-chave-acesso')}</span>
    </div>
  `;

  const linhaObservacoes = c.observacoes
    ? `<div class="acesso-info" style="margin-top: 8px;"><span class="acesso-item"><strong>Observações:</strong> ${escaparHtml(c.observacoes)}</span></div>`
    : '';

  document.getElementById('cliente-header').innerHTML = `
    <span class="empresa-tag">${c.empresa_nome}${c.ativo ? '' : ' · INATIVO'}</span>
    <h2>${c.nome}</h2>
    <span class="cnpj">${c.cnpj || 'CNPJ não informado'}</span>
    <div class="info-grid">${gridHtml}</div>
    ${linhaAcesso}
    ${linhaObservacoes}
  `;
  const btnToggle = document.getElementById('btn-toggle-cliente');
  btnToggle.textContent = c.ativo ? 'Remover cliente' : 'Reativar cliente';

  document.querySelectorAll('.btn-copiar-contato').forEach((botao) => {
    botao.addEventListener('click', () => copiarTexto(botao.dataset.valor, botao));
  });
}

async function alternarStatusCliente() {
  const acao = clienteAtual.ativo ? 'remover (desativar)' : 'reativar';
  if (!confirm(`Tem certeza que quer ${acao} este cliente?`)) return;

  try {
    clienteAtual = await Shell.chamarApi(`/clientes-dados/${clienteId}`, {
      method: 'PATCH',
      body: { ativo: !clienteAtual.ativo },
    });
    renderizarHeaderCliente();
  } catch (erro) {
    alert('Não foi possível concluir a ação agora.');
  }
}

const LIMITE_TEXTO_VISITA_CURTO = 60;

function celulaTextoLongoHtml(id, texto) {
  if (!texto) return '—';
  if (texto.length <= LIMITE_TEXTO_VISITA_CURTO) return escaparHtml(texto);
  const resumo = texto.slice(0, LIMITE_TEXTO_VISITA_CURTO).trim() + '…';
  return `
    <span class="descricao-texto" data-completo="${escaparHtml(texto)}" data-resumo="${escaparHtml(resumo)}" data-expandido="false">${escaparHtml(resumo)}</span>
    <button type="button" class="btn-ver-mais-descricao" data-id="${id}">Ver mais</button>
  `;
}

async function carregarHistoricoVisitas() {
  const container = document.getElementById('historico-visitas');
  try {
    const visitas = await Shell.chamarApi(`/visitas-supervisao?cliente_id=${clienteId}`);
    if (visitas === null) return;

    if (visitas.length === 0) {
      container.innerHTML = '<div class="empty-state">Nenhuma visita registrada pra este cliente ainda.</div>';
      return;
    }

    const linhas = visitas
      .map(
        (v) => `
        <tr>
          <td>${formatarDataBR(v.data_visita)}</td>
          <td>${escaparHtml(v.supervisor_nome)}</td>
          <td>${escaparHtml(v.pessoa_com_quem_falou || '—')}</td>
          <td class="chamado-descricao">${celulaTextoLongoHtml(`visita-obs-${v.id}`, v.observacoes)}</td>
          <td class="chamado-descricao">${celulaTextoLongoHtml(`visita-acoes-${v.id}`, v.acoes)}</td>
        </tr>
      `
      )
      .join('');

    container.innerHTML = `
      <div class="table-scroll-wrapper"><table class="table-list">
        <thead><tr><th>Data</th><th>Supervisor</th><th>Falou com</th><th>Observações</th><th>Ações</th></tr></thead>
        <tbody>${linhas}</tbody>
      </table></div>
    `;

    container.querySelectorAll('.btn-ver-mais-descricao').forEach((botao) => {
      botao.addEventListener('click', (evento) => {
        evento.stopPropagation();
        const spanTexto = botao.previousElementSibling;
        const expandido = spanTexto.dataset.expandido === 'true';
        if (expandido) {
          spanTexto.textContent = spanTexto.dataset.resumo;
          spanTexto.dataset.expandido = 'false';
          botao.textContent = 'Ver mais';
        } else {
          spanTexto.textContent = spanTexto.dataset.completo;
          spanTexto.dataset.expandido = 'true';
          botao.textContent = 'Ver menos';
        }
      });
    });
  } catch (erro) {
    container.innerHTML = '<div class="empty-state">Não foi possível carregar as visitas agora.</div>';
  }
}

async function iniciar() {
  if (!clienteId) {
    document.getElementById('cliente-header').innerHTML = '<div class="empty-state">Cliente não especificado.</div>';
    return;
  }

  try {
    const [cliente, tiposEStatus] = await Promise.all([
      Shell.chamarApi(`/clientes-dados/${clienteId}`),
      Shell.chamarApi('/chamados-tipos'),
    ]);
    if (cliente === null || tiposEStatus === null) return;

    TIPOS = tiposEStatus.tipos;
    STATUS = tiposEStatus.status;
    PRIORIDADES = tiposEStatus.prioridades;

    empresasCache = await Shell.chamarApi('/empresas');
    supervisoresCache = await Shell.chamarApi('/supervisores');

    document.getElementById('topbar-title').textContent = cliente.nome;
    clienteAtual = cliente;
    renderizarHeaderCliente();

    montarModalEditarCliente();
    document.getElementById('btn-editar-cliente').addEventListener('click', abrirModalEditarCliente);
    document.getElementById('btn-toggle-cliente').addEventListener('click', alternarStatusCliente);

    document.getElementById('cliente-header').addEventListener('click', (evento) => {
      const botao = evento.target.closest('.btn-olho');
      if (!botao) return;
      const alvo = document.getElementById(botao.dataset.target);
      const oculto = alvo.dataset.oculto !== 'false';
      alvo.textContent = oculto ? alvo.dataset.valor : '••••••••';
      alvo.dataset.oculto = oculto ? 'false' : 'true';
      botao.textContent = oculto ? '🙈' : '👁';
    });

    montarModalHorario();
    document.getElementById('mapa-servicos').addEventListener('click', (evento) => {
      const itemExistente = evento.target.closest('.horario-celula[data-horario-id]');
      const td = evento.target.closest('td[data-dia]');
      if (!td) return;

      if (itemExistente) {
        abrirModalHorario(td.dataset.dia, td.dataset.turno, itemExistente.dataset.horarioId);
      } else {
        abrirModalHorario(td.dataset.dia, td.dataset.turno, null);
      }
    });

    const chamados = await Shell.chamarApi(`/chamados-dados?cliente_id=${clienteId}`);
    if (chamados === null) return;

    renderizarResumo(chamados);
    renderizarTimeline(chamados);
    carregarMapaServicos();
    carregarHistoricoEquipe();
    montarFiltroHist('hist-equipe', carregarHistoricoEquipe);
    ligarExpandirHist(document.getElementById('historico-equipe'));
    carregarHistoricoVisitas();

    montarModalCronograma();
    document.getElementById('btn-editar-cronograma').addEventListener('click', abrirModalCronograma);
    montarModalOrientacaoCronograma();
    document.getElementById('btn-exportar-cronograma').addEventListener('click', () => {
      document.getElementById('orientacao-modal-overlay').hidden = false;
    });
    document.getElementById('btn-excluir-cronograma').addEventListener('click', excluirCronograma);
    document.getElementById('cronograma-container').addEventListener('click', (evento) => {
      if (evento.target.closest('.btn-remover-arquivo-cronograma')) removerArquivoCronograma();
      const linkArquivo = evento.target.closest('.btn-abrir-arquivo-cronograma');
      if (linkArquivo) {
        evento.preventDefault();
        abrirArquivoCronograma();
      }
    });
    carregarCronograma();
  } catch (erro) {
    document.getElementById('cliente-header').innerHTML =
      '<div class="empty-state">Não foi possível carregar os dados agora.</div>';
  }
}

const DIAS_CRONOGRAMA = [
  { chave: 'segunda', label: 'Seg' },
  { chave: 'terca', label: 'Ter' },
  { chave: 'quarta', label: 'Qua' },
  { chave: 'quinta', label: 'Qui' },
  { chave: 'sexta', label: 'Sex' },
  { chave: 'sabado', label: 'Sáb' },
  { chave: 'domingo', label: 'Dom' },
];

let cronogramaAtual = null;

async function carregarCronograma() {
  const container = document.getElementById('cronograma-container');
  try {
    cronogramaAtual = await Shell.chamarApi(`/clientes-dados/${clienteId}/cronograma`);
    renderizarCronograma();
  } catch (erro) {
    container.innerHTML = '<div class="empty-state">Não foi possível carregar o cronograma agora.</div>';
  }
}

function renderizarCronograma() {
  const container = document.getElementById('cronograma-container');
  const temAtividades = (cronogramaAtual?.grupos || []).some((g) => (g.atividades || []).length > 0);
  document.getElementById('btn-exportar-cronograma').hidden = !temAtividades;
  document.getElementById('btn-excluir-cronograma').hidden = !cronogramaAtual;

  const cartaoUpload = `
    <div style="margin-top: 10px;">
      <label class="btn-ghost" style="display: inline-block; cursor: pointer; padding: 8px 14px; font-size: 12.5px;">
        📎 Anexar arquivo (PDF ou Excel)
        <input type="file" id="cronograma-upload-input" accept=".pdf,.xls,.xlsx" hidden>
      </label>
    </div>
  `;

  let corpoHtml;

  if (!cronogramaAtual) {
    corpoHtml = `<div class="empty-state">Nenhum cronograma cadastrado ainda.</div>`;
  } else if (cronogramaAtual.tem_arquivo) {
    corpoHtml = `
      <div class="cronograma-arquivo-card">
        📄 <a href="#" class="btn-abrir-arquivo-cronograma" style="flex: 1;">${escaparHtml(cronogramaAtual.arquivo_nome_original)}</a>
        <button class="btn-ghost btn-remover-arquivo-cronograma" style="color: var(--danger);">Remover arquivo</button>
      </div>
      <div class="meta" style="margin-top: 8px;">Atualizado por ${cronogramaAtual.atualizado_por} em ${formatarDataCompleta(cronogramaAtual.atualizado_em)}</div>
    `;
  } else if (!cronogramaAtual.grupos || cronogramaAtual.grupos.length === 0) {
    corpoHtml = `<div class="empty-state">Nenhuma atividade cadastrada ainda. Clique em "Editar cronograma digitado" pra começar.</div>`;
  } else {
    const grupos = cronogramaAtual.grupos;
    const infoTopoHtml = `
      <div class="meta" style="margin-bottom: 14px;">
        ${cronogramaAtual.responsavel ? `<strong>Responsável:</strong> ${escaparHtml(cronogramaAtual.responsavel)} · ` : ''}
        ${cronogramaAtual.funcionario ? `<strong>Funcionário:</strong> ${escaparHtml(cronogramaAtual.funcionario)} · ` : ''}
        ${cronogramaAtual.carga_horaria ? `<strong>Carga horária:</strong> ${escaparHtml(cronogramaAtual.carga_horaria)}` : ''}
      </div>
    `;

    const gruposHtml = grupos
      .map((grupo) => {
        const linhasHtml = grupo.atividades
          .map((atividade) => {
            const celulasDias = DIAS_CRONOGRAMA.map((d) => {
              const marcado = atividade.dias.includes(d.chave);
              return `<td class="${marcado ? 'marcado' : ''}">${marcado ? 'X' : ''}</td>`;
            }).join('');
            return `<tr><td>${escaparHtml(atividade.descricao)}</td>${celulasDias}</tr>`;
          })
          .join('');

        return `
          <div class="cronograma-grupo">
            <div class="cronograma-grupo-titulo">▶ ${escaparHtml(grupo.nome)}</div>
            <table class="cronograma-tabela">
              <thead><tr><th></th>${DIAS_CRONOGRAMA.map((d) => `<th>${d.label}</th>`).join('')}</tr></thead>
              <tbody>${linhasHtml}</tbody>
            </table>
          </div>
        `;
      })
      .join('');

    corpoHtml = `
      ${infoTopoHtml}
      ${gruposHtml}
      ${cronogramaAtual.observacoes ? `<div class="meta" style="margin-top: 10px; color: var(--danger);">${escaparHtml(cronogramaAtual.observacoes)}</div>` : ''}
      <div class="meta" style="margin-top: 10px;">Atualizado por ${cronogramaAtual.atualizado_por} em ${formatarDataCompleta(cronogramaAtual.atualizado_em)}</div>
    `;
  }

  container.innerHTML = corpoHtml + cartaoUpload;

  document.getElementById('cronograma-upload-input').addEventListener('change', (evento) => {
    const arquivo = evento.target.files[0];
    if (arquivo) enviarArquivoCronograma(arquivo);
  });
}

function montarModalOrientacaoCronograma() {
  const html = `
    <div class="modal-overlay" id="orientacao-modal-overlay" hidden>
      <div class="modal" style="max-width: 420px;">
        <div class="modal-header">
          <h3>Exportar cronograma em PDF</h3>
          <button class="modal-close" id="orientacao-modal-fechar" aria-label="Fechar">&times;</button>
        </div>
        <p class="meta" style="margin: 0 0 14px;">Escolha como a folha A4 vai ser impressa:</p>
        <div class="orientacao-opcoes">
          <button type="button" class="orientacao-opcao" data-orientacao="paisagem">
            <span class="orientacao-folha orientacao-folha-paisagem"></span>
            <strong>Paisagem</strong>
            <span class="meta">Folha deitada. Melhor para muitas atividades.</span>
          </button>
          <button type="button" class="orientacao-opcao" data-orientacao="retrato">
            <span class="orientacao-folha orientacao-folha-retrato"></span>
            <strong>Retrato</strong>
            <span class="meta">Folha em pé. Melhor para listas curtas ou para afixar na parede.</span>
          </button>
        </div>
      </div>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);
  const overlay = document.getElementById('orientacao-modal-overlay');
  document.getElementById('orientacao-modal-fechar').addEventListener('click', () => { overlay.hidden = true; });
  overlay.addEventListener('click', (evento) => {
    if (evento.target === overlay) {
      overlay.hidden = true;
      return;
    }
    const opcao = evento.target.closest('.orientacao-opcao');
    if (opcao) {
      overlay.hidden = true;
      exportarCronogramaPdf(opcao.dataset.orientacao);
    }
  });
}

async function exportarCronogramaPdf(orientacao) {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return;

  const botao = document.getElementById('btn-exportar-cronograma');
  const textoOriginal = botao.textContent;
  botao.disabled = true;
  botao.textContent = 'Gerando PDF...';
  try {
    const resposta = await fetch(`/clientes-dados/${clienteId}/cronograma/pdf?orientacao=${orientacao}`, {
      headers: { Authorization: `Bearer ${autenticacao.access_token}` },
    });
    if (resposta.status === 401) {
      Shell.sair();
      return;
    }
    if (!resposta.ok) {
      const erro = await resposta.json().catch(() => ({}));
      throw new Error(erro.detail || 'Não foi possível gerar o PDF agora.');
    }

    const nomeArquivo =
      (resposta.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'cronograma.pdf';
    const blob = await resposta.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = nomeArquivo;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (erro) {
    alert(erro.message || 'Não foi possível gerar o PDF agora.');
  } finally {
    botao.disabled = false;
    botao.textContent = textoOriginal;
  }
}

async function excluirCronograma() {
  const aviso = cronogramaAtual?.tem_arquivo
    ? 'Excluir o cronograma deste cliente? As atividades digitadas e o arquivo anexado serão apagados. Essa ação não pode ser desfeita.'
    : 'Excluir o cronograma deste cliente? Todas as atividades digitadas serão apagadas. Essa ação não pode ser desfeita.';
  if (!confirm(aviso)) return;
  try {
    await Shell.chamarApi(`/clientes-dados/${clienteId}/cronograma`, { method: 'DELETE' });
    cronogramaAtual = null;
    renderizarCronograma();
  } catch (erro) {
    alert(erro.detalhe || 'Não foi possível excluir o cronograma agora.');
  }
}

async function abrirArquivoCronograma() {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return;

  try {
    const resposta = await fetch(`/clientes-dados/${clienteId}/cronograma/arquivo`, {
      headers: { Authorization: `Bearer ${autenticacao.access_token}` },
    });
    if (resposta.status === 401) {
      Shell.sair();
      return;
    }
    if (!resposta.ok) throw new Error('Falha ao baixar arquivo');

    const blob = await resposta.blob();
    const url = URL.createObjectURL(blob);
    window.open(url, '_blank');
  } catch (erro) {
    alert('Não foi possível abrir o arquivo agora.');
  }
}

async function enviarArquivoCronograma(arquivo) {
  const formData = new FormData();
  formData.append('arquivo', arquivo);
  try {
    const autenticacao = Shell.autenticacao();
    const resposta = await fetch(`/clientes-dados/${clienteId}/cronograma/arquivo`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${autenticacao.access_token}` },
      body: formData,
    });
    if (!resposta.ok) {
      const erro = await resposta.json().catch(() => ({}));
      throw new Error(erro.detail || 'Falha ao enviar arquivo');
    }
    cronogramaAtual = await resposta.json();
    renderizarCronograma();
  } catch (erro) {
    alert(erro.message || 'Não foi possível enviar o arquivo agora.');
  }
}

async function removerArquivoCronograma() {
  if (!confirm('Tem certeza que quer remover esse arquivo?')) return;
  try {
    await Shell.chamarApi(`/clientes-dados/${clienteId}/cronograma/arquivo`, { method: 'DELETE' });
    await carregarCronograma();
  } catch (erro) {
    alert('Não foi possível remover o arquivo agora.');
  }
}

function montarModalCronograma() {
  const html = `
    <div class="modal-overlay" id="cronograma-modal-overlay" hidden>
      <div class="modal" style="max-width: 700px;">
        <div class="modal-header">
          <h3>Editar cronograma digitado</h3>
          <button class="modal-close" id="cronograma-modal-fechar" aria-label="Fechar">&times;</button>
        </div>
        <form id="cronograma-form">
          <div class="field">
            <label for="cronograma-responsavel">Responsável</label>
            <select id="cronograma-responsavel">
              <option value="">Selecione...</option>
            </select>
          </div>
          <div class="field">
            <label for="cronograma-colaborador">Colaborador</label>
            <div class="busca-select">
              <input type="text" id="cronograma-colaborador" placeholder="Digite pra buscar o colaborador..." autocomplete="off">
              <div class="busca-select-resultados" id="cronograma-colaborador-resultados" hidden></div>
            </div>
          </div>
          <div class="field">
            <label for="cronograma-carga-horaria">Carga horária</label>
            <input type="text" id="cronograma-carga-horaria" placeholder="Ex: 02 X SEMANA - 02 HORAS">
          </div>
          <div class="field">
            <label for="cronograma-observacoes">Observações</label>
            <textarea id="cronograma-observacoes" rows="2" placeholder="Ex: Toda limpeza inclui retirada de paranhos do teto..."></textarea>
          </div>

          <div id="cronograma-grupos-editor"></div>
          <button type="button" class="btn-ghost" id="btn-add-grupo" style="margin-bottom: 16px;">+ Adicionar grupo (ex: Diariamente, Quinzenal...)</button>

          <div class="error-message" id="cronograma-modal-erro"></div>
          <button type="submit" class="btn-primary" id="cronograma-modal-enviar">Salvar cronograma</button>
        </form>
      </div>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);

  document.getElementById('cronograma-modal-fechar').addEventListener('click', () => {
    document.getElementById('cronograma-modal-overlay').hidden = true;
  });
  document.getElementById('cronograma-modal-overlay').addEventListener('click', (evento) => {
    if (evento.target.id === 'cronograma-modal-overlay') document.getElementById('cronograma-modal-overlay').hidden = true;
  });
  document.getElementById('btn-add-grupo').addEventListener('click', () => adicionarGrupoEditor());
  document.getElementById('cronograma-form').addEventListener('submit', salvarCronograma);

  const inputColaboradorCronograma = document.getElementById('cronograma-colaborador');
  const resultadosColaboradorCronograma = document.getElementById('cronograma-colaborador-resultados');
  function renderizarBuscaColaboradorCronograma(termo) {
    const termoNormalizado = termo.trim().toLowerCase();
    const filtrados = termoNormalizado
      ? colaboradoresListaPlanaCache.filter((c) => c.nome.toLowerCase().includes(termoNormalizado))
      : colaboradoresListaPlanaCache;
    resultadosColaboradorCronograma.innerHTML =
      filtrados.length === 0
        ? '<div class="busca-select-vazio">Nenhum colaborador encontrado.</div>'
        : filtrados.slice(0, 50).map((c) => `<div class="busca-select-item" data-nome="${c.nome}">${c.nome}</div>`).join('');
    resultadosColaboradorCronograma.hidden = false;
  }
  inputColaboradorCronograma.addEventListener('focus', () => renderizarBuscaColaboradorCronograma(inputColaboradorCronograma.value));
  inputColaboradorCronograma.addEventListener('input', () => renderizarBuscaColaboradorCronograma(inputColaboradorCronograma.value));
  resultadosColaboradorCronograma.addEventListener('click', (evento) => {
    const item = evento.target.closest('.busca-select-item');
    if (!item) return;
    inputColaboradorCronograma.value = item.dataset.nome;
    resultadosColaboradorCronograma.hidden = true;
  });
  document.addEventListener('click', (evento) => {
    if (!inputColaboradorCronograma.closest('.busca-select').contains(evento.target)) {
      resultadosColaboradorCronograma.hidden = true;
    }
  });
}

function criarLinhaAtividadeHtml(descricao, diasMarcados) {
  const checkboxesHtml = DIAS_CRONOGRAMA.map(
    (d) => `<label><input type="checkbox" value="${d.chave}" ${diasMarcados.includes(d.chave) ? 'checked' : ''}> ${d.label}</label>`
  ).join('');
  return `
    <div class="cronograma-editor-atividade">
      <input type="text" class="atividade-descricao" placeholder="Descrição da atividade" value="${descricao.replace(/"/g, '&quot;')}">
      <div class="cronograma-editor-dias">${checkboxesHtml}</div>
      <button type="button" class="btn-ghost btn-remover-atividade" style="padding: 3px 8px; font-size: 11px; color: var(--danger);">✕</button>
    </div>
  `;
}

function adicionarGrupoEditor(nome = '', atividades = []) {
  const editorContainer = document.getElementById('cronograma-grupos-editor');
  const grupoId = `grupo-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const atividadesHtml = atividades.map((a) => criarLinhaAtividadeHtml(a.descricao, a.dias)).join('');

  const html = `
    <div class="cronograma-editor-grupo" data-grupo-id="${grupoId}">
      <div style="display: flex; gap: 8px; align-items: center; margin-bottom: 10px;">
        <input type="text" class="grupo-nome" placeholder="Nome do grupo (ex: Diariamente)" value="${nome.replace(/"/g, '&quot;')}" style="flex: 1;">
        <button type="button" class="btn-ghost btn-remover-grupo" style="color: var(--danger); padding: 5px 10px; font-size: 12px;">Remover grupo</button>
      </div>
      <div class="grupo-atividades">${atividadesHtml}</div>
      <button type="button" class="btn-ghost btn-add-atividade" style="padding: 5px 10px; font-size: 12px;">+ Adicionar atividade</button>
    </div>
  `;
  editorContainer.insertAdjacentHTML('beforeend', html);

  const grupoEl = editorContainer.querySelector(`[data-grupo-id="${grupoId}"]`);
  grupoEl.querySelector('.btn-remover-grupo').addEventListener('click', () => grupoEl.remove());
  grupoEl.querySelector('.btn-add-atividade').addEventListener('click', () => {
    grupoEl.querySelector('.grupo-atividades').insertAdjacentHTML('beforeend', criarLinhaAtividadeHtml('', []));
    ligarBotoesRemoverAtividade(grupoEl);
  });
  ligarBotoesRemoverAtividade(grupoEl);
}

function ligarBotoesRemoverAtividade(grupoEl) {
  grupoEl.querySelectorAll('.btn-remover-atividade').forEach((botao) => {
    botao.onclick = () => botao.closest('.cronograma-editor-atividade').remove();
  });
}

async function abrirModalCronograma() {
  document.getElementById('cronograma-modal-erro').classList.remove('visible');

  document.getElementById('cronograma-responsavel').innerHTML =
    '<option value="">Selecione...</option>' +
    supervisoresCache.map((s) => `<option value="${s.nome}">${s.nome}</option>`).join('');
  document.getElementById('cronograma-responsavel').value = cronogramaAtual?.responsavel || '';

  if (colaboradoresListaPlanaCache.length === 0) {
    const grupos = await carregarColaboradoresAgrupados();
    colaboradoresListaPlanaCache = grupos.flatMap((g) => g.colaboradores.map((c) => ({ id: c.id, nome: c.nome, empresa: g.empresa })));
  }
  document.getElementById('cronograma-colaborador').value = cronogramaAtual?.funcionario || '';

  document.getElementById('cronograma-carga-horaria').value = cronogramaAtual?.carga_horaria || '';
  document.getElementById('cronograma-observacoes').value = cronogramaAtual?.observacoes || '';

  const editorContainer = document.getElementById('cronograma-grupos-editor');
  editorContainer.innerHTML = '';
  const grupos = cronogramaAtual?.grupos || [];
  if (grupos.length === 0) {
    adicionarGrupoEditor();
  } else {
    grupos.forEach((g) => adicionarGrupoEditor(g.nome, g.atividades));
  }

  document.getElementById('cronograma-modal-overlay').hidden = false;
}

async function salvarCronograma(evento) {
  evento.preventDefault();
  const erroBox = document.getElementById('cronograma-modal-erro');
  const botao = document.getElementById('cronograma-modal-enviar');
  erroBox.classList.remove('visible');

  const grupos = [];
  document.querySelectorAll('#cronograma-grupos-editor .cronograma-editor-grupo').forEach((grupoEl) => {
    const nome = grupoEl.querySelector('.grupo-nome').value.trim();
    if (!nome) return;
    const atividades = [];
    grupoEl.querySelectorAll('.cronograma-editor-atividade').forEach((atividadeEl) => {
      const descricao = atividadeEl.querySelector('.atividade-descricao').value.trim();
      if (!descricao) return;
      const dias = Array.from(atividadeEl.querySelectorAll('input[type="checkbox"]:checked')).map((c) => c.value);
      atividades.push({ descricao, dias });
    });
    grupos.push({ nome, atividades });
  });

  const corpo = {
    responsavel: document.getElementById('cronograma-responsavel').value || null,
    funcionario: document.getElementById('cronograma-colaborador').value || null,
    carga_horaria: document.getElementById('cronograma-carga-horaria').value || null,
    observacoes: document.getElementById('cronograma-observacoes').value || null,
    grupos,
  };

  botao.disabled = true;
  botao.textContent = 'Salvando...';
  try {
    cronogramaAtual = await Shell.chamarApi(`/clientes-dados/${clienteId}/cronograma`, { method: 'PUT', body: corpo });
    document.getElementById('cronograma-modal-overlay').hidden = true;
    renderizarCronograma();
  } catch (erro) {
    erroBox.textContent = 'Não foi possível salvar agora.';
    erroBox.classList.add('visible');
  } finally {
    botao.disabled = false;
    botao.textContent = 'Salvar cronograma';
  }
}

// ---------------------------------------------------------------------------
// Historico do mapa de servico (quem ja trabalhou neste cliente)
// ---------------------------------------------------------------------------

const DIAS_LABEL_HIST = {
  segunda: 'Segunda', terca: 'Terça', quarta: 'Quarta', quinta: 'Quinta',
  sexta: 'Sexta', sabado: 'Sábado', domingo: 'Domingo',
};
const TURNOS_LABEL_HIST = { manha: 'Manhã', tarde: 'Tarde', noite: 'Noite' };

function escaparHist(texto) {
  const div = document.createElement('div');
  div.textContent = texto == null ? '' : String(texto);
  return div.innerHTML;
}

function dataBRHist(iso) {
  if (!iso) return '—';
  const [ano, mes, dia] = iso.split('-');
  return `${dia}/${mes}/${ano}`;
}

function situacaoHistHtml(grupo) {
  if (grupo.situacao === 'agendado') return `<span class="evento-tipo-badge">Começa em ${dataBRHist(grupo.data_inicio)}</span>`;
  if (grupo.situacao === 'saindo') return `<span class="evento-tipo-badge cobertura">Atual</span><span class="meta" style="margin-left: 6px;">sai em ${dataBRHist(grupo.data_fim)}</span>`;
  if (grupo.ativo) return '<span class="evento-tipo-badge cobertura">Atual</span>';
  const ultimo = grupo.vinculos.find((v) => v.data_fim === grupo.data_fim);
  const motivo = ultimo && ultimo.motivo_saida ? ` · ${escaparHist(ultimo.motivo_saida)}` : '';
  return `<span class="evento-tipo-badge">Saiu</span><span class="meta" style="margin-left: 6px;">${motivo.replace(/^ · /, '')}</span>`;
}

function vinculosHistHtml(vinculos) {
  return vinculos
    .map((v) => {
      const fim = v.data_fim ? dataBRHist(v.data_fim) : 'atual';
      const motivo = v.motivo_saida ? ` · ${escaparHist(v.motivo_saida)}` : '';
      return `<div class="meta" style="padding: 3px 0;">
        <strong>${DIAS_LABEL_HIST[v.dia_semana] || v.dia_semana} · ${TURNOS_LABEL_HIST[v.turno] || v.turno}</strong>
        ${v.hora_inicio}-${v.hora_fim} — ${dataBRHist(v.data_inicio)} a ${fim} (${escaparHist(v.duracao_texto)})${motivo}
      </div>`;
    })
    .join('');
}

function montarFiltroHist(prefixo, aoMudar) {
  const inicio = document.getElementById(`${prefixo}-inicio`);
  const fim = document.getElementById(`${prefixo}-fim`);
  inicio.addEventListener('change', aoMudar);
  fim.addEventListener('change', aoMudar);
  document.getElementById(`${prefixo}-limpar`).addEventListener('click', () => {
    inicio.value = '';
    fim.value = '';
    aoMudar();
  });
}

function parametrosFiltroHist(prefixo) {
  const params = new URLSearchParams();
  const inicio = document.getElementById(`${prefixo}-inicio`).value;
  const fim = document.getElementById(`${prefixo}-fim`).value;
  if (inicio) params.set('inicio', inicio);
  if (fim) params.set('fim', fim);
  return params.toString();
}

function ligarExpandirHist(container) {
  container.addEventListener('click', (evento) => {
    const botao = evento.target.closest('.btn-hist-vinculos');
    if (!botao) return;
    const linha = document.getElementById(botao.dataset.alvo);
    linha.hidden = !linha.hidden;
    botao.textContent = linha.hidden ? 'Ver horários' : 'Ocultar';
  });
}

async function carregarHistoricoEquipe() {
  const container = document.getElementById('historico-equipe');
  const kpis = document.getElementById('kpi-historico-equipe');
  container.innerHTML = '<div class="loading-state">Carregando...</div>';
  try {
    const params = parametrosFiltroHist('hist-equipe');
    const dados = await Shell.chamarApi(`/clientes-dados/${clienteId}/historico-colaboradores${params ? `?${params}` : ''}`);
    if (dados === null) return;
    const r = dados.resumo;
    const filtrou = Boolean(params);
    kpis.innerHTML = `
      <div class="kpi-card"><div class="label">passaram pelo cliente${filtrou ? ' no período' : ''}</div><div class="value">${r.total_colaboradores}</div></div>
      <div class="kpi-card"><div class="label">atendendo hoje</div><div class="value">${r.atuais}</div></div>
      <div class="kpi-card"><div class="label">saíram / foram trocados${filtrou ? ' no período' : ''}</div><div class="value">${r.saidas}</div></div>
      <div class="kpi-card"><div class="label">entraram${filtrou ? ' no período' : ''}</div><div class="value">${r.entradas}</div></div>
    `;

    if (dados.colaboradores.length === 0) {
      container.innerHTML = '<div class="empty-state">Nenhum colaborador no histórico deste cliente para esse período.</div>';
      return;
    }

    const linhas = dados.colaboradores
      .map((g, i) => {
        const registro = g.colaborador_registro ? ` <span class="meta">· reg. ${escaparHist(g.colaborador_registro)}</span>` : '';
        const cargo = g.colaborador_cargo ? `<div class="meta">${escaparHist(g.colaborador_cargo)}</div>` : '';
        return `
        <tr>
          <td><a href="/colaborador-detalhe?id=${g.colaborador_id}">${escaparHist(g.colaborador_nome)}</a>${registro}${cargo}</td>
          <td>${dataBRHist(g.data_inicio)}</td>
          <td>${g.data_fim ? dataBRHist(g.data_fim) : '—'}</td>
          <td>${escaparHist(g.duracao_texto)}</td>
          <td>${situacaoHistHtml(g)}</td>
          <td><button type="button" class="btn-ghost btn-hist-vinculos" data-alvo="hist-equipe-${i}" style="padding: 4px 10px; font-size: 12px;">Ver horários</button></td>
        </tr>
        <tr id="hist-equipe-${i}" hidden><td colspan="6">${vinculosHistHtml(g.vinculos)}</td></tr>
      `;
      })
      .join('');

    container.innerHTML = `
      <div class="table-scroll-wrapper"><table class="table-list">
        <thead><tr><th>Colaborador</th><th>Entrou</th><th>Saiu</th><th>Tempo no cliente</th><th>Situação</th><th></th></tr></thead>
        <tbody>${linhas}</tbody>
      </table></div>
    `;
  } catch (erro) {
    container.innerHTML = `<div class="empty-state">${escaparHist(erro.detalhe || 'Não foi possível carregar o histórico agora.')}</div>`;
  }
}

iniciar();
