"""
Roteiro fixo de conversas de teste do agente de solicitacao de proposta.
Cada cenario tem as mensagens do "cliente" e o que o agente deveria ter
anotado no final. Usado por:
  - testar_agente.py (roda todos de uma vez, sem banco - regressao);
  - tela Gerencia > Simulador do agente (botao "Rodar cenario").
Rode testar_agente.py depois de qualquer mudanca em agente_proposta.py.

So dados ficticios - nunca coloque dados de cliente real aqui.
"""

TELEFONE_TESTE = "(48) 90000-0001"

CENARIOS = [
    {
        "chave": "limpeza_passo_a_passo",
        "nome": "Limpeza contínua respondendo uma coisa por vez",
        "mensagens": [
            "Oi",
            "1",
            "Maria Teste",
            "Condomínio Teste Alfa",
            "Florianópolis",
            "Rua Teste, 100 - Centro",
            "1",
            "segunda a sexta",
            "8h às 17h",
            "2",
            "Limpeza das áreas comuns e garagem",
            "15/03/2030",
            "maria@teste.com.br",
            "11.222.333/0001-81",
            "sim",
        ],
        "esperado": {
            "tipo_servico": "limpeza",
            "cliente_nome": "Maria Teste",
            "cliente_empresa": "Condomínio Teste Alfa",
            "cidade": "Florianópolis",
            "endereco_local": "Rua Teste, 100 - Centro",
            "tipo_contrato": "continuo",
            "dias_semana": ["seg", "ter", "qua", "qui", "sex"],
            "horario_inicio": "08:00",
            "horario_fim": "17:00",
            "turno": "integral",
            "quantidade_pessoas": 2,
            "data_inicio_desejada": "2030-03-15",
            "cliente_email": "maria@teste.com.br",
            "cliente_cnpj": "11.222.333/0001-81",
        },
        "esperado_estado": {"confirmada": True, "etapa": "encerrada"},
    },
    {
        "chave": "tudo_numa_mensagem",
        "nome": "Cliente manda quase tudo na primeira mensagem",
        "mensagens": [
            "Bom dia, preciso de 1 porteiro para o condomínio, de segunda a sábado das 19h às 7h, contrato mensal",
            "João Teste",
            "Residencial Teste Beta",
            "São José",
            "pular",
            "pular",
            "o quanto antes",
            "joao.teste@exemplo.com",
            "pular",
            "sim",
        ],
        "esperado": {
            "tipo_servico": "portaria",
            "tipo_contrato": "continuo",
            "dias_semana": ["seg", "ter", "qua", "qui", "sex", "sab"],
            "horario_inicio": "19:00",
            "horario_fim": "07:00",
            "turno": "noite",
            "quantidade_pessoas": 1,
            "cliente_nome": "João Teste",
            "cliente_empresa": "Residencial Teste Beta",
            "cidade": "São José",
            "endereco_local": None,
            "cliente_cnpj": None,
        },
        "esperado_estado": {"confirmada": True, "etapa": "encerrada"},
    },
    {
        "chave": "plural_e_preco_juntos",
        "nome": "Serviço no plural + pergunta de preço na primeira mensagem",
        "mensagens": [
            "Oi, preciso de 2 porteiros de segunda a sexta das 7h às 19h, quanto custa?",
            "Bruno Teste",
            "Condomínio Teste Zeta",
            "Florianópolis",
            "pular",
            "mensal",
            "pular",
            "pular",
            "pular",
            "pular",
            "sim",
        ],
        "esperado": {
            "tipo_servico": "portaria",
            "quantidade_pessoas": 2,
            "dias_semana": ["seg", "ter", "qua", "qui", "sex"],
            "horario_inicio": "07:00",
            "horario_fim": "19:00",
            "tipo_contrato": "continuo",
        },
        "esperado_estado": {"confirmada": True},
    },
    {
        "chave": "pontual_pos_obra",
        "nome": "Limpeza pós-obra pontual, pessoa física, sem horário definido",
        "mensagens": [
            "Olá, queria um orçamento",
            "limpeza pós-obra",
            "Ana Teste",
            "pessoa física",
            "Palhoça",
            "Rua das Flores, 50",
            "sábado",
            "não sei",
            "4",
            "pular",
            "20/04/2030",
            "ana@teste.com",
            "sim",
        ],
        "esperado": {
            "tipo_servico": "limpeza",
            "tipo_contrato": "pontual",
            "cliente_empresa": None,
            "dias_semana": ["sab"],
            "horario_inicio": None,
            "quantidade_pessoas": 4,
            "data_inicio_desejada": "2030-04-20",
        },
        "esperado_estado": {"confirmada": True, "pessoa_fisica": True},
    },
    {
        "chave": "email_cnpj_invalidos",
        "nome": "E-mail e CNPJ digitados errados antes do certo",
        "mensagens": [
            "oi",
            "zeladoria",
            "Carlos Teste",
            "Edifício Teste Gama",
            "Biguaçu",
            "pular",
            "mensal",
            "seg a sex",
            "7 às 16",
            "1",
            "pular",
            "pular",
            "carlos@",
            "carlos@teste.com.br",
            "11.111.111/1111-11",
            "11222333000181",
            "sim",
        ],
        "esperado": {
            "tipo_servico": "zeladoria",
            "dias_semana": ["seg", "ter", "qua", "qui", "sex"],
            "horario_inicio": "07:00",
            "horario_fim": "16:00",
            "cliente_email": "carlos@teste.com.br",
            "cliente_cnpj": "11.222.333/0001-81",
        },
        "esperado_estado": {"confirmada": True},
    },
    {
        "chave": "pergunta_preco",
        "nome": "Cliente pergunta o preço no meio da conversa",
        "mensagens": [
            "Quanto custa uma recepcionista?",
            "Paula Teste",
            "quanto fica por mês?",
            "Clínica Teste Delta",
            "Florianópolis",
            "pular",
            "contínuo",
            "segunda a sexta",
            "8h às 12h",
            "pular",
            "pular",
            "pular",
            "pular",
            "sim",
        ],
        "esperado": {
            "tipo_servico": "recepcao",
            "quantidade_pessoas": 1,  # "uma recepcionista" na primeira mensagem
            "cliente_nome": "Paula Teste",
            "cliente_empresa": "Clínica Teste Delta",
            "turno": "manha",
        },
        "esperado_estado": {"confirmada": True},
    },
    {
        "chave": "corrige_na_confirmacao",
        "nome": "Cliente corrige a cidade no resumo final",
        "mensagens": [
            "boa tarde",
            "jardinagem",
            "Pedro Teste",
            "Condomínio Teste Épsilon",
            "Florianópolis",
            "pular",
            "pontual",
            "sábado",
            "8h às 12h",
            "2",
            "Roçada e poda",
            "pular",
            "pular",
            "pular",
            "não",
            "cidade",
            "Palhoça",
            "sim",
        ],
        "esperado": {"tipo_servico": "jardinagem", "cidade": "Palhoça", "tipo_contrato": "pontual"},
        "esperado_estado": {"confirmada": True},
    },
    {
        "chave": "pede_atendente",
        "nome": "Cliente pede para falar com uma pessoa",
        "mensagens": [
            "Oi",
            "portaria",
            "Lucas Teste",
            "quero falar com um atendente",
            "alô?",
        ],
        "esperado": {"tipo_servico": "portaria", "cliente_nome": "Lucas Teste"},
        "esperado_estado": {"pediu_atendente": True, "etapa": "atendente", "confirmada": False},
    },
    {
        "chave": "desiste",
        "nome": "Cliente desiste no meio",
        "mensagens": ["Oi", "limpeza", "Rita Teste", "cancelar"],
        "esperado": {"tipo_servico": "limpeza"},
        "esperado_estado": {"cancelada": True, "etapa": "encerrada", "confirmada": False},
    },
]

CENARIOS_POR_CHAVE = {c["chave"]: c for c in CENARIOS}


def verificar(cenario: dict, estado: dict) -> list[dict]:
    """Compara o que o agente anotou com o esperado do cenario."""
    resultado = []
    dados = estado.get("dados", {})
    for campo, esperado in cenario.get("esperado", {}).items():
        obtido = dados.get(campo)
        resultado.append({"campo": campo, "esperado": esperado, "obtido": obtido, "ok": obtido == esperado})
    for campo, esperado in cenario.get("esperado_estado", {}).items():
        obtido = estado.get(campo)
        resultado.append({"campo": f"({campo})", "esperado": esperado, "obtido": obtido, "ok": obtido == esperado})
    return resultado
