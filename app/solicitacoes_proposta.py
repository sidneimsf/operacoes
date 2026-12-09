"""
Regras das solicitacoes de proposta (menu Gerencia > Solicitacoes de
Proposta): listas de status/origem/turno/tipo de contrato, campos minimos
para mandar para validacao e a conversao de uma solicitacao nos dados de
uma PropostaComercial (mesmo formato de PropostaEntrada). Usado pelas rotas
em main.py. Nao grava nada no banco.
"""

import re

from propostas import ORDEM_DIAS, ordenar_dias, sugerir_preco

ORIGENS_SOLICITACAO = [
    {"chave": "manual", "label": "Manual"},
    {"chave": "whatsapp", "label": "WhatsApp"},
    {"chave": "site", "label": "Site"},
    # conversa de teste do Simulador do agente (fica fora da lista, salvo filtrando por ela)
    {"chave": "simulador", "label": "Simulador (teste)"},
]

STATUS_SOLICITACAO = [
    {"chave": "novo", "label": "Novo"},
    {"chave": "em_preenchimento", "label": "Em preenchimento"},
    {"chave": "aguardando_validacao", "label": "Aguardando validação"},
    {"chave": "aprovado", "label": "Aprovado"},
    {"chave": "enviado", "label": "Enviado ao cliente"},
    {"chave": "recusado", "label": "Recusado"},
]
# status que o PATCH/POST aceita; aprovado e recusado so pelas rotas da
# gerencia, enviado so pela etapa do WhatsApp (futuro)
STATUS_EDITAVEIS = {"novo", "em_preenchimento", "aguardando_validacao"}

TIPOS_CONTRATO = [
    {"chave": "continuo", "label": "Contínuo (mensal)"},
    {"chave": "pontual", "label": "Pontual"},
]

TURNOS = [
    {"chave": "manha", "label": "Manhã"},
    {"chave": "tarde", "label": "Tarde"},
    {"chave": "noite", "label": "Noite"},
    {"chave": "integral", "label": "Integral"},
    {"chave": "personalizado", "label": "Personalizado"},
]

# funcao e grupo da linha da proposta para cada tipo de servico
# (chaves de TIPOS_SERVICO_COMERCIAL, em main.py)
FUNCAO_POR_SERVICO = {
    "limpeza": ("Limpeza", "Aux. Serviços Gerais"),
    "portaria": ("Portaria", "Porteiro"),
    "zeladoria": ("Zeladoria", "Zelador"),
    "recepcao": ("Recepção", "Recepcionista"),
    "jardinagem": ("Jardinagem", "Jardineiro"),
    "manutencao": ("Manutenção", "Oficial de Manutenção"),
    "outros": ("Serviços", "Aux. Serviços Gerais"),
}

# o minimo para a gerencia conseguir avaliar/gerar a proposta
CAMPOS_MINIMOS = [
    ("cliente_nome", "nome do cliente"),
    ("contato", "telefone ou e-mail"),
    ("tipo_servico", "tipo de serviço"),
    ("cidade", "cidade"),
    ("tipo_contrato", "tipo de contrato"),
    ("dias_semana", "dias da semana"),
    ("quantidade_pessoas", "quantidade de pessoas"),
]

RE_HORARIO = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def campos_faltando(s) -> list[str]:
    """Rotulos dos campos minimos ainda vazios (aceita o modelo ou um objeto com os mesmos atributos)."""
    faltando = []
    for campo, rotulo in CAMPOS_MINIMOS:
        if campo == "contato":
            vazio = not (s.cliente_telefone or s.cliente_email)
        else:
            vazio = not getattr(s, campo)
        if vazio:
            faltando.append(rotulo)
    return faltando


def horas_por_dia(inicio: str | None, fim: str | None) -> float | None:
    """'08:00' a '17:00' -> 9.0; virando a meia-noite ('22:00' a '06:00') -> 8.0."""
    if not (inicio and fim and RE_HORARIO.match(inicio) and RE_HORARIO.match(fim)):
        return None
    h1, m1 = map(int, inicio.split(":"))
    h2, m2 = map(int, fim.split(":"))
    minutos = (h2 * 60 + m2) - (h1 * 60 + m1)
    if minutos <= 0:
        minutos += 24 * 60
    return round(minutos / 60, 2)


def so_digitos(texto: str | None) -> str:
    return re.sub(r"\D", "", texto or "")


