"""
PDF do cronograma de atividades de um cliente, pra imprimir e deixar no
posto ou mandar pro cliente. A4 paisagem, feito pra caber em uma pagina:
cabecalho com a empresa (logo, razao social, CNPJ), dados do cliente e do
servico, a tabela atividade x dia da semana, observacoes e assinaturas.

Pra caber em uma folha a tabela vai diminuindo a fonte; se ainda nao couber
ela e dividida em duas colunas lado a lado; so em ultimo caso (cronograma
muito grande) passa pra mais de uma pagina.
"""

import io
import os
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Flowable, Paragraph, Table, TableStyle

from propostas import EMPRESA_PROPOSTA

VERMELHO = colors.HexColor("#D7282F")
MARINHO = colors.HexColor("#172049")
TEXTO = colors.HexColor("#2B2F3A")
CINZA = colors.HexColor("#6B7280")
BORDA = colors.HexColor("#DDE0E8")
FUNDO_CARD = colors.HexColor("#F4F5F9")
FUNDO_GRUPO = colors.HexColor("#FBE9EA")
FUNDO_ZEBRA = colors.HexColor("#F8F9FB")
FUNDO_FDS = colors.HexColor("#EEF0F5")
FUNDO_MARCADO = colors.HexColor("#E6E9F3")
BRANCO = colors.white

LARGURA, ALTURA = landscape(A4)
MARGEM = 28
LARGURA_UTIL = LARGURA - 2 * MARGEM
VAO_COLUNAS = 14  # espaco entre as duas tabelas no modo duas colunas
ALTURA_RODAPE = 74  # assinaturas + linha de emissao

BRASILIA = timezone(timedelta(hours=-3))
PASTA_APP = os.path.dirname(os.path.abspath(__file__))
LOGO_CORDSUL = os.path.join(PASTA_APP, "proposta_modelo", "logo.png")
LOGO_GRUPO = os.path.join(PASTA_APP, "static", "logo-starsul.png")

DIAS = [
    ("segunda", "Segunda", "Seg"),
    ("terca", "Terça", "Ter"),
    ("quarta", "Quarta", "Qua"),
    ("quinta", "Quinta", "Qui"),
    ("sexta", "Sexta", "Sex"),
    ("sabado", "Sábado", "Sáb"),
    ("domingo", "Domingo", "Dom"),
]
COLUNAS_FDS = (6, 7)  # sabado e domingo (coluna 0 e a atividade)

ESTILO_ROTULO = ParagraphStyle("rotulo", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=VERMELHO)
ESTILO_INFO = ParagraphStyle("info", fontName="Helvetica", fontSize=8.4, leading=11, textColor=TEXTO)
ESTILO_EMPRESA = ParagraphStyle("empresa", fontName="Helvetica", fontSize=8, leading=10.5, textColor=CINZA, alignment=TA_RIGHT)
ESTILO_OBS = ParagraphStyle("obs", fontName="Helvetica", fontSize=8.4, leading=11, textColor=TEXTO)


def _t(texto) -> str:
    """Texto do usuario pronto pra ir dentro de um Paragraph."""
    return escape(str(texto)) if texto else ""


def _data_br(momento: datetime | None) -> str:
    if momento is None:
        return ""
    if momento.tzinfo is not None:
        momento = momento.astimezone(BRASILIA)
    return momento.strftime("%d/%m/%Y")


def _texto_espacado(c, x, y, texto, fonte, tamanho, cor, espaco=0.0):
    t = c.beginText(x, y)
    t.setFont(fonte, tamanho)
    t.setCharSpace(espaco)
    t.setFillColor(cor)
    t.textOut(texto)
    t.setCharSpace(0)
    c.drawText(t)


def _paragrafo(c, html, estilo, x, y_topo, largura) -> float:
    p = Paragraph(html, estilo)
    _, altura = p.wrap(largura, 10_000)
    p.drawOn(c, x, y_topo - altura)
    return altura


def _endereco_cliente(cliente) -> str:
    cidade = cliente.cidade or cliente.municipio
    cidade_uf = f"{cidade}/{cliente.uf}" if cidade and cliente.uf else (cidade or cliente.uf or "")
    partes = [cliente.endereco, cliente.bairro, cidade_uf, f"CEP {cliente.cep}" if cliente.cep else None]
    return " – ".join(p for p in partes if p)


