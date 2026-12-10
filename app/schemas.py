import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    email: str
    senha: str


class ChamadoCreate(BaseModel):
    cliente_id: int
    colaborador_id: int | None = None
    tipo: str
    prioridade: str = "normal"
    descricao: str
    responsavel_id: int


class ChamadoStatusUpdate(BaseModel):
    status: str


class ChamadoEdicaoUpdate(BaseModel):
    acao_corretiva: str | None = None
    tipo: str | None = None
    prioridade: str | None = None
    descricao: str | None = None
    cliente_id: int | None = None
    colaborador_id: int | None = None


class ChamadoFinalizar(BaseModel):
    pendencia: bool
    pendencia_detalhe: str | None = None
    documento_enviado: bool
    documento_detalhe: str | None = None
    observacoes: str | None = None


class AvisoCreate(BaseModel):
    mensagem: str
    destinatario_id: int | None = None
    destinatario_ids: list[int] | None = None


class ClienteCreate(BaseModel):
    empresa_id: int
    nome: str
    cnpj: str | None = None
    municipio: str | None = None
    endereco: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    uf: str | None = None
    cep: str | None = None
    responsavel_nome: str | None = None
    responsavel_telefone: str | None = None
    senha_acesso: str | None = None
    chave_acesso: str | None = None
    observacoes: str | None = None
    supervisor_id: int | None = None


class ClienteUpdate(BaseModel):
    empresa_id: int | None = None
    nome: str | None = None
    cnpj: str | None = None
    municipio: str | None = None
    endereco: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    uf: str | None = None
    cep: str | None = None
    responsavel_nome: str | None = None
    responsavel_telefone: str | None = None
    senha_acesso: str | None = None
    chave_acesso: str | None = None
    observacoes: str | None = None
    supervisor_id: int | None = None
    ativo: bool | None = None
    # ajuste manual do pino no Mapa de Clientes (os dois juntos)
    latitude: float | None = None
    longitude: float | None = None


class ColaboradorCreate(BaseModel):
    empresa_id: int
    nome: str
    registro: str | None = None
    cpf: str | None = None
    cargo: str | None = None
    contato: str | None = None
    data_admissao: str | None = None
    aniversario_dia: int | None = None
    aniversario_mes: int | None = None
    supervisor_id: int | None = None
    status: str = "ativo"


class ColaboradorUpdate(BaseModel):
    empresa_id: int | None = None
    nome: str | None = None
    registro: str | None = None
    cpf: str | None = None
    cargo: str | None = None
    contato: str | None = None
    data_admissao: str | None = None
    aniversario_dia: int | None = None
    aniversario_mes: int | None = None
    data_fim_experiencia_30: str | None = None
    data_fim_experiencia_90: str | None = None
    vt_numero_cartao: str | None = None
    vt_situacao: str | None = None
    vt_saldo: float | None = None
    seguro_vida_data_inclusao: str | None = None
    seguro_vida_data_exclusao: str | None = None
    supervisor_id: int | None = None
    status: str | None = None
    data_desligamento: str | None = None


class MetlifeLancamentoCreate(BaseModel):
    nome_dependente: str | None = None
    valor: float | None = None
    desconta: bool = False
    data_inclusao: str | None = None
    data_exclusao: str | None = None


class MetlifeLancamentoUpdate(BaseModel):
    nome_dependente: str | None = None
    valor: float | None = None
    desconta: bool | None = None
    data_inclusao: str | None = None
    data_exclusao: str | None = None


class ColaboradorEventoUpdate(BaseModel):
    tipo: str | None = None
    descricao: str | None = None
    data_inicio: str | None = None
    data_fim: str | None = None
    colaborador_relacionado_id: int | None = None
    colaborador_relacionado_nome_manual: str | None = None
    horas: float | None = None
    valor: float | None = None
    categoria_desconto: str | None = None


class HorarioServicoCreate(BaseModel):
    colaborador_id: int
    cliente_id: int
    dia_semana: str
    turno: str
    hora_inicio: str
    hora_fim: str


class HorarioServicoUpdate(BaseModel):
    colaborador_id: int | None = None
    cliente_id: int | None = None
    dia_semana: str | None = None
    turno: str | None = None
    hora_inicio: str | None = None
    hora_fim: str | None = None
    data_mudanca: str | None = None


class VeiculoCreate(BaseModel):
    placa: str
    modelo: str = "Fiat Mobi"
    ano: int | None = None
    apelido: str | None = None
    km_atual: int = 0


