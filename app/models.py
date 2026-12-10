from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def agora_utc() -> datetime:
    return datetime.now(timezone.utc)


class Chamado(Base):
    """
    Chamado aberto pelo escritorio ou supervisor para um cliente:
    manutencao, material de limpeza, uniforme, documento, folha de
    ponto, reclamacao, seguranca, comercial ou outros. A tela de
    Ocorrencias monitora esses chamados por status/tipo/cliente/data.
    """
    __tablename__ = "chamados"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False)
    colaborador_id: Mapped[int | None] = mapped_column(ForeignKey("colaboradores.id"), nullable=True)
    tipo: Mapped[str] = mapped_column(String(30), nullable=False)
    prioridade: Mapped[str] = mapped_column(String(20), nullable=False, default="normal")
    descricao: Mapped[str] = mapped_column(String(1000), nullable=False)
    acao_corretiva: Mapped[str | None] = mapped_column(String(1500), nullable=True)
    acao_corretiva_arquivo_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    acao_corretiva_arquivo_nome_original: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="novo")
    aberto_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    responsavel_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=agora_utc, onupdate=agora_utc
    )

    # Preenchidos no checklist de encerramento (so quando status vira finalizado)
    finalizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finalizado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    confirmacao_vista: Mapped[bool] = mapped_column(Boolean, default=False)
    fechamento_pendencia: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    fechamento_pendencia_detalhe: Mapped[str | None] = mapped_column(String(500), nullable=True)
    fechamento_documento_enviado: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    fechamento_documento_detalhe: Mapped[str | None] = mapped_column(String(500), nullable=True)
    fechamento_observacoes: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    cliente: Mapped["Cliente"] = relationship()
    colaborador: Mapped["Colaborador | None"] = relationship()
    aberto_por: Mapped["Usuario"] = relationship(foreign_keys=[aberto_por_id])
    responsavel: Mapped["Usuario | None"] = relationship(foreign_keys=[responsavel_id])
    finalizado_por: Mapped["Usuario | None"] = relationship(foreign_keys=[finalizado_por_id])

    def __repr__(self) -> str:
        return f"<Chamado {self.tipo} - {self.status}>"


class Aviso(Base):
    """
    Mural de avisos: qualquer usuario pode postar uma mensagem para
    todos ou para uma pessoa especifica. Aparece na tela de Avisos
    em formato de mural (estilo post-it).
    """
    __tablename__ = "avisos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mensagem: Mapped[str] = mapped_column(String(1000), nullable=False)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    destinatario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    # Exclusao feita pelo autor: some pra todos. Pode ser desfeita por 1 hora,
    # depois o job de limpeza apaga o aviso de fato.
    excluido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    criado_por: Mapped["Usuario"] = relationship(foreign_keys=[criado_por_id])
    destinatario: Mapped["Usuario | None"] = relationship(foreign_keys=[destinatario_id])
    oks: Mapped[list["AvisoOk"]] = relationship(order_by="AvisoOk.ok_em")

    def __repr__(self) -> str:
        return f"<Aviso de {self.criado_por_id}>"


