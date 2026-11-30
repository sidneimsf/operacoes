"""
Regras das propostas comerciais (menu Gerencia > Proposta Comercial):
calculo do valor mensal de cada linha, textos automaticos de frequencia e
carga horaria, sugestao de preco pela tabela e numeracao. Usado pelas rotas
em main.py e pelo PDF em proposta_pdf.py.
"""

from datetime import date

DIAS_SEMANA = [
    {"chave": "seg", "label": "Segunda", "curto": "Seg"},
    {"chave": "ter", "label": "Terça", "curto": "Ter"},
    {"chave": "qua", "label": "Quarta", "curto": "Qua"},
    {"chave": "qui", "label": "Quinta", "curto": "Qui"},
    {"chave": "sex", "label": "Sexta", "curto": "Sex"},
    {"chave": "sab", "label": "Sábado", "curto": "Sáb"},
    {"chave": "dom", "label": "Domingo", "curto": "Dom"},
]
ORDEM_DIAS = [d["chave"] for d in DIAS_SEMANA]
LABEL_DIA = {d["chave"]: d["label"] for d in DIAS_SEMANA}

MODOS_CALCULO = [
    {
        "chave": "posto",
        "label": "Posto fixo (valor da hora)",
        "explicacao": "Quantidade × horas por dia × vezes por semana × semanas no mês × valor da hora",
    },
    {
        "chave": "visita",
        "label": "Pacote por visita",
        "explicacao": "Quantidade × vezes por semana × semanas no mês × valor por visita",
    },
    {
        "chave": "fixo",
        "label": "Valor mensal fechado",
        "explicacao": "Valor mensal digitado direto, sem conta",
    },
]
CHAVES_MODO_CALCULO = {m["chave"] for m in MODOS_CALCULO}

STATUS_PROPOSTA = [
    {"chave": "rascunho", "label": "Rascunho"},
    {"chave": "enviada", "label": "Enviada"},
    {"chave": "aceita", "label": "Aceita"},
    {"chave": "recusada", "label": "Recusada"},
]
CHAVES_STATUS_PROPOSTA = {s["chave"] for s in STATUS_PROPOSTA}

# media de semanas num mes (52 semanas / 12 meses)
SEMANAS_MES_PADRAO = 4.33

MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]

# dados fixos da empresa que aparecem no PDF
EMPRESA_PROPOSTA = {
    "razao_social": "CORDSUL SERVICOS ESPECIALIZADOS LTDA",
    "cnpj": "20.818.006/0001-88",
    "fone": "(48) 3209-7200",
    "site": "www.cordsul.com.br",
    "email": "comercial@cordsul.com",
    "endereco": "Rua Souza Dutra, 145 – Sala 411 – Estreito, Florianópolis/SC.",
}


def ordenar_dias(dias: list[str] | None) -> list[str]:
    return [d for d in ORDEM_DIAS if d in set(dias or [])]


def vezes_efetivas(dias: list[str] | None, vezes_por_semana: int | None) -> int:
    """Dias marcados mandam; sem dias marcados vale o numero digitado (ex: '1x por semana')."""
    dias = ordenar_dias(dias)
    if dias:
        return len(dias)
    return vezes_por_semana or 0


def calcular_item(
    modo: str,
    quantidade: int,
    vezes_por_semana: int,
    horas_por_dia: float | None,
    valor_hora: float | None,
    valor_visita: float | None,
    semanas_mes: float,
    valor_fixo: float | None,
) -> dict:
    """Valor mensal calculado de uma linha e a memoria da conta (para mostrar na tela)."""
    quantidade = quantidade or 0
    if modo == "posto":
        horas_mes = (horas_por_dia or 0) * vezes_por_semana * semanas_mes
        valor = quantidade * horas_mes * (valor_hora or 0)
        return {
            "valor": round(valor, 2),
            "horas_mes": round(horas_mes, 2),
            "memoria": (
                f"{quantidade} × {formatar_numero(horas_por_dia or 0)}h × {vezes_por_semana}x/sem × "
                f"{formatar_numero(semanas_mes)} sem = {formatar_numero(quantidade * horas_mes)}h/mês "
                f"× {formatar_moeda(valor_hora or 0)}/h"
            ),
        }
    if modo == "visita":
        visitas_mes = vezes_por_semana * semanas_mes
        valor = quantidade * visitas_mes * (valor_visita or 0)
        return {
            "valor": round(valor, 2),
            "visitas_mes": round(visitas_mes, 2),
            "memoria": (
                f"{quantidade} × {vezes_por_semana}x/sem × {formatar_numero(semanas_mes)} sem = "
                f"{formatar_numero(quantidade * visitas_mes)} visitas/mês × {formatar_moeda(valor_visita or 0)}/visita"
            ),
        }
    return {"valor": round(valor_fixo or 0, 2), "memoria": "Valor mensal fechado"}


