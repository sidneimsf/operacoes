const auth = Shell.montar('custos-diarios', 'Custos Diários');

let TIPOS_CUSTO = [];
let custoIdEmEdicao = null;

function formatarData(isoString) {
  const [ano, mes, dia] = isoString.split('-');
  return `${dia}/${mes}/${ano}`;
}

function formatarHora(isoStringComHora) {
  return new Date(isoStringComHora).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
}

function formatarMoeda(valor) {
  return (valor || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function labelTipoCusto(chave) {
  const encontrado = TIPOS_CUSTO.find((t) => t.chave === chave);
  return encontrado ? encontrado.label : chave;
}

function renderizarLista(custos) {
  const container = document.getElementById('lista-custos');

  const total = custos.reduce((soma, c) => soma + c.valor, 0);
  const pendentes = custos.filter((c) => !c.reembolsado);
  const reembolsados = custos.filter((c) => c.reembolsado);

  const cards = document.querySelectorAll('#kpi-grid-custos .kpi-card .value');
  cards[0].textContent = formatarMoeda(total);
  cards[1].textContent = formatarMoeda(pendentes.reduce((s, c) => s + c.valor, 0));
  cards[2].textContent = formatarMoeda(reembolsados.reduce((s, c) => s + c.valor, 0));

  if (custos.length === 0) {
    container.innerHTML = '<div class="empty-state">Nenhum custo lançado ainda.</div>';
    return;
  }

  const ehEscritorio = auth.papel === 'escritorio';

  const linhas = custos
    .map((c) => {
      const podeEditar = c.usuario_id === auth.id || ehEscritorio;
      const totalAnexos = (c.anexos || []).length + (c.tem_comprovante ? 1 : 0);
      const linhaComprovante =
        totalAnexos === 0
          ? '—'
          : (c.anexos || [])
              .map((a) => `<a href="#" class="link-anexo nome-anexo-resumo" data-anexo-id="${a.id}" title="${a.nome_original}">📎 ${a.nome_original}</a>`)
              .join('') + (c.tem_comprovante ? `<a href="#" class="link-comprovante nome-anexo-resumo" data-custo-id="${c.id}" title="${c.comprovante_nome_original || ''}">📎 ${c.comprovante_nome_original || 'ver'}</a>` : '');
      const botaoReembolso = ehEscritorio
        ? `<button class="btn-ghost btn-toggle-reembolso" data-custo-id="${c.id}" data-atual="${c.reembolsado}">${c.reembolsado ? 'Desfazer' : 'Marcar reembolsado'}</button>`
        : '';
      const botoesEdicao = podeEditar
        ? `
          <button class="btn-ghost btn-custo-editar" data-custo-id="${c.id}">Editar</button>
          <button class="btn-ghost btn-custo-excluir" data-custo-id="${c.id}">Excluir</button>
        `
        : '';

      return `
      <tr>
        ${ehEscritorio ? `<td><input type="checkbox" class="check-custo" data-custo-id="${c.id}" data-reembolsado="${c.reembolsado}"></td>` : ''}
        <td>${formatarData(c.data)}<div class="meta" style="font-size: 11px;">${formatarHora(c.criado_em)} · ${c.usuario_nome}</div></td>
        <td>
          <strong style="white-space: nowrap;">${formatarMoeda(c.valor)}</strong>
          <div class="meta" style="font-size: 12px;">${labelTipoCusto(c.tipo)}</div>
          <span class="aso-badge ${c.reembolsado ? 'ok' : 'proximo'}">${c.reembolsado ? 'Reembolsado' : 'Pendente'}</span>
        </td>
        <td>${c.nome_beneficiario || c.usuario_nome}${c.chave_pix ? `<span class="meta pix-resumo" title="${c.chave_pix.replace(/"/g, '&quot;')}">${c.chave_pix}</span>` : ''}</td>
        <td>${c.descricao || '—'}</td>
        <td>${c.cliente_nome || '—'}</td>
        <td>${linhaComprovante}</td>
        <td class="celula-acoes-tabela">${botaoReembolso} ${botoesEdicao}</td>
      </tr>
    `;
    })
    .join('');

  container.innerHTML = `
    ${ehEscritorio ? `
      <div class="barra-acao-bloco" id="barra-acao-bloco" hidden>
        <span id="contagem-selecionados">0 selecionados</span>
        <button class="btn-primary" id="btn-marcar-reembolsado-bloco" style="padding: 6px 14px; font-size: 13px;">Marcar reembolsado</button>
        <button class="btn-ghost" id="btn-desfazer-reembolso-bloco" style="padding: 6px 14px; font-size: 13px;">Desfazer reembolso</button>
        <button class="btn-ghost" id="btn-cancelar-selecao" style="padding: 6px 14px; font-size: 13px;">Cancelar</button>
      </div>
    ` : ''}
    <div class="table-scroll-wrapper"><table class="table-list tabela-custos">
      <thead>
        <tr>
          ${ehEscritorio ? '<th><input type="checkbox" id="selecionar-todos-custos"></th>' : ''}
          <th>Data / quem lançou</th><th>Valor / tipo / status</th><th>Reembolsar para</th><th>Descrição</th><th>Cliente</th><th>Comprovante</th><th>Ações</th>
        </tr>
      </thead>
      <tbody>${linhas}</tbody>
    </table></div>
  `;

  if (ehEscritorio) {
    ligarSelecaoEmBloco();
  }
}

function ligarSelecaoEmBloco() {
  const barra = document.getElementById('barra-acao-bloco');
  const contagemEl = document.getElementById('contagem-selecionados');
  const checkboxTodos = document.getElementById('selecionar-todos-custos');
  const checkboxesLinha = () => Array.from(document.querySelectorAll('.check-custo'));

  function atualizarBarra() {
    const selecionados = checkboxesLinha().filter((c) => c.checked);
    if (selecionados.length === 0) {
      barra.hidden = true;
    } else {
      barra.hidden = false;
      contagemEl.textContent = `${selecionados.length} selecionado${selecionados.length > 1 ? 's' : ''}`;
    }
  }

  checkboxTodos.addEventListener('change', () => {
    checkboxesLinha().forEach((c) => (c.checked = checkboxTodos.checked));
    atualizarBarra();
  });

  checkboxesLinha().forEach((checkbox) => {
    checkbox.addEventListener('change', atualizarBarra);
  });

  document.getElementById('btn-cancelar-selecao').addEventListener('click', () => {
    checkboxesLinha().forEach((c) => (c.checked = false));
    checkboxTodos.checked = false;
    atualizarBarra();
  });

  document.getElementById('btn-marcar-reembolsado-bloco').addEventListener('click', () => aplicarReembolsoEmBloco(true));
  document.getElementById('btn-desfazer-reembolso-bloco').addEventListener('click', () => aplicarReembolsoEmBloco(false));
}

async function aplicarReembolsoEmBloco(marcarComoReembolsado) {
  const selecionados = Array.from(document.querySelectorAll('.check-custo')).filter((c) => c.checked);
  if (selecionados.length === 0) return;

  const acao = marcarComoReembolsado ? 'marcar como reembolsados' : 'desfazer o reembolso de';
  if (!confirm(`Deseja ${acao} ${selecionados.length} custo(s) selecionado(s)?`)) return;

  try {
    await Promise.all(
      selecionados.map((checkbox) =>
        Shell.chamarApi(`/custos-diarios-dados/${checkbox.dataset.custoId}`, {
          method: 'PATCH',
          body: { reembolsado: marcarComoReembolsado },
        })
      )
    );
    carregarCustos();
  } catch (erro) {
    alert('Não foi possível atualizar todos os itens agora. Tente novamente.');
    carregarCustos();
  }
}

async function carregarCustos() {
  const container = document.getElementById('lista-custos');
  const posicaoScrollAnterior = window.scrollY;
  container.innerHTML = '<div class="loading-state">Carregando...</div>';
  try {
    const custos = await Shell.chamarApi('/custos-diarios-dados');
    if (custos === null) return;
    renderizarLista(custos);
  } catch (erro) {
    container.innerHTML = '<div class="empty-state">Não foi possível carregar os dados agora.</div>';
  } finally {
    window.scrollTo({ top: posicaoScrollAnterior, behavior: 'instant' });
  }
}

async function verComprovante(custoId) {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return;
  try {
    const resposta = await fetch(`/custos-diarios-dados/${custoId}/comprovante`, {
      headers: { Authorization: `Bearer ${autenticacao.access_token}` },
    });
    if (resposta.status === 401) {
      Shell.sair();
      return;
    }
    if (!resposta.ok) throw new Error('Falha ao baixar');
    const blob = await resposta.blob();
    const url = URL.createObjectURL(blob);
    window.open(url, '_blank');
  } catch (erro) {
    alert('Não foi possível abrir o comprovante agora.');
  }
}

async function verAnexo(anexoId) {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return;
  try {
    const resposta = await fetch(`/custos-diarios-dados/anexos/${anexoId}`, {
      headers: { Authorization: `Bearer ${autenticacao.access_token}` },
    });
    if (resposta.status === 401) {
      Shell.sair();
      return;
    }
    if (!resposta.ok) throw new Error('Falha ao baixar');
    const blob = await resposta.blob();
    const url = URL.createObjectURL(blob);
    window.open(url, '_blank');
  } catch (erro) {
    alert('Não foi possível abrir esse anexo agora.');
  }
}

function montarModalNovoCusto() {
  const html = `
    <div class="modal-overlay" id="novo-custo-modal-overlay" hidden>
      <div class="modal">
        <div class="modal-header">
          <h3 id="custo-modal-titulo">Lançar custo</h3>
          <button class="modal-close" id="novo-custo-modal-fechar" aria-label="Fechar">&times;</button>
        </div>
        <form id="novo-custo-form" style="display: flex; flex-direction: column;">
          <div class="field" style="order: 1;">
            <label for="custo-tipo">Tipo de custo</label>
            <select id="custo-tipo" required></select>
          </div>
          <div class="field" style="order: 2;">
            <label for="custo-data">Data</label>
            <input type="date" id="custo-data" required>
          </div>

          <div class="field" id="campo-custo-colaborador" style="order: 3; display: none;">
            <label for="custo-colaborador-busca">Colaborador (quem estava faltando/o posto)</label>
            <div class="busca-select">
              <input type="text" id="custo-colaborador-busca" placeholder="Digite o nome, ou deixe em branco pra Posto vago..." autocomplete="off">
              <input type="hidden" id="custo-colaborador-id">
              <div class="busca-select-resultados" id="custo-colaborador-resultados" hidden></div>
            </div>
          </div>
          <div class="field" id="campo-custo-status" style="order: 4; display: none;">
            <label for="custo-status">Status</label>
            <select id="custo-status"></select>
          </div>
          <div class="field" id="campo-custo-cliente" style="order: 5; display: none;">
            <label for="custo-cliente-busca">Cliente</label>
            <div class="busca-select">
              <input type="text" id="custo-cliente-busca" placeholder="Digite pra buscar o cliente..." autocomplete="off">
              <input type="hidden" id="custo-cliente-id">
              <div class="busca-select-resultados" id="custo-cliente-resultados" hidden></div>
            </div>
          </div>
          <div class="field" id="campo-custo-cobertura" style="order: 6; display: none;">
            <label for="custo-cobertura-busca">Cobertura (quem foi cobrir) — escolha da lista ou digite o nome se for freelancer</label>
            <div class="busca-select">
              <input type="text" id="custo-cobertura-busca" placeholder="Digite o nome de quem cobriu..." autocomplete="off">
              <input type="hidden" id="custo-cobertura-id">
              <input type="hidden" id="custo-freelancer-id">
              <div class="busca-select-resultados" id="custo-cobertura-resultados" hidden></div>
            </div>
          </div>

          <div class="field" id="campo-custo-beneficiario" style="order: 7;">
            <label for="custo-nome-beneficiario">Reembolsar para (nome, se for diferente de você)</label>
            <input type="text" id="custo-nome-beneficiario" placeholder="Deixe em branco se for você mesmo">
          </div>
          <div class="field" style="order: 8;">
            <label for="custo-chave-pix">Chave PIX pro reembolso</label>
            <input type="text" id="custo-chave-pix" maxlength="500" placeholder="CPF, telefone, e-mail, chave aleatória ou PIX copia e cola">
          </div>
          <div class="field" style="order: 9;">
            <label for="custo-valor">Valor (R$)</label>
            <input type="number" id="custo-valor" min="0.01" step="0.01" required>
          </div>
          <div class="field" style="order: 10;">
            <label for="custo-descricao">Descrição (opcional)</label>
            <textarea id="custo-descricao" rows="2" placeholder="Ex: Combustível pra visitar o cliente X"></textarea>
          </div>
          <div class="field" id="campo-anexos-existentes" style="order: 11;" hidden>
            <label>Comprovantes já anexados</label>
            <div id="lista-anexos-existentes"></div>
          </div>
          <div class="field" id="campo-comprovante" style="order: 12;">
            <label for="custo-comprovante">Comprovante(s) (opcional, JPEG/PNG/PDF - pode escolher vários)</label>
            <input type="file" id="custo-comprovante" accept=".jpg,.jpeg,.png,.pdf" multiple>
          </div>
          <div class="error-message" id="custo-modal-erro" style="order: 13;"></div>
          <button type="submit" class="btn-primary" id="custo-modal-enviar" style="order: 14;">Salvar</button>
        </form>
      </div>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);

  document.getElementById('lista-anexos-existentes').addEventListener('click', async (evento) => {
    const linkVer = evento.target.closest('.link-anexo');
    if (linkVer) {
      evento.preventDefault();
      verAnexo(linkVer.dataset.anexoId);
      return;
    }
    const botaoRemover = evento.target.closest('.btn-remover-anexo-existente');
    if (botaoRemover) {
      if (!confirm('Excluir esse comprovante?')) return;
      try {
        await Shell.chamarApi(`/custos-diarios-dados/anexos/${botaoRemover.dataset.anexoId}`, { method: 'DELETE' });
        botaoRemover.closest('div').remove();
      } catch (erro) {
        alert('Não foi possível excluir esse comprovante agora.');
      }
    }
  });

  document.getElementById('novo-custo-modal-fechar').addEventListener('click', fecharModalCusto);
  document.getElementById('novo-custo-modal-overlay').addEventListener('click', (evento) => {
    if (evento.target.id === 'novo-custo-modal-overlay') fecharModalCusto();
  });
  document.getElementById('novo-custo-form').addEventListener('submit', salvarCusto);
  document.getElementById('custo-tipo').addEventListener('change', alternarCamposPorTipo);

  ligarBuscaGenerica('custo-colaborador', () => colaboradoresCustoCache, async (colaboradorId) => {
    if (!colaboradorId) {
      clientesFiltradosPorColaboradorCache = null;
      return;
    }
    try {
      const horarios = await Shell.chamarApi(`/colaboradores-dados/${colaboradorId}/horarios`);
      const clientesUnicos = new Map();
      horarios.forEach((h) => clientesUnicos.set(h.cliente_id, { id: h.cliente_id, nome: h.cliente_nome }));
      clientesFiltradosPorColaboradorCache = Array.from(clientesUnicos.values());
    } catch (erro) {
      clientesFiltradosPorColaboradorCache = null;
    }
  });
  ligarBuscaGenerica('custo-cliente', () => clientesFiltradosPorColaboradorCache || clientesCustoCache);
  ligarBuscaCobertura();
}

let freelancersCustoCache = [];

function ligarBuscaCobertura() {
  const input = document.getElementById('custo-cobertura-busca');
  const idColaboradorInput = document.getElementById('custo-cobertura-id');
  const idFreelancerInput = document.getElementById('custo-freelancer-id');
  const resultadosBox = document.getElementById('custo-cobertura-resultados');
  const container = input.closest('.busca-select');

  function listaCombinada() {
    const colaboradores = colaboradoresCustoCache.map((c) => ({ id: c.id, nome: c.nome, tipo: 'colaborador' }));
    const freelancers = freelancersCustoCache.map((f) => ({ id: f.id, nome: f.nome, chave_pix: f.chave_pix, tipo: 'freelancer' }));
    return [...colaboradores, ...freelancers];
  }

  function renderizar(termo) {
    const termoNormalizado = termo.trim().toLowerCase();
    const lista = listaCombinada();
    const filtrados = termoNormalizado ? lista.filter((c) => c.nome.toLowerCase().includes(termoNormalizado)) : lista;
    resultadosBox.innerHTML =
      filtrados.length === 0
        ? '<div class="busca-select-vazio">Ninguém encontrado - digite o nome mesmo assim, se for freelancer novo.</div>'
        : filtrados
            .slice(0, 50)
            .map(
              (c) =>
                `<div class="busca-select-item" data-id="${c.id}" data-nome="${c.nome}" data-tipo="${c.tipo}" data-pix="${c.chave_pix || ''}">
                  ${c.nome}${c.tipo === 'freelancer' ? ' <span class="meta">(freelancer)</span>' : ''}
                </div>`
            )
            .join('');
    resultadosBox.hidden = false;
  }

  input.addEventListener('input', () => {
    idColaboradorInput.value = '';
    idFreelancerInput.value = '';
    renderizar(input.value);
  });
  input.addEventListener('focus', () => renderizar(input.value));
  resultadosBox.addEventListener('click', (evento) => {
    const item = evento.target.closest('.busca-select-item');
    if (!item) return;
    input.value = item.dataset.nome;
    resultadosBox.hidden = true;
    if (item.dataset.tipo === 'freelancer') {
      idColaboradorInput.value = '';
      idFreelancerInput.value = item.dataset.id;
      // ja cadastrado antes - preenche o PIX automaticamente
      if (item.dataset.pix) {
        document.getElementById('custo-chave-pix').value = item.dataset.pix;
      }
    } else {
      idFreelancerInput.value = '';
      idColaboradorInput.value = item.dataset.id;
    }
  });
  document.addEventListener('click', (evento) => {
    if (!container.contains(evento.target)) resultadosBox.hidden = true;
  });
}
let colaboradoresCustoCache = [];
let clientesCustoCache = [];
let clientesFiltradosPorColaboradorCache = null;
let STATUS_DIARIA_CACHE = [];

function ligarBuscaGenerica(prefixo, obterLista, aoSelecionar) {
  const input = document.getElementById(`${prefixo}-busca`);
  const idInput = document.getElementById(`${prefixo}-id`);
  const resultadosBox = document.getElementById(`${prefixo}-resultados`);
  const container = input.closest('.busca-select');

  function renderizar(termo) {
    const lista = obterLista();
    const termoNormalizado = termo.trim().toLowerCase();
    const filtrados = termoNormalizado ? lista.filter((c) => c.nome.toLowerCase().includes(termoNormalizado)) : lista;
    resultadosBox.innerHTML =
      filtrados.length === 0
        ? '<div class="busca-select-vazio">Nada encontrado.</div>'
        : filtrados.slice(0, 50).map((c) => `<div class="busca-select-item" data-id="${c.id}" data-nome="${c.nome}">${c.nome}</div>`).join('');
    resultadosBox.hidden = false;
  }

  input.addEventListener('input', () => {
    idInput.value = '';
    renderizar(input.value);
    if (aoSelecionar) aoSelecionar(null);
  });
  input.addEventListener('focus', () => renderizar(input.value));
  resultadosBox.addEventListener('click', (evento) => {
    const item = evento.target.closest('.busca-select-item');
    if (!item) return;
    idInput.value = item.dataset.id;
    input.value = item.dataset.nome;
    resultadosBox.hidden = true;
    if (aoSelecionar) aoSelecionar(item.dataset.id);
  });
  document.addEventListener('click', (evento) => {
    if (!container.contains(evento.target)) resultadosBox.hidden = true;
  });
}

function alternarCamposPorTipo() {
  const ehDiaria = document.getElementById('custo-tipo').value === 'diaria';
  document.getElementById('campo-custo-colaborador').style.display = ehDiaria ? '' : 'none';
  document.getElementById('campo-custo-status').style.display = ehDiaria ? '' : 'none';
  document.getElementById('campo-custo-cliente').style.display = ehDiaria ? '' : 'none';
  document.getElementById('campo-custo-cobertura').style.display = ehDiaria ? '' : 'none';
  document.getElementById('campo-custo-beneficiario').style.display = ehDiaria ? 'none' : '';
}

async function abrirModalNovoCusto() {
  custoIdEmEdicao = null;
  clientesFiltradosPorColaboradorCache = null;
  document.getElementById('custo-modal-titulo').textContent = 'Lançar custo';
  document.getElementById('novo-custo-form').reset();
  document.getElementById('custo-tipo').innerHTML = TIPOS_CUSTO.map((t) => `<option value="${t.chave}">${t.label}</option>`).join('');
  document.getElementById('custo-data').value = new Date().toISOString().slice(0, 10);
  document.getElementById('campo-comprovante').hidden = false;
  document.getElementById('campo-anexos-existentes').hidden = true;
  document.getElementById('custo-modal-erro').classList.remove('visible');

  if (colaboradoresCustoCache.length === 0) {
    colaboradoresCustoCache = await Shell.chamarApi('/colaboradores-dados');
  }
  if (clientesCustoCache.length === 0) {
    clientesCustoCache = await Shell.chamarApi('/clientes-dados');
  }
  if (freelancersCustoCache.length === 0) {
    freelancersCustoCache = await Shell.chamarApi('/freelancers-dados');
  }
  document.getElementById('custo-status').innerHTML =
    '<option value="">Selecione...</option>' + STATUS_DIARIA_CACHE.map((s) => `<option value="${s.chave}">${s.label}</option>`).join('');

  ['custo-colaborador', 'custo-cliente', 'custo-cobertura'].forEach((prefixo) => {
    document.getElementById(`${prefixo}-busca`).value = '';
    document.getElementById(`${prefixo}-id`).value = '';
  });

  alternarCamposPorTipo();
  document.getElementById('novo-custo-modal-overlay').hidden = false;
}

function renderizarListaAnexosExistentes(anexos) {
  const container = document.getElementById('lista-anexos-existentes');
  if (anexos.length === 0) {
    container.innerHTML = '<div class="meta">Nenhum comprovante anexado ainda.</div>';
    return;
  }
  container.innerHTML = anexos
    .map(
      (a) => `
      <div style="display: flex; align-items: center; gap: 8px; padding: 4px 0;">
        <a href="#" class="link-anexo" data-anexo-id="${a.id}" style="flex: 1;">📎 ${a.nome_original}</a>
        <button type="button" class="btn-ghost btn-remover-anexo-existente" data-anexo-id="${a.id}" style="padding: 3px 8px; font-size: 11.5px; color: var(--danger);">Excluir</button>
      </div>
    `
    )
    .join('');
}

async function abrirModalEditarCusto(custoId, custo) {
  custoIdEmEdicao = custoId;
  document.getElementById('custo-modal-titulo').textContent = 'Editar custo';
  document.getElementById('novo-custo-form').reset();
  document.getElementById('custo-tipo').innerHTML = TIPOS_CUSTO.map((t) => `<option value="${t.chave}">${t.label}</option>`).join('');
  document.getElementById('custo-tipo').value = custo.tipo;
  document.getElementById('custo-valor').value = custo.valor;
  document.getElementById('custo-data').value = custo.data;
  document.getElementById('custo-descricao').value = custo.descricao || '';
  document.getElementById('custo-nome-beneficiario').value = custo.nome_beneficiario || '';
  document.getElementById('custo-chave-pix').value = custo.chave_pix || '';
  document.getElementById('campo-comprovante').hidden = false;
  document.getElementById('campo-anexos-existentes').hidden = false;
  renderizarListaAnexosExistentes(custo.anexos || []);
  document.getElementById('custo-modal-erro').classList.remove('visible');

  if (colaboradoresCustoCache.length === 0) {
    colaboradoresCustoCache = await Shell.chamarApi('/colaboradores-dados');
  }
  if (clientesCustoCache.length === 0) {
    clientesCustoCache = await Shell.chamarApi('/clientes-dados');
  }
  if (freelancersCustoCache.length === 0) {
    freelancersCustoCache = await Shell.chamarApi('/freelancers-dados');
  }

  // campos especificos de diaria - precisam ser preenchidos com o que ja estava salvo,
  // senao a edicao "esquece" a cobertura e acaba salvando o beneficiario errado
  document.getElementById('custo-colaborador-busca').value = custo.colaborador_nome || '';
  document.getElementById('custo-colaborador-id').value = custo.colaborador_id || '';
  document.getElementById('custo-cliente-busca').value = custo.cliente_nome || '';
  document.getElementById('custo-cliente-id').value = custo.cliente_id || '';
  document.getElementById('custo-cobertura-busca').value = custo.cobertura_colaborador_nome || '';
  document.getElementById('custo-cobertura-id').value = custo.cobertura_colaborador_id || '';
  document.getElementById('custo-status').innerHTML =
    '<option value="">Selecione...</option>' + STATUS_DIARIA_CACHE.map((s) => `<option value="${s.chave}">${s.label}</option>`).join('');
  document.getElementById('custo-status').value = custo.status_diaria || '';

  alternarCamposPorTipo();
  document.getElementById('novo-custo-modal-overlay').hidden = false;
}

function fecharModalCusto() {
  document.getElementById('novo-custo-modal-overlay').hidden = true;
}

// Foto da camera do celular passa facil de 1MB (limite padrao do nginx) e era
// recusada antes de chegar no backend. Reduz a imagem para no maximo 1600px
// em JPEG antes de enviar; PDF e imagem pequena vao como estao.
const LADO_MAXIMO_FOTO = 1600;
const TAMANHO_PARA_COMPRIMIR = 700 * 1024;

function carregarImagem(arquivo) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(arquivo);
    const imagem = new Image();
    imagem.onload = () => {
      URL.revokeObjectURL(url);
      resolve(imagem);
    };
    imagem.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('imagem invalida'));
    };
    imagem.src = url;
  });
}