class AvisoExclusao(Base):
    """
    Exclusao de um aviso feita por quem o recebeu: tira o aviso so do
    mural dessa pessoa, os demais continuam vendo. Pode ser desfeita
    por 1 hora; depois disso fica definitiva.
    """
    __tablename__ = "avisos_exclusoes"
    __table_args__ = (UniqueConstraint("aviso_id", "usuario_id", name="uq_aviso_exclusao_usuario"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    aviso_id: Mapped[int] = mapped_column(ForeignKey("avisos.id", ondelete="CASCADE"), nullable=False)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    excluido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, nullable=False)


class AvisoOk(Base):
    """
    "Ok" dado por quem recebeu o aviso: avisa o autor que o assunto ja foi
    visto/resolvido, pra ele poder tirar o aviso do mural. Num aviso para
    todos, cada pessoa da o seu Ok.
    """
    __tablename__ = "avisos_ok"
    __table_args__ = (UniqueConstraint("aviso_id", "usuario_id", name="uq_aviso_ok_usuario"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    aviso_id: Mapped[int] = mapped_column(ForeignKey("avisos.id", ondelete="CASCADE"), nullable=False)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    ok_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, nullable=False)

    usuario: Mapped["Usuario"] = relationship()


class Usuario(Base):
    """
    Quem efetivamente usa o app: supervisores (campo) e equipe do
    escritorio (gerente/assistentes). Colaboradores das zeladorias
    NAO tem usuario aqui - eles nao acessam o sistema.
    """
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    senha_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    papel: Mapped[str] = mapped_column(String(20), nullable=False)  # "supervisor" ou "escritorio"
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    disponivel_responsavel_chamado: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    super_admin: Mapped[bool] = mapped_column(Boolean, default=False)  # so Caroline e Sidnei - gerencia permissoes
    avisos_vistos_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ocorrencias_vistas_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    visitas_comerciais_vistas_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # quando a senha mudou pela ultima vez: tokens de login emitidos antes disso
    # deixam de valer (derruba as sessoes abertas em outros aparelhos)
    senha_alterada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    def __repr__(self) -> str:
        return f"<Usuario {self.email} ({self.papel})>"


class RedefinicaoSenha(Base):
    """
    Link de redefinicao de senha gerado por um administrador (os e-mails de
    login nem sempre existem de verdade, entao nada e enviado por e-mail: o
    administrador copia o link e manda pro usuario, ex: pelo WhatsApp).

    So o hash SHA-256 do token fica no banco - quem le o banco nao consegue
    montar o link. O link vale por pouco tempo e uma unica vez; gerar um novo
    link pro mesmo usuario invalida os anteriores ainda nao usados.
    """
    __tablename__ = "redefinicoes_senha"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    usuario: Mapped["Usuario"] = relationship(foreign_keys=[usuario_id])


class Empresa(Base):
    """
    As 4 empresas que emitem cobranca: CORDSUL, KRETZER, STAR SUL, FLC.
    Cada uma tem sua propria lista de clientes.
    """
    __tablename__ = "empresas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    razao_social: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cnpj: Mapped[str | None] = mapped_column(String(20), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    clientes: Mapped[list["Cliente"]] = relationship(
        back_populates="empresa", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Empresa {self.nome}>"


class Cliente(Base):
    """
    Um cliente atendido (local/unidade de prestacao de servico).
    Identificado pelo nome na tela; o CNPJ fica guardado para referencia
    interna (varios clientes podem compartilhar o mesmo CNPJ, como no
    caso de unidades de uma mesma rede).
    """
    __tablename__ = "clientes"
    __table_args__ = (
        UniqueConstraint("empresa_id", "nome", name="uq_cliente_empresa_nome"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    cnpj: Mapped[str | None] = mapped_column(String(20), nullable=True)
    municipio: Mapped[str | None] = mapped_column(String(100), nullable=True)
    endereco: Mapped[str | None] = mapped_column(String(300), nullable=True)
    bairro: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cidade: Mapped[str | None] = mapped_column(String(100), nullable=True)
    uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    cep: Mapped[str | None] = mapped_column(String(10), nullable=True)
    responsavel_nome: Mapped[str | None] = mapped_column(String(150), nullable=True)
    responsavel_telefone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    senha_acesso: Mapped[str | None] = mapped_column(String(200), nullable=True)
    chave_acesso: Mapped[str | None] = mapped_column(String(200), nullable=True)
    observacoes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    supervisor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    # posicao no Mapa de Clientes. geo_precisao: endereco (achou o endereco),
    # bairro (so achou o bairro - pino aproximado) ou manual (alguem ajustou no mapa)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geo_precisao: Mapped[str | None] = mapped_column(String(20), nullable=True)

    empresa: Mapped["Empresa"] = relationship(back_populates="clientes")
    supervisor: Mapped["Usuario | None"] = relationship()

    def __repr__(self) -> str:
        return f"<Cliente {self.nome}>"


class Colaborador(Base):
    """
    Funcionario operacional (zeladoria, limpeza, manutencao, etc).
    Vinculado a empresa e opcionalmente a um supervisor responsavel.
    O vinculo com cliente e opcional (nao vem da planilha oficial de
    funcionarios, mas fica disponivel para uso futuro).
    Nao acessa o app - existe aqui so como registro.
    """
    __tablename__ = "colaboradores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    registro: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    cpf: Mapped[str | None] = mapped_column(String(11), nullable=True)  # so os 11 digitos, sem mascara
    cargo: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contato: Mapped[str | None] = mapped_column(String(50), nullable=True)
    data_admissao: Mapped[date | None] = mapped_column(Date, nullable=True)
    aniversario_dia: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aniversario_mes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_fim_experiencia_30: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_fim_experiencia_90: Mapped[date | None] = mapped_column(Date, nullable=True)
    vt_numero_cartao: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vt_situacao: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vt_saldo: Mapped[float | None] = mapped_column(Float, nullable=True)
    seguro_vida_data_inclusao: Mapped[date | None] = mapped_column(Date, nullable=True)
    seguro_vida_data_exclusao: Mapped[date | None] = mapped_column(Date, nullable=True)
    supervisor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo")  # ativo | afastado | desligado
    data_desligamento: Mapped[date | None] = mapped_column(Date, nullable=True)
    eh_posto_vago: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    empresa: Mapped["Empresa"] = relationship()
    cliente: Mapped["Cliente | None"] = relationship()
    supervisor: Mapped["Usuario | None"] = relationship()

    def __repr__(self) -> str:
        return f"<Colaborador {self.nome}>"


class ColaboradorEvento(Base):
    """
    Linha do tempo do colaborador: anotacao, documento anexado (RG,
    exame, ASO...), atestado medico, falta (com quem cobriu), ferias,
    advertencia, etc. Tudo fica sempre vinculado a um colaborador.
    """
    __tablename__ = "colaborador_eventos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id"), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    data_inicio: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_fim: Mapped[date | None] = mapped_column(Date, nullable=True)
    colaborador_relacionado_id: Mapped[int | None] = mapped_column(
        ForeignKey("colaboradores.id"), nullable=True
    )
    colaborador_relacionado_nome_manual: Mapped[str | None] = mapped_column(String(150), nullable=True)
    horas: Mapped[float | None] = mapped_column(Float, nullable=True)  # so nos tipos horas_falta e horas_extras
    valor: Mapped[float | None] = mapped_column(Float, nullable=True)  # so no tipo desconto (R$)
    categoria_desconto: Mapped[str | None] = mapped_column(String(30), nullable=True)  # so no tipo desconto
    arquivo_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    arquivo_nome_original: Mapped[str | None] = mapped_column(String(200), nullable=True)
    registrado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    colaborador: Mapped["Colaborador"] = relationship(foreign_keys=[colaborador_id])
    colaborador_relacionado: Mapped["Colaborador | None"] = relationship(
        foreign_keys=[colaborador_relacionado_id]
    )
    registrado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<ColaboradorEvento {self.tipo} - colaborador {self.colaborador_id}>"


class HorarioServico(Base):
    """
    Mapa de servicos: em qual cliente um colaborador trabalha, em cada
    dia da semana e turno (manha/tarde), com o horario exato. Um
    colaborador pode atender varios clientes ao longo da semana.

    data_inicio/data_fim: quando esse vinculo comecou e terminou.
    Remover um horario NAO apaga a linha - so preenche data_fim (soft
    delete), pra manter o historico. A grade do dia a dia so mostra
    onde data_fim esta vazio (ainda ativo).
    """
    __tablename__ = "horarios_servico"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id"), nullable=False)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False)
    dia_semana: Mapped[str] = mapped_column(String(10), nullable=False)
    turno: Mapped[str] = mapped_column(String(10), nullable=False)  # manha | tarde
    hora_inicio: Mapped[str] = mapped_column(String(5), nullable=False)
    hora_fim: Mapped[str] = mapped_column(String(5), nullable=False)
    data_inicio: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    data_fim: Mapped[date | None] = mapped_column(Date, nullable=True)

    colaborador: Mapped["Colaborador"] = relationship()
    cliente: Mapped["Cliente"] = relationship()

    def __repr__(self) -> str:
        return f"<HorarioServico colaborador={self.colaborador_id} cliente={self.cliente_id} {self.dia_semana}/{self.turno}>"


class Veiculo(Base):
    """Veiculo da frota da empresa (ex: Fiat Mobi usado pelos supervisores)."""
    __tablename__ = "veiculos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    placa: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    modelo: Mapped[str] = mapped_column(String(100), nullable=False)
    ano: Mapped[int | None] = mapped_column(Integer, nullable=True)
    apelido: Mapped[str | None] = mapped_column(String(50), nullable=True)
    km_atual: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    def __repr__(self) -> str:
        return f"<Veiculo {self.placa}>"


class ManutencaoVeiculo(Base):
    """Registro de manutencao (preventiva ou corretiva) de um veiculo."""
    __tablename__ = "manutencoes_veiculo"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    veiculo_id: Mapped[int] = mapped_column(ForeignKey("veiculos.id"), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)  # preventiva | corretiva
    data: Mapped[date] = mapped_column(Date, nullable=False)
    km: Mapped[int] = mapped_column(Integer, nullable=False)
    descricao: Mapped[str] = mapped_column(String(500), nullable=False)
    custo: Mapped[float | None] = mapped_column(Float, nullable=True)
    registrado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    veiculo: Mapped["Veiculo"] = relationship()
    registrado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<ManutencaoVeiculo {self.tipo} - veiculo {self.veiculo_id}>"


class CustoDiario(Base):
    """
    Custo do proprio bolso que um usuario (normalmente supervisor) paga
    durante o dia, para depois ser reembolsado pelo escritorio.
    """
    __tablename__ = "custos_diarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    tipo: Mapped[str] = mapped_column(String(50), nullable=False)
    valor: Mapped[float] = mapped_column(Float, nullable=False)
    data: Mapped[date] = mapped_column(Date, nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(500), nullable=True)
    nome_beneficiario: Mapped[str | None] = mapped_column(String(150), nullable=True)
    chave_pix: Mapped[str | None] = mapped_column(String(500), nullable=True)
    colaborador_id: Mapped[int | None] = mapped_column(ForeignKey("colaboradores.id"), nullable=True)
    status_diaria: Mapped[str | None] = mapped_column(String(30), nullable=True)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    cobertura_colaborador_id: Mapped[int | None] = mapped_column(ForeignKey("colaboradores.id"), nullable=True)
    freelancer_id: Mapped[int | None] = mapped_column(ForeignKey("freelancers.id"), nullable=True)
    comprovante_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    comprovante_nome_original: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reembolsado: Mapped[bool] = mapped_column(Boolean, default=False)
    notificado: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    usuario: Mapped["Usuario"] = relationship(foreign_keys=[usuario_id])
    colaborador: Mapped["Colaborador | None"] = relationship(foreign_keys=[colaborador_id])
    cliente: Mapped["Cliente | None"] = relationship(foreign_keys=[cliente_id])
    cobertura_colaborador: Mapped["Colaborador | None"] = relationship(foreign_keys=[cobertura_colaborador_id])
    freelancer: Mapped["Freelancer | None"] = relationship(foreign_keys=[freelancer_id])
    anexos: Mapped[list["CustoDiarioAnexo"]] = relationship(
        back_populates="custo", order_by="CustoDiarioAnexo.criado_em", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<CustoDiario {self.tipo} - usuario {self.usuario_id} - R${self.valor}>"


class CustoDiarioAnexo(Base):
    """
    Um comprovante anexado a um custo diario. Um custo pode ter varios
    (nota fiscal + foto do local, por exemplo), e podem ser anexados a
    qualquer momento, inclusive depois do custo ja ter sido lancado.
    """
    __tablename__ = "custos_diarios_anexos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    custo_diario_id: Mapped[int] = mapped_column(ForeignKey("custos_diarios.id"), nullable=False)
    arquivo_path: Mapped[str] = mapped_column(String(300), nullable=False)
    arquivo_nome_original: Mapped[str] = mapped_column(String(200), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    custo: Mapped["CustoDiario"] = relationship(back_populates="anexos")

    def __repr__(self) -> str:
        return f"<CustoDiarioAnexo custo={self.custo_diario_id} nome={self.arquivo_nome_original}>"


class EstoqueItem(Base):
    """
    Um tipo de peca+tamanho, com a quantidade atual em estoque. A
    quantidade so muda atraves de EstoqueMovimento, para manter
    historico de entradas e saidas.

    empresa_id e opcional: so faz sentido pra pecas com a logo
    impressa (ex: camiseta), que precisam de estoque separado por
    empresa. Itens sem logo (calca, sapato, moletom, etc.) ficam com
    empresa_id nulo - um estoque geral, compartilhado entre todas.
    """
    __tablename__ = "estoque_itens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"), nullable=True)
    tipo_peca: Mapped[str] = mapped_column(String(50), nullable=False)
    tamanho: Mapped[str] = mapped_column(String(20), nullable=False)
    quantidade_atual: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    empresa: Mapped["Empresa"] = relationship()

    def __repr__(self) -> str:
        return f"<EstoqueItem {self.tipo_peca} {self.tamanho} - empresa {self.empresa_id}>"


class EstoqueMovimento(Base):
    """Um registro de entrada ou saida de um item do estoque."""
    __tablename__ = "estoque_movimentos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("estoque_itens.id"), nullable=False)
    tipo: Mapped[str] = mapped_column(String(10), nullable=False)  # entrada | saida
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False)
    motivo: Mapped[str | None] = mapped_column(String(300), nullable=True)
    colaborador_id: Mapped[int | None] = mapped_column(ForeignKey("colaboradores.id"), nullable=True)
    entregue_para_nome_manual: Mapped[str | None] = mapped_column(String(150), nullable=True)
    registrado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    item: Mapped["EstoqueItem"] = relationship()
    colaborador: Mapped["Colaborador | None"] = relationship()
    registrado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<EstoqueMovimento {self.tipo} {self.quantidade} - item {self.item_id}>"


class MetlifeLancamento(Base):
    """
    Um lancamento do plano Metlife vinculado a um colaborador titular.
    Se nome_dependente for nulo, e o lancamento do proprio titular;
    caso contrario, e um dependente dele.
    """
    __tablename__ = "metlife_lancamentos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id"), nullable=False)
    nome_dependente: Mapped[str | None] = mapped_column(String(150), nullable=True)
    valor: Mapped[float | None] = mapped_column(Float, nullable=True)
    desconta: Mapped[bool] = mapped_column(Boolean, default=False)
    data_inclusao: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_exclusao: Mapped[date | None] = mapped_column(Date, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    colaborador: Mapped["Colaborador"] = relationship()

    def __repr__(self) -> str:
        return f"<MetlifeLancamento colaborador={self.colaborador_id} dependente={self.nome_dependente}>"


class HistoricoMapaServico(Base):
    """
    Log de auditoria: registra toda vez que um vinculo colaborador+
    cliente no mapa de servicos e criado, encerrado ou editado. E o
    detalhe por baixo dos panos - a consulta principal de "quanto
    tempo ficou" usa direto data_inicio/data_fim do HorarioServico,
    sem precisar ler este log.
    """
    __tablename__ = "historico_mapa_servico"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horario_servico_id: Mapped[int] = mapped_column(ForeignKey("horarios_servico.id"), nullable=False)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id"), nullable=False)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False)
    tipo_evento: Mapped[str] = mapped_column(String(20), nullable=False)  # iniciado | encerrado | editado
    dia_semana: Mapped[str] = mapped_column(String(10), nullable=False)
    turno: Mapped[str] = mapped_column(String(10), nullable=False)
    hora_inicio: Mapped[str] = mapped_column(String(5), nullable=False)
    hora_fim: Mapped[str] = mapped_column(String(5), nullable=False)
    motivo: Mapped[str | None] = mapped_column(String(300), nullable=True)
    registrado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    colaborador: Mapped["Colaborador"] = relationship()
    cliente: Mapped["Cliente"] = relationship()
    registrado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<HistoricoMapaServico {self.tipo_evento} - colaborador {self.colaborador_id} cliente {self.cliente_id}>"


class UsuarioPermissao(Base):
    """
    Permissao explicita de um usuario para um modulo especifico,
    definida por um super_admin (Caroline/Sidnei). Quando existe uma
    linha aqui para (usuario, modulo), ela vale por cima da regra
    padrao do sistema (habilitado=True libera mesmo se o padrao
    bloquearia; habilitado=False bloqueia mesmo se o padrao liberaria).
    Sem linha aqui, vale a regra padrao de cada modulo.
    """
    __tablename__ = "usuario_permissoes"
    __table_args__ = (UniqueConstraint("usuario_id", "modulo", name="uq_usuario_modulo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    modulo: Mapped[str] = mapped_column(String(50), nullable=False)
    habilitado: Mapped[bool] = mapped_column(Boolean, nullable=False)
    atualizado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)

    usuario: Mapped["Usuario"] = relationship(foreign_keys=[usuario_id])
    atualizado_por: Mapped["Usuario"] = relationship(foreign_keys=[atualizado_por_id])

    def __repr__(self) -> str:
        return f"<UsuarioPermissao usuario={self.usuario_id} modulo={self.modulo} habilitado={self.habilitado}>"


class ClienteCronograma(Base):
    """
    Cronograma de atividades de um cliente (o que precisa ser feito, em
    quais dias). Pode ser digitado direto no sistema (campo grupos, em
    JSON) ou substituido por um arquivo anexado (PDF/Excel que o
    cliente ja tinha pronto) - os dois formatos convivem, mas quando ha
    arquivo anexado ele e o que conta pra visualizacao/impressao.

    Formato de "grupos" (lista de dicionarios):
    [
      {
        "nome": "Diariamente",
        "atividades": [
          {"descricao": "Banheiros (Fem./Masc.)", "dias": ["terca", "sexta"]},
          ...
        ]
      },
      ...
    ]
    """
    __tablename__ = "cliente_cronogramas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), unique=True, nullable=False)
    responsavel: Mapped[str | None] = mapped_column(String(150), nullable=True)
    funcionario: Mapped[str | None] = mapped_column(String(150), nullable=True)
    carga_horaria: Mapped[str | None] = mapped_column(String(150), nullable=True)
    observacoes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    grupos: Mapped[list | None] = mapped_column(JSON, nullable=True)
    arquivo_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    arquivo_nome_original: Mapped[str | None] = mapped_column(String(200), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)
    atualizado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)

    cliente: Mapped["Cliente"] = relationship()
    atualizado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<ClienteCronograma cliente={self.cliente_id}>"


class TarefaAgendada(Base):
    """
    Lembrete/tarefa marcada numa data especifica - tipo um calendario
    simples. Quando a data chega, aparece um alerta na entrada do
    sistema (Painel) e um contador no menu.
    """
    __tablename__ = "tarefas_agendadas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    titulo: Mapped[str] = mapped_column(String(150), nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    data: Mapped[date] = mapped_column(Date, nullable=False)
    concluida: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    criado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<TarefaAgendada titulo={self.titulo} data={self.data}>"


class VagaAberta(Base):
    """
    Mural de vagas de emprego em aberto - mesma logica visual do mural
    de avisos, mas numa aba separada ("Vagas Abertas").
    """
    __tablename__ = "vagas_abertas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    titulo: Mapped[str] = mapped_column(String(150), nullable=False)
    descricao: Mapped[str] = mapped_column(String(1500), nullable=False)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    aberta: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    cliente: Mapped["Cliente | None"] = relationship()
    criado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<VagaAberta titulo={self.titulo}>"


class Freelancer(Base):
    """
    Cadastro leve de freelancers/terceirizados que cobrem diarias -
    NAO e um Colaborador (nao entram na folha de pagamento, recebem
    por diaria avulsa). Guarda so nome e chave PIX, pra que na proxima
    vez que a pessoa cobrir uma diaria, o PIX ja venha preenchido
    automaticamente.
    """
    __tablename__ = "freelancers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(150), nullable=False)
    chave_pix: Mapped[str | None] = mapped_column(String(500), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    def __repr__(self) -> str:
        return f"<Freelancer nome={self.nome}>"


class ConfirmacaoPostoVago(Base):
    """
    Registra que um supervisor confirmou/reconheceu o alerta de posto
    vago pra um cliente numa data especifica (o alerta que avisa 1 dia
    antes). Depois de confirmado, a mensagem aparece riscada no painel.
    """
    __tablename__ = "confirmacoes_posto_vago"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False)
    data_alvo: Mapped[date] = mapped_column(Date, nullable=False)
    confirmado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    confirmado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    cliente: Mapped["Cliente"] = relationship()
    confirmado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<ConfirmacaoPostoVago cliente={self.cliente_id} data={self.data_alvo}>"


class VisitaSupervisao(Base):
    """
    Registro de uma visita presencial que um supervisor fez a um cliente
    - data, com quem falou no local, e observacoes. Usado pra saber
    quando foi a ultima vez que cada cliente foi visitado.
    """
    __tablename__ = "visitas_supervisao"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False)
    supervisor_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    data_visita: Mapped[date] = mapped_column(Date, nullable=False)
    pessoa_com_quem_falou: Mapped[str | None] = mapped_column(String(150), nullable=True)
    observacoes: Mapped[str | None] = mapped_column(String(1500), nullable=True)
    acoes: Mapped[str | None] = mapped_column(String(1500), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    cliente: Mapped["Cliente"] = relationship()
    supervisor: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<VisitaSupervisao cliente={self.cliente_id} data={self.data_visita}>"


class VisitaComercial(Base):
    """
    Visita a um local que AINDA NAO e cliente - seja por prospeccao do
    proprio supervisor, seja um orcamento aprovado que o escritorio
    pediu pra alguem ir levantar no local. Passa por um funil de status
    (solicitada -> visitada -> proposta enviada -> fechada/perdida) e,
    quando fecha, pode ser convertida num Cliente (cliente_id).
    """
    __tablename__ = "visitas_comerciais"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    origem: Mapped[str] = mapped_column(String(30), nullable=False)  # "prospeccao" ou "orcamento_aprovado"
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="solicitada")
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"), nullable=True)
    nome_local: Mapped[str] = mapped_column(String(200), nullable=False)
    endereco: Mapped[str | None] = mapped_column(String(300), nullable=True)
    bairro: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cidade: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contato_nome: Mapped[str | None] = mapped_column(String(150), nullable=True)
    contato_cargo: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contato_telefone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    contato_email: Mapped[str | None] = mapped_column(String(150), nullable=True)
    data_prevista: Mapped[date | None] = mapped_column(Date, nullable=True)  # quando o escritorio quer que a visita aconteca
    data_visita: Mapped[date | None] = mapped_column(Date, nullable=True)
    tipo_servico: Mapped[str | None] = mapped_column(String(50), nullable=True)
    qtd_postos: Mapped[int | None] = mapped_column(Integer, nullable=True)
    horarios: Mapped[str | None] = mapped_column(String(300), nullable=True)
    valor_estimado: Mapped[float | None] = mapped_column(Float, nullable=True)
    observacoes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    proximo_passo: Mapped[str | None] = mapped_column(String(500), nullable=True)
    data_retorno: Mapped[date | None] = mapped_column(Date, nullable=True)
    motivo_perda: Mapped[str | None] = mapped_column(String(500), nullable=True)
    responsavel_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)

    empresa: Mapped["Empresa | None"] = relationship()
    responsavel: Mapped["Usuario"] = relationship(foreign_keys=[responsavel_id])
    criado_por: Mapped["Usuario"] = relationship(foreign_keys=[criado_por_id])
    cliente: Mapped["Cliente | None"] = relationship()
    anexos: Mapped[list["VisitaComercialAnexo"]] = relationship(
        back_populates="visita", order_by="VisitaComercialAnexo.criado_em", cascade="all, delete-orphan"
    )
    audios: Mapped[list["VisitaComercialAudio"]] = relationship(
        back_populates="visita", order_by="VisitaComercialAudio.criado_em", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<VisitaComercial {self.nome_local} ({self.status})>"


class VisitaComercialAnexo(Base):
    """Foto do local ou documento (planta, orcamento em PDF) de uma visita comercial."""
    __tablename__ = "visitas_comerciais_anexos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visita_comercial_id: Mapped[int] = mapped_column(ForeignKey("visitas_comerciais.id"), nullable=False)
    arquivo_path: Mapped[str] = mapped_column(String(300), nullable=False)
    arquivo_nome_original: Mapped[str] = mapped_column(String(200), nullable=False)
    enviado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    visita: Mapped["VisitaComercial"] = relationship(back_populates="anexos")
    enviado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<VisitaComercialAnexo visita={self.visita_comercial_id} nome={self.arquivo_nome_original}>"


class ClienteContrato(Base):
    """
    Dados comerciais do contrato de um cliente (CRM): quanto ele paga,
    desde quando, ate quando, quando e o proximo reajuste e quantos
    postos (pessoas) foram contratados. Um contrato por cliente - quando
    o contrato e renovado, os campos sao atualizados no mesmo registro.
    """
    __tablename__ = "cliente_contratos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), unique=True, nullable=False)
    valor_mensal: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_inicio: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_fim: Mapped[date | None] = mapped_column(Date, nullable=True)
    renovacao_automatica: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data_reajuste: Mapped[date | None] = mapped_column(Date, nullable=True)
    indice_reajuste: Mapped[str | None] = mapped_column(String(30), nullable=True)
    postos_contratados: Mapped[int | None] = mapped_column(Integer, nullable=True)
    observacoes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)
    atualizado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)

    cliente: Mapped["Cliente"] = relationship()
    atualizado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<ClienteContrato cliente={self.cliente_id} valor={self.valor_mensal}>"


