const auth = Shell.montar('solicitacoes-proposta', 'Solicitações de Proposta');

let config = null;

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

// ---------- lista ----------

async function carregarSolicitacoes() {
  const params = new URLSearchParams();
  const busca = document.getElementById('sol-busca').value.trim();
  const status = document.getElementById('sol-filtro-status').value;
  const origem = document.getElementById('sol-filtro-origem').value;
  const de = document.getElementById('sol-data-de').value;
  const ate = document.getElementById('sol-data-ate').value;
  if (busca) params.set('busca', busca);
  if (status) params.set('status_filtro', status);
  if (origem) params.set('origem', origem);
  if (de) params.set('data_de', de);
  if (ate) params.set('data_ate', ate);
  try {
    const dados = await Shell.chamarApi(`/solicitacoes-proposta-dados?${params.toString()}`);
    if (dados === null) return;
    renderizarKpis(dados.totais_por_status, status);
    renderizarLista(dados.solicitacoes);
  } catch (erro) {
    document.getElementById('sol-lista').innerHTML =
      `<div class="empty-state">${escaparHtml(erro.detalhe || 'Não foi possível carregar as solicitações.')}</div>`;
  }
}

function renderizarKpis(totais, statusAtual) {
  document.getElementById('sol-kpis').innerHTML = config.status
    .map((s) => `
      <button type="button" class="kpi-card sol-kpi sol-kpi-${s.chave}${s.chave === statusAtual ? ' sol-kpi-ativo' : ''}" data-status="${s.chave}">
        <div>
          <div class="label">${escaparHtml(s.label)}</div>
          <div class="value">${totais[s.chave] || 0}</div>
        </div>
      </button>`)
    .join('');
}

function renderizarLista(solicitacoes) {
  const container = document.getElementById('sol-lista');
  if (solicitacoes.length === 0) {
    container.innerHTML = '<div class="empty-state">Nenhuma solicitação encontrada. Clique em "+ Nova solicitação" para cadastrar uma.</div>';
    return;
  }
  container.innerHTML = `
    <div class="table-scroll-wrapper"><table class="table-list sol-tabela">
      <thead><tr><th>Data</th><th>Cliente</th><th>Serviço</th><th>Cidade</th><th>Nº pessoas</th><th>Situação</th><th>Origem</th></tr></thead>
      <tbody>
        ${solicitacoes
          .map((s) => {
            const cliente = s.cliente_empresa
              ? `<strong>${escaparHtml(s.cliente_empresa)}</strong>${s.cliente_nome ? `<div class="sol-sub">${escaparHtml(s.cliente_nome)}</div>` : ''}`
              : `<strong>${escaparHtml(s.cliente_nome || s.cliente_telefone || '—')}</strong>`;
            return `
          <tr class="sol-linha${s.status === 'aguardando_validacao' ? ' sol-linha-destaque' : ''}" data-id="${s.id}" tabindex="0">
            <td>${formatarDataHora(s.criado_em)}</td>
            <td>${cliente}</td>
            <td>${escaparHtml(s.tipo_servico_label || '—')}</td>
            <td>${escaparHtml(s.cidade || '—')}</td>
            <td>${s.quantidade_pessoas ?? '—'}</td>
            <td><span class="sol-status sol-status-${escaparHtml(s.status)}">${escaparHtml(s.status_label)}</span></td>
            <td>${escaparHtml(s.origem_label)}</td>
          </tr>`;
          })
          .join('')}
      </tbody>
    </table></div>`;
}

function abrirSolicitacao(evento) {
  const linha = evento.target.closest('tr[data-id]');
  if (!linha) return;
  if (evento.type === 'keydown' && evento.key !== 'Enter') return;
  window.location.href = `/solicitacao-proposta?id=${linha.dataset.id}`;
}

// ---------- inicio ----------

async function iniciar() {
  try {
    config = await Shell.chamarApi('/solicitacoes-proposta-dados/config');
  } catch (erro) {
    document.getElementById('sol-lista').innerHTML =
      `<div class="empty-state">${escaparHtml(erro.status === 403 ? 'Esta área é restrita à gerência.' : (erro.detalhe || 'Não foi possível carregar.'))}</div>`;
    document.getElementById('sol-btn-nova').hidden = true;
    return;
  }
  if (!config) return;

  document.getElementById('sol-filtro-status').innerHTML =
    '<option value="">Todas</option>' + config.status.map((s) => `<option value="${s.chave}">${escaparHtml(s.label)}</option>`).join('');

  // sem filtro, a lista esconde as conversas de teste do Simulador do agente
  document.getElementById('sol-filtro-origem').innerHTML =
    '<option value="">Todas (sem testes)</option>' + config.origens.map((o) => `<option value="${o.chave}">${escaparHtml(o.label)}</option>`).join('');

  let temporizadorBusca = null;
  document.getElementById('sol-busca').addEventListener('input', () => {
    clearTimeout(temporizadorBusca);
    temporizadorBusca = setTimeout(carregarSolicitacoes, 300);
  });
  ['sol-filtro-status', 'sol-filtro-origem', 'sol-data-de', 'sol-data-ate'].forEach((id) =>
    document.getElementById(id).addEventListener('change', carregarSolicitacoes));
  // clicar num cartao filtra pela situacao (clicar de novo tira o filtro)
  document.getElementById('sol-kpis').addEventListener('click', (evento) => {
    const cartao = evento.target.closest('[data-status]');
    if (!cartao) return;
    const select = document.getElementById('sol-filtro-status');
    select.value = select.value === cartao.dataset.status ? '' : cartao.dataset.status;
    carregarSolicitacoes();
  });
  const lista = document.getElementById('sol-lista');
  lista.addEventListener('click', abrirSolicitacao);
  lista.addEventListener('keydown', abrirSolicitacao);

  carregarSolicitacoes();
}

iniciar();
