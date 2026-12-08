const auth = Shell.montar('proposta-comercial', 'Proposta Comercial');

let config = null;
let propostasCache = [];
let tabelaPrecosCache = [];
let clientesCache = [];
let propostaEmEdicao = null; // {id, numero} ou null (nova)
let linhas = []; // estado das linhas de valores do editor
let ultimoCalculo = null;
let temporizadorCalculo = null;
let tabelaPrecoEmEdicao = null;

// ---------- utilidades ----------

function escaparHtml(texto) {
  return String(texto ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatarMoeda(valor) {
  return (valor || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function formatarData(iso) {
  if (!iso) return '—';
  const [ano, mes, dia] = iso.slice(0, 10).split('-');
  return `${dia}/${mes}/${ano}`;
}

function numeroOuNulo(valor) {
  if (valor === '' || valor === null || valor === undefined) return null;
  const n = Number(String(valor).replace(',', '.'));
  return Number.isFinite(n) ? n : null;
}

function labelStatus(chave) {
  return (config.status.find((s) => s.chave === chave) || {}).label || chave;
}

async function abrirPdf(propostaId, janela) {
  const autenticacao = Shell.autenticacao();
  if (!autenticacao) return;
  const destino = janela || window.open('', '_blank');
  try {
    const resposta = await fetch(`/propostas-dados/${propostaId}/pdf`, {
      headers: { Authorization: `Bearer ${autenticacao.access_token}` },
    });
    if (resposta.status === 401) {
      if (destino) destino.close();
      Shell.sair();
      return;
    }
    if (!resposta.ok) throw new Error('Falha ao gerar o PDF');
    const url = URL.createObjectURL(await resposta.blob());
    if (destino) {
      destino.location.href = url;
    } else {
      window.location.href = url;
    }
  } catch (erro) {
    if (destino) destino.close();
    alert('Não foi possível gerar o PDF agora.');
  }
}

// ---------- abas ----------

function trocarAba(aba) {
  document.querySelectorAll('#prop-abas .tab-relatorio').forEach((b) => b.classList.toggle('ativa', b.dataset.aba === aba));
  document.getElementById('prop-aba-propostas').hidden = aba !== 'propostas';
  document.getElementById('prop-aba-tabela').hidden = aba !== 'tabela';
  if (aba === 'tabela') carregarTabelaPrecos();
}

// ---------- lista de propostas ----------

async function carregarPropostas() {
  const params = new URLSearchParams();
  const busca = document.getElementById('prop-busca').value.trim();
  const status = document.getElementById('prop-filtro-status').value;
  if (busca) params.set('busca', busca);
  if (status) params.set('status_filtro', status);
  try {
    const dados = await Shell.chamarApi(`/propostas-dados?${params.toString()}`);
    if (dados === null) return;
    propostasCache = dados.propostas;
    renderizarKpis(dados.totais_por_status);
    renderizarLista();
  } catch (erro) {
    document.getElementById('prop-lista').innerHTML =
      `<div class="empty-state">${escaparHtml(erro.detalhe || 'Não foi possível carregar as propostas.')}</div>`;
  }
}

function renderizarKpis(totais) {
  document.getElementById('prop-kpis').innerHTML = config.status
    .map((s) => {
      const t = totais[s.chave] || { quantidade: 0, valor: 0 };
      return `
        <div class="kpi-card">
          <div class="label">${escaparHtml(s.label)}</div>
          <div class="value">${t.quantidade}</div>
          <div class="prop-kpi-valor">${formatarMoeda(t.valor)} /mês</div>
        </div>`;
    })
    .join('');
}

function renderizarLista() {
  const container = document.getElementById('prop-lista');
  if (propostasCache.length === 0) {
    container.innerHTML = '<div class="empty-state">Nenhuma proposta ainda. Clique em "+ Nova proposta" para começar.</div>';
    return;
  }
  const opcoesStatus = (atual) =>
    config.status.map((s) => `<option value="${s.chave}"${s.chave === atual ? ' selected' : ''}>${escaparHtml(s.label)}</option>`).join('');
  container.innerHTML = `
    <div class="table-scroll-wrapper"><table class="table-list">
      <thead><tr><th>Nº</th><th>Cliente</th><th>Destinatário</th><th>Emissão</th><th>Itens</th><th>Valor mensal</th><th>Situação</th><th></th></tr></thead>
      <tbody>
        ${propostasCache
          .map(
            (p) => `
          <tr>
            <td><strong>${escaparHtml(p.numero)}</strong></td>
            <td>${escaparHtml(p.cliente_nome)}</td>
            <td>${escaparHtml(p.destinatario || '—')}</td>
            <td>${formatarData(p.data_emissao)}</td>
            <td class="prop-resumo-itens" title="${escaparHtml(p.resumo_itens)}">${escaparHtml(p.resumo_itens)}</td>
            <td><strong>${formatarMoeda(p.valor_total)}</strong></td>
            <td><select class="prop-status-select prop-status-${p.status}" data-id="${p.id}">${opcoesStatus(p.status)}</select></td>
            <td class="prop-acoes">
              <button class="btn-ghost prop-btn-mini" data-acao="editar" data-id="${p.id}">Editar</button>
              <button class="btn-ghost prop-btn-mini" data-acao="pdf" data-id="${p.id}">PDF</button>
              <button class="btn-ghost prop-btn-mini" data-acao="duplicar" data-id="${p.id}" title="Cria uma cópia como rascunho">Duplicar</button>
              <button class="btn-ghost prop-btn-mini prop-btn-perigo" data-acao="excluir" data-id="${p.id}">Excluir</button>
            </td>
          </tr>`
          )
          .join('')}
      </tbody>
    </table></div>`;
}

async function acaoNaLista(evento) {
  const botao = evento.target.closest('button[data-acao]');
  if (!botao) return;
  const id = Number(botao.dataset.id);
  const proposta = propostasCache.find((p) => p.id === id);
  try {
    if (botao.dataset.acao === 'editar') {
      await abrirEditor(id);
    } else if (botao.dataset.acao === 'pdf') {
      await abrirPdf(id);
    } else if (botao.dataset.acao === 'duplicar') {
      const copia = await Shell.chamarApi(`/propostas-dados/${id}/duplicar`, { method: 'POST' });
      if (copia) await abrirEditor(copia.id);
    } else if (botao.dataset.acao === 'excluir') {
      if (!confirm(`Excluir a proposta ${proposta.numero} (${proposta.cliente_nome})? Essa ação não pode ser desfeita.`)) return;
      await Shell.chamarApi(`/propostas-dados/${id}`, { method: 'DELETE' });
      carregarPropostas();
    }
  } catch (erro) {
    alert(erro.detalhe || 'Não foi possível concluir agora.');
  }
}

async function mudarStatusNaLista(evento) {
  const select = evento.target.closest('.prop-status-select');
  if (!select) return;
  try {
    await Shell.chamarApi(`/propostas-dados/${select.dataset.id}/status`, { method: 'PATCH', body: { status: select.value } });
    carregarPropostas();
  } catch (erro) {
    alert(erro.detalhe || 'Não foi possível mudar a situação agora.');
    carregarPropostas();
  }
}

// ---------- tabela de precos ----------

async function carregarTabelaPrecos() {
  try {
    const dados = await Shell.chamarApi('/propostas-dados/tabela-precos');
    if (dados === null) return;
    tabelaPrecosCache = dados;
    renderizarTabelaPrecos();
  } catch (erro) {
    document.getElementById('prop-tabela-precos').innerHTML = '<div class="empty-state">Não foi possível carregar a tabela.</div>';
  }
}

function renderizarTabelaPrecos() {
  const container = document.getElementById('prop-tabela-precos');
  if (tabelaPrecosCache.length === 0) {
    container.innerHTML = '<div class="empty-state">Nenhum preço cadastrado ainda. Cadastre acima os valores que vocês usam (ex: Aux. Serviços Gerais, 5x por semana, 6h, R$ 36,55 a hora).</div>';
    return;
  }
  container.innerHTML = `
    <div class="table-scroll-wrapper"><table class="table-list">
      <thead><tr><th>Função</th><th>Cálculo</th><th>Vezes/semana</th><th>Horas/dia</th><th>Valor</th><th>Observação</th><th></th></tr></thead>
      <tbody>
        ${tabelaPrecosCache
          .map(
            (t) => `
          <tr>
            <td><strong>${escaparHtml(t.funcao)}</strong></td>
            <td>${t.modo_calculo === 'posto' ? 'Posto (hora)' : 'Por visita'}</td>
            <td>${t.vezes_por_semana}x</td>
            <td>${t.horas_por_dia ? `${String(t.horas_por_dia).replace('.', ',')}h` : 'Qualquer'}</td>
            <td><strong>${formatarMoeda(t.valor)}</strong> ${t.modo_calculo === 'posto' ? '/hora' : '/visita'}</td>
            <td>${escaparHtml(t.observacao || '')}</td>
            <td class="prop-acoes">
              <button class="btn-ghost prop-btn-mini" data-acao-tp="editar" data-id="${t.id}">Editar</button>
              <button class="btn-ghost prop-btn-mini prop-btn-perigo" data-acao-tp="excluir" data-id="${t.id}">Excluir</button>
            </td>
          </tr>`
          )
          .join('')}
      </tbody>
    </table></div>`;
}

function atualizarRotuloValorTabela() {
  document.getElementById('tp-valor-label').textContent =
    document.getElementById('tp-modo').value === 'posto' ? 'Valor da hora (R$)' : 'Valor por visita (R$)';
}

function limparFormTabela() {
  tabelaPrecoEmEdicao = null;
  document.getElementById('prop-form-tabela').reset();
  document.getElementById('tp-vezes').value = 5;
  document.getElementById('tp-salvar').textContent = 'Adicionar preço';
  document.getElementById('tp-cancelar').hidden = true;
  document.getElementById('tp-erro').classList.remove('visible');
  atualizarRotuloValorTabela();
}

async function salvarTabelaPreco(evento) {
  evento.preventDefault();
  const erro = document.getElementById('tp-erro');
  erro.classList.remove('visible');
  const corpo = {
    funcao: document.getElementById('tp-funcao').value.trim(),
    modo_calculo: document.getElementById('tp-modo').value,
    vezes_por_semana: Number(document.getElementById('tp-vezes').value),
    horas_por_dia: numeroOuNulo(document.getElementById('tp-horas').value),
    valor: numeroOuNulo(document.getElementById('tp-valor').value),
    observacao: document.getElementById('tp-obs').value.trim() || null,
  };
  try {
    if (tabelaPrecoEmEdicao) {
      await Shell.chamarApi(`/propostas-dados/tabela-precos/${tabelaPrecoEmEdicao}`, { method: 'PUT', body: corpo });
    } else {
      await Shell.chamarApi('/propostas-dados/tabela-precos', { method: 'POST', body: corpo });
    }
    limparFormTabela();
    carregarTabelaPrecos();
    adicionarFuncaoNaLista(corpo.funcao);
  } catch (e) {
    erro.textContent = e.detalhe || 'Não foi possível salvar o preço.';
    erro.classList.add('visible');
  }
}

async function acaoNaTabelaPrecos(evento) {
  const botao = evento.target.closest('button[data-acao-tp]');
  if (!botao) return;
  const linha = tabelaPrecosCache.find((t) => t.id === Number(botao.dataset.id));
  if (botao.dataset.acaoTp === 'editar') {
    tabelaPrecoEmEdicao = linha.id;
    document.getElementById('tp-funcao').value = linha.funcao;
    document.getElementById('tp-modo').value = linha.modo_calculo;
    document.getElementById('tp-vezes').value = linha.vezes_por_semana;
    document.getElementById('tp-horas').value = linha.horas_por_dia ?? '';
    document.getElementById('tp-valor').value = linha.valor;
    document.getElementById('tp-obs').value = linha.observacao || '';
    document.getElementById('tp-salvar').textContent = 'Salvar alteração';
    document.getElementById('tp-cancelar').hidden = false;
    atualizarRotuloValorTabela();
    document.getElementById('prop-form-tabela').scrollIntoView({ behavior: 'smooth' });
  } else if (botao.dataset.acaoTp === 'excluir') {
    if (!confirm(`Excluir o preço de ${linha.funcao} (${linha.vezes_por_semana}x por semana)?`)) return;
    try {
      await Shell.chamarApi(`/propostas-dados/tabela-precos/${linha.id}`, { method: 'DELETE' });
      carregarTabelaPrecos();
    } catch (e) {
      alert(e.detalhe || 'Não foi possível excluir agora.');
    }
  }
}

function adicionarFuncaoNaLista(funcao) {
  if (!funcao || config.funcoes.some((f) => f.toLowerCase() === funcao.toLowerCase())) return;
  config.funcoes.push(funcao);
  preencherDatalists();
}

function preencherDatalists() {
  document.getElementById('prop-lista-funcoes').innerHTML = config.funcoes.map((f) => `<option value="${escaparHtml(f)}">`).join('');
  document.getElementById('prop-lista-grupos').innerHTML = config.grupos.map((g) => `<option value="${escaparHtml(g)}">`).join('');
}

// ---------- editor: linhas de valores ----------

const ATALHOS_FREQUENCIA = [
  { label: 'Seg a sex', dias: ['seg', 'ter', 'qua', 'qui', 'sex'] },
  { label: 'Seg a sáb', dias: ['seg', 'ter', 'qua', 'qui', 'sex', 'sab'] },
  { label: 'Seg, qua, sex', dias: ['seg', 'qua', 'sex'] },
  { label: 'Ter e qui', dias: ['ter', 'qui'] },
  { label: '1x por semana', dias: [], vezes: 1 },
  { label: '2x por semana', dias: [], vezes: 2 },
];

function linhaVazia() {
  const ultima = linhas[linhas.length - 1];
  return {
    grupo: ultima ? ultima.grupo : 'Limpeza',
    quantidade: 1,
    funcao: '',
    modo_calculo: 'posto',
    dias_semana: ['seg', 'ter', 'qua', 'qui', 'sex'],
    vezes_por_semana: null,
    horas_por_dia: null,
    valor_hora: null,
    valor_visita: null,
    semanas_mes: config.semanas_mes_padrao,
    com_produtos: false,
    frequencia_texto: '',
    carga_horaria_texto: '',
    valor_manual: false,
    valor_mensal: null,
    _precoSugerido: true, // o preco veio da tabela (pode ser trocado automaticamente)
  };
}

function htmlLinha(l, i) {
  const diasHtml = config.dias_semana
    .map((d) => `<button type="button" class="prop-dia${l.dias_semana.includes(d.chave) ? ' ativo' : ''}" data-dia="${d.chave}">${escaparHtml(d.curto)}</button>`)
    .join('');
  const atalhosHtml = ATALHOS_FREQUENCIA.map((a, k) => `<button type="button" class="prop-atalho" data-atalho="${k}">${escaparHtml(a.label)}</button>`).join('');
  const modosHtml = config.modos_calculo
    .map((m) => `<option value="${m.chave}"${m.chave === l.modo_calculo ? ' selected' : ''}>${escaparHtml(m.label)}</option>`)
    .join('');
  const v = (x) => (x === null || x === undefined ? '' : escaparHtml(x));

  return `
    <div class="prop-linha" data-indice="${i}" data-modo="${l.modo_calculo}">
      <div class="prop-linha-topo">
        <strong>Linha ${i + 1}</strong>
        <div class="prop-linha-botoes">
          <button type="button" class="btn-ghost prop-btn-mini" data-linha-acao="subir" ${i === 0 ? 'disabled' : ''} title="Subir">↑</button>
          <button type="button" class="btn-ghost prop-btn-mini" data-linha-acao="descer" ${i === linhas.length - 1 ? 'disabled' : ''} title="Descer">↓</button>
          <button type="button" class="btn-ghost prop-btn-mini" data-linha-acao="duplicar">Duplicar</button>
          <button type="button" class="btn-ghost prop-btn-mini prop-btn-perigo" data-linha-acao="remover" ${linhas.length === 1 ? 'disabled' : ''}>Remover</button>
        </div>
      </div>

      <div class="prop-campos prop-campos-4">
        <div class="field">
          <label>Grupo (título da tabela)</label>
          <input type="text" data-campo="grupo" list="prop-lista-grupos" value="${v(l.grupo)}" maxlength="60">
        </div>
        <div class="field">
          <label>Quantidade</label>
          <input type="number" data-campo="quantidade" min="1" value="${v(l.quantidade)}">
        </div>
        <div class="field prop-campo-largo">
          <label>Função *</label>
          <input type="text" data-campo="funcao" list="prop-lista-funcoes" value="${v(l.funcao)}" maxlength="100" placeholder="Ex: Aux. Serviços Gerais">
        </div>
      </div>

      <div class="field">
        <label>Como calcular</label>
        <select data-campo="modo_calculo">${modosHtml}</select>
        <div class="prop-explicacao" data-explicacao>${escaparHtml((config.modos_calculo.find((m) => m.chave === l.modo_calculo) || {}).explicacao || '')}</div>
      </div>

      <div class="field">
        <label>Frequência</label>
        <div class="prop-dias">${diasHtml}</div>
        <div class="prop-atalhos">${atalhosHtml}</div>
        <div class="prop-vezes" ${l.dias_semana.length ? 'hidden' : ''}>
          Sem dias fixos: <input type="number" data-campo="vezes_por_semana" min="1" max="7" value="${v(l.vezes_por_semana)}"> vez(es) por semana
        </div>
      </div>

      <div class="prop-campos prop-campos-4">
        <div class="field">
          <label data-rotulo-horas>${l.modo_calculo === 'visita' ? 'Horas por visita' : 'Horas por dia'}</label>
          <input type="number" data-campo="horas_por_dia" min="0.5" max="24" step="0.5" value="${v(l.horas_por_dia)}">
        </div>
        <div class="field prop-so-posto">
          <label>Valor da hora (R$)</label>
          <input type="number" data-campo="valor_hora" min="0" step="0.01" value="${v(l.valor_hora)}">
        </div>
        <div class="field prop-so-visita">
          <label>Valor por visita (R$)</label>
          <input type="number" data-campo="valor_visita" min="0" step="0.01" value="${v(l.valor_visita)}">
        </div>
        <div class="field prop-so-fixo">
          <label>Valor mensal (R$) *</label>
          <input type="number" data-campo="valor_mensal_fixo" min="0" step="0.01" value="${l.modo_calculo === 'fixo' ? v(l.valor_mensal) : ''}">
        </div>
        <div class="field prop-nao-fixo">
          <label>Semanas no mês</label>
          <input type="number" data-campo="semanas_mes" min="1" max="5" step="0.01" value="${v(l.semanas_mes)}" title="Média de semanas no mês (52 ÷ 12 = 4,33)">
        </div>
      </div>
      <div class="prop-sugestao" data-sugestao></div>

      <label class="prop-check"><input type="checkbox" data-campo="com_produtos" ${l.com_produtos ? 'checked' : ''}> Com produtos de limpeza inclusos</label>

      <details class="prop-avancado">
        <summary>Personalizar o texto do PDF</summary>
        <div class="prop-campos prop-campos-2">
          <div class="field">
            <label>Texto da frequência</label>
            <input type="text" data-campo="frequencia_texto" maxlength="120" value="${v(l.frequencia_texto)}" placeholder="Automático">
          </div>
          <div class="field">
            <label>Texto da carga horária</label>
            <input type="text" data-campo="carga_horaria_texto" maxlength="120" value="${v(l.carga_horaria_texto)}" placeholder="Automático">
          </div>
        </div>
      </details>

      <div class="prop-resultado" data-resultado>
        <div class="prop-resultado-conta" data-conta>Preencha os campos para calcular.</div>
        <div class="prop-resultado-valor prop-nao-fixo">
          <label class="prop-check"><input type="checkbox" data-campo="valor_manual" ${l.valor_manual ? 'checked' : ''}> Ajustar o valor à mão</label>
          <div class="prop-ajuste" ${l.valor_manual ? '' : 'hidden'}>
            <input type="number" data-campo="valor_mensal" min="0" step="0.01" value="${l.valor_manual ? v(l.valor_mensal) : ''}">
            <span class="prop-arredondar">Arredondar para cima:
              <button type="button" class="prop-atalho" data-arredondar="10">R$ 10</button>
              <button type="button" class="prop-atalho" data-arredondar="50">R$ 50</button>
              <button type="button" class="prop-atalho" data-arredondar="100">R$ 100</button>
            </span>
          </div>
        </div>
        <div class="prop-resultado-final">No PDF: <strong data-valor-final>—</strong></div>
      </div>
    </div>`;
}

function renderizarLinhas() {
  document.getElementById('prop-linhas').innerHTML = linhas.map(htmlLinha).join('');
  recalcular(true);
}

function lerCampo(input) {
  const campo = input.dataset.campo;
  if (input.type === 'checkbox') return input.checked;
  if (['quantidade', 'vezes_por_semana', 'horas_por_dia', 'valor_hora', 'valor_visita', 'semanas_mes', 'valor_mensal', 'valor_mensal_fixo'].includes(campo)) {
    return numeroOuNulo(input.value);
  }
  return input.value;
}

function aoEditarLinha(evento) {
  const input = evento.target.closest('[data-campo]');
  if (!input) return;
  const card = input.closest('.prop-linha');
  const l = linhas[Number(card.dataset.indice)];
  const campo = input.dataset.campo;
  const valor = lerCampo(input);

  if (campo === 'valor_mensal_fixo') {
    l.valor_mensal = valor;
  } else {
    l[campo] = valor;
  }

  if (campo === 'valor_hora' || campo === 'valor_visita') l._precoSugerido = false;
  if (campo === 'modo_calculo') {
    card.dataset.modo = valor;
    card.querySelector('[data-explicacao]').textContent = (config.modos_calculo.find((m) => m.chave === valor) || {}).explicacao || '';
    card.querySelector('[data-rotulo-horas]').textContent = valor === 'visita' ? 'Horas por visita' : 'Horas por dia';
    if (valor === 'fixo') l.valor_manual = false;
  }
  if (campo === 'valor_manual') {
    card.querySelector('.prop-ajuste').hidden = !valor;
    if (valor && l.valor_mensal === null && ultimoCalculo && ultimoCalculo.itens[card.dataset.indice]?.ok) {
      l.valor_mensal = ultimoCalculo.itens[card.dataset.indice].valor_calculado;
      card.querySelector('[data-campo="valor_mensal"]').value = l.valor_mensal;
    }
  }
  if (['funcao', 'modo_calculo', 'vezes_por_semana', 'horas_por_dia'].includes(campo)) {
    sugerirPrecoDaLinha(Number(card.dataset.indice));
  }
  agendarCalculo();
}

function aoClicarNaLinha(evento) {
  const card = evento.target.closest('.prop-linha');
  if (!card) return;
  const indice = Number(card.dataset.indice);
  const l = linhas[indice];

  const dia = evento.target.closest('.prop-dia');
  if (dia) {
    const chave = dia.dataset.dia;
    l.dias_semana = l.dias_semana.includes(chave) ? l.dias_semana.filter((d) => d !== chave) : [...l.dias_semana, chave];
    dia.classList.toggle('ativo');
    card.querySelector('.prop-vezes').hidden = l.dias_semana.length > 0;
    sugerirPrecoDaLinha(indice);
    agendarCalculo();
    return;
  }

  const atalho = evento.target.closest('[data-atalho]');
  if (atalho) {
    const a = ATALHOS_FREQUENCIA[Number(atalho.dataset.atalho)];
    l.dias_semana = [...a.dias];
    if (a.vezes) l.vezes_por_semana = a.vezes;
    card.querySelectorAll('.prop-dia').forEach((b) => b.classList.toggle('ativo', l.dias_semana.includes(b.dataset.dia)));
    card.querySelector('.prop-vezes').hidden = l.dias_semana.length > 0;
    card.querySelector('[data-campo="vezes_por_semana"]').value = l.vezes_por_semana ?? '';
    sugerirPrecoDaLinha(indice);
    agendarCalculo();
    return;
  }

  const arredondar = evento.target.closest('[data-arredondar]');
  if (arredondar) {
    const calculado = ultimoCalculo?.itens[indice]?.valor_calculado;
    if (!calculado) return;
    const passo = Number(arredondar.dataset.arredondar);
    l.valor_mensal = Math.ceil(calculado / passo) * passo;
    card.querySelector('[data-campo="valor_mensal"]').value = l.valor_mensal;
    agendarCalculo();
    return;
  }

  const usarSugestao = evento.target.closest('[data-usar-sugestao]');
  if (usarSugestao) {
    const valor = Number(usarSugestao.dataset.usarSugestao);
    const campo = l.modo_calculo === 'visita' ? 'valor_visita' : 'valor_hora';
    l[campo] = valor;
    l._precoSugerido = true;
    card.querySelector(`[data-campo="${campo}"]`).value = valor;
    agendarCalculo();
    return;
  }

  const acao = evento.target.closest('[data-linha-acao]');
  if (acao) {
    const tipo = acao.dataset.linhaAcao;
    if (tipo === 'remover' && linhas.length > 1) linhas.splice(indice, 1);
    if (tipo === 'duplicar') linhas.splice(indice + 1, 0, { ...JSON.parse(JSON.stringify(l)) });
    if (tipo === 'subir' && indice > 0) [linhas[indice - 1], linhas[indice]] = [linhas[indice], linhas[indice - 1]];
    if (tipo === 'descer' && indice < linhas.length - 1) [linhas[indice + 1], linhas[indice]] = [linhas[indice], linhas[indice + 1]];
    renderizarLinhas();
  }
}

// Sugere o preco pela tabela de precos: preenche sozinho se o campo esta vazio
// ou se o valor atual tambem veio da tabela; senao so mostra a sugestao.
const temporizadoresSugestao = {};
function sugerirPrecoDaLinha(indice) {
  clearTimeout(temporizadoresSugestao[indice]);
  temporizadoresSugestao[indice] = setTimeout(async () => {
    const l = linhas[indice];
    const card = document.querySelector(`.prop-linha[data-indice="${indice}"]`);
    if (!l || !card) return;
    const caixa = card.querySelector('[data-sugestao]');
    const vezes = l.dias_semana.length || l.vezes_por_semana || 0;
    if (l.modo_calculo === 'fixo' || !l.funcao.trim() || !vezes) {
      caixa.innerHTML = '';
      return;
    }
    const params = new URLSearchParams({ funcao: l.funcao.trim(), modo_calculo: l.modo_calculo, vezes_por_semana: vezes });
    if (l.horas_por_dia) params.set('horas_por_dia', l.horas_por_dia);
    try {
      const s = await Shell.chamarApi(`/propostas-dados/sugerir-preco?${params.toString()}`);
      if (!s || !s.encontrado) {
        caixa.innerHTML = '<span class="prop-sugestao-vazia">Sem preço na tabela para essa função/cálculo. Digite o valor (e, se quiser, cadastre na aba "Tabela de preços").</span>';
        return;
      }
      const r = s.referencia;
      const unidade = l.modo_calculo === 'visita' ? '/visita' : '/hora';
      const descricao = `${r.vezes_por_semana}x por semana${r.horas_por_dia ? `, ${String(r.horas_por_dia).replace('.', ',')}h` : ''}`;
      const campo = l.modo_calculo === 'visita' ? 'valor_visita' : 'valor_hora';
      if (l[campo] === null || l._precoSugerido) {
        l[campo] = s.valor;
        l._precoSugerido = true;
        card.querySelector(`[data-campo="${campo}"]`).value = s.valor;
        agendarCalculo();
      }
      caixa.innerHTML = `
        <span>Tabela de preços: <strong>${formatarMoeda(s.valor)}${unidade}</strong> (${escaparHtml(descricao)})${s.exata ? '' : ' — <em>frequência mais próxima, confira</em>'}</span>
        ${l[campo] !== s.valor ? `<button type="button" class="prop-atalho" data-usar-sugestao="${s.valor}">Usar este preço</button>` : ''}`;
    } catch (e) {
      caixa.innerHTML = '';
    }
  }, 350);
}

function itemParaEnvio(l) {
  return {
    grupo: l.grupo,
    quantidade: l.quantidade,
    funcao: l.funcao,
    modo_calculo: l.modo_calculo,
    dias_semana: l.dias_semana,
    vezes_por_semana: l.dias_semana.length ? null : l.vezes_por_semana,
    horas_por_dia: l.horas_por_dia,
    valor_hora: l.valor_hora,
    valor_visita: l.valor_visita,
    semanas_mes: l.semanas_mes,
    com_produtos: l.com_produtos,
    frequencia_texto: l.frequencia_texto || null,
    carga_horaria_texto: l.carga_horaria_texto || null,
    valor_manual: l.modo_calculo !== 'fixo' && l.valor_manual,
    valor_mensal: l.modo_calculo === 'fixo' || l.valor_manual ? l.valor_mensal : null,
  };
}

function agendarCalculo() {
  clearTimeout(temporizadorCalculo);
  temporizadorCalculo = setTimeout(() => recalcular(false), 300);
}

async function recalcular(primeiraVez) {
  try {
    const resultado = await Shell.chamarApi('/propostas-dados/calcular', {
      method: 'POST',
      body: { itens: linhas.map(itemParaEnvio) },
    });
    if (!resultado) return;
    ultimoCalculo = resultado;
    mostrarCalculo(resultado);
    if (primeiraVez) linhas.forEach((_, i) => sugerirPrecoDaLinha(i));
  } catch (e) {
    // previa e so ajuda: se falhar, o salvar mostra o erro de verdade
  }
}

function mostrarCalculo(resultado) {
  resultado.itens.forEach((item, i) => {
    const card = document.querySelector(`.prop-linha[data-indice="${i}"]`);
    if (!card) return;
    const conta = card.querySelector('[data-conta]');
    const final = card.querySelector('[data-valor-final]');
    if (!item.ok) {
      conta.innerHTML = `<span class="prop-falta">${escaparHtml(item.erro)}</span>`;
      final.textContent = '—';
      return;
    }
    const detalhe = item.modo_calculo === 'fixo' ? '' : `<div>${escaparHtml(item.memoria_calculo)}</div><div>Calculado: <strong>${formatarMoeda(item.valor_calculado)}</strong></div>`;
    conta.innerHTML = `${detalhe}<div class="prop-textos-pdf">${escaparHtml(item.frequencia_exibida)} · ${escaparHtml(item.carga_horaria_exibida)}</div>`;
    final.textContent = formatarMoeda(item.valor_mensal) + (item.valor_manual ? ' (ajustado)' : '');
    card.querySelector('[data-campo="frequencia_texto"]').placeholder = `Automático: ${item.frequencia_automatica}`;
    card.querySelector('[data-campo="carga_horaria_texto"]').placeholder = `Automático: ${item.carga_horaria_automatica}`;
  });

  document.getElementById('prop-resumo-total').textContent = formatarMoeda(resultado.valor_total);
  document.getElementById('prop-resumo-linhas').innerHTML = resultado.itens
    .map((item, i) => {
      const nome = linhas[i].funcao || `Linha ${i + 1}`;
      return `<div class="prop-resumo-linha"><span>${linhas[i].quantidade || 0}× ${escaparHtml(nome)}</span><strong>${item.ok ? formatarMoeda(item.valor_mensal) : '—'}</strong></div>`;
    })
    .join('');
}

// ---------- editor: abrir / salvar ----------

function mostrarTela(tela) {
  document.getElementById('prop-tela-lista').hidden = tela !== 'lista';
  document.getElementById('prop-tela-editor').hidden = tela !== 'editor';
  window.scrollTo(0, 0);
}

function preencherCabecalhoEditor() {
  document.getElementById('prop-editor-titulo').textContent = propostaEmEdicao ? 'Editar proposta' : 'Nova proposta';
  document.getElementById('prop-editor-numero').textContent = propostaEmEdicao ? `Nº ${propostaEmEdicao.numero}` : '';
}

async function garantirClientes() {
  if (clientesCache.length) return;
  try {
    clientesCache = (await Shell.chamarApi('/clientes-dados')) || [];
  } catch (e) {
    clientesCache = [];
  }
  const select = document.getElementById('pe-cliente-existente');
  select.innerHTML =
    '<option value="">— Cliente novo / prospect —</option>' +
    clientesCache.map((c) => `<option value="${c.id}">${escaparHtml(c.nome)}</option>`).join('');
}

async function abrirEditor(propostaId) {
  await garantirClientes();
  document.getElementById('prop-editor-erro').classList.remove('visible');
  const p = config.padroes;
  let dados;
  if (propostaId) {
    dados = await Shell.chamarApi(`/propostas-dados/${propostaId}`);
    if (!dados) return;
    propostaEmEdicao = { id: dados.id, numero: dados.numero };
  } else {
    propostaEmEdicao = null;
    dados = {
      cliente_id: null, cliente_nome: '', destinatario: '', cidade_emissao: p.cidade_emissao,
      data_emissao: p.data_emissao, servico_subtitulo: p.servico_subtitulo, validade_dias: null,
      mes_reajuste: p.mes_reajuste, aviso_previo_dias: p.aviso_previo_dias, contato_nome: p.contato_nome,
      observacoes_proposta: '', anotacoes_internas: '', status: 'rascunho', itens: [],
    };
  }
  preencherCabecalhoEditor();
  document.getElementById('pe-cliente-existente').value = dados.cliente_id || '';
  document.getElementById('pe-cliente-nome').value = dados.cliente_nome || '';
  document.getElementById('pe-destinatario').value = dados.destinatario || '';
  document.getElementById('pe-cidade').value = dados.cidade_emissao || '';
  document.getElementById('pe-data').value = dados.data_emissao || '';
  document.getElementById('pe-subtitulo').value = dados.servico_subtitulo || '';
  document.getElementById('pe-reajuste').value = dados.mes_reajuste;
  document.getElementById('pe-aviso').value = dados.aviso_previo_dias;
  document.getElementById('pe-validade').value = dados.validade_dias ?? '';
  document.getElementById('pe-observacoes').value = dados.observacoes_proposta || '';
  document.getElementById('pe-contato').value = dados.contato_nome || '';
  document.getElementById('pe-status').value = dados.status;
  document.getElementById('pe-anotacoes').value = dados.anotacoes_internas || '';

  linhas = dados.itens.length
    ? dados.itens.map((i) => ({
        grupo: i.grupo, quantidade: i.quantidade, funcao: i.funcao, modo_calculo: i.modo_calculo,
        dias_semana: i.dias_semana || [], vezes_por_semana: i.vezes_por_semana, horas_por_dia: i.horas_por_dia,
        valor_hora: i.valor_hora, valor_visita: i.valor_visita, semanas_mes: i.semanas_mes, com_produtos: i.com_produtos,
        frequencia_texto: i.frequencia_texto || '', carga_horaria_texto: i.carga_horaria_texto || '',
        valor_manual: i.valor_manual, valor_mensal: i.modo_calculo === 'fixo' || i.valor_manual ? i.valor_mensal : null,
        _precoSugerido: false, // proposta salva: nao troca preco sozinho
      }))
    : [linhaVazia()];
  renderizarLinhas();
  mostrarTela('editor');
}

function dadosDoEditor() {
  const clienteId = document.getElementById('pe-cliente-existente').value;
  return {
    cliente_id: clienteId ? Number(clienteId) : null,
    cliente_nome: document.getElementById('pe-cliente-nome').value.trim(),
    destinatario: document.getElementById('pe-destinatario').value.trim() || null,
    cidade_emissao: document.getElementById('pe-cidade').value.trim(),
    data_emissao: document.getElementById('pe-data').value,
    servico_subtitulo: document.getElementById('pe-subtitulo').value.trim(),
    validade_dias: numeroOuNulo(document.getElementById('pe-validade').value),
    mes_reajuste: document.getElementById('pe-reajuste').value,
    aviso_previo_dias: numeroOuNulo(document.getElementById('pe-aviso').value),
    contato_nome: document.getElementById('pe-contato').value.trim(),
    observacoes_proposta: document.getElementById('pe-observacoes').value.trim() || null,
    anotacoes_internas: document.getElementById('pe-anotacoes').value.trim() || null,
    status: document.getElementById('pe-status').value,
    itens: linhas.map(itemParaEnvio),
  };
}

async function salvarProposta(abrirPdfDepois) {
  const erro = document.getElementById('prop-editor-erro');
  erro.classList.remove('visible');
  const botoes = [document.getElementById('prop-btn-salvar'), document.getElementById('prop-btn-salvar-pdf')];
  botoes.forEach((b) => (b.disabled = true));
  // abre a aba ja no clique (senao o navegador bloqueia o pop-up depois do await)
  const janela = abrirPdfDepois ? window.open('', '_blank') : null;
  try {
    const corpo = dadosDoEditor();
    const salva = propostaEmEdicao
      ? await Shell.chamarApi(`/propostas-dados/${propostaEmEdicao.id}`, { method: 'PUT', body: corpo })
      : await Shell.chamarApi('/propostas-dados', { method: 'POST', body: corpo });
    if (!salva) return;
    propostaEmEdicao = { id: salva.id, numero: salva.numero };
    preencherCabecalhoEditor();
    salva.itens.forEach((i) => {
      adicionarFuncaoNaLista(i.funcao);
      if (!config.grupos.includes(i.grupo)) config.grupos.push(i.grupo);
    });
    preencherDatalists();
    if (abrirPdfDepois) {
      await abrirPdf(salva.id, janela);
    } else {
      erro.classList.remove('visible');
      const botao = document.getElementById('prop-btn-salvar');
      botao.textContent = 'Salvo ✓';
      setTimeout(() => (botao.textContent = 'Salvar proposta'), 1800);
    }
  } catch (e) {
    if (janela) janela.close();
    erro.textContent = e.detalhe || 'Não foi possível salvar a proposta.';
    erro.classList.add('visible');
  } finally {
    botoes.forEach((b) => (b.disabled = false));
  }
}

// ---------- inicio ----------

async function iniciar() {
  try {
    config = await Shell.chamarApi('/propostas-dados/config');
  } catch (erro) {
    document.getElementById('prop-lista').innerHTML =
      `<div class="empty-state">${escaparHtml(erro.status === 403 ? 'Esta área é restrita aos administradores.' : (erro.detalhe || 'Não foi possível carregar.'))}</div>`;
    document.getElementById('prop-btn-nova').hidden = true;
    return;
  }
  if (!config) return;

  document.getElementById('prop-filtro-status').innerHTML =
    '<option value="">Todas</option>' + config.status.map((s) => `<option value="${s.chave}">${escaparHtml(s.label)}</option>`).join('');
  document.getElementById('pe-status').innerHTML = config.status.map((s) => `<option value="${s.chave}">${escaparHtml(s.label)}</option>`).join('');
  document.getElementById('pe-reajuste').innerHTML = config.meses.map((m) => `<option value="${m}">${m}</option>`).join('');
  preencherDatalists();

  document.querySelectorAll('#prop-abas .tab-relatorio').forEach((b) => b.addEventListener('click', () => trocarAba(b.dataset.aba)));
  let temporizadorBusca = null;
  document.getElementById('prop-busca').addEventListener('input', () => {
    clearTimeout(temporizadorBusca);
    temporizadorBusca = setTimeout(carregarPropostas, 300);
  });
  document.getElementById('prop-filtro-status').addEventListener('change', carregarPropostas);
  document.getElementById('prop-lista').addEventListener('click', acaoNaLista);
  document.getElementById('prop-lista').addEventListener('change', mudarStatusNaLista);
  document.getElementById('prop-btn-nova').addEventListener('click', () => abrirEditor(null));

  document.getElementById('prop-form-tabela').addEventListener('submit', salvarTabelaPreco);
  document.getElementById('tp-modo').addEventListener('change', atualizarRotuloValorTabela);
  document.getElementById('tp-cancelar').addEventListener('click', limparFormTabela);
  document.getElementById('prop-tabela-precos').addEventListener('click', acaoNaTabelaPrecos);

  const containerLinhas = document.getElementById('prop-linhas');
  // 'input' tambem dispara para select e checkbox
  containerLinhas.addEventListener('input', aoEditarLinha);
  containerLinhas.addEventListener('click', aoClicarNaLinha);
  document.getElementById('prop-btn-add-linha').addEventListener('click', () => {
    linhas.push(linhaVazia());
    renderizarLinhas();
  });
  document.getElementById('pe-cliente-existente').addEventListener('change', (e) => {
    const cliente = clientesCache.find((c) => c.id === Number(e.target.value));
    if (cliente) document.getElementById('pe-cliente-nome').value = cliente.nome;
  });
  document.getElementById('prop-tela-editor').addEventListener('submit', (e) => {
    e.preventDefault();
    salvarProposta(false);
  });
  document.getElementById('prop-btn-salvar-pdf').addEventListener('click', () => salvarProposta(true));
  document.getElementById('prop-btn-voltar').addEventListener('click', () => {
    mostrarTela('lista');
    carregarPropostas();
  });

  limparFormTabela();
  carregarPropostas();

  // /proposta-comercial?id=N abre direto a proposta (link da tela de Solicitacoes de Proposta)
  const idNaUrl = Number(new URLSearchParams(window.location.search).get('id'));
  if (idNaUrl) abrirEditor(idNaUrl).catch(() => mostrarTela('lista'));
}

iniciar();
