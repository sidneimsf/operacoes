"""
Motor de conversa do agente de solicitacao de proposta (etapa 1: simulador;
depois o mesmo motor atende o WhatsApp oficial - Cloud API da Meta).

Nao grava nada no banco e nao sabe de onde vem a mensagem: recebe o estado
da conversa + o texto do cliente e devolve o novo estado + as respostas.
Quem chama (rotas em main.py) guarda o estado na tabela conversas_agente e
copia estado["dados"] para a SolicitacaoProposta. Assim o canal (simulador
ou WhatsApp) troca sem mexer na conversa.

Hoje a interpretacao e por regras (palavras-chave e padroes: e-mail, CNPJ,
horario, dias da semana...), sem custo e sem servico externo. A funcao
interpretar_* de cada campo e o ponto onde um modelo de IA pode entrar
depois, sem mudar o resto do fluxo.

Formato do estado (JSON):
    {
      "etapa": "inicio" | <campo perguntado> | "confirmacao" | "corrigir" | "atendente" | "encerrada",
      "dados": {campos de SolicitacaoPropostaEntrada},
      "respondidos": [campos ja respondidos ou pulados],
      "notas": [frases que vao para observacoes da solicitacao],
      "tentativas": {campo: n},
      "pessoa_fisica": bool,
      "confirmada": bool,
      "pediu_atendente": bool,
      "cancelada": bool,
    }
"""

import re
import unicodedata
from copy import deepcopy
from datetime import date

NOME_EMPRESA = "Cordsul"

TIPOS_SERVICO = [
    ("limpeza", "Limpeza / conservação"),
    ("portaria", "Portaria"),
    ("zeladoria", "Zeladoria"),
    ("recepcao", "Recepção"),
    ("jardinagem", "Jardinagem"),
    ("manutencao", "Manutenção predial"),
    ("outros", "Outro"),
]
LABEL_SERVICO = dict(TIPOS_SERVICO)

# palavras (sem acento, minusculas) que indicam cada servico
PALAVRAS_SERVICO = {
    "limpeza": ["limpeza", "limpar", "faxina", "faxineira", "conservacao", "higienizacao", "servicos gerais", "pos obra", "pos-obra"],
    "portaria": ["portaria", "porteiro", "porteira", "controle de acesso", "vigia"],
    "zeladoria": ["zeladoria", "zelador", "zeladora"],
    "recepcao": ["recepcao", "recepcionista"],
    "jardinagem": ["jardinagem", "jardim", "jardineiro", "rocada", "rocagem", "poda", "paisagismo"],
    "manutencao": ["manutencao", "eletricista", "pintura", "pintor", "reparo", "reparos", "encanador", "hidraulica"],
}

PALAVRAS_CONTINUO = ["continuo", "mensal", "todo mes", "fixo", "contrato", "permanente", "mensalmente"]
PALAVRAS_PONTUAL = ["pontual", "uma vez", "unica vez", "avulso", "avulsa", "pos obra", "pos-obra", "evento", "so um dia", "um dia so", "esporadico"]

DIAS = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]
LABEL_DIA = {"seg": "Segunda", "ter": "Terça", "qua": "Quarta", "qui": "Quinta", "sex": "Sexta", "sab": "Sábado", "dom": "Domingo"}
# nomes completos: aceitos em qualquer mensagem; abreviacoes so quando a pergunta e sobre os dias
# ("ter" e "sex" sao palavras comuns em outras frases)
NOMES_DIA = {
    "segunda": "seg", "terca": "ter", "quarta": "qua", "quinta": "qui",
    "sexta": "sex", "sabado": "sab", "domingo": "dom",
}
ABREV_DIA = {d: d for d in DIAS}

NUMEROS_ESCRITOS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5,
    "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
}

# ordem das perguntas; "horario" grava horario_inicio/horario_fim/turno
ORDEM_CAMPOS = [
    "tipo_servico",
    "cliente_nome",
    "cliente_empresa",
    "cidade",
    "endereco_local",
    "tipo_contrato",
    "dias_semana",
    "horario",
    "quantidade_pessoas",
    "descricao_atividades",
    "data_inicio_desejada",
    "cliente_email",
    "cliente_cnpj",
]
# campos de texto livre: a resposta inteira vira o valor, entao nao se procura outros dados nela
CAMPOS_TEXTO_LIVRE = {"cliente_nome", "cliente_empresa", "cidade", "endereco_local", "descricao_atividades"}
CAMPOS_OPCIONAIS = {"endereco_local", "descricao_atividades", "data_inicio_desejada", "cliente_email", "cliente_cnpj"}