class Marca(Flowable):
    """Bolinha marinho com um check branco: o dia em que a atividade e feita.
    Desenhada a mao (nao com fonte de simbolos) pra sair igual em qualquer leitor de PDF."""

    def __init__(self, diametro: float):
        super().__init__()
        self.diametro = diametro

    def wrap(self, largura_disponivel, altura_disponivel):
        self.largura_celula = largura_disponivel
        return largura_disponivel, self.diametro

    def draw(self):
        c, d = self.canv, self.diametro
        cx, cy = self.largura_celula / 2, d / 2
        c.setFillColor(MARINHO)
        c.circle(cx, cy, d / 2, stroke=0, fill=1)
        c.setStrokeColor(BRANCO)
        c.setLineWidth(max(0.8, d * 0.13))
        c.setLineCap(1)
        c.setLineJoin(1)
        caminho = c.beginPath()
        caminho.moveTo(cx - d * 0.24, cy + d * 0.01)
        caminho.lineTo(cx - d * 0.06, cy - d * 0.18)
        caminho.lineTo(cx + d * 0.25, cy + d * 0.17)
        c.drawPath(caminho, stroke=1, fill=0)


# ---------------------------------------------------------------------------
# tabela atividade x dia
# ---------------------------------------------------------------------------

def _montar_tabela(grupos: list[dict], largura: float, fonte: float, compacta: bool) -> Table:
    """Uma tabela com cabecalho de dias, uma faixa por grupo e uma linha por atividade."""
    largura_dia = (30 if compacta else 50) * min(1.0, fonte / 8.5) + (6 if compacta else 8)
    largura_atividade = largura - 7 * largura_dia
    padding = max(1.6, fonte * 0.36)

    estilo_atividade = ParagraphStyle("ativ", fontName="Helvetica", fontSize=fonte, leading=fonte * 1.22, textColor=TEXTO)
    estilo_grupo = ParagraphStyle("grupo", fontName="Helvetica-Bold", fontSize=fonte, leading=fonte * 1.22, textColor=VERMELHO)
    estilo_cab = ParagraphStyle("cab", fontName="Helvetica-Bold", fontSize=fonte * 0.92, leading=fonte * 1.1, textColor=BRANCO, alignment=TA_CENTER)
    estilo_cab_esq = ParagraphStyle("cab_esq", parent=estilo_cab, alignment=0)

    dados = [[Paragraph("ATIVIDADE", estilo_cab_esq)] + [
        Paragraph((curto if compacta else nome).upper(), estilo_cab) for _, nome, curto in DIAS
    ]]
    comandos = [
        ("BACKGROUND", (0, 0), (-1, 0), MARINHO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        # celulas vazias usam a fonte da tabela: sem isso ficam com 10pt e a linha nao encolhe
        ("FONTSIZE", (0, 0), (-1, -1), fonte),
        ("LEADING", (0, 0), (-1, -1), fonte * 1.22),
        ("TOPPADDING", (0, 0), (-1, -1), padding),
        ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDA),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDA),
    ]

    linha = 1
    for grupo in grupos:
        dados.append([Paragraph(_t(grupo.get("nome", "")).upper(), estilo_grupo)] + [""] * 7)
        comandos += [
            ("SPAN", (0, linha), (-1, linha)),
            ("BACKGROUND", (0, linha), (-1, linha), FUNDO_GRUPO),
            ("LINEBEFORE", (0, linha), (0, linha), 2.2, VERMELHO),
        ]
        linha += 1
        for i, atividade in enumerate(grupo.get("atividades") or []):
            dias = set(atividade.get("dias") or [])
            celulas = [Paragraph(_t(atividade.get("descricao", "")), estilo_atividade)]
            for coluna, (chave, _, _) in enumerate(DIAS, start=1):
                if chave in dias:
                    celulas.append(Marca(fonte * 1.15))
                    comandos.append(("BACKGROUND", (coluna, linha), (coluna, linha), FUNDO_MARCADO))
                else:
                    celulas.append("")
                    if coluna in COLUNAS_FDS:
                        comandos.append(("BACKGROUND", (coluna, linha), (coluna, linha), FUNDO_FDS))
                    elif i % 2 == 1:
                        comandos.append(("BACKGROUND", (coluna, linha), (coluna, linha), FUNDO_ZEBRA))
            if i % 2 == 1:
                comandos.append(("BACKGROUND", (0, linha), (0, linha), FUNDO_ZEBRA))
            dados.append(celulas)
            linha += 1

    comandos.append(("LINEBEFORE", (1, 0), (-1, -1), 0.4, BORDA))
    tabela = Table(dados, colWidths=[largura_atividade] + [largura_dia] * 7, repeatRows=1)
    tabela.setStyle(TableStyle(comandos))
    return tabela