async function comprimirFoto(arquivo) {
  const ehImagem = (arquivo.type || '').startsWith('image/') || /\.(jpe?g|png|heic|heif)$/i.test(arquivo.name || '');
  if (!ehImagem || arquivo.size <= TAMANHO_PARA_COMPRIMIR) return arquivo;

  try {
    const imagem = await carregarImagem(arquivo);
    const escala = Math.min(1, LADO_MAXIMO_FOTO / Math.max(imagem.naturalWidth, imagem.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(imagem.naturalWidth * escala);
    canvas.height = Math.round(imagem.naturalHeight * escala);
    canvas.getContext('2d').drawImage(imagem, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.8));
    if (!blob) return arquivo;
    const nomeBase = (arquivo.name || 'foto').replace(/\.[^.]*$/, '') || 'foto';
    return new File([blob], `${nomeBase}.jpg`, { type: 'image/jpeg' });
  } catch (_) {
    return arquivo; // nao conseguiu ler (ex.: formato nao suportado) - manda o original
  }
}

async function prepararArquivos(listaArquivos) {
  return Promise.all(Array.from(listaArquivos).map(comprimirFoto));
}

async function enviarFormData(caminho, formData) {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return null;

  const resposta = await fetch(caminho, {
    method: 'POST',
    headers: { Authorization: `Bearer ${autenticacao.access_token}` },
    body: formData,
  });

  if (resposta.status === 401) {
    Shell.sair();
    return null;
  }
  if (resposta.status === 413) {
    const erro = new Error(`Falha ao chamar ${caminho}`);
    erro.detalhe = 'Arquivo grande demais para enviar. Tente uma foto menor ou um PDF.';
    throw erro;
  }
  if (!resposta.ok) {
    const erro = new Error(`Falha ao chamar ${caminho}`);
    try {
      erro.detalhe = (await resposta.json()).detail;
    } catch (_) {
      // sem corpo JSON, sem problema
    }
    throw erro;
  }
  return resposta.json();
}

async function salvarCusto(evento) {
  evento.preventDefault();
  const erroBox = document.getElementById('custo-modal-erro');
  const botao = document.getElementById('custo-modal-enviar');
  erroBox.classList.remove('visible');

  const ehDiaria = document.getElementById('custo-tipo').value === 'diaria';
  if (ehDiaria) {
    const temAlgumNomeDeCobertura = document.getElementById('custo-cobertura-busca').value.trim() !== '';
    if (!temAlgumNomeDeCobertura) {
      erroBox.textContent = 'Informe quem foi cobrir (escolha da lista, ou digite o nome se for freelancer/terceirizado).';
      erroBox.classList.add('visible');
      return;
    }
  }

  botao.disabled = true;
  botao.textContent = 'Salvando...';

  try {
    if (custoIdEmEdicao) {
      const ehDiariaNaEdicao = document.getElementById('custo-tipo').value === 'diaria';
      const nomeCobertura = document.getElementById('custo-cobertura-busca').value;
      const corpo = {
        tipo: document.getElementById('custo-tipo').value,
        valor: Number(document.getElementById('custo-valor').value),
        data: document.getElementById('custo-data').value,
        descricao: document.getElementById('custo-descricao').value || null,
        nome_beneficiario: ehDiariaNaEdicao
          ? (nomeCobertura || null)
          : (document.getElementById('custo-nome-beneficiario').value || null),
        chave_pix: document.getElementById('custo-chave-pix').value || null,
      };
      await Shell.chamarApi(`/custos-diarios-dados/${custoIdEmEdicao}`, { method: 'PATCH', body: corpo });

      const novosArquivos = document.getElementById('custo-comprovante').files;
      if (novosArquivos.length > 0) {
        const formDataAnexos = new FormData();
        (await prepararArquivos(novosArquivos)).forEach((arquivo) => formDataAnexos.append('arquivos', arquivo));
        await enviarFormData(`/custos-diarios-dados/${custoIdEmEdicao}/anexos`, formDataAnexos);
      }
    } else {
      const ehDiariaNaCriacao = document.getElementById('custo-tipo').value === 'diaria';
      const coberturaId = document.getElementById('custo-cobertura-id').value;
      const freelancerId = document.getElementById('custo-freelancer-id').value;
      const nomeCoberturaDigitado = document.getElementById('custo-cobertura-busca').value;

      const formData = new FormData();
      formData.append('tipo', document.getElementById('custo-tipo').value);
      formData.append('valor', document.getElementById('custo-valor').value);
      formData.append('data_custo', document.getElementById('custo-data').value);
      formData.append('descricao', document.getElementById('custo-descricao').value || '');
      formData.append(
        'nome_beneficiario',
        ehDiariaNaCriacao
          ? (coberturaId || freelancerId ? '' : nomeCoberturaDigitado) // se selecionou da lista (colaborador ou freelancer), o backend preenche automatico; senao, manda o nome digitado (freelancer novo)
          : document.getElementById('custo-nome-beneficiario').value || ''
      );
      formData.append('chave_pix', document.getElementById('custo-chave-pix').value || '');
      if (ehDiariaNaCriacao) {
        const colaboradorId = document.getElementById('custo-colaborador-id').value;
        const clienteId = document.getElementById('custo-cliente-id').value;
        const statusValor = document.getElementById('custo-status').value;
        if (colaboradorId) formData.append('colaborador_id', colaboradorId);
        if (clienteId) formData.append('cliente_id', clienteId);
        if (coberturaId) formData.append('cobertura_colaborador_id', coberturaId);
        if (freelancerId) formData.append('freelancer_id', freelancerId);
        if (statusValor) formData.append('status_diaria', statusValor);
      }
      const arquivos = document.getElementById('custo-comprovante').files;
      (await prepararArquivos(arquivos)).forEach((arquivo) => formData.append('comprovantes', arquivo));
      await enviarFormData('/custos-diarios-dados', formData);
    }
    fecharModalCusto();
    carregarCustos();
  } catch (erro) {
    erroBox.textContent = erro.detalhe || 'Não foi possível salvar agora.';
    erroBox.classList.add('visible');
  } finally {
    botao.disabled = false;
    botao.textContent = 'Salvar';
  }
}

async function excluirCusto(custoId) {
  if (!confirm('Excluir esse custo lançado?')) return;
  try {
    await Shell.chamarApi(`/custos-diarios-dados/${custoId}`, { method: 'DELETE' });
    carregarCustos();
  } catch (erro) {
    alert('Não foi possível excluir agora.');
  }
}

async function alternarReembolso(custoId, estadoAtual) {
  try {
    await Shell.chamarApi(`/custos-diarios-dados/${custoId}`, {
      method: 'PATCH',
      body: { reembolsado: estadoAtual !== 'true' },
    });
    carregarCustos();
  } catch (erro) {
    alert('Não foi possível atualizar agora.');
  }
}

async function testarEnvioEmail() {
  const botao = document.getElementById('btn-testar-email-custos');
  const resultadoBox = document.getElementById('resultado-teste-email');
  botao.disabled = true;
  botao.textContent = 'Enviando...';
  resultadoBox.innerHTML = '';

  try {
    const resultado = await Shell.chamarApi('/custos-diarios-dados/testar-email', { method: 'POST' });
    if (resultado.enviado) {
      resultadoBox.innerHTML = `<div class="error-message visible" style="background: rgba(92,184,138,0.12); color: var(--success); border-color: rgba(92,184,138,0.3);">
        E-mail enviado para ${resultado.destinatarios.join(', ')} com ${resultado.total} custo(s), totalizando ${formatarMoeda(resultado.valor_total)}.
      </div>`;
    } else {
      resultadoBox.innerHTML = `<div class="error-message visible">${resultado.motivo}</div>`;
    }
  } catch (erro) {
    resultadoBox.innerHTML = `<div class="error-message visible">${erro.detalhe || 'Não foi possível enviar agora.'}</div>`;
  } finally {
    botao.disabled = false;
    botao.textContent = 'Testar envio de e-mail';
  }
}

async function iniciar() {
  const tiposResposta = await Shell.chamarApi('/custos-diarios-dados-tipos');
  if (tiposResposta === null) return;
  TIPOS_CUSTO = tiposResposta.tipos;
  STATUS_DIARIA_CACHE = tiposResposta.status_diaria || [];

  if (auth.papel === 'escritorio') {
    document.getElementById('btn-testar-email-custos').hidden = false;
  }

  await carregarCustos();
}

document.getElementById('lista-custos').addEventListener('click', async (evento) => {
  const linkComprovante = evento.target.closest('.link-comprovante');
  if (linkComprovante) {
    evento.preventDefault();
    verComprovante(linkComprovante.dataset.custoId);
    return;
  }
  const linkAnexo = evento.target.closest('.link-anexo');
  if (linkAnexo) {
    evento.preventDefault();
    verAnexo(linkAnexo.dataset.anexoId);
    return;
  }
  const botaoExcluir = evento.target.closest('.btn-custo-excluir');
  if (botaoExcluir) {
    excluirCusto(botaoExcluir.dataset.custoId);
    return;
  }
  const botaoReembolso = evento.target.closest('.btn-toggle-reembolso');
  if (botaoReembolso) {
    alternarReembolso(botaoReembolso.dataset.custoId, botaoReembolso.dataset.atual);
    return;
  }
  const botaoEditar = evento.target.closest('.btn-custo-editar');
  if (botaoEditar) {
    const custos = await Shell.chamarApi('/custos-diarios-dados');
    const custo = custos.find((c) => c.id === Number(botaoEditar.dataset.custoId));
    if (custo) abrirModalEditarCusto(custo.id, custo);
  }
});

montarModalNovoCusto();
document.getElementById('btn-novo-custo').addEventListener('click', abrirModalNovoCusto);
document.getElementById('btn-testar-email-custos').addEventListener('click', testarEnvioEmail);

iniciar();