class VeiculoUpdate(BaseModel):
    placa: str | None = None
    modelo: str | None = None
    ano: int | None = None
    apelido: str | None = None
    km_atual: int | None = None
    ativo: bool | None = None


class ManutencaoVeiculoCreate(BaseModel):
    tipo: str
    data: str
    km: int
    descricao: str
    custo: float | None = None


class ManutencaoVeiculoUpdate(BaseModel):
    tipo: str | None = None
    data: str | None = None
    km: int | None = None
    descricao: str | None = None
    custo: float | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    id: int
    nome: str
    papel: str
    super_admin: bool = False


class UsuarioOut(BaseModel):
    id: int
    nome: str
    email: str
    papel: str

    class Config:
        from_attributes = True


class PermissaoUpdate(BaseModel):
    habilitado: bool


class UsuarioAcessoUpdate(BaseModel):
    nome: str | None = None
    email: str | None = None
    nova_senha: str | None = None
    confirmar_senha: str | None = None


class AlterarSenhaRequest(BaseModel):
    senha_atual: str
    nova_senha: str
    confirmar_senha: str


class VerificarRedefinicaoRequest(BaseModel):
    token: str


class RedefinirSenhaRequest(BaseModel):
    token: str
    nova_senha: str
    confirmar_senha: str


class UsuarioCreate(BaseModel):
    nome: str
    email: str
    senha: str
    papel: str


class CustoDiarioUpdate(BaseModel):
    tipo: str | None = None
    valor: float | None = None
    data: str | None = None
    descricao: str | None = None
    nome_beneficiario: str | None = None
    chave_pix: str | None = None
    reembolsado: bool | None = None


class EstoqueItemCreate(BaseModel):
    empresa_id: int | None = None
    tipo_peca: str
    tamanho: str
    quantidade_inicial: int = 0


class EstoqueItemUpdate(BaseModel):
    empresa_id: int | None = None
    tipo_peca: str | None = None
    tamanho: str | None = None
    ativo: bool | None = None


class EstoqueMovimentoCreate(BaseModel):
    tipo: str
    quantidade: int
    motivo: str | None = None
    colaborador_id: int | None = None
    entregue_para_nome_manual: str | None = None


class AtividadeCronograma(BaseModel):
    descricao: str
    dias: list[str] = []


class GrupoCronograma(BaseModel):
    nome: str
    atividades: list[AtividadeCronograma] = []


class ClienteCronogramaUpdate(BaseModel):
    responsavel: str | None = None
    funcionario: str | None = None
    carga_horaria: str | None = None
    observacoes: str | None = None
    grupos: list[GrupoCronograma] | None = None


class TarefaAgendadaCreate(BaseModel):
    titulo: str
    descricao: str | None = None
    data: str


class TarefaAgendadaUpdate(BaseModel):
    titulo: str | None = None
    descricao: str | None = None
    data: str | None = None
    concluida: bool | None = None


class VagaAbertaCreate(BaseModel):
    titulo: str
    descricao: str
    cliente_id: int | None = None


class VagaAbertaUpdate(BaseModel):
    titulo: str | None = None
    descricao: str | None = None
    cliente_id: int | None = None
    aberta: bool | None = None


class VisitaSupervisaoCreate(BaseModel):
    cliente_id: int
    data_visita: str
    pessoa_com_quem_falou: str | None = None
    observacoes: str | None = None
    acoes: str | None = None


class VisitaSupervisaoUpdate(BaseModel):
    cliente_id: int | None = None
    data_visita: str | None = None
    pessoa_com_quem_falou: str | None = None
    observacoes: str | None = None
    acoes: str | None = None


class VisitaComercialCreate(BaseModel):
    nome_local: str
    origem: str | None = None
    status: str | None = None
    empresa_id: int | None = None
    endereco: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    contato_nome: str | None = None
    contato_cargo: str | None = None
    contato_telefone: str | None = None
    contato_email: str | None = None
    data_prevista: str | None = None
    data_visita: str | None = None
    tipo_servico: str | None = None
    qtd_postos: int | None = None
    horarios: str | None = None
    valor_estimado: float | None = None
    observacoes: str | None = None
    proximo_passo: str | None = None
    data_retorno: str | None = None
    motivo_perda: str | None = None
    responsavel_id: int | None = None


