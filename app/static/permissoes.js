const auth = Shell.montar('permissoes', 'Permissões');

function escaparHtml(texto) {
  const div = document.createElement('div');
  div.textContent = texto ?? '';
  return div.innerHTML.replace(/"/g, '&quot;');
}

let dadosAtuais = null;

function renderizarMatriz(dados) {
  dadosAtuais = dados;
  const container = document.getElementById('matriz-permissoes');

  const headerColunas = dados.modulos.map((m) => `<th>${m.label}</th>`).join('');

  const linhas = dados.usuarios
    .map((u) => {
      const celulas = dados.modulos
        .map((m) => {
          const info = u.permissoes[m.chave];
          const marcado = info.efetivo;
          const temOverride = info.tem_override;
          return `
            <td style="text-align: center;">
              <label class="toggle-switch">
                <input type="checkbox" data-usuario-id="${u.usuario_id}" data-modulo="${m.chave}" ${marcado ? 'checked' : ''}>
                <span class="toggle-slider"></span>
              </label>
              ${temOverride ? `<button type="button" class="btn-resetar-permissao" data-usuario-id="${u.usuario_id}" data-modulo="${m.chave}" title="Voltar ao padrão">↺</button>` : ''}
            </td>
          `;
        })
        .join('');

      return `
        <tr>
          <td>${escaparHtml(u.nome)}${u.super_admin ? ' <span class="badge-super-admin">admin</span>' : ''}</td>
          <td class="meta">${u.papel === 'escritorio' ? 'Escritório' : 'Supervisor'}</td>
          ${celulas}
          <td>
            <button type="button" class="btn-ghost btn-editar-acesso" data-usuario-id="${u.usuario_id}" data-nome="${escaparHtml(u.nome)}" data-email="${escaparHtml(u.email)}" style="padding: 5px 10px; font-size: 12px;">Editar acesso</button>
          </td>
        </tr>
      `;
    })
    .join('');

  container.innerHTML = `
    <div class="table-scroll-wrapper"><table class="table-list">
      <thead>
        <tr><th>Usuário</th><th>Papel</th>${headerColunas}<th>Acesso</th></tr>
      </thead>
      <tbody>${linhas}</tbody>
    </table></div>
  `;
}

async function carregarPermissoes() {
  const container = document.getElementById('matriz-permissoes');
  container.innerHTML = '<div class="loading-state">Carregando...</div>';
  try {
    const dados = await Shell.chamarApi('/admin/permissoes');
    if (dados === null) return;
    renderizarMatriz(dados);
  } catch (erro) {
    if (erro.status === 403) {
      container.innerHTML = '<div class="empty-state">Esta área é restrita aos administradores do sistema.</div>';
      return;
    }
    container.innerHTML = '<div class="empty-state">Não foi possível carregar as permissões agora.</div>';
  }
}

async function alternarPermissao(usuarioId, modulo, habilitado) {
  try {
    await Shell.chamarApi(`/admin/permissoes/${usuarioId}/${modulo}`, {
      method: 'PUT',
      body: { habilitado },
    });
    await carregarPermissoes();
  } catch (erro) {
    alert('Não foi possível salvar essa alteração agora.');
    await carregarPermissoes();
  }
}

async function resetarPermissao(usuarioId, modulo) {
  try {
    await Shell.chamarApi(`/admin/permissoes/${usuarioId}/${modulo}`, { method: 'DELETE' });
    await carregarPermissoes();
  } catch (erro) {
    alert('Não foi possível resetar agora.');
  }
}

// ---------- Editar acesso (e-mail / senha) ----------

function montarModalAcesso() {
  const html = `
    <div class="modal-overlay" id="acesso-modal-overlay" hidden>
      <div class="modal">
        <div class="modal-header">
          <h3 id="acesso-modal-titulo">Editar acesso</h3>
          <button class="modal-close" id="acesso-modal-fechar" aria-label="Fechar">&times;</button>
        </div>
        <form id="acesso-form">
          <div class="field">
            <label for="acesso-nome">Nome</label>
            <input type="text" id="acesso-nome" required>
          </div>
          <div class="field">
            <label for="acesso-email">E-mail de login</label>
            <input type="email" id="acesso-email" required>
          </div>
          <div class="field">
            <label for="acesso-nova-senha">Nova senha (deixe em branco pra não alterar)</label>
            <input type="password" id="acesso-nova-senha" minlength="8" autocomplete="new-password" placeholder="Pelo menos 8 caracteres, se quiser trocar">
          </div>
          <div class="field">
            <label for="acesso-confirmar-senha">Confirme a nova senha</label>
            <input type="password" id="acesso-confirmar-senha" minlength="8" autocomplete="new-password">
          </div>
          <div class="error-message" id="acesso-modal-erro"></div>
          <div class="error-message sucesso-message" id="acesso-modal-sucesso"></div>
          <button type="submit" class="btn-primary" id="acesso-modal-enviar">Salvar</button>
        </form>

        <div class="acesso-bloco">
          <h4>Link de redefinição de senha</h4>
          <p class="texto-ajuda" style="margin: 0;">
            Para quem esqueceu a senha: gere um link e envie para a pessoa (ex: pelo WhatsApp). Ela mesma cria a
            senha nova, sem você precisar saber. O link vale por 24 horas e funciona uma única vez.
          </p>
          <div class="error-message" id="link-redefinicao-erro" style="margin: 10px 0 0;"></div>
          <div id="link-redefinicao-resultado" hidden>
            <div class="link-redefinicao-caixa">
              <input type="text" id="link-redefinicao-url" readonly aria-label="Link de redefinição">
            </div>
            <div class="texto-ajuda" id="link-redefinicao-validade"></div>
            <div class="link-redefinicao-acoes">
              <button type="button" class="btn-ghost" id="btn-copiar-link">Copiar link</button>
              <a class="btn-ghost" id="btn-whatsapp-link" target="_blank" rel="noopener">Enviar pelo WhatsApp</a>
            </div>
          </div>
          <button type="button" class="btn-ghost" id="btn-gerar-link" style="margin-top: 10px;">Gerar link de redefinição</button>
        </div>
      </div>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);

  document.getElementById('acesso-modal-fechar').addEventListener('click', () => {
    document.getElementById('acesso-modal-overlay').hidden = true;
  });
  document.getElementById('acesso-modal-overlay').addEventListener('click', (evento) => {
    if (evento.target.id === 'acesso-modal-overlay') {
      document.getElementById('acesso-modal-overlay').hidden = true;
    }
  });
  document.getElementById('acesso-form').addEventListener('submit', salvarAcesso);
  document.getElementById('btn-gerar-link').addEventListener('click', gerarLinkRedefinicao);
  document.getElementById('btn-copiar-link').addEventListener('click', copiarLinkRedefinicao);
}

let nomeEmEdicaoAcesso = '';

async function gerarLinkRedefinicao() {
  const erroBox = document.getElementById('link-redefinicao-erro');
  const botao = document.getElementById('btn-gerar-link');
  erroBox.classList.remove('visible');
  const jaTinhaLink = !document.getElementById('link-redefinicao-resultado').hidden;
  if (jaTinhaLink && !confirm('Gerar um novo link? O link anterior deixa de funcionar.')) return;

  botao.disabled = true;
  botao.textContent = 'Gerando...';
  try {
    const resposta = await Shell.chamarApi(`/admin/usuarios/${usuarioIdEmEdicaoAcesso}/link-redefinicao`, { method: 'POST' });
    if (resposta === null) return;
    // o token vai no "#": o navegador nao manda essa parte pro servidor, entao ele nao fica em log
    const url = `${window.location.origin}/redefinir-senha#${resposta.token}`;
    document.getElementById('link-redefinicao-url').value = url;
    const validade = new Date(resposta.expira_em).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
    document.getElementById('link-redefinicao-validade').textContent = `Válido até ${validade}, uso único.`;
    const mensagem = `Olá, ${nomeEmEdicaoAcesso}! Use este link para criar uma nova senha no sistema de operações (vale por 24 horas e só pode ser usado uma vez):\n${url}`;
    document.getElementById('btn-whatsapp-link').href = `https://wa.me/?text=${encodeURIComponent(mensagem)}`;
    document.getElementById('link-redefinicao-resultado').hidden = false;
    document.getElementById('btn-copiar-link').textContent = 'Copiar link';
    botao.textContent = 'Gerar outro link';
  } catch (erro) {
    erroBox.textContent = erro.detalhe || 'Não foi possível gerar o link agora.';
    erroBox.classList.add('visible');
    botao.textContent = 'Gerar link de redefinição';
  } finally {
    botao.disabled = false;
  }
}