def _juntar(nomes: list[str]) -> str:
    if len(nomes) == 1:
        return nomes[0]
    return ", ".join(nomes[:-1]) + " e " + nomes[-1]


def texto_frequencia(dias: list[str] | None, vezes_por_semana: int | None) -> str:
    """'Segunda a sexta-feira', 'Segunda, quarta e sexta-feira', '1x por semana (terça-feira)'..."""
    dias = ordenar_dias(dias)
    if not dias:
        vezes = vezes_por_semana or 0
        return f"{vezes}x por semana" if vezes else "—"

    indices = [ORDEM_DIAS.index(d) for d in dias]
    sufixo = lambda d: LABEL_DIA[d] + ("-feira" if d not in ("sab", "dom") else "")  # noqa: E731
    sequencia = indices == list(range(indices[0], indices[0] + len(indices)))

    if len(dias) == 1:
        return f"1x por semana ({sufixo(dias[0]).lower()})"
    if sequencia and len(dias) >= 3:
        return f"{LABEL_DIA[dias[0]]} a {sufixo(dias[-1]).lower()}"
    nomes = [LABEL_DIA[d] for d in dias]
    # "-feira" so no ultimo, como no modelo: "Segunda, quarta e sexta-feira"
    if dias[-1] not in ("sab", "dom"):
        nomes[-1] = sufixo(dias[-1])
    texto = _juntar(nomes)
    return texto[0] + texto[1:].lower()


def texto_carga_horaria(modo: str, horas_por_dia: float | None) -> str:
    if not horas_por_dia:
        return "—"
    horas = formatar_numero(horas_por_dia)
    horas = horas.zfill(2) if horas.isdigit() else horas
    unidade = "hora" if horas_por_dia == 1 else "horas"
    return f"{horas} {unidade} por visita" if modo == "visita" else f"{horas} {unidade} diárias"


def sugerir_preco(tabela: list, funcao: str, modo: str, vezes: int, horas_por_dia: float | None):
    """Linha da tabela de precos que melhor casa com a proposta: mesma funcao,
    modo e vezes por semana; prefere a mesma carga horaria, depois a linha
    'qualquer carga'. Sem linha exata, usa a frequencia mais proxima da mesma
    funcao e modo."""
    funcao_norm = (funcao or "").strip().lower()
    candidatas = [t for t in tabela if t.funcao.strip().lower() == funcao_norm and t.modo_calculo == modo]
    if not candidatas:
        return None

    def pontuacao(t):
        diferenca_vezes = abs(t.vezes_por_semana - vezes)
        if t.horas_por_dia is None:
            diferenca_horas = 0.5  # vale para qualquer carga, mas perde para a carga exata
        elif horas_por_dia is not None and abs(t.horas_por_dia - horas_por_dia) < 0.01:
            diferenca_horas = 0
        else:
            diferenca_horas = 1 + abs((t.horas_por_dia or 0) - (horas_por_dia or 0)) / 100
        return (diferenca_vezes, diferenca_horas)

    melhor = min(candidatas, key=pontuacao)
    return {"linha": melhor, "exata": pontuacao(melhor)[0] == 0}


def proximo_numero(numeros_existentes: list[str], hoje: date) -> str:
    """AAAA-NNNN, sequencial dentro do ano."""
    prefixo = f"{hoje.year}-"
    maior = 0
    for n in numeros_existentes:
        if n and n.startswith(prefixo) and n[len(prefixo):].isdigit():
            maior = max(maior, int(n[len(prefixo):]))
    return f"{prefixo}{maior + 1:04d}"


def data_por_extenso(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def formatar_moeda(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_numero(valor: float) -> str:
    """4.33 -> '4,33'; 6.0 -> '6'"""
    if float(valor).is_integer():
        return str(int(valor))
    return f"{valor:.2f}".rstrip("0").rstrip(".").replace(".", ",")