class ClienteContato(Base):
    """
    Pessoa de contato do lado do cliente (sindico, administradora,
    zelador, financeiro...). Um cliente pode ter varios; um deles pode
    ser marcado como principal.
    """
    __tablename__ = "cliente_contatos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False)
    nome: Mapped[str] = mapped_column(String(150), nullable=False)
    papel: Mapped[str] = mapped_column(String(30), nullable=False, default="outro")
    telefone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(150), nullable=True)
    principal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    observacoes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    cliente: Mapped["Cliente"] = relationship()

    def __repr__(self) -> str:
        return f"<ClienteContato {self.nome} ({self.papel})>"


class PesquisaSatisfacao(Base):
    """
    Resposta de pesquisa de satisfacao de um cliente, no formato NPS
    (nota de 0 a 10 para "o quanto recomendaria nosso servico"). Pode ser
    registrada pelo supervisor na visita ou pelo escritorio por telefone.
    """
    __tablename__ = "pesquisas_satisfacao"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False)
    data_pesquisa: Mapped[date] = mapped_column(Date, nullable=False)
    nota: Mapped[int] = mapped_column(Integer, nullable=False)
    respondido_por: Mapped[str | None] = mapped_column(String(150), nullable=True)
    comentario: Mapped[str | None] = mapped_column(String(1500), nullable=True)
    registrado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    cliente: Mapped["Cliente"] = relationship()
    registrado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<PesquisaSatisfacao cliente={self.cliente_id} nota={self.nota}>"