def _altura(tabela: Table, largura: float) -> float:
    return tabela.wrap(largura, 100_000)[1]


def _dividir_em_duas(grupos: list[dict]) -> tuple[list[dict], list[dict]]:
    """Divide os grupos em duas colunas com quantidades de linhas parecidas.
    Um grupo grande pode ser partido no meio (a segunda parte leva '(cont.)')."""
    total = sum(1 + len(g.get("atividades") or []) for g in grupos)
    metade = total / 2
    esquerda, direita, contagem = [], [], 0
    for grupo in grupos:
        atividades = grupo.get("atividades") or []
        tamanho = 1 + len(atividades)
        if contagem >= metade:
            direita.append(grupo)
        elif contagem + tamanho <= metade + 1:
            esquerda.append(grupo)
            contagem += tamanho
        else:
            corte = max(1, int(metade - contagem))
            esquerda.append({**grupo, "atividades": atividades[:corte]})
            direita.append({**grupo, "nome": f"{grupo.get('nome', '')} (cont.)", "atividades": atividades[corte:]})
            contagem = metade
    return esquerda, direita


# ---------------------------------------------------------------------------
# gerador
# ---------------------------------------------------------------------------

class GeradorCronograma:
    def __init__(self, cliente, cronograma):
        self.cliente = cliente
        self.empresa = cliente.empresa
        self.cronograma = cronograma
        self.grupos = [g for g in (cronograma.grupos or []) if g.get("atividades")]
        self.buffer = io.BytesIO()
        self.c = canvas.Canvas(self.buffer, pagesize=(LARGURA, ALTURA))
        self.c.setTitle(f"Cronograma de atividades - {cliente.nome}")
        self.c.setAuthor(self.empresa.razao_social or self.empresa.nome)
        self.pagina = 1

    @property
    def eh_cordsul(self) -> bool:
        return "CORDSUL" in (self.empresa.nome or "").upper()

    # ---- cabecalho ----
    def _cabecalho(self, completo: bool) -> float:
        """Desenha o cabecalho; devolve o y logo abaixo dele."""
        c = self.c
        topo = ALTURA - MARGEM
        altura_logo = 54 if completo else 36

        caminho = LOGO_CORDSUL if self.eh_cordsul else LOGO_GRUPO
        logo = ImageReader(caminho)
        lw, lh = logo.getSize()
        largura_logo = min(altura_logo * lw / lh, 110 if completo else 74)
        altura_real = largura_logo * lh / lw
        c.drawImage(logo, MARGEM, topo - altura_logo + (altura_logo - altura_real) / 2,
                    width=largura_logo, height=altura_real, mask="auto")

        x_titulo = MARGEM + largura_logo + 16
        largura_empresa = 250
        largura_titulo = LARGURA - MARGEM - largura_empresa - 12 - x_titulo
        rotulo = "CRONOGRAMA DE ATIVIDADES" if completo else f"CRONOGRAMA DE ATIVIDADES · CONTINUAÇÃO · PÁG. {self.pagina}"
        _texto_espacado(c, x_titulo, topo - 13, rotulo, "Helvetica-Bold", 8, VERMELHO, 2.2)
        nome, tamanho = self.cliente.nome.upper(), 19 if completo else 14
        while stringWidth(nome, "Helvetica-Bold", tamanho) > largura_titulo and tamanho > 9:
            tamanho -= 0.5
        c.setFillColor(MARINHO)
        c.setFont("Helvetica-Bold", tamanho)
        c.drawString(x_titulo, topo - 17 - tamanho, nome)

        e = self.empresa
        linhas = [f"<font name='Helvetica-Bold' color='#172049' size='9'>{_t(e.razao_social or e.nome)}</font>"]
        if e.cnpj:
            linhas.append(f"CNPJ {_t(e.cnpj)}")
        if self.eh_cordsul and completo:
            p = EMPRESA_PROPOSTA
            linhas.append(_t(p["endereco"]))
            linhas.append(f"{_t(p['fone'])} · {_t(p['site'])}")
        _paragrafo(c, "<br/>".join(linhas), ESTILO_EMPRESA, LARGURA - MARGEM - largura_empresa, topo - 2, largura_empresa)

        base = topo - altura_logo - 8
        c.setFillColor(VERMELHO)
        c.rect(MARGEM, base, 46, 2.6, stroke=0, fill=1)
        c.setStrokeColor(BORDA)
        c.setLineWidth(0.8)
        c.line(MARGEM + 50, base + 1.3, LARGURA - MARGEM, base + 1.3)
        return base - 10

    # ---- cartoes de dados do cliente e do servico ----
    def _cartoes(self, y_topo: float) -> float:
        c, cl, cr = self.c, self.cliente, self.cronograma

        def linha(rotulo, valor):
            return f"<font name='Helvetica-Bold' color='#172049'>{rotulo}:</font> {_t(valor)}" if valor else None

        contato = " · ".join(p for p in [cl.responsavel_nome, cl.responsavel_telefone] if p)
        cliente_linhas = [
            linha("Cliente", cl.nome),
            linha("CNPJ", cl.cnpj),
            linha("Endereço", _endereco_cliente(cl)),
            linha("Contato", contato),
        ]
        servico_linhas = [
            linha("Supervisor responsável", cr.responsavel),
            linha("Colaborador", cr.funcionario),
            linha("Carga horária", cr.carga_horaria),
        ]
        cartoes = [
            ("DADOS DO CLIENTE", [l for l in cliente_linhas if l], LARGURA_UTIL * 0.58),
            ("DADOS DO SERVIÇO", [l for l in servico_linhas if l] or ["—"], LARGURA_UTIL * 0.42 - 10),
        ]

        pad = 9
        alturas = []
        for rotulo, linhas, largura in cartoes:
            corpo = Paragraph("<br/>".join(linhas), ESTILO_INFO).wrap(largura - 2 * pad, 10_000)[1]
            alturas.append(pad + 10 + corpo + pad)
        altura = max(alturas)

        x = MARGEM
        for rotulo, linhas, largura in cartoes:
            c.setFillColor(FUNDO_CARD)
            c.roundRect(x, y_topo - altura, largura, altura, 5, stroke=0, fill=1)
            c.setFillColor(VERMELHO)
            c.rect(x, y_topo - altura + 6, 2.4, altura - 12, stroke=0, fill=1)
            _texto_espacado(c, x + pad, y_topo - pad - 6, rotulo, "Helvetica-Bold", 6.8, VERMELHO, 1.4)
            _paragrafo(c, "<br/>".join(linhas), ESTILO_INFO, x + pad, y_topo - pad - 11, largura - 2 * pad)
            x += largura + 10
        return y_topo - altura - 12

    # ---- observacoes ----
    def _html_observacoes(self) -> str | None:
        obs = (self.cronograma.observacoes or "").strip()
        return _t(obs).replace("\n", "<br/>") if obs else None

    def _altura_observacoes(self) -> float:
        html = self._html_observacoes()
        if not html:
            return 0
        return Paragraph(html, ESTILO_OBS).wrap(LARGURA_UTIL - 24, 10_000)[1] + 30

    def _observacoes(self, y_topo: float):
        html = self._html_observacoes()
        if not html:
            return
        altura = self._altura_observacoes() - 10
        c = self.c
        c.setFillColor(FUNDO_GRUPO)
        c.roundRect(MARGEM, y_topo - altura, LARGURA_UTIL, altura, 5, stroke=0, fill=1)
        _texto_espacado(c, MARGEM + 12, y_topo - 13, "OBSERVAÇÕES", "Helvetica-Bold", 6.8, VERMELHO, 1.4)
        _paragrafo(c, html, ESTILO_OBS, MARGEM + 12, y_topo - 17, LARGURA_UTIL - 24)

    # ---- rodape ----
    def _rodape(self, com_assinaturas: bool):
        c = self.c
        if com_assinaturas:
            y = MARGEM + 40
            largura = 230
            assinaturas = [
                (MARGEM + 40, "Responsável pelo cliente"),
                (LARGURA - MARGEM - 40 - largura, f"Supervisor responsável{' – ' + self.cronograma.responsavel if self.cronograma.responsavel else ''}"),
            ]
            c.setStrokeColor(CINZA)
            c.setLineWidth(0.6)
            for x, texto in assinaturas:
                c.line(x, y, x + largura, y)
                c.setFont("Helvetica", 7.5)
                c.setFillColor(CINZA)
                c.drawCentredString(x + largura / 2, y - 10, texto[:70])

        c.setStrokeColor(BORDA)
        c.setLineWidth(0.6)
        c.line(MARGEM, MARGEM + 6, LARGURA - MARGEM, MARGEM + 6)
        c.setFont("Helvetica", 6.8)
        c.setFillColor(CINZA)
        cr = self.cronograma
        atualizado = f"Atualizado em {_data_br(cr.atualizado_em)}"
        if cr.atualizado_por is not None:
            atualizado += f" por {cr.atualizado_por.nome}"
        c.drawString(MARGEM, MARGEM - 4, f"Emitido em {_data_br(datetime.now(BRASILIA))}  ·  {atualizado}")
        c.drawRightString(LARGURA - MARGEM, MARGEM - 4, f"{self.empresa.razao_social or self.empresa.nome}  ·  página {self.pagina}")

    # ---- montagem ----
    def _escolher_layout(self, altura_disponivel: float):
        """Tenta uma coluna e depois duas, diminuindo a fonte; None se nada couber."""
        for fonte in (10, 9.5, 9, 8.5, 8, 7.5, 7):
            tabela = _montar_tabela(self.grupos, LARGURA_UTIL, fonte, compacta=False)
            if _altura(tabela, LARGURA_UTIL) <= altura_disponivel:
                return [tabela], LARGURA_UTIL
        largura = (LARGURA_UTIL - VAO_COLUNAS) / 2
        esquerda, direita = _dividir_em_duas(self.grupos)
        for fonte in (8.5, 8, 7.5, 7, 6.5, 6, 5.5):
            tabelas = [_montar_tabela(lado, largura, fonte, compacta=True) for lado in (esquerda, direita) if lado]
            if max(_altura(t, largura) for t in tabelas) <= altura_disponivel:
                return tabelas, largura
        return None

    def gerar(self) -> bytes:
        c = self.c
        y = self._cabecalho(completo=True)
        y = self._cartoes(y)
        altura_obs = self._altura_observacoes()
        limite = MARGEM + ALTURA_RODAPE

        layout = self._escolher_layout(y - limite - altura_obs)
        if layout is not None:
            tabelas, largura = layout
            x = MARGEM
            fundo_tabelas = y
            for tabela in tabelas:
                altura = _altura(tabela, largura)
                tabela.drawOn(c, x, y - altura)
                fundo_tabelas = min(fundo_tabelas, y - altura)
                x += largura + VAO_COLUNAS
            self._observacoes(fundo_tabelas - 12)
            self._rodape(com_assinaturas=True)
        else:
            self._gerar_varias_paginas(y, limite)

        c.showPage()
        c.save()
        return self.buffer.getvalue()

    def _gerar_varias_paginas(self, y: float, limite: float):
        """Cronograma grande demais pra uma folha: uma coluna, fonte pequena, quebrando a
        tabela. As folhas do meio usam a altura toda; assinaturas so na ultima."""
        c = self.c
        limite_meio = MARGEM + 18  # so a linha de emissao embaixo
        restante = _montar_tabela(self.grupos, LARGURA_UTIL, 7.5, compacta=False)
        while restante is not None:
            espaco = y - limite_meio
            altura = _altura(restante, LARGURA_UTIL)
            if altura <= espaco:
                restante.drawOn(c, MARGEM, y - altura)
                y = y - altura - 12
                break
            partes = restante.split(LARGURA_UTIL, espaco)
            if len(partes) < 2:  # nem uma linha cabe: desenha o que der e segue
                restante.drawOn(c, MARGEM, max(limite_meio, y - altura))
                y = limite_meio
                break
            partes[0].drawOn(c, MARGEM, y - _altura(partes[0], LARGURA_UTIL))
            restante = partes[1]
            self._nova_pagina()
            y = self._cabecalho(completo=False)

        if self._altura_observacoes() > y - limite:
            self._nova_pagina()
            y = self._cabecalho(completo=False)
        self._observacoes(y)
        self._rodape(com_assinaturas=True)

    def _nova_pagina(self):
        self._rodape(com_assinaturas=False)
        self.c.showPage()
        self.pagina += 1


def gerar_cronograma_pdf(cliente, cronograma) -> bytes:
    """Recebe o Cliente (com empresa carregada) e o ClienteCronograma."""
    return GeradorCronograma(cliente, cronograma).gerar()
