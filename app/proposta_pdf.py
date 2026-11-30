"""
PDF da proposta comercial, redesenhado a partir do modelo "Proposta CORDSUL -
Opcao B (Clean Vermelha)": capa, apresentacao, compromissos, objeto (tabela
de valores) + condicoes, parceiros e contato. Recebe o dicionario de
main.serializar_proposta. As imagens (logo, fotos, parceiros) foram
recortadas do PDF modelo e ficam em proposta_modelo/.
"""

import io
import os
from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from propostas import EMPRESA_PROPOSTA, data_por_extenso, formatar_moeda

VERMELHO = colors.HexColor("#D7282F")
MARINHO = colors.HexColor("#172049")
TEXTO = colors.HexColor("#2B2F3A")
CINZA = colors.HexColor("#6B7280")
CINZA_CLARO = colors.HexColor("#C5C8D0")
BORDA = colors.HexColor("#E3E5EC")
FUNDO_CINZA = colors.HexColor("#F1F2F7")
BRANCO = colors.white

LARGURA, ALTURA = A4
MARGEM_X = 51
LARGURA_UTIL = LARGURA - 2 * MARGEM_X
TOPO_CONTEUDO = ALTURA - 105  # abaixo do cabecalho das paginas internas
RODAPE_LIMITE = 60  # nada de conteudo abaixo disso (rodape)

PASTA_MODELO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "proposta_modelo")


def _imagem(nome: str) -> ImageReader:
    return ImageReader(os.path.join(PASTA_MODELO, nome))


ESTILO_CORPO = ParagraphStyle("corpo", fontName="Helvetica", fontSize=10, leading=15.5, textColor=TEXTO)
ESTILO_CORPO_CARD = ParagraphStyle("corpo_card", parent=ESTILO_CORPO, fontSize=9.6, leading=15)
ESTILO_DESTAQUE = ParagraphStyle("destaque", fontName="Helvetica", fontSize=11.5, leading=17, textColor=MARINHO)
ESTILO_CELULA = ParagraphStyle("celula", fontName="Helvetica", fontSize=9, leading=11.5, textColor=TEXTO, alignment=TA_LEFT)
ESTILO_CELULA_FUNCAO = ParagraphStyle("celula_funcao", parent=ESTILO_CELULA, fontName="Helvetica-Bold", textColor=MARINHO)


# ---------------------------------------------------------------------------
# primitivas
# ---------------------------------------------------------------------------

def _texto_espacado(c, x, y, texto, fonte, tamanho, cor, espaco=0.0, alinhamento="esquerda"):
    """Texto com espacamento entre letras (os rotulos do modelo: C O T A C A O...)."""
    largura = stringWidth(texto, fonte, tamanho) + espaco * max(len(texto) - 1, 0)
    if alinhamento == "centro":
        x -= largura / 2
    elif alinhamento == "direita":
        x -= largura
    t = c.beginText(x, y)
    t.setFont(fonte, tamanho)
    t.setCharSpace(espaco)
    t.setFillColor(cor)
    t.textOut(texto)
    t.setCharSpace(0)  # o espacamento fica no estado do PDF: zera para nao vazar no resto da pagina
    c.drawText(t)
    return largura


def _paragrafo(c, texto_html, estilo, x, y_topo, largura):
    """Desenha um paragrafo com o topo em y_topo; devolve a altura usada."""
    p = Paragraph(texto_html, estilo)
    _, altura = p.wrap(largura, 10_000)
    p.drawOn(c, x, y_topo - altura)
    return altura


def _altura_paragrafo(texto_html, estilo, largura):
    return Paragraph(texto_html, estilo).wrap(largura, 10_000)[1]


def _tres_barras(c, x, y, largura, altura_barra=2.6, vao=2.4, cor=VERMELHO):
    """As tres barrinhas vermelhas do modelo (y = base da barra de baixo)."""
    c.setFillColor(cor)
    for i in range(3):
        c.rect(x, y + i * (altura_barra + vao), largura, altura_barra, stroke=0, fill=1)