def montar_dados_proposta(s, labels_servico: dict, labels_turno: dict, tabela_precos: list,
                          cliente_id: int | None, hoje_iso: str, padroes: dict) -> tuple[dict, list[str]]:
    """
    Converte a solicitacao nos campos de PropostaEntrada (dict) e devolve
    tambem os avisos para a gerencia (o que ficou sem valor e precisa ser
    revisto na proposta). Levanta ValueError com a frase para o usuario
    quando falta algo sem o qual a linha de valores nao pode ser calculada.
    """
    dias = ordenar_dias(s.dias_semana)
    if not dias:
        raise ValueError("Marque os dias da semana na solicitação antes de gerar a proposta")
    if not s.quantidade_pessoas or s.quantidade_pessoas < 1:
        raise ValueError("Informe a quantidade de pessoas antes de gerar a proposta")
    if not s.tipo_servico:
        raise ValueError("Informe o tipo de serviço antes de gerar a proposta")

    modo = "visita" if s.tipo_contrato == "pontual" else "posto"
    horas = horas_por_dia(s.horario_inicio, s.horario_fim)
    if modo == "posto" and not horas:
        raise ValueError("Informe o horário de início e de fim para calcular as horas do posto")

    grupo, funcao = FUNCAO_POR_SERVICO.get(s.tipo_servico, FUNCAO_POR_SERVICO["outros"])
    avisos = []
    if horas:
        avisos.append(
            f"Horas por dia calculadas pelo horário ({s.horario_inicio} às {s.horario_fim} = "
            f"{str(horas).replace('.', ',').removesuffix(',0')}h, sem descontar intervalo): confira na proposta."
        )

    sugestao = sugerir_preco(tabela_precos, funcao, modo, len(dias), horas)
    preco = sugestao["linha"].valor if sugestao else None
    if sugestao is None:
        avisos.append(f"Sem preço na tabela para {funcao} ({'visita' if modo == 'visita' else 'posto'}): preencha o valor na proposta.")
    elif not sugestao["exata"]:
        avisos.append(f"Preço de {funcao} veio da frequência mais próxima da tabela: confira.")

    carga_texto = None
    if s.horario_inicio and s.horario_fim:
        carga_texto = f"{s.horario_inicio} às {s.horario_fim}"

    item = {
        "grupo": grupo,
        "quantidade": s.quantidade_pessoas,
        "funcao": funcao,
        "modo_calculo": modo,
        "dias_semana": dias,
        "vezes_por_semana": None,
        "horas_por_dia": horas,
        "valor_hora": preco if modo == "posto" else None,
        "valor_visita": preco if modo == "visita" else None,
        "semanas_mes": None,
        "com_produtos": False,
        "frequencia_texto": None,
        "carga_horaria_texto": carga_texto,
        "valor_manual": False,
        "valor_mensal": None,
    }

    # o que nao tem lugar no modelo da proposta vai para as anotacoes internas (nao saem no PDF)
    linhas = [f"Gerada a partir da solicitação de proposta nº {s.id}."]
    contato = " / ".join(x for x in (s.cliente_telefone, s.cliente_email) if x)
    if contato:
        linhas.append(f"Contato: {contato}")
    if s.cliente_cnpj:
        linhas.append(f"CNPJ informado: {s.cliente_cnpj}")
    local = " - ".join(x for x in (s.endereco_local, s.cidade) if x)
    if local:
        linhas.append(f"Local: {local}")
    if s.turno:
        linhas.append(f"Turno: {labels_turno.get(s.turno, s.turno)}")
    if s.data_inicio_desejada:
        linhas.append(f"Início desejado: {s.data_inicio_desejada.strftime('%d/%m/%Y')}")
    if s.descricao_atividades:
        linhas.append(f"Atividades: {s.descricao_atividades}")
    if s.observacoes:
        linhas.append(f"Observações do cliente: {s.observacoes}")

    nome_proposta = (s.cliente_empresa or "").strip() or (s.cliente_nome or "").strip()
    if not nome_proposta:
        raise ValueError("Informe o nome do cliente ou da empresa antes de gerar a proposta")

    dados = {
        "cliente_id": cliente_id,
        "cliente_nome": nome_proposta,
        # com empresa informada, a pessoa vira o "Quem vai receber"; sem empresa, o nome ja e o "Preparada para"
        "destinatario": ((s.cliente_nome or "").strip() or None) if (s.cliente_empresa or "").strip() else None,
        "cidade_emissao": padroes["cidade_emissao"],
        "data_emissao": hoje_iso,
        "servico_subtitulo": labels_servico.get(s.tipo_servico, padroes["servico_subtitulo"]),
        "validade_dias": None,
        "mes_reajuste": padroes["mes_reajuste"],
        "aviso_previo_dias": padroes["aviso_previo_dias"],
        "contato_nome": padroes["contato_nome"],
        "observacoes_proposta": None,
        "anotacoes_internas": "\n".join(linhas)[:2000],
        "status": "rascunho",
        "itens": [item],
    }
    return dados, avisos


def dias_validos(dias: list[str]) -> bool:
    return all(d in ORDEM_DIAS for d in dias)