async function copiarLinkRedefinicao() {
  const campo = document.getElementById('link-redefinicao-url');
  const botao = document.getElementById('btn-copiar-link');
  try {
    await navigator.clipboard.writeText(campo.value);
  } catch (_) {
    campo.select();
    document.execCommand('copy');
  }
  botao.textContent = 'Copiado ✓';
}

let usuarioIdEmEdicaoAcesso = null;

function abrirModalAcesso(usuarioId, nome, email) {
  usuarioIdEmEdicaoAcesso = usuarioId;
  nomeEmEdicaoAcesso = nome;
  document.getElementById('acesso-modal-titulo').textContent = `Editar acesso · ${nome}`;
  document.getElementById('acesso-nome').value = nome;
  document.getElementById('acesso-email').value = email;
  document.getElementById('acesso-nova-senha').value = '';
  document.getElementById('acesso-confirmar-senha').value = '';
  document.getElementById('link-redefinicao-resultado').hidden = true;
  document.getElementById('link-redefinicao-url').value = '';
  document.getElementById('link-redefinicao-erro').classList.remove('visible');
  document.getElementById('btn-gerar-link').textContent = 'Gerar link de redefinição';
  document.getElementById('acesso-modal-erro').classList.remove('visible');
  document.getElementById('acesso-modal-sucesso').classList.remove('visible');
  document.getElementById('acesso-modal-overlay').hidden = false;
}