def _faixa_rodape_marinho(c):
    """Faixa azul-marinho do rodape da capa e da contracapa."""
    c.setFillColor(MARINHO)
    c.rect(0, 0, LARGURA, 40, stroke=0, fill=1)
    _tres_barras(c, 165, 13, 45, altura_barra=2.2, vao=2.2)
    _tres_barras(c, 385, 13, 45, altura_barra=2.2, vao=2.2)
    _texto_espacado(c, LARGURA / 2, 17, "WWW.CORDSUL.COM.BR", "Helvetica-Bold", 7.5, BRANCO, 2.2, "centro")


def _titulo_secao(c, y_topo, numero, titulo):
    """'01' cinza + titulo marinho + tracinho vermelho; devolve o y abaixo."""
    c.setFillColor(CINZA_CLARO)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(MARGEM_X, y_topo - 13, numero)
    c.setFillColor(MARINHO)
    c.setFont("Helvetica-Bold", 16.5)
    c.drawString(MARGEM_X, y_topo - 32, titulo)
    c.setFillColor(VERMELHO)
    c.rect(MARGEM_X, y_topo - 44, 40, 3, stroke=0, fill=1)
    return y_topo - 62


# ---------------------------------------------------------------------------
# paginas
# ---------------------------------------------------------------------------