class VisitaComercialUpdate(BaseModel):
    origem: str | None = None
    nome_local: str | None = None
    status: str | None = None
    empresa_id: int | None = None
    endereco: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    contato_nome: str | None = None
    contato_cargo: str | None = None
    contato_telefone: str | None = None
    contato_email: str | None = None
    data_prevista: str | None = None
    data_visita: str | None = None
    tipo_servico: str | None = None
    qtd_postos: int | None = None
    horarios: str | None = None
    valor_estimado: float | None = None
    observacoes: str | None = None
    proximo_passo: str | None = None
    data_retorno: str | None = None
    motivo_perda: str | None = None
    responsavel_id: int | None = None


class VisitaComercialConverter(BaseModel):
    empresa_id: int
    nome: str
    supervisor_id: int | None = None


class ClienteContratoUpdate(BaseModel):
    valor_mensal: float | None = None
    data_inicio: str | None = None
    data_fim: str | None = None
    renovacao_automatica: bool = False
    data_reajuste: str | None = None
    indice_reajuste: str | None = None
    postos_contratados: int | None = None
    observacoes: str | None = None


class ClienteContatoCreate(BaseModel):
    nome: str
    papel: str = "outro"
    telefone: str | None = None
    email: str | None = None
    principal: bool = False
    observacoes: str | None = None


class ClienteContatoUpdate(BaseModel):
    nome: str | None = None
    papel: str | None = None
    telefone: str | None = None
    email: str | None = None
    principal: bool | None = None
    observacoes: str | None = None


class PesquisaSatisfacaoCreate(BaseModel):
    data_pesquisa: str
    nota: int
    respondido_por: str | None = None
    comentario: str | None = None


class MovimentacaoGerar(BaseModel):
    ano: int
    mes: int
    empresa_id: int | None = None  # sem empresa: gera para todas que ainda nao tem o mes
    vazio: bool = False  # true: cria sem copiar o mes anterior


class MovimentacaoMesUpdate(BaseModel):
    aliquota_iss: float | None = None
    aliquota_inss: float | None = None
    simples_limpeza: float | None = None
    simples_apoio: float | None = None
    fechado: bool | None = None


class ItemComposicao(BaseModel):
    descricao: str | None = None
    valor: float
    fixo: bool = False


class MovimentacaoLinhaDados(BaseModel):
    cliente_id: int | None = None
    remessa: int | None = None
    nome_cliente: str | None = None
    cnpj: str | None = None
    municipio: str | None = None
    tipo_servico: str | None = None
    retem_iss: bool | None = None
    retem_inss: bool | None = None
    composicao: list[ItemComposicao] | None = None
    numero_nota: int | None = None
    vencimento: str | None = None
    nota_ok: bool | None = None
    boleto_ok: bool | None = None
    cliente_ok: bool | None = None
    exige_documentos: bool | None = None
    documentos_ok: bool | None = None
    observacao: str | None = None
    observacao_mes: str | None = None


class MovimentacaoNumerar(BaseModel):
    numero_inicial: int
    remessa: int | None = None


class RetornoDocumentoMarcar(BaseModel):
    colaborador_id: int
    ano: int
    mes: int
    documento: str
    situacao: str | None = None  # None volta pra pendente
    observacao: str | None = None


class RetornoDocumentoMarcarTodos(BaseModel):
    colaborador_id: int
    ano: int
    mes: int
    situacao: str = "ok"


class PropostaItemEntrada(BaseModel):
    grupo: str = "Limpeza"
    quantidade: int = 1
    funcao: str
    modo_calculo: str = "posto"  # posto | visita | fixo
    dias_semana: list[str] = []
    vezes_por_semana: int | None = None
    horas_por_dia: float | None = None
    valor_hora: float | None = None
    valor_visita: float | None = None
    semanas_mes: float | None = None
    com_produtos: bool = False
    frequencia_texto: str | None = None
    carga_horaria_texto: str | None = None
    valor_manual: bool = False
    valor_mensal: float | None = None  # usado quando valor_manual ou modo fixo


class PropostaEntrada(BaseModel):
    cliente_id: int | None = None
    cliente_nome: str
    destinatario: str | None = None
    cidade_emissao: str = "Florianópolis"
    data_emissao: str
    servico_subtitulo: str = "Limpeza e conservação"
    validade_dias: int | None = None
    mes_reajuste: str = "janeiro"
    aviso_previo_dias: int = 30
    contato_nome: str = "Caroline Medeiros"
    observacoes_proposta: str | None = None
    anotacoes_internas: str | None = None
    status: str = "rascunho"
    itens: list[PropostaItemEntrada] = []


class PropostaCalculoEntrada(BaseModel):
    itens: list[PropostaItemEntrada] = []