# limites iguais aos de SolicitacaoPropostaEntrada (schemas.py)
TAMANHO_MAXIMO = {
    "cliente_nome": 150, "cliente_empresa": 200, "cidade": 100, "endereco_local": 300,
    "descricao_atividades": 5000, "cliente_email": 150,
}

ROTULOS_CORRECAO = [
    ("cliente_nome", "Nome"),
    ("cliente_empresa", "Empresa / condomínio"),
    ("tipo_servico", "Serviço"),
    ("cidade", "Cidade"),
    ("endereco_local", "Endereço"),
    ("tipo_contrato", "Tipo de contrato"),
    ("dias_semana", "Dias"),
    ("horario", "Horário"),
    ("quantidade_pessoas", "Quantidade de profissionais"),
    ("descricao_atividades", "Atividades"),
    ("data_inicio_desejada", "Início"),
    ("cliente_email", "E-mail"),
    ("cliente_cnpj", "CNPJ"),
]

# palavras para achar o campo a corrigir (a ordem importa: "nome da empresa" e empresa)
PALAVRAS_CORRECAO = [
    ("cliente_empresa", ["empresa", "condominio"]),
    ("cliente_cnpj", ["cnpj"]),
    ("cliente_email", ["email", "e-mail"]),
    ("endereco_local", ["endereco", "rua"]),
    ("cidade", ["cidade"]),
    ("tipo_servico", ["servico"]),
    ("tipo_contrato", ["contrato", "continuo", "pontual"]),
    ("horario", ["horario", "hora"]),
    ("dias_semana", ["dias", "dia"]),
    ("quantidade_pessoas", ["quantidade", "profissionais", "pessoas"]),
    ("descricao_atividades", ["atividades", "atividade"]),
    ("data_inicio_desejada", ["inicio", "data"]),
    ("cliente_nome", ["nome"]),
]

RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
RE_EMAIL_COMPLETO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")  # o mesmo de schemas.py
RE_CNPJ = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
RE_DATA = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?\b")
# um horario: 8h, 8h30, 08:00, 8 (o numero sozinho so vale quando a pergunta e o horario)
_HORA = r"(\d{1,2})(?:\s*(?::|h)\s*(\d{2})?)?"
RE_INTERVALO_HORA = re.compile(
    rf"(?:das?\s+)?{_HORA}\s*(?:h(?:oras?|rs?)?\b)?\s*(?:as|a|ate|-|–)\s*{_HORA}\s*(?:h(?:oras?|rs?)?\b)?"
)

RE_PRECO = re.compile(r"\b(quanto custa|quanto fica|quanto sai|quanto cobra|qual o valor|qual valor|qual o preco|preco|precos|valores)\b")
RE_ATENDENTE = re.compile(
    r"\b(atendente|humano|pessoa real|falar com (alguem|uma pessoa|um atendente|voces|o comercial|um vendedor)|me liga|me ligue)\b"
)
# a mensagem inteira (senao "sair com o lixo" nas atividades encerraria a conversa)
RE_CANCELAR = re.compile(
    r"^((quero )?(cancelar|cancela|cancele|desisto|desistir|parar|sair)( o atendimento| o pedido)?[.! ]*$"
    r"|nao quero mais\b|nao tenho mais interesse\b)"
)
RE_PULAR = re.compile(r"^(pular|pula|nao sei|nao tenho|nao possuo|depois|prefiro nao|nenhum|nenhuma|sem|nao|-)\b")
RE_SIM = re.compile(r"^(sim|s|isso|correto|certo|ok|confirmo|confirmado|pode enviar|pode mandar|tudo certo|esta certo|ta certo|perfeito)\b")
RE_NAO = re.compile(r"^(nao|n|errado|corrigir|quero corrigir|esta errado|ta errado)\b")
RE_NOVO_PEDIDO = re.compile(r"\b(novo pedido|nova solicitacao|outro pedido|outro orcamento|novo orcamento)\b")


def normalizar(texto: str) -> str:
    """Minusculas, sem acento, espacos simples."""
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", sem_acento.lower()).strip()


def novo_estado(telefone: str | None = None) -> dict:
    return {
        "etapa": "inicio",
        "dados": {"cliente_telefone": telefone} if telefone else {},
        "respondidos": [],
        "notas": [],
        "tentativas": {},
        "pessoa_fisica": False,
        "confirmada": False,
        "pediu_atendente": False,
        "cancelada": False,
    }


# ---------------------------------------------------------------------------
# Interpretadores (texto -> valor). Devolvem None quando nao entenderam.
# ---------------------------------------------------------------------------

