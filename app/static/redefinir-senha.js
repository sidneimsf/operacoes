// Tela publica aberta pelo link que o administrador gera em Permissoes.
// O token vem depois do "#" (o navegador nao manda essa parte pro servidor,
// entao ele nao fica em log); assim que e lido, sai da barra de endereco.
const token = decodeURIComponent(window.location.hash.slice(1));
if (window.location.hash) {
  history.replaceState(null, '', window.location.pathname);
}

const telaCarregando = document.getElementById('redefinir-carregando');
const telaInvalido = document.getElementById('redefinir-invalido');
const form = document.getElementById('redefinir-form');
const telaSucesso = document.getElementById('redefinir-sucesso');
const erroBox = document.getElementById('redefinir-erro');
const botao = document.getElementById('redefinir-enviar');

function mostrar(tela) {
  [telaCarregando, telaInvalido, form, telaSucesso].forEach((t) => { t.hidden = t !== tela; });
}

function mostrarErro(mensagem) {
  erroBox.textContent = mensagem;
  erroBox.classList.add('visible');
}

async function postar(caminho, corpo) {
  const resposta = await fetch(caminho, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(corpo),
  });
  const dados = await resposta.json().catch(() => ({}));
  return { ok: resposta.ok, dados };
}

async function verificarLink() {
  if (!token) {
    mostrar(telaInvalido);
    return;
  }
  try {
    const { ok, dados } = await postar('/auth/redefinicao/verificar', { token });
    if (!ok) {
      if (dados.detail) document.getElementById('redefinir-invalido-texto').textContent = dados.detail;
      mostrar(telaInvalido);
      return;
    }
    document.getElementById('redefinir-nome').textContent = dados.nome;
    mostrar(form);
    document.getElementById('redefinir-nova').focus();
  } catch (erro) {
    document.getElementById('redefinir-invalido-texto').textContent = 'Sem conexão com o servidor. Verifique sua internet e abra o link de novo.';
    mostrar(telaInvalido);
  }
}

document.getElementById('redefinir-mostrar').addEventListener('change', (evento) => {
  const tipo = evento.target.checked ? 'text' : 'password';
  document.getElementById('redefinir-nova').type = tipo;
  document.getElementById('redefinir-confirmar').type = tipo;
});

form.addEventListener('submit', async (evento) => {
  evento.preventDefault();
  erroBox.classList.remove('visible');

  const novaSenha = document.getElementById('redefinir-nova').value;
  const confirmarSenha = document.getElementById('redefinir-confirmar').value;
  if (novaSenha.length < 8) {
    mostrarErro('A nova senha deve ter pelo menos 8 caracteres.');
    return;
  }
  if (novaSenha !== confirmarSenha) {
    mostrarErro('A confirmação não confere com a nova senha.');
    return;
  }

  botao.disabled = true;
  botao.textContent = 'Salvando...';
  try {
    const { ok, dados } = await postar('/auth/redefinir-senha', {
      token,
      nova_senha: novaSenha,
      confirmar_senha: confirmarSenha,
    });
    if (!ok) {
      mostrarErro(dados.detail || 'Não foi possível salvar a nova senha agora.');
      return;
    }
    // sessao antiga guardada neste aparelho nao vale mais
    localStorage.removeItem('operacoes_auth');
    document.getElementById('redefinir-email').textContent = dados.email;
    mostrar(telaSucesso);
  } catch (erro) {
    mostrarErro('Sem conexão com o servidor. Verifique sua internet.');
  } finally {
    botao.disabled = false;
    botao.textContent = 'Salvar nova senha';
  }
});

verificarLink();