class PropostaStatusUpdate(BaseModel):
    status: str


class PropostaTabelaPrecoEntrada(BaseModel):
    funcao: str
    modo_calculo: str  # posto | visita
    vezes_por_semana: int
    horas_por_dia: float | None = None
    valor: float
    observacao: str | None = None


# ---------------------------------------------------------------------------
# Solicitacoes de proposta - o mesmo modelo serve para criar (POST) e
# atualizar (PATCH: so os campos enviados mudam). Pensado tambem para o
# agente de IA do WhatsApp, que vai preenchendo aos poucos.
# ---------------------------------------------------------------------------

_DIAS_VALIDOS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")
_RE_HORARIO = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SolicitacaoPropostaEntrada(BaseModel):
    origem: Literal["manual", "whatsapp", "site", "simulador"] = "manual"
    cliente_nome: str | None = Field(default=None, max_length=150)
    cliente_empresa: str | None = Field(default=None, max_length=200)
    cliente_cnpj: str | None = Field(default=None, max_length=20)
    cliente_telefone: str | None = Field(default=None, max_length=30)
    cliente_email: str | None = Field(default=None, max_length=150)
    tipo_servico: str | None = Field(default=None, max_length=30)  # chave de TIPOS_SERVICO_COMERCIAL
    endereco_local: str | None = Field(default=None, max_length=300)
    cidade: str | None = Field(default=None, max_length=100)
    tipo_contrato: Literal["continuo", "pontual"] | None = None
    dias_semana: list[str] | None = None
    turno: Literal["manha", "tarde", "noite", "integral", "personalizado"] | None = None
    horario_inicio: str | None = None  # HH:MM
    horario_fim: str | None = None  # HH:MM
    quantidade_pessoas: int | None = Field(default=None, ge=1, le=500)
    descricao_atividades: str | None = Field(default=None, max_length=5000)
    data_inicio_desejada: date | None = None
    observacoes: str | None = Field(default=None, max_length=5000)
    historico_conversa: Any | None = None  # lista de mensagens ou objeto livre (JSON)
    # aprovado/recusado/enviado nao entram por aqui (rotas proprias)
    status: Literal["novo", "em_preenchimento", "aguardando_validacao"] | None = None

    @field_validator(
        "cliente_nome", "cliente_empresa", "cliente_cnpj", "cliente_telefone", "cliente_email",
        "tipo_servico", "endereco_local", "cidade", "horario_inicio", "horario_fim",
        "descricao_atividades", "observacoes",
        mode="before",
    )
    @classmethod
    def texto_vazio_vira_nulo(cls, valor):
        if isinstance(valor, str):
            valor = valor.strip()
            return valor or None
        return valor

    @field_validator("cliente_email")
    @classmethod
    def validar_email(cls, valor):
        if valor is not None and not _RE_EMAIL.match(valor):
            raise ValueError("E-mail inválido")
        return valor.lower() if valor else valor

    @field_validator("cliente_cnpj")
    @classmethod
    def validar_cnpj(cls, valor):
        if valor is not None and len(re.sub(r"\D", "", valor)) != 14:
            raise ValueError("O CNPJ precisa ter 14 dígitos")
        return valor

    @field_validator("horario_inicio", "horario_fim")
    @classmethod
    def validar_horario(cls, valor):
        if valor is not None and not _RE_HORARIO.match(valor):
            raise ValueError("Horário inválido: use HH:MM (ex: 08:00)")
        return valor

    @field_validator("dias_semana")
    @classmethod
    def validar_dias(cls, valor):
        if valor is None:
            return valor
        dias = [str(d).strip().lower() for d in valor]
        invalidos = [d for d in dias if d not in _DIAS_VALIDOS]
        if invalidos:
            raise ValueError(f"Dia da semana inválido: {', '.join(invalidos)} (use seg, ter, qua, qui, sex, sab, dom)")
        return [d for d in _DIAS_VALIDOS if d in dias]


class SolicitacaoPropostaRecusa(BaseModel):
    motivo: str = Field(max_length=2000)


# ---------------------------------------------------------------------------
# Simulador do agente de solicitacao de proposta (Gerencia > Simulador)
# ---------------------------------------------------------------------------

class ConversaAgenteEntrada(BaseModel):
    telefone: str | None = Field(default=None, max_length=30)  # telefone ficticio do "cliente"
    cenario: str | None = Field(default=None, max_length=60)  # chave em cenarios_agente.py


class MensagemAgenteEntrada(BaseModel):
    texto: str = Field(max_length=4000)