class GeradorProposta:
    def __init__(self, dados: dict, total_paginas: int | None):
        self.d = dados
        self.total_paginas = total_paginas
        self.buffer = io.BytesIO()
        self.c = canvas.Canvas(self.buffer, pagesize=A4)
        self.c.setTitle(f"Proposta Comercial {dados['numero']} - {dados['cliente_nome']}")
        self.c.setAuthor(EMPRESA_PROPOSTA["razao_social"])
        self.pagina = 1

    # ---- estrutura das paginas internas ----
    def _cabecalho(self):
        c = self.c
        c.drawImage(_imagem("logo.png"), MARGEM_X, ALTURA - 76, width=69, height=59, mask="auto")
        _texto_espacado(c, 490, ALTURA - 42, "PROPOSTA COMERCIAL", "Helvetica", 7.2, CINZA, 1.8, "direita")
        nome, tamanho, espaco = self.d["cliente_nome"].upper(), 7.2, 1.8
        while stringWidth(nome, "Helvetica-Bold", tamanho) + espaco * len(nome) > 330 and tamanho > 5:
            tamanho, espaco = tamanho - 0.3, max(espaco - 0.15, 0.3)
        _texto_espacado(c, 490, ALTURA - 54, nome, "Helvetica-Bold", tamanho, MARINHO, espaco, "direita")
        _tres_barras(c, 505, ALTURA - 53, 40, altura_barra=3, vao=2.6)
        c.setStrokeColor(BORDA)
        c.setLineWidth(0.8)
        c.line(MARGEM_X, ALTURA - 91, LARGURA - MARGEM_X, ALTURA - 91)

    def _rodape(self):
        c = self.c
        c.setStrokeColor(BORDA)
        c.setLineWidth(0.8)
        c.line(MARGEM_X, 46, LARGURA - MARGEM_X, 46)
        e = EMPRESA_PROPOSTA
        c.setFont("Helvetica", 7.3)
        c.setFillColor(CINZA)
        c.drawString(MARGEM_X, 30, f"cordsul.com.br  ·  {e['fone']}  ·  {e['email']}")
        total = f" / {self.total_paginas:02d}" if self.total_paginas else " / 00"
        largura_total = stringWidth(total, "Helvetica", 7.8)
        c.setFont("Helvetica", 7.8)
        c.drawRightString(LARGURA - MARGEM_X, 30, total)
        c.setFillColor(VERMELHO)
        c.setFont("Helvetica-Bold", 7.8)
        c.drawRightString(LARGURA - MARGEM_X - largura_total, 30, f"{self.pagina:02d}")

    def _nova_pagina_interna(self):
        self.c.showPage()
        self.pagina += 1
        self._cabecalho()
        self._rodape()
        return TOPO_CONTEUDO

    # ---- 1. capa ----
    def capa(self):
        c, d = self.c, self.d
        c.setFillColor(VERMELHO)
        c.rect(0, ALTURA - 8, LARGURA, 8, stroke=0, fill=1)
        c.drawImage(_imagem("logo.png"), 187, 589, width=221, height=190, mask="auto")
        _texto_espacado(c, LARGURA / 2, 548, "COTAÇÃO DE SERVIÇOS", "Helvetica-Bold", 8.5, VERMELHO, 3, "centro")
        c.setFillColor(MARINHO)
        c.setFont("Helvetica-Bold", 38)
        c.drawCentredString(LARGURA / 2, 494, "Proposta Comercial")
        _tres_barras(c, LARGURA / 2 - 31, 459, 62, altura_barra=2.6, vao=2.4)
        c.setFillColor(CINZA)
        c.setFont("Helvetica", 12.5)
        c.drawCentredString(LARGURA / 2, 426, d["servico_subtitulo"])
        c.drawImage(_imagem("capa_fotos.jpg"), MARGEM_X, 224, width=LARGURA_UTIL, height=165)
        c.setStrokeColor(BORDA)
        c.line(MARGEM_X, 184, LARGURA - MARGEM_X, 184)

        for x, rotulo, linha1, linha2 in (
            (167, "PREPARADA PARA", d["cliente_nome"], d.get("destinatario") or ""),
            (428, "EMISSÃO", d["cidade_emissao"], data_por_extenso(date.fromisoformat(d["data_emissao"]))),
        ):
            _texto_espacado(c, x, 158, rotulo, "Helvetica-Bold", 6.8, VERMELHO, 2, "centro")
            tamanho = 12.5
            while stringWidth(linha1, "Helvetica-Bold", tamanho) > 240 and tamanho > 8:
                tamanho -= 0.5
            c.setFillColor(MARINHO)
            c.setFont("Helvetica-Bold", tamanho)
            c.drawCentredString(x, 138, linha1)
            c.setFillColor(CINZA)
            c.setFont("Helvetica", 9.5)
            c.drawCentredString(x, 121, linha2)
        _faixa_rodape_marinho(c)

    # ---- 2. apresentacao ----
    def apresentacao(self):
        c, d = self.c, self.d
        y = self._nova_pagina_interna()
        _texto_espacado(c, MARGEM_X, y - 2, "DESTINATÁRIO", "Helvetica-Bold", 6.8, VERMELHO, 1.6)
        c.setFillColor(MARINHO)
        c.setFont("Helvetica-Bold", 11)
        linhas = [x for x in (d.get("destinatario"), d["cliente_nome"]) if x]
        for i, linha in enumerate(linhas):
            c.drawString(MARGEM_X, y - 22 - i * 15.5, linha)
        c.setFillColor(CINZA)
        c.setFont("Helvetica", 9.5)
        c.drawRightString(
            LARGURA - MARGEM_X, y - 16,
            f"{d['cidade_emissao']}, {data_por_extenso(date.fromisoformat(d['data_emissao']))}.",
        )
        y -= 22 + len(linhas) * 15.5 + 18

        blocos = [
            ("destaque", "Agradecemos a oportunidade de participação desta cotação, apresentando nossa "
                         "empresa para vossa apreciação."),
            ("corpo", "Somos especializados em atender empresas e condomínios, nas atividades de prestação de "
                      "serviços em limpeza e conservação, recepção, portaria, zeladoria, apoio administrativo "
                      "entre outros."),
            ("foto", "apresentacao_1.jpg"),
            ("corpo", "Realizamos serviços especializados, direcionados para limpeza de salas comerciais e "
                      "condomínios, com pacotes semanais. Contamos com equipe treinada e focada para estes "
                      "pacotes de serviços."),
            ("foto", "apresentacao_2.jpg"),
            ("corpo", "Além de todos os serviços mencionados, a Cordsul é uma das maiores empresas especializada "
                      "em serviços de limpeza e lavação nas empresas de transporte urbano e rodoviário nos "
                      "estados de Santa Catarina e do Paraná."),
            ("foto", "apresentacao_3.jpg"),
        ]
        for tipo, conteudo in blocos:
            if tipo == "foto":
                c.drawImage(_imagem(conteudo), MARGEM_X, y - 86, width=LARGURA_UTIL, height=86)
                y -= 86 + 20
            else:
                estilo = ESTILO_DESTAQUE if tipo == "destaque" else ESTILO_CORPO
                y -= _paragrafo(c, escape(conteudo), estilo, MARGEM_X, y, LARGURA_UTIL) + 10

    # ---- 3. compromissos ----
    def compromissos(self):
        c = self.c
        y = _titulo_secao(c, self._nova_pagina_interna() + 6, "01", "Nossos compromissos")
        cards = [
            ("DA APRESENTAÇÃO E IDENTIFICAÇÃO", [
                "Nossos colaboradores apresentam-se devidamente uniformizados e com crachá de identificação. "
                "Utilizam os equipamentos de segurança (<b>EPI</b>), conforme exige as suas atividades e "
                "respeitando as normas de segurança. A equipe é treinada e preparada para atender de modo "
                "eficaz as necessidades de nossos parceiros.",
            ]),
            ("DA SEGURANÇA E MEDICINA DO TRABALHO", [
                "A CORDSUL possui os devidos programas de riscos ambientais e todos os programas de segurança "
                "no trabalho como: <b>PPRA, PCSMO, LTCAT</b>, conforme exigência da legislação federal da "
                "medicina do trabalho.",
            ]),
            ("DA RESPONSABILIDADE DA CORDSUL", [
                "Todos os encargos legais, trabalhistas e previdenciários ficam exclusivamente sob a "
                "responsabilidade da CORDSUL.",
                "Salários pagos em dia, horas extras, auxílio transporte, auxílio alimentação e seguro de vida.",
                "Em caso de faltas, atestados e férias, a empresa CORDSUL responsabiliza-se pela reposição dos "
                "colaboradores, de forma a não causar prejuízos nos postos de serviço.",
            ]),
            ("GERENCIAMENTO", [
                "A empresa CORDSUL compromete-se a acompanhar o profissional através de visitas ao cliente para "
                "assegurar que todas as recomendações estão sendo cumpridas.",
                "Nossa supervisão possui comunicação rápida e efetiva, altamente capacitada a atender prontamente "
                "e suprir as necessidades que se fizerem necessárias no dia a dia.",
            ]),
        ]
        vao = 15
        largura_card = (LARGURA_UTIL - vao) / 2
        interno = largura_card - 40
        estilo_titulo = ParagraphStyle("titulo_card", fontName="Helvetica-Bold", fontSize=9.4, leading=14,
                                       textColor=VERMELHO)

        def altura_card(titulo, textos):
            h = 22 + _altura_paragrafo(titulo, estilo_titulo, interno) + 10
            h += sum(_altura_paragrafo(t, ESTILO_CORPO_CARD, interno) + 7 for t in textos)
            return h + 14

        for linha in (cards[:2], cards[2:]):
            altura = max(altura_card(t, x) for t, x in linha)
            for i, (titulo, textos) in enumerate(linha):
                x = MARGEM_X + i * (largura_card + vao)
                c.setStrokeColor(BORDA)
                c.setFillColor(BRANCO)
                c.rect(x, y - altura, largura_card, altura, stroke=1, fill=1)
                c.setFillColor(VERMELHO)
                c.rect(x, y - 3, largura_card, 3, stroke=0, fill=1)
                yy = y - 22
                yy -= _paragrafo(c, titulo, estilo_titulo, x + 20, yy, interno) + 10
                for t in textos:
                    yy -= _paragrafo(c, t, ESTILO_CORPO_CARD, x + 20, yy, interno) + 7
            y -= altura + 16

        y -= 2
        c.setFillColor(VERMELHO)
        c.rect(MARGEM_X, y - 82, LARGURA_UTIL, 82, stroke=0, fill=1)
        c.setFillColor(BRANCO)
        c.rect(MARGEM_X + 28, y - 30, 40, 3, stroke=0, fill=1)
        c.setFont("Helvetica-BoldOblique", 16.5)
        c.drawString(MARGEM_X + 28, y - 58, "Estamos ansiosos para tornarmos parceiros.")

    # ---- 4. objeto + condicoes ----
    def _tabela_valores(self, y, grupo, itens):
        """Tabela 'Valores da proposta' de um grupo; devolve o y abaixo."""
        c = self.c
        # coluna: (titulo, largura)
        colunas = [("QUANT.", 52), ("FUNÇÃO", 118), ("FREQUÊNCIA", 128), ("CARGA HORÁRIA", 92), ("VALOR MENSAL", 104)]
        xs = [MARGEM_X + 14]
        for _, largura in colunas[:-1]:
            xs.append(xs[-1] + largura)

        c.setFillColor(VERMELHO)
        c.circle(MARGEM_X + 3, y - 4, 3, stroke=0, fill=1)
        _texto_espacado(c, MARGEM_X + 15, y - 7, grupo.upper(), "Helvetica-Bold", 9.5, MARINHO, 2)
        y -= 22

        c.setFillColor(VERMELHO)
        c.rect(MARGEM_X, y - 30, LARGURA_UTIL, 30, stroke=0, fill=1)
        _texto_espacado(c, MARGEM_X + 15, y - 19, "VALORES DA PROPOSTA", "Helvetica-Bold", 7.6, BRANCO, 1.6)
        y -= 30

        produtos = {i["com_produtos"] for i in itens}
        rotulo_produtos = None if len(produtos) > 1 else ("Com produtos" if produtos.pop() else "Sem produtos")
        c.setFillColor(FUNDO_CINZA)
        c.rect(MARGEM_X, y - 40, LARGURA_UTIL, 40, stroke=0, fill=1)
        for (titulo, _), x in zip(colunas[:-1], xs):
            _texto_espacado(c, x, y - 23, titulo, "Helvetica-Bold", 6.8, CINZA, 1)
        direita = LARGURA - MARGEM_X - 15
        _texto_espacado(c, direita, y - (18 if rotulo_produtos else 23), "VALOR MENSAL", "Helvetica-Bold", 6.8, CINZA, 1, "direita")
        if rotulo_produtos:
            c.setFillColor(VERMELHO)
            c.setFont("Helvetica", 6.8)
            c.drawRightString(direita, y - 29, rotulo_produtos)
        y -= 40

        for item in itens:
            textos = [
                Paragraph(escape(item["funcao"]), ESTILO_CELULA_FUNCAO),
                Paragraph(escape(item["frequencia_exibida"]), ESTILO_CELULA),
                Paragraph(escape(item["carga_horaria_exibida"]), ESTILO_CELULA),
            ]
            alturas = [p.wrap(largura - 8, 500)[1] for p, (_, largura) in zip(textos, colunas[1:4])]
            altura_linha = max(48, max(alturas) + 26)
            c.setStrokeColor(BORDA)
            c.setFillColor(BRANCO)
            c.rect(MARGEM_X, y - altura_linha, LARGURA_UTIL, altura_linha, stroke=1, fill=1)
            meio = y - altura_linha / 2
            c.setFillColor(MARINHO)
            c.setFont("Helvetica-Bold", 14)
            c.drawString(xs[0], meio - 5, f"{item['quantidade']:02d}")
            for p, altura, x in zip(textos, alturas, xs[1:4]):
                p.drawOn(c, x, meio - altura / 2)
            c.setFillColor(VERMELHO)
            c.setFont("Helvetica-Bold", 14)
            c.drawRightString(direita, meio - 5 + (4 if rotulo_produtos is None else 0), formatar_moeda(item["valor_mensal"]))
            if rotulo_produtos is None:
                c.setFont("Helvetica", 6.8)
                c.drawRightString(direita, meio - 14, "Com produtos" if item["com_produtos"] else "Sem produtos")
            y -= altura_linha
        return y

    def objeto_e_condicoes(self):
        c, d = self.c, self.d
        y = _titulo_secao(c, self._nova_pagina_interna() + 6, "02", "Objeto da proposta")

        grupos: dict[str, list] = {}
        for item in d["itens"]:
            grupos.setdefault(item["grupo"], []).append(item)

        for grupo, itens in grupos.items():
            altura_estimada = 22 + 30 + 40 + 52 * len(itens)
            if y - altura_estimada < RODAPE_LIMITE:
                y = self._nova_pagina_interna()
            y = self._tabela_valores(y, grupo, itens) - 18

        if len(d["itens"]) > 1:
            if y - 40 < RODAPE_LIMITE:
                y = self._nova_pagina_interna()
            c.setFillColor(MARINHO)
            c.rect(MARGEM_X, y - 38, LARGURA_UTIL, 38, stroke=0, fill=1)
            _texto_espacado(c, MARGEM_X + 15, y - 23, "VALOR TOTAL MENSAL", "Helvetica-Bold", 8, BRANCO, 1.8)
            c.setFont("Helvetica-Bold", 15)
            c.drawRightString(LARGURA - MARGEM_X - 15, y - 25, formatar_moeda(d["valor_total"]))
            y -= 38 + 18

        # ---- condicoes ----
        aviso = d["aviso_previo_dias"]
        blocos = [
            ("DA EXECUÇÃO DOS SERVIÇOS", [
                "Nossos colaboradores seguem um Cronograma de Serviços personalizado elaborado pela nossa "
                "supervisão, conforme as necessidades e características de cada cliente.",
                "Designamos um colaborador fixo para cada posto de trabalho, havendo substituição apenas em casos "
                "de faltas, atestados, férias, demissão ou insatisfação dos nossos clientes.",
            ]),
            ("DO CONTRATO", [
                "Será formalizado um contrato para assegurar as cláusulas oferecidas para ambas às partes. A minuta "
                "do contrato será enviada, logo após ser dado aceite pela proposta, que poderá ser através de "
                "comunicação por e-mail. Será necessário CNPJ, nome, CPF e e-mail do responsável pela assinatura "
                "do contrato.",
            ]),
            ("DO REAJUSTE", [
                "O valor será reajustado anualmente, apenas no dissídio da categoria do Sindicato dos Empregados em "
                "Empresas Prestadoras de Serviços de Asseio e Conservação Em Florianópolis e Região (SINDLIMP), "
                f'que ocorre sempre no mês de <font color="#D7282F"><b>{escape(d["mes_reajuste"])}</b></font>.',
            ]),
            ("DA RESCISÃO CONTRATUAL", [
                "Nossos contratos não possuem prazo determinado, e a rescisão se dá apenas com a comunicação de "
                f"aviso prévio de {aviso} ({_numero_por_extenso(aviso)}) dias de antecedência, contando a partir "
                "do primeiro dia do mês seguinte.",
            ]),
        ]
        if d.get("validade_dias"):
            v = d["validade_dias"]
            blocos.append(("DA VALIDADE DA PROPOSTA", [
                f"Esta proposta é válida por {v} ({_numero_por_extenso(v)}) dias a contar da data de emissão.",
            ]))

        vao = 24
        largura_col = (LARGURA_UTIL - vao) / 2
        estilo_titulo = ParagraphStyle("titulo_cond", fontName="Helvetica-Bold", fontSize=9.4, leading=13,
                                       textColor=VERMELHO)

        def altura_bloco(titulo, textos):
            return (_altura_paragrafo(titulo, estilo_titulo, largura_col) + 10
                    + sum(_altura_paragrafo(t, ESTILO_CORPO_CARD, largura_col) + 7 for t in textos))

        pares = [blocos[i:i + 2] for i in range(0, len(blocos), 2)]
        altura_condicoes = 62 + sum(max(altura_bloco(*b) for b in par) + 12 for par in pares)
        if y - min(altura_condicoes, 300) < RODAPE_LIMITE:
            y = self._nova_pagina_interna()
        y = _titulo_secao(c, y + 6, "03", "Condições")

        for par in pares:
            altura = max(altura_bloco(*b) for b in par)
            if y - altura < RODAPE_LIMITE:
                y = self._nova_pagina_interna()
            for i, (titulo, textos) in enumerate(par):
                x = MARGEM_X + i * (largura_col + vao)
                yy = y - _paragrafo(c, titulo, estilo_titulo, x, y, largura_col) - 10
                for t in textos:
                    yy -= _paragrafo(c, t, ESTILO_CORPO_CARD, x, yy, largura_col) + 7
            y -= altura + 12

        # cartoes de largura total: pagamento e observacoes
        cartoes = [("DO PAGAMENTO", "No final do mês será enviada uma nota fiscal dos serviços e boleto bancário "
                                    "para pagamento referente ao mês subsequente ao da prestação dos serviços.")]
        if d.get("observacoes_proposta"):
            cartoes.append(("OBSERVAÇÕES", escape(d["observacoes_proposta"]).replace("\n", "<br/>")))
        for titulo, texto in cartoes:
            interno = LARGURA_UTIL - 56
            altura = 26 + 12 + 10 + _altura_paragrafo(texto, ESTILO_CORPO_CARD, interno) + 18
            if y - altura < RODAPE_LIMITE:
                y = self._nova_pagina_interna()
            c.setStrokeColor(BORDA)
            c.setFillColor(BRANCO)
            c.rect(MARGEM_X, y - altura, LARGURA_UTIL, altura, stroke=1, fill=1)
            c.setFillColor(VERMELHO)
            c.rect(MARGEM_X, y - 3, LARGURA_UTIL, 3, stroke=0, fill=1)
            _texto_espacado(c, MARGEM_X + 28, y - 26, titulo, "Helvetica-Bold", 9.4, VERMELHO, 0.8)
            _paragrafo(c, texto, ESTILO_CORPO_CARD, MARGEM_X + 28, y - 38, interno)
            y -= altura + 14

    # ---- 5. parceiros ----
    def parceiros(self):
        c = self.c
        y = _titulo_secao(c, self._nova_pagina_interna() + 6, "04", "Conheça alguns de nossos parceiros:")
        altura = LARGURA_UTIL * 1319 / 1235
        c.drawImage(_imagem("parceiros.jpg"), MARGEM_X, y - altura + 10, width=LARGURA_UTIL, height=altura)

    # ---- 6. contato ----
    def contato(self):
        c, d = self.c, self.d
        c.showPage()
        self.pagina += 1
        e = EMPRESA_PROPOSTA
        c.setFillColor(VERMELHO)
        c.rect(0, ALTURA - 8, LARGURA, 8, stroke=0, fill=1)
        c.drawImage(_imagem("logo.png"), 57, 662, width=130, height=112, mask="auto")
        _texto_espacado(c, 57, 548, "CONTATO", "Helvetica-Bold", 8.5, VERMELHO, 3)
        tamanho = 30
        while stringWidth(d["contato_nome"], "Helvetica-BoldOblique", tamanho) > LARGURA - 120 and tamanho > 14:
            tamanho -= 1
        c.setFillColor(MARINHO)
        c.setFont("Helvetica-BoldOblique", tamanho)
        c.drawString(57, 500, d["contato_nome"])
        c.setFillColor(VERMELHO)
        c.rect(57, 466, 62, 4.5, stroke=0, fill=1)
        c.setFillColor(MARINHO)
        c.setFont("Helvetica-BoldOblique", 11)
        c.drawString(57, 436, e["razao_social"])
        c.setFillColor(CINZA)
        c.setFont("Helvetica-Oblique", 9)
        c.drawString(57, 420, f"CNPJ: {e['cnpj']}")
        for i, (rotulo, valor) in enumerate(
            (("FONE", e["fone"]), ("SITE", e["site"]), ("E-MAIL", e["email"]), ("ENDEREÇO", e["endereco"]))
        ):
            yy = 366 - i * 28.5
            _texto_espacado(c, 57, yy, rotulo, "Helvetica-Bold", 6.5, VERMELHO, 1.6)
            c.setFillColor(MARINHO)
            c.setFont("Helvetica-Oblique", 10.5)
            c.drawString(132, yy - 1, valor)
        _faixa_rodape_marinho(c)

    def gerar(self) -> tuple[bytes, int]:
        self.capa()
        self.apresentacao()
        self.compromissos()
        self.objeto_e_condicoes()
        self.parceiros()
        self.contato()
        self.c.save()
        return self.buffer.getvalue(), self.pagina


def _numero_por_extenso(n: int) -> str:
    """Extenso simples para prazos (0 a 999) - '30' -> 'trinta'."""
    unidades = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez",
                "onze", "doze", "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
    dezenas = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
    centenas = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos",
                "setecentos", "oitocentos", "novecentos"]
    if n < 20:
        return unidades[n]
    if n < 100:
        d, u = divmod(n, 10)
        return dezenas[d] + (f" e {unidades[u]}" if u else "")
    if n == 100:
        return "cem"
    if n < 1000:
        c, resto = divmod(n, 100)
        return centenas[c] + (f" e {_numero_por_extenso(resto)}" if resto else "")
    return str(n)


def gerar_pdf_proposta(dados: dict) -> bytes:
    """Duas passadas: a primeira so conta as paginas (para o '04 / 06' do rodape)."""
    _, total = GeradorProposta(dados, None).gerar()
    conteudo, _ = GeradorProposta(dados, total).gerar()
    return conteudo