async function salvarAcesso(evento) {
  evento.preventDefault();
  const erroBox = document.getElementById('acesso-modal-erro');
  const sucessoBox = document.getElementById('acesso-modal-sucesso');
  const botao = document.getElementById('acesso-modal-enviar');
  erroBox.classList.remove('visible');
  sucessoBox.classList.remove('visible');

  const corpo = { nome: document.getElementById('acesso-nome').value, email: document.getElementById('acesso-email').value };
  const novaSenha = document.getElementById('acesso-nova-senha').value;
  const confirmarSenha = document.getElementById('acesso-confirmar-senha').value;
  if (novaSenha || confirmarSenha) {
    if (novaSenha.length < 8) {
      erroBox.textContent = 'A nova senha deve ter pelo menos 8 caracteres.';
      erroBox.classList.add('visible');
      return;
    }
    if (novaSenha !== confirmarSenha) {
      erroBox.textContent = 'A confirmação não confere com a nova senha.';
      erroBox.classList.add('visible');
      return;
    }
    corpo.nova_senha = novaSenha;
    corpo.confirmar_senha = confirmarSenha;
  }

  botao.disabled = true;
  botao.textContent = 'Salvando...';

  try {
    await Shell.chamarApi(`/admin/usuarios/${usuarioIdEmEdicaoAcesso}/acesso`, { method: 'PATCH', body: corpo });
    sucessoBox.textContent = novaSenha
      ? 'Dados e senha atualizados. A pessoa vai precisar entrar de novo com a senha nova.'
      : 'Dados atualizados com sucesso.';
    sucessoBox.classList.add('visible');
    document.getElementById('acesso-nova-senha').value = '';
    document.getElementById('acesso-confirmar-senha').value = '';
    await carregarPermissoes();
  } catch (erro) {
    erroBox.textContent = erro.detalhe || 'Não foi possível salvar agora.';
    erroBox.classList.add('visible');
  } finally {
    botao.disabled = false;
    botao.textContent = 'Salvar';
  }
}

document.getElementById('matriz-permissoes').addEventListener('change', (evento) => {
  const checkbox = evento.target.closest('input[type="checkbox"][data-usuario-id]');
  if (!checkbox) return;
  alternarPermissao(checkbox.dataset.usuarioId, checkbox.dataset.modulo, checkbox.checked);
});

document.getElementById('matriz-permissoes').addEventListener('click', (evento) => {
  const botaoReset = evento.target.closest('.btn-resetar-permissao');
  if (botaoReset) {
    resetarPermissao(botaoReset.dataset.usuarioId, botaoReset.dataset.modulo);
    return;
  }
  const botaoAcesso = evento.target.closest('.btn-editar-acesso');
  if (botaoAcesso) {
    abrirModalAcesso(botaoAcesso.dataset.usuarioId, botaoAcesso.dataset.nome, botaoAcesso.dataset.email);
  }
});

montarModalAcesso();
carregarPermissoes();