def _tem_palavra(texto_norm: str, palavras: list[str]) -> bool:
    # aceita o plural ("porteiros", "zeladores", "recepcionistas")
    return any(re.search(rf"\b{re.escape(p)}(s|es)?\b", texto_norm) for p in palavras)


def interpretar_servico(texto_norm: str, perguntando: bool) -> str | None:
    if perguntando:
        m = re.fullmatch(r"(\d)\s*[-.)]?.*", texto_norm)
        if m and 1 <= int(m.group(1)) <= len(TIPOS_SERVICO):
            return TIPOS_SERVICO[int(m.group(1)) - 1][0]
    for chave, palavras in PALAVRAS_SERVICO.items():
        if _tem_palavra(texto_norm, palavras):
            return chave
    if perguntando and re.search(r"\b(outro|outros|outra)\b", texto_norm):
        return "outros"
    return None


def interpretar_contrato(texto_norm: str, perguntando: bool) -> str | None:
    if perguntando:
        if re.fullmatch(r"1\b.*", texto_norm):
            return "continuo"
        if re.fullmatch(r"2\b.*", texto_norm):
            return "pontual"
    if _tem_palavra(texto_norm, PALAVRAS_PONTUAL):
        return "pontual"
    if _tem_palavra(texto_norm, PALAVRAS_CONTINUO):
        return "continuo"
    return None


def interpretar_dias(texto_norm: str, perguntando: bool) -> list[str] | None:
    if re.search(r"\b(todos os dias|todo dia|diariamente|diario|7 dias|sete dias)\b", texto_norm):
        return list(DIAS)
    if re.search(r"\b(fins? de semana|final de semana)\b", texto_norm):
        return ["sab", "dom"]
    mapa = dict(NOMES_DIA)
    if perguntando:
        mapa.update(ABREV_DIA)
    nomes = "|".join(sorted(mapa, key=len, reverse=True))
    padrao_dia = rf"\b({nomes})(?:-feira|feira)?s?\b"
    # intervalo "segunda a sexta", "seg-sex", "de seg ate sab"
    m = re.search(rf"{padrao_dia}\s*(?:a|ate|-|–)\s*{padrao_dia}", texto_norm)
    if m:
        i, f = DIAS.index(mapa[m.group(1)]), DIAS.index(mapa[m.group(2)])
        if i <= f:
            return DIAS[i:f + 1]
        return DIAS[i:] + DIAS[:f + 1]
    achados = [mapa[d] for d in re.findall(padrao_dia, texto_norm)]
    if achados:
        return [d for d in DIAS if d in set(achados)]
    return None


def _hora_texto(h: str, m: str | None) -> str | None:
    hora, minuto = int(h), int(m or 0)
    if hora == 24 and minuto == 0:
        hora = 0
    if not (0 <= hora <= 23 and 0 <= minuto <= 59):
        return None
    return f"{hora:02d}:{minuto:02d}"


def interpretar_horario(texto_original: str, perguntando: bool) -> tuple[str, str] | None:
    texto_norm = normalizar(texto_original)
    for m in RE_INTERVALO_HORA.finditer(texto_norm):
        trecho = m.group(0)
        # fora da pergunta do horario, exige "h" ou ":" (senao "2 a 3 pessoas" viraria horario)
        if not perguntando and not re.search(r"\d\s*(h|:)", trecho):
            continue
        inicio = _hora_texto(m.group(1), m.group(2))
        fim = _hora_texto(m.group(3), m.group(4))
        if inicio and fim and inicio != fim:
            return inicio, fim
    return None


def turno_do_horario(inicio: str, fim: str) -> str:
    h1 = int(inicio[:2]) + int(inicio[3:]) / 60
    h2 = int(fim[:2]) + int(fim[3:]) / 60
    duracao = (h2 - h1) % 24
    if h2 <= h1 or h1 >= 18:
        return "noite"
    if duracao >= 8:
        return "integral"
    if h2 <= 13:
        return "manha"
    if h1 >= 12 and h2 <= 19:
        return "tarde"
    return "personalizado"


def interpretar_quantidade(texto_norm: str, perguntando: bool) -> int | None:
    numero = r"(\d{1,3}|" + "|".join(NUMEROS_ESCRITOS) + r")"
    pessoas = (
        r"(pessoas?|profissionais?|funcionari[oa]s?|colaborador(?:es|as?)?|porteir[oa]s?|zelador(?:es|as?)?|"
        r"recepcionistas?|jardineir[oa]s?|faxineir[oa]s?|auxiliar(?:es)?|vigias?|postos?)"
    )
    m = re.search(rf"\b{numero}\s+{pessoas}\b", texto_norm)
    if not m and perguntando:
        m = re.search(rf"\b{numero}\b", texto_norm)
    if not m:
        return None
    valor = m.group(1)
    quantidade = int(valor) if valor.isdigit() else NUMEROS_ESCRITOS[valor]
    return quantidade if 1 <= quantidade <= 500 else None


