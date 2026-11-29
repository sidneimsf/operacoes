const auth = Shell.montar('relatorios', 'Relatórios');

let abaAtual = 'geral';
let dadosAtuais = null;
let clientesCache = null;
let tiposCustoCache = null;

async function popularFiltroTipoCusto() {
  if (!tiposCustoCache) {
    const resposta = await Shell.chamarApi('/custos-diarios-dados-tipos');
    tiposCustoCache = resposta.tipos;
    document.getElementById('filtro-tipo-custo').innerHTML =
      '<option value="">Todos</option>' + tiposCustoCache.map((t) => `<option value="${t.chave}">${t.label}</option>`).join('');
  }
}
let colaboradoresCache = null;

function formatarDataISO(d) {
  return d.toISOString().slice(0, 10);
}

function formatarDataBR(isoString) {
  const [ano, mes, dia] = isoString.split('-');
  return `${dia}/${mes}/${ano}`;
}

function formatarMoeda(valor) {
  return (valor || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function aplicarPreset(preset) {
  const hoje = new Date();
  let inicio, fim;

  if (preset === 'hoje') {
    inicio = hoje;
    fim = hoje;
  } else if (preset === 'semana-atual') {
    const diaSemana = hoje.getDay(); // 0=domingo
    const deslocamentoSegunda = diaSemana === 0 ? 6 : diaSemana - 1;
    inicio = new Date(hoje);
    inicio.setDate(hoje.getDate() - deslocamentoSegunda);
    fim = new Date(inicio);
    fim.setDate(inicio.getDate() + 6);
  } else if (preset === 'mes-atual') {
    inicio = new Date(hoje.getFullYear(), hoje.getMonth(), 1);
    fim = hoje;
  } else if (preset === 'mes-passado') {
    inicio = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1);
    fim = new Date(hoje.getFullYear(), hoje.getMonth(), 0);
  } else if (preset === 'ultimos-3-meses') {
    inicio = new Date(hoje.getFullYear(), hoje.getMonth() - 2, 1);
    fim = hoje;
  } else if (preset === 'ano-atual') {
    inicio = new Date(hoje.getFullYear(), 0, 1);
    fim = hoje;
  }

  document.getElementById('filtro-data-inicio').value = formatarDataISO(inicio);
  document.getElementById('filtro-data-fim').value = formatarDataISO(fim);
  carregarRelatorio();
}

function montarBarras(itens, chaveLabel, chaveValor) {
  if (itens.length === 0) return '<div class="empty-state">Sem dados no período.</div>';
  const maior = Math.max(...itens.map((i) => i[chaveValor]), 1);
  return itens
    .map((item) => {
      const largura = Math.round((item[chaveValor] / maior) * 100);
      return `
      <div class="breakdown-row">
        <span class="nome-empresa">${item[chaveLabel]}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${largura}%"></div></div>
        <span class="total">${item[chaveValor]}</span>
      </div>
    `;
    })
    .join('');
}

function trocarAba(aba) {
  abaAtual = aba;
  diaSemanaFiltroPostosVagos = null;
  clienteSelecionadoEstabilidade = null;
  document.querySelectorAll('.tab-relatorio').forEach((botao) => {
    botao.classList.toggle('ativa', botao.dataset.aba === aba);
  });
  document.getElementById('campo-select-cliente').hidden = aba !== 'cliente' && aba !== 'horas-extras';
  document.getElementById('campo-select-colaborador').hidden = aba !== 'colaborador' && aba !== 'faltas' && aba !== 'horas-extras' && aba !== 'estoque';
  document.getElementById('campo-select-empresa').hidden = aba !== 'horas-extras';
  document.getElementById('campo-select-tipo-custo').hidden = aba !== 'custos';
  document.getElementById('filtros-geral').hidden = aba === 'postos-vagos';
  atualizarModoListaColaboradores();
  carregarRelatorio();
}

// Na aba "Por Colaborador", sem colaborador escolhido, mostra a listagem de
// colaboradores ativos, que tem filtros proprios (o periodo nao se aplica).
function emModoListaColaboradores() {
  return abaAtual === 'colaborador' && !document.getElementById('filtro-colaborador').value;
}

function atualizarModoListaColaboradores() {
  const modoLista = emModoListaColaboradores();
  document.getElementById('filtros-lista-colaboradores').hidden = !modoLista;
  document.getElementById('campo-periodo-presets').hidden = modoLista;
  document.getElementById('campo-periodo-datas').hidden = modoLista;
}

function escaparHtml(texto) {
  return String(texto ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

let filtrosListaPopulados = false;

async function popularFiltrosListaColaboradores() {
  if (filtrosListaPopulados) return;
  const [empresas, supervisores] = await Promise.all([Shell.chamarApi('/empresas'), Shell.chamarApi('/supervisores')]);
  document.getElementById('lista-empresa').innerHTML =
    '<option value="">Todas</option>' + (empresas || []).map((e) => `<option value="${e.id}">${escaparHtml(e.nome)}</option>`).join('');
  document.getElementById('lista-supervisor').innerHTML =
    '<option value="">Todos</option>' + (supervisores || []).map((s) => `<option value="${s.id}">${escaparHtml(s.nome)}</option>`).join('');
  document.getElementById('lista-cliente').innerHTML =
    '<option value="">Todos</option>' + (clientesCache || []).map((c) => `<option value="${c.id}">${escaparHtml(c.nome)}</option>`).join('');
  filtrosListaPopulados = true;
}

function parametrosListaColaboradores() {
  const params = new URLSearchParams();
  const campos = {
    busca: 'lista-busca',
    empresa_id: 'lista-empresa',
    cliente_id: 'lista-cliente',
    supervisor_id: 'lista-supervisor',
    cargo: 'lista-cargo',
    tempo_casa: 'lista-tempo-casa',
    admissao_inicio: 'lista-admissao-inicio',
    admissao_fim: 'lista-admissao-fim',
    ordenar: 'lista-ordenar',
  };
  Object.entries(campos).forEach(([chave, id]) => {
    const valor = document.getElementById(id).value.trim();
    if (valor) params.set(chave, valor);
  });
  return params;
}

function preencherSelectMantendoValor(id, opcoes, rotuloTodos) {
  const select = document.getElementById(id);
  const atual = select.value;
  select.innerHTML =
    `<option value="">${rotuloTodos}</option>` +
    opcoes.map((o) => `<option value="${escaparHtml(o.valor)}">${escaparHtml(o.label)}</option>`).join('');
  if (opcoes.some((o) => o.valor === atual)) select.value = atual;
}

async function carregarListaColaboradoresAtivos() {
  await popularFiltrosListaColaboradores();
  const dados = await Shell.chamarApi(`/relatorios-dados/colaboradores-ativos?${parametrosListaColaboradores().toString()}`);
  if (dados === null) return;
  dadosAtuais = dados;
  preencherSelectMantendoValor('lista-cargo', dados.cargos.map((c) => ({ valor: c, label: c })), 'Todos');
  preencherSelectMantendoValor('lista-tempo-casa', dados.faixas_tempo_casa.map((f) => ({ valor: f.chave, label: f.label })), 'Todos');
  renderizarListaColaboradoresAtivos(dados);
}

function renderizarListaColaboradoresAtivos(dados) {
  const container = document.getElementById('relatorio-conteudo');
  const linhas = dados.colaboradores
    .map(
      (c) => `
      <tr>
        <td>${escaparHtml(c.registro || '—')}</td>
        <td><a href="/colaborador-detalhe?id=${c.id}">${escaparHtml(c.nome)}</a></td>
        <td>${escaparHtml(c.empresa_nome || '—')}</td>
        <td>${escaparHtml(c.cargo || '—')}</td>
        <td>${escaparHtml(c.cliente_nome || '—')}</td>
        <td>${c.data_admissao ? formatarDataBR(c.data_admissao) : '—'}</td>
        <td>${escaparHtml(c.tempo_de_casa)}</td>
      </tr>`
    )
    .join('');

  container.innerHTML = `
    <h2 style="margin: 0 0 4px;">Colaboradores ativos</h2>
    <div class="meta" style="margin-bottom: 20px;">Somente colaboradores com status ativo (afastados e desligados não entram). Escolha um colaborador acima para ver o histórico dele.</div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">colaboradores na listagem</div><div class="value">${dados.total}</div></div>
      <div class="kpi-card"><div class="label">admitidos nos últimos 90 dias</div><div class="value">${dados.admitidos_ultimos_90_dias}</div></div>
      <div class="kpi-card"><div class="label">sem data de admissão</div><div class="value">${dados.sem_data_admissao}</div></div>
    </div>

    <div style="margin-top: 24px;">
      <div class="lembrete-subtitulo">Por empresa</div>
      ${montarBarras(dados.por_empresa.map((e) => ({ empresa: escaparHtml(e.empresa), total: e.total })), 'empresa', 'total')}
    </div>

    <div class="section-title" style="margin-top: 30px;">Listagem</div>
    ${
      dados.colaboradores.length > 0
        ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Registro</th><th>Nome</th><th>Empresa</th><th>Cargo</th><th>Cliente</th><th>Admissão</th><th>Tempo de casa</th></tr></thead><tbody>${linhas}</tbody></table></div>`
        : '<div class="empty-state">Nenhum colaborador ativo com esses filtros.</div>'
    }
  `;
}

async function baixarArquivoAutenticado(caminho, nomeArquivo) {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return;
  try {
    const resposta = await fetch(caminho, { headers: { Authorization: `Bearer ${autenticacao.access_token}` } });
    if (resposta.status === 401) {
      Shell.sair();
      return;
    }
    if (!resposta.ok) throw new Error('Falha ao gerar o arquivo');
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
    alert('Não foi possível gerar o Excel agora.');
  }
}

let empresasFiltroPopuladas = false;

async function popularFiltroEmpresa() {
  if (empresasFiltroPopuladas) return;
  const empresas = await Shell.chamarApi('/empresas');
  document.getElementById('filtro-empresa').innerHTML =
    '<option value="">Todas</option>' + (empresas || []).map((e) => `<option value="${e.id}">${escaparHtml(e.nome)}</option>`).join('');
  empresasFiltroPopuladas = true;
}

// Mesmos filtros para a tela e para o Excel de horas extras.
function parametrosHorasExtras() {
  const params = new URLSearchParams();
  const campos = {
    data_inicio: 'filtro-data-inicio',
    data_fim: 'filtro-data-fim',
    colaborador_id: 'filtro-colaborador',
    cliente_id: 'filtro-cliente',
    empresa_id: 'filtro-empresa',
  };
  Object.entries(campos).forEach(([chave, id]) => {
    const valor = document.getElementById(id).value;
    if (valor) params.set(chave, valor);
  });
  return params;
}

async function carregarListasSelect() {
  if (!clientesCache) {
    clientesCache = await Shell.chamarApi('/clientes-dados');
    document.getElementById('filtro-cliente').innerHTML =
      '<option value="">Todos</option>' +
      clientesCache.map((c) => `<option value="${c.id}">${c.nome}</option>`).join('');
  }
  if (!colaboradoresCache) {
    colaboradoresCache = await Shell.chamarApi('/colaboradores-dados');
    document.getElementById('filtro-colaborador').innerHTML =
      '<option value="">Todos</option>' +
      colaboradoresCache.map((c) => `<option value="${c.id}">${c.nome}</option>`).join('');
  }
}

function renderizarGeral(dados) {
  const container = document.getElementById('relatorio-conteudo');
  const c = dados.chamados;
  const p = dados.colaboradores;
  const v = dados.veiculos;
  const cl = dados.clientes;

  const linhasCustoVeiculo = v.custo_por_veiculo
    .map((item) => `<tr><td>${item.veiculo}</td><td>${item.total_manutencoes}</td><td>${formatarMoeda(item.custo)}</td></tr>`)
    .join('');
  const linhasTopClientes = c.top_clientes.map((item) => `<tr><td>${item.cliente}</td><td>${item.total}</td></tr>`).join('');
  const linhasTopSupervisores = c.top_supervisores
    .map((item) => `<tr><td>${item.supervisor}</td><td>${item.total}</td></tr>`)
    .join('');

  container.innerHTML = `
    <div class="meta" style="margin-bottom: 20px;">Período: ${formatarDataBR(dados.periodo.inicio)} até ${formatarDataBR(dados.periodo.fim)}</div>

    <div class="section-title">Chamados</div>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">abertos no período</div><div class="value">${c.total_abertos}</div></div>
      <div class="kpi-card"><div class="label">finalizados no período</div><div class="value">${c.total_finalizados}</div></div>
      <div class="kpi-card"><div class="label">tempo médio de resolução</div><div class="value">${c.tempo_medio_horas !== null ? c.tempo_medio_horas + 'h' : '—'}</div></div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 32px; margin-top: 20px;">
      <div><div class="lembrete-subtitulo">Por tipo</div>${montarBarras(c.por_tipo, 'tipo', 'total')}</div>
      <div><div class="lembrete-subtitulo">Por prioridade</div>${montarBarras(c.por_prioridade, 'prioridade', 'total')}</div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 32px; margin-top: 24px;">
      <div>
        <div class="lembrete-subtitulo">Clientes com mais chamados</div>
        ${c.top_clientes.length > 0 ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Cliente</th><th>Chamados</th></tr></thead><tbody>${linhasTopClientes}</tbody></table></div>` : '<div class="empty-state">Sem dados no período.</div>'}
      </div>
      <div>
        <div class="lembrete-subtitulo">Supervisores que mais finalizaram</div>
        ${c.top_supervisores.length > 0 ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Supervisor</th><th>Finalizados</th></tr></thead><tbody>${linhasTopSupervisores}</tbody></table></div>` : '<div class="empty-state">Sem dados no período.</div>'}
      </div>
    </div>

    <div class="section-title" style="margin-top: 36px;">Colaboradores</div>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total ativos</div><div class="value">${p.total_ativos}</div></div>
      <div class="kpi-card"><div class="label">admissões no período</div><div class="value">${p.admissoes_periodo}</div></div>
      <div class="kpi-card"><div class="label">faltas no período</div><div class="value">${p.faltas_periodo}</div></div>
      <div class="kpi-card"><div class="label">advertências no período</div><div class="value">${p.advertencias_periodo}</div></div>
      <div class="kpi-card"><div class="label">ASOs vencidos agora</div><div class="value">${p.asos_vencidos_atual}</div></div>
    </div>

    <div class="section-title" style="margin-top: 36px;">Frota</div>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">custo total no período</div><div class="value" style="font-size: 26px;">${formatarMoeda(v.custo_total_periodo)}</div></div>
      ${v.manutencoes_por_tipo.map((item) => `<div class="kpi-card"><div class="label">${item.tipo.toLowerCase()}s</div><div class="value">${item.total}</div></div>`).join('')}
    </div>
    <div style="margin-top: 16px;">
      ${v.custo_por_veiculo.length > 0 ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Veículo</th><th>Manutenções</th><th>Custo</th></tr></thead><tbody>${linhasCustoVeiculo}</tbody></table></div>` : '<div class="empty-state">Nenhuma manutenção registrada no período.</div>'}
    </div>

    <div class="section-title" style="margin-top: 36px;">Clientes</div>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total ativos</div><div class="value">${cl.total_ativos}</div></div>
      <div class="kpi-card"><div class="label">novos no período</div><div class="value">${cl.novos_periodo}</div></div>
    </div>
  `;
}

function renderizarPorCliente(dados) {
  const container = document.getElementById('relatorio-conteudo');

  const linhasChamados = dados.chamados
    .map(
      (c) => `
      <tr>
        <td>${formatarDataBR(c.data)}</td>
        <td>${c.tipo}</td>
        <td>${c.prioridade}</td>
        <td>${c.status}</td>
        <td>${c.responsavel}</td>
        <td>${c.descricao}</td>
      </tr>
    `
    )
    .join('');

  container.innerHTML = `
    <div class="meta" style="margin-bottom: 8px;">Período: ${formatarDataBR(dados.periodo.inicio)} até ${formatarDataBR(dados.periodo.fim)}</div>
    <h2 style="margin: 0 0 4px;">${dados.cliente.nome}</h2>
    <div class="meta" style="margin-bottom: 20px;">${dados.cliente.empresa_nome}</div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total de chamados</div><div class="value">${dados.total_chamados}</div></div>
      <div class="kpi-card"><div class="label">tempo médio de resolução</div><div class="value">${dados.tempo_medio_horas !== null ? dados.tempo_medio_horas + 'h' : '—'}</div></div>
      <div class="kpi-card"><div class="label">colaboradores que atendem</div><div class="value" style="font-size: 22px;">${dados.quem_atende.length}</div></div>
    </div>

    <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 32px; margin-top: 24px;">
      <div><div class="lembrete-subtitulo">Por tipo</div>${montarBarras(dados.por_tipo, 'tipo', 'total')}</div>
      <div><div class="lembrete-subtitulo">Por status</div>${montarBarras(dados.por_status, 'status', 'total')}</div>
      <div><div class="lembrete-subtitulo">Por prioridade</div>${montarBarras(dados.por_prioridade, 'prioridade', 'total')}</div>
    </div>

    ${dados.quem_atende.length > 0 ? `<div class="meta" style="margin-top: 20px;">Atendido por: ${dados.quem_atende.join(', ')}</div>` : ''}

    <div class="section-title" style="margin-top: 30px;">Chamados no período</div>
    ${
      dados.chamados.length > 0
        ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Data</th><th>Tipo</th><th>Prioridade</th><th>Status</th><th>Responsável</th><th>Descrição</th></tr></thead><tbody>${linhasChamados}</tbody></table></div>`
        : '<div class="empty-state">Nenhum chamado nesse período.</div>'
    }
  `;
}

function renderizarPorColaborador(dados) {
  const container = document.getElementById('relatorio-conteudo');

  const linhasEventos = dados.eventos
    .map((e) => `<tr><td>${formatarDataBR(e.data)}</td><td>${e.tipo}</td><td>${e.descricao}</td><td>${e.registrado_por}</td></tr>`)
    .join('');

  container.innerHTML = `
    <div class="meta" style="margin-bottom: 8px;">Período: ${formatarDataBR(dados.periodo.inicio)} até ${formatarDataBR(dados.periodo.fim)}</div>
    <h2 style="margin: 0 0 4px;">${dados.colaborador.nome}</h2>
    <div class="meta" style="margin-bottom: 20px;">${dados.colaborador.cargo || 'Cargo não informado'} · ${dados.colaborador.empresa_nome}</div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total de registros</div><div class="value">${dados.total_eventos}</div></div>
    </div>

    <div style="margin-top: 24px;">
      <div class="lembrete-subtitulo">Por tipo de registro</div>
      ${montarBarras(dados.por_tipo, 'tipo', 'total')}
    </div>

    <div class="section-title" style="margin-top: 30px;">Registros no período</div>
    ${
      dados.eventos.length > 0
        ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Data</th><th>Tipo</th><th>Descrição</th><th>Registrado por</th></tr></thead><tbody>${linhasEventos}</tbody></table></div>`
        : '<div class="empty-state">Nenhum registro nesse período.</div>'
    }
  `;
}

let diaSemanaFiltroPostosVagos = null;
let clienteSelecionadoEstabilidade = null;

function formatarDataCurta(isoString) {
  const [, mes, dia] = isoString.split('-');
  return `${dia}/${mes}`;
}

function renderizarPostosVagos(dados) {
  const container = document.getElementById('relatorio-conteudo');

  const DIAS = [
    { chave: 'segunda', label: 'Seg' },
    { chave: 'terca', label: 'Ter' },
    { chave: 'quarta', label: 'Qua' },
    { chave: 'quinta', label: 'Qui' },
    { chave: 'sexta', label: 'Sex' },
    { chave: 'sabado', label: 'Sáb' },
    { chave: 'domingo', label: 'Dom' },
  ];

  const postosFiltrados = diaSemanaFiltroPostosVagos
    ? dados.postos.filter((p) => p.dia_semana === diaSemanaFiltroPostosVagos)
    : dados.postos;

  const botoesDiaHtml = DIAS.map((d) => {
    const qtde = dados.postos.filter((p) => p.dia_semana === d.chave).length;
    const ativo = diaSemanaFiltroPostosVagos === d.chave;
    return `<button type="button" class="btn-ghost filtro-dia-posto-vago ${ativo ? 'ativo' : ''}" data-dia="${d.chave}">${d.label}${qtde > 0 ? ` (${qtde})` : ''}</button>`;
  }).join('');

  const linhas = postosFiltrados
    .map(
      (p) => `
      <tr>
        <td><a href="/cliente-detalhe?id=${p.cliente_id}">${p.cliente_nome}</a></td>
        <td>${p.empresa_nome}</td>
        <td>${p.dia_semana_label} (${p.turno === 'manha' ? 'manhã' : 'tarde'})</td>
        <td>${p.ultimo_colaborador_nome || '—'}</td>
        <td>${p.motivo || '—'}</td>
        <td>${formatarDataBR(p.vago_desde)}</td>
      </tr>
    `
    )
    .join('');

  container.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">postos vagos agora</div><div class="value">${dados.total}</div></div>
    </div>

    <div class="section-title" style="margin-top: 30px;">Filtrar por dia da semana</div>
    <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 20px;">
      <button type="button" class="btn-ghost filtro-dia-posto-vago ${diaSemanaFiltroPostosVagos === null ? 'ativo' : ''}" data-dia="">Todos os dias</button>
      ${botoesDiaHtml}
    </div>

    <div class="section-title">Vagas no Mapa de Serviço</div>
    ${
      postosFiltrados.length > 0
        ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Cliente</th><th>Empresa</th><th>Dia/Turno</th><th>Último colaborador</th><th>Motivo</th><th>Vago desde</th></tr></thead><tbody>${linhas}</tbody></table></div>`
        : '<div class="empty-state">Nenhum posto vago nesse filtro. 🎉</div>'
    }
  `;

  container.querySelectorAll('.filtro-dia-posto-vago').forEach((botao) => {
    botao.addEventListener('click', () => {
      diaSemanaFiltroPostosVagos = botao.dataset.dia || null;
      renderizarPostosVagos(dados);
    });
  });
}

function classificarRisco(cliente) {
  if (cliente.encerrados >= 3) return { chave: 'alto', label: 'Alto risco' };
  if (cliente.encerrados >= 1) return { chave: 'atencao', label: 'Atenção' };
  return { chave: 'estavel', label: 'Estável' };
}

function renderizarEstabilidadePosto(dados) {
  const container = document.getElementById('relatorio-conteudo');

  const clienteMaisCritico = dados.por_cliente.find((c) => c.encerrados > 0);

  // Heatmap de atividade: um quadrado por dia, intensidade proporcional ao volume de eventos.
  const maiorDia = Math.max(...dados.por_dia.map((d) => d.total), 1);
  const heatmapHtml = dados.por_dia
    .map((d) => {
      const opacidade = d.total === 0 ? 0 : 0.22 + 0.78 * (d.total / maiorDia);
      const estilo = d.total === 0 ? '' : `style="background: rgba(125, 95, 17, ${opacidade.toFixed(2)})"`;
      return `<div class="heatmap-dia" ${estilo} title="${formatarDataBR(d.data)} · ${d.total} evento${d.total === 1 ? '' : 's'}"></div>`;
    })
    .join('');

  // Cards de rotatividade por cliente: barra empilhada iniciado/encerrado/editado + selo de risco.
  const cardsClienteHtml = dados.por_cliente
    .map((c) => {
      const risco = classificarRisco(c);
      const selecionado = clienteSelecionadoEstabilidade === c.cliente_id;
      const pct = (n) => (c.total_eventos > 0 ? (n / c.total_eventos) * 100 : 0);
      return `
      <button type="button" class="posto-card ${selecionado ? 'selecionado' : ''}" data-cliente-id="${c.cliente_id}">
        <div class="posto-card-topo">
          <span class="posto-card-nome">${c.cliente_nome}</span>
          <span class="risco-badge ${risco.chave}">${risco.label}</span>
        </div>
        <div class="posto-card-barra">
          <span class="seg-encerrado" style="width:${pct(c.encerrados)}%"></span>
          <span class="seg-editado" style="width:${pct(c.editados)}%"></span>
          <span class="seg-iniciado" style="width:${pct(c.iniciados)}%"></span>
        </div>
        <div class="posto-card-legenda">
          <span>${c.encerrados} encerrado${c.encerrados === 1 ? '' : 's'}</span>
          <span>${c.editados} edição${c.editados === 1 ? '' : 'ões'}</span>
          <span>${c.iniciados} iniciado${c.iniciados === 1 ? '' : 's'}</span>
        </div>
      </button>
    `;
    })
    .join('');

  const eventosFiltrados = clienteSelecionadoEstabilidade
    ? dados.eventos.filter((e) => e.cliente_id === clienteSelecionadoEstabilidade)
    : dados.eventos;

  const timelineHtml = eventosFiltrados
    .map(
      (e) => `
      <div class="timeline-item">
        <div class="data-col">${formatarDataCurta(e.data.slice(0, 10))}</div>
        <div class="conteudo">
          <div class="linha-topo">
            <span class="evento-tipo-badge ${e.tipo_evento}">${e.tipo_evento_label}</span>
            <span class="tipo-label"><a href="/cliente-detalhe?id=${e.cliente_id}">${e.cliente_nome}</a> · ${e.colaborador_nome}</span>
          </div>
          ${e.motivo ? `<div class="descricao">${e.motivo}</div>` : ''}
          <div class="meta">Registrado por ${e.registrado_por_nome}</div>
        </div>
      </div>
    `
    )
    .join('');

  container.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-card-icon">${Shell.icone('mapa-servico')}</div><div><div class="label">eventos no período</div><div class="value">${dados.total_eventos}</div></div></div>
      <div class="kpi-card"><div class="kpi-card-icon">${Shell.icone('clientes')}</div><div><div class="label">clientes com troca</div><div class="value">${dados.por_cliente.length}</div></div></div>
      <div class="kpi-card ${clienteMaisCritico ? 'destaque' : ''}"><div class="kpi-card-icon">${Shell.icone('ocorrencias')}</div><div><div class="label">posto mais instável</div><div class="value" style="font-size: 18px;">${clienteMaisCritico ? clienteMaisCritico.cliente_nome : '—'}</div></div></div>
    </div>

    <div class="section-title" style="margin-top: 30px;">Atividade no período</div>
    ${
      dados.por_dia.length > 0
        ? `<div class="heatmap-atividade">${heatmapHtml}</div>
           <div class="heatmap-legenda"><span>menos</span><div class="heatmap-dia"></div><div class="heatmap-dia" style="background: rgba(125, 95, 17, 0.35)"></div><div class="heatmap-dia" style="background: rgba(125, 95, 17, 0.65)"></div><div class="heatmap-dia" style="background: rgba(125, 95, 17, 1)"></div><span>mais</span></div>`
        : '<div class="empty-state">Sem eventos no período.</div>'
    }

    <div class="section-title">Rotatividade por cliente ${clienteSelecionadoEstabilidade ? '<button type="button" class="btn-ghost" id="btn-limpar-selecao-cliente" style="margin-left: 10px; padding: 3px 10px; font-size: 11.5px;">Ver todos</button>' : ''}</div>
    ${
      dados.por_cliente.length > 0
        ? `<div class="posto-grid">${cardsClienteHtml}</div>`
        : '<div class="empty-state">Nenhum evento no período.</div>'
    }

    <div class="section-title" style="margin-top: 30px;">${clienteSelecionadoEstabilidade ? `Eventos · ${dados.por_cliente.find((c) => c.cliente_id === clienteSelecionadoEstabilidade)?.cliente_nome || ''}` : 'Últimos eventos'}</div>
    ${eventosFiltrados.length > 0 ? timelineHtml : '<div class="empty-state">Nenhum evento nesse filtro.</div>'}
  `;

  container.querySelectorAll('.posto-card').forEach((botao) => {
    botao.addEventListener('click', () => {
      const id = Number(botao.dataset.clienteId);
      clienteSelecionadoEstabilidade = clienteSelecionadoEstabilidade === id ? null : id;
      renderizarEstabilidadePosto(dados);
    });
  });
  const botaoLimpar = document.getElementById('btn-limpar-selecao-cliente');
  if (botaoLimpar) {
    botaoLimpar.addEventListener('click', (evento) => {
      evento.stopPropagation();
      clienteSelecionadoEstabilidade = null;
      renderizarEstabilidadePosto(dados);
    });
  }
}

function renderizarCustosDiarios(dados) {
  const container = document.getElementById('relatorio-conteudo');

  function barrasHtml(lista, chaveLabel, chaveValor) {
    if (lista.length === 0) return '<div class="empty-state">Sem dados no período.</div>';
    const maior = Math.max(...lista.map((i) => i[chaveValor]), 1);
    return lista
      .map(
        (item) => `
        <div class="breakdown-row">
          <span class="nome-empresa">${item[chaveLabel]}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((item[chaveValor] / maior) * 100)}%"></div></div>
          <span class="total">R$ ${item[chaveValor].toFixed(2).replace('.', ',')}</span>
        </div>
      `
      )
      .join('');
  }

  const linhasMovimentos = dados.movimentos
    .map(
      (m) => `
      <tr>
        <td>${formatarDataBR(m.data.slice(0, 10))}</td>
        <td>${m.usuario_nome}</td>
        <td>${m.tipo_label}</td>
        <td>R$ ${m.valor.toFixed(2).replace('.', ',')}</td>
        <td>${m.nome_beneficiario}</td>
        <td>${m.cliente_nome || '—'}</td>
        <td>${m.reembolsado ? 'Reembolsado' : 'Pendente'}</td>
      </tr>
    `
    )
    .join('');

  const linhasCobertura = dados.cobertura_diarias
    .map(
      (c) => `
      <tr>
        <td>${formatarDataBR(c.data)}</td>
        <td>${c.cobertura_colaborador_nome || '—'}</td>
        <td>${c.colaborador_faltou_nome || 'Posto vago'}</td>
        <td>${c.cliente_nome || '—'}</td>
        <td>${c.status_label || '—'}</td>
      </tr>
    `
    )
    .join('');

  container.innerHTML = `
    <div class="meta" style="margin-bottom: 20px;">Período: ${formatarDataBR(dados.periodo.inicio)} até ${formatarDataBR(dados.periodo.fim)}</div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total no período</div><div class="value">R$ ${dados.total_valor.toFixed(2).replace('.', ',')}</div></div>
      <div class="kpi-card"><div class="label">pendente de reembolso</div><div class="value">R$ ${dados.total_pendente.toFixed(2).replace('.', ',')}</div></div>
      <div class="kpi-card"><div class="label">já reembolsado</div><div class="value">R$ ${dados.total_reembolsado.toFixed(2).replace('.', ',')}</div></div>
    </div>

    <div class="dash-grid" style="margin-top: 30px;">
      <div class="dash-card">
        <div class="dash-card-header"><h3>Por tipo (o que mais gerou custo)</h3></div>
        ${barrasHtml(dados.por_tipo, 'label', 'total')}
      </div>
      <div class="dash-card">
        <div class="dash-card-header"><h3>Por cliente (onde mais teve custo)</h3></div>
        ${barrasHtml(dados.por_cliente.slice(0, 3), 'cliente_nome', 'total')}
      </div>
    </div>

    <div class="section-title" style="margin-top: 30px;">Cobertura de diárias (quem cobriu quem, onde)</div>
    ${
      dados.cobertura_diarias.length > 0
        ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Data</th><th>Quem cobriu</th><th>Faltou/posto de</th><th>Cliente</th><th>Motivo</th></tr></thead><tbody>${linhasCobertura}</tbody></table></div>`
        : '<div class="empty-state">Nenhuma diária no período.</div>'
    }

    <div class="section-title" style="margin-top: 30px;">Detalhamento</div>
    ${
      dados.movimentos.length > 0
        ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Data</th><th>Quem lançou</th><th>Tipo</th><th>Valor</th><th>Reembolsar para</th><th>Cliente</th><th>Status</th></tr></thead><tbody>${linhasMovimentos}</tbody></table></div>`
        : '<div class="empty-state">Nenhum custo no período.</div>'
    }
  `;
}

function renderizarMovimentacaoEstoque(dados) {
  const container = document.getElementById('relatorio-conteudo');

  const linhas = dados.movimentos
    .map(
      (m) => `
      <tr>
        <td>${formatarDataBR(m.data.slice(0, 10))}</td>
        <td><span class="status-badge ${m.tipo === 'entrada' ? 'novo' : 'finalizado'}">${m.tipo === 'entrada' ? 'Entrada' : 'Saída'}</span></td>
        <td>${m.item} <span class="meta">(${m.empresa_nome})</span></td>
        <td>${m.quantidade}</td>
        <td>${m.colaborador_nome || '—'}</td>
        <td>${m.motivo || '—'}</td>
        <td>${m.registrado_por}</td>
      </tr>
    `
    )
    .join('');

  container.innerHTML = `
    <div class="meta" style="margin-bottom: 20px;">Período: ${formatarDataBR(dados.periodo.inicio)} até ${formatarDataBR(dados.periodo.fim)}</div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total de entradas</div><div class="value">${dados.total_entradas}</div></div>
      <div class="kpi-card"><div class="label">total de saídas</div><div class="value">${dados.total_saidas}</div></div>
    </div>

    <div class="section-title" style="margin-top: 30px;">Histórico de movimentações</div>
    ${
      dados.movimentos.length > 0
        ? `<div class="table-scroll-wrapper"><table class="table-list"><thead><tr><th>Data</th><th>Tipo</th><th>Item</th><th>Qtd</th><th>Entregue para</th><th>Motivo</th><th>Registrado por</th></tr></thead><tbody>${linhas}</tbody></table></div>`
        : '<div class="empty-state">Nenhuma movimentação no período.</div>'
    }
  `;
}

function renderizarHorasExtras(dados) {
  const container = document.getElementById('relatorio-conteudo');

  const gruposHtml = dados.por_colaborador
    .map((g) => {
      const linhasEventos = g.eventos
        .map(
          (e) => `
          <tr>
            <td>${formatarDataBR(e.data)}</td>
            <td><strong>${formatarHorasFalta(e.horas)}</strong></td>
            <td>${escaparHtml(e.motivo)}</td>
            <td>${escaparHtml(e.registrado_por)}</td>
          </tr>
        `
        )
        .join('');

      return `
        <div style="margin-bottom: 28px; break-inside: avoid;">
          <div style="display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; margin-bottom: 8px;">
            <strong style="font-size: 15px;">${escaparHtml(g.colaborador_nome)}</strong>
            <span class="meta">${escaparHtml(g.cargo || 'Cargo não informado')} · ${escaparHtml(g.empresa_nome || '')}${g.cliente_nome ? ` · ${escaparHtml(g.cliente_nome)}` : ''}</span>
            <span class="meta" style="margin-left: auto;">Total: <strong>${formatarHorasFalta(g.total_horas)}</strong> em ${g.eventos.length} lançamento(s)</span>
          </div>
          <div class="table-scroll-wrapper"><table class="table-list">
            <thead><tr><th>Data</th><th>Horas extras</th><th>Motivo</th><th>Registrado por</th></tr></thead>
            <tbody>${linhasEventos}</tbody>
          </table></div>
        </div>
      `;
    })
    .join('');

  container.innerHTML = `
    <div class="meta" style="margin-bottom: 20px;">Período: ${formatarDataBR(dados.periodo.inicio)} até ${formatarDataBR(dados.periodo.fim)}</div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total de horas extras</div><div class="value">${dados.total_horas ? formatarHorasFalta(dados.total_horas) : '0h'}</div></div>
      <div class="kpi-card"><div class="label">lançamentos</div><div class="value">${dados.total_lancamentos}</div></div>
      <div class="kpi-card"><div class="label">colaboradores com horas extras</div><div class="value">${dados.colaboradores_com_horas_extras}</div></div>
    </div>

    <div class="section-title" style="margin-top: 30px;">Detalhamento por colaborador</div>
    ${dados.por_colaborador.length > 0 ? gruposHtml : '<div class="empty-state">Nenhuma hora extra registrada nesse período.</div>'}
  `;
}

// 1.5 -> "1h30", 2 -> "2h"
function formatarHorasFalta(horas) {
  const inteiras = Math.floor(horas);
  const minutos = Math.round((horas - inteiras) * 60);
  return minutos ? `${inteiras}h${String(minutos).padStart(2, '0')}` : `${inteiras}h`;
}

function renderizarFaltasAtestados(dados) {
  const container = document.getElementById('relatorio-conteudo');

  const gruposHtml = dados.por_colaborador
    .map((g) => {
      const linhasEventos = g.eventos
        .map(
          (e) => `
          <tr>
            <td>${formatarDataBR(e.data_inicio)}</td>
            <td>${formatarDataBR(e.data_fim)}</td>
            <td>${e.dias ?? '—'}</td>
            <td>${e.tipo}</td>
            <td>${e.horas ? formatarHorasFalta(e.horas) : '—'}</td>
            <td>${e.descricao}</td>
            <td>${e.registrado_por}</td>
          </tr>
        `
        )
        .join('');

      return `
        <div style="margin-bottom: 28px; break-inside: avoid;">
          <div style="display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; margin-bottom: 8px;">
            <strong style="font-size: 15px;">${g.colaborador_nome}</strong>
            <span class="meta">${g.cargo || 'Cargo não informado'} · ${g.empresa_nome}</span>
            <span class="meta" style="margin-left: auto;">Faltas: <strong>${g.total_faltas}</strong> · Horas falta: <strong>${g.total_horas_falta ? formatarHorasFalta(g.total_horas_falta) : '0h'}</strong> · Atestados: <strong>${g.total_atestados}</strong></span>
          </div>
          <div class="table-scroll-wrapper"><table class="table-list">
            <thead><tr><th>Data inicial</th><th>Data final</th><th>Dias</th><th>Tipo</th><th>Horas</th><th>Descrição</th><th>Registrado por</th></tr></thead>
            <tbody>${linhasEventos}</tbody>
          </table></div>
        </div>
      `;
    })
    .join('');

  container.innerHTML = `
    <div class="meta" style="margin-bottom: 20px;">Período: ${formatarDataBR(dados.periodo.inicio)} até ${formatarDataBR(dados.periodo.fim)}</div>

    <div class="kpi-grid">
      <div class="kpi-card"><div class="label">total de faltas</div><div class="value">${dados.total_faltas}</div></div>
      <div class="kpi-card"><div class="label">horas de falta</div><div class="value">${dados.total_horas_falta ? formatarHorasFalta(dados.total_horas_falta) : '0h'}</div></div>
      <div class="kpi-card"><div class="label">total de atestados</div><div class="value">${dados.total_atestados}</div></div>
      <div class="kpi-card"><div class="label">colaboradores com ocorrência</div><div class="value">${dados.colaboradores_com_ocorrencia}</div></div>
    </div>

    <div class="section-title" style="margin-top: 30px;">Detalhamento por colaborador</div>
    ${dados.por_colaborador.length > 0 ? gruposHtml : '<div class="empty-state">Nenhuma falta, hora de falta ou atestado registrado nesse período.</div>'}
  `;
}

async function carregarRelatorio() {
  const container = document.getElementById('relatorio-conteudo');
  container.innerHTML = '<div class="loading-state">Carregando...</div>';

  const dataInicio = document.getElementById('filtro-data-inicio').value;
  const dataFim = document.getElementById('filtro-data-fim').value;
  const params = new URLSearchParams();
  if (dataInicio) params.set('data_inicio', dataInicio);
  if (dataFim) params.set('data_fim', dataFim);

  try {
    if (abaAtual === 'geral') {
      const dados = await Shell.chamarApi(`/relatorios-dados?${params.toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarGeral(dados);
    } else if (abaAtual === 'cliente') {
      await carregarListasSelect();
      const clienteId = document.getElementById('filtro-cliente').value;
      if (!clienteId) {
        container.innerHTML = '<div class="empty-state">Selecione um cliente.</div>';
        return;
      }
      const dados = await Shell.chamarApi(`/relatorios-dados/cliente/${clienteId}?${params.toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarPorCliente(dados);
    } else if (abaAtual === 'colaborador') {
      await carregarListasSelect();
      const colaboradorId = document.getElementById('filtro-colaborador').value;
      if (!colaboradorId) {
        await carregarListaColaboradoresAtivos();
        return;
      }
      const dados = await Shell.chamarApi(`/relatorios-dados/colaborador/${colaboradorId}?${params.toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarPorColaborador(dados);
    } else if (abaAtual === 'faltas') {
      await carregarListasSelect();
      const colaboradorId = document.getElementById('filtro-colaborador').value;
      if (colaboradorId) params.set('colaborador_id', colaboradorId);
      const dados = await Shell.chamarApi(`/relatorios-dados/faltas-atestados?${params.toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarFaltasAtestados(dados);
    } else if (abaAtual === 'horas-extras') {
      await carregarListasSelect();
      await popularFiltroEmpresa();
      const dados = await Shell.chamarApi(`/relatorios-dados/horas-extras?${parametrosHorasExtras().toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarHorasExtras(dados);
    } else if (abaAtual === 'estoque') {
      await carregarListasSelect();
      const colaboradorId = document.getElementById('filtro-colaborador').value;
      if (colaboradorId) params.set('colaborador_id', colaboradorId);
      const dados = await Shell.chamarApi(`/relatorios-dados/movimentacao-estoque?${params.toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarMovimentacaoEstoque(dados);
    } else if (abaAtual === 'custos') {
      await popularFiltroTipoCusto();
      const tipoCusto = document.getElementById('filtro-tipo-custo').value;
      if (tipoCusto) params.set('tipo', tipoCusto);
      const dados = await Shell.chamarApi(`/relatorios-dados/custos-diarios?${params.toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarCustosDiarios(dados);
    } else if (abaAtual === 'postos-vagos') {
      const dados = await Shell.chamarApi('/relatorios-dados/postos-vagos');
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarPostosVagos(dados);
    } else if (abaAtual === 'estabilidade') {
      const dados = await Shell.chamarApi(`/relatorios-dados/estabilidade-posto?${params.toString()}`);
      if (dados === null) return;
      dadosAtuais = dados;
      renderizarEstabilidadePosto(dados);
    }
  } catch (erro) {
    if (erro.status === 403) {
      container.innerHTML = '<div class="empty-state">Esta área é restrita à equipe do escritório.</div>';
      return;
    }
    console.error('Erro ao carregar relatório:', erro);
    container.innerHTML = `<div class="empty-state">Não foi possível carregar o relatório agora. ${erro.detalhe ? `(${erro.detalhe})` : ''}</div>`;
  }
}

async function exportarCoberturaExcel() {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return;

  const dataInicio = document.getElementById('filtro-data-inicio').value;
  const dataFim = document.getElementById('filtro-data-fim').value;
  const params = new URLSearchParams();
  if (dataInicio) params.set('data_inicio', dataInicio);
  if (dataFim) params.set('data_fim', dataFim);

  try {
    const resposta = await fetch(`/relatorios-dados/custos-diarios/exportar-cobertura-excel?${params.toString()}`, {
      headers: { Authorization: `Bearer ${autenticacao.access_token}` },
    });
    if (resposta.status === 401) {
      Shell.sair();
      return;
    }
    if (!resposta.ok) throw new Error('Falha ao gerar o Excel');

    const blob = await resposta.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `cobertura-diarias-${dataInicio || 'inicio'}-a-${dataFim || 'hoje'}.xlsx`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (erro) {
    alert('Não foi possível gerar o Excel agora.');
  }
}

function baixarCSV(nomeArquivo, cabecalhos, linhas) {
  const escapar = (valor) => `"${String(valor ?? '').replace(/"/g, '""')}"`;
  const conteudo = [cabecalhos.map(escapar).join(';'), ...linhas.map((linha) => linha.map(escapar).join(';'))].join('\r\n');
  const blob = new Blob(['\uFEFF' + conteudo], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = nomeArquivo;
  link.click();
  URL.revokeObjectURL(url);
}

function exportarCSV() {
  if (!dadosAtuais) return;

  if (abaAtual === 'custos') {
    exportarCoberturaExcel();
    return;
  }

  if (abaAtual === 'horas-extras') {
    const params = parametrosHorasExtras();
    baixarArquivoAutenticado(
      `/relatorios-dados/horas-extras/exportar-excel?${params.toString()}`,
      `horas-extras-${params.get('data_inicio') || 'inicio'}-a-${params.get('data_fim') || 'hoje'}.xlsx`
    );
    return;
  }

  if (emModoListaColaboradores()) {
    const hoje = formatarDataISO(new Date());
    baixarArquivoAutenticado(
      `/relatorios-dados/colaboradores-ativos/exportar-excel?${parametrosListaColaboradores().toString()}`,
      `colaboradores-ativos-${hoje}.xlsx`
    );
    return;
  }

  if (abaAtual === 'geral') {
    const linhas = [
      ['Chamados abertos no período', dadosAtuais.chamados.total_abertos],
      ['Chamados finalizados no período', dadosAtuais.chamados.total_finalizados],
      ['Tempo médio de resolução (h)', dadosAtuais.chamados.tempo_medio_horas ?? '—'],
      ['Colaboradores ativos', dadosAtuais.colaboradores.total_ativos],
      ['Admissões no período', dadosAtuais.colaboradores.admissoes_periodo],
      ['Faltas no período', dadosAtuais.colaboradores.faltas_periodo],
      ['Advertências no período', dadosAtuais.colaboradores.advertencias_periodo],
      ['ASOs vencidos agora', dadosAtuais.colaboradores.asos_vencidos_atual],
      ['Custo total de manutenção no período', formatarMoeda(dadosAtuais.veiculos.custo_total_periodo)],
      ['Clientes ativos', dadosAtuais.clientes.total_ativos],
      ['Novos clientes no período', dadosAtuais.clientes.novos_periodo],
    ];
    baixarCSV('relatorio-geral.csv', ['Indicador', 'Valor'], linhas);
  } else if (abaAtual === 'cliente') {
    const linhas = dadosAtuais.chamados.map((c) => [c.data, c.tipo, c.prioridade, c.status, c.responsavel, c.descricao]);
    baixarCSV(
      `relatorio-${dadosAtuais.cliente.nome}.csv`,
      ['Data', 'Tipo', 'Prioridade', 'Status', 'Responsável', 'Descrição'],
      linhas
    );
  } else if (abaAtual === 'colaborador') {
    const linhas = dadosAtuais.eventos.map((e) => [e.data, e.tipo, e.descricao, e.registrado_por]);
    baixarCSV(`relatorio-${dadosAtuais.colaborador.nome}.csv`, ['Data', 'Tipo', 'Descrição', 'Registrado por'], linhas);
  } else if (abaAtual === 'faltas') {
    const linhas = [];
    dadosAtuais.por_colaborador.forEach((g) => {
      g.eventos.forEach((e) => {
        linhas.push([
          g.colaborador_nome, g.empresa_nome, formatarDataBR(e.data_inicio), formatarDataBR(e.data_fim), e.dias ?? '',
          e.tipo, e.horas ? String(e.horas).replace('.', ',') : '', e.descricao, e.registrado_por,
        ]);
      });
    });
    baixarCSV(
      'relatorio-faltas-e-atestados.csv',
      ['Colaborador', 'Empresa', 'Data inicial', 'Data final', 'Dias', 'Tipo', 'Horas', 'Descrição', 'Registrado por'],
      linhas
    );
  } else if (abaAtual === 'estoque') {
    const linhas = dadosAtuais.movimentos.map((m) => [
      formatarDataBR(m.data.slice(0, 10)), m.tipo, m.item, m.empresa_nome, m.quantidade, m.colaborador_nome || '', m.motivo || '', m.registrado_por,
    ]);
    baixarCSV(
      'relatorio-movimentacao-estoque.csv',
      ['Data', 'Tipo', 'Item', 'Empresa', 'Quantidade', 'Entregue para', 'Motivo', 'Registrado por'],
      linhas
    );
  } else if (abaAtual === 'custos') {
    const linhas = dadosAtuais.movimentos.map((m) => [
      formatarDataBR(m.data.slice(0, 10)), m.usuario_nome, m.tipo_label, m.valor, m.nome_beneficiario, m.chave_pix || '', m.cliente_nome || '', m.reembolsado ? 'Reembolsado' : 'Pendente',
    ]);
    baixarCSV(
      'relatorio-custos-diarios.csv',
      ['Data', 'Quem lançou', 'Tipo', 'Valor', 'Reembolsar para', 'Pix', 'Cliente', 'Status'],
      linhas
    );
  } else if (abaAtual === 'estabilidade') {
    const linhas = dadosAtuais.eventos.map((e) => [
      formatarDataBR(e.data.slice(0, 10)), e.cliente_nome, e.colaborador_nome, e.tipo_evento_label, e.motivo || '', e.registrado_por_nome,
    ]);
    baixarCSV(
      'relatorio-estabilidade-posto.csv',
      ['Data', 'Cliente', 'Colaborador', 'Evento', 'Motivo', 'Registrado por'],
      linhas
    );
  }
}

document.querySelectorAll('.tab-relatorio').forEach((botao) => {
  botao.addEventListener('click', () => trocarAba(botao.dataset.aba));
});
document.querySelectorAll('.periodo-preset').forEach((botao) => {
  botao.addEventListener('click', () => aplicarPreset(botao.dataset.preset));
});
document.getElementById('btn-aplicar-periodo').addEventListener('click', carregarRelatorio);
document.getElementById('filtro-cliente').addEventListener('change', carregarRelatorio);
document.getElementById('filtro-colaborador').addEventListener('change', () => {
  atualizarModoListaColaboradores();
  carregarRelatorio();
});
['lista-empresa', 'lista-cliente', 'lista-supervisor', 'lista-cargo', 'lista-tempo-casa', 'lista-admissao-inicio', 'lista-admissao-fim', 'lista-ordenar'].forEach(
  (id) => document.getElementById(id).addEventListener('change', carregarRelatorio)
);
let temporizadorBuscaLista = null;
document.getElementById('lista-busca').addEventListener('input', () => {
  clearTimeout(temporizadorBuscaLista);
  temporizadorBuscaLista = setTimeout(carregarRelatorio, 350);
});
document.getElementById('lista-limpar-filtros').addEventListener('click', () => {
  ['lista-busca', 'lista-empresa', 'lista-cliente', 'lista-supervisor', 'lista-cargo', 'lista-tempo-casa', 'lista-admissao-inicio', 'lista-admissao-fim'].forEach(
    (id) => (document.getElementById(id).value = '')
  );
  document.getElementById('lista-ordenar').value = 'nome';
  carregarRelatorio();
});
document.getElementById('filtro-tipo-custo').addEventListener('change', carregarRelatorio);
document.getElementById('filtro-empresa').addEventListener('change', carregarRelatorio);
document.getElementById('btn-exportar-pdf').addEventListener('click', () => window.print());
document.getElementById('btn-exportar-csv').addEventListener('click', exportarCSV);

aplicarPreset('mes-atual');