class VisitaComercialAudio(Base):
    """
    Audio gravado pelo supervisor descrevendo a visita. Um job transcreve
    o audio na propria VPS (Whisper) e preenche os campos vazios da visita
    com o que conseguir reconhecer. Depois de 48 horas o arquivo de audio e
    apagado (arquivo_path vira None) e so a transcricao fica guardada.
    """
    __tablename__ = "visitas_comerciais_audios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    visita_comercial_id: Mapped[int] = mapped_column(ForeignKey("visitas_comerciais.id"), nullable=False)
    arquivo_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    arquivo_mime: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tamanho_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duracao_segundos: Mapped[float | None] = mapped_column(Float, nullable=True)
    status_transcricao: Mapped[str] = mapped_column(String(20), nullable=False, default="pendente")  # pendente, processando, concluida, erro
    transcricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    sugestoes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    campos_preenchidos: Mapped[list | None] = mapped_column(JSON, nullable=True)
    erro_transcricao: Mapped[str | None] = mapped_column(String(500), nullable=True)
    transcricao_iniciada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transcrito_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    audio_apagado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    enviado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    visita: Mapped["VisitaComercial"] = relationship(back_populates="audios")
    enviado_por: Mapped["Usuario"] = relationship()

    def __repr__(self) -> str:
        return f"<VisitaComercialAudio visita={self.visita_comercial_id} status={self.status_transcricao}>"