def cnpj_valido(digitos: str) -> bool:
    if len(digitos) != 14 or digitos == digitos[0] * 14:
        return False
    def digito(base: str, pesos: list[int]) -> str:
        resto = sum(int(n) * p for n, p in zip(base, pesos)) % 11
        return "0" if resto < 2 else str(11 - resto)
    d1 = digito(digitos[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    d2 = digito(digitos[:12] + d1, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return digitos[12:] == d1 + d2


def formatar_cnpj(digitos: str) -> str:
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


def interpretar_data(texto_norm: str, hoje: date) -> date | None:
    m = RE_DATA.search(texto_norm)
    if not m:
        return None
    dia, mes = int(m.group(1)), int(m.group(2))
    ano = m.group(3)
    if ano:
        ano = int(ano) + (2000 if len(ano) == 2 else 0)
    try:
        data = date(ano or hoje.year, mes, dia)
    except ValueError:
        return None
    if not ano and data < hoje:
        try:
            data = date(hoje.year + 1, mes, dia)
        except ValueError:
            return None
    return data


# ---------------------------------------------------------------------------
# Perguntas e resumo
# ---------------------------------------------------------------------------

def _pergunta(campo: str, estado: dict) -> str:
    pontual = estado["dados"].get("tipo_contrato") == "pontual"
    if campo == "tipo_servico":
        opcoes = "\n".join(f"{i} - {label}" for i, (_, label) in enumerate(TIPOS_SERVICO, start=1))
        return f"Qual serviço você procura?\n{opcoes}\n\nPode responder com o número ou escrever."
    if campo == "cliente_nome":
        return "Qual é o seu nome?"
    if campo == "cliente_empresa":
        return "Qual é o nome da empresa ou do condomínio? Se o serviço for para você mesmo(a), responda *pessoa física*."
    if campo == "cidade":
        return "Em qual cidade será o serviço?"
    if campo == "endereco_local":
        return "Qual o endereço do local (rua, número e bairro)? Se preferir informar depois, responda *pular*."
    if campo == "tipo_contrato":
        return (
            "O serviço é:\n1 - *Contínuo* (contrato mensal)\n"
            "2 - *Pontual* (uma vez só, como limpeza pós-obra ou evento)"
        )
    if campo == "dias_semana":
        if pontual:
            return "Em qual dia da semana será o serviço? (ex.: *sábado*)"
        return "Em quais dias da semana? (ex.: *segunda a sexta*, *seg, qua e sex*, *todos os dias*)"
    if campo == "horario":
        if pontual:
            return "Qual o horário previsto? (ex.: *8h às 12h*) Se ainda não souber, responda *não sei*."
        return "Qual o horário de trabalho? (ex.: *8h às 17h*)"
    if campo == "quantidade_pessoas":
        return "Quantos profissionais você precisa?"
    if campo == "descricao_atividades":
        return "Conte rapidamente quais atividades o profissional vai fazer (ou responda *pular*)."
    if campo == "data_inicio_desejada":
        return "Para quando você precisa que o serviço comece? (ex.: *01/02*, ou *o quanto antes*)"
    if campo == "cliente_email":
        return "Qual e-mail podemos usar para enviar a proposta? (ou responda *pular*)"
    if campo == "cliente_cnpj":
        return "Qual o CNPJ da empresa ou do condomínio? (ou responda *pular*)"
    return ""


def _resumo_dias(dias: list[str]) -> str:
    if not dias:
        return "—"
    indices = [DIAS.index(d) for d in dias]
    if len(dias) >= 3 and indices == list(range(indices[0], indices[0] + len(dias))):
        return f"{LABEL_DIA[dias[0]]} a {LABEL_DIA[dias[-1]]}"
    return ", ".join(LABEL_DIA[d] for d in dias)


def _resumo(estado: dict) -> str:
    d = estado["dados"]
    linhas = ["Confira os dados do seu pedido:"]
    def linha(rotulo, valor):
        if valor:
            linhas.append(f"*{rotulo}:* {valor}")
    linha("Nome", d.get("cliente_nome"))
    linha("Empresa / condomínio", "Pessoa física" if estado["pessoa_fisica"] else d.get("cliente_empresa"))
    linha("Serviço", LABEL_SERVICO.get(d.get("tipo_servico")))
    linha("Cidade", d.get("cidade"))
    linha("Endereço", d.get("endereco_local"))
    linha("Contrato", {"continuo": "Contínuo (mensal)", "pontual": "Pontual"}.get(d.get("tipo_contrato")))
    linha("Dias", _resumo_dias(d.get("dias_semana") or []) if d.get("dias_semana") else None)
    if d.get("horario_inicio") and d.get("horario_fim"):
        linha("Horário", f"{d['horario_inicio']} às {d['horario_fim']}")
    linha("Profissionais", d.get("quantidade_pessoas"))
    linha("Atividades", d.get("descricao_atividades"))
    if d.get("data_inicio_desejada"):
        linha("Início", date.fromisoformat(d["data_inicio_desejada"]).strftime("%d/%m/%Y"))
    linha("E-mail", d.get("cliente_email"))
    linha("CNPJ", d.get("cliente_cnpj"))
    linhas.append("")
    linhas.append("Está tudo certo? Responda *sim* para enviar ou *não* para corrigir.")
    return "\n".join(linhas)


def _menu_correcao() -> str:
    opcoes = "\n".join(f"{i} - {rotulo}" for i, (_, rotulo) in enumerate(ROTULOS_CORRECAO, start=1))
    return f"O que você quer corrigir? Responda com o número:\n{opcoes}"


def _proximo_campo(estado: dict) -> str | None:
    for campo in ORDEM_CAMPOS:
        if campo in estado["respondidos"]:
            continue
        if campo == "cliente_cnpj" and estado["pessoa_fisica"]:
            continue
        return campo
    return None


def _marcar(estado: dict, campo: str) -> None:
    if campo not in estado["respondidos"]:
        estado["respondidos"].append(campo)


# ---------------------------------------------------------------------------
# Leitura dos dados
# ---------------------------------------------------------------------------

def _extrair_oportunista(estado: dict, texto: str, texto_norm: str) -> list[str]:
    """Procura na mensagem dados estruturados ainda nao respondidos (cliente que manda
    tudo de uma vez). Devolve os rotulos do que anotou."""
    dados = estado["dados"]
    anotados = []
    if "tipo_servico" not in estado["respondidos"]:
        servico = interpretar_servico(texto_norm, perguntando=False)
        if servico:
            dados["tipo_servico"] = servico
            _marcar(estado, "tipo_servico")
            anotados.append(LABEL_SERVICO[servico])
    if "tipo_contrato" not in estado["respondidos"]:
        contrato = interpretar_contrato(texto_norm, perguntando=False)
        if contrato:
            dados["tipo_contrato"] = contrato
            _marcar(estado, "tipo_contrato")
            anotados.append("contrato contínuo" if contrato == "continuo" else "serviço pontual")
    if "dias_semana" not in estado["respondidos"]:
        dias = interpretar_dias(texto_norm, perguntando=False)
        if dias:
            dados["dias_semana"] = dias
            _marcar(estado, "dias_semana")
            anotados.append(_resumo_dias(dias).lower())
    if "horario" not in estado["respondidos"]:
        horario = interpretar_horario(texto, perguntando=False)
        if horario:
            _gravar_horario(estado, horario)
            anotados.append(f"{horario[0]} às {horario[1]}")
    if "quantidade_pessoas" not in estado["respondidos"]:
        quantidade = interpretar_quantidade(texto_norm, perguntando=False)
        if quantidade:
            dados["quantidade_pessoas"] = quantidade
            _marcar(estado, "quantidade_pessoas")
            anotados.append(f"{quantidade} profissional" + ("is" if quantidade > 1 else ""))
    if "cliente_email" not in estado["respondidos"]:
        m = RE_EMAIL.search(texto)
        if m and RE_EMAIL_COMPLETO.match(m.group(0)):
            dados["cliente_email"] = m.group(0)[:150]
            _marcar(estado, "cliente_email")
            anotados.append(m.group(0))
    if "cliente_cnpj" not in estado["respondidos"]:
        m = RE_CNPJ.search(texto)
        if m:
            digitos = re.sub(r"\D", "", m.group(0))
            if cnpj_valido(digitos):
                dados["cliente_cnpj"] = formatar_cnpj(digitos)
                _marcar(estado, "cliente_cnpj")
                anotados.append(f"CNPJ {dados['cliente_cnpj']}")
    return anotados


def _gravar_horario(estado: dict, horario: tuple[str, str]) -> None:
    inicio, fim = horario
    estado["dados"]["horario_inicio"] = inicio
    estado["dados"]["horario_fim"] = fim
    estado["dados"]["turno"] = turno_do_horario(inicio, fim)
    _marcar(estado, "horario")


def _tentar_de_novo(estado: dict, campo: str, mensagem: str, pode_pular_apos: int = 2) -> tuple[bool, str]:
    """Conta a tentativa; depois de algumas, pula o campo opcional (nao trava a conversa)."""
    n = estado["tentativas"].get(campo, 0) + 1
    estado["tentativas"][campo] = n
    if campo in CAMPOS_OPCIONAIS and n >= pode_pular_apos:
        _marcar(estado, campo)
        return True, "Sem problema, nossa equipe confirma isso com você depois."
    return False, mensagem


def _responder_campo(estado: dict, campo: str, texto: str, texto_norm: str, hoje: date) -> tuple[bool, str | None]:
    """Le a resposta para o campo perguntado. Devolve (entendeu, mensagem extra)."""
    dados = estado["dados"]
    pulou = bool(RE_PULAR.match(texto_norm))

    if campo in CAMPOS_OPCIONAIS and pulou and campo != "cliente_email":
        dados[campo] = None
        _marcar(estado, campo)
        return True, None

    if campo in ("cliente_nome", "cidade", "endereco_local", "descricao_atividades"):
        valor = texto.strip()
        if campo == "cliente_nome":
            valor = re.sub(r"^(meu nome e|meu nome é|me chamo|sou o|sou a|sou)\s+", "", valor, flags=re.IGNORECASE).strip()
        if campo == "cidade":
            valor = re.sub(r"^(em|na cidade de|cidade de)\s+", "", valor, flags=re.IGNORECASE).strip()
        if len(valor) < 2:
            return False, "Não entendi, pode repetir?"
        dados[campo] = valor[:TAMANHO_MAXIMO[campo]]
        _marcar(estado, campo)
        return True, None

    if campo == "cliente_empresa":
        if re.search(r"\b(pessoa fisica|para mim|pra mim|residencia|minha casa|particular|nao tenho|nao e empresa)\b", texto_norm):
            estado["pessoa_fisica"] = True
            dados["cliente_empresa"] = None
            dados["cliente_cnpj"] = None
        else:
            estado["pessoa_fisica"] = False
            dados["cliente_empresa"] = texto.strip()[:200]
        _marcar(estado, campo)
        return True, None

    if campo == "tipo_servico":
        servico = interpretar_servico(texto_norm, perguntando=True)
        if servico:
            dados["tipo_servico"] = servico
            _marcar(estado, campo)
            return True, None
        n = estado["tentativas"].get(campo, 0) + 1
        estado["tentativas"][campo] = n
        if n >= 2:
            # nao se encaixou na lista: fica como "outros" e o texto vai para as atividades
            dados["tipo_servico"] = "outros"
            dados["descricao_atividades"] = texto.strip()[:5000]
            _marcar(estado, campo)
            return True, "Anotei como *Outro* serviço, com a sua descrição."
        return False, "Não consegui identificar o serviço. Responda com o número da lista, por favor."

    if campo == "tipo_contrato":
        contrato = interpretar_contrato(texto_norm, perguntando=True)
        if contrato:
            dados["tipo_contrato"] = contrato
            _marcar(estado, campo)
            return True, None
        return False, "Responda *1* para contínuo (mensal) ou *2* para pontual."

    if campo == "dias_semana":
        dias = interpretar_dias(texto_norm, perguntando=True)
        if dias:
            dados["dias_semana"] = dias
            _marcar(estado, campo)
            return True, None
        return False, "Não entendi os dias. Exemplos: *segunda a sexta*, *seg, qua e sex*, *sábado*."

    if campo == "horario":
        horario = interpretar_horario(texto, perguntando=True)
        if horario:
            _gravar_horario(estado, horario)
            return True, None
        if pulou and dados.get("tipo_contrato") == "pontual":
            _marcar(estado, campo)
            return True, None
        return False, "Não entendi o horário. Escreva o início e o fim, por exemplo: *8h às 17h* ou *22h às 6h*."

    if campo == "quantidade_pessoas":
        quantidade = interpretar_quantidade(texto_norm, perguntando=True)
        if quantidade:
            dados["quantidade_pessoas"] = quantidade
            _marcar(estado, campo)
            return True, None
        return False, "Me diga só o número de profissionais, por exemplo: *2*."

    if campo == "data_inicio_desejada":
        data = interpretar_data(texto_norm, hoje)
        if data:
            if data < hoje:
                return False, "Essa data já passou. Qual a data de início desejada?"
            dados["data_inicio_desejada"] = data.isoformat()
            _marcar(estado, campo)
            return True, None
        if re.search(r"\b(quanto antes|imediat|urgente|logo|ja|amanha|semana que vem|proxima semana|mes que vem|proximo mes)", texto_norm):
            dados["data_inicio_desejada"] = None
            estado["notas"].append(f"Início desejado: {texto.strip()[:200]}")
            _marcar(estado, campo)
            return True, None
        entendeu, msg = _tentar_de_novo(estado, campo, "Não entendi a data. Escreva assim: *01/02* ou *o quanto antes*.")
        if entendeu:
            estado["notas"].append(f"Início desejado (texto do cliente): {texto.strip()[:200]}")
        return entendeu, msg

    if campo == "cliente_email":
        m = RE_EMAIL.search(texto)
        if m and RE_EMAIL_COMPLETO.match(m.group(0)):
            dados["cliente_email"] = m.group(0)[:150]
            _marcar(estado, campo)
            return True, None
        if pulou and "@" not in texto:
            dados["cliente_email"] = None
            _marcar(estado, campo)
            return True, None
        return _tentar_de_novo(estado, campo, "Esse e-mail parece incompleto. Confira e mande de novo (ex.: *nome@empresa.com.br*), ou responda *pular*.", pode_pular_apos=3)

    if campo == "cliente_cnpj":
        digitos = re.sub(r"\D", "", texto)
        if len(digitos) == 14 and cnpj_valido(digitos):
            dados["cliente_cnpj"] = formatar_cnpj(digitos)
            _marcar(estado, campo)
            return True, None
        if len(digitos) == 11:
            # mandou CPF: nao guardamos (a solicitacao so tem CNPJ), so registra
            estado["notas"].append("Cliente informou CPF (não gravado) no lugar do CNPJ.")
            dados["cliente_cnpj"] = None
            _marcar(estado, campo)
            return True, "Anotei. Como é CPF, nossa equipe confirma os dados de cadastro com você depois."
        entendeu, msg = _tentar_de_novo(estado, campo, "Esse CNPJ não parece válido. Confira os 14 números, ou responda *pular*.", pode_pular_apos=2)
        if entendeu:
            estado["notas"].append(f"CNPJ informado não confere: {texto.strip()[:40]}")
        return entendeu, msg

    return False, None


# ---------------------------------------------------------------------------
# Entrada principal
# ---------------------------------------------------------------------------

def _primeiro_nome(estado: dict) -> str:
    nome = (estado["dados"].get("cliente_nome") or "").strip()
    return nome.split()[0].capitalize() if nome else ""


def processar_mensagem(estado: dict | None, texto: str, hoje: date, telefone: str | None = None) -> dict:
    """
    Processa uma mensagem do cliente. Devolve:
        {"estado": novo estado, "respostas": [textos a enviar],
         "finalizada": True quando o cliente acabou de confirmar o pedido,
         "reiniciada": True quando o cliente pediu um novo pedido (a solicitacao anterior fica como esta)}
    Nao altera o estado recebido.
    """
    estado = deepcopy(estado) if estado else novo_estado(telefone)
    texto = (texto or "").strip()
    texto_norm = normalizar(texto)
    respostas: list[str] = []
    resultado = {"estado": estado, "respostas": respostas, "finalizada": False, "reiniciada": False}

    if not texto:
        respostas.append("No momento eu só consigo ler mensagens de texto. Pode escrever, por favor?")
        return resultado

    etapa = estado["etapa"]

    # --- conversa ja encerrada ---
    if etapa == "encerrada":
        if RE_NOVO_PEDIDO.search(texto_norm):
            telefone_antigo = estado["dados"].get("cliente_telefone")
            nome = estado["dados"].get("cliente_nome")
            novo = novo_estado(telefone_antigo)
            if nome:
                novo["dados"]["cliente_nome"] = nome
                _marcar(novo, "cliente_nome")
            novo["etapa"] = "tipo_servico"
            resultado["estado"] = novo
            resultado["reiniciada"] = True
            respostas.append("Vamos lá, novo pedido! " + _pergunta("tipo_servico", novo))
            return resultado
        if estado["cancelada"]:
            respostas.append("Seu atendimento foi encerrado. Se quiser pedir uma proposta, escreva *novo pedido*.")
        else:
            respostas.append(
                "Seu pedido já foi registrado e nossa equipe vai retornar em breve. "
                "Se quiser fazer outro pedido, escreva *novo pedido*."
            )
        return resultado

    if etapa == "atendente":
        respostas.append("Nossa equipe já foi avisada e vai falar com você em breve. Obrigado pela paciência!")
        return resultado

    # --- comandos que valem em qualquer ponto ---
    if RE_CANCELAR.match(texto_norm):
        estado["etapa"] = "encerrada"
        estado["cancelada"] = True
        estado["notas"].append("Cliente cancelou o atendimento pelo agente.")
        respostas.append("Tudo bem, cancelei o atendimento. Se mudar de ideia, é só escrever *novo pedido*.")
        return resultado

    if RE_ATENDENTE.search(texto_norm):
        estado["etapa"] = "atendente"
        estado["pediu_atendente"] = True
        estado["notas"].append("Cliente pediu para falar com um atendente.")
        nome = _primeiro_nome(estado)
        respostas.append(
            f"Certo{', ' + nome if nome else ''}! Vou passar seu contato para nossa equipe, "
            "que vai falar com você por aqui em breve. O que você já informou ficou anotado."
        )
        return resultado

    # --- confirmacao final ---
    if etapa == "confirmacao":
        if RE_SIM.match(texto_norm):
            estado["etapa"] = "encerrada"
            estado["confirmada"] = True
            resultado["finalizada"] = True
            nome = _primeiro_nome(estado)
            respostas.append(
                f"Perfeito{', ' + nome if nome else ''}! Seu pedido foi registrado. "
                "Nossa equipe vai analisar e enviar a proposta em breve."
            )
            return resultado
        if RE_NAO.match(texto_norm):
            estado["etapa"] = "corrigir"
            respostas.append(_menu_correcao())
            return resultado
        respostas.append("Responda *sim* para enviar o pedido ou *não* para corrigir alguma informação.")
        return resultado

    if etapa == "corrigir":
        campo = None
        m = re.match(r"^(\d{1,2})\b", texto_norm)
        if m and 1 <= int(m.group(1)) <= len(ROTULOS_CORRECAO):
            campo = ROTULOS_CORRECAO[int(m.group(1)) - 1][0]
        else:
            for chave, palavras in PALAVRAS_CORRECAO:
                if _tem_palavra(texto_norm, palavras):
                    campo = chave
                    break
        if not campo:
            respostas.append("Não entendi. " + _menu_correcao())
            return resultado
        if campo in estado["respondidos"]:
            estado["respondidos"].remove(campo)
        estado["tentativas"].pop(campo, None)
        if campo == "cliente_cnpj":
            estado["pessoa_fisica"] = False
        estado["etapa"] = campo
        respostas.append(_pergunta(campo, estado))
        return resultado

    # --- coleta dos dados ---
    # pergunta de preco no meio da conversa nao e resposta do campo perguntado
    pergunta_preco = bool(RE_PRECO.search(texto_norm))
    anotados = []
    if etapa == "inicio":
        respostas.append(
            f"Olá! Sou o assistente virtual da {NOME_EMPRESA}. Vou fazer algumas perguntas rápidas "
            "para preparar sua proposta. A qualquer momento você pode escrever *atendente* para falar com nossa equipe."
        )
        anotados = _extrair_oportunista(estado, texto, texto_norm)
    elif pergunta_preco:
        if etapa not in CAMPOS_TEXTO_LIVRE:
            anotados = _extrair_oportunista(estado, texto, texto_norm)
    else:
        entendeu, extra = _responder_campo(estado, etapa, texto, texto_norm, hoje)
        if extra:
            respostas.append(extra)
        # o resto da mensagem pode trazer outros dados (ex.: dias e horario juntos)
        if etapa not in CAMPOS_TEXTO_LIVRE:
            anotados = _extrair_oportunista(estado, texto, texto_norm)
        if not entendeu and etapa not in estado["respondidos"]:
            if anotados:
                respostas.append("Anotei: " + ", ".join(anotados) + ".")
            respostas.append(_pergunta(etapa, estado))
            return resultado

    if pergunta_preco:
        respostas.append(
            "Sobre valores: o preço depende do serviço, dos dias, do horário e da quantidade de profissionais. "
            "Com essas respostas nossa equipe monta a proposta e envia para você."
        )
    if anotados:
        respostas.append("Anotei: " + ", ".join(anotados) + ".")

    proximo = _proximo_campo(estado)
    if proximo is None:
        estado["etapa"] = "confirmacao"
        respostas.append(_resumo(estado))
    else:
        estado["etapa"] = proximo
        respostas.append(_pergunta(proximo, estado))
    return resultado


def observacoes_do_estado(estado: dict) -> str | None:
    """Notas da conversa que vao para o campo observacoes da solicitacao."""
    notas = [n for n in estado.get("notas", []) if n]
    return "\n".join(notas)[:5000] or None


ETAPAS_LABEL = {
    "inicio": "Início",
    "confirmacao": "Confirmação do resumo",
    "corrigir": "Corrigindo um dado",
    "atendente": "Pediu atendente",
    "encerrada": "Encerrada",
    "horario": "Horário",
    **{chave: rotulo for chave, rotulo in ROTULOS_CORRECAO},
}