class MovimentacaoMes(Base):
    """
    Movimentacao de cobranca de uma empresa num mes (menu Gerencia) - o
    cabecalho da antiga aba da planilha: as aliquotas do mes, que valem
    para todas as linhas. Mudou o imposto, muda aqui e tudo recalcula.
    """
    __tablename__ = "movimentacao_meses"
    __table_args__ = (
        UniqueConstraint("empresa_id", "ano", "mes", name="uq_movimentacao_empresa_mes"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), nullable=False)
    ano: Mapped[int] = mapped_column(Integer, nullable=False)
    mes: Mapped[int] = mapped_column(Integer, nullable=False)
    aliquota_iss: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    aliquota_inss: Mapped[float] = mapped_column(Float, nullable=False, default=11)
    simples_limpeza: Mapped[float | None] = mapped_column(Float, nullable=True)
    simples_apoio: Mapped[float | None] = mapped_column(Float, nullable=True)
    fechado: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    empresa: Mapped["Empresa"] = relationship()
    linhas: Mapped[list["MovimentacaoLinha"]] = relationship(
        back_populates="cabecalho", order_by="MovimentacaoLinha.ordem", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<MovimentacaoMes empresa={self.empresa_id} {self.mes:02d}/{self.ano}>"


class MovimentacaoLinha(Base):
    """
    Um cliente cobrado no mes. O valor da nota e a soma da composicao
    (valor mensal + adicionais/descontos); ISS, INSS e boleto sao sempre
    calculados (movimentacao.calcular_linha), nunca guardados. Itens da
    composicao marcados como fixos, a observacao fixa e a remessa passam
    para o mes seguinte quando ele e gerado.
    """
    __tablename__ = "movimentacao_linhas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mes_id: Mapped[int] = mapped_column(ForeignKey("movimentacao_meses.id"), nullable=False)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    remessa: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    nome_cliente: Mapped[str] = mapped_column(String(200), nullable=False)
    cnpj: Mapped[str | None] = mapped_column(String(20), nullable=True)
    municipio: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tipo_servico: Mapped[str] = mapped_column(String(20), nullable=False, default="limpeza")
    retem_iss: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    retem_inss: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    composicao: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # [{"descricao", "valor", "fixo"}]
    numero_nota: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vencimento: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nota_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # nota fiscal emitida
    boleto_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cliente_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    exige_documentos: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    documentos_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    observacao: Mapped[str | None] = mapped_column(String(1000), nullable=True)  # fixa, passa pro mes seguinte
    observacao_mes: Mapped[str | None] = mapped_column(String(1000), nullable=True)  # so deste mes
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    cabecalho: Mapped["MovimentacaoMes"] = relationship(back_populates="linhas")
    cliente: Mapped["Cliente | None"] = relationship()

    def __repr__(self) -> str:
        return f"<MovimentacaoLinha mes={self.mes_id} {self.nome_cliente}>"


class RetornoDocumento(Base):
    """
    Retorno de documentos (antes a planilha "Retorno de documentos.xlsx"):
    um documento de um colaborador numa competencia (mes do ponto) que o
    supervisor trouxe de volta assinado. Sem linha = pendente. As regras
    (quais documentos cada mes tem, o que conta como em falta) estao em
    retorno_documentos.py.
    """
    __tablename__ = "retorno_documentos"
    __table_args__ = (
        UniqueConstraint("colaborador_id", "ano", "mes", "documento", name="uq_retorno_documento"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    colaborador_id: Mapped[int] = mapped_column(ForeignKey("colaboradores.id"), nullable=False, index=True)
    ano: Mapped[int] = mapped_column(Integer, nullable=False)
    mes: Mapped[int] = mapped_column(Integer, nullable=False)
    documento: Mapped[str] = mapped_column(String(20), nullable=False)  # ponto | holerite | holerite_13 | va_vt | ficha_epi
    situacao: Mapped[str] = mapped_column(String(20), nullable=False)  # ok | faltando | nao_se_aplica
    observacao: Mapped[str | None] = mapped_column(String(300), nullable=True)
    atualizado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    colaborador: Mapped["Colaborador"] = relationship()
    atualizado_por: Mapped["Usuario | None"] = relationship()

    def __repr__(self) -> str:
        return f"<RetornoDocumento colaborador={self.colaborador_id} {self.mes:02d}/{self.ano} {self.documento}>"


class PropostaComercial(Base):
    """
    Proposta comercial (menu Gerencia > Proposta Comercial): os dados que
    mudam de cliente para cliente no modelo "Proposta CORDSUL - Clean
    Vermelha". O PDF e montado por proposta_pdf.py; os valores de cada
    linha ficam em PropostaItem.
    """
    __tablename__ = "propostas_comerciais"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)  # ex: 2026-0007
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="rascunho")  # rascunho | enviada | aceita | recusada
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id"), nullable=True)  # se ja for cliente
    cliente_nome: Mapped[str] = mapped_column(String(200), nullable=False)  # "Preparada para"
    destinatario: Mapped[str | None] = mapped_column(String(150), nullable=True)  # ex: Sra. Bruna
    cidade_emissao: Mapped[str] = mapped_column(String(100), nullable=False, default="Florianópolis")
    data_emissao: Mapped[date] = mapped_column(Date, nullable=False)
    servico_subtitulo: Mapped[str] = mapped_column(String(150), nullable=False, default="Limpeza e conservação")
    validade_dias: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mes_reajuste: Mapped[str] = mapped_column(String(20), nullable=False, default="janeiro")
    aviso_previo_dias: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    contato_nome: Mapped[str] = mapped_column(String(150), nullable=False, default="Caroline Medeiros")
    observacoes_proposta: Mapped[str | None] = mapped_column(Text, nullable=True)  # sai no PDF
    anotacoes_internas: Mapped[str | None] = mapped_column(Text, nullable=True)  # nao sai no PDF
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    cliente: Mapped["Cliente | None"] = relationship()
    criado_por: Mapped["Usuario"] = relationship()
    itens: Mapped[list["PropostaItem"]] = relationship(
        back_populates="proposta", cascade="all, delete-orphan", order_by="PropostaItem.ordem"
    )

    def __repr__(self) -> str:
        return f"<PropostaComercial {self.numero} {self.cliente_nome}>"


class PropostaItem(Base):
    """
    Uma linha da tabela "Valores da proposta". O valor mensal sai de um de
    tres modos de calculo:
      - posto:  qtd x horas/dia x vezes por semana x semanas no mes x valor da hora
      - visita: qtd x vezes por semana x semanas no mes x valor por visita
      - fixo:   valor mensal digitado
    valor_calculado guarda a conta; valor_mensal e o que vai para o PDF
    (igual ao calculado, ou ajustado/arredondado a mao).
    """
    __tablename__ = "proposta_itens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proposta_id: Mapped[int] = mapped_column(ForeignKey("propostas_comerciais.id"), nullable=False, index=True)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    grupo: Mapped[str] = mapped_column(String(60), nullable=False, default="Limpeza")  # titulo da tabela no PDF
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    funcao: Mapped[str] = mapped_column(String(100), nullable=False)
    modo_calculo: Mapped[str] = mapped_column(String(10), nullable=False, default="posto")  # posto | visita | fixo
    dias_semana: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # ["seg", "qua", ...] - opcional
    vezes_por_semana: Mapped[int | None] = mapped_column(Integer, nullable=True)
    horas_por_dia: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_hora: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_visita: Mapped[float | None] = mapped_column(Float, nullable=True)
    semanas_mes: Mapped[float] = mapped_column(Float, nullable=False, default=4.33)
    com_produtos: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    frequencia_texto: Mapped[str | None] = mapped_column(String(120), nullable=True)  # sobrescreve o texto automatico
    carga_horaria_texto: Mapped[str | None] = mapped_column(String(120), nullable=True)  # sobrescreve o texto automatico
    valor_calculado: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    valor_mensal: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    valor_manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # valor_mensal ajustado a mao

    proposta: Mapped["PropostaComercial"] = relationship(back_populates="itens")

    def __repr__(self) -> str:
        return f"<PropostaItem {self.quantidade}x {self.funcao} R${self.valor_mensal}>"


class PropostaTabelaPreco(Base):
    """
    Tabela de precos de referencia das propostas: valor da hora (modo posto)
    ou valor por visita (modo visita) por funcao e frequencia semanal -
    1x por semana tem um preco, 5x por semana outro. Ao montar uma linha da
    proposta a tela sugere o preco daqui (pode ser alterado na proposta).
    horas_por_dia vazio vale para qualquer carga.
    """
    __tablename__ = "proposta_tabela_precos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    funcao: Mapped[str] = mapped_column(String(100), nullable=False)
    modo_calculo: Mapped[str] = mapped_column(String(10), nullable=False)  # posto | visita
    vezes_por_semana: Mapped[int] = mapped_column(Integer, nullable=False)
    horas_por_dia: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor: Mapped[float] = mapped_column(Float, nullable=False)
    observacao: Mapped[str | None] = mapped_column(String(200), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    def __repr__(self) -> str:
        return f"<PropostaTabelaPreco {self.funcao} {self.modo_calculo} {self.vezes_por_semana}x R${self.valor}>"


class SolicitacaoProposta(Base):
    """
    Pedido de proposta de um cliente/prospect (menu Gerencia > Solicitacoes
    de Proposta). Hoje preenchido a mao; no futuro gravado pelo agente de IA
    do WhatsApp (origem "whatsapp", conversa em historico_conversa). A
    gerencia confere, aprova/recusa e gera a PropostaComercial a partir
    daqui. Listas de status/turno/etc. em solicitacoes_proposta.py.
    """
    __tablename__ = "solicitacoes_proposta"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    origem: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")  # manual | whatsapp | site | simulador

    cliente_nome: Mapped[str | None] = mapped_column(String(150), nullable=True)  # pessoa de contato
    cliente_empresa: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cliente_cnpj: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cliente_telefone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    cliente_email: Mapped[str | None] = mapped_column(String(150), nullable=True)

    tipo_servico: Mapped[str | None] = mapped_column(String(30), nullable=True)  # chaves de TIPOS_SERVICO_COMERCIAL
    endereco_local: Mapped[str | None] = mapped_column(String(300), nullable=True)
    cidade: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tipo_contrato: Mapped[str | None] = mapped_column(String(20), nullable=True)  # continuo | pontual
    dias_semana: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # ["seg", "qua", ...]
    turno: Mapped[str | None] = mapped_column(String(20), nullable=True)  # manha | tarde | noite | integral | personalizado
    horario_inicio: Mapped[str | None] = mapped_column(String(5), nullable=True)  # HH:MM
    horario_fim: Mapped[str | None] = mapped_column(String(5), nullable=True)  # HH:MM
    quantidade_pessoas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    descricao_atividades: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_inicio_desejada: Mapped[date | None] = mapped_column(Date, nullable=True)
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    historico_conversa: Mapped[list | dict | None] = mapped_column(JSON, nullable=True)  # conversa da IA (futuro)

    status: Mapped[str] = mapped_column(String(30), nullable=False, default="novo")
    validado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    validado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    motivo_recusa: Mapped[str | None] = mapped_column(Text, nullable=True)
    # SET NULL: excluir a proposta (tela de Proposta Comercial) so desfaz o vinculo
    proposta_id: Mapped[int | None] = mapped_column(
        ForeignKey("propostas_comerciais.id", ondelete="SET NULL"), nullable=True
    )
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)

    validado_por: Mapped["Usuario | None"] = relationship(foreign_keys=[validado_por_id])
    criado_por: Mapped["Usuario | None"] = relationship(foreign_keys=[criado_por_id])
    proposta: Mapped["PropostaComercial | None"] = relationship()

    def __repr__(self) -> str:
        return f"<SolicitacaoProposta {self.id} {self.cliente_empresa or self.cliente_nome} {self.status}>"


class ConversaAgente(Base):
    """
    Conversa do agente de solicitacao de proposta (motor em
    agente_proposta.py). Canal "simulador" (tela Gerencia > Simulador do
    agente) hoje; "whatsapp" (Cloud API oficial da Meta) na etapa seguinte,
    com o mesmo motor. estado = estado do motor (etapa, dados coletados...);
    os dados sao copiados a cada mensagem para a SolicitacaoProposta ligada.
    """
    __tablename__ = "conversas_agente"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    canal: Mapped[str] = mapped_column(String(20), nullable=False, default="simulador")  # simulador | whatsapp
    telefone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    estado: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    mensagens: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # [{autor, texto, em}]
    encerrada: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cenario: Mapped[str | None] = mapped_column(String(60), nullable=True)  # chave em cenarios_agente.py
    # SET NULL: apagar a solicitacao nao apaga a conversa
    solicitacao_id: Mapped[int | None] = mapped_column(
        ForeignKey("solicitacoes_proposta.id", ondelete="SET NULL"), nullable=True
    )
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)  # quem rodou o simulador

    solicitacao: Mapped["SolicitacaoProposta | None"] = relationship()
    usuario: Mapped["Usuario | None"] = relationship()

    def __repr__(self) -> str:
        return f"<ConversaAgente {self.id} {self.canal} {self.telefone}>"
