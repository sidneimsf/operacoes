import hashlib
import json
import re
import secrets
import unicodedata
import os
import uuid
from datetime import date, datetime, time, timedelta, timezone
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

import jwt
from alertas_aso import verificar_e_enviar_alertas
from audios_visita import apagar_audios_expirados, transcrever_audios_pendentes
from alertas_crm import verificar_e_enviar_crm
from alertas_custos import verificar_e_enviar_custos
from alertas_experiencia import verificar_e_enviar_experiencias
from email_alertas import envio_email_ativo
from apscheduler.schedulers.background import BackgroundScheduler
from crm_saude import (
    CATEGORIAS_MOTIVO,
    CHAVES_INDICE_REAJUSTE,
    CHAVES_PAPEL_CONTATO,
    FAIXAS_SAUDE,
    INDICES_REAJUSTE,
    JANELA_PESQUISA_DIAS,
    NOME_CLIENTE_INTERNO,
    PAPEIS_CONTATO,
    PESQUISA_DESATUALIZADA_DIAS,
    calcular_nps,
    calcular_saude_carteira,
    classificar_nps,
    notas_nps_vigentes,
    resumir_carteira,
    serializar_contrato,
)
from database import SessionLocal, get_db
from models import (
    RedefinicaoSenha,
    Aviso,
    AvisoExclusao,
    AvisoOk,
    Chamado,
    Cliente,
    ClienteContato,
    ClienteContrato,
    ClienteCronograma,
    ConfirmacaoPostoVago,
    Freelancer,
    TarefaAgendada,
    VagaAberta,
    VisitaComercial,
    VisitaComercialAnexo,
    VisitaComercialAudio,
    VisitaSupervisao,
    Colaborador,
    ColaboradorEvento,
    CustoDiario,
    CustoDiarioAnexo,
    Empresa,
    EstoqueItem,
    EstoqueMovimento,
    HistoricoMapaServico,
    HorarioServico,
    ManutencaoVeiculo,
    MetlifeLancamento,
    MovimentacaoLinha,
    MovimentacaoMes,
    PesquisaSatisfacao,
    PropostaComercial,
    PropostaItem,
    PropostaTabelaPreco,
    RetornoDocumento,
    SolicitacaoProposta,
    ConversaAgente,
    Usuario,
    UsuarioPermissao,
    Veiculo,
)
from folha_ponto import gerar_folha_ponto_pdf
from geocodificar_clientes import iniciar_em_segundo_plano as iniciar_localizacao_clientes
from geocodificar_clientes import localizar_cliente
from geocodificar_clientes import situacao as situacao_localizacao_clientes
from importar_enderecos import casar_com_clientes, ler_planilha, mudancas_da_linha
from proposta_pdf import gerar_pdf_proposta
from cronograma_pdf import gerar_cronograma_pdf
from propostas import (
    CHAVES_MODO_CALCULO,
    CHAVES_STATUS_PROPOSTA,
    DIAS_SEMANA,
    EMPRESA_PROPOSTA,
    MESES,
    MODOS_CALCULO,
    SEMANAS_MES_PADRAO,
    STATUS_PROPOSTA,
    calcular_item,
    ordenar_dias,
    proximo_numero,
    sugerir_preco,
    texto_carga_horaria,
    texto_frequencia,
    vezes_efetivas,
)
from resumo_dia import hoje_brasilia, montar_resumo_dia
from solicitacoes_proposta import (
    ORIGENS_SOLICITACAO,
    STATUS_EDITAVEIS,
    STATUS_SOLICITACAO,
    TIPOS_CONTRATO,
    TURNOS,
    campos_faltando,
    montar_dados_proposta,
    so_digitos,
)
from resumo_dia_pdf import gerar_resumo_dia_pdf
from agente_proposta import ETAPAS_LABEL, observacoes_do_estado, processar_mensagem
from cenarios_agente import CENARIOS, CENARIOS_POR_CHAVE, TELEFONE_TESTE, verificar as verificar_cenario
from pydantic import ValidationError
import movimentacao
import retorno_documentos
import retorno_documentos_relatorio
from movimentacao_pdf import gerar_movimentacao_pdf
from schemas import (
    AlterarSenhaRequest,
    RedefinirSenhaRequest,
    VerificarRedefinicaoRequest,
    AvisoCreate,
    ChamadoCreate,
    ClienteCronogramaUpdate,
    TarefaAgendadaCreate,
    TarefaAgendadaUpdate,
    VagaAbertaCreate,
    VagaAbertaUpdate,
    VisitaComercialConverter,
    VisitaComercialCreate,
    VisitaComercialUpdate,
    VisitaSupervisaoCreate,
    VisitaSupervisaoUpdate,
    ChamadoEdicaoUpdate,
    ChamadoFinalizar,
    ChamadoStatusUpdate,
    ClienteContatoCreate,
    ClienteContatoUpdate,
    ClienteContratoUpdate,
    ClienteCreate,
    ClienteUpdate,
    ColaboradorCreate,
    ColaboradorEventoUpdate,
    ColaboradorUpdate,
    CustoDiarioUpdate,
    EstoqueItemCreate,
    EstoqueItemUpdate,
    EstoqueMovimentoCreate,
    HorarioServicoCreate,
    HorarioServicoUpdate,
    LoginRequest,
    ManutencaoVeiculoCreate,
    ManutencaoVeiculoUpdate,
    MetlifeLancamentoCreate,
    MetlifeLancamentoUpdate,
    MovimentacaoGerar,
    MovimentacaoLinhaDados,
    MovimentacaoMesUpdate,
    MovimentacaoNumerar,
    PermissaoUpdate,
    PesquisaSatisfacaoCreate,
    PropostaCalculoEntrada,
    PropostaEntrada,
    PropostaItemEntrada,
    PropostaStatusUpdate,
    PropostaTabelaPrecoEntrada,
    RetornoDocumentoMarcar,
    RetornoDocumentoMarcarTodos,
    SolicitacaoPropostaEntrada,
    ConversaAgenteEntrada,
    MensagemAgenteEntrada,
    SolicitacaoPropostaRecusa,
    TokenResponse,
    UsuarioAcessoUpdate,
    UsuarioCreate,
    VeiculoCreate,
    VeiculoUpdate,
)
from security import criar_token, decodificar_token, hash_senha, verificar_senha

app = FastAPI(title="Operacoes SolarSync", version="0.1.0")
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.middleware("http")
async def revalidar_arquivos_estaticos(request, call_next):
    """Sem Cache-Control o navegador "chuta" por quanto tempo pode reusar
    um arquivo e continua mostrando shell.js/css antigos depois de um
    deploy (ex.: item novo de menu sumindo ate dar F5). no-cache obriga a
    conferir com o servidor (ETag) - se nao mudou, volta um 304 rapido."""
    resposta = await call_next(request)
    if "last-modified" in resposta.headers and "cache-control" not in resposta.headers:
        resposta.headers["Cache-Control"] = "no-cache"
    return resposta


# Cabecalhos de seguranca enviados em toda resposta.
#
# O principal e o Content-Security-Policy: o navegador so executa script que
# venha deste proprio site (script-src 'self'). As telas montam HTML com
# innerHTML a partir de texto digitado por usuarios (nome de anexo, observacao,
# titulo...) e a sessao fica no localStorage; sem o CSP, um texto como
# <img src=x onerror=...> gravado por um usuario rodaria no navegador de quem
# abrisse a tela e levaria o token embora. Com o CSP esse codigo nao executa.
#
# Consequencia para quem mexe no frontend: nada de <script> com codigo dentro
# do HTML nem onclick="..." em tag (use arquivo .js e addEventListener, como ja
# e o padrao), e origem externa nova (CDN, mapa, fonte) precisa entrar na lista.
# Hoje as unicas origens de fora sao o Google Fonts (style.css) e os quadros do
# OpenStreetMap (Mapa de Clientes).
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' data: https://fonts.gstatic.com",
    "img-src 'self' data: blob: https://tile.openstreetmap.org",
    "media-src 'self' blob:",
    "connect-src 'self'",
    "worker-src 'self'",
    "manifest-src 'self'",
    "frame-src 'self' blob:",
    "object-src 'self' blob:",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
CABECALHOS_SEGURANCA = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Strict-Transport-Security": "max-age=31536000",
}
# o Swagger (/docs) carrega script de CDN e usa script inline - fica sem CSP
ROTAS_SEM_CSP = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def cabecalhos_de_seguranca(request, call_next):
    resposta = await call_next(request)
    sem_csp = request.url.path.startswith(ROTAS_SEM_CSP)
    for nome, valor in CABECALHOS_SEGURANCA.items():
        if sem_csp and nome == "Content-Security-Policy":
            continue
        resposta.headers.setdefault(nome, valor)
    return resposta


@app.get("/service-worker.js", include_in_schema=False)
def service_worker():
    """
    Serve o service worker a partir da raiz (nao de /static/) pra que o
    escopo dele cubra o site inteiro, nao so a pasta static - sem isso o
    navegador nao considera o sistema "instalavel" como app.
    """
    return FileResponse(
        "static/service-worker.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/"},
    )

seguranca = HTTPBearer()


def job_verificar_asos():
    """Roda em background, uma vez por dia - usa sua propria sessao de banco."""
    db = SessionLocal()
    try:
        resultado = verificar_e_enviar_alertas(db)
        print("[alerta-aso]", resultado)
    except Exception as erro:
        print("[alerta-aso] erro ao verificar/enviar:", erro)
    finally:
        db.close()


def job_verificar_custos():
    """Roda em background, uma vez por dia no fim do expediente."""
    db = SessionLocal()
    try:
        resultado = verificar_e_enviar_custos(db)
        print("[custos-diarios]", resultado)
    except Exception as erro:
        print("[custos-diarios] erro ao verificar/enviar:", erro)
    finally:
        db.close()


def job_verificar_experiencias():
    """Roda em background, uma vez por dia - checa checkpoints de 30/90 dias."""
    db = SessionLocal()
    try:
        resultado = verificar_e_enviar_experiencias(db)
        print("[experiencia]", resultado)
    except Exception as erro:
        print("[experiencia] erro ao verificar/enviar:", erro)
    finally:
        db.close()


def job_verificar_crm():
    """Roda em background toda segunda - resumo semanal de clientes em risco e contratos."""
    db = SessionLocal()
    try:
        resultado = verificar_e_enviar_crm(db)
        print("[crm]", resultado)
    except Exception as erro:
        print("[crm] erro ao verificar/enviar:", erro)
    finally:
        db.close()


def job_transcrever_audios():
    """Roda a cada 30s - transcreve (na propria VPS) os audios de visita comercial que chegaram."""
    try:
        transcrever_audios_pendentes()
    except Exception as erro:
        print("[audios] erro ao transcrever:", erro)


def job_apagar_audios_expirados():
    """Roda de hora em hora - apaga os audios com mais de 48 horas, mantendo a transcricao."""
    try:
        print("[audios] audios expirados apagados:", apagar_audios_expirados())
    except Exception as erro:
        print("[audios] erro ao apagar audios expirados:", erro)


# Janela em que uma exclusao de aviso ainda pode ser desfeita
PRAZO_DESFAZER_EXCLUSAO_AVISO = timedelta(hours=1)


def job_limpar_avisos_excluidos():
    """Apaga de fato os avisos que o autor excluiu ha mais de 1 hora (prazo de desfazer vencido)."""
    db = SessionLocal()
    try:
        limite = datetime.now(timezone.utc) - PRAZO_DESFAZER_EXCLUSAO_AVISO
        ids_vencidos = select(Aviso.id).where(Aviso.excluido_em.is_not(None), Aviso.excluido_em <= limite)
        db.query(AvisoExclusao).filter(AvisoExclusao.aviso_id.in_(ids_vencidos)).delete(synchronize_session=False)
        db.query(AvisoOk).filter(AvisoOk.aviso_id.in_(ids_vencidos)).delete(synchronize_session=False)
        total = (
            db.query(Aviso)
            .filter(Aviso.excluido_em.is_not(None), Aviso.excluido_em <= limite)
            .delete(synchronize_session=False)
        )
        db.commit()
        if total:
            print("[avisos] excluidos definitivamente:", total)
    except Exception as erro:
        db.rollback()
        print("[avisos] erro ao limpar avisos excluidos:", erro)
    finally:
        db.close()


agendador = BackgroundScheduler()
# Os quatro jobs abaixo so existem para mandar e-mail: com o envio desligado
# (padrao - ver ENVIO_EMAIL_ATIVO em email_alertas.py) nem sao agendados.
if envio_email_ativo():
    agendador.add_job(job_verificar_asos, "cron", hour=8, minute=0)
    agendador.add_job(job_verificar_custos, "cron", hour=19, minute=0)
    agendador.add_job(job_verificar_experiencias, "cron", hour=8, minute=10)
    agendador.add_job(job_verificar_crm, "cron", day_of_week="mon", hour=8, minute=20)
else:
    print("[email] envio de e-mails desligado - alertas de ASO, reembolso, experiencia e CRM nao agendados")
agendador.add_job(job_limpar_avisos_excluidos, "interval", minutes=10)
agendador.add_job(job_transcrever_audios, "interval", seconds=30, max_instances=1, coalesce=True)
agendador.add_job(job_apagar_audios_expirados, "cron", minute=30)
agendador.start()

PASTA_UPLOADS = Path("uploads/colaboradores")
PASTA_UPLOADS.mkdir(parents=True, exist_ok=True)

PASTA_UPLOADS_CUSTOS = Path("uploads/custos_diarios")
PASTA_UPLOADS_CUSTOS.mkdir(parents=True, exist_ok=True)

EXTENSOES_PERMITIDAS = {".jpg", ".jpeg", ".png", ".pdf"}
TAMANHO_MAXIMO_ARQUIVO = 10 * 1024 * 1024  # 10 MB
SENHA_TAMANHO_MINIMO = 8


def _ler_arquivo_limitado(arquivo: UploadFile, limite: int, mensagem_erro: str) -> bytes:
    """Le no maximo limite+1 bytes do upload, sem carregar um arquivo gigante inteiro na memoria."""
    conteudo = arquivo.file.read(limite + 1)
    if len(conteudo) > limite:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=mensagem_erro)
    return conteudo


def _salvar_arquivo_upload(arquivo: UploadFile, subpasta: int, pasta_base: Path = PASTA_UPLOADS_CUSTOS) -> tuple[str, str]:
    """Valida e salva um arquivo enviado em pasta_base/subpasta, devolvendo (path_salvo, nome_original)."""
    extensao = Path(arquivo.filename).suffix.lower()
    if extensao not in EXTENSOES_PERMITIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo deve ser JPEG, PNG ou PDF")
    conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_ARQUIVO, "Arquivo maior que 10MB")

    pasta_usuario = pasta_base / str(subpasta)
    pasta_usuario.mkdir(parents=True, exist_ok=True)
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    caminho_completo = pasta_usuario / nome_arquivo
    caminho_completo.write_bytes(conteudo)
    return str(caminho_completo), arquivo.filename

TIPOS_CUSTO_DIARIO = [
    {"chave": "combustivel", "label": "Combustível"},
    {"chave": "estacionamento", "label": "Estacionamento"},
    {"chave": "pedagio", "label": "Pedágio"},
    {"chave": "alimentacao", "label": "Alimentação"},
    {"chave": "diaria", "label": "Diária"},
    {"chave": "outros", "label": "Outros"},
]
CHAVES_TIPO_CUSTO_VALIDAS = {t["chave"] for t in TIPOS_CUSTO_DIARIO}
# tamanho da coluna chave_pix (cabe o "PIX copia e cola" do QR Code)
TAMANHO_MAX_CHAVE_PIX = 500


def _validar_tamanho_chave_pix(chave_pix: str | None):
    if chave_pix and len(chave_pix.strip()) > TAMANHO_MAX_CHAVE_PIX:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A chave PIX pode ter no máximo {TAMANHO_MAX_CHAVE_PIX} caracteres.",
        )

STATUS_DIARIA = [
    {"chave": "falta", "label": "Falta"},
    {"chave": "posto_vago", "label": "Posto vago"},
    {"chave": "treinamento", "label": "Treinamento"},
    {"chave": "reposicao", "label": "Reposição"},
    {"chave": "ferias", "label": "Férias"},
    {"chave": "demissao", "label": "Demissão"},
    {"chave": "pos_obra", "label": "Pós-obra"},
    {"chave": "atestado", "label": "Atestado"},
    {"chave": "outros", "label": "Outros"},
]
CHAVES_STATUS_DIARIA_VALIDAS = {s["chave"] for s in STATUS_DIARIA}

TIPOS_EVENTO_COLABORADOR = [
    {"chave": "anotacao", "label": "Anotação"},
    {"chave": "documento", "label": "Documento"},
    {"chave": "atestado", "label": "Atestado médico"},
    {"chave": "aso", "label": "ASO (exame ocupacional)"},
    {"chave": "falta", "label": "Falta"},
    {"chave": "horas_falta", "label": "Horas falta"},
    {"chave": "horas_extras", "label": "Horas extras"},
    {"chave": "desconto", "label": "Desconto"},
    {"chave": "cobertura", "label": "Cobriu falta"},
    {"chave": "ferias", "label": "Férias"},
    {"chave": "advertencia", "label": "Advertência"},
    {"chave": "outros", "label": "Outros"},
]
CHAVES_TIPO_EVENTO_VALIDAS = {t["chave"] for t in TIPOS_EVENTO_COLABORADOR}

# Categorias do lancamento "desconto" (descontado do colaborador na folha)
TIPOS_DESCONTO = [
    {"chave": "adiantamento_salarial", "label": "Adiantamento salarial"},
    {"chave": "segunda_via_va", "label": "Segunda via VA"},
    {"chave": "segunda_via_vt", "label": "Segunda via VT"},
    {"chave": "metlife", "label": "Metlife", "manual": False},  # gerado todo mes a partir do cadastro METLIFE
    {"chave": "multa_transito", "label": "Multa de trânsito"},
    {"chave": "outros", "label": "Outros"},
]
CHAVES_TIPO_DESCONTO_VALIDAS = {t["chave"] for t in TIPOS_DESCONTO}
LABELS_TIPO_DESCONTO = {t["chave"]: t["label"] for t in TIPOS_DESCONTO}
CHAVES_DESCONTO_AUTOMATICO = {t["chave"] for t in TIPOS_DESCONTO if t.get("manual") is False}


def _validar_desconto(categoria: str | None, valor: float | None, descricao: str | None) -> tuple[str, float]:
    """Desconto: categoria valida, valor maior que zero e, em "outros", o motivo."""
    if categoria not in CHAVES_TIPO_DESCONTO_VALIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selecione o tipo de desconto")
    if categoria in CHAVES_DESCONTO_AUTOMATICO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O Metlife é descontado automaticamente todo mês pelo cadastro METLIFE do colaborador - não precisa lançar aqui",
        )
    if valor is None or valor <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o valor do desconto")
    if categoria == "outros" and not (descricao or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o motivo do desconto")
    return categoria, round(valor, 2)


def _validar_horas_falta(horas: float | None) -> float:
    """Horas de uma falta parcial: obrigatorio, maior que zero e no maximo um dia."""
    if horas is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe quantas horas o colaborador faltou")
    if horas <= 0 or horas > 24:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="As horas de falta precisam ser entre 0 e 24")
    return round(horas, 2)


def _validar_horas_extras(horas: float | None) -> float:
    """Horas extras de um dia: obrigatorio, maior que zero e no maximo um dia."""
    if horas is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a quantidade de horas extras")
    if horas <= 0 or horas > 24:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="As horas extras precisam ser entre 0 e 24")
    return round(horas, 2)


# tipos de lancamento que guardam horas (e sao de um dia so)
TIPOS_EVENTO_COM_HORAS = ("horas_falta", "horas_extras")


def _validar_horas_do_tipo(tipo: str, horas: float | None) -> float:
    return _validar_horas_extras(horas) if tipo == "horas_extras" else _validar_horas_falta(horas)

TIPOS_CHAMADO = [
    {"chave": "manutencao", "label": "Manutenção corretiva"},
    {"chave": "material_limpeza", "label": "Material de limpeza"},
    {"chave": "uniforme", "label": "Uniforme / EPI"},
    {"chave": "documento", "label": "Entrega de documento"},
    {"chave": "folha_ponto", "label": "Folha de ponto"},
    {"chave": "reclamacao", "label": "Reclamação do cliente"},
    {"chave": "seguranca", "label": "Acidente / segurança"},
    {"chave": "comercial", "label": "Solicitação comercial"},
    {"chave": "outros", "label": "Outros"},
]
CHAVES_TIPO_VALIDAS = {t["chave"] for t in TIPOS_CHAMADO}

STATUS_CHAMADO = [
    {"chave": "novo", "label": "Novo"},
    {"chave": "em_andamento", "label": "Em aberto"},
    {"chave": "finalizado", "label": "Finalizado"},
]
CHAVES_STATUS_VALIDAS = {s["chave"] for s in STATUS_CHAMADO}

PRIORIDADES_CHAMADO = [
    {"chave": "normal", "label": "Normal"},
    {"chave": "urgente", "label": "Urgente"},
    {"chave": "urgentissimo", "label": "Urgentíssimo"},
]
CHAVES_PRIORIDADE_VALIDAS = {p["chave"] for p in PRIORIDADES_CHAMADO}


def usuario_atual(
    credenciais: HTTPAuthorizationCredentials = Depends(seguranca),
    db: Session = Depends(get_db),
) -> Usuario:
    try:
        payload = decodificar_token(credenciais.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sessao expirada, faca login novamente")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token invalido")

    usuario = db.get(Usuario, int(payload["sub"]))
    if usuario is None or not usuario.ativo:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario nao encontrado ou inativo")
    # senha trocada depois que este token foi emitido: a sessao cai (vale pra
    # tokens antigos sem iat tambem)
    alterada_em = usuario.senha_alterada_em
    if alterada_em is not None and int(alterada_em.replace(tzinfo=alterada_em.tzinfo or timezone.utc).timestamp()) > payload.get("iat", 0):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="A senha foi alterada. Entre novamente.")
    return usuario


def exigir_papel(*papeis_permitidos: str):
    """Dependencia que restringe uma rota a determinados papeis (ex: so escritorio)."""
    def verificador(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
        if usuario.papel not in papeis_permitidos:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Voce nao tem permissao para acessar este recurso",
            )
        return usuario
    return verificador


# ---------------------------------------------------------------------------
# Permissoes configuraveis por usuario (alem do papel padrao)
# ---------------------------------------------------------------------------

MODULOS_PERMISSAO = [
    {"chave": "veiculos", "label": "Veículos", "padrao_escritorio_apenas": True},
    {"chave": "asos", "label": "ASOs", "padrao_escritorio_apenas": True},
    {"chave": "usuarios", "label": "Usuários (gerenciar contas)", "padrao_escritorio_apenas": True},
    {"chave": "criar_cliente", "label": "Criar/editar clientes", "padrao_escritorio_apenas": True},
    {"chave": "criar_colaborador", "label": "Criar/editar colaboradores", "padrao_escritorio_apenas": True},
    {"chave": "relatorios", "label": "Relatórios gerenciais", "padrao_escritorio_apenas": True},
    {"chave": "estoque", "label": "Controle de Estoque", "padrao_escritorio_apenas": True},
    {"chave": "mapa_servico", "label": "Histórico do Mapa de Serviço", "padrao_escritorio_apenas": True},
    {"chave": "excluir_registros", "label": "Excluir custos, chamados e lançamentos", "padrao_escritorio_apenas": True},
    {"chave": "crm", "label": "CRM (carteira, contratos e satisfação)", "padrao_escritorio_apenas": True},
    {"chave": "retorno_documentos", "label": "Retorno de documentos (marcar entregas)", "padrao_escritorio_apenas": True},
    {"chave": "propostas", "label": "Proposta Comercial (Gerência)", "padrao_escritorio_apenas": True, "padrao_super_admin_apenas": True},
]
CHAVES_MODULOS_VALIDAS = {m["chave"] for m in MODULOS_PERMISSAO}


def tem_permissao(db: Session, usuario: Usuario, modulo: str) -> bool:
    """
    Um override explicito (criado por um super_admin) sempre vale por
    cima da regra padrao do modulo. Sem override, usa a regra padrao:
    modulos marcados como 'padrao_escritorio_apenas' exigem papel
    escritorio; os demais ficam liberados pra qualquer usuario logado.
    """
    override = (
        db.query(UsuarioPermissao)
        .filter_by(usuario_id=usuario.id, modulo=modulo)
        .first()
    )
    if override is not None:
        return override.habilitado

    info_modulo = next((m for m in MODULOS_PERMISSAO if m["chave"] == modulo), None)
    if info_modulo is not None and info_modulo.get("padrao_super_admin_apenas"):
        return bool(usuario.super_admin)
    if info_modulo is not None and info_modulo["padrao_escritorio_apenas"]:
        return usuario.papel == "escritorio"
    return True


def exigir_modulo(modulo: str):
    """Dependencia que checa a permissao efetiva (override ou padrao) para um modulo."""
    def verificador(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)) -> Usuario:
        if not tem_permissao(db, usuario, modulo):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Voce nao tem permissao para acessar esta area",
            )
        return usuario
    return verificador


def exigir_super_admin(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
    if not usuario.super_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas administradores podem acessar isso",
        )
    return usuario


# menu Gerencia: fixo por e-mail de login (nao e configuravel em Permissoes) -
# so a Caroline (conta gerencia@cordsul...) e o Sidnei
EMAILS_GERENCIA = ["gerencia@cordsul", "sidneimsf@gmail.com"]


def eh_gerencia(usuario: Usuario) -> bool:
    email = (usuario.email or "").lower()
    return any(email.startswith(prefixo) for prefixo in EMAILS_GERENCIA)


def exigir_gerencia(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
    if not eh_gerencia(usuario):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas a gerência pode acessar esta área",
        )
    return usuario


# ---------------------------------------------------------------------------
# Carteira do supervisor: supervisor so enxerga os proprios clientes e os
# colaboradores que trabalham neles; escritorio enxerga tudo
# ---------------------------------------------------------------------------

def _ve_so_carteira(usuario: Usuario) -> bool:
    return usuario.papel == "supervisor"


def _filtrar_clientes_da_carteira(query, usuario: Usuario):
    if _ve_so_carteira(usuario):
        query = query.filter(Cliente.supervisor_id == usuario.id)
    return query


def _filtrar_colaboradores_da_carteira(query, usuario: Usuario):
    """
    Colaborador entra na carteira do supervisor se ele e o supervisor
    direto do colaborador, se o colaborador esta vinculado a um cliente
    da carteira, ou se tem horario ativo no Mapa de Servico em um desses
    clientes. O POSTO VAGO e compartilhado e sempre aparece.
    """
    if not _ve_so_carteira(usuario):
        return query
    clientes_da_carteira = select(Cliente.id).where(Cliente.supervisor_id == usuario.id)
    com_horario_na_carteira = select(HorarioServico.colaborador_id).where(
        _vinculo_nao_encerrado(), HorarioServico.cliente_id.in_(clientes_da_carteira)
    )
    return query.filter(
        (Colaborador.supervisor_id == usuario.id)
        | Colaborador.cliente_id.in_(clientes_da_carteira)
        | Colaborador.id.in_(com_horario_na_carteira)
        | Colaborador.eh_posto_vago.is_(True)
    )


def _cliente_da_carteira_ou_404(db: Session, usuario: Usuario, cliente_id: int) -> Cliente:
    query = db.query(Cliente).filter(Cliente.id == cliente_id)
    cliente = _filtrar_clientes_da_carteira(query, usuario).first()
    if cliente is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente nao encontrado")
    return cliente


def _colaborador_da_carteira_ou_404(db: Session, usuario: Usuario, colaborador_id: int) -> Colaborador:
    query = db.query(Colaborador).filter(Colaborador.id == colaborador_id)
    colaborador = _filtrar_colaboradores_da_carteira(query, usuario).first()
    if colaborador is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Colaborador nao encontrado")
    return colaborador


def serializar_chamado(c: Chamado) -> dict:
    return {
        "id": c.id,
        "cliente_id": c.cliente_id,
        "cliente_nome": c.cliente.nome,
        "empresa_id": c.cliente.empresa_id,
        "colaborador_id": c.colaborador_id,
        "colaborador_nome": c.colaborador.nome if c.colaborador else None,
        "tipo": c.tipo,
        "prioridade": c.prioridade,
        "descricao": c.descricao,
        "acao_corretiva": c.acao_corretiva,
        "acao_corretiva_tem_arquivo": c.acao_corretiva_arquivo_path is not None,
        "acao_corretiva_arquivo_nome": c.acao_corretiva_arquivo_nome_original,
        "status": c.status,
        "aberto_por": c.aberto_por.nome,
        "aberto_por_id": c.aberto_por_id,
        "aberto_por_id": c.aberto_por_id,
        "responsavel_id": c.responsavel_id,
        "responsavel_nome": c.responsavel.nome if c.responsavel else None,
        "criado_em": c.criado_em.isoformat(),
        "finalizado_em": c.finalizado_em.isoformat() if c.finalizado_em else None,
        "finalizado_por": c.finalizado_por.nome if c.finalizado_por else None,
        "confirmacao_vista": c.confirmacao_vista,
        "fechamento": (
            {
                "pendencia": c.fechamento_pendencia,
                "pendencia_detalhe": c.fechamento_pendencia_detalhe,
                "documento_enviado": c.fechamento_documento_enviado,
                "documento_detalhe": c.fechamento_documento_detalhe,
                "observacoes": c.fechamento_observacoes,
            }
            if c.status == "finalizado"
            else None
        ),
    }


# ---------------------------------------------------------------------------
# Basico / paginas publicas
# ---------------------------------------------------------------------------

@app.get("/")
def root():
    return {"app": "operacoes.solarsync", "status": "em desenvolvimento"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/stats")
def estatisticas_publicas(db: Session = Depends(get_db)):
    """Contagens gerais, sem dados sensiveis - usado no painel de status da tela de login."""
    return {
        "empresas": db.query(Empresa).count(),
        "clientes": db.query(Cliente).count(),
    }


@app.get("/redefinir-senha", include_in_schema=False)
def pagina_redefinir_senha():
    return FileResponse("static/redefinir-senha.html")


@app.get("/login", include_in_schema=False)
def pagina_login():
    return FileResponse("static/login.html")


@app.get("/painel", include_in_schema=False)
def pagina_painel_legado():
    return RedirectResponse(url="/dashboard")


@app.get("/dashboard", include_in_schema=False)
def pagina_dashboard():
    return FileResponse("static/dashboard.html")


@app.get("/clientes", include_in_schema=False)
def pagina_clientes():
    return FileResponse("static/clientes.html")


@app.get("/mapa-clientes", include_in_schema=False)
def pagina_mapa_clientes():
    return FileResponse("static/mapa-clientes.html")


@app.get("/colaboradores", include_in_schema=False)
def pagina_colaboradores():
    return FileResponse("static/colaboradores.html")


@app.get("/usuarios", include_in_schema=False)
def pagina_usuarios():
    return FileResponse("static/usuarios.html")


@app.get("/asos", include_in_schema=False)
def pagina_asos():
    return FileResponse("static/asos.html")


@app.get("/veiculos", include_in_schema=False)
def pagina_veiculos():
    return FileResponse("static/veiculos.html")


@app.get("/veiculo-detalhe", include_in_schema=False)
def pagina_veiculo_detalhe():
    return FileResponse("static/veiculo-detalhe.html")


@app.get("/permissoes", include_in_schema=False)
def pagina_permissoes():
    return FileResponse("static/permissoes.html")


@app.get("/custos-diarios", include_in_schema=False)
def pagina_custos_diarios():
    return FileResponse("static/custos-diarios.html")


@app.get("/relatorios", include_in_schema=False)
def pagina_relatorios():
    return FileResponse("static/relatorios.html")


@app.get("/estoque", include_in_schema=False)
def pagina_estoque():
    return FileResponse("static/estoque.html")


@app.get("/mapa-servico", include_in_schema=False)
def pagina_mapa_servico():
    return FileResponse("static/mapa-servico.html")


@app.get("/ocorrencias", include_in_schema=False)
def pagina_ocorrencias():
    return FileResponse("static/ocorrencias.html")


@app.get("/avisos", include_in_schema=False)
def pagina_avisos():
    return FileResponse("static/avisos.html")


@app.get("/agendar", include_in_schema=False)
def pagina_agendar():
    return FileResponse("static/agendar.html")


@app.get("/vagas", include_in_schema=False)
def pagina_vagas():
    return FileResponse("static/vagas.html")


@app.get("/supervisao", include_in_schema=False)
def pagina_supervisao():
    return FileResponse("static/supervisao.html")


@app.get("/visita-comercial", include_in_schema=False)
def pagina_visita_comercial():
    return FileResponse("static/visita-comercial.html")


@app.get("/cliente-detalhe", include_in_schema=False)
def pagina_cliente_detalhe():
    return FileResponse("static/cliente-detalhe.html")


@app.get("/colaborador-detalhe", include_in_schema=False)
def pagina_colaborador_detalhe():
    return FileResponse("static/colaborador-detalhe.html")


@app.get("/crm", include_in_schema=False)
def pagina_crm():
    return FileResponse("static/crm.html")


@app.get("/crm-cliente", include_in_schema=False)
def pagina_crm_cliente():
    return FileResponse("static/crm-cliente.html")


@app.get("/gerencia", include_in_schema=False)
def pagina_gerencia():
    return FileResponse("static/gerencia.html")


@app.get("/proposta-comercial", include_in_schema=False)
def pagina_proposta_comercial():
    return FileResponse("static/proposta-comercial.html")


@app.get("/solicitacoes-proposta", include_in_schema=False)
def pagina_solicitacoes_proposta():
    return FileResponse("static/solicitacoes-proposta.html")


@app.get("/solicitacao-proposta", include_in_schema=False)
def pagina_solicitacao_proposta():
    return FileResponse("static/solicitacao-proposta.html")


@app.get("/simulador-agente", include_in_schema=False)
def pagina_simulador_agente():
    return FileResponse("static/simulador-agente.html")


@app.get("/retorno-documentos", include_in_schema=False)
def pagina_retorno_documentos():
    return FileResponse("static/retorno-documentos.html")


@app.get("/ponto", include_in_schema=False)
@app.get("/documentos", include_in_schema=False)
@app.get("/uniformes", include_in_schema=False)
def paginas_legado_redirecionam_para_ocorrencias():
    """Esses modulos viraram tipos de chamado - a tela de Ocorrencias e' onde eles agora vivem."""
    return RedirectResponse(url="/ocorrencias")


# ---------------------------------------------------------------------------
# Autenticacao
# ---------------------------------------------------------------------------

@app.post("/auth/login", response_model=TokenResponse)
def login(dados: LoginRequest, db: Session = Depends(get_db)):
    usuario = db.query(Usuario).filter_by(email=dados.email.lower().strip()).first()
    if usuario is None or not usuario.ativo or not verificar_senha(dados.senha, usuario.senha_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email ou senha invalidos")

    token = criar_token(usuario.id, usuario.papel)
    return TokenResponse(
        access_token=token, id=usuario.id, nome=usuario.nome, papel=usuario.papel, super_admin=usuario.super_admin
    )


@app.get("/auth/me")
def quem_sou_eu(usuario: Usuario = Depends(usuario_atual)):
    return {"id": usuario.id, "nome": usuario.nome, "email": usuario.email, "papel": usuario.papel}


# ---------------------------------------------------------------------------
# Senha: troca pelo proprio usuario e redefinicao por link gerado pelo
# administrador (os e-mails de login nem sempre existem, entao o link nao
# e enviado por e-mail - o administrador copia e manda, ex: pelo WhatsApp)
# ---------------------------------------------------------------------------

REDEFINICAO_SENHA_VALIDADE = timedelta(hours=24)


def _validar_nova_senha(nova_senha: str, confirmar_senha: str | None) -> None:
    if len(nova_senha) < SENHA_TAMANHO_MINIMO:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A nova senha deve ter pelo menos {SENHA_TAMANHO_MINIMO} caracteres.",
        )
    if len(nova_senha) > 128:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A nova senha pode ter no máximo 128 caracteres.")
    if confirmar_senha is None or nova_senha != confirmar_senha:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A confirmação não confere com a nova senha.")


def _gravar_nova_senha(db: Session, usuario: Usuario, nova_senha: str) -> None:
    """Troca a senha, derruba as sessoes abertas e invalida links de redefinicao pendentes."""
    agora = datetime.now(timezone.utc)
    usuario.senha_hash = hash_senha(nova_senha)
    usuario.senha_alterada_em = agora
    db.query(RedefinicaoSenha).filter(
        RedefinicaoSenha.usuario_id == usuario.id,
        RedefinicaoSenha.usado_em.is_(None),
        RedefinicaoSenha.invalidado_em.is_(None),
    ).update({RedefinicaoSenha.invalidado_em: agora}, synchronize_session=False)


def _hash_token_redefinicao(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _redefinicao_valida_ou_400(db: Session, token: str) -> RedefinicaoSenha:
    """Mesma mensagem pra token inexistente, usado, invalidado ou vencido: nao entrega pistas."""
    invalido = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Este link de redefinição é inválido ou já expirou. Peça um novo link ao administrador.",
    )
    if not token or len(token) > 200:
        raise invalido
    redefinicao = db.query(RedefinicaoSenha).filter_by(token_hash=_hash_token_redefinicao(token)).first()
    if (
        redefinicao is None
        or redefinicao.usado_em is not None
        or redefinicao.invalidado_em is not None
        or redefinicao.expira_em.replace(tzinfo=redefinicao.expira_em.tzinfo or timezone.utc) <= datetime.now(timezone.utc)
        or not redefinicao.usuario.ativo
    ):
        raise invalido
    return redefinicao


@app.post("/auth/alterar-senha", response_model=TokenResponse)
def alterar_minha_senha(
    dados: AlterarSenhaRequest,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Troca a propria senha: exige a senha atual e a nova duas vezes. Devolve um
    token novo pra esta sessao continuar; as outras sessoes abertas caem."""
    if not verificar_senha(dados.senha_atual, usuario.senha_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A senha atual está incorreta.")
    _validar_nova_senha(dados.nova_senha, dados.confirmar_senha)
    if verificar_senha(dados.nova_senha, usuario.senha_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A nova senha precisa ser diferente da atual.")
    _gravar_nova_senha(db, usuario, dados.nova_senha)
    db.commit()
    return TokenResponse(
        access_token=criar_token(usuario.id, usuario.papel),
        id=usuario.id, nome=usuario.nome, papel=usuario.papel, super_admin=usuario.super_admin,
    )


@app.post("/auth/redefinicao/verificar")
def verificar_link_redefinicao(dados: VerificarRedefinicaoRequest, db: Session = Depends(get_db)):
    """Usado pela tela do link antes de mostrar o formulario. O token vem no corpo
    (e nao na URL) pra nao ficar registrado em log de servidor."""
    redefinicao = _redefinicao_valida_ou_400(db, dados.token)
    return {"nome": redefinicao.usuario.nome, "expira_em": redefinicao.expira_em.isoformat()}


@app.post("/auth/redefinir-senha")
def redefinir_senha_por_link(dados: RedefinirSenhaRequest, db: Session = Depends(get_db)):
    redefinicao = _redefinicao_valida_ou_400(db, dados.token)
    _validar_nova_senha(dados.nova_senha, dados.confirmar_senha)
    _gravar_nova_senha(db, redefinicao.usuario, dados.nova_senha)
    redefinicao.usado_em = datetime.now(timezone.utc)
    db.commit()
    return {"email": redefinicao.usuario.email}


# ---------------------------------------------------------------------------
# API - dados
# ---------------------------------------------------------------------------

@app.get("/dashboard/resumo")
def resumo_dashboard(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Indicadores gerais para a tela inicial, calculados a partir de dados reais."""
    total_empresas = db.query(Empresa).count()
    total_clientes = db.query(Cliente).filter_by(ativo=True).count()
    total_colaboradores = db.query(Colaborador).filter(Colaborador.status != "desligado", Colaborador.eh_posto_vago.is_(False)).count()
    total_usuarios = db.query(Usuario).filter_by(ativo=True).count()
    total_chamados_abertos = db.query(Chamado).filter(Chamado.status != "finalizado").count()

    empresas = db.query(Empresa).order_by(Empresa.nome).all()
    clientes_por_empresa = [
        {"empresa": e.nome, "total": db.query(Cliente).filter_by(empresa_id=e.id, ativo=True).count()}
        for e in empresas
    ]

    resposta = {
        "total_empresas": total_empresas,
        "total_clientes": total_clientes,
        "total_colaboradores": total_colaboradores,
        "total_usuarios": total_usuarios,
        "total_chamados_abertos": total_chamados_abertos,
        "clientes_por_empresa": clientes_por_empresa,
    }

    if usuario.papel == "supervisor":
        meus_chamados = (
            db.query(Chamado)
            .filter(Chamado.responsavel_id == usuario.id, Chamado.status != "finalizado")
            .order_by(Chamado.criado_em.desc())
            .all()
        )
        resposta["meus_chamados"] = [serializar_chamado(c) for c in meus_chamados]

    chamados_para_confirmar = (
        db.query(Chamado)
        .filter(
            Chamado.aberto_por_id == usuario.id,
            Chamado.status == "finalizado",
            Chamado.confirmacao_vista.is_(False),
        )
        .order_by(Chamado.finalizado_em.desc())
        .all()
    )
    if chamados_para_confirmar:
        resposta["chamados_para_confirmar"] = [serializar_chamado(c) for c in chamados_para_confirmar]

    return resposta


@app.get("/empresas")
def listar_empresas(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    empresas = db.query(Empresa).order_by(Empresa.nome).all()
    return [{"id": e.id, "nome": e.nome} for e in empresas]


def _calcular_anos_completos(data_inicio: date, referencia: date) -> int:
    anos = referencia.year - data_inicio.year
    if (referencia.month, referencia.day) < (data_inicio.month, data_inicio.day):
        anos -= 1
    return anos


@app.get("/colaboradores-dados/lembretes")
def lembretes_colaboradores(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Aniversariantes de nascimento do mes atual que ainda vao fazer aniversario (ou fazem hoje)."""
    hoje = date.today()
    query = db.query(Colaborador).filter(Colaborador.status != "desligado", Colaborador.eh_posto_vago.is_(False))
    colaboradores = _filtrar_colaboradores_da_carteira(query, usuario).all()

    aniversarios_nascimento = []

    for c in colaboradores:
        if c.aniversario_dia and c.aniversario_mes == hoje.month and c.aniversario_dia >= hoje.day:
            aniversarios_nascimento.append(
                {
                    "colaborador_id": c.id,
                    "colaborador_nome": c.nome,
                    "empresa_nome": c.empresa.nome,
                    "dia": c.aniversario_dia,
                    "hoje": c.aniversario_dia == hoje.day,
                }
            )

    aniversarios_nascimento.sort(key=lambda x: x["dia"])

    return {
        "aniversarios_nascimento": aniversarios_nascimento,
    }


def serializar_cliente(c: Cliente) -> dict:
    return {
        "id": c.id,
        "nome": c.nome,
        "cnpj": c.cnpj,
        "municipio": c.municipio,
        "endereco": c.endereco,
        "bairro": c.bairro,
        "cidade": c.cidade,
        "uf": c.uf,
        "cep": c.cep,
        "responsavel_nome": c.responsavel_nome,
        "responsavel_telefone": c.responsavel_telefone,
        "senha_acesso": c.senha_acesso,
        "chave_acesso": c.chave_acesso,
        "observacoes": c.observacoes,
        "supervisor_id": c.supervisor_id,
        "supervisor_nome": c.supervisor.nome if c.supervisor else None,
        "empresa_id": c.empresa_id,
        "empresa_nome": c.empresa.nome,
        "ativo": c.ativo,
        "latitude": c.latitude,
        "longitude": c.longitude,
        "geo_precisao": c.geo_precisao,
    }


@app.get("/clientes-dados")
def listar_clientes(
    empresa_id: int | None = None,
    incluir_inativos: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    query = _filtrar_clientes_da_carteira(db.query(Cliente), usuario)
    if empresa_id is not None:
        query = query.filter(Cliente.empresa_id == empresa_id)
    if not incluir_inativos:
        query = query.filter(Cliente.ativo.is_(True))
    clientes = query.order_by(Cliente.nome).all()
    return [
        {
            "id": c.id,
            "nome": c.nome,
            "empresa_id": c.empresa_id,
            "cnpj": c.cnpj,
            "ativo": c.ativo,
            "endereco": c.endereco,
            "bairro": c.bairro,
            "cidade": c.cidade or c.municipio,
            "uf": c.uf,
            "supervisor_id": c.supervisor_id,
            "latitude": c.latitude,
            "longitude": c.longitude,
            "geo_precisao": c.geo_precisao,
        }
        for c in clientes
    ]


@app.post("/clientes-dados/importar-enderecos")
def importar_enderecos_clientes(
    arquivo: UploadFile = File(...),
    aplicar: bool = Form(False),
    linhas_aceitas: str | None = Form(None),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_cliente")),
):
    """
    Completa endereco/bairro/cidade/UF/CEP dos clientes a partir da
    planilha de dados cadastrais. Sem 'aplicar' so devolve a conferencia
    (quem casou com quem e o que muda); com 'aplicar', grava so as linhas
    em 'linhas_aceitas' (ids separados por virgula) e relocaliza esses
    clientes no mapa em segundo plano. A planilha nao e guardada.
    """
    if Path(arquivo.filename or "").suffix.lower() != ".xlsx":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Envie a planilha no formato Excel (.xlsx)")
    conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_ARQUIVO, "Arquivo maior que 10MB")
    try:
        linhas = ler_planilha(conteudo)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Não foi possível ler a planilha. Confira se é um arquivo Excel válido.")
    if not linhas:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nenhum cliente encontrado na planilha. Ela precisa ter uma coluna \"Cliente\" no cabeçalho.",
        )

    empresas = db.query(Empresa).all()
    clientes = db.query(Cliente).filter(Cliente.ativo.is_(True)).all()
    casadas, nao_encontradas = casar_com_clientes(linhas, empresas, clientes)

    if not aplicar:
        ids_casados = {c["cliente"].id for c in casadas}
        return {
            "total_linhas": len(linhas),
            "casadas": [
                {
                    "linha_id": c["linha_id"],
                    "planilha_nome": c["nome"],
                    "empresa": c["empresa"],
                    "cliente_id": c["cliente"].id,
                    "cliente_nome": c["cliente"].nome,
                    "metodo": c["metodo"],
                    "semelhanca": c["semelhanca"],
                    "mudancas": mudancas_da_linha(c),
                }
                for c in casadas
            ],
            "nao_encontradas": [
                {"linha_id": n["linha_id"], "planilha_nome": n["nome"], "empresa": n["empresa"], "motivo": n["motivo"]}
                for n in nao_encontradas
            ],
            "clientes_fora_da_planilha": sorted(c.nome for c in clientes if c.id not in ids_casados),
        }

    aceitas = {item.strip() for item in (linhas_aceitas or "").split(",") if item.strip()}
    atualizados = 0
    for c in casadas:
        if c["linha_id"] not in aceitas:
            continue
        cliente = c["cliente"]
        mudancas = mudancas_da_linha(c)
        for campo, (_, novo) in mudancas.items():
            setattr(cliente, campo, novo)
        # endereco mudou: o pino antigo perde a validade (menos o ajustado a mao)
        if mudancas.keys() - {"cnpj"} and cliente.geo_precisao != "manual":
            cliente.latitude = cliente.longitude = cliente.geo_precisao = None
        if mudancas:
            atualizados += 1
    db.commit()

    pendentes = (
        db.query(Cliente).filter(Cliente.ativo.is_(True), Cliente.latitude.is_(None)).count()
    )
    if pendentes:
        iniciar_localizacao_clientes()
    return {"atualizados": atualizados, "localizando": pendentes}


@app.get("/clientes-dados/localizacao-status")
def status_localizacao_clientes(usuario: Usuario = Depends(usuario_atual)):
    """Andamento da localizacao em segundo plano (depois de importar a planilha)."""
    return situacao_localizacao_clientes()


@app.post("/clientes-dados", status_code=status.HTTP_201_CREATED)
def criar_cliente(
    dados: ClienteCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_cliente")),
):
    empresa = db.get(Empresa, dados.empresa_id)
    if empresa is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa invalida")

    nome = dados.nome.strip()
    if not nome:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do cliente")

    if dados.supervisor_id is not None and db.get(Usuario, dados.supervisor_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Supervisor invalido")

    cliente = Cliente(
        empresa_id=dados.empresa_id,
        nome=nome,
        cnpj=dados.cnpj.strip() if dados.cnpj else None,
        municipio=dados.municipio.strip() if dados.municipio else None,
        endereco=dados.endereco.strip() if dados.endereco else None,
        bairro=dados.bairro.strip() if dados.bairro else None,
        cidade=dados.cidade.strip() if dados.cidade else None,
        uf=dados.uf.strip().upper()[:2] if dados.uf else None,
        cep=dados.cep.strip() if dados.cep else None,
        responsavel_nome=dados.responsavel_nome.strip() if dados.responsavel_nome else None,
        responsavel_telefone=dados.responsavel_telefone.strip() if dados.responsavel_telefone else None,
        senha_acesso=dados.senha_acesso.strip() if dados.senha_acesso else None,
        chave_acesso=dados.chave_acesso.strip() if dados.chave_acesso else None,
        observacoes=dados.observacoes.strip() if dados.observacoes else None,
        supervisor_id=dados.supervisor_id,
    )
    localizar_cliente(cliente)
    db.add(cliente)
    db.commit()
    db.refresh(cliente)
    return serializar_cliente(cliente)


@app.get("/clientes-dados/{cliente_id}")
def detalhe_cliente(
    cliente_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    cliente = _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    return serializar_cliente(cliente)


@app.patch("/clientes-dados/{cliente_id}")
def editar_cliente(
    cliente_id: int,
    dados: ClienteUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    cliente = _cliente_da_carteira_ou_404(db, usuario, cliente_id)

    campos = dados.model_dump(exclude_unset=True)
    endereco_antes = (cliente.endereco, cliente.bairro, cliente.cidade, cliente.municipio, cliente.uf, cliente.cep)

    if "empresa_id" in campos:
        if db.get(Empresa, campos["empresa_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa invalida")
        cliente.empresa_id = campos["empresa_id"]
    if "nome" in campos:
        nome = (campos["nome"] or "").strip()
        if not nome:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nome nao pode ficar vazio")
        cliente.nome = nome
    if "cnpj" in campos:
        cliente.cnpj = campos["cnpj"].strip() if campos["cnpj"] else None
    if "municipio" in campos:
        cliente.municipio = campos["municipio"].strip() if campos["municipio"] else None
    if "endereco" in campos:
        cliente.endereco = campos["endereco"].strip() if campos["endereco"] else None
    if "bairro" in campos:
        cliente.bairro = campos["bairro"].strip() if campos["bairro"] else None
    if "cidade" in campos:
        cliente.cidade = campos["cidade"].strip() if campos["cidade"] else None
    if "uf" in campos:
        cliente.uf = campos["uf"].strip().upper()[:2] if campos["uf"] else None
    if "cep" in campos:
        cliente.cep = campos["cep"].strip() if campos["cep"] else None
    if "responsavel_nome" in campos:
        cliente.responsavel_nome = campos["responsavel_nome"].strip() if campos["responsavel_nome"] else None
    if "responsavel_telefone" in campos:
        cliente.responsavel_telefone = campos["responsavel_telefone"].strip() if campos["responsavel_telefone"] else None
    if "senha_acesso" in campos:
        cliente.senha_acesso = campos["senha_acesso"].strip() if campos["senha_acesso"] else None
    if "chave_acesso" in campos:
        cliente.chave_acesso = campos["chave_acesso"].strip() if campos["chave_acesso"] else None
    if "observacoes" in campos:
        cliente.observacoes = campos["observacoes"].strip() if campos["observacoes"] else None
    if "supervisor_id" in campos:
        if campos["supervisor_id"] is not None and db.get(Usuario, campos["supervisor_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Supervisor invalido")
        cliente.supervisor_id = campos["supervisor_id"]
    if (cliente.endereco, cliente.bairro, cliente.cidade, cliente.municipio, cliente.uf, cliente.cep) != endereco_antes:
        localizar_cliente(cliente)
    if campos.get("latitude") is not None and campos.get("longitude") is not None:
        if not (-90 <= campos["latitude"] <= 90 and -180 <= campos["longitude"] <= 180):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Posição no mapa inválida")
        cliente.latitude = campos["latitude"]
        cliente.longitude = campos["longitude"]
        cliente.geo_precisao = "manual"
    if "ativo" in campos:
        cliente.ativo = campos["ativo"]
        if campos["ativo"] is False:
            horarios_ativos = (
                db.query(HorarioServico)
                .filter(HorarioServico.cliente_id == cliente.id, _vinculo_nao_encerrado())
                .all()
            )
            for h in horarios_ativos:
                # vinculo agendado para o futuro termina no proprio dia de inicio (nao chegou a valer)
                h.data_fim = max(date.today(), h.data_inicio)
                _registrar_evento_mapa_servico(db, h, "encerrado", usuario.id, motivo="Cliente removido")

    db.commit()
    db.refresh(cliente)
    return serializar_cliente(cliente)


def serializar_colaborador(c: Colaborador) -> dict:
    return {
        "id": c.id,
        "registro": c.registro,
        "cpf": c.cpf,
        "nome": c.nome,
        "cargo": c.cargo,
        "contato": c.contato,
        "data_admissao": c.data_admissao.isoformat() if c.data_admissao else None,
        "aniversario_dia": c.aniversario_dia,
        "aniversario_mes": c.aniversario_mes,
        "data_fim_experiencia_30": c.data_fim_experiencia_30.isoformat() if c.data_fim_experiencia_30 else None,
        "data_fim_experiencia_90": c.data_fim_experiencia_90.isoformat() if c.data_fim_experiencia_90 else None,
        "vt_numero_cartao": c.vt_numero_cartao,
        "vt_situacao": c.vt_situacao,
        "vt_saldo": c.vt_saldo,
        "seguro_vida_data_inclusao": c.seguro_vida_data_inclusao.isoformat() if c.seguro_vida_data_inclusao else None,
        "seguro_vida_data_exclusao": c.seguro_vida_data_exclusao.isoformat() if c.seguro_vida_data_exclusao else None,
        "empresa_id": c.empresa_id,
        "empresa_nome": c.empresa.nome,
        "supervisor_id": c.supervisor_id,
        "supervisor_nome": c.supervisor.nome if c.supervisor else None,
        "status": c.status,
        "data_desligamento": c.data_desligamento.isoformat() if c.data_desligamento else None,
    }


@app.get("/colaboradores-dados")
def listar_colaboradores(
    empresa_id: int | None = None,
    supervisor_id: int | None = None,
    status_filtro: str | None = None,
    cargo: str | None = None,
    busca: str | None = None,
    incluir_desligados: bool = False,
    incluir_posto_vago: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    query = _filtrar_colaboradores_da_carteira(db.query(Colaborador), usuario)
    if not incluir_posto_vago:
        query = query.filter(Colaborador.eh_posto_vago.is_(False))
    if empresa_id is not None:
        query = query.filter(Colaborador.empresa_id == empresa_id)
    if supervisor_id is not None:
        query = query.filter(Colaborador.supervisor_id == supervisor_id)
    if status_filtro:
        query = query.filter(Colaborador.status == status_filtro)
    elif not incluir_desligados:
        query = query.filter(Colaborador.status != "desligado")
    if cargo:
        query = query.filter(Colaborador.cargo == cargo)
    if busca:
        busca_digitos = "".join(ch for ch in busca if ch.isdigit())
        if len(busca_digitos) >= 3:
            query = query.filter(
                Colaborador.nome.ilike(f"%{busca}%") | Colaborador.cpf.like(f"%{busca_digitos}%")
            )
        else:
            query = query.filter(Colaborador.nome.ilike(f"%{busca}%"))
    colaboradores = query.order_by(Colaborador.nome).all()
    return [serializar_colaborador(c) for c in colaboradores]


def _normalizar_cpf(cpf: str | None) -> str | None:
    """Aceita CPF com ou sem mascara, valida os digitos verificadores e devolve so os 11 digitos (None se vazio)."""
    if not cpf or not cpf.strip():
        return None
    digitos = "".join(ch for ch in cpf if ch.isdigit())
    invalido = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST, detail="CPF inválido. Confira os números digitados."
    )
    if len(digitos) != 11 or digitos == digitos[0] * 11:
        raise invalido
    for tamanho in (9, 10):
        soma = sum(int(digitos[i]) * (tamanho + 1 - i) for i in range(tamanho))
        if (soma * 10) % 11 % 10 != int(digitos[tamanho]):
            raise invalido
    return digitos


def _validar_aniversario(dia: int | None, mes: int | None) -> None:
    if (dia is None) != (mes is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe dia e mes do aniversario juntos, ou deixe os dois em branco",
        )
    if dia is not None and not (1 <= dia <= 31):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dia de aniversario invalido")
    if mes is not None and not (1 <= mes <= 12):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mes de aniversario invalido")


@app.post("/colaboradores-dados", status_code=status.HTTP_201_CREATED)
def criar_colaborador(
    dados: ColaboradorCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_colaborador")),
):
    empresa = db.get(Empresa, dados.empresa_id)
    if empresa is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa invalida")

    nome = dados.nome.strip()
    if not nome:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do colaborador")

    if dados.status not in ("ativo", "afastado", "desligado"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status invalido")

    if dados.supervisor_id is not None and db.get(Usuario, dados.supervisor_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Supervisor invalido")

    _validar_aniversario(dados.aniversario_dia, dados.aniversario_mes)
    cpf = _normalizar_cpf(dados.cpf)

    admissao = date.fromisoformat(dados.data_admissao) if dados.data_admissao else None

    fim_experiencia_30 = admissao + timedelta(days=29) if admissao else None
    fim_experiencia_90 = admissao + timedelta(days=89) if admissao else None

    colaborador = Colaborador(
        empresa_id=dados.empresa_id,
        registro=dados.registro.strip() if dados.registro else None,
        cpf=cpf,
        nome=nome,
        cargo=dados.cargo.strip() if dados.cargo else None,
        contato=dados.contato.strip() if dados.contato else None,
        data_admissao=admissao,
        data_fim_experiencia_30=fim_experiencia_30,
        data_fim_experiencia_90=fim_experiencia_90,
        aniversario_dia=dados.aniversario_dia,
        aniversario_mes=dados.aniversario_mes,
        supervisor_id=dados.supervisor_id,
        status=dados.status,
    )
    db.add(colaborador)
    db.commit()
    db.refresh(colaborador)
    return serializar_colaborador(colaborador)


@app.get("/colaboradores-dados/resumo")
def resumo_colaboradores(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Indicadores executivos: total, ativos, afastados, admitidos no mes, e quebras por empresa/supervisor/cargo.
    Para supervisor, todos os numeros consideram so os colaboradores da carteira dele."""
    def base():
        return _filtrar_colaboradores_da_carteira(db.query(Colaborador), usuario).filter(Colaborador.eh_posto_vago.is_(False))

    total = base().count()
    ativos = base().filter_by(status="ativo").count()
    afastados = base().filter_by(status="afastado").count()
    desligados = base().filter_by(status="desligado").count()

    hoje = date.today()
    inicio_mes = date(hoje.year, hoje.month, 1)
    admitidos_mes = base().filter(Colaborador.data_admissao >= inicio_mes).count()

    empresas = db.query(Empresa).order_by(Empresa.nome).all()
    por_empresa = [
        {"empresa": e.nome, "total": base().filter_by(empresa_id=e.id).count()}
        for e in empresas
    ]

    supervisores = db.query(Usuario).filter_by(papel="supervisor", ativo=True).order_by(Usuario.nome).all()
    por_supervisor = [
        {"supervisor": s.nome, "total": base().filter_by(supervisor_id=s.id).count()}
        for s in supervisores
    ]
    sem_supervisor = base().filter(Colaborador.supervisor_id.is_(None)).count()
    if sem_supervisor:
        por_supervisor.append({"supervisor": "Administrativo / sem supervisor", "total": sem_supervisor})

    ids_carteira = base().with_entities(Colaborador.id).scalar_subquery()
    cargos_query = (
        base()
        .with_entities(Colaborador.cargo, func.count(Colaborador.id))
        .group_by(Colaborador.cargo)
        .order_by(func.count(Colaborador.id).desc())
        .all()
    )
    por_cargo = [{"cargo": cargo or "Não informado", "total": total} for cargo, total in cargos_query]

    eventos_atestado_ativos = (
        db.query(ColaboradorEvento)
        .filter(
            ColaboradorEvento.tipo == "atestado",
            ColaboradorEvento.data_inicio <= hoje,
            (ColaboradorEvento.data_fim >= hoje) | (ColaboradorEvento.data_fim.is_(None)),
            ColaboradorEvento.colaborador_id.in_(ids_carteira),
        )
        .all()
    )
    lista_atestado = [
        {
            "colaborador_id": e.colaborador_id,
            "nome": e.colaborador.nome,
            "data_fim": e.data_fim.isoformat() if e.data_fim else None,
        }
        for e in eventos_atestado_ativos
    ]

    eventos_falta_hoje = (
        db.query(ColaboradorEvento)
        .filter(
            ColaboradorEvento.tipo == "falta",
            ColaboradorEvento.data_inicio == hoje,
            ColaboradorEvento.colaborador_id.in_(ids_carteira),
        )
        .all()
    )
    lista_faltantes = [
        {"colaborador_id": e.colaborador_id, "nome": e.colaborador.nome}
        for e in eventos_falta_hoje
    ]

    return {
        "total": total,
        "ativos": ativos,
        "afastados": afastados,
        "desligados": desligados,
        "admitidos_mes": admitidos_mes,
        "em_atestado": len(lista_atestado),
        "faltantes_hoje": len(lista_faltantes),
        "lista_atestado": lista_atestado,
        "lista_faltantes": lista_faltantes,
        "por_empresa": por_empresa,
        "por_supervisor": por_supervisor,
        "por_cargo": por_cargo,
    }


@app.get("/colaboradores-dados/eventos-tipos")
def tipos_evento_colaborador(usuario: Usuario = Depends(usuario_atual)):
    # "cobertura" nao aparece como opcao selecionavel - e' gerado automaticamente
    # quando alguem registra uma falta apontando quem cobriu.
    return {
        "tipos": [t for t in TIPOS_EVENTO_COLABORADOR if t["chave"] != "cobertura"],
        "tipos_desconto": TIPOS_DESCONTO,
    }


def serializar_evento_colaborador(e: ColaboradorEvento) -> dict:
    return {
        "id": e.id,
        "colaborador_id": e.colaborador_id,
        "tipo": e.tipo,
        "descricao": e.descricao,
        "data_inicio": e.data_inicio.isoformat() if e.data_inicio else None,
        "data_fim": e.data_fim.isoformat() if e.data_fim else None,
        "colaborador_relacionado_id": e.colaborador_relacionado_id,
        "colaborador_relacionado_nome": (e.colaborador_relacionado.nome if e.colaborador_relacionado else None) or e.colaborador_relacionado_nome_manual,
        "colaborador_relacionado_nome_manual": e.colaborador_relacionado_nome_manual,
        "horas": e.horas,
        "valor": e.valor,
        "categoria_desconto": e.categoria_desconto,
        "categoria_desconto_label": LABELS_TIPO_DESCONTO.get(e.categoria_desconto) if e.categoria_desconto else None,
        "tem_arquivo": e.arquivo_path is not None,
        "arquivo_nome_original": e.arquivo_nome_original,
        "registrado_por": e.registrado_por.nome,
        "criado_em": e.criado_em.isoformat(),
    }


@app.get("/colaboradores-dados/{colaborador_id}")
def detalhe_colaborador(
    colaborador_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    c = _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)
    return serializar_colaborador(c)


@app.patch("/colaboradores-dados/{colaborador_id}")
def editar_colaborador(
    colaborador_id: int,
    dados: ColaboradorUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    colaborador = _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)

    campos = dados.model_dump(exclude_unset=True)

    if "empresa_id" in campos:
        if db.get(Empresa, campos["empresa_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa invalida")
        colaborador.empresa_id = campos["empresa_id"]
    if "nome" in campos:
        nome = (campos["nome"] or "").strip()
        if not nome:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nome nao pode ficar vazio")
        colaborador.nome = nome
    if "registro" in campos:
        colaborador.registro = campos["registro"].strip() if campos["registro"] else None
    if "cpf" in campos:
        colaborador.cpf = _normalizar_cpf(campos["cpf"])
    if "cargo" in campos:
        colaborador.cargo = campos["cargo"].strip() if campos["cargo"] else None
    if "contato" in campos:
        colaborador.contato = campos["contato"].strip() if campos["contato"] else None
    if "data_admissao" in campos:
        colaborador.data_admissao = date.fromisoformat(campos["data_admissao"]) if campos["data_admissao"] else None
    if "aniversario_dia" in campos or "aniversario_mes" in campos:
        novo_dia = campos.get("aniversario_dia", colaborador.aniversario_dia)
        novo_mes = campos.get("aniversario_mes", colaborador.aniversario_mes)
        _validar_aniversario(novo_dia, novo_mes)
        colaborador.aniversario_dia = novo_dia
        colaborador.aniversario_mes = novo_mes
    if "data_fim_experiencia_30" in campos:
        valor = campos["data_fim_experiencia_30"]
        colaborador.data_fim_experiencia_30 = date.fromisoformat(valor) if valor else None
    if "data_fim_experiencia_90" in campos:
        valor = campos["data_fim_experiencia_90"]
        colaborador.data_fim_experiencia_90 = date.fromisoformat(valor) if valor else None
    if "vt_numero_cartao" in campos:
        colaborador.vt_numero_cartao = campos["vt_numero_cartao"].strip() if campos["vt_numero_cartao"] else None
    if "vt_situacao" in campos:
        colaborador.vt_situacao = campos["vt_situacao"].strip() if campos["vt_situacao"] else None
    if "vt_saldo" in campos:
        colaborador.vt_saldo = campos["vt_saldo"]
    if "seguro_vida_data_inclusao" in campos:
        valor = campos["seguro_vida_data_inclusao"]
        colaborador.seguro_vida_data_inclusao = date.fromisoformat(valor) if valor else None
    if "seguro_vida_data_exclusao" in campos:
        valor = campos["seguro_vida_data_exclusao"]
        colaborador.seguro_vida_data_exclusao = date.fromisoformat(valor) if valor else None
    if "supervisor_id" in campos:
        if campos["supervisor_id"] is not None and db.get(Usuario, campos["supervisor_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Supervisor invalido")
        colaborador.supervisor_id = campos["supervisor_id"]
    if "status" in campos:
        if campos["status"] not in ("ativo", "afastado", "desligado"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status invalido")
        status_anterior = colaborador.status
        colaborador.status = campos["status"]
        if campos["status"] in ("afastado", "desligado") and status_anterior == "ativo":
            horarios_ativos = (
                db.query(HorarioServico)
                .filter(HorarioServico.colaborador_id == colaborador.id, _vinculo_nao_encerrado())
                .all()
            )
            motivo = "Colaborador desligado" if campos["status"] == "desligado" else "Colaborador afastado"
            posto_vago = db.query(Colaborador).filter_by(eh_posto_vago=True).first()
            for h in horarios_ativos:
                # se ja havia troca agendada (data_fim no futuro), o posto vago so cobre ate ela
                fim_agendado = h.data_fim
                h.data_fim = max(date.today(), h.data_inicio)
                _registrar_evento_mapa_servico(db, h, "encerrado", usuario.id, motivo=motivo)
                if posto_vago is not None and (fim_agendado is None or fim_agendado > h.data_fim):
                    novo_horario = HorarioServico(
                        colaborador_id=posto_vago.id,
                        cliente_id=h.cliente_id,
                        dia_semana=h.dia_semana,
                        turno=h.turno,
                        hora_inicio=h.hora_inicio,
                        hora_fim=h.hora_fim,
                        data_inicio=h.data_fim,
                        data_fim=fim_agendado,
                    )
                    db.add(novo_horario)
                    db.flush()
                    _registrar_evento_mapa_servico(db, novo_horario, "iniciado", usuario.id, motivo=f"Posto vago - {motivo.lower()}")
    if "data_desligamento" in campos:
        valor = campos["data_desligamento"]
        colaborador.data_desligamento = date.fromisoformat(valor) if valor else None

    db.commit()
    db.refresh(colaborador)
    return serializar_colaborador(colaborador)


@app.get("/colaboradores-dados/{colaborador_id}/eventos")
def listar_eventos_colaborador(
    colaborador_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)
    eventos = (
        db.query(ColaboradorEvento)
        .filter(ColaboradorEvento.colaborador_id == colaborador_id)
        .order_by(ColaboradorEvento.criado_em.desc())
        .all()
    )
    return [serializar_evento_colaborador(e) for e in eventos]


@app.post("/colaboradores-dados/{colaborador_id}/eventos", status_code=status.HTTP_201_CREATED)
def criar_evento_colaborador(
    colaborador_id: int,
    tipo: str = Form(...),
    descricao: str | None = Form(None),
    data_inicio: str | None = Form(None),
    data_fim: str | None = Form(None),
    colaborador_relacionado_id: int | None = Form(None),
    colaborador_relacionado_nome_manual: str | None = Form(None),
    horas: float | None = Form(None),
    valor: float | None = Form(None),
    categoria_desconto: str | None = Form(None),
    arquivo: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    colaborador = _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)

    if tipo not in CHAVES_TIPO_EVENTO_VALIDAS or tipo == "cobertura":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de evento invalido")

    if tipo in ("atestado", "falta", "ferias", "horas_falta", "horas_extras", "desconto") and not data_inicio:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a data")

    # desconto e de um dia so: guarda categoria e valor
    if tipo == "desconto":
        categoria_desconto, valor = _validar_desconto(categoria_desconto, valor, descricao)
        data_fim = None
    else:
        categoria_desconto, valor = None, None

    if tipo == "horas_extras" and not (descricao or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o motivo das horas extras")

    # falta parcial / horas extras sao de um dia so: guarda as horas e ignora data final
    if tipo in TIPOS_EVENTO_COM_HORAS:
        horas = _validar_horas_do_tipo(tipo, horas)
        data_fim = None
    else:
        horas = None

    if tipo == "falta" and not data_fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a data final da falta (pode ser igual à data inicial, se for só um dia)")

    if tipo == "aso" and (not data_inicio or not data_fim):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe a data do exame e a data de vencimento do ASO",
        )

    data_inicio_obj = date.fromisoformat(data_inicio) if data_inicio else None
    data_fim_obj = date.fromisoformat(data_fim) if data_fim else None

    if tipo == "falta" and data_fim_obj < data_inicio_obj:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A data final não pode ser antes da inicial")

    relacionado = None
    if colaborador_relacionado_id is not None:
        relacionado = db.get(Colaborador, colaborador_relacionado_id)
        if relacionado is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador relacionado invalido")

    arquivo_path_salvo = None
    arquivo_nome_original = None
    if arquivo is not None and arquivo.filename:
        extensao = Path(arquivo.filename).suffix.lower()
        if extensao not in EXTENSOES_PERMITIDAS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo deve ser JPEG, PNG ou PDF"
            )
        conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_ARQUIVO, "Arquivo maior que 10MB")

        pasta_colaborador = PASTA_UPLOADS / str(colaborador_id)
        pasta_colaborador.mkdir(parents=True, exist_ok=True)
        nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
        caminho_completo = pasta_colaborador / nome_arquivo
        caminho_completo.write_bytes(conteudo)
        arquivo_path_salvo = str(caminho_completo)
        arquivo_nome_original = arquivo.filename

    evento = ColaboradorEvento(
        colaborador_id=colaborador_id,
        tipo=tipo,
        descricao=descricao.strip() if descricao else None,
        data_inicio=data_inicio_obj,
        data_fim=data_fim_obj,
        colaborador_relacionado_id=colaborador_relacionado_id,
        colaborador_relacionado_nome_manual=(colaborador_relacionado_nome_manual or "").strip() or None,
        horas=horas,
        valor=valor,
        categoria_desconto=categoria_desconto,
        arquivo_path=arquivo_path_salvo,
        arquivo_nome_original=arquivo_nome_original,
        registrado_por_id=usuario.id,
    )
    db.add(evento)

    # Falta com indicacao de quem cobriu: registra o par tambem no substituto.
    if tipo == "falta" and relacionado is not None:
        evento_cobertura = ColaboradorEvento(
            colaborador_id=relacionado.id,
            tipo="cobertura",
            descricao=f"Cobriu a falta de {colaborador.nome}",
            data_inicio=data_inicio_obj,
            data_fim=data_fim_obj,
            colaborador_relacionado_id=colaborador_id,
            registrado_por_id=usuario.id,
        )
        db.add(evento_cobertura)

    db.commit()
    db.refresh(evento)
    return serializar_evento_colaborador(evento)


@app.get("/colaboradores-dados/eventos/{evento_id}/arquivo")
def baixar_arquivo_evento(
    evento_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    evento = db.get(ColaboradorEvento, evento_id)
    if evento is None or not evento.arquivo_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo nao encontrado")
    _colaborador_da_carteira_ou_404(db, usuario, evento.colaborador_id)
    return FileResponse(evento.arquivo_path, filename=evento.arquivo_nome_original or "documento")


@app.patch("/colaboradores-dados/eventos/{evento_id}")
def editar_evento_colaborador(
    evento_id: int,
    dados: ColaboradorEventoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    evento = db.get(ColaboradorEvento, evento_id)
    if evento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registro nao encontrado")
    _colaborador_da_carteira_ou_404(db, usuario, evento.colaborador_id)

    campos = dados.model_dump(exclude_unset=True)

    if "tipo" in campos:
        novo_tipo = campos["tipo"]
        if novo_tipo not in CHAVES_TIPO_EVENTO_VALIDAS or novo_tipo == "cobertura":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de evento invalido")
        evento.tipo = novo_tipo

    if "descricao" in campos:
        evento.descricao = campos["descricao"].strip() if campos["descricao"] else None
    if "data_inicio" in campos:
        evento.data_inicio = date.fromisoformat(campos["data_inicio"]) if campos["data_inicio"] else None
    if "data_fim" in campos:
        evento.data_fim = date.fromisoformat(campos["data_fim"]) if campos["data_fim"] else None
    if "colaborador_relacionado_id" in campos:
        if campos["colaborador_relacionado_id"] is not None and db.get(Colaborador, campos["colaborador_relacionado_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador relacionado invalido")
        evento.colaborador_relacionado_id = campos["colaborador_relacionado_id"]
    if "colaborador_relacionado_nome_manual" in campos:
        valor = campos["colaborador_relacionado_nome_manual"]
        evento.colaborador_relacionado_nome_manual = valor.strip() if valor else None

    tipo_final = campos.get("tipo", evento.tipo)
    if tipo_final in TIPOS_EVENTO_COM_HORAS:
        evento.horas = _validar_horas_do_tipo(tipo_final, campos["horas"] if "horas" in campos else evento.horas)
        evento.data_fim = None
    else:
        evento.horas = None
    if tipo_final in ("atestado", "falta", "ferias", "horas_falta", "horas_extras", "desconto") and evento.data_inicio is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a data")
    if tipo_final == "horas_extras" and not evento.descricao:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o motivo das horas extras")
    if tipo_final == "desconto":
        evento.categoria_desconto, evento.valor = _validar_desconto(
            campos.get("categoria_desconto", evento.categoria_desconto),
            campos["valor"] if "valor" in campos else evento.valor,
            evento.descricao,
        )
        evento.data_fim = None
    else:
        evento.categoria_desconto, evento.valor = None, None
    if tipo_final == "falta" and evento.data_fim is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a data final da falta")
    if tipo_final == "falta" and evento.data_fim < evento.data_inicio:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A data final não pode ser antes da inicial")

    db.commit()
    db.refresh(evento)
    return serializar_evento_colaborador(evento)


@app.post("/colaboradores-dados/eventos/{evento_id}/arquivo")
def anexar_arquivo_evento(
    evento_id: int,
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Anexa (ou substitui) o arquivo de um lancamento ja existente - usado ao editar."""
    evento = db.get(ColaboradorEvento, evento_id)
    if evento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lancamento nao encontrado")
    _colaborador_da_carteira_ou_404(db, usuario, evento.colaborador_id)

    extensao = Path(arquivo.filename).suffix.lower()
    if extensao not in EXTENSOES_PERMITIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo deve ser JPEG, PNG ou PDF")
    conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_ARQUIVO, "Arquivo maior que 10MB")

    if evento.arquivo_path and os.path.exists(evento.arquivo_path):
        os.remove(evento.arquivo_path)

    pasta_colaborador = PASTA_UPLOADS / str(evento.colaborador_id)
    pasta_colaborador.mkdir(parents=True, exist_ok=True)
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    caminho_completo = pasta_colaborador / nome_arquivo
    caminho_completo.write_bytes(conteudo)

    evento.arquivo_path = str(caminho_completo)
    evento.arquivo_nome_original = arquivo.filename
    db.commit()
    db.refresh(evento)
    return serializar_evento_colaborador(evento)


@app.delete("/colaboradores-dados/eventos/{evento_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_evento_colaborador(
    evento_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("excluir_registros")),
):
    evento = db.get(ColaboradorEvento, evento_id)
    if evento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registro nao encontrado")
    _colaborador_da_carteira_ou_404(db, usuario, evento.colaborador_id)

    if evento.arquivo_path and os.path.exists(evento.arquivo_path):
        os.remove(evento.arquivo_path)

    db.delete(evento)
    db.commit()


DIAS_SEMANA_ORDEM = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]
DIAS_SEMANA_LABEL = {
    "segunda": "Segunda", "terca": "Terça", "quarta": "Quarta", "quinta": "Quinta",
    "sexta": "Sexta", "sabado": "Sábado", "domingo": "Domingo",
}
DIAS_SEMANA_PYTHON = {
    "segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6,
}
TIPO_EVENTO_MAPA_LABEL = {
    "iniciado": "Início de vínculo",
    "encerrado": "Encerramento de vínculo",
    "editado": "Edição de horário",
}


def _horas_por_slot(hora_inicio: str, hora_fim: str) -> float:
    h1, m1 = map(int, hora_inicio.split(":"))
    h2, m2 = map(int, hora_fim.split(":"))
    return ((h2 * 60 + m2) - (h1 * 60 + m1)) / 60


def _contar_ocorrencias_dia_semana(dia_semana_python: int, inicio: date, fim: date) -> int:
    """Conta quantas vezes um dia da semana ocorre entre inicio e fim, inclusive."""
    if inicio > fim:
        return 0
    total_dias = (fim - inicio).days + 1
    offset = (dia_semana_python - inicio.weekday()) % 7
    if offset >= total_dias:
        return 0
    dias_restantes = total_dias - offset
    return (dias_restantes - 1) // 7 + 1


def _horas_do_horario_no_periodo(horario: HorarioServico, periodo_inicio: date, periodo_fim: date) -> float:
    """Quantas horas esse vinculo (colaborador+cliente+dia+turno) rendeu dentro do periodo pedido."""
    efetivo_inicio = max(horario.data_inicio, periodo_inicio)
    efetivo_fim = min(horario.data_fim or periodo_fim, periodo_fim)
    if efetivo_inicio > efetivo_fim:
        return 0.0
    dia_python = DIAS_SEMANA_PYTHON[horario.dia_semana]
    ocorrencias = _contar_ocorrencias_dia_semana(dia_python, efetivo_inicio, efetivo_fim)
    return ocorrencias * _horas_por_slot(horario.hora_inicio, horario.hora_fim)


def _vinculo_vigente_em(dia: date):
    """Filtro SQL: vinculo do mapa valendo naquele dia. data_fim e o dia em que
    o proximo assume (troca agendada), entao o vinculo vale enquanto dia < data_fim."""
    return (HorarioServico.data_inicio <= dia) & (
        HorarioServico.data_fim.is_(None) | (HorarioServico.data_fim > dia)
    )


def _vinculo_vigente():
    return _vinculo_vigente_em(date.today())


def _vinculo_nao_encerrado():
    """Filtro SQL: vinculo valendo hoje ou agendado (comeca ou termina no futuro)."""
    return HorarioServico.data_fim.is_(None) | (HorarioServico.data_fim > date.today())


def _situacao_vinculo(h: HorarioServico) -> str:
    hoje = date.today()
    if h.data_inicio and h.data_inicio > hoje:
        return "agendado"
    if h.data_fim is None:
        return "atual"
    if h.data_fim > hoje:
        return "saindo"
    return "encerrado"


def serializar_horario(h: HorarioServico) -> dict:
    return {
        "id": h.id,
        "colaborador_id": h.colaborador_id,
        "colaborador_nome": h.colaborador.nome,
        "cliente_id": h.cliente_id,
        "cliente_nome": h.cliente.nome,
        "dia_semana": h.dia_semana,
        "dia_semana_label": DIAS_SEMANA_LABEL.get(h.dia_semana, h.dia_semana),
        "turno": h.turno,
        "hora_inicio": h.hora_inicio,
        "hora_fim": h.hora_fim,
        "data_inicio": h.data_inicio.isoformat() if h.data_inicio else None,
        "data_fim": h.data_fim.isoformat() if h.data_fim else None,
        "situacao": _situacao_vinculo(h),
    }


@app.get("/colaboradores-dados/{colaborador_id}/horarios")
def horarios_do_colaborador(
    colaborador_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)
    registros = (
        db.query(HorarioServico)
        .filter(HorarioServico.colaborador_id == colaborador_id, _vinculo_nao_encerrado())
        .all()
    )
    registros.sort(key=lambda h: (DIAS_SEMANA_ORDEM.index(h.dia_semana), h.turno))
    return [serializar_horario(h) for h in registros]


@app.get("/clientes-dados/{cliente_id}/horarios")
def horarios_do_cliente(
    cliente_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    registros = (
        db.query(HorarioServico)
        .filter(HorarioServico.cliente_id == cliente_id, _vinculo_nao_encerrado())
        .all()
    )
    registros.sort(key=lambda h: (DIAS_SEMANA_ORDEM.index(h.dia_semana), h.turno))
    return [serializar_horario(h) for h in registros]


TURNOS_VALIDOS = {"manha", "tarde", "noite"}


def _horarios_se_sobrepoem(inicio1: str, fim1: str, inicio2: str, fim2: str) -> bool:
    """Compara strings HH:MM - a comparacao lexicografica funciona pois o formato e sempre zero-padded."""
    return inicio1 < fim2 and inicio2 < fim1


def _checar_conflito_horario(
    db: Session,
    colaborador_id: int,
    dia_semana: str,
    hora_inicio: str,
    hora_fim: str,
    ignorar_id: int | None = None,
) -> None:
    """
    Um colaborador nao pode estar em dois lugares ao mesmo tempo. So
    bloqueia se as faixas de horario realmente se sobrepoem - o mesmo
    dia com turnos iguais mas horarios diferentes (ex: 06:00-08:00 e
    08:30-12:00) e permitido.

    Excecao: o pseudo-colaborador POSTO VAGO representa varios postos
    vagos em clientes diferentes ao mesmo tempo - nao faz sentido
    bloquear sobreposicao pra ele.
    """
    colaborador = db.get(Colaborador, colaborador_id)
    if colaborador is not None and colaborador.eh_posto_vago:
        return

    query = db.query(HorarioServico).filter(
        HorarioServico.colaborador_id == colaborador_id,
        HorarioServico.dia_semana == dia_semana,
        _vinculo_nao_encerrado(),
    )
    if ignorar_id is not None:
        query = query.filter(HorarioServico.id != ignorar_id)

    for existente in query.all():
        if _horarios_se_sobrepoem(hora_inicio, hora_fim, existente.hora_inicio, existente.hora_fim):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Esse colaborador ja tem um horario que se sobrepoe nesse dia "
                    f"({existente.hora_inicio}-{existente.hora_fim}). Ajuste o horario para nao coincidir."
                ),
            )


def _registrar_evento_mapa_servico(
    db: Session,
    horario: HorarioServico,
    tipo_evento: str,
    registrado_por_id: int,
    motivo: str | None = None,
) -> None:
    db.add(
        HistoricoMapaServico(
            horario_servico_id=horario.id,
            colaborador_id=horario.colaborador_id,
            cliente_id=horario.cliente_id,
            tipo_evento=tipo_evento,
            dia_semana=horario.dia_semana,
            turno=horario.turno,
            hora_inicio=horario.hora_inicio,
            hora_fim=horario.hora_fim,
            motivo=motivo,
            registrado_por_id=registrado_por_id,
        )
    )


@app.post("/horarios-servico", status_code=status.HTTP_201_CREATED)
def criar_horario(
    dados: HorarioServicoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    if dados.dia_semana not in DIAS_SEMANA_ORDEM:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dia da semana invalido")
    if dados.turno not in TURNOS_VALIDOS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Turno invalido")
    if db.get(Colaborador, dados.colaborador_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador invalido")
    cliente = db.get(Cliente, dados.cliente_id)
    if cliente is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")
    if not cliente.ativo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente inativo nao pode receber colaborador no mapa de servico")
    if dados.hora_inicio >= dados.hora_fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A hora final deve ser depois da hora inicial")

    _checar_conflito_horario(db, dados.colaborador_id, dados.dia_semana, dados.hora_inicio, dados.hora_fim)

    horario = HorarioServico(
        colaborador_id=dados.colaborador_id,
        cliente_id=dados.cliente_id,
        dia_semana=dados.dia_semana,
        turno=dados.turno,
        hora_inicio=dados.hora_inicio,
        hora_fim=dados.hora_fim,
        data_inicio=date.today(),
    )
    db.add(horario)
    db.flush()
    _registrar_evento_mapa_servico(db, horario, "iniciado", usuario.id)
    db.commit()
    db.refresh(horario)
    return serializar_horario(horario)


@app.patch("/horarios-servico/{horario_id}")
def editar_horario(
    horario_id: int,
    dados: HorarioServicoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    horario = db.get(HorarioServico, horario_id)
    if horario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Horario nao encontrado")
    if horario.data_fim is not None and horario.data_fim > date.today():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Esse vínculo já tem troca agendada para {horario.data_fim.strftime('%d/%m/%Y')} - edite o novo vínculo (que aparece como \"a partir de\") se precisar mudar algo",
        )
    if horario.data_fim is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esse vínculo já foi encerrado e faz parte do histórico - não pode mais ser editado")

    campos = {k: v for k, v in dados.model_dump(exclude_unset=True).items() if v is not None}

    novo_colaborador_id = campos.get("colaborador_id", horario.colaborador_id)
    novo_dia = campos.get("dia_semana", horario.dia_semana)
    novo_turno = campos.get("turno", horario.turno)
    nova_hora_inicio = campos.get("hora_inicio", horario.hora_inicio)
    nova_hora_fim = campos.get("hora_fim", horario.hora_fim)

    if novo_dia not in DIAS_SEMANA_ORDEM:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dia da semana invalido")
    if novo_turno not in TURNOS_VALIDOS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Turno invalido")
    if nova_hora_inicio >= nova_hora_fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A hora final deve ser depois da hora inicial")

    trocou_cliente = "cliente_id" in campos and campos["cliente_id"] != horario.cliente_id
    trocou_colaborador = "colaborador_id" in campos and campos["colaborador_id"] != horario.colaborador_id

    if trocou_cliente:
        cliente_novo = db.get(Cliente, campos["cliente_id"])
        if cliente_novo is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")
        if not cliente_novo.ativo:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente inativo nao pode receber colaborador no mapa de servico")
    if trocou_colaborador and db.get(Colaborador, campos["colaborador_id"]) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador invalido")

    if trocou_cliente or trocou_colaborador:
        # Trocar o colaborador do posto ou o cliente do colaborador = encerrar o
        # vinculo atual e abrir um novo. Nunca sobrescrever a linha: e isso que
        # guarda quem trabalhou onde e quando (historico trabalhista).
        data_mudanca = _data_mudanca_do_vinculo(campos.get("data_mudanca"), horario)

        _checar_conflito_horario(db, novo_colaborador_id, novo_dia, nova_hora_inicio, nova_hora_fim, ignorar_id=horario_id)

        if trocou_colaborador and trocou_cliente:
            motivo = "Troca de colaborador e de cliente"
        elif trocou_colaborador:
            motivo = "Troca de colaborador"
        else:
            motivo = "Mudou de cliente"

        horario.data_fim = data_mudanca
        _registrar_evento_mapa_servico(db, horario, "encerrado", usuario.id, motivo=motivo)

        novo_horario = HorarioServico(
            colaborador_id=novo_colaborador_id,
            cliente_id=campos.get("cliente_id", horario.cliente_id),
            dia_semana=novo_dia,
            turno=novo_turno,
            hora_inicio=nova_hora_inicio,
            hora_fim=nova_hora_fim,
            data_inicio=data_mudanca,
        )
        db.add(novo_horario)
        db.flush()
        _registrar_evento_mapa_servico(db, novo_horario, "iniciado", usuario.id, motivo=motivo)
        db.commit()
        db.refresh(novo_horario)
        return serializar_horario(novo_horario)

    mudou_algo = (
        novo_dia != horario.dia_semana
        or novo_turno != horario.turno
        or nova_hora_inicio != horario.hora_inicio
        or nova_hora_fim != horario.hora_fim
    )
    if not mudou_algo:
        return serializar_horario(horario)

    _checar_conflito_horario(db, novo_colaborador_id, novo_dia, nova_hora_inicio, nova_hora_fim, ignorar_id=horario_id)

    horario.dia_semana = novo_dia
    horario.turno = novo_turno
    horario.hora_inicio = nova_hora_inicio
    horario.hora_fim = nova_hora_fim

    db.flush()
    _registrar_evento_mapa_servico(db, horario, "editado", usuario.id)
    db.commit()
    db.refresh(horario)
    return serializar_horario(horario)


def _data_mudanca_do_vinculo(valor: str | None, horario: HorarioServico) -> date:
    """Data em que o vinculo termina (troca ou remocao). Padrao: hoje. Pode ser
    futura: a troca fica agendada e o mapa so muda nesse dia (ver _vinculo_vigente)."""
    if not valor:
        return date.today()
    try:
        data_mudanca = date.fromisoformat(valor)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data da mudança inválida")
    if data_mudanca > date.today() + timedelta(days=366):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A data da mudança não pode ser mais de um ano no futuro")
    if data_mudanca < horario.data_inicio:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A data da mudança não pode ser antes de {horario.data_inicio.strftime('%d/%m/%Y')} (início deste vínculo)",
        )
    return data_mudanca


@app.delete("/horarios-servico/{horario_id}", status_code=status.HTTP_204_NO_CONTENT)
def remover_horario(
    horario_id: int,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    horario = db.get(HorarioServico, horario_id)
    if horario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Horario nao encontrado")
    if horario.data_fim is not None:
        return
    horario.data_fim = _data_mudanca_do_vinculo(data_fim, horario)
    _registrar_evento_mapa_servico(db, horario, "encerrado", usuario.id, motivo="Removido do mapa")
    db.commit()


@app.get("/usuarios-dados")
def listar_usuarios(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("usuarios")),
):
    usuarios = db.query(Usuario).order_by(Usuario.nome).all()
    return [
        {"id": u.id, "nome": u.nome, "email": u.email, "papel": u.papel, "ativo": u.ativo}
        for u in usuarios
    ]


@app.post("/usuarios-dados", status_code=status.HTTP_201_CREATED)
def criar_usuario_endpoint(
    dados: UsuarioCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("usuarios")),
):
    nome = dados.nome.strip()
    email = dados.email.strip().lower()
    if not nome or not email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe nome e e-mail")
    if dados.papel not in ("escritorio", "supervisor"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Papel deve ser escritorio ou supervisor")
    if len(dados.senha) < SENHA_TAMANHO_MINIMO:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"A senha deve ter pelo menos {SENHA_TAMANHO_MINIMO} caracteres")
    if db.query(Usuario).filter_by(email=email).first() is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Já existe um usuário com esse e-mail")

    novo_usuario = Usuario(
        nome=nome,
        email=email,
        senha_hash=hash_senha(dados.senha),
        papel=dados.papel,
    )
    db.add(novo_usuario)
    db.commit()
    db.refresh(novo_usuario)
    return {"id": novo_usuario.id, "nome": novo_usuario.nome, "email": novo_usuario.email, "papel": novo_usuario.papel, "ativo": novo_usuario.ativo}


@app.get("/supervisores")
def listar_supervisores(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Lista enxuta (id + nome) dos supervisores ativos, usada para atribuir responsavel a um chamado."""
    supervisores = db.query(Usuario).filter_by(papel="supervisor", ativo=True).order_by(Usuario.nome).all()
    return [{"id": s.id, "nome": s.nome} for s in supervisores]


@app.get("/pessoas")
def listar_pessoas(
    apenas_responsavel_chamado: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Lista enxuta (id + nome + papel) de todos os usuarios ativos, usada para escolher destinatario de aviso ou responsavel de chamado."""
    query = db.query(Usuario).filter_by(ativo=True)
    if apenas_responsavel_chamado:
        query = query.filter_by(disponivel_responsavel_chamado=True)
    pessoas = query.order_by(Usuario.nome).all()
    return [{"id": p.id, "nome": p.nome, "papel": p.papel} for p in pessoas]


def serializar_aviso(a: Aviso, excluido_em: datetime | None = None) -> dict:
    """excluido_em = quando o usuario da requisicao excluiu o aviso (ainda dentro do prazo de desfazer)."""
    return {
        "id": a.id,
        "mensagem": a.mensagem,
        "criado_por_id": a.criado_por_id,
        "criado_por_nome": a.criado_por.nome,
        "destinatario_id": a.destinatario_id,
        "destinatario_nome": a.destinatario.nome if a.destinatario else None,
        "criado_em": a.criado_em.isoformat(),
        "excluido_em": excluido_em.isoformat() if excluido_em else None,
        "desfazer_ate": (excluido_em + PRAZO_DESFAZER_EXCLUSAO_AVISO).isoformat() if excluido_em else None,
        "oks": [
            {"usuario_id": ok.usuario_id, "usuario_nome": ok.usuario.nome, "ok_em": ok.ok_em.isoformat()}
            for ok in a.oks
        ],
    }


def aviso_visivel_para(aviso: Aviso, usuario: Usuario) -> bool:
    return aviso.destinatario_id is None or aviso.destinatario_id == usuario.id or aviso.criado_por_id == usuario.id


@app.get("/avisos-dados/nao-lidos")
def contar_avisos_nao_lidos(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    query = (
        db.query(Aviso)
        .filter((Aviso.destinatario_id.is_(None)) | (Aviso.destinatario_id == usuario.id))
        .filter(Aviso.criado_por_id != usuario.id)
        .filter(Aviso.excluido_em.is_(None))
        .filter(~Aviso.id.in_(select(AvisoExclusao.aviso_id).where(AvisoExclusao.usuario_id == usuario.id)))
    )
    if usuario.avisos_vistos_em is not None:
        query = query.filter(Aviso.criado_em > usuario.avisos_vistos_em)
    return {"total": query.count()}


@app.post("/avisos-dados/marcar-vistos")
def marcar_avisos_vistos(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    usuario.avisos_vistos_em = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True}


@app.post("/avisos-dados", status_code=status.HTTP_201_CREATED)
def criar_aviso(
    dados: AvisoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    mensagem = dados.mensagem.strip()
    if not mensagem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Escreva uma mensagem")

    # Lista de destinatarios: aceita tanto o campo antigo (destinatario_id, um so)
    # quanto o novo (destinatario_ids, varios). None/vazio = aviso pra todos.
    ids_destinatarios = dados.destinatario_ids or ([dados.destinatario_id] if dados.destinatario_id is not None else [])

    if ids_destinatarios:
        destinatarios = db.query(Usuario).filter(Usuario.id.in_(ids_destinatarios), Usuario.ativo.is_(True)).all()
        if len(destinatarios) != len(set(ids_destinatarios)):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Um ou mais destinatarios sao invalidos")

        avisos = [Aviso(mensagem=mensagem, criado_por_id=usuario.id, destinatario_id=destinatario_id) for destinatario_id in ids_destinatarios]
        db.add_all(avisos)
        db.commit()
        for aviso in avisos:
            db.refresh(aviso)
        return [serializar_aviso(a) for a in avisos]

    aviso = Aviso(mensagem=mensagem, criado_por_id=usuario.id, destinatario_id=None)
    db.add(aviso)
    db.commit()
    db.refresh(aviso)
    return [serializar_aviso(aviso)]


@app.get("/avisos-dados")
def listar_avisos(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """
    Mostra avisos para todos, avisos dirigidos a mim, e avisos que eu mesmo criei.
    Avisos que eu exclui ha menos de 1 hora continuam vindo (marcados com
    excluido_em) pra tela oferecer o "Desfazer"; depois disso somem.
    """
    limite = datetime.now(timezone.utc) - PRAZO_DESFAZER_EXCLUSAO_AVISO
    linhas = (
        db.query(Aviso, AvisoExclusao.excluido_em)
        .outerjoin(
            AvisoExclusao,
            (AvisoExclusao.aviso_id == Aviso.id) & (AvisoExclusao.usuario_id == usuario.id),
        )
        .filter(
            (Aviso.destinatario_id.is_(None))
            | (Aviso.destinatario_id == usuario.id)
            | (Aviso.criado_por_id == usuario.id)
        )
        # Excluido pelo autor: some pra todos; so o proprio autor ve, e so dentro do prazo
        .filter(Aviso.excluido_em.is_(None) | ((Aviso.criado_por_id == usuario.id) & (Aviso.excluido_em > limite)))
        # Excluido por mim (recebedor): so volta dentro do prazo
        .filter(AvisoExclusao.excluido_em.is_(None) | (AvisoExclusao.excluido_em > limite))
        .order_by(Aviso.criado_em.desc())
        .all()
    )
    return [
        serializar_aviso(a, a.excluido_em if a.criado_por_id == usuario.id else excluido_por_mim_em)
        for a, excluido_por_mim_em in linhas
    ]


@app.delete("/avisos-dados/{aviso_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_aviso(
    aviso_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """
    Autor exclui -> some do mural de todos. Quem recebeu exclui -> some so do
    proprio mural. Nos dois casos da pra desfazer por 1 hora
    (POST /avisos-dados/{id}/restaurar).
    """
    aviso = db.get(Aviso, aviso_id)
    if aviso is None or not aviso_visivel_para(aviso, usuario):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aviso não encontrado.")

    agora = datetime.now(timezone.utc)
    if aviso.criado_por_id == usuario.id:
        if aviso.excluido_em is None:
            aviso.excluido_em = agora
    else:
        if aviso.excluido_em is not None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aviso não encontrado.")
        ja_excluido = (
            db.query(AvisoExclusao)
            .filter(AvisoExclusao.aviso_id == aviso.id, AvisoExclusao.usuario_id == usuario.id)
            .first()
        )
        if ja_excluido is None:
            db.add(AvisoExclusao(aviso_id=aviso.id, usuario_id=usuario.id, excluido_em=agora))
    db.commit()


@app.post("/avisos-dados/{aviso_id}/restaurar")
def restaurar_aviso(
    aviso_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Desfaz a exclusao de um aviso, se ainda estiver dentro do prazo de 1 hora."""
    aviso = db.get(Aviso, aviso_id)
    if aviso is None or not aviso_visivel_para(aviso, usuario):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aviso não encontrado.")

    limite = datetime.now(timezone.utc) - PRAZO_DESFAZER_EXCLUSAO_AVISO
    prazo_vencido = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="O prazo de 1 hora para desfazer essa exclusão já passou.",
    )

    if aviso.criado_por_id == usuario.id:
        if aviso.excluido_em is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esse aviso não está excluído.")
        if aviso.excluido_em <= limite:
            raise prazo_vencido
        aviso.excluido_em = None
    else:
        exclusao = (
            db.query(AvisoExclusao)
            .filter(AvisoExclusao.aviso_id == aviso.id, AvisoExclusao.usuario_id == usuario.id)
            .first()
        )
        if exclusao is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esse aviso não está excluído.")
        if exclusao.excluido_em <= limite:
            raise prazo_vencido
        db.delete(exclusao)

    db.commit()
    db.refresh(aviso)
    return serializar_aviso(aviso)


def _aviso_para_dar_ok(db: Session, aviso_id: int, usuario: Usuario) -> Aviso:
    aviso = db.get(Aviso, aviso_id)
    if aviso is None or aviso.excluido_em is not None or not aviso_visivel_para(aviso, usuario):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Aviso não encontrado.")
    if aviso.criado_por_id == usuario.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O Ok é dado por quem recebeu o aviso, não por quem criou.")
    return aviso


@app.post("/avisos-dados/{aviso_id}/ok")
def dar_ok_aviso(
    aviso_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Quem recebeu o aviso confirma que ja viu/resolveu - o autor ve o Ok no mural."""
    aviso = _aviso_para_dar_ok(db, aviso_id, usuario)
    ja_deu_ok = db.query(AvisoOk).filter(AvisoOk.aviso_id == aviso.id, AvisoOk.usuario_id == usuario.id).first()
    if ja_deu_ok is None:
        db.add(AvisoOk(aviso_id=aviso.id, usuario_id=usuario.id))
        db.commit()
        db.refresh(aviso)
    return serializar_aviso(aviso)


@app.delete("/avisos-dados/{aviso_id}/ok")
def desfazer_ok_aviso(
    aviso_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    aviso = _aviso_para_dar_ok(db, aviso_id, usuario)
    db.query(AvisoOk).filter(AvisoOk.aviso_id == aviso.id, AvisoOk.usuario_id == usuario.id).delete(synchronize_session=False)
    db.commit()
    db.refresh(aviso)
    return serializar_aviso(aviso)


@app.get("/chamados-tipos")
def tipos_e_status_chamado(usuario: Usuario = Depends(usuario_atual)):
    return {"tipos": TIPOS_CHAMADO, "status": STATUS_CHAMADO, "prioridades": PRIORIDADES_CHAMADO}


@app.post("/chamados-dados", status_code=status.HTTP_201_CREATED)
def abrir_chamado(
    dados: ChamadoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    if dados.tipo not in CHAVES_TIPO_VALIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de chamado invalido")

    if dados.prioridade not in CHAVES_PRIORIDADE_VALIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Prioridade invalida")

    cliente = db.get(Cliente, dados.cliente_id)
    if cliente is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente nao encontrado")

    responsavel = db.get(Usuario, dados.responsavel_id)
    if responsavel is None or not responsavel.ativo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Responsavel invalido")

    if dados.colaborador_id is not None and db.get(Colaborador, dados.colaborador_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador invalido")

    descricao = dados.descricao.strip()
    if not descricao:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Descreva o chamado")

    chamado = Chamado(
        cliente_id=dados.cliente_id,
        colaborador_id=dados.colaborador_id,
        tipo=dados.tipo,
        prioridade=dados.prioridade,
        descricao=descricao,
        status="novo",
        aberto_por_id=usuario.id,
        responsavel_id=dados.responsavel_id,
    )
    db.add(chamado)
    db.flush()

    if dados.colaborador_id is not None:
        label_tipo = next((t["label"] for t in TIPOS_CHAMADO if t["chave"] == dados.tipo), dados.tipo)
        db.add(
            ColaboradorEvento(
                colaborador_id=dados.colaborador_id,
                tipo="anotacao",
                descricao=f"Chamado aberto ({label_tipo}) referente a {cliente.nome}: {descricao}",
                registrado_por_id=usuario.id,
            )
        )

    db.commit()
    db.refresh(chamado)
    return serializar_chamado(chamado)


@app.get("/chamados-dados")
def listar_chamados(
    status_filtro: str | None = None,
    tipo: str | None = None,
    prioridade: str | None = None,
    cliente_id: int | None = None,
    empresa_id: int | None = None,
    responsavel_id: int | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    query = db.query(Chamado).join(Cliente)

    if usuario.papel == "supervisor":
        query = query.filter(
            (Chamado.aberto_por_id == usuario.id) | (Chamado.responsavel_id == usuario.id)
        )

    if status_filtro == "aberto":
        query = query.filter(Chamado.status != "finalizado")
    elif status_filtro:
        query = query.filter(Chamado.status == status_filtro)
    if tipo:
        query = query.filter(Chamado.tipo == tipo)
    if prioridade:
        query = query.filter(Chamado.prioridade == prioridade)
    if cliente_id:
        query = query.filter(Chamado.cliente_id == cliente_id)
    if empresa_id:
        query = query.filter(Cliente.empresa_id == empresa_id)
    if responsavel_id:
        query = query.filter(Chamado.responsavel_id == responsavel_id)
    if data_inicio:
        inicio_dt = datetime.combine(date.fromisoformat(data_inicio), time.min, tzinfo=timezone.utc)
        query = query.filter(Chamado.criado_em >= inicio_dt)
    if data_fim:
        fim_dt = datetime.combine(date.fromisoformat(data_fim), time.max, tzinfo=timezone.utc)
        query = query.filter(Chamado.criado_em <= fim_dt)

    chamados = query.order_by(Chamado.criado_em.desc()).all()
    return [serializar_chamado(c) for c in chamados]


def _pode_ver_chamado(usuario: Usuario, chamado: Chamado) -> bool:
    """Escritorio ve tudo. Supervisor so ve chamados que abriu ou dos quais e responsavel."""
    if usuario.papel == "escritorio":
        return True
    return chamado.aberto_por_id == usuario.id or chamado.responsavel_id == usuario.id


@app.patch("/chamados-dados/{chamado_id}")
def atualizar_status_chamado(
    chamado_id: int,
    dados: ChamadoStatusUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    if dados.status not in CHAVES_STATUS_VALIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status invalido")
    if dados.status == "finalizado":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Para finalizar, preencha o checklist de encerramento",
        )

    chamado = db.get(Chamado, chamado_id)
    if chamado is None or not _pode_ver_chamado(usuario, chamado):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado nao encontrado")

    chamado.status = dados.status
    db.commit()
    db.refresh(chamado)
    return serializar_chamado(chamado)


@app.patch("/chamados-dados/{chamado_id}/editar")
def editar_chamado(
    chamado_id: int,
    dados: ChamadoEdicaoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Edita campos gerais do chamado. A acao corretiva pode ser preenchida por quem
    pode ver o chamado, a qualquer momento. Os demais campos (tipo, prioridade,
    descricao, cliente, colaborador) so podem ser corrigidos por quem abriu o
    chamado - serve pra corrigir um erro de preenchimento."""
    chamado = db.get(Chamado, chamado_id)
    if chamado is None or not _pode_ver_chamado(usuario, chamado):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado nao encontrado")

    campos = dados.model_dump(exclude_unset=True)

    if "acao_corretiva" in campos:
        valor = campos["acao_corretiva"]
        chamado.acao_corretiva = valor.strip() if valor else None

    campos_basicos = {"tipo", "prioridade", "descricao", "cliente_id", "colaborador_id"}
    if campos_basicos & campos.keys():
        pode_editar_basico = chamado.aberto_por_id == usuario.id
        if not pode_editar_basico:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Só quem abriu o chamado pode corrigir esses campos",
            )

        if "tipo" in campos:
            if campos["tipo"] not in CHAVES_TIPO_VALIDAS:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo invalido")
            chamado.tipo = campos["tipo"]
        if "prioridade" in campos:
            if campos["prioridade"] not in CHAVES_PRIORIDADE_VALIDAS:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Prioridade invalida")
            chamado.prioridade = campos["prioridade"]
        if "descricao" in campos:
            nova_descricao = (campos["descricao"] or "").strip()
            if not nova_descricao:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Descreva o chamado")
            chamado.descricao = nova_descricao
        if "cliente_id" in campos:
            if db.get(Cliente, campos["cliente_id"]) is None:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")
            chamado.cliente_id = campos["cliente_id"]
        if "colaborador_id" in campos:
            if campos["colaborador_id"] is not None and db.get(Colaborador, campos["colaborador_id"]) is None:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador invalido")
            chamado.colaborador_id = campos["colaborador_id"]

    db.commit()
    db.refresh(chamado)
    return serializar_chamado(chamado)


@app.post("/chamados-dados/{chamado_id}/acao-corretiva-arquivo")
def anexar_arquivo_acao_corretiva(
    chamado_id: int,
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    chamado = db.get(Chamado, chamado_id)
    if chamado is None or not _pode_ver_chamado(usuario, chamado):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado nao encontrado")

    extensao = Path(arquivo.filename).suffix.lower()
    if extensao not in EXTENSOES_PERMITIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Arquivo deve ser JPEG, PNG ou PDF")
    conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_ARQUIVO, "Arquivo maior que 10MB")

    if chamado.acao_corretiva_arquivo_path and os.path.exists(chamado.acao_corretiva_arquivo_path):
        os.remove(chamado.acao_corretiva_arquivo_path)

    pasta_chamado = Path("uploads/chamados") / str(chamado_id)
    pasta_chamado.mkdir(parents=True, exist_ok=True)
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    caminho_completo = pasta_chamado / nome_arquivo
    caminho_completo.write_bytes(conteudo)

    chamado.acao_corretiva_arquivo_path = str(caminho_completo)
    chamado.acao_corretiva_arquivo_nome_original = arquivo.filename
    db.commit()
    db.refresh(chamado)
    return serializar_chamado(chamado)


@app.get("/chamados-dados/{chamado_id}/acao-corretiva-arquivo")
def baixar_arquivo_acao_corretiva(
    chamado_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    chamado = db.get(Chamado, chamado_id)
    if chamado is None or not _pode_ver_chamado(usuario, chamado):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado nao encontrado")
    if not chamado.acao_corretiva_arquivo_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nenhum arquivo anexado")
    return FileResponse(chamado.acao_corretiva_arquivo_path, filename=chamado.acao_corretiva_arquivo_nome_original or "documento")


@app.delete("/chamados-dados/{chamado_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_chamado(
    chamado_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    chamado = db.get(Chamado, chamado_id)
    if chamado is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado nao encontrado")

    pode_excluir = chamado.aberto_por_id == usuario.id or tem_permissao(db, usuario, "excluir_registros")
    if not pode_excluir:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Só quem abriu o chamado (ou quem tem permissão de excluir registros) pode excluir",
        )

    db.delete(chamado)
    db.commit()


@app.post("/chamados-dados/{chamado_id}/finalizar")
def finalizar_chamado(
    chamado_id: int,
    dados: ChamadoFinalizar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    chamado = db.get(Chamado, chamado_id)
    if chamado is None or not _pode_ver_chamado(usuario, chamado):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado nao encontrado")
    if chamado.status == "finalizado":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chamado ja esta finalizado")

    if dados.pendencia and not (dados.pendencia_detalhe or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Descreva a pendencia")
    if dados.documento_enviado and not (dados.documento_detalhe or "").strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe qual documento foi enviado")

    chamado.status = "finalizado"
    chamado.finalizado_em = datetime.now(timezone.utc)
    chamado.finalizado_por_id = usuario.id
    chamado.confirmacao_vista = False
    chamado.fechamento_pendencia = dados.pendencia
    chamado.fechamento_pendencia_detalhe = (dados.pendencia_detalhe or "").strip() or None
    chamado.fechamento_documento_enviado = dados.documento_enviado
    chamado.fechamento_documento_detalhe = (dados.documento_detalhe or "").strip() or None
    chamado.fechamento_observacoes = (dados.observacoes or "").strip() or None

    db.commit()
    db.refresh(chamado)
    return serializar_chamado(chamado)


@app.post("/chamados-dados/{chamado_id}/confirmar")
def confirmar_chamado_finalizado(
    chamado_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    chamado = db.get(Chamado, chamado_id)
    if chamado is None or not _pode_ver_chamado(usuario, chamado):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado nao encontrado")
    if chamado.status != "finalizado":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Chamado ainda nao foi finalizado")

    chamado.confirmacao_vista = True
    db.commit()
    db.refresh(chamado)
    return serializar_chamado(chamado)


# Estrutura prevista para os proximos modulos:
#   /avisos-dados      -> mural de avisos entre escritorio e supervisores


@app.get("/asos-dados")
def listar_asos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("asos")),
):
    """Painel de controle de ASOs - o ASO mais recente de cada colaborador ativo, com status de vencimento."""
    subquery = (
        db.query(
            ColaboradorEvento.colaborador_id,
            func.max(ColaboradorEvento.data_fim).label("data_fim_max"),
        )
        .filter(ColaboradorEvento.tipo == "aso", ColaboradorEvento.data_fim.isnot(None))
        .group_by(ColaboradorEvento.colaborador_id)
        .subquery()
    )

    eventos = (
        db.query(ColaboradorEvento)
        .join(
            subquery,
            (ColaboradorEvento.colaborador_id == subquery.c.colaborador_id)
            & (ColaboradorEvento.data_fim == subquery.c.data_fim_max),
        )
        .filter(ColaboradorEvento.tipo == "aso")
        .all()
    )

    hoje = date.today()
    resultado = []
    for e in eventos:
        colaborador = db.get(Colaborador, e.colaborador_id)
        if colaborador is None or colaborador.status == "desligado":
            continue
        dias_restantes = (e.data_fim - hoje).days
        if dias_restantes < 0:
            situacao = "vencido"
        elif dias_restantes <= 7:
            situacao = "proximo"
        else:
            situacao = "ok"
        resultado.append(
            {
                "evento_id": e.id,
                "colaborador_id": colaborador.id,
                "colaborador_nome": colaborador.nome,
                "cargo": colaborador.cargo,
                "empresa_nome": colaborador.empresa.nome,
                "data_exame": e.data_inicio.isoformat() if e.data_inicio else None,
                "data_vencimento": e.data_fim.isoformat() if e.data_fim else None,
                "dias_restantes": dias_restantes,
                "situacao": situacao,
            }
        )

    resultado.sort(key=lambda x: x["dias_restantes"])
    return resultado


@app.post("/asos-dados/testar-email")
def testar_email_aso(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("asos")),
):
    """Dispara a checagem de ASOs e o envio do e-mail na hora, para teste."""
    try:
        resultado = verificar_e_enviar_alertas(db)
        return resultado
    except RuntimeError as erro:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro))


# ---------------------------------------------------------------------------
# Veiculos e manutencao
# ---------------------------------------------------------------------------

# Plano de manutencao de REFERENCIA para o Fiat Mobi 1.0, baseado em fontes
# publicas (nao e' o manual oficial do veiculo - sempre vale mais a cadencia
# oficial de 10.000 km / 12 meses prevista no manual do proprietario).
PLANO_MANUTENCAO_FIAT_MOBI = [
    {"item": "Troca de óleo do motor + filtro de óleo", "intervalo_km": 7500, "critico": False},
    {"item": "Filtro de cabine (ar-condicionado)", "intervalo_km": 15000, "critico": False},
    {"item": "Filtro de ar do motor", "intervalo_km": 20000, "critico": False},
    {"item": "Velas de ignição", "intervalo_km": 25000, "critico": False},
    {"item": "Fluido de freio", "intervalo_km": 24000, "critico": False},
    {"item": "Pastilhas de freio (verificar desgaste)", "intervalo_km": 30000, "critico": False},
    {"item": "Filtro de combustível", "intervalo_km": 30000, "critico": False},
    {"item": "Óleo do câmbio manual", "intervalo_km": 80000, "critico": False},
    {"item": "Correia dentada (crítico)", "intervalo_km": 60000, "critico": True},
]


def _calcular_plano_sugerido(km_atual: int, baseline_km: int = 0) -> list[dict]:
    """
    Calcula o proximo ponto de manutencao de cada item, a partir de uma
    base conhecida (o km da ultima manutencao PREVENTIVA registrada, ou
    0 se nunca houve nenhuma). Isso evita assumir, sem nenhuma evidencia,
    que intervalos anteriores foram cumpridos - se o carro esta em
    32.000 km e nunca teve manutencao registrada, um item com intervalo
    de 7.500 km ja esta vencido, nao "em dia".
    """
    itens = []
    for referencia in PLANO_MANUTENCAO_FIAT_MOBI:
        intervalo = referencia["intervalo_km"]
        proximo_km = baseline_km + intervalo
        km_restantes = proximo_km - km_atual
        margem_aviso = 3000 if referencia["critico"] else 1000
        if km_restantes <= 0:
            situacao = "vencido"
        elif km_restantes <= margem_aviso:
            situacao = "proximo"
        else:
            situacao = "ok"
        itens.append(
            {
                "item": referencia["item"],
                "intervalo_km": intervalo,
                "critico": referencia["critico"],
                "proximo_km": proximo_km,
                "km_restantes": km_restantes,
                "situacao": situacao,
            }
        )
    itens.sort(key=lambda x: x["km_restantes"])
    return itens


def serializar_veiculo(v: Veiculo, db: Session | None = None, incluir_plano: bool = False) -> dict:
    dados = {
        "id": v.id,
        "placa": v.placa,
        "modelo": v.modelo,
        "ano": v.ano,
        "apelido": v.apelido,
        "km_atual": v.km_atual,
        "ativo": v.ativo,
    }
    if incluir_plano:
        baseline_km = 0
        if db is not None:
            ultima_preventiva = (
                db.query(ManutencaoVeiculo)
                .filter_by(veiculo_id=v.id, tipo="preventiva")
                .order_by(ManutencaoVeiculo.km.desc())
                .first()
            )
            if ultima_preventiva is not None:
                baseline_km = ultima_preventiva.km
        dados["plano_sugerido"] = _calcular_plano_sugerido(v.km_atual, baseline_km)
    return dados


def serializar_manutencao(m: ManutencaoVeiculo) -> dict:
    return {
        "id": m.id,
        "veiculo_id": m.veiculo_id,
        "tipo": m.tipo,
        "data": m.data.isoformat(),
        "km": m.km,
        "descricao": m.descricao,
        "custo": m.custo,
        "registrado_por": m.registrado_por.nome,
        "criado_em": m.criado_em.isoformat(),
    }


@app.get("/veiculos-dados")
def listar_veiculos(
    incluir_inativos: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    query = db.query(Veiculo)
    if not incluir_inativos:
        query = query.filter(Veiculo.ativo.is_(True))
    veiculos = query.order_by(Veiculo.placa).all()
    return [serializar_veiculo(v) for v in veiculos]


@app.post("/veiculos-dados", status_code=status.HTTP_201_CREATED)
def criar_veiculo(
    dados: VeiculoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    placa = dados.placa.strip().upper()
    if not placa:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a placa")
    if db.query(Veiculo).filter_by(placa=placa).first() is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Já existe um veículo com essa placa")

    veiculo = Veiculo(
        placa=placa,
        modelo=dados.modelo.strip(),
        ano=dados.ano,
        apelido=dados.apelido.strip() if dados.apelido else None,
        km_atual=dados.km_atual,
    )
    db.add(veiculo)
    db.commit()
    db.refresh(veiculo)
    return serializar_veiculo(veiculo)


@app.get("/veiculos-dados/{veiculo_id}")
def detalhe_veiculo(
    veiculo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    veiculo = db.get(Veiculo, veiculo_id)
    if veiculo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Veículo não encontrado")
    return serializar_veiculo(veiculo, db=db, incluir_plano=True)


@app.patch("/veiculos-dados/{veiculo_id}")
def editar_veiculo(
    veiculo_id: int,
    dados: VeiculoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    veiculo = db.get(Veiculo, veiculo_id)
    if veiculo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Veículo não encontrado")

    campos = dados.model_dump(exclude_unset=True)

    if "placa" in campos:
        nova_placa = (campos["placa"] or "").strip().upper()
        if not nova_placa:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Placa não pode ficar vazia")
        conflito = db.query(Veiculo).filter(Veiculo.placa == nova_placa, Veiculo.id != veiculo_id).first()
        if conflito is not None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Já existe um veículo com essa placa")
        veiculo.placa = nova_placa
    if "modelo" in campos:
        veiculo.modelo = campos["modelo"].strip() if campos["modelo"] else veiculo.modelo
    if "ano" in campos:
        veiculo.ano = campos["ano"]
    if "apelido" in campos:
        veiculo.apelido = campos["apelido"].strip() if campos["apelido"] else None
    if "km_atual" in campos:
        if campos["km_atual"] is not None and campos["km_atual"] < 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Quilometragem não pode ser negativa")
        veiculo.km_atual = campos["km_atual"]
    if "ativo" in campos:
        veiculo.ativo = campos["ativo"]

    db.commit()
    db.refresh(veiculo)
    return serializar_veiculo(veiculo, db=db, incluir_plano=True)


@app.delete("/veiculos-dados/{veiculo_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_veiculo(
    veiculo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    veiculo = db.get(Veiculo, veiculo_id)
    if veiculo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Veículo não encontrado")
    db.delete(veiculo)
    db.commit()


@app.get("/veiculos-dados/{veiculo_id}/manutencoes")
def listar_manutencoes(
    veiculo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    manutencoes = (
        db.query(ManutencaoVeiculo)
        .filter(ManutencaoVeiculo.veiculo_id == veiculo_id)
        .order_by(ManutencaoVeiculo.data.desc())
        .all()
    )
    return [serializar_manutencao(m) for m in manutencoes]


@app.post("/veiculos-dados/{veiculo_id}/manutencoes", status_code=status.HTTP_201_CREATED)
def criar_manutencao(
    veiculo_id: int,
    dados: ManutencaoVeiculoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    veiculo = db.get(Veiculo, veiculo_id)
    if veiculo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Veículo não encontrado")

    if dados.tipo not in ("preventiva", "corretiva"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo deve ser preventiva ou corretiva")

    descricao = dados.descricao.strip()
    if not descricao:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Descreva a manutenção realizada")

    manutencao = ManutencaoVeiculo(
        veiculo_id=veiculo_id,
        tipo=dados.tipo,
        data=date.fromisoformat(dados.data),
        km=dados.km,
        descricao=descricao,
        custo=dados.custo,
        registrado_por_id=usuario.id,
    )
    db.add(manutencao)

    # atualiza o km do veiculo se a manutencao registrada for mais recente (km maior)
    if dados.km > veiculo.km_atual:
        veiculo.km_atual = dados.km

    db.commit()
    db.refresh(manutencao)
    return serializar_manutencao(manutencao)


@app.patch("/veiculos-dados/manutencoes/{manutencao_id}")
def editar_manutencao(
    manutencao_id: int,
    dados: ManutencaoVeiculoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    manutencao = db.get(ManutencaoVeiculo, manutencao_id)
    if manutencao is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registro não encontrado")

    campos = dados.model_dump(exclude_unset=True)

    if "tipo" in campos:
        if campos["tipo"] not in ("preventiva", "corretiva"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo deve ser preventiva ou corretiva")
        manutencao.tipo = campos["tipo"]
    if "data" in campos:
        manutencao.data = date.fromisoformat(campos["data"])
    if "km" in campos:
        manutencao.km = campos["km"]
    if "descricao" in campos:
        descricao = (campos["descricao"] or "").strip()
        if not descricao:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Descrição não pode ficar vazia")
        manutencao.descricao = descricao
    if "custo" in campos:
        manutencao.custo = campos["custo"]

    db.commit()
    db.refresh(manutencao)
    return serializar_manutencao(manutencao)


@app.delete("/veiculos-dados/manutencoes/{manutencao_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_manutencao(
    manutencao_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("veiculos")),
):
    manutencao = db.get(ManutencaoVeiculo, manutencao_id)
    if manutencao is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registro não encontrado")
    db.delete(manutencao)
    db.commit()


@app.get("/minhas-permissoes")
def minhas_permissoes(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Devolve, pro usuario logado, se ele tem acesso a cada modulo restrito -
    usado pelo frontend pra decidir quais itens de menu mostrar de verdade,
    respeitando os overrides configurados em Permissoes (nao so o papel)."""
    permissoes = {m["chave"]: tem_permissao(db, usuario, m["chave"]) for m in MODULOS_PERMISSAO}
    permissoes["gerencia"] = eh_gerencia(usuario)
    return permissoes


# ---------------------------------------------------------------------------
# Administracao de permissoes (so super_admin: Caroline e Sidnei)
# ---------------------------------------------------------------------------

@app.get("/admin/permissoes")
def listar_permissoes(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_super_admin),
):
    usuarios = db.query(Usuario).filter_by(ativo=True).order_by(Usuario.nome).all()
    overrides = {(o.usuario_id, o.modulo): o.habilitado for o in db.query(UsuarioPermissao).all()}

    linhas = []
    for u in usuarios:
        permissoes = {}
        for modulo_info in MODULOS_PERMISSAO:
            chave = modulo_info["chave"]
            tem_override = (u.id, chave) in overrides
            efetivo = tem_permissao(db, u, chave)
            permissoes[chave] = {"efetivo": efetivo, "tem_override": tem_override}
        linhas.append(
            {
                "usuario_id": u.id,
                "nome": u.nome,
                "email": u.email,
                "papel": u.papel,
                "super_admin": u.super_admin,
                "permissoes": permissoes,
            }
        )

    return {"modulos": MODULOS_PERMISSAO, "usuarios": linhas}


@app.put("/admin/permissoes/{usuario_id}/{modulo}")
def definir_permissao(
    usuario_id: int,
    modulo: str,
    dados: PermissaoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_super_admin),
):
    if modulo not in CHAVES_MODULOS_VALIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Modulo invalido")

    alvo = db.get(Usuario, usuario_id)
    if alvo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario nao encontrado")

    habilitado = dados.habilitado

    override = db.query(UsuarioPermissao).filter_by(usuario_id=usuario_id, modulo=modulo).first()
    if override is None:
        override = UsuarioPermissao(
            usuario_id=usuario_id, modulo=modulo, habilitado=habilitado, atualizado_por_id=usuario.id
        )
        db.add(override)
    else:
        override.habilitado = habilitado
        override.atualizado_por_id = usuario.id

    db.commit()
    return {"usuario_id": usuario_id, "modulo": modulo, "habilitado": habilitado}


@app.delete("/admin/permissoes/{usuario_id}/{modulo}")
def resetar_permissao(
    usuario_id: int,
    modulo: str,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_super_admin),
):
    """Remove o override, voltando o usuario para a regra padrao do modulo."""
    override = db.query(UsuarioPermissao).filter_by(usuario_id=usuario_id, modulo=modulo).first()
    if override is not None:
        db.delete(override)
        db.commit()
    return {"usuario_id": usuario_id, "modulo": modulo, "resetado": True}


@app.patch("/admin/usuarios/{usuario_id}/acesso")
def redefinir_acesso_usuario(
    usuario_id: int,
    dados: UsuarioAcessoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_super_admin),
):
    """Redefine o e-mail de login e/ou a senha de um usuario. So super_admin."""
    alvo = db.get(Usuario, usuario_id)
    if alvo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario nao encontrado")

    if not dados.nome and not dados.email and not dados.nova_senha:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe um novo nome, e-mail ou senha")

    if dados.nome:
        novo_nome = dados.nome.strip()
        if not novo_nome:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nome nao pode ficar vazio")
        alvo.nome = novo_nome

    if dados.email:
        novo_email = dados.email.strip().lower()
        conflito = db.query(Usuario).filter(Usuario.email == novo_email, Usuario.id != usuario_id).first()
        if conflito is not None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Já existe um usuário com esse e-mail")
        alvo.email = novo_email

    if dados.nova_senha:
        _validar_nova_senha(dados.nova_senha, dados.confirmar_senha)
        _gravar_nova_senha(db, alvo, dados.nova_senha)

    db.commit()
    return {"id": alvo.id, "nome": alvo.nome, "email": alvo.email, "senha_alterada": bool(dados.nova_senha)}


@app.post("/admin/usuarios/{usuario_id}/link-redefinicao", status_code=status.HTTP_201_CREATED)
def gerar_link_redefinicao_senha(
    usuario_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_super_admin),
):
    """Gera um link de uso unico pra pessoa criar uma senha nova sem saber a antiga.
    Devolve o token so desta vez (no banco fica apenas o hash); a tela monta o link.
    Links anteriores ainda nao usados desse usuario deixam de valer."""
    alvo = db.get(Usuario, usuario_id)
    if alvo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuário não encontrado.")
    if not alvo.ativo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Este usuário está inativo. Reative-o antes de gerar o link.")

    agora = datetime.now(timezone.utc)
    db.query(RedefinicaoSenha).filter(
        RedefinicaoSenha.usuario_id == alvo.id,
        RedefinicaoSenha.usado_em.is_(None),
        RedefinicaoSenha.invalidado_em.is_(None),
    ).update({RedefinicaoSenha.invalidado_em: agora}, synchronize_session=False)

    token = secrets.token_urlsafe(32)
    redefinicao = RedefinicaoSenha(
        usuario_id=alvo.id,
        token_hash=_hash_token_redefinicao(token),
        criado_por_id=usuario.id,
        criado_em=agora,
        expira_em=agora + REDEFINICAO_SENHA_VALIDADE,
    )
    db.add(redefinicao)
    db.commit()
    return {"token": token, "nome": alvo.nome, "expira_em": redefinicao.expira_em.isoformat()}


# ---------------------------------------------------------------------------
# Relatorio gerencial
# ---------------------------------------------------------------------------

@app.get("/relatorios-dados")
def relatorio_gerencial(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje

    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    filtro_criado = func.date(Chamado.criado_em).between(inicio, fim)
    filtro_finalizado = func.date(Chamado.finalizado_em).between(inicio, fim)

    # ---------- Chamados ----------
    total_abertos = db.query(Chamado).filter(filtro_criado).count()
    total_finalizados = db.query(Chamado).filter(filtro_finalizado).count()

    por_tipo_query = (
        db.query(Chamado.tipo, func.count(Chamado.id))
        .filter(filtro_criado)
        .group_by(Chamado.tipo)
        .order_by(func.count(Chamado.id).desc())
        .all()
    )
    labels_tipo = {t["chave"]: t["label"] for t in TIPOS_CHAMADO}
    chamados_por_tipo = [{"tipo": labels_tipo.get(t, t), "total": n} for t, n in por_tipo_query]

    por_prioridade_query = (
        db.query(Chamado.prioridade, func.count(Chamado.id))
        .filter(filtro_criado)
        .group_by(Chamado.prioridade)
        .all()
    )
    labels_prioridade = {p["chave"]: p["label"] for p in PRIORIDADES_CHAMADO}
    chamados_por_prioridade = [
        {"prioridade": labels_prioridade.get(p, p), "total": n} for p, n in por_prioridade_query
    ]

    tempo_medio_query = (
        db.query(func.avg(func.extract("epoch", Chamado.finalizado_em - Chamado.criado_em)))
        .filter(filtro_finalizado)
        .scalar()
    )
    tempo_medio_horas = round(tempo_medio_query / 3600, 1) if tempo_medio_query else None

    top_clientes_query = (
        db.query(Cliente.nome, func.count(Chamado.id).label("total"))
        .join(Chamado, Chamado.cliente_id == Cliente.id)
        .filter(filtro_criado)
        .group_by(Cliente.nome)
        .order_by(func.count(Chamado.id).desc())
        .limit(5)
        .all()
    )
    top_clientes = [{"cliente": nome, "total": total} for nome, total in top_clientes_query]

    top_supervisores_query = (
        db.query(Usuario.nome, func.count(Chamado.id).label("total"))
        .join(Chamado, Chamado.responsavel_id == Usuario.id)
        .filter(filtro_finalizado)
        .group_by(Usuario.nome)
        .order_by(func.count(Chamado.id).desc())
        .limit(5)
        .all()
    )
    top_supervisores = [{"supervisor": nome, "total": total} for nome, total in top_supervisores_query]

    # ---------- Colaboradores ----------
    total_colaboradores_ativos = db.query(Colaborador).filter(Colaborador.status != "desligado", Colaborador.eh_posto_vago.is_(False)).count()
    admissoes_periodo = (
        db.query(Colaborador).filter(Colaborador.data_admissao.between(inicio, fim), Colaborador.eh_posto_vago.is_(False)).count()
    )
    faltas_periodo = (
        db.query(ColaboradorEvento)
        .filter(ColaboradorEvento.tipo == "falta", ColaboradorEvento.data_inicio.between(inicio, fim))
        .count()
    )
    advertencias_periodo = (
        db.query(ColaboradorEvento)
        .filter(ColaboradorEvento.tipo == "advertencia", func.date(ColaboradorEvento.criado_em).between(inicio, fim))
        .count()
    )

    hoje_real = date.today()
    subquery_aso = (
        db.query(
            ColaboradorEvento.colaborador_id,
            func.max(ColaboradorEvento.data_fim).label("data_fim_max"),
        )
        .filter(ColaboradorEvento.tipo == "aso", ColaboradorEvento.data_fim.isnot(None))
        .group_by(ColaboradorEvento.colaborador_id)
        .subquery()
    )
    asos_vencidos_atual = (
        db.query(ColaboradorEvento)
        .join(
            subquery_aso,
            (ColaboradorEvento.colaborador_id == subquery_aso.c.colaborador_id)
            & (ColaboradorEvento.data_fim == subquery_aso.c.data_fim_max),
        )
        .filter(ColaboradorEvento.tipo == "aso", ColaboradorEvento.data_fim < hoje_real)
        .count()
    )

    # ---------- Veiculos ----------
    manutencoes_periodo_query = (
        db.query(ManutencaoVeiculo.tipo, func.count(ManutencaoVeiculo.id), func.sum(ManutencaoVeiculo.custo))
        .filter(ManutencaoVeiculo.data.between(inicio, fim))
        .group_by(ManutencaoVeiculo.tipo)
        .all()
    )
    manutencoes_por_tipo = [
        {"tipo": "Preventiva" if t == "preventiva" else "Corretiva", "total": n, "custo": float(c) if c else 0.0}
        for t, n, c in manutencoes_periodo_query
    ]
    custo_total_periodo = sum(m["custo"] for m in manutencoes_por_tipo)

    custo_por_veiculo_query = (
        db.query(Veiculo.placa, Veiculo.apelido, func.count(ManutencaoVeiculo.id), func.sum(ManutencaoVeiculo.custo))
        .join(ManutencaoVeiculo, ManutencaoVeiculo.veiculo_id == Veiculo.id)
        .filter(ManutencaoVeiculo.data.between(inicio, fim))
        .group_by(Veiculo.placa, Veiculo.apelido)
        .all()
    )
    custo_por_veiculo = [
        {
            "veiculo": apelido or placa,
            "total_manutencoes": n,
            "custo": float(c) if c else 0.0,
        }
        for placa, apelido, n, c in custo_por_veiculo_query
    ]

    # ---------- Clientes ----------
    total_clientes_ativos = db.query(Cliente).filter(Cliente.ativo.is_(True)).count()
    novos_clientes_periodo = db.query(Cliente).filter(func.date(Cliente.criado_em).between(inicio, fim)).count()

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "chamados": {
            "total_abertos": total_abertos,
            "total_finalizados": total_finalizados,
            "tempo_medio_horas": tempo_medio_horas,
            "por_tipo": chamados_por_tipo,
            "por_prioridade": chamados_por_prioridade,
            "top_clientes": top_clientes,
            "top_supervisores": top_supervisores,
        },
        "colaboradores": {
            "total_ativos": total_colaboradores_ativos,
            "admissoes_periodo": admissoes_periodo,
            "faltas_periodo": faltas_periodo,
            "advertencias_periodo": advertencias_periodo,
            "asos_vencidos_atual": asos_vencidos_atual,
        },
        "veiculos": {
            "custo_total_periodo": custo_total_periodo,
            "manutencoes_por_tipo": manutencoes_por_tipo,
            "custo_por_veiculo": custo_por_veiculo,
        },
        "clientes": {
            "total_ativos": total_clientes_ativos,
            "novos_periodo": novos_clientes_periodo,
        },
    }


@app.get("/relatorios-dados/cliente/{cliente_id}")
def relatorio_por_cliente(
    cliente_id: int,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    cliente = db.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado")

    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    chamados_periodo = (
        db.query(Chamado)
        .filter(Chamado.cliente_id == cliente_id, func.date(Chamado.criado_em).between(inicio, fim))
        .order_by(Chamado.criado_em.desc())
        .all()
    )

    labels_tipo = {t["chave"]: t["label"] for t in TIPOS_CHAMADO}
    labels_prioridade = {p["chave"]: p["label"] for p in PRIORIDADES_CHAMADO}
    labels_status = {s["chave"]: s["label"] for s in STATUS_CHAMADO}

    contagem_tipo: dict[str, int] = {}
    contagem_status: dict[str, int] = {}
    contagem_prioridade: dict[str, int] = {}
    for c in chamados_periodo:
        contagem_tipo[c.tipo] = contagem_tipo.get(c.tipo, 0) + 1
        contagem_status[c.status] = contagem_status.get(c.status, 0) + 1
        contagem_prioridade[c.prioridade] = contagem_prioridade.get(c.prioridade, 0) + 1

    finalizados = [c for c in chamados_periodo if c.status == "finalizado" and c.finalizado_em is not None]
    if finalizados:
        soma_horas = sum((c.finalizado_em - c.criado_em).total_seconds() for c in finalizados) / 3600
        tempo_medio_horas = round(soma_horas / len(finalizados), 1)
    else:
        tempo_medio_horas = None

    horarios = (
        db.query(HorarioServico)
        .filter(HorarioServico.cliente_id == cliente_id, _vinculo_vigente())
        .all()
    )
    quem_atende = sorted({h.colaborador.nome for h in horarios})

    return {
        "cliente": {"id": cliente.id, "nome": cliente.nome, "empresa_nome": cliente.empresa.nome},
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_chamados": len(chamados_periodo),
        "tempo_medio_horas": tempo_medio_horas,
        "por_tipo": [{"tipo": labels_tipo.get(k, k), "total": v} for k, v in contagem_tipo.items()],
        "por_status": [{"status": labels_status.get(k, k), "total": v} for k, v in contagem_status.items()],
        "por_prioridade": [{"prioridade": labels_prioridade.get(k, k), "total": v} for k, v in contagem_prioridade.items()],
        "quem_atende": quem_atende,
        "chamados": [
            {
                "data": c.criado_em.date().isoformat(),
                "tipo": labels_tipo.get(c.tipo, c.tipo),
                "prioridade": labels_prioridade.get(c.prioridade, c.prioridade),
                "status": labels_status.get(c.status, c.status),
                "responsavel": c.responsavel.nome if c.responsavel else "—",
                "descricao": c.descricao,
            }
            for c in chamados_periodo
        ],
    }


@app.get("/relatorios-dados/colaborador/{colaborador_id}")
def relatorio_por_colaborador(
    colaborador_id: int,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    colaborador = db.get(Colaborador, colaborador_id)
    if colaborador is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Colaborador não encontrado")

    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    data_referencia = func.coalesce(ColaboradorEvento.data_inicio, func.date(ColaboradorEvento.criado_em))
    eventos = (
        db.query(ColaboradorEvento)
        .filter(ColaboradorEvento.colaborador_id == colaborador_id, data_referencia.between(inicio, fim))
        .order_by(ColaboradorEvento.criado_em.desc())
        .all()
    )

    labels_tipo = {t["chave"]: t["label"] for t in TIPOS_EVENTO_COLABORADOR}
    contagem_tipo: dict[str, int] = {}
    for e in eventos:
        contagem_tipo[e.tipo] = contagem_tipo.get(e.tipo, 0) + 1

    return {
        "colaborador": {
            "id": colaborador.id,
            "nome": colaborador.nome,
            "cargo": colaborador.cargo,
            "empresa_nome": colaborador.empresa.nome,
            "status": colaborador.status,
        },
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_eventos": len(eventos),
        "por_tipo": [{"tipo": labels_tipo.get(k, k), "total": v} for k, v in contagem_tipo.items()],
        "eventos": [
            {
                "data": (e.data_inicio.isoformat() if e.data_inicio else e.criado_em.date().isoformat()),
                "tipo": labels_tipo.get(e.tipo, e.tipo),
                "descricao": e.descricao or "—",
                "registrado_por": e.registrado_por.nome,
            }
            for e in eventos
        ],
    }


# Listagem de colaboradores ativos (aba "Por Colaborador" sem colaborador
# escolhido): nome, empresa, cargo, cliente e data de admissao, com filtros
# e exportacao em Excel. So entra status "ativo" (afastado/desligado e o
# POSTO VAGO ficam de fora).

FAIXAS_TEMPO_CASA = [
    {"chave": "experiencia", "label": "Em experiência (até 90 dias)"},
    {"chave": "ate_1_ano", "label": "Até 1 ano"},
    {"chave": "1_a_5_anos", "label": "De 1 a 5 anos"},
    {"chave": "mais_5_anos", "label": "Mais de 5 anos"},
    {"chave": "sem_data", "label": "Sem data de admissão"},
]


def _subtrair_anos(dia: date, anos: int) -> date:
    try:
        return dia.replace(year=dia.year - anos)
    except ValueError:  # 29/02 em ano nao bissexto
        return dia.replace(year=dia.year - anos, day=28)


def _texto_tempo_de_casa(admissao: date | None, hoje: date) -> str:
    if admissao is None:
        return "—"
    if admissao > hoje:
        return "Admissão futura"
    anos = _calcular_anos_completos(admissao, hoje)
    meses = (hoje.year - admissao.year) * 12 + (hoje.month - admissao.month)
    if hoje.day < admissao.day:
        meses -= 1
    meses_resto = meses - anos * 12
    if anos == 0 and meses == 0:
        dias = (hoje - admissao).days
        return f"{dias} dia{'s' if dias != 1 else ''}"
    partes = []
    if anos:
        partes.append(f"{anos} ano{'s' if anos != 1 else ''}")
    if meses_resto:
        partes.append(f"{meses_resto} {'meses' if meses_resto != 1 else 'mês'}")
    return " e ".join(partes)


def _consultar_colaboradores_ativos(
    db: Session,
    usuario: Usuario,
    empresa_id: int | None,
    cliente_id: int | None,
    supervisor_id: int | None,
    cargo: str | None,
    admissao_inicio: str | None,
    admissao_fim: str | None,
    tempo_casa: str | None,
    busca: str | None,
    ordenar: str | None,
) -> list[Colaborador]:
    hoje = hoje_brasilia()
    query = _filtrar_colaboradores_da_carteira(db.query(Colaborador), usuario).filter(
        Colaborador.status == "ativo", Colaborador.eh_posto_vago.is_(False)
    )
    if empresa_id:
        query = query.filter(Colaborador.empresa_id == empresa_id)
    if cliente_id:
        query = query.filter(Colaborador.cliente_id == cliente_id)
    if supervisor_id:
        query = query.filter(Colaborador.supervisor_id == supervisor_id)
    if cargo:
        query = query.filter(Colaborador.cargo == cargo)
    try:
        inicio = date.fromisoformat(admissao_inicio) if admissao_inicio else None
        fim = date.fromisoformat(admissao_fim) if admissao_fim else None
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data de admissão inválida.")
    if inicio and fim and inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A data inicial de admissão não pode ser depois da final.")
    if inicio:
        query = query.filter(Colaborador.data_admissao >= inicio)
    if fim:
        query = query.filter(Colaborador.data_admissao <= fim)
    if tempo_casa == "experiencia":
        query = query.filter(Colaborador.data_admissao > hoje - timedelta(days=90))
    elif tempo_casa == "ate_1_ano":
        query = query.filter(Colaborador.data_admissao > _subtrair_anos(hoje, 1))
    elif tempo_casa == "1_a_5_anos":
        query = query.filter(
            Colaborador.data_admissao <= _subtrair_anos(hoje, 1),
            Colaborador.data_admissao > _subtrair_anos(hoje, 5),
        )
    elif tempo_casa == "mais_5_anos":
        query = query.filter(Colaborador.data_admissao <= _subtrair_anos(hoje, 5))
    elif tempo_casa == "sem_data":
        query = query.filter(Colaborador.data_admissao.is_(None))
    if busca and busca.strip():
        termo = f"%{busca.strip()}%"
        query = query.filter(or_(Colaborador.nome.ilike(termo), Colaborador.registro.ilike(termo)))

    if ordenar == "admissao_antiga":
        query = query.order_by(Colaborador.data_admissao.asc().nulls_last(), Colaborador.nome.asc())
    elif ordenar == "admissao_recente":
        query = query.order_by(Colaborador.data_admissao.desc().nulls_last(), Colaborador.nome.asc())
    elif ordenar == "empresa":
        query = query.join(Empresa, Colaborador.empresa_id == Empresa.id).order_by(Empresa.nome.asc(), Colaborador.nome.asc())
    else:
        query = query.order_by(Colaborador.nome.asc())
    return query.all()


def serializar_colaborador_ativo_relatorio(c: Colaborador, hoje: date) -> dict:
    return {
        "id": c.id,
        "registro": c.registro,
        "nome": c.nome,
        "empresa_nome": c.empresa.nome if c.empresa else None,
        "cargo": c.cargo,
        "cliente_nome": c.cliente.nome if c.cliente else None,
        "supervisor_nome": c.supervisor.nome if c.supervisor else None,
        "data_admissao": c.data_admissao.isoformat() if c.data_admissao else None,
        "tempo_de_casa": _texto_tempo_de_casa(c.data_admissao, hoje),
    }


@app.get("/relatorios-dados/colaboradores-ativos")
def relatorio_colaboradores_ativos(
    empresa_id: int | None = None,
    cliente_id: int | None = None,
    supervisor_id: int | None = None,
    cargo: str | None = None,
    admissao_inicio: str | None = None,
    admissao_fim: str | None = None,
    tempo_casa: str | None = None,
    busca: str | None = None,
    ordenar: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    hoje = hoje_brasilia()
    colaboradores = _consultar_colaboradores_ativos(
        db, usuario, empresa_id, cliente_id, supervisor_id, cargo,
        admissao_inicio, admissao_fim, tempo_casa, busca, ordenar,
    )
    por_empresa: dict[str, int] = {}
    for c in colaboradores:
        nome_empresa = c.empresa.nome if c.empresa else "—"
        por_empresa[nome_empresa] = por_empresa.get(nome_empresa, 0) + 1

    cargos = (
        _filtrar_colaboradores_da_carteira(db.query(Colaborador.cargo), usuario)
        .filter(Colaborador.status == "ativo", Colaborador.eh_posto_vago.is_(False), Colaborador.cargo.isnot(None), Colaborador.cargo != "")
        .distinct()
        .order_by(Colaborador.cargo.asc())
        .all()
    )
    return {
        "total": len(colaboradores),
        "sem_data_admissao": sum(1 for c in colaboradores if c.data_admissao is None),
        "admitidos_ultimos_90_dias": sum(
            1 for c in colaboradores if c.data_admissao and c.data_admissao > hoje - timedelta(days=90)
        ),
        "por_empresa": [{"empresa": k, "total": v} for k, v in sorted(por_empresa.items())],
        "cargos": [c[0] for c in cargos],
        "faixas_tempo_casa": FAIXAS_TEMPO_CASA,
        "colaboradores": [serializar_colaborador_ativo_relatorio(c, hoje) for c in colaboradores],
    }


@app.get("/relatorios-dados/colaboradores-ativos/exportar-excel")
def exportar_colaboradores_ativos_excel(
    empresa_id: int | None = None,
    cliente_id: int | None = None,
    supervisor_id: int | None = None,
    cargo: str | None = None,
    admissao_inicio: str | None = None,
    admissao_fim: str | None = None,
    tempo_casa: str | None = None,
    busca: str | None = None,
    ordenar: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    """Mesma listagem da tela (mesmos filtros e ordem) em .xlsx."""
    hoje = hoje_brasilia()
    colaboradores = _consultar_colaboradores_ativos(
        db, usuario, empresa_id, cliente_id, supervisor_id, cargo,
        admissao_inicio, admissao_fim, tempo_casa, busca, ordenar,
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Colaboradores ativos"

    cabecalhos = ["Registro", "Nome", "Empresa", "Cargo", "Cliente", "Supervisor", "Data de admissão", "Tempo de casa"]
    larguras = [11, 40, 14, 26, 34, 24, 17, 18]
    fonte_cabecalho = Font(name="Calibri", size=11, bold=True)
    for col_idx, titulo in enumerate(cabecalhos, start=1):
        celula = ws.cell(row=1, column=col_idx, value=titulo)
        celula.font = fonte_cabecalho
        celula.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col_idx)].width = larguras[col_idx - 1]

    for linha_idx, c in enumerate(colaboradores, start=2):
        valores = [
            c.registro,
            c.nome,
            c.empresa.nome if c.empresa else None,
            c.cargo,
            c.cliente.nome if c.cliente else None,
            c.supervisor.nome if c.supervisor else None,
            c.data_admissao,
            _texto_tempo_de_casa(c.data_admissao, hoje) if c.data_admissao else None,
        ]
        for col_idx, valor in enumerate(valores, start=1):
            celula = ws.cell(row=linha_idx, column=col_idx, value=valor)
            if col_idx == 7 and valor is not None:
                celula.number_format = "dd/mm/yyyy"
                celula.alignment = Alignment(horizontal="center")

    ws.freeze_panes = "A2"
    if colaboradores:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cabecalhos))}{len(colaboradores) + 1}"

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    nome_arquivo = f"colaboradores-ativos-{hoje.isoformat()}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'},
    )


# ---------------------------------------------------------------------------
# Custos diarios (reembolso de despesas dos supervisores)
# ---------------------------------------------------------------------------

@app.get("/custos-diarios-dados-tipos")
def tipos_custo_diario(usuario: Usuario = Depends(usuario_atual)):
    return {"tipos": TIPOS_CUSTO_DIARIO, "status_diaria": STATUS_DIARIA}


@app.get("/freelancers-dados")
def listar_freelancers(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Freelancers/terceirizados ja cadastrados (nome + pix), pra busca em
    'Quem cobriu' - nao sao Colaboradores, ficam num cadastro separado."""
    freelancers = db.query(Freelancer).order_by(Freelancer.nome.asc()).all()
    return [{"id": f.id, "nome": f.nome, "chave_pix": f.chave_pix} for f in freelancers]


def serializar_custo(c: CustoDiario) -> dict:
    return {
        "id": c.id,
        "usuario_id": c.usuario_id,
        "usuario_nome": c.usuario.nome,
        "tipo": c.tipo,
        "valor": c.valor,
        "data": c.data.isoformat(),
        "descricao": c.descricao,
        "nome_beneficiario": c.nome_beneficiario,
        "chave_pix": c.chave_pix,
        "colaborador_id": c.colaborador_id,
        "colaborador_nome": c.colaborador.nome if c.colaborador else None,
        "status_diaria": c.status_diaria,
        "status_diaria_label": next((s["label"] for s in STATUS_DIARIA if s["chave"] == c.status_diaria), None),
        "cliente_id": c.cliente_id,
        "cliente_nome": c.cliente.nome if c.cliente else None,
        "cobertura_colaborador_id": c.cobertura_colaborador_id,
        "cobertura_colaborador_nome": c.cobertura_colaborador.nome if c.cobertura_colaborador else None,
        "freelancer_id": c.freelancer_id,
        "freelancer_nome": c.freelancer.nome if c.freelancer else None,
        "tem_comprovante": c.comprovante_path is not None,
        "comprovante_nome_original": c.comprovante_nome_original,
        "anexos": [
            {"id": a.id, "nome_original": a.arquivo_nome_original, "criado_em": a.criado_em.isoformat()}
            for a in c.anexos
        ],
        "reembolsado": c.reembolsado,
        "criado_em": c.criado_em.isoformat(),
    }


@app.get("/custos-diarios-dados")
def listar_custos_diarios(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Supervisor comum ve so os proprios custos; escritorio ve de todo mundo."""
    query = db.query(CustoDiario)
    if usuario.papel != "escritorio":
        query = query.filter(CustoDiario.usuario_id == usuario.id)
    if data_inicio:
        query = query.filter(CustoDiario.data >= date.fromisoformat(data_inicio))
    if data_fim:
        query = query.filter(CustoDiario.data <= date.fromisoformat(data_fim))
    custos = query.order_by(CustoDiario.data.desc(), CustoDiario.criado_em.desc()).all()
    return [serializar_custo(c) for c in custos]


@app.post("/custos-diarios-dados", status_code=status.HTTP_201_CREATED)
def criar_custo_diario(
    tipo: str = Form(...),
    valor: float = Form(...),
    data_custo: str = Form(...),
    descricao: str | None = Form(None),
    nome_beneficiario: str | None = Form(None),
    chave_pix: str | None = Form(None),
    colaborador_id: int | None = Form(None),
    status_diaria: str | None = Form(None),
    cliente_id: int | None = Form(None),
    cobertura_colaborador_id: int | None = Form(None),
    freelancer_id: int | None = Form(None),
    comprovantes: list[UploadFile] = File([]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    if tipo not in CHAVES_TIPO_CUSTO_VALIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de custo invalido")
    if valor <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O valor deve ser maior que zero")
    _validar_tamanho_chave_pix(chave_pix)

    if colaborador_id is not None and db.get(Colaborador, colaborador_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador invalido")
    if status_diaria is not None and status_diaria not in CHAVES_STATUS_DIARIA_VALIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status invalido")
    if cliente_id is not None and db.get(Cliente, cliente_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")
    if (
        tipo == "diaria"
        and cobertura_colaborador_id is None
        and freelancer_id is None
        and not (nome_beneficiario or "").strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe quem foi cobrir (escolha da lista, ou digite o nome se for freelancer/terceirizado)",
        )

    cobertura = None
    if cobertura_colaborador_id is not None:
        cobertura = db.get(Colaborador, cobertura_colaborador_id)
        if cobertura is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador de cobertura invalido")
        # pra diaria, quem recebe o reembolso e quem foi cobrir - preenche automaticamente
        nome_beneficiario = cobertura.nome

    if freelancer_id is not None:
        freelancer = db.get(Freelancer, freelancer_id)
        if freelancer is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Freelancer invalido")
        # ja cadastrado antes - preenche nome e pix automaticamente com o que ja foi salvo
        nome_beneficiario = freelancer.nome
        if not (chave_pix or "").strip():
            chave_pix = freelancer.chave_pix
    elif tipo == "diaria" and cobertura_colaborador_id is None and (nome_beneficiario or "").strip():
        # freelancer novo, digitado na hora - lembra pra da proxima vez o PIX ja vir preenchido
        nome_digitado = nome_beneficiario.strip()
        freelancer_existente = (
            db.query(Freelancer).filter(func.lower(Freelancer.nome) == nome_digitado.lower()).first()
        )
        if freelancer_existente:
            if (chave_pix or "").strip():
                freelancer_existente.chave_pix = chave_pix.strip()
            freelancer_id = freelancer_existente.id
        elif (chave_pix or "").strip():
            novo_freelancer = Freelancer(nome=nome_digitado, chave_pix=chave_pix.strip())
            db.add(novo_freelancer)
            db.flush()
            freelancer_id = novo_freelancer.id

    custo = CustoDiario(
        usuario_id=usuario.id,
        tipo=tipo,
        valor=valor,
        data=date.fromisoformat(data_custo),
        descricao=descricao.strip() if descricao else None,
        nome_beneficiario=nome_beneficiario.strip() if nome_beneficiario else None,
        chave_pix=chave_pix.strip() if chave_pix else None,
        colaborador_id=colaborador_id,
        status_diaria=status_diaria,
        cliente_id=cliente_id,
        cobertura_colaborador_id=cobertura_colaborador_id,
        freelancer_id=freelancer_id,
    )
    db.add(custo)
    db.flush()

    if status_diaria == "falta" and colaborador_id is not None:
        # Registra automaticamente no historico do colaborador que faltou,
        # ja com quem foi cobrir (colaborador cadastrado, freelancer ou nome digitado)
        evento_falta = ColaboradorEvento(
            colaborador_id=colaborador_id,
            tipo="falta",
            descricao=f"Falta registrada via Custos Diários (custo #{custo.id})" + (f" - {descricao.strip()}" if descricao else ""),
            data_inicio=custo.data,
            data_fim=custo.data,
            colaborador_relacionado_id=cobertura_colaborador_id,
            colaborador_relacionado_nome_manual=None if cobertura_colaborador_id else (custo.nome_beneficiario or None),
            registrado_por_id=usuario.id,
        )
        db.add(evento_falta)

    for arquivo in comprovantes:
        if not arquivo.filename:
            continue
        arquivo_path, arquivo_nome = _salvar_arquivo_upload(arquivo, usuario.id)
        db.add(CustoDiarioAnexo(custo_diario_id=custo.id, arquivo_path=arquivo_path, arquivo_nome_original=arquivo_nome))

    db.commit()
    db.refresh(custo)
    return serializar_custo(custo)


@app.patch("/custos-diarios-dados/{custo_id}")
def editar_custo_diario(
    custo_id: int,
    dados: CustoDiarioUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    custo = db.get(CustoDiario, custo_id)
    if custo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custo nao encontrado")
    if custo.usuario_id != usuario.id and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Voce so pode editar seus proprios custos")

    campos = dados.model_dump(exclude_unset=True)

    if "reembolsado" in campos and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="So o escritorio pode marcar como reembolsado")

    if "tipo" in campos:
        if campos["tipo"] not in CHAVES_TIPO_CUSTO_VALIDAS:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de custo invalido")
        custo.tipo = campos["tipo"]
    if "valor" in campos:
        if campos["valor"] <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O valor deve ser maior que zero")
        custo.valor = campos["valor"]
    if "data" in campos:
        custo.data = date.fromisoformat(campos["data"])
    if "descricao" in campos:
        custo.descricao = campos["descricao"].strip() if campos["descricao"] else None
    if "nome_beneficiario" in campos:
        custo.nome_beneficiario = campos["nome_beneficiario"].strip() if campos["nome_beneficiario"] else None
    if "chave_pix" in campos:
        _validar_tamanho_chave_pix(campos["chave_pix"])
        custo.chave_pix = campos["chave_pix"].strip() if campos["chave_pix"] else None
    if "reembolsado" in campos:
        custo.reembolsado = campos["reembolsado"]

    db.commit()
    db.refresh(custo)
    return serializar_custo(custo)


@app.delete("/custos-diarios-dados/{custo_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_custo_diario(
    custo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    custo = db.get(CustoDiario, custo_id)
    if custo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custo nao encontrado")
    eh_dono = custo.usuario_id == usuario.id
    if not eh_dono and not tem_permissao(db, usuario, "excluir_registros"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Voce so pode excluir seus proprios custos")

    if custo.comprovante_path and os.path.exists(custo.comprovante_path):
        os.remove(custo.comprovante_path)
    for anexo in custo.anexos:
        if os.path.exists(anexo.arquivo_path):
            os.remove(anexo.arquivo_path)

    db.delete(custo)
    db.commit()


@app.post("/custos-diarios-dados/{custo_id}/anexos", status_code=status.HTTP_201_CREATED)
def adicionar_anexo_custo_diario(
    custo_id: int,
    arquivos: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Anexa um ou mais comprovantes a um custo ja lancado - pode ser usado
    a qualquer momento, mesmo dias depois do lancamento original."""
    custo = db.get(CustoDiario, custo_id)
    if custo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custo nao encontrado")
    eh_dono = custo.usuario_id == usuario.id
    if not eh_dono and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Voce so pode anexar em seus proprios custos")

    novos_anexos = []
    for arquivo in arquivos:
        if not arquivo.filename:
            continue
        arquivo_path, arquivo_nome = _salvar_arquivo_upload(arquivo, custo.usuario_id)
        anexo = CustoDiarioAnexo(custo_diario_id=custo.id, arquivo_path=arquivo_path, arquivo_nome_original=arquivo_nome)
        db.add(anexo)
        novos_anexos.append(anexo)

    if not novos_anexos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nenhum arquivo valido enviado")

    db.commit()
    db.refresh(custo)
    return serializar_custo(custo)


@app.delete("/custos-diarios-dados/anexos/{anexo_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_anexo_custo_diario(
    anexo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    anexo = db.get(CustoDiarioAnexo, anexo_id)
    if anexo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anexo nao encontrado")
    custo = anexo.custo
    if custo.usuario_id != usuario.id and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissao para excluir esse anexo")

    if os.path.exists(anexo.arquivo_path):
        os.remove(anexo.arquivo_path)
    db.delete(anexo)
    db.commit()


@app.get("/custos-diarios-dados/anexos/{anexo_id}")
def baixar_anexo_custo_diario(
    anexo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    anexo = db.get(CustoDiarioAnexo, anexo_id)
    if anexo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anexo nao encontrado")
    if anexo.custo.usuario_id != usuario.id and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissao para ver esse anexo")
    return FileResponse(anexo.arquivo_path, filename=anexo.arquivo_nome_original)


@app.get("/custos-diarios-dados/{custo_id}/comprovante")
def baixar_comprovante_custo(
    custo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    custo = db.get(CustoDiario, custo_id)
    if custo is None or not custo.comprovante_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comprovante nao encontrado")
    if custo.usuario_id != usuario.id and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissao para ver esse comprovante")
    return FileResponse(custo.comprovante_path, filename=custo.comprovante_nome_original or "comprovante")


@app.post("/custos-diarios-dados/testar-email")
def testar_email_custos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_papel("escritorio")),
):
    """Dispara a checagem de custos pendentes e o envio do e-mail na hora, para teste."""
    try:
        resultado = verificar_e_enviar_custos(db)
        return resultado
    except RuntimeError as erro:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro))


# ---------------------------------------------------------------------------
# Periodo de experiencia (30/90 dias)
# ---------------------------------------------------------------------------

@app.get("/colaboradores-dados/experiencia/criticos")
def listar_experiencias_criticas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Colaboradores com checkpoint de experiencia vencendo em ate 7 dias - para o painel."""
    from alertas_experiencia import buscar_experiencia_painel

    criticos = buscar_experiencia_painel(db)
    if _ve_so_carteira(usuario):
        ids_carteira = {c.id for c in _filtrar_colaboradores_da_carteira(db.query(Colaborador), usuario)}
        criticos = [c for c in criticos if c["colaborador_id"] in ids_carteira]
    return [
        {
            "colaborador_nome": c["colaborador_nome"],
            "empresa_nome": c["empresa_nome"],
            "checkpoint": c["checkpoint"],
            "data_checkpoint": c["data_checkpoint"].isoformat(),
            "dias_restantes": c["dias_restantes"],
        }
        for c in criticos
    ]


@app.post("/colaboradores-dados/experiencia/testar-email")
def testar_email_experiencia(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_papel("escritorio")),
):
    """Dispara a checagem de experiencia e o envio do e-mail na hora, para teste."""
    try:
        resultado = verificar_e_enviar_experiencias(db)
        return resultado
    except RuntimeError as erro:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro))


# ---------------------------------------------------------------------------
# Controle de estoque (EPI / uniformes)
# ---------------------------------------------------------------------------

def serializar_item_estoque(item: EstoqueItem) -> dict:
    return {
        "id": item.id,
        "empresa_id": item.empresa_id,
        "empresa_nome": item.empresa.nome if item.empresa_id else "Geral",
        "tipo_peca": item.tipo_peca,
        "tamanho": item.tamanho,
        "quantidade_atual": item.quantidade_atual,
        "ativo": item.ativo,
    }


def serializar_movimento_estoque(m: EstoqueMovimento) -> dict:
    return {
        "id": m.id,
        "item_id": m.item_id,
        "tipo": m.tipo,
        "quantidade": m.quantidade,
        "motivo": m.motivo,
        "colaborador_id": m.colaborador_id,
        "colaborador_nome": (m.colaborador.nome if m.colaborador else None) or m.entregue_para_nome_manual,
        "registrado_por": m.registrado_por.nome,
        "criado_em": m.criado_em.isoformat(),
    }


@app.get("/estoque-dados")
def listar_estoque(
    empresa_id: int | None = None,
    incluir_inativos: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("estoque")),
):
    query = db.query(EstoqueItem)
    if empresa_id is not None:
        query = query.filter(EstoqueItem.empresa_id == empresa_id)
    if not incluir_inativos:
        query = query.filter(EstoqueItem.ativo.is_(True))
    itens = query.order_by(EstoqueItem.tipo_peca, EstoqueItem.tamanho).all()
    return [serializar_item_estoque(i) for i in itens]


@app.post("/estoque-dados", status_code=status.HTTP_201_CREATED)
def criar_item_estoque(
    dados: EstoqueItemCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("estoque")),
):
    if dados.empresa_id is not None and db.get(Empresa, dados.empresa_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa invalida")

    tipo_peca = dados.tipo_peca.strip().upper()
    tamanho = dados.tamanho.strip().upper()
    if not tipo_peca or not tamanho:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o tipo de peca e o tamanho")
    if dados.quantidade_inicial < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Quantidade nao pode ser negativa")

    existente = db.query(EstoqueItem).filter_by(empresa_id=dados.empresa_id, tipo_peca=tipo_peca, tamanho=tamanho).first()
    if existente is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ja existe esse item (peca+tamanho) para essa empresa")

    item = EstoqueItem(
        empresa_id=dados.empresa_id,
        tipo_peca=tipo_peca,
        tamanho=tamanho,
        quantidade_atual=dados.quantidade_inicial,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return serializar_item_estoque(item)


@app.patch("/estoque-dados/{item_id}")
def editar_item_estoque(
    item_id: int,
    dados: EstoqueItemUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("estoque")),
):
    item = db.get(EstoqueItem, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item nao encontrado")

    campos = dados.model_dump(exclude_unset=True)
    if "empresa_id" in campos:
        if campos["empresa_id"] is not None and db.get(Empresa, campos["empresa_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa invalida")
        item.empresa_id = campos["empresa_id"]
    if "tipo_peca" in campos:
        item.tipo_peca = campos["tipo_peca"].strip().upper()
    if "tamanho" in campos:
        item.tamanho = campos["tamanho"].strip().upper()
    if "ativo" in campos:
        item.ativo = campos["ativo"]

    db.commit()
    db.refresh(item)
    return serializar_item_estoque(item)


@app.delete("/estoque-dados/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_item_estoque(
    item_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("estoque")),
):
    item = db.get(EstoqueItem, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item nao encontrado")
    db.query(EstoqueMovimento).filter_by(item_id=item_id).delete()
    db.delete(item)
    db.commit()


@app.get("/estoque-dados/{item_id}/movimentos")
def listar_movimentos_estoque(
    item_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("estoque")),
):
    if db.get(EstoqueItem, item_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item nao encontrado")
    movimentos = (
        db.query(EstoqueMovimento)
        .filter_by(item_id=item_id)
        .order_by(EstoqueMovimento.criado_em.desc())
        .all()
    )
    return [serializar_movimento_estoque(m) for m in movimentos]


@app.post("/estoque-dados/{item_id}/movimentos", status_code=status.HTTP_201_CREATED)
def criar_movimento_estoque(
    item_id: int,
    dados: EstoqueMovimentoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("estoque")),
):
    item = db.get(EstoqueItem, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item nao encontrado")

    if dados.tipo not in ("entrada", "saida"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo deve ser entrada ou saida")
    if dados.quantidade <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Quantidade deve ser maior que zero")
    if dados.colaborador_id is not None and db.get(Colaborador, dados.colaborador_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Colaborador invalido")
    if (
        dados.tipo == "saida"
        and dados.colaborador_id is None
        and not (dados.entregue_para_nome_manual or "").strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Toda saída precisa dizer quem recebeu (escolha da lista, ou digite o nome)",
        )

    if dados.tipo == "saida" and dados.quantidade > item.quantidade_atual:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Estoque insuficiente (disponivel: {item.quantidade_atual})",
        )

    movimento = EstoqueMovimento(
        item_id=item_id,
        tipo=dados.tipo,
        quantidade=dados.quantidade,
        motivo=dados.motivo.strip() if dados.motivo else None,
        colaborador_id=dados.colaborador_id,
        entregue_para_nome_manual=(dados.entregue_para_nome_manual or "").strip() or None if dados.colaborador_id is None else None,
        registrado_por_id=usuario.id,
    )
    db.add(movimento)

    if dados.tipo == "entrada":
        item.quantidade_atual += dados.quantidade
    else:
        item.quantidade_atual -= dados.quantidade

    db.commit()
    db.refresh(movimento)
    return serializar_movimento_estoque(movimento)


# ---------------------------------------------------------------------------
# METLIFE (titular + dependentes)
# ---------------------------------------------------------------------------

def serializar_metlife(m: MetlifeLancamento) -> dict:
    return {
        "id": m.id,
        "colaborador_id": m.colaborador_id,
        "nome_dependente": m.nome_dependente,
        "valor": m.valor,
        "desconta": m.desconta,
        "data_inclusao": m.data_inclusao.isoformat() if m.data_inclusao else None,
        "data_exclusao": m.data_exclusao.isoformat() if m.data_exclusao else None,
    }


@app.get("/colaboradores-dados/{colaborador_id}/metlife")
def listar_metlife_colaborador(
    colaborador_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)
    lancamentos = db.query(MetlifeLancamento).filter_by(colaborador_id=colaborador_id).all()
    return [serializar_metlife(m) for m in lancamentos]


@app.get("/colaboradores-dados/{colaborador_id}/metlife-resumo")
def resumo_metlife(
    colaborador_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Dependentes e total descontado por mes no METLIFE (mes atual)."""
    _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)
    lancamentos = db.query(MetlifeLancamento).filter_by(colaborador_id=colaborador_id).all()
    return resumo_metlife_colaborador(lancamentos, hoje_brasilia())


@app.post("/colaboradores-dados/{colaborador_id}/metlife", status_code=status.HTTP_201_CREATED)
def criar_metlife(
    colaborador_id: int,
    dados: MetlifeLancamentoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)

    lancamento = MetlifeLancamento(
        colaborador_id=colaborador_id,
        nome_dependente=dados.nome_dependente.strip() if dados.nome_dependente else None,
        valor=dados.valor,
        desconta=dados.desconta,
        data_inclusao=date.fromisoformat(dados.data_inclusao) if dados.data_inclusao else None,
        data_exclusao=date.fromisoformat(dados.data_exclusao) if dados.data_exclusao else None,
    )
    db.add(lancamento)
    db.commit()
    db.refresh(lancamento)
    return serializar_metlife(lancamento)


@app.patch("/colaboradores-dados/metlife/{lancamento_id}")
def editar_metlife(
    lancamento_id: int,
    dados: MetlifeLancamentoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    lancamento = db.get(MetlifeLancamento, lancamento_id)
    if lancamento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lancamento nao encontrado")
    _colaborador_da_carteira_ou_404(db, usuario, lancamento.colaborador_id)

    campos = dados.model_dump(exclude_unset=True)
    if "nome_dependente" in campos:
        lancamento.nome_dependente = campos["nome_dependente"].strip() if campos["nome_dependente"] else None
    if "valor" in campos:
        lancamento.valor = campos["valor"]
    if "desconta" in campos:
        lancamento.desconta = campos["desconta"]
    if "data_inclusao" in campos:
        valor = campos["data_inclusao"]
        lancamento.data_inclusao = date.fromisoformat(valor) if valor else None
    if "data_exclusao" in campos:
        valor = campos["data_exclusao"]
        lancamento.data_exclusao = date.fromisoformat(valor) if valor else None

    db.commit()
    db.refresh(lancamento)
    return serializar_metlife(lancamento)


@app.delete("/colaboradores-dados/metlife/{lancamento_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_metlife(
    lancamento_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    lancamento = db.get(MetlifeLancamento, lancamento_id)
    if lancamento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lancamento nao encontrado")
    _colaborador_da_carteira_ou_404(db, usuario, lancamento.colaborador_id)
    db.delete(lancamento)
    db.commit()


# ---------------------------------------------------------------------------
# Historico do mapa de servico
# ---------------------------------------------------------------------------

def _calcular_duracao_dias(data_inicio: date, data_fim: date | None) -> int:
    fim = data_fim or date.today()
    return max(0, (fim - data_inicio).days)


def _formatar_duracao(dias: int) -> str:
    if dias < 30:
        return f"{dias} dia(s)"
    meses = dias // 30
    dias_restantes = dias % 30
    if meses < 12:
        texto = f"{meses} mes(es)"
        if dias_restantes:
            texto += f" e {dias_restantes} dia(s)"
        return texto
    anos = meses // 12
    meses_restantes = meses % 12
    texto = f"{anos} ano(s)"
    if meses_restantes:
        texto += f" e {meses_restantes} mes(es)"
    return texto


@app.get("/mapa-servico-historico")
def listar_historico_mapa_servico(
    colaborador_id: int | None = None,
    cliente_id: int | None = None,
    status_vinculo: str = "todos",
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("mapa_servico")),
):
    query = db.query(HorarioServico)
    if colaborador_id is not None:
        query = query.filter(HorarioServico.colaborador_id == colaborador_id)
    if cliente_id is not None:
        query = query.filter(HorarioServico.cliente_id == cliente_id)
    if status_vinculo == "ativos":
        query = query.filter(_vinculo_nao_encerrado())
    elif status_vinculo == "encerrados":
        query = query.filter(HorarioServico.data_fim <= date.today())

    registros = query.order_by(HorarioServico.data_inicio.desc()).all()

    resultado = []
    for h in registros:
        dias = _calcular_duracao_dias(h.data_inicio, h.data_fim)
        resultado.append(
            {
                "id": h.id,
                "colaborador_id": h.colaborador_id,
                "colaborador_nome": h.colaborador.nome,
                "cliente_id": h.cliente_id,
                "cliente_nome": h.cliente.nome,
                "dia_semana": h.dia_semana,
                "dia_semana_label": DIAS_SEMANA_LABEL.get(h.dia_semana, h.dia_semana),
                "turno": h.turno,
                "hora_inicio": h.hora_inicio,
                "hora_fim": h.hora_fim,
                "data_inicio": h.data_inicio.isoformat(),
                "data_fim": h.data_fim.isoformat() if h.data_fim else None,
                "ativo": _situacao_vinculo(h) in ("atual", "saindo"),
                "situacao": _situacao_vinculo(h),
                "duracao_dias": dias,
                "duracao_texto": _formatar_duracao(dias),
            }
        )
    return resultado


@app.get("/mapa-servico-historico/{horario_id}/eventos")
def listar_eventos_horario(
    horario_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("mapa_servico")),
):
    if db.get(HorarioServico, horario_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Horario nao encontrado")

    eventos = (
        db.query(HistoricoMapaServico)
        .filter_by(horario_servico_id=horario_id)
        .order_by(HistoricoMapaServico.criado_em.asc())
        .all()
    )
    return [
        {
            "id": e.id,
            "tipo_evento": e.tipo_evento,
            "dia_semana": e.dia_semana,
            "turno": e.turno,
            "hora_inicio": e.hora_inicio,
            "hora_fim": e.hora_fim,
            "motivo": e.motivo,
            "registrado_por": e.registrado_por.nome,
            "criado_em": e.criado_em.isoformat(),
        }
        for e in eventos
    ]


def _motivos_de_saida(db: Session, horario_ids: list[int]) -> dict[int, str | None]:
    """Motivo do evento 'encerrado' de cada vinculo (troca, desligamento, remocao...)."""
    if not horario_ids:
        return {}
    eventos = (
        db.query(HistoricoMapaServico)
        .filter(
            HistoricoMapaServico.horario_servico_id.in_(horario_ids),
            HistoricoMapaServico.tipo_evento == "encerrado",
        )
        .order_by(HistoricoMapaServico.criado_em.asc())
        .all()
    )
    return {e.horario_servico_id: e.motivo for e in eventos}


def _serializar_vinculo_historico(h: HorarioServico, motivo_saida: str | None) -> dict:
    dados = serializar_horario(h)
    dias = _calcular_duracao_dias(h.data_inicio, h.data_fim)
    situacao = _situacao_vinculo(h)
    dados.update(
        {
            "ativo": situacao != "encerrado",
            "situacao": situacao,
            "duracao_dias": dias,
            "duracao_texto": _formatar_duracao(dias),
            "motivo_saida": motivo_saida if h.data_fim else None,
        }
    )
    return dados


def _agrupar_vinculos(registros: list[HorarioServico], motivos: dict[int, str | None], por: str) -> list[dict]:
    """
    Agrupa os vinculos do mapa por cliente (historico do colaborador) ou por
    colaborador (historico do cliente). O periodo do grupo vai do primeiro
    inicio ate o ultimo fim - ou ate hoje, se ainda tem vinculo ativo.
    Ativos primeiro; depois quem saiu mais recentemente.
    """
    grupos: dict[int, list[HorarioServico]] = {}
    for h in registros:
        chave = h.cliente_id if por == "cliente" else h.colaborador_id
        grupos.setdefault(chave, []).append(h)

    ativos = []
    encerrados = []
    for vinculos in grupos.values():
        vinculos.sort(key=lambda h: (h.data_fim is None, h.data_fim or date.max, h.data_inicio), reverse=True)
        situacoes = {_situacao_vinculo(h) for h in vinculos} - {"encerrado"}
        ativo = bool(situacoes)
        # situacao do grupo: "agendado" (ainda vai comecar), "saindo" (troca/saida
        # agendada), "atual" ou "encerrado"
        situacao = situacoes.pop() if len(situacoes) == 1 else ("atual" if ativo else "encerrado")
        inicio = min(h.data_inicio for h in vinculos)
        if any(h.data_fim is None for h in vinculos):
            fim = None
        else:
            fim = max(h.data_fim for h in vinculos)
        dias = _calcular_duracao_dias(inicio, min(fim, date.today()) if fim else None)
        item = {
            "ativo": ativo,
            "situacao": situacao,
            "data_inicio": inicio.isoformat(),
            "data_fim": fim.isoformat() if fim else None,
            "duracao_dias": dias,
            "duracao_texto": _formatar_duracao(dias),
            "vinculos": [_serializar_vinculo_historico(h, motivos.get(h.id)) for h in vinculos],
        }
        if por == "cliente":
            cliente = vinculos[0].cliente
            item.update({"cliente_id": cliente.id, "cliente_nome": cliente.nome, "empresa_nome": cliente.empresa.nome})
        else:
            colaborador = vinculos[0].colaborador
            item.update(
                {
                    "colaborador_id": colaborador.id,
                    "colaborador_nome": colaborador.nome,
                    "colaborador_registro": colaborador.registro,
                    "colaborador_cargo": colaborador.cargo,
                    "colaborador_status": colaborador.status,
                }
            )
        (ativos if ativo else encerrados).append(item)

    ativos.sort(key=lambda g: g["data_inicio"])
    encerrados.sort(key=lambda g: g["data_fim"], reverse=True)
    return ativos + encerrados


def _periodo_do_filtro(inicio: str | None, fim: str | None) -> tuple[date | None, date | None]:
    try:
        data_inicio = date.fromisoformat(inicio) if inicio else None
        data_fim = date.fromisoformat(fim) if fim else None
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data do filtro inválida")
    if data_inicio and data_fim and data_fim < data_inicio:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A data final do filtro deve ser depois da inicial")
    return data_inicio, data_fim


def _filtrar_vinculos_no_periodo(query, data_inicio: date | None, data_fim: date | None):
    """Mantem os vinculos que estiveram ativos em algum momento do periodo."""
    if data_fim:
        query = query.filter(HorarioServico.data_inicio <= data_fim)
    if data_inicio:
        query = query.filter(or_(HorarioServico.data_fim.is_(None), HorarioServico.data_fim >= data_inicio))
    return query


def _data_no_periodo(valor: str | None, data_inicio: date | None, data_fim: date | None) -> bool:
    if valor is None:
        return False
    d = date.fromisoformat(valor)
    return (data_inicio is None or d >= data_inicio) and (data_fim is None or d <= data_fim)


@app.get("/colaboradores-dados/{colaborador_id}/historico-locais")
def historico_locais_do_colaborador(
    colaborador_id: int,
    inicio: str | None = None,
    fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Em quais clientes o colaborador trabalhou (mapa de servico), com periodo e motivo de saida."""
    _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)
    data_inicio, data_fim = _periodo_do_filtro(inicio, fim)

    query = db.query(HorarioServico).filter(HorarioServico.colaborador_id == colaborador_id)
    registros = _filtrar_vinculos_no_periodo(query, data_inicio, data_fim).all()
    motivos = _motivos_de_saida(db, [h.id for h in registros])
    locais = _agrupar_vinculos(registros, motivos, por="cliente")

    return {
        "resumo": {
            "total_locais": len(locais),
            "locais_atuais": sum(1 for g in locais if g["situacao"] in ("atual", "saindo")),
            "locais_anteriores": sum(1 for g in locais if not g["ativo"]),
            "desde": min((g["data_inicio"] for g in locais), default=None),
        },
        "locais": locais,
    }


@app.get("/clientes-dados/{cliente_id}/historico-colaboradores")
def historico_colaboradores_do_cliente(
    cliente_id: int,
    inicio: str | None = None,
    fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """
    Quem ja trabalhou neste cliente (mapa de servico). "saidas" = colaboradores
    que deixaram de atender o cliente (o ultimo vinculo deles aqui terminou)
    dentro do periodo filtrado - e o numero de trocas de pessoal. O POSTO
    VAGO nao conta como pessoa.
    """
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    data_inicio, data_fim = _periodo_do_filtro(inicio, fim)

    query = (
        db.query(HorarioServico)
        .join(Colaborador, HorarioServico.colaborador_id == Colaborador.id)
        .filter(HorarioServico.cliente_id == cliente_id, Colaborador.eh_posto_vago.is_(False))
    )
    registros = _filtrar_vinculos_no_periodo(query, data_inicio, data_fim).all()
    motivos = _motivos_de_saida(db, [h.id for h in registros])
    colaboradores = _agrupar_vinculos(registros, motivos, por="colaborador")

    return {
        "resumo": {
            "total_colaboradores": len(colaboradores),
            "atuais": sum(1 for g in colaboradores if g["situacao"] in ("atual", "saindo")),
            "saidas": sum(1 for g in colaboradores if _data_no_periodo(g["data_fim"], data_inicio, data_fim)),
            "entradas": sum(1 for g in colaboradores if _data_no_periodo(g["data_inicio"], data_inicio, data_fim)),
            "desde": min((g["data_inicio"] for g in colaboradores), default=None),
        },
        "colaboradores": colaboradores,
    }


@app.get("/relatorios-dados/horas-trabalhadas")
def relatorio_horas_trabalhadas(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    colaborador_id: int | None = None,
    cliente_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    query = db.query(HorarioServico).filter(
        HorarioServico.data_inicio <= fim,
        (HorarioServico.data_fim.is_(None)) | (HorarioServico.data_fim >= inicio),
    )
    if colaborador_id is not None:
        query = query.filter(HorarioServico.colaborador_id == colaborador_id)
    if cliente_id is not None:
        query = query.filter(HorarioServico.cliente_id == cliente_id)

    horarios = query.all()

    por_par: dict[tuple[int, int], dict] = {}
    por_colaborador: dict[int, dict] = {}
    por_cliente: dict[int, dict] = {}

    for h in horarios:
        horas = _horas_do_horario_no_periodo(h, inicio, fim)
        if horas <= 0:
            continue

        chave_par = (h.colaborador_id, h.cliente_id)
        if chave_par not in por_par:
            por_par[chave_par] = {
                "colaborador_id": h.colaborador_id,
                "colaborador_nome": h.colaborador.nome,
                "cliente_id": h.cliente_id,
                "cliente_nome": h.cliente.nome,
                "horas_totais": 0.0,
                "detalhes": [],
            }
        por_par[chave_par]["horas_totais"] += horas
        por_par[chave_par]["detalhes"].append(
            {
                "dia_semana": DIAS_SEMANA_LABEL.get(h.dia_semana, h.dia_semana),
                "turno": h.turno,
                "hora_inicio": h.hora_inicio,
                "hora_fim": h.hora_fim,
                "horas_no_periodo": round(horas, 2),
            }
        )

        if h.colaborador_id not in por_colaborador:
            por_colaborador[h.colaborador_id] = {
                "colaborador_id": h.colaborador_id,
                "colaborador_nome": h.colaborador.nome,
                "empresa_nome": h.colaborador.empresa.nome,
                "horas_totais": 0.0,
            }
        por_colaborador[h.colaborador_id]["horas_totais"] += horas

        if h.cliente_id not in por_cliente:
            por_cliente[h.cliente_id] = {
                "cliente_id": h.cliente_id,
                "cliente_nome": h.cliente.nome,
                "empresa_nome": h.cliente.empresa.nome,
                "horas_totais": 0.0,
            }
        por_cliente[h.cliente_id]["horas_totais"] += horas

    def arredondar(lista, chave="horas_totais"):
        for item in lista:
            item[chave] = round(item[chave], 2)
        return lista

    lista_pares = arredondar(sorted(por_par.values(), key=lambda x: (-x["horas_totais"])))
    lista_colaboradores = arredondar(sorted(por_colaborador.values(), key=lambda x: (-x["horas_totais"])))
    lista_clientes = arredondar(sorted(por_cliente.values(), key=lambda x: (-x["horas_totais"])))

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_horas": round(sum(p["horas_totais"] for p in lista_pares), 2),
        "por_colaborador_cliente": lista_pares,
        "por_colaborador": lista_colaboradores,
        "por_cliente": lista_clientes,
    }


def _consultar_horas_extras(
    db: Session,
    data_inicio: str | None,
    data_fim: str | None,
    colaborador_id: int | None,
    cliente_id: int | None,
    empresa_id: int | None,
) -> dict:
    """Lancamentos de horas extras no periodo, agrupados por colaborador.
    Usado pela tela e pela exportacao em Excel (mesmos filtros)."""
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    data_referencia = func.coalesce(ColaboradorEvento.data_inicio, func.date(ColaboradorEvento.criado_em))
    query = (
        db.query(ColaboradorEvento)
        .join(Colaborador, Colaborador.id == ColaboradorEvento.colaborador_id)
        .filter(
            ColaboradorEvento.tipo == "horas_extras",
            data_referencia.between(inicio, fim),
        )
    )
    if colaborador_id is not None:
        query = query.filter(ColaboradorEvento.colaborador_id == colaborador_id)
    if cliente_id is not None:
        query = query.filter(Colaborador.cliente_id == cliente_id)
    if empresa_id is not None:
        query = query.filter(Colaborador.empresa_id == empresa_id)

    eventos = query.order_by(data_referencia.asc()).all()

    por_colaborador: dict[int, dict] = {}
    for e in eventos:
        c = e.colaborador
        if c.id not in por_colaborador:
            por_colaborador[c.id] = {
                "colaborador_id": c.id,
                "colaborador_nome": c.nome,
                "empresa_nome": c.empresa.nome if c.empresa else None,
                "cliente_nome": c.cliente.nome if c.cliente else None,
                "cargo": c.cargo,
                "total_horas": 0.0,
                "eventos": [],
            }
        grupo = por_colaborador[c.id]
        grupo["total_horas"] += e.horas or 0
        data_evento = e.data_inicio if e.data_inicio else e.criado_em.date()
        grupo["eventos"].append(
            {
                "data": data_evento.isoformat(),
                "horas": e.horas or 0,
                "motivo": e.descricao or "—",
                "registrado_por": e.registrado_por.nome,
            }
        )

    lista = sorted(por_colaborador.values(), key=lambda g: g["colaborador_nome"])
    for g in lista:
        g["total_horas"] = round(g["total_horas"], 2)

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_horas": round(sum(g["total_horas"] for g in lista), 2),
        "total_lancamentos": len(eventos),
        "colaboradores_com_horas_extras": len(lista),
        "por_colaborador": lista,
    }


@app.get("/relatorios-dados/horas-extras")
def relatorio_horas_extras(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    colaborador_id: int | None = None,
    cliente_id: int | None = None,
    empresa_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    return _consultar_horas_extras(db, data_inicio, data_fim, colaborador_id, cliente_id, empresa_id)


@app.get("/relatorios-dados/horas-extras/exportar-excel")
def exportar_horas_extras_excel(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    colaborador_id: int | None = None,
    cliente_id: int | None = None,
    empresa_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    """Mesmo relatorio da tela (mesmos filtros) em .xlsx: uma aba com o
    resumo por colaborador e outra com cada lancamento."""
    dados = _consultar_horas_extras(db, data_inicio, data_fim, colaborador_id, cliente_id, empresa_id)
    fonte_cabecalho = Font(name="Calibri", size=11, bold=True)

    def montar_cabecalho(ws, cabecalhos, larguras):
        for col_idx, titulo in enumerate(cabecalhos, start=1):
            celula = ws.cell(row=1, column=col_idx, value=titulo)
            celula.font = fonte_cabecalho
            celula.alignment = Alignment(horizontal="center", vertical="center")
            ws.column_dimensions[get_column_letter(col_idx)].width = larguras[col_idx - 1]
        ws.freeze_panes = "A2"

    wb = Workbook()

    # Aba 1: somatorio por colaborador
    ws_resumo = wb.active
    ws_resumo.title = "Resumo"
    cab_resumo = ["Colaborador", "Empresa", "Cliente", "Cargo", "Lançamentos", "Total de horas extras"]
    montar_cabecalho(ws_resumo, cab_resumo, [40, 14, 34, 26, 13, 22])
    linha = 2
    for g in dados["por_colaborador"]:
        valores = [g["colaborador_nome"], g["empresa_nome"], g["cliente_nome"], g["cargo"], len(g["eventos"]), g["total_horas"]]
        for col_idx, valor in enumerate(valores, start=1):
            celula = ws_resumo.cell(row=linha, column=col_idx, value=valor)
            if col_idx == 6:
                celula.number_format = "0.00"
        linha += 1
    if dados["por_colaborador"]:
        ws_resumo.auto_filter.ref = f"A1:{get_column_letter(len(cab_resumo))}{linha - 1}"
    ws_resumo.cell(row=linha + 1, column=5, value="Total").font = fonte_cabecalho
    celula_total = ws_resumo.cell(row=linha + 1, column=6, value=dados["total_horas"])
    celula_total.font = fonte_cabecalho
    celula_total.number_format = "0.00"

    # Aba 2: cada lancamento
    ws_det = wb.create_sheet("Lançamentos")
    cab_det = ["Data", "Colaborador", "Empresa", "Cliente", "Horas extras", "Motivo", "Registrado por"]
    montar_cabecalho(ws_det, cab_det, [12, 40, 14, 34, 13, 50, 24])
    linha = 2
    for g in dados["por_colaborador"]:
        for e in g["eventos"]:
            valores = [
                date.fromisoformat(e["data"]), g["colaborador_nome"], g["empresa_nome"], g["cliente_nome"],
                e["horas"], e["motivo"], e["registrado_por"],
            ]
            for col_idx, valor in enumerate(valores, start=1):
                celula = ws_det.cell(row=linha, column=col_idx, value=valor)
                if col_idx == 1:
                    celula.number_format = "dd/mm/yyyy"
                    celula.alignment = Alignment(horizontal="center")
                elif col_idx == 5:
                    celula.number_format = "0.00"
            linha += 1
    if linha > 2:
        ws_det.auto_filter.ref = f"A1:{get_column_letter(len(cab_det))}{linha - 1}"

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    periodo = dados["periodo"]
    nome_arquivo = f"horas-extras-{periodo['inicio']}-a-{periodo['fim']}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'},
    )


def _meses_do_periodo(inicio: date, fim: date) -> list[tuple[date, date]]:
    """(primeiro dia, ultimo dia) de cada mes que encosta no periodo."""
    meses = []
    atual = date(inicio.year, inicio.month, 1)
    while atual <= fim:
        proximo = date(atual.year + (atual.month == 12), atual.month % 12 + 1, 1)
        meses.append((atual, proximo - timedelta(days=1)))
        atual = proximo
    return meses


def _metlife_vigente_no_mes(m: MetlifeLancamento, mes_inicio: date, mes_fim: date) -> bool:
    """Linha do METLIFE que desconta em folha e esta vigente em algum dia do mes."""
    if not m.desconta or not m.valor or m.valor <= 0:
        return False
    if m.data_inclusao and m.data_inclusao > mes_fim:
        return False
    if m.data_exclusao and m.data_exclusao < mes_inicio:
        return False
    return True


def _colaborador_no_quadro_no_mes(c: Colaborador, mes_inicio: date) -> bool:
    """Desligado so conta ate o mes do desligamento (sem data = nao conta)."""
    if c.status != "desligado":
        return True
    return c.data_desligamento is not None and c.data_desligamento >= mes_inicio


def resumo_metlife_colaborador(lancamentos: list[MetlifeLancamento], referencia: date) -> dict:
    """Situacao do METLIFE no mes de referencia: titular, dependentes e total descontado."""
    mes_inicio, mes_fim = _meses_do_periodo(referencia, referencia)[0]
    vigentes = [m for m in lancamentos if _metlife_vigente_no_mes(m, mes_inicio, mes_fim)]
    return {
        "titular": any(m.nome_dependente is None for m in vigentes),
        "dependentes": sum(1 for m in vigentes if m.nome_dependente is not None),
        "total_mensal": round(sum(m.valor for m in vigentes), 2),
    }


def _descontos_metlife_mensais(
    db: Session,
    inicio: date,
    fim: date,
    colaborador_id: int | None,
    cliente_id: int | None,
    empresa_id: int | None,
) -> list[dict]:
    """Uma linha de desconto Metlife por colaborador por mes do periodo."""
    query = (
        db.query(MetlifeLancamento)
        .join(Colaborador, Colaborador.id == MetlifeLancamento.colaborador_id)
        .filter(MetlifeLancamento.desconta.is_(True))
    )
    if colaborador_id is not None:
        query = query.filter(MetlifeLancamento.colaborador_id == colaborador_id)
    if cliente_id is not None:
        query = query.filter(Colaborador.cliente_id == cliente_id)
    if empresa_id is not None:
        query = query.filter(Colaborador.empresa_id == empresa_id)

    por_colaborador: dict[int, list[MetlifeLancamento]] = {}
    for m in query.all():
        por_colaborador.setdefault(m.colaborador_id, []).append(m)

    linhas = []
    for lancamentos in por_colaborador.values():
        colaborador = lancamentos[0].colaborador
        for mes_inicio, mes_fim in _meses_do_periodo(inicio, fim):
            if not _colaborador_no_quadro_no_mes(colaborador, mes_inicio):
                continue
            vigentes = [m for m in lancamentos if _metlife_vigente_no_mes(m, mes_inicio, mes_fim)]
            if not vigentes:
                continue
            dependentes = sum(1 for m in vigentes if m.nome_dependente is not None)
            tem_titular = any(m.nome_dependente is None for m in vigentes)
            partes = (["titular"] if tem_titular else []) + (
                [f"{dependentes} dependente{'s' if dependentes != 1 else ''}"] if dependentes else []
            )
            linhas.append(
                {
                    "colaborador": colaborador,
                    "data": mes_inicio,
                    "competencia": mes_inicio.strftime("%m/%Y"),
                    "dependentes": dependentes,
                    "valor": round(sum(m.valor for m in vigentes), 2),
                    "motivo": f"Mensal ({mes_inicio.strftime('%m/%Y')}): " + " + ".join(partes),
                    # titular primeiro, depois dependentes em ordem alfabetica
                    "pessoas": [
                        {"nome": m.nome_dependente or "Titular", "titular": m.nome_dependente is None, "valor": round(m.valor, 2)}
                        for m in sorted(vigentes, key=lambda m: (m.nome_dependente is not None, m.nome_dependente or ""))
                    ],
                }
            )
    return linhas


def _consultar_descontos(
    db: Session,
    data_inicio: str | None,
    data_fim: str | None,
    colaborador_id: int | None,
    cliente_id: int | None,
    empresa_id: int | None,
    categoria: str | None,
) -> dict:
    """Lancamentos de desconto no periodo, agrupados por colaborador.
    Usado pela tela e pela exportacao em Excel (mesmos filtros)."""
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    data_referencia = func.coalesce(ColaboradorEvento.data_inicio, func.date(ColaboradorEvento.criado_em))
    query = (
        db.query(ColaboradorEvento)
        .join(Colaborador, Colaborador.id == ColaboradorEvento.colaborador_id)
        .filter(
            ColaboradorEvento.tipo == "desconto",
            data_referencia.between(inicio, fim),
        )
    )
    if colaborador_id is not None:
        query = query.filter(ColaboradorEvento.colaborador_id == colaborador_id)
    if cliente_id is not None:
        query = query.filter(Colaborador.cliente_id == cliente_id)
    if empresa_id is not None:
        query = query.filter(Colaborador.empresa_id == empresa_id)
    if categoria:
        query = query.filter(ColaboradorEvento.categoria_desconto == categoria)

    itens = [
        {
            "colaborador": e.colaborador,
            "data": e.data_inicio if e.data_inicio else e.criado_em.date(),
            "categoria": e.categoria_desconto,
            "valor": e.valor or 0,
            "motivo": e.descricao or "—",
            "registrado_por": e.registrado_por.nome,
            "competencia": None,
            "dependentes": None,
            "pessoas": None,
            "automatico": False,
        }
        for e in query.all()
    ]
    if not categoria or categoria == "metlife":
        for linha in _descontos_metlife_mensais(db, inicio, fim, colaborador_id, cliente_id, empresa_id):
            itens.append(
                {
                    **linha,
                    "categoria": "metlife",
                    "registrado_por": "Automático (cadastro METLIFE)",
                    "automatico": True,
                }
            )
    itens.sort(key=lambda i: (i["data"], i["colaborador"].nome))

    por_colaborador: dict[int, dict] = {}
    por_categoria: dict[str, dict] = {
        t["chave"]: {"chave": t["chave"], "label": t["label"], "quantidade": 0, "total_valor": 0.0} for t in TIPOS_DESCONTO
    }
    for item in itens:
        c = item["colaborador"]
        if c.id not in por_colaborador:
            por_colaborador[c.id] = {
                "colaborador_id": c.id,
                "colaborador_nome": c.nome,
                "empresa_nome": c.empresa.nome if c.empresa else None,
                "cliente_nome": c.cliente.nome if c.cliente else None,
                "cargo": c.cargo,
                "registro": c.registro,
                "cpf": c.cpf,
                "total_valor": 0.0,
                "eventos": [],
            }
        grupo = por_colaborador[c.id]
        grupo["total_valor"] += item["valor"]
        if item["categoria"] in por_categoria:
            por_categoria[item["categoria"]]["quantidade"] += 1
            por_categoria[item["categoria"]]["total_valor"] += item["valor"]
        grupo["eventos"].append(
            {
                "data": item["data"].isoformat(),
                "competencia": item["competencia"],
                "categoria": item["categoria"],
                "categoria_label": LABELS_TIPO_DESCONTO.get(item["categoria"], "—"),
                "valor": item["valor"],
                "dependentes": item["dependentes"],
                "pessoas": item["pessoas"],
                "motivo": item["motivo"],
                "registrado_por": item["registrado_por"],
                "automatico": item["automatico"],
            }
        )

    lista = sorted(por_colaborador.values(), key=lambda g: g["colaborador_nome"])
    for g in lista:
        g["total_valor"] = round(g["total_valor"], 2)
    categorias = [c for c in por_categoria.values() if c["quantidade"] > 0]
    for c in categorias:
        c["total_valor"] = round(c["total_valor"], 2)

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_valor": round(sum(g["total_valor"] for g in lista), 2),
        "total_lancamentos": len(itens),
        "colaboradores_com_desconto": len(lista),
        "por_categoria": categorias,
        "por_colaborador": lista,
    }


@app.get("/relatorios-dados/descontos")
def relatorio_descontos(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    colaborador_id: int | None = None,
    cliente_id: int | None = None,
    empresa_id: int | None = None,
    categoria: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    dados = _consultar_descontos(db, data_inicio, data_fim, colaborador_id, cliente_id, empresa_id, categoria)
    dados["tipos_desconto"] = TIPOS_DESCONTO
    return dados


@app.get("/relatorios-dados/descontos/exportar-excel")
def exportar_descontos_excel(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    colaborador_id: int | None = None,
    cliente_id: int | None = None,
    empresa_id: int | None = None,
    categoria: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    """Relatorio de descontos para a contabilidade (mesmos filtros da tela), em .xlsx:
    - "Resumo": uma linha por colaborador e competencia (mes), com uma coluna de
      valor para cada tipo de desconto e o total, mais subtotal por competencia;
    - "Detalhamento": cada desconto numa linha, com o Metlife aberto por pessoa
      (titular e cada dependente), para conferir de onde vem cada valor - sem
      linhas de subtotal, para a coluna Valor poder ser somada/filtrada direto;
    - "Totais por tipo": quanto foi descontado em cada tipo no periodo."""
    dados = _consultar_descontos(db, data_inicio, data_fim, colaborador_id, cliente_id, empresa_id, categoria)
    periodo = dados["periodo"]
    inicio = date.fromisoformat(periodo["inicio"])
    fim = date.fromisoformat(periodo["fim"])

    formato_moeda = '"R$" #,##0.00'
    fonte_titulo = Font(name="Calibri", size=14, bold=True)
    fonte_negrito = Font(name="Calibri", size=11, bold=True)
    fonte_info = Font(name="Calibri", size=10, italic=True, color="555555")
    fundo_cabecalho = PatternFill("solid", fgColor="D9E1F2")
    fundo_subtotal = PatternFill("solid", fgColor="F2F2F2")
    fundo_total = PatternFill("solid", fgColor="FFE699")
    borda_fina = Side(style="thin", color="BFBFBF")
    borda = Border(left=borda_fina, right=borda_fina, top=borda_fina, bottom=borda_fina)

    def competencia_de(e: dict) -> str:
        return e["competencia"] or date.fromisoformat(e["data"]).strftime("%m/%Y")

    def chave_competencia(texto: str) -> tuple[int, int]:
        mes, ano = texto.split("/")
        return int(ano), int(mes)

    # descricao dos filtros usados, para o cabecalho da planilha
    filtros = []
    if empresa_id is not None:
        empresa = db.get(Empresa, empresa_id)
        filtros.append(f"Empresa: {empresa.nome if empresa else empresa_id}")
    if cliente_id is not None:
        cliente = db.get(Cliente, cliente_id)
        filtros.append(f"Cliente: {cliente.nome if cliente else cliente_id}")
    if colaborador_id is not None:
        colaborador = db.get(Colaborador, colaborador_id)
        filtros.append(f"Colaborador: {colaborador.nome if colaborador else colaborador_id}")
    if categoria:
        filtros.append(f"Tipo de desconto: {LABELS_TIPO_DESCONTO.get(categoria, categoria)}")

    def escrever_titulo(ws, titulo: str, total_colunas: int) -> int:
        """Escreve titulo, periodo e filtros no topo; devolve a linha do cabecalho da tabela."""
        ws.cell(row=1, column=1, value=titulo).font = fonte_titulo
        ws.cell(
            row=2, column=1,
            value=f"Período: {inicio.strftime('%d/%m/%Y')} a {fim.strftime('%d/%m/%Y')}"
            + (f"   ·   {'   ·   '.join(filtros)}" if filtros else ""),
        ).font = fonte_negrito
        ws.cell(
            row=3, column=1,
            value=f"Gerado em {datetime.now(timezone(timedelta(hours=-3))).strftime('%d/%m/%Y %H:%M')}. "
            "Metlife: desconto mensal calculado pelo cadastro METLIFE do colaborador (titular + dependentes que descontam em folha).",
        ).font = fonte_info
        return 5

    def escrever_cabecalho(ws, linha: int, cabecalhos: list[str], larguras: list[int]):
        for col_idx, titulo in enumerate(cabecalhos, start=1):
            celula = ws.cell(row=linha, column=col_idx, value=titulo)
            celula.font = fonte_negrito
            celula.fill = fundo_cabecalho
            celula.border = borda
            celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(col_idx)].width = larguras[col_idx - 1]
        ws.row_dimensions[linha].height = 30
        ws.freeze_panes = ws.cell(row=linha + 1, column=1)

    def escrever_linha(ws, linha: int, valores: list, colunas_moeda: set[int], fundo=None, negrito=False):
        for col_idx, valor in enumerate(valores, start=1):
            celula = ws.cell(row=linha, column=col_idx, value=valor)
            celula.border = borda
            if col_idx in colunas_moeda:
                celula.number_format = formato_moeda
            if fundo is not None:
                celula.fill = fundo
            if negrito:
                celula.font = fonte_negrito

    # tipos que aparecem como coluna: todos, ou so o filtrado
    tipos_colunas = [t for t in TIPOS_DESCONTO if not categoria or t["chave"] == categoria]

    wb = Workbook()

    # ---- Aba 1: Resumo (colaborador x competencia, uma coluna por tipo) ----
    ws = wb.active
    ws.title = "Resumo"
    # colunas: identificacao, um valor por tipo (com o motivo logo depois de "Outros") e o total
    colunas = [("Competência", 12, None), ("Registro", 10, None), ("Colaborador", 38, None), ("Empresa", 12, None)]
    for t in tipos_colunas:
        colunas.append((t["label"], 15, ("valor", t["chave"])))
        if t["chave"] == "outros":
            colunas.append(("Motivo (Outros)", 40, ("motivo_outros", None)))
    colunas.append(("Total descontado", 17, ("total", None)))
    cab = [c[0] for c in colunas]
    colunas_moeda = {i for i, c in enumerate(colunas, start=1) if c[2] and c[2][0] in ("valor", "total")}
    coluna_motivo = next((i for i, c in enumerate(colunas, start=1) if c[2] and c[2][0] == "motivo_outros"), None)
    linha_cab = escrever_titulo(ws, "Relatório de descontos dos colaboradores", len(cab))
    escrever_cabecalho(ws, linha_cab, cab, [c[1] for c in colunas])

    linhas_resumo: dict[tuple[str, int], dict] = {}
    for g in dados["por_colaborador"]:
        for e in g["eventos"]:
            chave = (competencia_de(e), g["colaborador_id"])
            if chave not in linhas_resumo:
                linhas_resumo[chave] = {"grupo": g, "por_tipo": {t["chave"]: 0.0 for t in TIPOS_DESCONTO}, "motivos_outros": []}
            linhas_resumo[chave]["por_tipo"][e["categoria"]] = linhas_resumo[chave]["por_tipo"].get(e["categoria"], 0.0) + e["valor"]
            if e["categoria"] == "outros":
                linhas_resumo[chave]["motivos_outros"].append(e)

    def valores_da_linha(inicio_linha: list, por_tipo: dict, motivo: str | None) -> list:
        valores = list(inicio_linha)
        for _, _, tipo in colunas[4:]:
            if tipo[0] == "valor":
                valores.append(round(por_tipo[tipo[1]], 2))
            elif tipo[0] == "motivo_outros":
                valores.append(motivo)
            else:
                valores.append(round(sum(por_tipo[t["chave"]] for t in tipos_colunas), 2))
        return valores

    def texto_motivos(eventos_outros: list[dict]) -> str | None:
        # "Quebra de uniforme" ou, se houver mais de um, "Quebra de uniforme (R$ 15,00); Crachá (R$ 10,00)"
        if not eventos_outros:
            return None
        if len(eventos_outros) == 1:
            return eventos_outros[0]["motivo"]
        def moeda(v: float) -> str:
            return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return "; ".join(f"{e['motivo']} ({moeda(e['valor'])})" for e in eventos_outros)

    competencias = sorted({c for c, _ in linhas_resumo}, key=chave_competencia)
    total_geral = {t["chave"]: 0.0 for t in TIPOS_DESCONTO}
    linha = linha_cab + 1
    for comp in competencias:
        do_mes = sorted(
            (v for (c, _), v in linhas_resumo.items() if c == comp),
            key=lambda v: v["grupo"]["colaborador_nome"],
        )
        subtotal = {t["chave"]: 0.0 for t in TIPOS_DESCONTO}
        for v in do_mes:
            g = v["grupo"]
            por_tipo = {k: round(x, 2) for k, x in v["por_tipo"].items()}
            valores = valores_da_linha([comp, g["registro"], g["colaborador_nome"], g["empresa_nome"]], por_tipo, texto_motivos(v["motivos_outros"]))
            # celulas de valor zeradas ficam em branco, para a linha ficar legivel
            valores = [None if (i in colunas_moeda and i != len(cab) and not x) else x for i, x in enumerate(valores, start=1)]
            escrever_linha(ws, linha, valores, colunas_moeda)
            ws.cell(row=linha, column=len(cab)).font = fonte_negrito
            if coluna_motivo:
                ws.cell(row=linha, column=coluna_motivo).alignment = Alignment(wrap_text=True, vertical="top")
            for k in subtotal:
                subtotal[k] += v["por_tipo"].get(k, 0.0)
            linha += 1
        if len(competencias) > 1:
            escrever_linha(
                ws, linha,
                valores_da_linha([f"Subtotal {comp}", None, f"{len(do_mes)} colaborador(es)", None], subtotal, None),
                colunas_moeda, fundo=fundo_subtotal, negrito=True,
            )
            linha += 1
        for k in total_geral:
            total_geral[k] += subtotal[k]

    escrever_linha(
        ws, linha, valores_da_linha(["TOTAL GERAL", None, None, None], total_geral, None),
        colunas_moeda, fundo=fundo_total, negrito=True,
    )
    if not linhas_resumo:
        ws.cell(row=linha + 2, column=1, value="Nenhum desconto no período.").font = fonte_info

    # ---- Aba 2: Detalhamento (cada desconto; Metlife aberto por pessoa) ----
    ws = wb.create_sheet("Detalhamento")
    cab = ["Competência", "Data", "Registro", "Colaborador", "Empresa", "Tipo de desconto", "Descrição / motivo", "Valor", "Registrado por"]
    larguras = [12, 12, 10, 38, 12, 22, 48, 14, 28]
    coluna_valor = 8
    linha_cab = escrever_titulo(ws, "Detalhamento dos descontos", len(cab))
    escrever_cabecalho(ws, linha_cab, cab, larguras)
    linha = linha_cab + 1

    detalhes = []
    for g in dados["por_colaborador"]:
        for e in g["eventos"]:
            detalhes.append((g, e))
    detalhes.sort(key=lambda ge: (chave_competencia(competencia_de(ge[1])), ge[0]["colaborador_nome"], ge[1]["data"]))

    for g, e in detalhes:
        comp = competencia_de(e)
        base = [comp, None if e["competencia"] else date.fromisoformat(e["data"]), g["registro"], g["colaborador_nome"],
                g["empresa_nome"], e["categoria_label"]]
        if e["pessoas"]:
            for pessoa in e["pessoas"]:
                descricao = "Titular" if pessoa["titular"] else f"Dependente: {pessoa['nome']}"
                escrever_linha(ws, linha, base + [descricao, pessoa["valor"], e["registrado_por"]], {coluna_valor})
                linha += 1
        else:
            descricao = e["motivo"] if e["motivo"] != "—" else e["categoria_label"]
            escrever_linha(ws, linha, base + [descricao, e["valor"], e["registrado_por"]], {coluna_valor})
            linha += 1
        if base[1] is not None:
            ws.cell(row=linha - 1, column=2).number_format = "dd/mm/yyyy"

    escrever_linha(
        ws, linha, ["TOTAL GERAL", None, None, None, None, None, None, dados["total_valor"], None],
        {coluna_valor}, fundo=fundo_total, negrito=True,
    )
    if detalhes:
        ws.auto_filter.ref = f"A{linha_cab}:{get_column_letter(len(cab))}{linha - 1}"

    # ---- Aba 3: Totais por tipo ----
    ws = wb.create_sheet("Totais por tipo")
    cab = ["Tipo de desconto", "Lançamentos", "Total descontado"]
    linha_cab = escrever_titulo(ws, "Totais por tipo de desconto", len(cab))
    escrever_cabecalho(ws, linha_cab, cab, [28, 14, 18])
    linha = linha_cab + 1
    for c in dados["por_categoria"]:
        escrever_linha(ws, linha, [c["label"], c["quantidade"], c["total_valor"]], {3})
        linha += 1
    escrever_linha(
        ws, linha, ["TOTAL GERAL", dados["total_lancamentos"], dados["total_valor"]],
        {3}, fundo=fundo_total, negrito=True,
    )

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    nome_arquivo = f"descontos-{periodo['inicio']}-a-{periodo['fim']}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'},
    )


@app.get("/relatorios-dados/faltas-atestados")
def relatorio_faltas_atestados(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    colaborador_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    data_referencia = func.coalesce(ColaboradorEvento.data_inicio, func.date(ColaboradorEvento.criado_em))
    query = (
        db.query(ColaboradorEvento)
        .filter(
            ColaboradorEvento.tipo.in_(["falta", "horas_falta", "atestado"]),
            data_referencia.between(inicio, fim),
        )
    )
    if colaborador_id is not None:
        query = query.filter(ColaboradorEvento.colaborador_id == colaborador_id)

    eventos = query.order_by(data_referencia.asc()).all()

    por_colaborador: dict[int, dict] = {}
    for e in eventos:
        cid = e.colaborador_id
        if cid not in por_colaborador:
            por_colaborador[cid] = {
                "colaborador_id": cid,
                "colaborador_nome": e.colaborador.nome,
                "empresa_nome": e.colaborador.empresa.nome,
                "cargo": e.colaborador.cargo,
                "total_faltas": 0,
                "total_horas_falta": 0.0,
                "total_atestados": 0,
                "eventos": [],
            }
        grupo = por_colaborador[cid]
        if e.tipo == "falta":
            grupo["total_faltas"] += 1
        elif e.tipo == "horas_falta":
            grupo["total_horas_falta"] += e.horas or 0
        else:
            grupo["total_atestados"] += 1
        data_evento = e.data_inicio if e.data_inicio else e.criado_em.date()
        # falta/atestado de um dia so: data final = data inicial
        data_final_evento = e.data_fim if e.data_fim and e.data_fim >= data_evento else data_evento
        if e.tipo == "horas_falta":
            data_final_evento = data_evento
        quantidade_dias = None if e.tipo == "horas_falta" else (data_final_evento - data_evento).days + 1
        grupo["eventos"].append(
            {
                "data": data_evento.isoformat(),
                "data_inicio": data_evento.isoformat(),
                "data_fim": data_final_evento.isoformat(),
                "dias": quantidade_dias,
                "tipo": {"falta": "Falta", "horas_falta": "Horas falta"}.get(e.tipo, "Atestado médico"),
                "horas": e.horas if e.tipo == "horas_falta" else None,
                "descricao": e.descricao or "—",
                "registrado_por": e.registrado_por.nome,
            }
        )

    lista_colaboradores = sorted(por_colaborador.values(), key=lambda g: g["colaborador_nome"])
    for g in lista_colaboradores:
        g["total_horas_falta"] = round(g["total_horas_falta"], 2)

    total_faltas = sum(g["total_faltas"] for g in lista_colaboradores)
    total_horas_falta = round(sum(g["total_horas_falta"] for g in lista_colaboradores), 2)
    total_atestados = sum(g["total_atestados"] for g in lista_colaboradores)

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_faltas": total_faltas,
        "total_horas_falta": total_horas_falta,
        "total_atestados": total_atestados,
        "colaboradores_com_ocorrencia": len(lista_colaboradores),
        "por_colaborador": lista_colaboradores,
    }


@app.get("/relatorios-dados/movimentacao-estoque")
def relatorio_movimentacao_estoque(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    colaborador_id: int | None = None,
    tipo: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    query = db.query(EstoqueMovimento).filter(
        func.date(EstoqueMovimento.criado_em).between(inicio, fim),
    )
    if colaborador_id is not None:
        query = query.filter(EstoqueMovimento.colaborador_id == colaborador_id)
    if tipo in ("entrada", "saida"):
        query = query.filter(EstoqueMovimento.tipo == tipo)

    movimentos = query.order_by(EstoqueMovimento.criado_em.desc()).all()

    total_entradas = sum(m.quantidade for m in movimentos if m.tipo == "entrada")
    total_saidas = sum(m.quantidade for m in movimentos if m.tipo == "saida")

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_entradas": total_entradas,
        "total_saidas": total_saidas,
        "movimentos": [
            {
                "id": m.id,
                "data": m.criado_em.isoformat(),
                "tipo": m.tipo,
                "item": f"{m.item.tipo_peca} {m.item.tamanho}",
                "empresa_nome": m.item.empresa.nome if m.item.empresa_id else "Geral",
                "quantidade": m.quantidade,
                "colaborador_nome": (m.colaborador.nome if m.colaborador else None) or m.entregue_para_nome_manual,
                "motivo": m.motivo,
                "registrado_por": m.registrado_por.nome,
            }
            for m in movimentos
        ],
    }





@app.get("/colaboradores-dados/{colaborador_id}/folha-ponto")
def baixar_folha_ponto(
    colaborador_id: int,
    ano: int,
    mes: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    if mes < 1 or mes > 12:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mes invalido")

    colaborador = _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)

    pdf_bytes = gerar_folha_ponto_pdf(colaborador, ano, mes)

    nome_arquivo = f"folha-ponto-{colaborador.nome.replace(chr(32), chr(45))}-{mes:02d}-{ano}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'},
    )


# ---------------------------------------------------------------------------
# Cronograma de atividades do cliente
# ---------------------------------------------------------------------------

PASTA_UPLOADS_CRONOGRAMAS = Path("uploads/cronogramas")
EXTENSOES_CRONOGRAMA_PERMITIDAS = {".pdf", ".xls", ".xlsx"}


def serializar_cronograma(c: ClienteCronograma) -> dict:
    return {
        "id": c.id,
        "cliente_id": c.cliente_id,
        "responsavel": c.responsavel,
        "funcionario": c.funcionario,
        "carga_horaria": c.carga_horaria,
        "observacoes": c.observacoes,
        "grupos": c.grupos or [],
        "tem_arquivo": c.arquivo_path is not None,
        "arquivo_nome_original": c.arquivo_nome_original,
        "atualizado_em": c.atualizado_em.isoformat(),
        "atualizado_por": c.atualizado_por.nome,
    }


@app.get("/clientes-dados/{cliente_id}/cronograma")
def obter_cronograma_cliente(
    cliente_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    cronograma = db.query(ClienteCronograma).filter_by(cliente_id=cliente_id).first()
    if cronograma is None:
        return None
    return serializar_cronograma(cronograma)


@app.put("/clientes-dados/{cliente_id}/cronograma")
def salvar_cronograma_cliente(
    cliente_id: int,
    dados: ClienteCronogramaUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_cliente")),
):
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)

    cronograma = db.query(ClienteCronograma).filter_by(cliente_id=cliente_id).first()
    if cronograma is None:
        cronograma = ClienteCronograma(cliente_id=cliente_id, atualizado_por_id=usuario.id)
        db.add(cronograma)

    cronograma.responsavel = dados.responsavel
    cronograma.funcionario = dados.funcionario
    cronograma.carga_horaria = dados.carga_horaria
    cronograma.observacoes = dados.observacoes
    if dados.grupos is not None:
        cronograma.grupos = [g.model_dump() for g in dados.grupos]
    cronograma.atualizado_por_id = usuario.id

    db.commit()
    db.refresh(cronograma)
    return serializar_cronograma(cronograma)


@app.post("/clientes-dados/{cliente_id}/cronograma/arquivo")
def enviar_arquivo_cronograma(
    cliente_id: int,
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_cliente")),
):
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)

    extensao = Path(arquivo.filename).suffix.lower()
    if extensao not in EXTENSOES_CRONOGRAMA_PERMITIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O arquivo deve ser PDF ou Excel (.xls/.xlsx)")
    conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_ARQUIVO, "Arquivo maior que 10MB")

    cronograma = db.query(ClienteCronograma).filter_by(cliente_id=cliente_id).first()
    if cronograma is None:
        cronograma = ClienteCronograma(cliente_id=cliente_id, atualizado_por_id=usuario.id)
        db.add(cronograma)
        db.flush()

    if cronograma.arquivo_path and os.path.exists(cronograma.arquivo_path):
        os.remove(cronograma.arquivo_path)

    pasta_cliente = PASTA_UPLOADS_CRONOGRAMAS / str(cliente_id)
    pasta_cliente.mkdir(parents=True, exist_ok=True)
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    caminho_completo = pasta_cliente / nome_arquivo
    caminho_completo.write_bytes(conteudo)

    cronograma.arquivo_path = str(caminho_completo)
    cronograma.arquivo_nome_original = arquivo.filename
    cronograma.atualizado_por_id = usuario.id
    db.commit()
    db.refresh(cronograma)
    return serializar_cronograma(cronograma)


@app.get("/clientes-dados/{cliente_id}/cronograma/arquivo")
def baixar_arquivo_cronograma(
    cliente_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    cronograma = db.query(ClienteCronograma).filter_by(cliente_id=cliente_id).first()
    if cronograma is None or not cronograma.arquivo_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nenhum arquivo anexado")
    return FileResponse(cronograma.arquivo_path, filename=cronograma.arquivo_nome_original or "cronograma")


@app.delete("/clientes-dados/{cliente_id}/cronograma/arquivo", status_code=status.HTTP_204_NO_CONTENT)
def remover_arquivo_cronograma(
    cliente_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_cliente")),
):
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    cronograma = db.query(ClienteCronograma).filter_by(cliente_id=cliente_id).first()
    if cronograma is None or not cronograma.arquivo_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nenhum arquivo anexado")
    if os.path.exists(cronograma.arquivo_path):
        os.remove(cronograma.arquivo_path)
    cronograma.arquivo_path = None
    cronograma.arquivo_nome_original = None
    db.commit()


@app.delete("/clientes-dados/{cliente_id}/cronograma", status_code=status.HTTP_204_NO_CONTENT)
def excluir_cronograma_cliente(
    cliente_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_cliente")),
):
    """Apaga o cronograma inteiro do cliente (digitado + arquivo anexado)."""
    _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    cronograma = db.query(ClienteCronograma).filter_by(cliente_id=cliente_id).first()
    if cronograma is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Este cliente não tem cronograma cadastrado.")
    if cronograma.arquivo_path and os.path.exists(cronograma.arquivo_path):
        os.remove(cronograma.arquivo_path)
    db.delete(cronograma)
    db.commit()


@app.get("/clientes-dados/{cliente_id}/cronograma/pdf")
def baixar_cronograma_pdf(
    cliente_id: int,
    orientacao: str = "paisagem",
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Cronograma digitado em PDF (A4 paisagem ou retrato) pra imprimir ou mandar pro cliente."""
    if orientacao not in ("paisagem", "retrato"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Escolha a orientação retrato ou paisagem.")
    cliente = _cliente_da_carteira_ou_404(db, usuario, cliente_id)
    cronograma = db.query(ClienteCronograma).filter_by(cliente_id=cliente_id).first()
    if cronograma is None or not any((g or {}).get("atividades") for g in (cronograma.grupos or [])):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cadastre ao menos uma atividade no cronograma digitado antes de exportar.",
        )

    pdf_bytes = gerar_cronograma_pdf(cliente, cronograma, orientacao)
    nome_ascii = unicodedata.normalize("NFKD", cliente.nome).encode("ascii", "ignore").decode()
    nome_seguro = re.sub(r"[^A-Za-z0-9]+", "-", nome_ascii).strip("-") or "cliente"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="cronograma-{nome_seguro}.pdf"'},
    )


@app.get("/relatorios-dados/custos-diarios")
def relatorio_custos_diarios(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    tipo: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    query = db.query(CustoDiario).filter(CustoDiario.data.between(inicio, fim))
    if tipo in CHAVES_TIPO_CUSTO_VALIDAS:
        query = query.filter(CustoDiario.tipo == tipo)

    custos = query.order_by(CustoDiario.data.asc()).all()

    total_valor = sum(c.valor for c in custos)
    total_pendente = sum(c.valor for c in custos if not c.reembolsado)
    total_reembolsado = sum(c.valor for c in custos if c.reembolsado)

    por_tipo: dict[str, float] = {}
    por_dia: dict[str, float] = {}
    por_cliente: dict[str, float] = {}
    for c in custos:
        por_tipo[c.tipo] = por_tipo.get(c.tipo, 0) + c.valor
        chave_dia = c.data.isoformat()
        por_dia[chave_dia] = por_dia.get(chave_dia, 0) + c.valor
        if c.cliente:
            nome_cliente = c.cliente.nome
            por_cliente[nome_cliente] = por_cliente.get(nome_cliente, 0) + c.valor

    lista_por_tipo = sorted(
        (
            {"tipo": t, "label": next((x["label"] for x in TIPOS_CUSTO_DIARIO if x["chave"] == t), t), "total": round(v, 2)}
            for t, v in por_tipo.items()
        ),
        key=lambda x: -x["total"],
    )
    lista_por_dia = [{"data": d, "total": round(v, 2)} for d, v in sorted(por_dia.items())]
    lista_por_cliente = sorted(
        ({"cliente_nome": nome, "total": round(v, 2)} for nome, v in por_cliente.items()),
        key=lambda x: -x["total"],
    )

    lista_cobertura_diarias = [
        {
            "data": c.data.isoformat(),
            "colaborador_faltou_nome": c.colaborador.nome if c.colaborador else None,
            "cobertura_colaborador_nome": (c.cobertura_colaborador.nome if c.cobertura_colaborador else None) or c.nome_beneficiario,
            "cliente_nome": c.cliente.nome if c.cliente else None,
            "status_label": next((s["label"] for s in STATUS_DIARIA if s["chave"] == c.status_diaria), c.status_diaria),
        }
        for c in custos
        if c.tipo == "diaria"
    ]

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_valor": round(total_valor, 2),
        "total_pendente": round(total_pendente, 2),
        "total_reembolsado": round(total_reembolsado, 2),
        "por_tipo": lista_por_tipo,
        "por_dia": lista_por_dia,
        "por_cliente": lista_por_cliente,
        "cobertura_diarias": lista_cobertura_diarias,
        "movimentos": [
            {
                "id": c.id,
                "data": c.data.isoformat(),
                "usuario_nome": c.usuario.nome if c.usuario else "—",
                "tipo": c.tipo,
                "tipo_label": next((x["label"] for x in TIPOS_CUSTO_DIARIO if x["chave"] == c.tipo), c.tipo),
                "valor": c.valor,
                "nome_beneficiario": c.nome_beneficiario or (c.usuario.nome if c.usuario else "—"),
                "chave_pix": c.chave_pix,
                "descricao": c.descricao,
                "cliente_nome": c.cliente.nome if c.cliente else None,
                "reembolsado": c.reembolsado,
            }
            for c in custos
        ],
    }


@app.get("/relatorios-dados/custos-diarios/exportar-cobertura-excel")
def exportar_cobertura_diarias_excel(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    """Exporta os custos diarios em .xlsx, no mesmo formato/colunas ja
    usado pela empresa: Empresa, Cobertura, Chave PIX, Cliente, coluna E
    vazia (proposital), VALOR, DATA, Motivo, Faltou/posto de. Inclui
    todos os tipos de lancamento, nao so diarias."""
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else date(hoje.year, hoje.month, 1)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    custos = (
        db.query(CustoDiario)
        .filter(CustoDiario.data.between(inicio, fim))
        .order_by(CustoDiario.data.asc())
        .all()
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Planilha1"

    cabecalhos = ["Empresa", "Cobertura/Reembolso para", "Chave PIX", "Cliente", None, "VALOR", "DATA", "Motivo", "Faltou/posto de"]
    fonte_padrao = Font(name="Calibri", size=11)
    fonte_cabecalho = Font(name="Calibri", size=11, bold=True)
    alinhamento_centro = Alignment(horizontal="center", vertical="center")

    for col_idx, titulo in enumerate(cabecalhos, start=1):
        celula = ws.cell(row=1, column=col_idx, value=titulo)
        celula.font = fonte_cabecalho
        celula.alignment = alinhamento_centro

    for linha_idx, c in enumerate(custos, start=2):
        nome_cobertura = (
            (c.cobertura_colaborador.nome if c.cobertura_colaborador else None)
            or (c.freelancer.nome if c.freelancer else None)
            or c.nome_beneficiario
            or (c.usuario.nome if c.usuario else None)
        )
        motivo = (
            next((s["label"] for s in STATUS_DIARIA if s["chave"] == c.status_diaria), c.status_diaria)
            if c.tipo == "diaria"
            else next((t["label"] for t in TIPOS_CUSTO_DIARIO if t["chave"] == c.tipo), c.tipo)
        )
        empresa_nome = (c.cliente.empresa.nome if c.cliente and c.cliente.empresa else None) or "ESCRITORIO ADM"
        cliente_nome = c.cliente.nome if c.cliente else "ESCRITORIO ADM"

        valores = [
            empresa_nome,
            nome_cobertura,
            c.chave_pix,
            cliente_nome,
            None,  # coluna E fica vazia, como no modelo da empresa
            c.valor,
            c.data,
            motivo,
            c.colaborador.nome if c.colaborador else None,
        ]
        for col_idx, valor in enumerate(valores, start=1):
            celula = ws.cell(row=linha_idx, column=col_idx, value=valor)
            celula.font = fonte_padrao
            if col_idx == 6:  # VALOR
                celula.number_format = '[$-416]"R$"\\ #,##0.00'
            elif col_idx == 7:  # DATA
                celula.number_format = "mm-dd-yy"

    larguras = [16, 28, 33.14, 16, 13, 9.14, 10.71, 21.43, 15.29]
    for col_idx, largura in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = largura

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    nome_arquivo = f"cobertura-diarias-{inicio.isoformat()}-a-{fim.isoformat()}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'},
    )


# ---------------------------------------------------------------------------
# Agendador de tarefas (calendario de lembretes)
# ---------------------------------------------------------------------------

def serializar_tarefa(t: TarefaAgendada) -> dict:
    return {
        "id": t.id,
        "titulo": t.titulo,
        "descricao": t.descricao,
        "data": t.data.isoformat(),
        "concluida": t.concluida,
        "criado_por": t.criado_por.nome,
        "criado_em": t.criado_em.isoformat(),
    }


@app.get("/tarefas-dados")
def listar_tarefas(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    query = db.query(TarefaAgendada).filter(TarefaAgendada.criado_por_id == usuario.id)
    if data_inicio:
        query = query.filter(TarefaAgendada.data >= date.fromisoformat(data_inicio))
    if data_fim:
        query = query.filter(TarefaAgendada.data <= date.fromisoformat(data_fim))
    tarefas = query.order_by(TarefaAgendada.data.asc()).all()
    return [serializar_tarefa(t) for t in tarefas]


@app.get("/tarefas-dados/hoje")
def tarefas_de_hoje(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Tarefas de hoje (ou atrasadas) ainda nao concluidas - pro alerta na entrada do sistema."""
    hoje = date.today()
    tarefas = (
        db.query(TarefaAgendada)
        .filter(
            TarefaAgendada.criado_por_id == usuario.id,
            TarefaAgendada.data <= hoje,
            TarefaAgendada.concluida.is_(False),
        )
        .order_by(TarefaAgendada.data.asc())
        .all()
    )
    return [serializar_tarefa(t) for t in tarefas]


@app.post("/tarefas-dados", status_code=status.HTTP_201_CREATED)
def criar_tarefa(
    dados: TarefaAgendadaCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    titulo = dados.titulo.strip()
    if not titulo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe um título")

    tarefa = TarefaAgendada(
        titulo=titulo,
        descricao=dados.descricao.strip() if dados.descricao else None,
        data=date.fromisoformat(dados.data),
        criado_por_id=usuario.id,
    )
    db.add(tarefa)
    db.commit()
    db.refresh(tarefa)
    return serializar_tarefa(tarefa)


@app.patch("/tarefas-dados/{tarefa_id}")
def editar_tarefa(
    tarefa_id: int,
    dados: TarefaAgendadaUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    tarefa = db.get(TarefaAgendada, tarefa_id)
    if tarefa is None or tarefa.criado_por_id != usuario.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarefa nao encontrada")

    campos = dados.model_dump(exclude_unset=True)
    if "titulo" in campos:
        novo_titulo = campos["titulo"].strip()
        if not novo_titulo:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Título não pode ficar vazio")
        tarefa.titulo = novo_titulo
    if "descricao" in campos:
        tarefa.descricao = campos["descricao"].strip() if campos["descricao"] else None
    if "data" in campos:
        tarefa.data = date.fromisoformat(campos["data"])
    if "concluida" in campos:
        tarefa.concluida = campos["concluida"]

    db.commit()
    db.refresh(tarefa)
    return serializar_tarefa(tarefa)


@app.delete("/tarefas-dados/{tarefa_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_tarefa(
    tarefa_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    tarefa = db.get(TarefaAgendada, tarefa_id)
    if tarefa is None or tarefa.criado_por_id != usuario.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarefa nao encontrada")
    db.delete(tarefa)
    db.commit()


# ---------------------------------------------------------------------------
# Vagas Abertas (mural de vagas de emprego)
# ---------------------------------------------------------------------------

def serializar_vaga(v: VagaAberta) -> dict:
    return {
        "id": v.id,
        "titulo": v.titulo,
        "descricao": v.descricao,
        "cliente_id": v.cliente_id,
        "cliente_nome": v.cliente.nome if v.cliente else None,
        "aberta": v.aberta,
        "criado_por_id": v.criado_por_id,
        "criado_por_nome": v.criado_por.nome,
        "criado_em": v.criado_em.isoformat(),
    }


@app.get("/vagas-dados")
def listar_vagas(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    vagas = db.query(VagaAberta).order_by(VagaAberta.aberta.desc(), VagaAberta.criado_em.desc()).all()
    return [serializar_vaga(v) for v in vagas]


@app.post("/vagas-dados", status_code=status.HTTP_201_CREATED)
def criar_vaga(
    dados: VagaAbertaCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    titulo = dados.titulo.strip()
    descricao = dados.descricao.strip()
    if not titulo or not descricao:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Preencha o título e a descrição")
    if dados.cliente_id is not None and db.get(Cliente, dados.cliente_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")

    vaga = VagaAberta(titulo=titulo, descricao=descricao, cliente_id=dados.cliente_id, criado_por_id=usuario.id)
    db.add(vaga)
    db.commit()
    db.refresh(vaga)
    return serializar_vaga(vaga)


@app.patch("/vagas-dados/{vaga_id}")
def editar_vaga(
    vaga_id: int,
    dados: VagaAbertaUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    vaga = db.get(VagaAberta, vaga_id)
    if vaga is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vaga nao encontrada")
    if vaga.criado_por_id != usuario.id and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só quem criou (ou o escritório) pode editar essa vaga")

    campos = dados.model_dump(exclude_unset=True)
    if "titulo" in campos:
        novo_titulo = campos["titulo"].strip()
        if not novo_titulo:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Título não pode ficar vazio")
        vaga.titulo = novo_titulo
    if "descricao" in campos:
        nova_descricao = campos["descricao"].strip()
        if not nova_descricao:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Descrição não pode ficar vazia")
        vaga.descricao = nova_descricao
    if "cliente_id" in campos:
        if campos["cliente_id"] is not None and db.get(Cliente, campos["cliente_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")
        vaga.cliente_id = campos["cliente_id"]
    if "aberta" in campos:
        vaga.aberta = campos["aberta"]

    db.commit()
    db.refresh(vaga)
    return serializar_vaga(vaga)


@app.delete("/vagas-dados/{vaga_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_vaga(
    vaga_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    vaga = db.get(VagaAberta, vaga_id)
    if vaga is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vaga nao encontrada")
    if vaga.criado_por_id != usuario.id and usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só quem criou (ou o escritório) pode excluir essa vaga")
    db.delete(vaga)
    db.commit()


@app.get("/chamados-dados/nao-vistos")
def contar_chamados_nao_vistos(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Conta chamados visiveis pro usuario que foram criados ou tiveram o status
    alterado desde a ultima vez que ele viu a tela de Ocorrencias - usado pro
    balaozinho vermelho de notificacao no menu."""
    query = db.query(Chamado)

    if usuario.papel == "supervisor":
        query = query.filter(
            (Chamado.aberto_por_id == usuario.id) | (Chamado.responsavel_id == usuario.id)
        )

    if usuario.ocorrencias_vistas_em is not None:
        query = query.filter(Chamado.atualizado_em > usuario.ocorrencias_vistas_em)

    return {"total": query.count()}


@app.post("/chamados-dados/marcar-vistos")
def marcar_chamados_vistos(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    usuario.ocorrencias_vistas_em = datetime.now(timezone.utc)
    db.commit()


@app.get("/relatorios-dados/postos-vagos")
def relatorio_postos_vagos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    """Vagas ativas no Mapa de Servico marcadas como POSTO VAGO - seja porque
    um colaborador foi desligado/afastado (substituicao automatica) ou porque
    um supervisor marcou manualmente. Mostra por dia da semana/turno, com o
    ultimo colaborador que estava la e o motivo, se disponivel."""
    posto_vago = db.query(Colaborador).filter_by(eh_posto_vago=True).first()
    if posto_vago is None:
        return {"total": 0, "postos": []}

    query_horarios = (
        db.query(HorarioServico)
        .filter(HorarioServico.colaborador_id == posto_vago.id, _vinculo_vigente())
        .join(Cliente)
        .filter(Cliente.ativo.is_(True))
    )
    if usuario.papel != "escritorio":
        query_horarios = query_horarios.filter(Cliente.supervisor_id == usuario.id)
    horarios_vagos = query_horarios.order_by(HorarioServico.data_inicio.asc()).all()

    postos_vagos = []
    for h in horarios_vagos:
        ultimo_encerramento = (
            db.query(HistoricoMapaServico)
            .filter(
                HistoricoMapaServico.cliente_id == h.cliente_id,
                HistoricoMapaServico.tipo_evento == "encerrado",
                HistoricoMapaServico.dia_semana == h.dia_semana,
                HistoricoMapaServico.turno == h.turno,
            )
            .order_by(HistoricoMapaServico.criado_em.desc())
            .first()
        )

        postos_vagos.append({
            "horario_id": h.id,
            "cliente_id": h.cliente_id,
            "cliente_nome": h.cliente.nome,
            "empresa_nome": h.cliente.empresa.nome,
            "dia_semana": h.dia_semana,
            "dia_semana_label": DIAS_SEMANA_LABEL.get(h.dia_semana, h.dia_semana),
            "turno": h.turno,
            "ultimo_colaborador_nome": ultimo_encerramento.colaborador.nome if ultimo_encerramento else None,
            "motivo": ultimo_encerramento.motivo if ultimo_encerramento else None,
            "vago_desde": h.data_inicio.isoformat(),
        })

    return {"total": len(postos_vagos), "postos": postos_vagos}


@app.get("/dashboard/postos-vagos-amanha")
def alerta_postos_vagos_amanha(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Avisa 1 dia antes: quais clientes vao amanhecer com posto vago amanha
    (baseado no dia da semana do horario marcado como POSTO VAGO). Mostra se
    ja foi confirmado/reconhecido por algum supervisor."""
    posto_vago = db.query(Colaborador).filter_by(eh_posto_vago=True).first()
    if posto_vago is None:
        return {"total": 0, "avisos": []}

    amanha = date.today() + timedelta(days=1)
    dia_semana_amanha = DIAS_SEMANA_ORDEM[amanha.weekday()]

    query_horarios = (
        db.query(HorarioServico)
        .filter(
            HorarioServico.colaborador_id == posto_vago.id,
            _vinculo_vigente_em(amanha),
            HorarioServico.dia_semana == dia_semana_amanha,
        )
        .join(Cliente)
        .filter(Cliente.ativo.is_(True))
    )
    if usuario.papel != "escritorio":
        query_horarios = query_horarios.filter(Cliente.supervisor_id == usuario.id)
    horarios_amanha = query_horarios.all()

    confirmacoes = {
        c.cliente_id
        for c in db.query(ConfirmacaoPostoVago).filter(ConfirmacaoPostoVago.data_alvo == amanha).all()
    }

    avisos = [
        {
            "cliente_id": h.cliente_id,
            "cliente_nome": h.cliente.nome,
            "turno": h.turno,
            "data_alvo": amanha.isoformat(),
            "confirmado": h.cliente_id in confirmacoes,
        }
        for h in horarios_amanha
    ]

    return {"total": len(avisos), "avisos": avisos}


@app.post("/dashboard/confirmar-posto-vago-amanha")
def confirmar_posto_vago_amanha(
    cliente_id: int = Body(..., embed=True),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    if db.get(Cliente, cliente_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")

    amanha = date.today() + timedelta(days=1)
    ja_confirmado = (
        db.query(ConfirmacaoPostoVago)
        .filter(ConfirmacaoPostoVago.cliente_id == cliente_id, ConfirmacaoPostoVago.data_alvo == amanha)
        .first()
    )
    if ja_confirmado is None:
        db.add(ConfirmacaoPostoVago(cliente_id=cliente_id, data_alvo=amanha, confirmado_por_id=usuario.id))
        db.commit()
        return {"confirmado": True}
    else:
        db.delete(ja_confirmado)
        db.commit()
        return {"confirmado": False}


# ---------------------------------------------------------------------------
# Supervisão (registro de visitas dos supervisores aos clientes)
# ---------------------------------------------------------------------------

def serializar_visita(v: VisitaSupervisao) -> dict:
    return {
        "id": v.id,
        "cliente_id": v.cliente_id,
        "cliente_nome": v.cliente.nome,
        "supervisor_id": v.supervisor_id,
        "supervisor_nome": v.supervisor.nome,
        "data_visita": v.data_visita.isoformat(),
        "pessoa_com_quem_falou": v.pessoa_com_quem_falou,
        "observacoes": v.observacoes,
        "acoes": v.acoes,
        "criado_em": v.criado_em.isoformat(),
    }


def _pode_gerenciar_visita(usuario: Usuario, visita: VisitaSupervisao) -> bool:
    return visita.supervisor_id == usuario.id or usuario.papel == "escritorio"


@app.get("/visitas-supervisao")
def listar_visitas_supervisao(
    cliente_id: int | None = None,
    supervisor_id: int | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    query = db.query(VisitaSupervisao)
    if usuario.papel != "escritorio":
        query = query.filter(VisitaSupervisao.supervisor_id == usuario.id)
    if cliente_id is not None:
        query = query.filter(VisitaSupervisao.cliente_id == cliente_id)
    if supervisor_id is not None:
        query = query.filter(VisitaSupervisao.supervisor_id == supervisor_id)
    if data_inicio:
        query = query.filter(VisitaSupervisao.data_visita >= date.fromisoformat(data_inicio))
    if data_fim:
        query = query.filter(VisitaSupervisao.data_visita <= date.fromisoformat(data_fim))
    visitas = query.order_by(VisitaSupervisao.data_visita.desc(), VisitaSupervisao.criado_em.desc()).all()
    return [serializar_visita(v) for v in visitas]


@app.post("/visitas-supervisao", status_code=status.HTTP_201_CREATED)
def criar_visita_supervisao(
    dados: VisitaSupervisaoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    if db.get(Cliente, dados.cliente_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")

    try:
        data_visita = date.fromisoformat(dados.data_visita)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data invalida")

    visita = VisitaSupervisao(
        cliente_id=dados.cliente_id,
        supervisor_id=usuario.id,
        data_visita=data_visita,
        pessoa_com_quem_falou=(dados.pessoa_com_quem_falou or "").strip() or None,
        observacoes=(dados.observacoes or "").strip() or None,
        acoes=(dados.acoes or "").strip() or None,
    )
    db.add(visita)
    db.commit()
    db.refresh(visita)
    return serializar_visita(visita)


@app.patch("/visitas-supervisao/{visita_id}")
def editar_visita_supervisao(
    visita_id: int,
    dados: VisitaSupervisaoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    visita = db.get(VisitaSupervisao, visita_id)
    if visita is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visita nao encontrada")
    if not _pode_gerenciar_visita(usuario, visita):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só quem registrou (ou o escritório) pode editar essa visita")

    campos = dados.model_dump(exclude_unset=True)
    if "cliente_id" in campos:
        if db.get(Cliente, campos["cliente_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente invalido")
        visita.cliente_id = campos["cliente_id"]
    if "data_visita" in campos:
        try:
            visita.data_visita = date.fromisoformat(campos["data_visita"])
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data invalida")
    if "pessoa_com_quem_falou" in campos:
        visita.pessoa_com_quem_falou = (campos["pessoa_com_quem_falou"] or "").strip() or None
    if "observacoes" in campos:
        visita.observacoes = (campos["observacoes"] or "").strip() or None
    if "acoes" in campos:
        visita.acoes = (campos["acoes"] or "").strip() or None

    db.commit()
    db.refresh(visita)
    return serializar_visita(visita)


@app.delete("/visitas-supervisao/{visita_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_visita_supervisao(
    visita_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    visita = db.get(VisitaSupervisao, visita_id)
    if visita is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visita nao encontrada")
    if not _pode_gerenciar_visita(usuario, visita):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só quem registrou (ou o escritório) pode excluir essa visita")
    db.delete(visita)
    db.commit()


@app.get("/relatorios-dados/ultima-visita-por-cliente")
def relatorio_ultima_visita_por_cliente(
    cliente_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Pra cada cliente ativo, mostra a data da ultima visita registrada
    (ou nunca, se nenhuma visita foi feita) - ordenado do mais tempo sem
    visita pro mais recente, pra facilitar identificar quem precisa de
    atencao. Supervisor ve so os proprios clientes; escritorio ve todos."""
    query = db.query(Cliente).filter(Cliente.ativo.is_(True))
    if usuario.papel != "escritorio":
        query = query.filter(Cliente.supervisor_id == usuario.id)
    if cliente_id is not None:
        query = query.filter(Cliente.id == cliente_id)
    clientes_ativos = query.all()

    ultimas_visitas = dict(
        db.query(VisitaSupervisao.cliente_id, func.max(VisitaSupervisao.data_visita))
        .group_by(VisitaSupervisao.cliente_id)
        .all()
    )

    linhas = []
    for cliente in clientes_ativos:
        ultima_data = ultimas_visitas.get(cliente.id)
        dias_sem_visita = (date.today() - ultima_data).days if ultima_data else None
        linhas.append({
            "cliente_id": cliente.id,
            "cliente_nome": cliente.nome,
            "empresa_nome": cliente.empresa.nome,
            "supervisor_nome": cliente.supervisor.nome if cliente.supervisor else None,
            "ultima_visita": ultima_data.isoformat() if ultima_data else None,
            "dias_sem_visita": dias_sem_visita,
        })

    # visitados mais recentemente no topo, nunca visitados no fundo (mais critico, mas por ultimo na lista)
    linhas.sort(key=lambda l: l["dias_sem_visita"] if l["dias_sem_visita"] is not None else float("inf"))
    return {"total_clientes": len(linhas), "clientes": linhas}


@app.get("/relatorios-dados/estabilidade-posto")
def relatorio_estabilidade_posto(
    data_inicio: str | None = None,
    data_fim: str | None = None,
    cliente_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("relatorios")),
):
    """Mede rotatividade de colaboradores por posto a partir do log de
    historico do mapa de servico: quanto mais encerramento de vinculo um
    cliente acumula no periodo, mais instavel e o posto dele."""
    hoje = date.today()
    inicio = date.fromisoformat(data_inicio) if data_inicio else hoje - timedelta(days=90)
    fim = date.fromisoformat(data_fim) if data_fim else hoje
    if inicio > fim:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data inicial nao pode ser depois da final")

    query = db.query(HistoricoMapaServico).filter(func.date(HistoricoMapaServico.criado_em).between(inicio, fim))
    if cliente_id is not None:
        query = query.filter(HistoricoMapaServico.cliente_id == cliente_id)

    eventos = query.order_by(HistoricoMapaServico.criado_em.desc()).all()

    por_tipo: dict[str, int] = {}
    por_dia: dict[str, int] = {}
    por_cliente: dict[int, dict] = {}
    for e in eventos:
        por_tipo[e.tipo_evento] = por_tipo.get(e.tipo_evento, 0) + 1
        chave_dia = e.criado_em.date().isoformat()
        por_dia[chave_dia] = por_dia.get(chave_dia, 0) + 1
        registro = por_cliente.setdefault(e.cliente_id, {
            "cliente_id": e.cliente_id,
            "cliente_nome": e.cliente.nome,
            "iniciados": 0,
            "encerrados": 0,
            "editados": 0,
            "total_eventos": 0,
        })
        registro["total_eventos"] += 1
        if e.tipo_evento == "iniciado":
            registro["iniciados"] += 1
        elif e.tipo_evento == "encerrado":
            registro["encerrados"] += 1
        elif e.tipo_evento == "editado":
            registro["editados"] += 1

    lista_por_cliente = sorted(por_cliente.values(), key=lambda x: (-x["encerrados"], -x["total_eventos"]))
    lista_por_tipo = [
        {"tipo_evento": t, "label": TIPO_EVENTO_MAPA_LABEL.get(t, t), "total": v}
        for t, v in sorted(por_tipo.items(), key=lambda x: -x[1])
    ]

    lista_por_dia = []
    dia_cursor = inicio
    while dia_cursor <= fim:
        chave_dia = dia_cursor.isoformat()
        lista_por_dia.append({"data": chave_dia, "total": por_dia.get(chave_dia, 0)})
        dia_cursor += timedelta(days=1)

    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "total_eventos": len(eventos),
        "por_tipo_evento": lista_por_tipo,
        "por_dia": lista_por_dia,
        "por_cliente": lista_por_cliente,
        "eventos": [
            {
                "id": e.id,
                "data": e.criado_em.isoformat(),
                "cliente_id": e.cliente_id,
                "cliente_nome": e.cliente.nome,
                "colaborador_nome": e.colaborador.nome,
                "tipo_evento": e.tipo_evento,
                "tipo_evento_label": TIPO_EVENTO_MAPA_LABEL.get(e.tipo_evento, e.tipo_evento),
                "motivo": e.motivo,
                "registrado_por_nome": e.registrado_por.nome,
            }
            for e in eventos[:200]
        ],
    }


# ---------------------------------------------------------------------------
# Visita comercial (locais novos: prospeccao ou orcamento aprovado)
# ---------------------------------------------------------------------------

ORIGENS_VISITA_COMERCIAL = [
    {"chave": "prospeccao", "label": "Prospecção"},
    {"chave": "orcamento_aprovado", "label": "Orçamento aprovado"},
]
CHAVES_ORIGEM_VISITA_COMERCIAL = {o["chave"] for o in ORIGENS_VISITA_COMERCIAL}

STATUS_VISITA_COMERCIAL = [
    {"chave": "solicitada", "label": "Solicitada"},
    {"chave": "visitada", "label": "Visitada"},
    {"chave": "proposta_enviada", "label": "Proposta enviada"},
    {"chave": "fechada", "label": "Fechada"},
    {"chave": "perdida", "label": "Perdida"},
]
CHAVES_STATUS_VISITA_COMERCIAL = {s["chave"] for s in STATUS_VISITA_COMERCIAL}

TIPOS_SERVICO_COMERCIAL = [
    {"chave": "limpeza", "label": "Limpeza / conservação"},
    {"chave": "portaria", "label": "Portaria"},
    {"chave": "zeladoria", "label": "Zeladoria"},
    {"chave": "recepcao", "label": "Recepção"},
    {"chave": "jardinagem", "label": "Jardinagem"},
    {"chave": "manutencao", "label": "Manutenção predial"},
    {"chave": "outros", "label": "Outros"},
]
CHAVES_TIPO_SERVICO_COMERCIAL = {t["chave"] for t in TIPOS_SERVICO_COMERCIAL}

PASTA_UPLOADS_VISITAS_COMERCIAIS = Path("uploads/visitas_comerciais")
PASTA_UPLOADS_VISITAS_COMERCIAIS.mkdir(parents=True, exist_ok=True)

# quem ve o balao vermelho no menu Visita Comercial quando um supervisor
# cadastra visita - pelo inicio do e-mail de login (a Caroline usa a conta gerencia@cordsul...)
EMAILS_ALERTA_VISITA_COMERCIAL = ["gerencia@cordsul"]

PASTA_UPLOADS_AUDIOS_VISITAS = PASTA_UPLOADS_VISITAS_COMERCIAIS / "audios"
EXTENSOES_AUDIO_PERMITIDAS = {".webm", ".ogg", ".mp4", ".m4a", ".mp3", ".wav", ".aac"}
TAMANHO_MAXIMO_AUDIO = 3 * 1024 * 1024  # 3 MB (30s gravando no celular fica bem abaixo)

# campos de texto livre da visita comercial -> tamanho maximo da coluna
CAMPOS_TEXTO_VISITA_COMERCIAL = {
    "endereco": 300,
    "bairro": 100,
    "cidade": 100,
    "contato_nome": 150,
    "contato_cargo": 100,
    "contato_telefone": 50,
    "contato_email": 150,
    "horarios": 300,
    "observacoes": 2000,
    "proximo_passo": 500,
    "motivo_perda": 500,
}
CAMPOS_DATA_VISITA_COMERCIAL = {
    "data_prevista": "Data prevista",
    "data_visita": "Data da visita",
    "data_retorno": "Data de retorno",
}


def _label_por_chave(lista: list[dict], chave: str | None) -> str | None:
    if chave is None:
        return None
    return next((item["label"] for item in lista if item["chave"] == chave), chave)


def serializar_visita_comercial(v: VisitaComercial) -> dict:
    hoje = hoje_brasilia()
    return {
        "id": v.id,
        "origem": v.origem,
        "origem_label": _label_por_chave(ORIGENS_VISITA_COMERCIAL, v.origem),
        "status": v.status,
        "status_label": _label_por_chave(STATUS_VISITA_COMERCIAL, v.status),
        "empresa_id": v.empresa_id,
        "empresa_nome": v.empresa.nome if v.empresa else None,
        "nome_local": v.nome_local,
        "endereco": v.endereco,
        "bairro": v.bairro,
        "cidade": v.cidade,
        "contato_nome": v.contato_nome,
        "contato_cargo": v.contato_cargo,
        "contato_telefone": v.contato_telefone,
        "contato_email": v.contato_email,
        "data_prevista": v.data_prevista.isoformat() if v.data_prevista else None,
        "data_visita": v.data_visita.isoformat() if v.data_visita else None,
        "tipo_servico": v.tipo_servico,
        "tipo_servico_label": _label_por_chave(TIPOS_SERVICO_COMERCIAL, v.tipo_servico),
        "qtd_postos": v.qtd_postos,
        "horarios": v.horarios,
        "valor_estimado": v.valor_estimado,
        "observacoes": v.observacoes,
        "proximo_passo": v.proximo_passo,
        "data_retorno": v.data_retorno.isoformat() if v.data_retorno else None,
        "motivo_perda": v.motivo_perda,
        "responsavel_id": v.responsavel_id,
        "responsavel_nome": v.responsavel.nome,
        "criado_por_id": v.criado_por_id,
        "criado_por_nome": v.criado_por.nome,
        "cliente_id": v.cliente_id,
        "cliente_nome": v.cliente.nome if v.cliente else None,
        # solicitada e a data prevista ja passou sem ninguem registrar a visita
        "visita_atrasada": v.status == "solicitada" and v.data_prevista is not None and v.data_prevista < hoje,
        # em negociacao e a data combinada de retorno chegou
        "retorno_vencido": (
            v.status in ("visitada", "proposta_enviada") and v.data_retorno is not None and v.data_retorno <= hoje
        ),
        "anexos": [
            {
                "id": a.id,
                "nome_original": a.arquivo_nome_original,
                "enviado_por_nome": a.enviado_por.nome,
                "criado_em": a.criado_em.isoformat(),
            }
            for a in v.anexos
        ],
        "audios": [serializar_audio_visita(a) for a in v.audios],
        "criado_em": v.criado_em.isoformat(),
        "atualizado_em": v.atualizado_em.isoformat() if v.atualizado_em else None,
    }


def serializar_audio_visita(a: VisitaComercialAudio) -> dict:
    return {
        "id": a.id,
        "status_transcricao": a.status_transcricao,
        "transcricao": a.transcricao,
        "erro_transcricao": a.erro_transcricao,
        "campos_preenchidos": a.campos_preenchidos or [],
        "duracao_segundos": a.duracao_segundos,
        "audio_disponivel": a.arquivo_path is not None,
        "audio_apagado_em": a.audio_apagado_em.isoformat() if a.audio_apagado_em else None,
        "enviado_por_id": a.enviado_por_id,
        "enviado_por_nome": a.enviado_por.nome,
        "criado_em": a.criado_em.isoformat(),
    }


def _pode_ver_visita_comercial(usuario: Usuario, visita: VisitaComercial) -> bool:
    return usuario.papel == "escritorio" or usuario.id in (visita.responsavel_id, visita.criado_por_id)


def _buscar_visita_comercial(db: Session, visita_id: int, usuario: Usuario) -> VisitaComercial:
    visita = db.get(VisitaComercial, visita_id)
    if visita is None or not _pode_ver_visita_comercial(usuario, visita):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visita comercial não encontrada")
    return visita


def _aplicar_campos_visita_comercial(db: Session, visita: VisitaComercial, campos: dict, usuario: Usuario) -> None:
    """Valida e grava na visita os campos enviados (criacao ou edicao). O
    status final e conferido depois, em _validar_status_visita_comercial."""
    if "origem" in campos:
        if campos["origem"] not in CHAVES_ORIGEM_VISITA_COMERCIAL:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Origem da visita inválida")
        visita.origem = campos["origem"]

    if "nome_local" in campos:
        nome = (campos["nome_local"] or "").strip()
        if not nome:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do local visitado")
        visita.nome_local = nome[:200]

    if "status" in campos and campos["status"] is not None:
        if campos["status"] not in CHAVES_STATUS_VISITA_COMERCIAL:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status da visita inválido")
        visita.status = campos["status"]

    if "empresa_id" in campos:
        if campos["empresa_id"] is not None and db.get(Empresa, campos["empresa_id"]) is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa inválida")
        visita.empresa_id = campos["empresa_id"]

    if "tipo_servico" in campos:
        tipo = campos["tipo_servico"] or None
        if tipo is not None and tipo not in CHAVES_TIPO_SERVICO_COMERCIAL:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de serviço inválido")
        visita.tipo_servico = tipo

    if "qtd_postos" in campos:
        if campos["qtd_postos"] is not None and campos["qtd_postos"] < 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A quantidade de postos não pode ser negativa")
        visita.qtd_postos = campos["qtd_postos"]

    if "valor_estimado" in campos:
        if campos["valor_estimado"] is not None and campos["valor_estimado"] < 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O valor estimado não pode ser negativo")
        visita.valor_estimado = campos["valor_estimado"]

    for campo, tamanho in CAMPOS_TEXTO_VISITA_COMERCIAL.items():
        if campo in campos:
            valor = (campos[campo] or "").strip()
            setattr(visita, campo, valor[:tamanho] or None)

    for campo, rotulo in CAMPOS_DATA_VISITA_COMERCIAL.items():
        if campo in campos:
            if not campos[campo]:
                setattr(visita, campo, None)
                continue
            try:
                setattr(visita, campo, date.fromisoformat(campos[campo]))
            except ValueError:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{rotulo} inválida")

    if "responsavel_id" in campos and campos["responsavel_id"] is not None:
        if campos["responsavel_id"] != visita.responsavel_id and usuario.papel != "escritorio":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só o escritório pode trocar o responsável pela visita")
        responsavel = db.get(Usuario, campos["responsavel_id"])
        if responsavel is None or not responsavel.ativo:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Responsável inválido")
        visita.responsavel_id = responsavel.id


def _validar_status_visita_comercial(visita: VisitaComercial, status_enviado: bool) -> None:
    # registrar a data da visita numa solicitacao ja a move pra "visitada",
    # a nao ser que o usuario tenha escolhido outro status na mesma hora
    if visita.status == "solicitada" and visita.data_visita is not None and not status_enviado:
        visita.status = "visitada"
    if visita.status == "visitada" and visita.data_visita is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a data em que a visita foi feita")
    if visita.status == "perdida" and not visita.motivo_perda:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o motivo da perda")
    if visita.status != "perdida":
        visita.motivo_perda = None


def _recebe_alerta_visita_comercial(usuario: Usuario) -> bool:
    email = (usuario.email or "").lower()
    return any(email.startswith(prefixo) for prefixo in EMAILS_ALERTA_VISITA_COMERCIAL)


@app.get("/visitas-comerciais-opcoes")
def opcoes_visita_comercial(usuario: Usuario = Depends(usuario_atual)):
    return {
        "origens": ORIGENS_VISITA_COMERCIAL,
        "status": STATUS_VISITA_COMERCIAL,
        "tipos_servico": TIPOS_SERVICO_COMERCIAL,
    }


@app.get("/visitas-comerciais-dados")
def listar_visitas_comerciais(
    status_visita: str | None = None,
    origem: str | None = None,
    responsavel_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Supervisor ve as visitas em que e responsavel ou que ele mesmo
    cadastrou; escritorio ve todas."""
    query = db.query(VisitaComercial)
    if usuario.papel != "escritorio":
        query = query.filter(
            (VisitaComercial.responsavel_id == usuario.id) | (VisitaComercial.criado_por_id == usuario.id)
        )
    if status_visita:
        query = query.filter(VisitaComercial.status == status_visita)
    if origem:
        query = query.filter(VisitaComercial.origem == origem)
    if responsavel_id is not None:
        query = query.filter(VisitaComercial.responsavel_id == responsavel_id)
    visitas = query.order_by(VisitaComercial.criado_em.desc()).all()
    return [serializar_visita_comercial(v) for v in visitas]


@app.get("/visitas-comerciais-dados/nao-vistas")
def contar_visitas_comerciais_nao_vistas(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    """Balao vermelho do menu Visita Comercial: visitas cadastradas por
    supervisores desde a ultima vez que o usuario abriu a tela. So conta pra
    quem esta em EMAILS_ALERTA_VISITA_COMERCIAL; os demais sempre recebem 0."""
    if not _recebe_alerta_visita_comercial(usuario):
        return {"total": 0}
    query = (
        db.query(VisitaComercial)
        .join(Usuario, VisitaComercial.criado_por_id == Usuario.id)
        .filter(Usuario.papel == "supervisor", VisitaComercial.criado_por_id != usuario.id)
    )
    if usuario.visitas_comerciais_vistas_em is not None:
        query = query.filter(VisitaComercial.criado_em > usuario.visitas_comerciais_vistas_em)
    return {"total": query.count()}


@app.post("/visitas-comerciais-dados/marcar-vistas")
def marcar_visitas_comerciais_vistas(db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_atual)):
    usuario.visitas_comerciais_vistas_em = datetime.now(timezone.utc)
    db.commit()


@app.get("/visitas-comerciais-dados/{visita_id}")
def detalhe_visita_comercial(
    visita_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    return serializar_visita_comercial(_buscar_visita_comercial(db, visita_id, usuario))


@app.post("/visitas-comerciais-dados", status_code=status.HTTP_201_CREATED)
def criar_visita_comercial(
    dados: VisitaComercialCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Supervisor cadastra a visita como responsavel dele mesmo. O escritorio
    pode solicitar a visita pra outra pessoa (escolhendo o responsavel) -
    sem data de visita ela nasce como "solicitada" e fica pendente pra ele."""
    campos = dados.model_dump()
    if usuario.papel != "escritorio" or campos.get("responsavel_id") is None:
        campos["responsavel_id"] = usuario.id
    # a tela nao pergunta mais a origem: quem pede a visita e o escritorio
    # (orcamento aprovado); quando o proprio supervisor cadastra, e prospeccao
    if not campos.get("origem"):
        campos["origem"] = "orcamento_aprovado" if usuario.papel == "escritorio" else "prospeccao"

    visita = VisitaComercial(
        origem=campos["origem"],
        nome_local=dados.nome_local,
        status="solicitada",
        responsavel_id=usuario.id,
        criado_por_id=usuario.id,
    )
    _aplicar_campos_visita_comercial(db, visita, campos, usuario)
    _validar_status_visita_comercial(visita, status_enviado=dados.status is not None)
    if visita.status == "fechada":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cadastre a visita primeiro e depois use \"Converter em cliente\" para fechar")

    db.add(visita)
    db.commit()
    db.refresh(visita)
    return serializar_visita_comercial(visita)


@app.patch("/visitas-comerciais-dados/{visita_id}")
def editar_visita_comercial(
    visita_id: int,
    dados: VisitaComercialUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    visita = _buscar_visita_comercial(db, visita_id, usuario)
    campos = dados.model_dump(exclude_unset=True)
    if visita.cliente_id is not None and campos.get("status") not in (None, "fechada"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Essa visita já virou cliente e não pode mudar de status")
    if campos.get("status") == "fechada" and visita.status != "fechada":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Para fechar, use \"Converter em cliente\"")

    _aplicar_campos_visita_comercial(db, visita, campos, usuario)
    _validar_status_visita_comercial(visita, status_enviado=campos.get("status") is not None)

    db.commit()
    db.refresh(visita)
    return serializar_visita_comercial(visita)


@app.delete("/visitas-comerciais-dados/{visita_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_visita_comercial(
    visita_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    visita = _buscar_visita_comercial(db, visita_id, usuario)
    if usuario.papel != "escritorio" and visita.criado_por_id != usuario.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só quem cadastrou (ou o escritório) pode excluir essa visita")

    for anexo in visita.anexos:
        if os.path.exists(anexo.arquivo_path):
            os.remove(anexo.arquivo_path)
    for audio in visita.audios:
        if audio.arquivo_path and os.path.exists(audio.arquivo_path):
            os.remove(audio.arquivo_path)
    db.delete(visita)
    db.commit()


@app.post("/visitas-comerciais-dados/{visita_id}/anexos", status_code=status.HTTP_201_CREATED)
def adicionar_anexos_visita_comercial(
    visita_id: int,
    arquivos: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Fotos do local e documentos (planta, orcamento) - podem ser anexados
    a qualquer momento, por qualquer um que enxerga a visita."""
    visita = _buscar_visita_comercial(db, visita_id, usuario)

    novos_anexos = []
    for arquivo in arquivos:
        if not arquivo.filename:
            continue
        arquivo_path, arquivo_nome = _salvar_arquivo_upload(arquivo, visita.id, PASTA_UPLOADS_VISITAS_COMERCIAIS)
        anexo = VisitaComercialAnexo(
            visita_comercial_id=visita.id,
            arquivo_path=arquivo_path,
            arquivo_nome_original=arquivo_nome,
            enviado_por_id=usuario.id,
        )
        db.add(anexo)
        novos_anexos.append(anexo)

    if not novos_anexos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nenhum arquivo válido enviado")

    db.commit()
    db.refresh(visita)
    return serializar_visita_comercial(visita)


@app.get("/visitas-comerciais-dados/anexos/{anexo_id}")
def baixar_anexo_visita_comercial(
    anexo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    anexo = db.get(VisitaComercialAnexo, anexo_id)
    if anexo is None or not _pode_ver_visita_comercial(usuario, anexo.visita):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anexo não encontrado")
    return FileResponse(anexo.arquivo_path, filename=anexo.arquivo_nome_original)


@app.delete("/visitas-comerciais-dados/anexos/{anexo_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_anexo_visita_comercial(
    anexo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    anexo = db.get(VisitaComercialAnexo, anexo_id)
    if anexo is None or not _pode_ver_visita_comercial(usuario, anexo.visita):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anexo não encontrado")
    if usuario.papel != "escritorio" and anexo.enviado_por_id != usuario.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só quem enviou (ou o escritório) pode excluir esse anexo")

    if os.path.exists(anexo.arquivo_path):
        os.remove(anexo.arquivo_path)
    db.delete(anexo)
    db.commit()


@app.post("/visitas-comerciais-dados/{visita_id}/audios", status_code=status.HTTP_201_CREATED)
def enviar_audio_visita_comercial(
    visita_id: int,
    audio: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Recebe a gravacao e coloca na fila de transcricao (job a cada 30s).
    Quando a transcricao termina, os campos vazios da visita sao
    preenchidos com o que foi reconhecido no audio."""
    visita = _buscar_visita_comercial(db, visita_id, usuario)

    extensao = Path(audio.filename or "").suffix.lower()
    if extensao not in EXTENSOES_AUDIO_PERMITIDAS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Formato de áudio não suportado")
    conteudo = _ler_arquivo_limitado(audio, TAMANHO_MAXIMO_AUDIO, "Áudio grande demais, grave no máximo 30 segundos")
    if not conteudo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O áudio chegou vazio, grave de novo")

    pasta = PASTA_UPLOADS_AUDIOS_VISITAS / str(visita.id)
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"{uuid.uuid4().hex}{extensao}"
    caminho.write_bytes(conteudo)

    registro = VisitaComercialAudio(
        visita_comercial_id=visita.id,
        arquivo_path=str(caminho),
        arquivo_mime=audio.content_type,
        tamanho_bytes=len(conteudo),
        status_transcricao="pendente",
        enviado_por_id=usuario.id,
    )
    db.add(registro)
    db.commit()
    db.refresh(visita)
    return serializar_visita_comercial(visita)


def _buscar_audio_visita(db: Session, audio_id: int, usuario: Usuario) -> VisitaComercialAudio:
    audio = db.get(VisitaComercialAudio, audio_id)
    if audio is None or not _pode_ver_visita_comercial(usuario, audio.visita):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Áudio não encontrado")
    return audio


@app.get("/visitas-comerciais-dados/audios/{audio_id}")
def ouvir_audio_visita_comercial(
    audio_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    audio = _buscar_audio_visita(db, audio_id, usuario)
    if not audio.arquivo_path or not os.path.exists(audio.arquivo_path):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Esse áudio já foi apagado (mais de 48 horas); a transcrição continua disponível")
    return FileResponse(audio.arquivo_path, media_type=audio.arquivo_mime or "application/octet-stream")


@app.post("/visitas-comerciais-dados/audios/{audio_id}/transcrever-novamente")
def retranscrever_audio_visita_comercial(
    audio_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    audio = _buscar_audio_visita(db, audio_id, usuario)
    if not audio.arquivo_path:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O áudio já foi apagado, não dá pra transcrever de novo")
    if audio.status_transcricao in ("pendente", "processando"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esse áudio já está na fila de transcrição")
    audio.status_transcricao = "pendente"
    audio.erro_transcricao = None
    db.commit()
    db.refresh(audio.visita)
    return serializar_visita_comercial(audio.visita)


@app.delete("/visitas-comerciais-dados/audios/{audio_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_audio_visita_comercial(
    audio_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    audio = _buscar_audio_visita(db, audio_id, usuario)
    if usuario.papel != "escritorio" and audio.enviado_por_id != usuario.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só quem gravou (ou o escritório) pode excluir esse áudio")
    if audio.status_transcricao == "processando":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O áudio está sendo transcrito agora, tente de novo em instantes")
    if audio.arquivo_path and os.path.exists(audio.arquivo_path):
        os.remove(audio.arquivo_path)
    db.delete(audio)
    db.commit()


@app.post("/visitas-comerciais-dados/{visita_id}/converter-cliente", status_code=status.HTTP_201_CREATED)
def converter_visita_comercial_em_cliente(
    visita_id: int,
    dados: VisitaComercialConverter,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("criar_cliente")),
):
    """Fecha o negocio: cria o Cliente com os dados levantados na visita
    (nome, endereco, contato) e deixa a visita vinculada a ele."""
    visita = _buscar_visita_comercial(db, visita_id, usuario)
    if visita.cliente_id is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Essa visita já foi convertida em cliente")

    if db.get(Empresa, dados.empresa_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empresa inválida")
    nome = dados.nome.strip()[:200]
    if not nome:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do cliente")
    if db.query(Cliente).filter_by(empresa_id=dados.empresa_id, nome=nome).first() is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Já existe um cliente com esse nome nessa empresa")
    if dados.supervisor_id is not None and db.get(Usuario, dados.supervisor_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Supervisor inválido")

    observacoes = f"Cliente criado a partir da visita comercial #{visita.id}."
    if visita.observacoes:
        observacoes = f"{observacoes} {visita.observacoes}"

    cliente = Cliente(
        empresa_id=dados.empresa_id,
        nome=nome,
        municipio=visita.cidade,
        endereco=visita.endereco,
        bairro=visita.bairro,
        cidade=visita.cidade,
        responsavel_nome=visita.contato_nome,
        responsavel_telefone=visita.contato_telefone,
        observacoes=observacoes[:1000],
        supervisor_id=dados.supervisor_id,
    )
    db.add(cliente)
    db.flush()

    visita.cliente_id = cliente.id
    visita.empresa_id = dados.empresa_id
    visita.status = "fechada"
    visita.motivo_perda = None
    db.commit()
    db.refresh(visita)
    return serializar_visita_comercial(visita)


# ---------------------------------------------------------------------------
# CRM (saude da carteira, contratos, contatos e satisfacao dos clientes)
# ---------------------------------------------------------------------------
# A nota de saude e as leituras da carteira sao calculadas em crm_saude.py
# (o mesmo calculo alimenta o e-mail semanal de alertas_crm.py).

def serializar_contato(c: ClienteContato) -> dict:
    papel = next((p for p in PAPEIS_CONTATO if p["chave"] == c.papel), None)
    return {
        "id": c.id,
        "cliente_id": c.cliente_id,
        "nome": c.nome,
        "papel": c.papel,
        "papel_label": papel["label"] if papel else c.papel,
        "telefone": c.telefone,
        "email": c.email,
        "principal": c.principal,
        "observacoes": c.observacoes,
    }


def serializar_pesquisa(p: PesquisaSatisfacao) -> dict:
    return {
        "id": p.id,
        "cliente_id": p.cliente_id,
        "cliente_nome": p.cliente.nome,
        "empresa_nome": p.cliente.empresa.nome,
        "data_pesquisa": p.data_pesquisa.isoformat(),
        "nota": p.nota,
        "classificacao": classificar_nps(p.nota),
        "respondido_por": p.respondido_por,
        "comentario": p.comentario,
        "registrado_por_nome": p.registrado_por.nome,
    }


def _data_opcional(valor: str | None, campo: str) -> date | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Data inválida em \"{campo}\"")


def _cliente_crm_ou_404(db: Session, cliente_id: int) -> Cliente:
    cliente = db.get(Cliente, cliente_id)
    if cliente is None or cliente.nome == NOME_CLIENTE_INTERNO:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado")
    return cliente


def _meses_anteriores(hoje: date, quantidade: int) -> list[tuple[int, int]]:
    """(ano, mes) dos ultimos N meses, do mais antigo pro atual."""
    meses = []
    ano, mes = hoje.year, hoje.month
    for _ in range(quantidade):
        meses.append((ano, mes))
        mes -= 1
        if mes == 0:
            ano, mes = ano - 1, 12
    meses.reverse()
    return meses


@app.get("/crm-constantes")
def crm_constantes(usuario: Usuario = Depends(exigir_modulo("crm"))):
    return {
        "papeis_contato": PAPEIS_CONTATO,
        "indices_reajuste": INDICES_REAJUSTE,
        "faixas_saude": FAIXAS_SAUDE,
        "categorias_motivo": [{"chave": k, **v} for k, v in CATEGORIAS_MOTIVO.items()],
    }


@app.get("/crm-dados/carteira")
def crm_carteira(db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    """Saude de todos os clientes ativos + resumo da carteira (indicadores, insights, prioridades)."""
    linhas = calcular_saude_carteira(db)
    notas = notas_nps_vigentes(db, [l["cliente_id"] for l in linhas]) if linhas else {}
    resumo = resumir_carteira(linhas, list(notas.values()))
    return {**resumo, "clientes": linhas, "gerado_em": datetime.now(timezone.utc).isoformat()}


@app.get("/crm-dados/carteira/excel")
def crm_carteira_excel(db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    linhas = sorted(calcular_saude_carteira(db), key=lambda l: l["score"])

    wb = Workbook()
    ws = wb.active
    ws.title = "Saude da carteira"
    ws.append([
        "Cliente", "Empresa", "Supervisor", "Nota", "Faixa", "Tendência", "Principais motivos", "Próxima ação",
        "Reclamações 90d", "Dias sem visita", "Turnos vagos", "Trocas de colaborador 90d", "Faltas cobertas 90d",
        "Custo diárias 90d", "Última nota NPS", "Valor mensal", "Fim do contrato", "Próximo reajuste", "Alertas de contrato",
    ])
    for celula in ws[1]:
        celula.font = Font(bold=True)

    rotulo_tendencia = {"piorando": "Piorando", "melhorando": "Melhorando", "estavel": "Estável"}
    for l in linhas:
        s = l["sinais"]
        contrato = l["contrato"] or {}
        ws.append([
            l["cliente_nome"], l["empresa_nome"], l["supervisor_nome"] or "", l["score"], l["faixa_label"],
            rotulo_tendencia[l["tendencia"]], "; ".join(m["texto"] for m in l["motivos"]), l["acao_sugerida"],
            s["reclamacoes"], s["dias_sem_visita"] if s["dias_sem_visita"] is not None else "nunca",
            s["turnos_vagos"], s["trocas_colaborador"], s["faltas"], s["custo_diarias"],
            s["ultima_nota"] if s["ultima_nota"] is not None else "",
            contrato.get("valor_mensal") or "",
            date.fromisoformat(contrato["data_fim"]) if contrato.get("data_fim") else "",
            date.fromisoformat(contrato["data_reajuste"]) if contrato.get("data_reajuste") else "",
            "; ".join(a["texto"] for a in l["alertas_contrato"]),
        ])

    formato_moeda = '[$-416]"R$"\\ #,##0.00'
    for linha in ws.iter_rows(min_row=2):
        linha[13].number_format = formato_moeda
        linha[15].number_format = formato_moeda
        linha[16].number_format = "dd/mm/yyyy"
        linha[17].number_format = "dd/mm/yyyy"
        for celula in (linha[6], linha[7], linha[18]):
            celula.alignment = Alignment(wrap_text=True, vertical="top")

    larguras = [34, 14, 18, 7, 11, 12, 55, 45, 10, 10, 9, 12, 11, 14, 9, 14, 13, 13, 40]
    for idx, largura in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = largura
    ws.freeze_panes = "B2"

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    nome_arquivo = f"crm-saude-carteira-{date.today().isoformat()}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"'},
    )


@app.get("/crm-dados/satisfacao")
def crm_satisfacao(db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    """NPS da carteira: nota geral, evolucao mensal, por empresa, detratores a tratar e quem nao foi avaliado."""
    hoje = date.today()
    clientes = (
        db.query(Cliente)
        .filter(Cliente.ativo.is_(True), Cliente.nome != NOME_CLIENTE_INTERNO)
        .order_by(Cliente.nome)
        .all()
    )
    ids = [c.id for c in clientes]
    pesquisas = (
        db.query(PesquisaSatisfacao)
        .filter(PesquisaSatisfacao.cliente_id.in_(ids),
                PesquisaSatisfacao.data_pesquisa >= hoje - timedelta(days=JANELA_PESQUISA_DIAS))
        .order_by(PesquisaSatisfacao.data_pesquisa.desc(), PesquisaSatisfacao.id.desc())
        .all()
    ) if ids else []
    ultima_data_geral = dict(
        db.query(PesquisaSatisfacao.cliente_id, func.max(PesquisaSatisfacao.data_pesquisa))
        .group_by(PesquisaSatisfacao.cliente_id)
        .all()
    )

    ultima_por_cliente: dict[int, PesquisaSatisfacao] = {}
    for p in pesquisas:
        ultima_por_cliente.setdefault(p.cliente_id, p)
    notas_vigentes = [p.nota for p in ultima_por_cliente.values()]

    promotores = sum(1 for n in notas_vigentes if n >= 9)
    detratores = sum(1 for n in notas_vigentes if n <= 6)
    neutros = len(notas_vigentes) - promotores - detratores

    # evolucao: NPS de todas as respostas de cada mes, ultimos 12 meses
    por_mes: dict[str, list[int]] = {}
    for p in pesquisas:
        por_mes.setdefault(p.data_pesquisa.strftime("%Y-%m"), []).append(p.nota)
    evolucao = []
    for ano, mes in _meses_anteriores(hoje, 12):
        chave = f"{ano:04d}-{mes:02d}"
        notas_mes = por_mes.get(chave, [])
        evolucao.append({"mes": chave, "respostas": len(notas_mes), "nps": calcular_nps(notas_mes),
                         "media": round(sum(notas_mes) / len(notas_mes), 1) if notas_mes else None})

    por_empresa: dict[str, dict] = {}
    for c in clientes:
        grupo = por_empresa.setdefault(c.empresa.nome, {"empresa": c.empresa.nome, "clientes": 0, "notas": []})
        grupo["clientes"] += 1
        if c.id in ultima_por_cliente:
            grupo["notas"].append(ultima_por_cliente[c.id].nota)
    lista_por_empresa = []
    for grupo in por_empresa.values():
        notas = grupo.pop("notas")
        grupo.update({"avaliados": len(notas), "nps": calcular_nps(notas),
                      "cobertura_pct": round(len(notas) * 100 / grupo["clientes"]) if grupo["clientes"] else 0})
        lista_por_empresa.append(grupo)
    lista_por_empresa.sort(key=lambda g: (g["nps"] is None, g["nps"] if g["nps"] is not None else 0))

    detratores_a_tratar = sorted(
        (serializar_pesquisa(p) for p in ultima_por_cliente.values() if p.nota <= 6),
        key=lambda p: p["data_pesquisa"], reverse=True,
    )

    sem_pesquisa = []
    for c in clientes:
        ultima = ultima_data_geral.get(c.id)
        if ultima is None or (hoje - ultima).days > PESQUISA_DESATUALIZADA_DIAS:
            sem_pesquisa.append({
                "cliente_id": c.id, "cliente_nome": c.nome, "empresa_nome": c.empresa.nome,
                "supervisor_nome": c.supervisor.nome if c.supervisor else None,
                "ultima_pesquisa": ultima.isoformat() if ultima else None,
            })
    sem_pesquisa.sort(key=lambda s: (s["ultima_pesquisa"] is not None, s["ultima_pesquisa"] or "", s["cliente_nome"]))

    nps = calcular_nps(notas_vigentes)
    insights = []
    if nps is None:
        insights.append({"nivel": "info", "texto": "Ainda não há avaliações registradas. Comece pelos clientes em risco e pelos contratos maiores (aba Saúde da carteira)."})
    else:
        leitura = "excelente" if nps >= 75 else "muito bom" if nps >= 50 else "razoável" if nps >= 0 else "crítico"
        insights.append({"nivel": "positivo" if nps >= 50 else "atencao" if nps >= 0 else "alerta",
                         "texto": f"NPS {'+' if nps > 0 else ''}{nps} ({leitura}): {promotores} promotores, {neutros} neutros e {detratores} detratores entre {len(notas_vigentes)} clientes avaliados."})
        if detratores:
            insights.append({"nivel": "alerta", "texto": f"{detratores} cliente(s) deram nota 6 ou menos na última avaliação. Detrator sem retorno é contrato com chance real de cancelamento."})
        # com poucas respostas no mes o NPS oscila demais - so compara meses com base minima
        meses_com_dado = [e for e in evolucao if e["respostas"] >= 3]
        if len(meses_com_dado) >= 2:
            diferenca = meses_com_dado[-1]["nps"] - meses_com_dado[-2]["nps"]
            if abs(diferenca) >= 10:
                insights.append({"nivel": "positivo" if diferenca > 0 else "atencao",
                                 "texto": f"O NPS do último mês com 3+ respostas {'subiu' if diferenca > 0 else 'caiu'} {abs(diferenca)} pontos em relação ao mês anterior comparável."})
    if clientes:
        cobertura = round(len(notas_vigentes) * 100 / len(clientes))
        insights.append({"nivel": "info" if cobertura >= 50 else "atencao",
                         "texto": f"{cobertura}% da carteira foi avaliada nos últimos 12 meses; {len(sem_pesquisa)} clientes estão sem avaliação há mais de {PESQUISA_DESATUALIZADA_DIAS} dias."})

    return {
        "nps": nps,
        "avaliados": len(notas_vigentes),
        "total_clientes": len(clientes),
        "promotores": promotores,
        "neutros": neutros,
        "detratores": detratores,
        "media_notas": round(sum(notas_vigentes) / len(notas_vigentes), 1) if notas_vigentes else None,
        "evolucao_mensal": evolucao,
        "por_empresa": lista_por_empresa,
        "detratores_a_tratar": detratores_a_tratar,
        "sem_pesquisa": sem_pesquisa,
        "respostas_recentes": [serializar_pesquisa(p) for p in pesquisas[:40]],
        "insights": insights,
    }


@app.get("/crm-dados/clientes/{cliente_id}")
def crm_ficha_cliente(cliente_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    """Ficha 360 graus: saude, contrato, contatos, equipe alocada, indicadores de 12 meses e linha do tempo unificada."""
    cliente = _cliente_crm_ou_404(db, cliente_id)
    hoje = date.today()
    inicio_12m = hoje - timedelta(days=365)
    inicio_timeline = hoje - timedelta(days=180)

    saude = calcular_saude_carteira(db, [cliente_id])
    contrato = db.query(ClienteContrato).filter_by(cliente_id=cliente_id).first()
    contatos = (
        db.query(ClienteContato).filter_by(cliente_id=cliente_id)
        .order_by(ClienteContato.principal.desc(), ClienteContato.nome).all()
    )
    pesquisas = (
        db.query(PesquisaSatisfacao).filter_by(cliente_id=cliente_id)
        .order_by(PesquisaSatisfacao.data_pesquisa.desc(), PesquisaSatisfacao.id.desc()).all()
    )

    # equipe alocada hoje (mapa de servico), agrupada por colaborador
    rotulo_turno = {"manha": "manhã", "tarde": "tarde"}
    equipe: dict[int, dict] = {}
    for h in (
        db.query(HorarioServico)
        .join(Colaborador, HorarioServico.colaborador_id == Colaborador.id)
        .filter(HorarioServico.cliente_id == cliente_id, _vinculo_vigente(),
                Colaborador.eh_posto_vago.is_(False))
        .all()
    ):
        registro = equipe.setdefault(h.colaborador_id, {
            "colaborador_id": h.colaborador_id, "nome": h.colaborador.nome, "cargo": h.colaborador.cargo,
            "desde": h.data_inicio, "horarios": [],
        })
        registro["desde"] = min(registro["desde"], h.data_inicio)
        ordem_dia = DIAS_SEMANA_ORDEM.index(h.dia_semana) if h.dia_semana in DIAS_SEMANA_ORDEM else 9
        registro["horarios"].append((ordem_dia, h.turno, (
            f"{DIAS_SEMANA_LABEL.get(h.dia_semana, h.dia_semana)} {rotulo_turno.get(h.turno, h.turno)} "
            f"{h.hora_inicio}-{h.hora_fim}"
        )))
    lista_equipe = []
    for registro in equipe.values():
        registro["horarios"] = [texto for _, _, texto in sorted(registro["horarios"])]
        registro["meses_no_posto"] = (hoje - registro["desde"]).days // 30
        registro["desde"] = registro["desde"].isoformat()
        lista_equipe.append(registro)
    lista_equipe.sort(key=lambda r: r["nome"])

    # indicadores dos ultimos 12 meses
    chamados_12m = (
        db.query(Chamado)
        .filter(Chamado.cliente_id == cliente_id,
                Chamado.criado_em >= datetime.combine(inicio_12m, time.min, tzinfo=timezone.utc))
        .all()
    )
    labels_tipo = {t["chave"]: t["label"] for t in TIPOS_CHAMADO}
    contagem_tipo: dict[str, int] = {}
    for c in chamados_12m:
        contagem_tipo[c.tipo] = contagem_tipo.get(c.tipo, 0) + 1
    horas_resolucao = [
        (c.finalizado_em - c.criado_em).total_seconds() / 3600
        for c in chamados_12m if c.finalizado_em is not None
    ]

    chamados_por_mes = []
    for ano, mes in _meses_anteriores(hoje, 6):
        do_mes = [c for c in chamados_12m if c.criado_em.year == ano and c.criado_em.month == mes]
        chamados_por_mes.append({
            "mes": f"{ano:04d}-{mes:02d}",
            "chamados": len(do_mes),
            "reclamacoes": sum(1 for c in do_mes if c.tipo == "reclamacao"),
        })

    visitas_12m = (
        db.query(VisitaSupervisao)
        .filter(VisitaSupervisao.cliente_id == cliente_id, VisitaSupervisao.data_visita >= inicio_12m)
        .order_by(VisitaSupervisao.data_visita.desc())
        .all()
    )
    diarias_12m = (
        db.query(CustoDiario)
        .filter(CustoDiario.cliente_id == cliente_id, CustoDiario.status_diaria.is_not(None), CustoDiario.data >= inicio_12m)
        .all()
    )
    custo_diarias_12m = round(sum(d.valor or 0 for d in diarias_12m), 2)

    indicadores = {
        "chamados_12m": len(chamados_12m),
        "chamados_em_aberto": db.query(Chamado).filter(Chamado.cliente_id == cliente_id, Chamado.status != "finalizado").count(),
        "reclamacoes_12m": contagem_tipo.get("reclamacao", 0),
        "tempo_medio_resolucao_horas": round(sum(horas_resolucao) / len(horas_resolucao)) if horas_resolucao else None,
        "visitas_12m": len(visitas_12m),
        "diarias_12m": len(diarias_12m),
        "custo_diarias_12m": custo_diarias_12m,
        # quanto das diarias pagas em 12 meses representa sobre 12 mensalidades do contrato
        "peso_diarias_no_contrato_pct": (
            round(custo_diarias_12m * 100 / (contrato.valor_mensal * 12), 1)
            if contrato and contrato.valor_mensal else None
        ),
        "chamados_por_tipo": sorted(
            ({"tipo": labels_tipo.get(k, k), "total": v} for k, v in contagem_tipo.items()), key=lambda x: -x["total"]
        ),
        "chamados_por_mes": chamados_por_mes,
    }

    # linha do tempo unificada (ultimos 180 dias)
    labels_status = {s["chave"]: s["label"] for s in STATUS_CHAMADO}
    labels_diaria = {s["chave"]: s["label"] for s in STATUS_DIARIA}
    timeline = []
    for c in chamados_12m:
        if c.criado_em.date() < inicio_timeline:
            continue
        timeline.append({
            "data": c.criado_em.isoformat(), "tipo": "chamado",
            "titulo": f"Chamado: {labels_tipo.get(c.tipo, c.tipo)}",
            "descricao": c.descricao,
            "meta": f"{labels_status.get(c.status, c.status)} · aberto por {c.aberto_por.nome}",
            "sentimento": "negativo" if c.tipo == "reclamacao" else "neutro",
        })
    for v in visitas_12m:
        if v.data_visita < inicio_timeline:
            continue
        meta = f"por {v.supervisor.nome}"
        if v.pessoa_com_quem_falou:
            meta += f" · falou com {v.pessoa_com_quem_falou}"
        timeline.append({
            "data": v.data_visita.isoformat(), "tipo": "visita", "titulo": "Visita de supervisão",
            "descricao": " / ".join(t for t in (v.observacoes, v.acoes) if t), "meta": meta, "sentimento": "positivo",
        })
    for p in pesquisas:
        if p.data_pesquisa < inicio_timeline:
            continue
        classe = classificar_nps(p.nota)
        timeline.append({
            "data": p.data_pesquisa.isoformat(), "tipo": "pesquisa", "titulo": f"Avaliação de satisfação: {p.nota}/10",
            "descricao": p.comentario,
            "meta": f"respondida por {p.respondido_por or 'não informado'} · registrada por {p.registrado_por.nome}",
            "sentimento": {"promotor": "positivo", "neutro": "neutro", "detrator": "negativo"}[classe],
        })
    # o log do mapa grava um evento por dia/turno - mostra cada colaborador uma vez por dia
    vistos_mapa = set()
    for e in (
        db.query(HistoricoMapaServico)
        .join(Colaborador, HistoricoMapaServico.colaborador_id == Colaborador.id)
        .filter(HistoricoMapaServico.cliente_id == cliente_id,
                HistoricoMapaServico.tipo_evento.in_(["iniciado", "encerrado"]),
                Colaborador.eh_posto_vago.is_(False),
                HistoricoMapaServico.criado_em >= datetime.combine(inicio_timeline, time.min, tzinfo=timezone.utc))
        .order_by(HistoricoMapaServico.criado_em.desc())
        .all()
    ):
        chave = (e.colaborador_id, e.tipo_evento, e.criado_em.date())
        if chave in vistos_mapa:
            continue
        vistos_mapa.add(chave)
        entrou = e.tipo_evento == "iniciado"
        timeline.append({
            "data": e.criado_em.isoformat(), "tipo": "equipe",
            "titulo": f"{'Entrou no posto' if entrou else 'Saiu do posto'}: {e.colaborador.nome}",
            "descricao": e.motivo, "meta": f"registrado por {e.registrado_por.nome}",
            "sentimento": "neutro" if entrou else "negativo",
        })
    for d in diarias_12m:
        if d.data < inicio_timeline:
            continue
        valor_txt = f"R$ {d.valor or 0:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        timeline.append({
            "data": d.data.isoformat(), "tipo": "cobertura",
            "titulo": f"Diária de cobertura: {labels_diaria.get(d.status_diaria, d.status_diaria)}",
            "descricao": d.descricao, "meta": f"{valor_txt} · lançada por {d.usuario.nome}",
            "sentimento": "negativo" if d.status_diaria in ("falta", "atestado", "posto_vago") else "neutro",
        })
    timeline.sort(key=lambda t: t["data"], reverse=True)

    return {
        "cliente": serializar_cliente(cliente),
        "saude": saude[0] if saude else None,
        "contrato": serializar_contrato(contrato),
        "contatos": [serializar_contato(c) for c in contatos],
        "pesquisas": [serializar_pesquisa(p) for p in pesquisas],
        "nps_cliente": calcular_nps([
            p.nota for p in pesquisas if p.data_pesquisa >= hoje - timedelta(days=JANELA_PESQUISA_DIAS)
        ]),
        "equipe": lista_equipe,
        "indicadores": indicadores,
        "linha_do_tempo": timeline[:120],
    }


@app.put("/crm-dados/clientes/{cliente_id}/contrato")
def crm_salvar_contrato(
    cliente_id: int,
    dados: ClienteContratoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("crm")),
):
    _cliente_crm_ou_404(db, cliente_id)
    if dados.valor_mensal is not None and dados.valor_mensal < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O valor mensal não pode ser negativo")
    if dados.postos_contratados is not None and dados.postos_contratados < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O número de postos não pode ser negativo")
    indice = (dados.indice_reajuste or "").strip() or None
    if indice is not None and indice not in CHAVES_INDICE_REAJUSTE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Índice de reajuste inválido")
    data_inicio = _data_opcional(dados.data_inicio, "início do contrato")
    data_fim = _data_opcional(dados.data_fim, "fim do contrato")
    if data_inicio and data_fim and data_fim < data_inicio:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O fim do contrato não pode ser antes do início")
    data_reajuste = _data_opcional(dados.data_reajuste, "próximo reajuste")

    contrato = db.query(ClienteContrato).filter_by(cliente_id=cliente_id).first()
    if contrato is None:
        contrato = ClienteContrato(cliente_id=cliente_id, atualizado_por_id=usuario.id)
        db.add(contrato)
    contrato.valor_mensal = dados.valor_mensal
    contrato.data_inicio = data_inicio
    contrato.data_fim = data_fim
    contrato.renovacao_automatica = dados.renovacao_automatica
    contrato.data_reajuste = data_reajuste
    contrato.indice_reajuste = indice
    contrato.postos_contratados = dados.postos_contratados
    contrato.observacoes = (dados.observacoes or "").strip() or None
    contrato.atualizado_por_id = usuario.id
    db.commit()
    db.refresh(contrato)
    return serializar_contrato(contrato)


def _desmarcar_outros_principais(db: Session, cliente_id: int, manter_id: int | None):
    query = db.query(ClienteContato).filter(ClienteContato.cliente_id == cliente_id, ClienteContato.principal.is_(True))
    if manter_id is not None:
        query = query.filter(ClienteContato.id != manter_id)
    for outro in query.all():
        outro.principal = False


@app.post("/crm-dados/clientes/{cliente_id}/contatos", status_code=status.HTTP_201_CREATED)
def crm_criar_contato(
    cliente_id: int,
    dados: ClienteContatoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("crm")),
):
    _cliente_crm_ou_404(db, cliente_id)
    nome = dados.nome.strip()
    if not nome:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do contato")
    if dados.papel not in CHAVES_PAPEL_CONTATO:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Papel do contato inválido")

    if dados.principal:
        _desmarcar_outros_principais(db, cliente_id, None)
    contato = ClienteContato(
        cliente_id=cliente_id,
        nome=nome,
        papel=dados.papel,
        telefone=(dados.telefone or "").strip() or None,
        email=(dados.email or "").strip() or None,
        principal=dados.principal,
        observacoes=(dados.observacoes or "").strip() or None,
    )
    db.add(contato)
    db.commit()
    db.refresh(contato)
    return serializar_contato(contato)


@app.patch("/crm-dados/contatos/{contato_id}")
def crm_editar_contato(
    contato_id: int,
    dados: ClienteContatoUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("crm")),
):
    contato = db.get(ClienteContato, contato_id)
    if contato is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contato não encontrado")

    campos = dados.model_dump(exclude_unset=True)
    if "nome" in campos:
        nome = (campos["nome"] or "").strip()
        if not nome:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do contato")
        contato.nome = nome
    if "papel" in campos:
        if campos["papel"] not in CHAVES_PAPEL_CONTATO:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Papel do contato inválido")
        contato.papel = campos["papel"]
    for campo in ("telefone", "email", "observacoes"):
        if campo in campos:
            setattr(contato, campo, (campos[campo] or "").strip() or None)
    if "principal" in campos:
        contato.principal = bool(campos["principal"])
        if contato.principal:
            _desmarcar_outros_principais(db, contato.cliente_id, contato.id)

    db.commit()
    db.refresh(contato)
    return serializar_contato(contato)


@app.delete("/crm-dados/contatos/{contato_id}", status_code=status.HTTP_204_NO_CONTENT)
def crm_excluir_contato(contato_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    contato = db.get(ClienteContato, contato_id)
    if contato is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contato não encontrado")
    db.delete(contato)
    db.commit()


@app.post("/crm-dados/clientes/{cliente_id}/pesquisas", status_code=status.HTTP_201_CREATED)
def crm_registrar_pesquisa(
    cliente_id: int,
    dados: PesquisaSatisfacaoCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("crm")),
):
    _cliente_crm_ou_404(db, cliente_id)
    if not 0 <= dados.nota <= 10:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A nota precisa ser de 0 a 10")
    data_pesquisa = _data_opcional(dados.data_pesquisa, "data da pesquisa")
    if data_pesquisa is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a data da pesquisa")
    if data_pesquisa > date.today():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A data da pesquisa não pode ser no futuro")

    pesquisa = PesquisaSatisfacao(
        cliente_id=cliente_id,
        data_pesquisa=data_pesquisa,
        nota=dados.nota,
        respondido_por=(dados.respondido_por or "").strip() or None,
        comentario=(dados.comentario or "").strip() or None,
        registrado_por_id=usuario.id,
    )
    db.add(pesquisa)
    db.commit()
    db.refresh(pesquisa)
    return serializar_pesquisa(pesquisa)


@app.delete("/crm-dados/pesquisas/{pesquisa_id}", status_code=status.HTTP_204_NO_CONTENT)
def crm_excluir_pesquisa(pesquisa_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    pesquisa = db.get(PesquisaSatisfacao, pesquisa_id)
    if pesquisa is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pesquisa não encontrada")
    db.delete(pesquisa)
    db.commit()


def _resumo_do_dia(db: Session, data: str | None) -> dict:
    dia = _data_opcional(data, "data") or hoje_brasilia()
    if dia > hoje_brasilia():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Não dá para gerar o resumo de um dia que ainda não aconteceu")
    return montar_resumo_dia(
        db,
        dia,
        labels_tipo_chamado={t["chave"]: t["label"] for t in TIPOS_CHAMADO},
        labels_status_diaria={s["chave"]: s["label"] for s in STATUS_DIARIA},
        labels_tipo_custo={t["chave"]: t["label"] for t in TIPOS_CUSTO_DIARIO},
        labels_origem_visita_comercial={o["chave"]: o["label"] for o in ORIGENS_VISITA_COMERCIAL},
        labels_status_visita_comercial={st["chave"]: st["label"] for st in STATUS_VISITA_COMERCIAL},
        labels_servico_visita_comercial={t["chave"]: t["label"] for t in TIPOS_SERVICO_COMERCIAL},
    )


@app.get("/crm-dados/resumo-dia")
def crm_resumo_dia(data: str | None = None, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    """Resumo analitico de um dia de operacao (padrao: hoje, horario de Brasilia)."""
    return _resumo_do_dia(db, data)


@app.get("/crm-dados/resumo-dia/pdf")
def crm_resumo_dia_pdf(data: str | None = None, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_modulo("crm"))):
    resumo = _resumo_do_dia(db, data)
    return Response(
        content=gerar_resumo_dia_pdf(resumo),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="resumo-operacao-{resumo["data"]}.pdf"'},
    )


# ---------------------------------------------------------------------------
# Gerencia - movimentacao de cobranca mensal (antes era a planilha
# "MOVIMENTACAO <MES> <ANO>.xlsx", uma aba por empresa)
# ---------------------------------------------------------------------------

TAMANHO_MAXIMO_PLANILHA_MOVIMENTACAO = 5 * 1024 * 1024  # 5 MB
CAMPOS_TEXTO_MOVIMENTACAO = {"nome_cliente": 200, "cnpj": 20, "municipio": 100, "vencimento": 20, "observacao": 1000, "observacao_mes": 1000}


def _validar_mes_ano(ano: int, mes: int) -> None:
    if not 1 <= mes <= 12 or not 2020 <= ano <= 2100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mês ou ano inválido")


def serializar_movimentacao_linha(linha: MovimentacaoLinha, cab: MovimentacaoMes) -> dict:
    return {
        "id": linha.id,
        "cliente_id": linha.cliente_id,
        "ordem": linha.ordem,
        "remessa": linha.remessa,
        "nome_cliente": linha.nome_cliente,
        "cnpj": linha.cnpj,
        "municipio": linha.municipio,
        "tipo_servico": linha.tipo_servico,
        "descricao_servico": movimentacao.descricao_servico(linha.tipo_servico, cab.ano, cab.mes),
        "retem_iss": linha.retem_iss,
        "retem_inss": linha.retem_inss,
        "composicao": linha.composicao or [],
        "numero_nota": linha.numero_nota,
        "vencimento": linha.vencimento,
        "nota_ok": linha.nota_ok,
        "boleto_ok": linha.boleto_ok,
        "cliente_ok": linha.cliente_ok,
        "exige_documentos": linha.exige_documentos,
        "documentos_ok": linha.documentos_ok,
        "observacao": linha.observacao,
        "observacao_mes": linha.observacao_mes,
        **movimentacao.calcular_linha(linha, cab),
    }


def serializar_movimentacao_mes(cab: MovimentacaoMes) -> dict:
    linhas = [
        serializar_movimentacao_linha(l, cab)
        for l in sorted(cab.linhas, key=lambda l: (l.remessa, l.ordem, l.id))
    ]
    totais = {chave: round(sum(l[chave] for l in linhas), 2) for chave in ("valor_nota", "valor_iss", "valor_inss", "valor_boleto")}
    totais.update(
        quantidade=len(linhas),
        sem_nota=sum(1 for l in linhas if l["numero_nota"] is None),
        sem_valor=sum(1 for l in linhas if not l["valor_nota"]),
        nota_pendente=sum(1 for l in linhas if not l["nota_ok"]),
        boleto_pendente=sum(1 for l in linhas if not l["boleto_ok"]),
        envio_pendente=sum(1 for l in linhas if not l["cliente_ok"]),
        documentos_pendentes=sum(1 for l in linhas if l["exige_documentos"] and not l["documentos_ok"]),
    )
    return {
        "id": cab.id,
        "empresa_id": cab.empresa_id,
        "empresa_nome": cab.empresa.nome,
        "ano": cab.ano,
        "mes": cab.mes,
        "aliquota_iss": cab.aliquota_iss,
        "aliquota_inss": cab.aliquota_inss,
        "simples_limpeza": cab.simples_limpeza,
        "simples_apoio": cab.simples_apoio,
        "fechado": cab.fechado,
        "linhas": linhas,
        "totais": totais,
    }


def _movimentacao_mes_ou_404(db: Session, mes_id: int, para_editar: bool = True) -> MovimentacaoMes:
    cab = db.get(MovimentacaoMes, mes_id)
    if cab is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Movimentação não encontrada")
    if para_editar and cab.fechado:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Este mês está fechado. Reabra o mês para fazer alterações.")
    return cab


def _movimentacao_linha_ou_404(db: Session, linha_id: int) -> MovimentacaoLinha:
    linha = db.get(MovimentacaoLinha, linha_id)
    if linha is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado na movimentação")
    _movimentacao_mes_ou_404(db, linha.mes_id)
    return linha


def _movimentacao_anterior(db: Session, empresa_id: int, ano: int, mes: int) -> MovimentacaoMes | None:
    return (
        db.query(MovimentacaoMes)
        .filter(MovimentacaoMes.empresa_id == empresa_id, MovimentacaoMes.ano * 12 + MovimentacaoMes.mes < ano * 12 + mes)
        .order_by(MovimentacaoMes.ano.desc(), MovimentacaoMes.mes.desc())
        .first()
    )


def _proximo_numero_nota(db: Session, empresa_id: int) -> int | None:
    maior = (
        db.query(func.max(MovimentacaoLinha.numero_nota))
        .join(MovimentacaoMes, MovimentacaoLinha.mes_id == MovimentacaoMes.id)
        .filter(MovimentacaoMes.empresa_id == empresa_id)
        .scalar()
    )
    return maior + 1 if maior is not None else None


def _aplicar_dados_movimentacao_linha(db: Session, linha: MovimentacaoLinha, dados: MovimentacaoLinhaDados, empresa_id: int) -> None:
    campos = dados.model_dump(exclude_unset=True)

    if "cliente_id" in campos:
        if campos["cliente_id"] is not None:
            cliente = db.get(Cliente, campos["cliente_id"])
            if cliente is None or cliente.empresa_id != empresa_id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esse cliente não pertence a esta empresa")
        linha.cliente_id = campos["cliente_id"]

    for campo, limite in CAMPOS_TEXTO_MOVIMENTACAO.items():
        if campo in campos:
            valor = (campos[campo] or "").strip()[:limite] or None
            if campo == "nome_cliente" and valor is None:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do cliente")
            setattr(linha, campo, valor)

    if "remessa" in campos:
        remessa = campos["remessa"]
        if remessa is None or not 1 <= remessa <= movimentacao.MAXIMO_REMESSA:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"A remessa precisa ser de 1 a {movimentacao.MAXIMO_REMESSA}")
        linha.remessa = remessa

    if "tipo_servico" in campos:
        if campos["tipo_servico"] not in movimentacao.TIPOS_SERVICO_POR_CHAVE:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de serviço inválido")
        linha.tipo_servico = campos["tipo_servico"]

    if "composicao" in campos:
        itens = campos["composicao"] or []
        if not itens:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe pelo menos o valor mensal")
        linha.composicao = [
            {"descricao": (i.get("descricao") or "").strip()[:100], "valor": round(float(i["valor"]), 2), "fixo": bool(i.get("fixo"))}
            for i in itens
        ]

    if "numero_nota" in campos:
        if campos["numero_nota"] is not None and campos["numero_nota"] <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Número da nota inválido")
        linha.numero_nota = campos["numero_nota"]
        if linha.numero_nota is not None and "nota_ok" not in campos:
            linha.nota_ok = True  # digitou o numero = nota emitida

    for campo in ("retem_iss", "retem_inss", "nota_ok", "boleto_ok", "cliente_ok", "exige_documentos", "documentos_ok"):
        if campos.get(campo) is not None:
            setattr(linha, campo, campos[campo])


def _preencher_do_cadastro(db: Session, novo: MovimentacaoMes) -> None:
    """Primeiro mes de uma empresa sem historico: um cliente por linha a
    partir do cadastro (ativos), servico limpeza e valor em branco."""
    tipo = movimentacao.TIPOS_SERVICO[0]
    clientes = db.query(Cliente).filter_by(empresa_id=novo.empresa_id, ativo=True).order_by(Cliente.nome).all()
    for ordem, cliente in enumerate(clientes, start=1):
        novo.linhas.append(
            MovimentacaoLinha(
                cliente_id=cliente.id,
                ordem=ordem,
                remessa=1,
                nome_cliente=cliente.nome[:200],
                cnpj=cliente.cnpj,
                municipio=((cliente.municipio or cliente.cidade or "").upper()[:100] or None),
                tipo_servico=tipo["chave"],
                retem_iss=tipo["retem_iss"],
                retem_inss=tipo["retem_inss"],
                composicao=[{"descricao": "Valor mensal", "valor": 0, "fixo": True}],
            )
        )


def _copiar_movimentacao(anterior: MovimentacaoMes, novo: MovimentacaoMes) -> None:
    """Mes novo a partir do anterior: mesmas aliquotas e clientes, so com os
    itens fixos da composicao; nota, status e observacao do mes zerados."""
    novo.aliquota_iss = anterior.aliquota_iss
    novo.aliquota_inss = anterior.aliquota_inss
    novo.simples_limpeza = anterior.simples_limpeza
    novo.simples_apoio = anterior.simples_apoio
    for l in sorted(anterior.linhas, key=lambda l: (l.remessa, l.ordem, l.id)):
        itens = l.composicao or []
        fixos = [dict(i) for i in itens if i.get("fixo")] or [dict(i) for i in itens[:1]]
        novo.linhas.append(
            MovimentacaoLinha(
                cliente_id=l.cliente_id,
                ordem=l.ordem,
                remessa=l.remessa,
                nome_cliente=l.nome_cliente,
                cnpj=l.cnpj,
                municipio=l.municipio,
                tipo_servico=l.tipo_servico,
                retem_iss=l.retem_iss,
                retem_inss=l.retem_inss,
                composicao=fixos,
                vencimento=l.vencimento,
                exige_documentos=l.exige_documentos,
                observacao=l.observacao,
            )
        )


@app.get("/gerencia-dados/movimentacao")
def movimentacao_do_mes(ano: int, mes: int, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    """Movimentacao de todas as empresas num mes, com os clientes de cada uma pra preencher."""
    _validar_mes_ano(ano, mes)
    cabecalhos = {c.empresa_id: c for c in db.query(MovimentacaoMes).filter_by(ano=ano, mes=mes).all()}
    empresas = []
    for empresa in db.query(Empresa).order_by(Empresa.id).all():
        cab = cabecalhos.get(empresa.id)
        anterior = None if cab else _movimentacao_anterior(db, empresa.id, ano, mes)
        clientes = db.query(Cliente).filter_by(empresa_id=empresa.id, ativo=True).order_by(Cliente.nome).all()
        empresas.append(
            {
                "id": empresa.id,
                "nome": empresa.nome,
                "movimentacao": serializar_movimentacao_mes(cab) if cab else None,
                "anterior": {"ano": anterior.ano, "mes": anterior.mes} if anterior else None,
                "proximo_numero_nota": _proximo_numero_nota(db, empresa.id),
                "clientes": [{"id": c.id, "nome": c.nome, "cnpj": c.cnpj, "municipio": c.municipio or c.cidade} for c in clientes],
            }
        )
    return {
        "ano": ano,
        "mes": mes,
        "nome_mes": movimentacao.nome_mes(mes),
        "tipos_servico": movimentacao.TIPOS_SERVICO,
        "maximo_remessa": movimentacao.MAXIMO_REMESSA,
        "empresas": empresas,
    }


@app.post("/gerencia-dados/movimentacao/gerar", status_code=status.HTTP_201_CREATED)
def movimentacao_gerar(dados: MovimentacaoGerar, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    """Cria o mes de cada empresa copiando o ultimo mes lancado; sem historico,
    puxa os clientes do cadastro. vazio=true cria sem nenhum cliente."""
    _validar_mes_ano(dados.ano, dados.mes)
    consulta = db.query(Empresa).order_by(Empresa.id)
    if dados.empresa_id is not None:
        consulta = consulta.filter(Empresa.id == dados.empresa_id)
    empresas = consulta.all()
    if not empresas:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada")

    criados = 0
    for empresa in empresas:
        existe = db.query(MovimentacaoMes).filter_by(empresa_id=empresa.id, ano=dados.ano, mes=dados.mes).first()
        if existe:
            if dados.empresa_id is not None:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{empresa.nome} já tem movimentação neste mês")
            continue
        novo = MovimentacaoMes(
            empresa_id=empresa.id, ano=dados.ano, mes=dados.mes,
            aliquota_inss=movimentacao.ALIQUOTA_INSS_PADRAO, criado_por_id=usuario.id,
        )
        anterior = None if dados.vazio else _movimentacao_anterior(db, empresa.id, dados.ano, dados.mes)
        if anterior:
            _copiar_movimentacao(anterior, novo)
        elif not dados.vazio:
            _preencher_do_cadastro(db, novo)
        db.add(novo)
        criados += 1
    db.commit()
    return {"criados": criados}


@app.patch("/gerencia-dados/movimentacao/meses/{mes_id}")
def movimentacao_atualizar_mes(mes_id: int, dados: MovimentacaoMesUpdate, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    campos = dados.model_dump(exclude_unset=True)
    cab = _movimentacao_mes_ou_404(db, mes_id, para_editar=not set(campos) <= {"fechado"})
    for campo in ("aliquota_iss", "aliquota_inss", "simples_limpeza", "simples_apoio"):
        if campo not in campos:
            continue
        valor = campos[campo]
        if valor is None and campo in ("aliquota_iss", "aliquota_inss"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe as alíquotas de ISS e INSS")
        if valor is not None and not 0 <= valor <= 100:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="As alíquotas precisam estar entre 0 e 100%")
        setattr(cab, campo, valor)
    if campos.get("fechado") is not None:
        cab.fechado = campos["fechado"]
    db.commit()
    db.refresh(cab)
    return serializar_movimentacao_mes(cab)


@app.delete("/gerencia-dados/movimentacao/meses/{mes_id}", status_code=status.HTTP_204_NO_CONTENT)
def movimentacao_excluir_mes(mes_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    cab = _movimentacao_mes_ou_404(db, mes_id)
    db.delete(cab)
    db.commit()


@app.post("/gerencia-dados/movimentacao/meses/{mes_id}/linhas", status_code=status.HTTP_201_CREATED)
def movimentacao_adicionar_linha(mes_id: int, dados: MovimentacaoLinhaDados, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    cab = _movimentacao_mes_ou_404(db, mes_id)
    tipo = movimentacao.TIPOS_SERVICO_POR_CHAVE.get(dados.tipo_servico or "limpeza", movimentacao.TIPOS_SERVICO[0])
    linha = MovimentacaoLinha(
        mes_id=cab.id,
        ordem=max((l.ordem for l in cab.linhas), default=0) + 1,
        remessa=1,
        tipo_servico=tipo["chave"],
        retem_iss=tipo["retem_iss"],
        retem_inss=tipo["retem_inss"],
    )
    if not dados.nome_cliente:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o nome do cliente")
    if not dados.composicao:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe pelo menos o valor mensal")
    _aplicar_dados_movimentacao_linha(db, linha, dados, cab.empresa_id)
    if linha.cliente_id is not None:
        cliente = db.get(Cliente, linha.cliente_id)
        linha.cnpj = linha.cnpj or cliente.cnpj
        linha.municipio = linha.municipio or ((cliente.municipio or cliente.cidade or "").upper()[:100] or None)
    db.add(linha)
    db.commit()
    db.refresh(linha)
    return serializar_movimentacao_linha(linha, cab)


@app.patch("/gerencia-dados/movimentacao/linhas/{linha_id}")
def movimentacao_atualizar_linha(linha_id: int, dados: MovimentacaoLinhaDados, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    linha = _movimentacao_linha_ou_404(db, linha_id)
    _aplicar_dados_movimentacao_linha(db, linha, dados, linha.cabecalho.empresa_id)
    db.commit()
    db.refresh(linha)
    return serializar_movimentacao_linha(linha, linha.cabecalho)


@app.delete("/gerencia-dados/movimentacao/linhas/{linha_id}", status_code=status.HTTP_204_NO_CONTENT)
def movimentacao_excluir_linha(linha_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    linha = _movimentacao_linha_ou_404(db, linha_id)
    db.delete(linha)
    db.commit()


@app.post("/gerencia-dados/movimentacao/meses/{mes_id}/numerar")
def movimentacao_numerar_notas(mes_id: int, dados: MovimentacaoNumerar, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    """Preenche o numero da nota, em sequencia, nos clientes que ainda nao tem (na ordem da lista)."""
    cab = _movimentacao_mes_ou_404(db, mes_id)
    if dados.numero_inicial <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o número da primeira nota")
    numero = dados.numero_inicial
    for linha in sorted(cab.linhas, key=lambda l: (l.remessa, l.ordem, l.id)):
        if linha.numero_nota is not None or (dados.remessa is not None and linha.remessa != dados.remessa):
            continue
        linha.numero_nota = numero
        numero += 1
    db.commit()
    db.refresh(cab)
    return serializar_movimentacao_mes(cab)


def _movimentacoes_para_exportar(db: Session, ano: int, mes: int, empresa_id: int | None) -> list[MovimentacaoMes]:
    _validar_mes_ano(ano, mes)
    consulta = db.query(MovimentacaoMes).filter_by(ano=ano, mes=mes)
    if empresa_id is not None:
        consulta = consulta.filter_by(empresa_id=empresa_id)
    cabecalhos = consulta.order_by(MovimentacaoMes.empresa_id).all()
    if not cabecalhos:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Não há movimentação lançada para este mês")
    return cabecalhos


@app.get("/gerencia-dados/movimentacao/excel")
def movimentacao_excel(ano: int, mes: int, empresa_id: int | None = None, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    conteudo = movimentacao.gerar_excel(_movimentacoes_para_exportar(db, ano, mes, empresa_id))
    return Response(
        content=conteudo,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="movimentacao-{ano}-{mes:02d}.xlsx"'},
    )


@app.get("/gerencia-dados/movimentacao/pdf")
def movimentacao_pdf(ano: int, mes: int, empresa_id: int | None = None, db: Session = Depends(get_db), usuario: Usuario = Depends(exigir_gerencia)):
    cabecalhos = _movimentacoes_para_exportar(db, ano, mes, empresa_id)
    gerado_em = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M")
    return Response(
        content=gerar_movimentacao_pdf(cabecalhos, ano, mes, gerado_em),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="movimentacao-{ano}-{mes:02d}.pdf"'},
    )


@app.post("/gerencia-dados/movimentacao/importar")
def movimentacao_importar(
    ano: int = Form(...),
    mes: int = Form(...),
    substituir: bool = Form(False),
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_gerencia),
):
    """Importa a planilha antiga (uma aba por empresa, com o nome da empresa na aba)."""
    _validar_mes_ano(ano, mes)
    conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_PLANILHA_MOVIMENTACAO, "Planilha maior que 5MB")
    try:
        abas = movimentacao.ler_planilha(conteudo)
    except ValueError as erro:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro))

    def chave(nome):
        return movimentacao.normalizar(nome).replace(" ", "")

    empresas = {chave(e.nome): e for e in db.query(Empresa).all()}
    encontradas, ignoradas = [], []
    for aba in abas:
        empresa = empresas.get(chave(aba["aba"]))
        if empresa is None:
            ignoradas.append(aba["aba"])
        else:
            encontradas.append((empresa, aba))
    if not encontradas:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nenhuma aba da planilha tem o nome de uma das empresas (CORDSUL, KRETZER, STAR SUL, FLC)")

    for empresa, _ in encontradas:
        existente = db.query(MovimentacaoMes).filter_by(empresa_id=empresa.id, ano=ano, mes=mes).first()
        if existente is None:
            continue
        if existente.fechado:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"O mês de {empresa.nome} está fechado. Reabra antes de importar.")
        if not substituir:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{empresa.nome} já tem movimentação neste mês. Marque \"substituir\" para trocar pelo conteúdo da planilha.")
        db.delete(existente)
    db.flush()

    importadas = []
    for empresa, aba in encontradas:
        por_nome = {movimentacao.normalizar(c.nome): c.id for c in db.query(Cliente).filter_by(empresa_id=empresa.id).all()}
        cab = MovimentacaoMes(
            empresa_id=empresa.id, ano=ano, mes=mes, criado_por_id=usuario.id,
            aliquota_iss=aba["aliquota_iss"], aliquota_inss=aba["aliquota_inss"],
            simples_limpeza=aba["simples_limpeza"], simples_apoio=aba["simples_apoio"],
        )
        for ordem, dados_linha in enumerate(aba["linhas"], start=1):
            cliente_id = por_nome.get(movimentacao.normalizar(dados_linha["nome_cliente"]))
            cab.linhas.append(MovimentacaoLinha(ordem=ordem, cliente_id=cliente_id, **dados_linha))
        db.add(cab)
        importadas.append({"empresa": empresa.nome, "linhas": len(aba["linhas"])})
    db.commit()
    return {"importadas": importadas, "ignoradas": ignoradas}


# ---------------------------------------------------------------------------
# Retorno de documentos (ponto, holerite, VA/VT e ficha de EPI assinados que
# o supervisor traz de volta todo mes - antes a planilha "Retorno de
# documentos.xlsx"). Regras em retorno_documentos.py.
# ---------------------------------------------------------------------------

def _validar_competencia_retorno(ano: int, mes: int) -> None:
    if not 1 <= mes <= 12:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mês inválido")
    hoje = hoje_brasilia()
    if (ano, mes) < retorno_documentos.INICIO_ACOMPANHAMENTO:
        inicio_ano, inicio_mes = retorno_documentos.INICIO_ACOMPANHAMENTO
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"O acompanhamento começa em {retorno_documentos.nome_competencia(inicio_ano, inicio_mes)}",
        )
    if (ano, mes) > retorno_documentos.competencia_de(hoje):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esse mês ainda não chegou")


def _registros_retorno_por_colaborador(db: Session, ids: list[int]) -> dict[int, list[RetornoDocumento]]:
    por_colaborador: dict[int, list[RetornoDocumento]] = {i: [] for i in ids}
    if ids:
        for r in db.query(RetornoDocumento).filter(RetornoDocumento.colaborador_id.in_(ids)).all():
            por_colaborador[r.colaborador_id].append(r)
    return por_colaborador


def serializar_retorno_celula(r: RetornoDocumento | None, em_falta: bool) -> dict:
    return {
        "situacao": r.situacao if r else None,
        "observacao": r.observacao if r else None,
        "em_falta": em_falta,
        "atualizado_por": r.atualizado_por.nome if r and r.atualizado_por else None,
        "atualizado_em": r.atualizado_em.isoformat() if r and r.atualizado_em else None,
    }


def _linha_retorno_do_mes(c: Colaborador, registros: list[RetornoDocumento], ano: int, mes: int, hoje: date) -> dict:
    """Uma linha do painel do mes: as celulas da competencia e o total em falta do colaborador."""
    por_celula = {(r.ano, r.mes, r.documento): r for r in registros}
    primeiro = min(((r.ano, r.mes) for r in registros), default=None)
    inicio = retorno_documentos.inicio_acompanhamento(c, primeiro, hoje)
    conta_pendente = inicio <= (ano, mes) <= retorno_documentos.ultima_competencia_encerrada(hoje)
    celulas = {}
    em_falta_mes = 0
    for chave in retorno_documentos.chaves_documentos(ano, mes):
        r = por_celula.get((ano, mes, chave))
        falta = (r is not None and r.situacao == "faltando") or (r is None and conta_pendente)
        em_falta_mes += 1 if falta else 0
        celulas[chave] = serializar_retorno_celula(r, falta)
    return {
        "id": c.id,
        "nome": c.nome,
        "cargo": c.cargo,
        "status": c.status,
        "empresa_id": c.empresa_id,
        "celulas": celulas,
        "em_falta_mes": em_falta_mes,
        "em_falta_total": retorno_documentos.contar_em_falta(c, registros, hoje),
    }


def _resumo_retorno_colaborador(db: Session, c: Colaborador, ano: int, mes: int) -> dict:
    """Devolvido depois de marcar: a linha do mes atualizada (painel) e os meses do colaborador (tela dele)."""
    hoje = hoje_brasilia()
    registros = _registros_retorno_por_colaborador(db, [c.id])[c.id]
    return {
        "linha": _linha_retorno_do_mes(c, registros, ano, mes, hoje),
        "meses": retorno_documentos.montar_meses_do_colaborador(c, registros, hoje),
    }


@app.get("/retorno-documentos-dados")
def retorno_documentos_do_mes(
    ano: int | None = None,
    mes: int | None = None,
    supervisor_id: int | None = None,
    empresa_id: int | None = None,
    todos: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """
    Painel do mes (a antiga aba da planilha): os colaboradores que
    trabalharam na competencia, agrupados por supervisor, com a situacao
    de cada documento. Sem ano/mes abre a competencia sendo recolhida agora.
    Com todos=true: tudo o que esta em falta em qualquer mes, uma linha por
    colaborador e mes (ano/mes sao ignorados).
    """
    if todos:
        return _montar_painel_retorno_todos(db, usuario, supervisor_id, empresa_id)
    return _montar_painel_retorno(db, usuario, ano, mes, supervisor_id, empresa_id)


def _painel_retorno_para_relatorio(
    db: Session, usuario: Usuario, ano: int | None, mes: int | None, supervisor: str | None, empresa_id: int | None, todos: bool = False,
) -> dict:
    """Painel do mes (ou de todos os meses) filtrado pela empresa e pelo nome do grupo (os mesmos valores dos filtros da tela)."""
    if todos:
        painel = _montar_painel_retorno_todos(db, usuario, None, empresa_id)
    else:
        if ano is None or mes is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Escolha o mês do relatório")
        painel = _montar_painel_retorno(db, usuario, ano, mes, None, empresa_id)
    painel["empresa_nome"] = None
    if empresa_id is not None:
        empresa = db.get(Empresa, empresa_id)
        if empresa is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada")
        painel["empresa_nome"] = empresa.nome
    if supervisor:
        painel["grupos"] = [g for g in painel["grupos"] if g["supervisor_nome"] == supervisor]
        if not painel["grupos"]:
            detalhe = (
                "Esse supervisor não tem documentos em falta"
                if todos else "Esse supervisor não tem colaboradores nesse mês"
            )
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detalhe)
    return painel


def _nome_arquivo_retorno(painel: dict, supervisor: str | None, extensao: str) -> str:
    if painel.get("todos_meses"):
        partes = ["retorno-documentos-todos-os-meses"]
    else:
        partes = [f"retorno-documentos-{painel['ano']}-{painel['mes']:02d}"]
    for nome in (painel["empresa_nome"], supervisor):
        if nome:
            partes.append(re.sub(r"[^a-z0-9]+", "-", retorno_documentos.normalizar(nome).lower()).strip("-"))
    return "-".join(partes) + f".{extensao}"


@app.get("/retorno-documentos-dados/excel")
def retorno_documentos_excel(
    ano: int | None = None,
    mes: int | None = None,
    supervisor: str | None = None,
    empresa_id: int | None = None,
    todos: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Relatorio do mes (ou de todos os meses) em Excel: aba Resumo + uma aba por supervisor (em dia / a entregar)."""
    painel = _painel_retorno_para_relatorio(db, usuario, ano, mes, supervisor, empresa_id, todos)
    gerado_em = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M")
    return Response(
        content=retorno_documentos_relatorio.gerar_excel(painel, gerado_em),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{_nome_arquivo_retorno(painel, supervisor, "xlsx")}"'},
    )


@app.get("/retorno-documentos-dados/pdf")
def retorno_documentos_pdf(
    ano: int | None = None,
    mes: int | None = None,
    supervisor: str | None = None,
    empresa_id: int | None = None,
    todos: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """Relatorio do mes (ou de todos os meses) em PDF, uma pagina por supervisor, pra imprimir e entregar."""
    painel = _painel_retorno_para_relatorio(db, usuario, ano, mes, supervisor, empresa_id, todos)
    gerado_em = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M")
    return Response(
        content=retorno_documentos_relatorio.gerar_pdf(painel, gerado_em),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{_nome_arquivo_retorno(painel, supervisor, "pdf")}"'},
    )


def _montar_painel_retorno(
    db: Session, usuario: Usuario, ano: int | None, mes: int | None, supervisor_id: int | None, empresa_id: int | None = None,
) -> dict:
    hoje = hoje_brasilia()
    if ano is None or mes is None:
        ano, mes = retorno_documentos.ultima_competencia_encerrada(hoje)
    _validar_competencia_retorno(ano, mes)

    # afastados e desligados nao entram no painel (nem nos relatorios Excel/PDF)
    query = _filtrar_colaboradores_da_carteira(db.query(Colaborador), usuario).filter(
        Colaborador.eh_posto_vago.is_(False), Colaborador.status == "ativo",
    )
    if supervisor_id is not None:
        query = query.filter(Colaborador.supervisor_id == supervisor_id)
    if empresa_id is not None:
        query = query.filter(Colaborador.empresa_id == empresa_id)
    candidatos = query.order_by(Colaborador.nome).all()
    registros = _registros_retorno_por_colaborador(db, [c.id for c in candidatos])

    grupos: dict[str, dict] = {}
    for c in candidatos:
        marcado_no_mes = any(r.ano == ano and r.mes == mes for r in registros[c.id])
        if not marcado_no_mes and not retorno_documentos.colaborador_no_mes(c, ano, mes):
            continue
        nome_grupo = c.supervisor.nome if c.supervisor else "Administrativo"
        grupo = grupos.setdefault(nome_grupo, {"supervisor_id": c.supervisor_id, "supervisor_nome": nome_grupo, "colaboradores": []})
        grupo["colaboradores"].append(_linha_retorno_do_mes(c, registros[c.id], ano, mes, hoje))

    # Administrativo por ultimo, como na planilha
    lista_grupos = sorted(grupos.values(), key=lambda g: (g["supervisor_id"] is None, g["supervisor_nome"]))
    linhas = [linha for g in lista_grupos for linha in g["colaboradores"]]
    encerrada = retorno_documentos.ultima_competencia_encerrada(hoje)
    return {
        "todos_meses": False,
        "ano": ano,
        "mes": mes,
        "nome": retorno_documentos.nome_competencia(ano, mes),
        "encerrada": (ano, mes) <= encerrada,
        "competencia_atual": {"ano": encerrada[0], "mes": encerrada[1]},
        "inicio": dict(zip(("ano", "mes"), retorno_documentos.INICIO_ACOMPANHAMENTO)),
        "documentos": retorno_documentos.documentos_da_competencia(ano, mes),
        "situacoes": retorno_documentos.SITUACOES,
        "pode_marcar": tem_permissao(db, usuario, "retorno_documentos"),
        "grupos": lista_grupos,
        "resumo": {
            "colaboradores": len(linhas),
            "completos": sum(1 for l in linhas if l["em_falta_mes"] == 0),
            "com_falta": sum(1 for l in linhas if l["em_falta_mes"] > 0),
            "documentos_em_falta": sum(l["em_falta_mes"] for l in linhas),
        },
    }


def _linhas_retorno_em_falta(c: Colaborador, meses: list[dict]) -> list[dict]:
    """
    Painel "todos os meses": uma linha por mes do colaborador que tem algo
    em falta (mais antigo primeiro). As celulas trazem o label do mes
    ('Ponto 10/2026'); documento que nao existe no mes (13o) nao vem.
    """
    total = sum(m["em_falta"] for m in meses)
    linhas = []
    for m in reversed(meses):
        if not m["em_falta"]:
            continue
        linhas.append({
            "id": c.id,
            "nome": c.nome,
            "cargo": c.cargo,
            "status": c.status,
            "empresa_id": c.empresa_id,
            "ano": m["ano"],
            "mes": m["mes"],
            "competencia": m["nome"],
            "encerrada": m["encerrada"],
            "celulas": {
                d["chave"]: {
                    "label": d["label"],
                    "situacao": d["situacao"],
                    "observacao": d["observacao"],
                    "em_falta": d["em_falta"],
                    "atualizado_por": d["atualizado_por"],
                    "atualizado_em": d["atualizado_em"],
                }
                for d in m["documentos"]
            },
            "em_falta_mes": m["em_falta"],
            "em_falta_total": total,
        })
    return linhas


def _montar_painel_retorno_todos(db: Session, usuario: Usuario, supervisor_id: int | None, empresa_id: int | None = None) -> dict:
    """Tudo o que esta em falta, de todos os meses de uma vez, agrupado por supervisor (mesmo formato do painel do mes)."""
    hoje = hoje_brasilia()
    query = _filtrar_colaboradores_da_carteira(db.query(Colaborador), usuario).filter(
        Colaborador.eh_posto_vago.is_(False), Colaborador.status == "ativo",
    )
    if supervisor_id is not None:
        query = query.filter(Colaborador.supervisor_id == supervisor_id)
    if empresa_id is not None:
        query = query.filter(Colaborador.empresa_id == empresa_id)
    candidatos = query.order_by(Colaborador.nome).all()
    registros = _registros_retorno_por_colaborador(db, [c.id for c in candidatos])

    grupos: dict[str, dict] = {}
    for c in candidatos:
        meses = retorno_documentos.montar_meses_do_colaborador(c, registros[c.id], hoje)
        linhas_colaborador = _linhas_retorno_em_falta(c, meses)
        if not linhas_colaborador:
            continue
        nome_grupo = c.supervisor.nome if c.supervisor else "Administrativo"
        grupo = grupos.setdefault(nome_grupo, {"supervisor_id": c.supervisor_id, "supervisor_nome": nome_grupo, "colaboradores": []})
        grupo["colaboradores"].extend(linhas_colaborador)

    lista_grupos = sorted(grupos.values(), key=lambda g: (g["supervisor_id"] is None, g["supervisor_nome"]))
    linhas = [linha for g in lista_grupos for linha in g["colaboradores"]]
    # a coluna do 13o so aparece se algum mes listado tiver esse documento
    documentos = [
        d for d in retorno_documentos.DOCUMENTOS_TODOS_MESES
        if d["chave"] != "holerite_13" or any("holerite_13" in l["celulas"] for l in linhas)
    ]
    encerrada = retorno_documentos.ultima_competencia_encerrada(hoje)
    return {
        "todos_meses": True,
        "ano": None,
        "mes": None,
        "nome": "Todos os meses",
        "encerrada": True,
        "competencia_atual": {"ano": encerrada[0], "mes": encerrada[1]},
        "inicio": dict(zip(("ano", "mes"), retorno_documentos.INICIO_ACOMPANHAMENTO)),
        "documentos": documentos,
        "situacoes": retorno_documentos.SITUACOES,
        "pode_marcar": tem_permissao(db, usuario, "retorno_documentos"),
        "grupos": lista_grupos,
        "resumo": {
            "colaboradores": len({l["id"] for l in linhas}),
            "meses_com_falta": len(linhas),
            "faltando_parte": sum(
                1 for l in linhas for cel in l["celulas"].values() if cel["situacao"] == "faltando"
            ),
            "documentos_em_falta": sum(l["em_falta_mes"] for l in linhas),
        },
    }


@app.get("/retorno-documentos-dados/pendencias")
def retorno_documentos_pendencias(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    """{colaborador_id: documentos em falta} so de quem tem algo em falta - pro selo na lista de colaboradores."""
    hoje = hoje_brasilia()
    colaboradores = (
        _filtrar_colaboradores_da_carteira(db.query(Colaborador), usuario)
        .filter(Colaborador.eh_posto_vago.is_(False))
        .all()
    )
    registros = _registros_retorno_por_colaborador(db, [c.id for c in colaboradores])
    pendencias = {}
    for c in colaboradores:
        total = retorno_documentos.contar_em_falta(c, registros[c.id], hoje)
        if total:
            pendencias[str(c.id)] = total
    return pendencias


@app.get("/colaboradores-dados/{colaborador_id}/retorno-documentos")
def retorno_documentos_do_colaborador(
    colaborador_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_atual),
):
    c = _colaborador_da_carteira_ou_404(db, usuario, colaborador_id)
    registros = _registros_retorno_por_colaborador(db, [c.id])[c.id]
    meses = retorno_documentos.montar_meses_do_colaborador(c, registros, hoje_brasilia())
    return {
        "meses": meses,
        "em_falta": sum(m["em_falta"] for m in meses),
        "situacoes": retorno_documentos.SITUACOES,
        "pode_marcar": tem_permissao(db, usuario, "retorno_documentos"),
    }


@app.put("/retorno-documentos-dados/marcar")
def retorno_documentos_marcar(
    dados: RetornoDocumentoMarcar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("retorno_documentos")),
):
    """Marca um documento (ok / faltando / nao_se_aplica) ou, com situacao vazia, volta ele pra pendente."""
    c = _colaborador_da_carteira_ou_404(db, usuario, dados.colaborador_id)
    _validar_competencia_retorno(dados.ano, dados.mes)
    if dados.documento not in retorno_documentos.chaves_documentos(dados.ano, dados.mes):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esse documento não existe nesse mês")
    if dados.situacao is not None and dados.situacao not in retorno_documentos.CHAVES_SITUACAO:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Situação inválida")
    observacao = (dados.observacao or "").strip()[:300] or None

    registro = (
        db.query(RetornoDocumento)
        .filter_by(colaborador_id=c.id, ano=dados.ano, mes=dados.mes, documento=dados.documento)
        .first()
    )
    if dados.situacao is None:
        if registro is not None:
            db.delete(registro)
    else:
        if registro is None:
            registro = RetornoDocumento(colaborador_id=c.id, ano=dados.ano, mes=dados.mes, documento=dados.documento)
            db.add(registro)
        registro.situacao = dados.situacao
        registro.observacao = observacao
        registro.atualizado_por_id = usuario.id
        registro.atualizado_em = datetime.now(timezone.utc)
    db.commit()
    return _resumo_retorno_colaborador(db, c, dados.ano, dados.mes)


@app.post("/retorno-documentos-dados/marcar-todos")
def retorno_documentos_marcar_todos(
    dados: RetornoDocumentoMarcarTodos,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("retorno_documentos")),
):
    """'Tudo entregue' de um colaborador num mes: marca so os documentos ainda pendentes (nao mexe no que ja tem marcacao)."""
    c = _colaborador_da_carteira_ou_404(db, usuario, dados.colaborador_id)
    _validar_competencia_retorno(dados.ano, dados.mes)
    if dados.situacao not in retorno_documentos.CHAVES_SITUACAO:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Situação inválida")
    ja_marcados = {
        r.documento
        for r in db.query(RetornoDocumento).filter_by(colaborador_id=c.id, ano=dados.ano, mes=dados.mes).all()
    }
    for chave in retorno_documentos.chaves_documentos(dados.ano, dados.mes):
        if chave not in ja_marcados:
            db.add(RetornoDocumento(
                colaborador_id=c.id, ano=dados.ano, mes=dados.mes, documento=chave,
                situacao=dados.situacao, atualizado_por_id=usuario.id,
            ))
    db.commit()
    return _resumo_retorno_colaborador(db, c, dados.ano, dados.mes)


@app.post("/retorno-documentos-dados/importar")
def retorno_documentos_importar(
    arquivo: UploadFile = File(...),
    aplicar: bool = Form(False),
    vinculos: str | None = Form(None),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("retorno_documentos")),
):
    """
    Importa o historico da planilha antiga (uma aba por mes). Sem 'aplicar'
    so devolve a conferencia: quem casou pelo nome, quem nao casou (com uma
    sugestao de nome parecido) e quantas marcacoes entrariam. Com
    'aplicar' grava; 'vinculos' e um JSON {nome da planilha: colaborador_id}
    com as sugestoes que o escritorio aceitou. Nunca sobrescreve uma
    marcacao que ja existe no sistema. A planilha nao e guardada.
    """
    if usuario.papel != "escritorio":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Só o escritório pode importar a planilha")
    if Path(arquivo.filename or "").suffix.lower() != ".xlsx":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Envie a planilha no formato Excel (.xlsx)")
    conteudo = _ler_arquivo_limitado(arquivo, TAMANHO_MAXIMO_ARQUIVO, "Arquivo maior que 10MB")
    try:
        linhas = retorno_documentos.ler_planilha(conteudo)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Não foi possível ler a planilha. Confira se é um arquivo Excel válido.")
    hoje = hoje_brasilia()
    linhas = [
        l for l in linhas
        if retorno_documentos.INICIO_ACOMPANHAMENTO <= (l["ano"], l["mes"]) <= retorno_documentos.competencia_de(hoje)
    ]
    if not linhas:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nenhum mês encontrado na planilha. As abas precisam se chamar como Nov2025, Dez2025... e ter a coluna \"Funcionário\".",
        )

    colaboradores = db.query(Colaborador).all()
    por_id = {c.id: c for c in colaboradores}
    casados, nao_casados = retorno_documentos.casar_nomes([l["nome"] for l in linhas], colaboradores)

    aceitos: dict[str, Colaborador] = {}
    if vinculos:
        try:
            escolhas = json.loads(vinculos)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Vínculos inválidos")
        for nome, colaborador_id in (escolhas or {}).items():
            c = por_id.get(int(colaborador_id)) if str(colaborador_id).isdigit() else None
            if c is not None:
                aceitos[retorno_documentos.normalizar(nome)] = c
    vinculo_final = {**casados, **aceitos}

    existentes = {
        (r.colaborador_id, r.ano, r.mes, r.documento)
        for r in db.query(RetornoDocumento).filter(
            RetornoDocumento.colaborador_id.in_({c.id for c in vinculo_final.values()} or {0})
        ).all()
    }
    novas, ja_marcadas, sem_vinculo = [], 0, 0
    vistas = set()
    for l in linhas:
        c = vinculo_final.get(retorno_documentos.normalizar(l["nome"]))
        if c is None:
            sem_vinculo += len(l["celulas"])
            continue
        for documento, (situacao, observacao) in l["celulas"].items():
            if documento not in retorno_documentos.chaves_documentos(l["ano"], l["mes"]):
                continue
            chave = (c.id, l["ano"], l["mes"], documento)
            if chave in existentes or chave in vistas:
                ja_marcadas += 1
                continue
            vistas.add(chave)
            novas.append((chave, situacao, observacao))

    if not aplicar:
        abas_por_nome: dict[str, set] = {}
        for l in linhas:
            abas_por_nome.setdefault(retorno_documentos.normalizar(l["nome"]), set()).add(l["aba"])
        sugestoes = []
        for item in nao_casados:
            sugerido, semelhanca = retorno_documentos.sugerir_colaborador(item["nome"], colaboradores)
            sugestoes.append({
                **item,
                "abas": sorted(abas_por_nome.get(retorno_documentos.normalizar(item["nome"]), [])),
                "sugestao": (
                    {"id": sugerido.id, "nome": sugerido.nome, "status": sugerido.status, "semelhanca": semelhanca}
                    if sugerido else None
                ),
            })
        competencias = sorted({(l["ano"], l["mes"]) for l in linhas})
        return {
            "meses": [retorno_documentos.nome_competencia(a, m) for a, m in competencias],
            "nomes_planilha": len({retorno_documentos.normalizar(l["nome"]) for l in linhas}),
            "casados": len(casados),
            "nao_casados": sugestoes,
            "marcacoes_novas": len(novas),
            "marcacoes_ja_existentes": ja_marcadas,
            "marcacoes_sem_colaborador": sem_vinculo,
        }

    agora = datetime.now(timezone.utc)
    for (colaborador_id, ano, mes, documento), situacao, observacao in novas:
        db.add(RetornoDocumento(
            colaborador_id=colaborador_id, ano=ano, mes=mes, documento=documento, situacao=situacao,
            observacao=observacao, atualizado_por_id=usuario.id, atualizado_em=agora,
        ))
    db.commit()
    return {
        "marcacoes_gravadas": len(novas),
        "marcacoes_ja_existentes": ja_marcadas,
        "marcacoes_sem_colaborador": sem_vinculo,
    }



# ---------------------------------------------------------------------------
# Propostas comerciais (menu Gerencia > Proposta Comercial)
# Preenche os dados que mudam por cliente no modelo "Proposta CORDSUL - Clean
# Vermelha" e gera o PDF (proposta_pdf.py). Regras de calculo em propostas.py.
# Acesso: modulo "propostas" - por padrao so super_admin.
# ---------------------------------------------------------------------------

def _montar_item_proposta(entrada: PropostaItemEntrada, ordem: int) -> dict:
    """Valida uma linha, faz a conta e devolve os campos do PropostaItem."""
    funcao = (entrada.funcao or "").strip()
    if not funcao:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Informe a função da linha {ordem + 1}")
    if entrada.modo_calculo not in CHAVES_MODO_CALCULO:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Modo de cálculo inválido na linha {ordem + 1}")
    if entrada.quantidade is None or entrada.quantidade < 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"A quantidade da linha {ordem + 1} precisa ser pelo menos 1")

    dias = ordenar_dias(entrada.dias_semana)
    vezes = vezes_efetivas(dias, entrada.vezes_por_semana)
    semanas = entrada.semanas_mes or SEMANAS_MES_PADRAO
    modo = entrada.modo_calculo

    if modo in ("posto", "visita") and not 1 <= vezes <= 7:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Na linha {ordem + 1} ({funcao}), marque os dias da semana ou informe quantas vezes por semana",
        )
    if modo == "posto" and not (entrada.horas_por_dia and 0 < entrada.horas_por_dia <= 24):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Na linha {ordem + 1} ({funcao}), informe as horas por dia")
    if modo == "fixo" and not (entrada.valor_mensal and entrada.valor_mensal > 0):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Na linha {ordem + 1} ({funcao}), informe o valor mensal")

    conta = calcular_item(
        modo, entrada.quantidade, vezes, entrada.horas_por_dia, entrada.valor_hora,
        entrada.valor_visita, semanas, entrada.valor_mensal,
    )
    valor_manual = modo != "fixo" and entrada.valor_manual and entrada.valor_mensal is not None
    valor_mensal = round(entrada.valor_mensal, 2) if (valor_manual or modo == "fixo") else conta["valor"]

    return {
        "ordem": ordem,
        "grupo": (entrada.grupo or "").strip() or "Limpeza",
        "quantidade": entrada.quantidade,
        "funcao": funcao,
        "modo_calculo": modo,
        "dias_semana": dias,
        "vezes_por_semana": vezes or None,
        "horas_por_dia": entrada.horas_por_dia,
        "valor_hora": entrada.valor_hora if modo == "posto" else None,
        "valor_visita": entrada.valor_visita if modo == "visita" else None,
        "semanas_mes": semanas,
        "com_produtos": entrada.com_produtos,
        "frequencia_texto": (entrada.frequencia_texto or "").strip() or None,
        "carga_horaria_texto": (entrada.carga_horaria_texto or "").strip() or None,
        "valor_calculado": conta["valor"],
        "valor_mensal": valor_mensal,
        "valor_manual": bool(valor_manual),
    }


def _serializar_item_proposta(campos: dict) -> dict:
    """Linha pronta para a tela e para o PDF (aceita PropostaItem ou o dict de _montar_item_proposta)."""
    if not isinstance(campos, dict):
        campos = {col: getattr(campos, col) for col in (
            "id", "ordem", "grupo", "quantidade", "funcao", "modo_calculo", "dias_semana", "vezes_por_semana",
            "horas_por_dia", "valor_hora", "valor_visita", "semanas_mes", "com_produtos", "frequencia_texto",
            "carga_horaria_texto", "valor_calculado", "valor_mensal", "valor_manual",
        )}
    modo = campos["modo_calculo"]
    vezes = vezes_efetivas(campos["dias_semana"], campos["vezes_por_semana"])
    conta = calcular_item(
        modo, campos["quantidade"], vezes, campos["horas_por_dia"], campos["valor_hora"],
        campos["valor_visita"], campos["semanas_mes"], campos["valor_mensal"],
    )
    frequencia_auto = texto_frequencia(campos["dias_semana"], campos["vezes_por_semana"])
    carga_auto = texto_carga_horaria(modo, campos["horas_por_dia"])
    return {
        **campos,
        "vezes_efetivas": vezes,
        "frequencia_automatica": frequencia_auto,
        "carga_horaria_automatica": carga_auto,
        "frequencia_exibida": campos["frequencia_texto"] or frequencia_auto,
        "carga_horaria_exibida": campos["carga_horaria_texto"] or carga_auto,
        "memoria_calculo": conta["memoria"],
        "horas_mes": conta.get("horas_mes"),
        "visitas_mes": conta.get("visitas_mes"),
    }


def serializar_proposta(p: PropostaComercial, com_itens: bool = True) -> dict:
    itens = [_serializar_item_proposta(i) for i in p.itens]
    dados = {
        "id": p.id,
        "numero": p.numero,
        "status": p.status,
        "cliente_id": p.cliente_id,
        "cliente_nome": p.cliente_nome,
        "destinatario": p.destinatario,
        "cidade_emissao": p.cidade_emissao,
        "data_emissao": p.data_emissao.isoformat(),
        "servico_subtitulo": p.servico_subtitulo,
        "validade_dias": p.validade_dias,
        "mes_reajuste": p.mes_reajuste,
        "aviso_previo_dias": p.aviso_previo_dias,
        "contato_nome": p.contato_nome,
        "observacoes_proposta": p.observacoes_proposta,
        "anotacoes_internas": p.anotacoes_internas,
        "valor_total": round(sum(i["valor_mensal"] for i in itens), 2),
        "quantidade_itens": len(itens),
        "resumo_itens": ", ".join(f"{i['quantidade']}x {i['funcao']} ({i['frequencia_exibida']})" for i in itens),
        "criado_por": p.criado_por.nome if p.criado_por else None,
        "criado_em": p.criado_em.isoformat() if p.criado_em else None,
        "atualizado_em": p.atualizado_em.isoformat() if p.atualizado_em else None,
    }
    if com_itens:
        dados["itens"] = itens
    return dados


def _aplicar_dados_proposta(db: Session, proposta: PropostaComercial, dados: PropostaEntrada) -> None:
    cliente_nome = (dados.cliente_nome or "").strip()
    if not cliente_nome:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe para quem é a proposta (cliente)")
    if dados.status not in CHAVES_STATUS_PROPOSTA:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Situação da proposta inválida")
    if dados.cliente_id is not None and db.get(Cliente, dados.cliente_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cliente não encontrado")
    try:
        data_emissao = date.fromisoformat(dados.data_emissao)
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data de emissão inválida")
    mes_reajuste = (dados.mes_reajuste or "").strip().lower()
    if mes_reajuste not in MESES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mês de reajuste inválido")
    if not 1 <= (dados.aviso_previo_dias or 0) <= 365:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O aviso prévio precisa ser entre 1 e 365 dias")
    if dados.validade_dias is not None and not 1 <= dados.validade_dias <= 365:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A validade precisa ser entre 1 e 365 dias")
    if not dados.itens:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Inclua pelo menos uma linha de valores na proposta")

    novos_itens = [_montar_item_proposta(item, ordem) for ordem, item in enumerate(dados.itens)]

    proposta.cliente_id = dados.cliente_id
    proposta.cliente_nome = cliente_nome
    proposta.destinatario = (dados.destinatario or "").strip() or None
    proposta.cidade_emissao = (dados.cidade_emissao or "").strip() or "Florianópolis"
    proposta.data_emissao = data_emissao
    proposta.servico_subtitulo = (dados.servico_subtitulo or "").strip() or "Limpeza e conservação"
    proposta.validade_dias = dados.validade_dias
    proposta.mes_reajuste = mes_reajuste
    proposta.aviso_previo_dias = dados.aviso_previo_dias
    proposta.contato_nome = (dados.contato_nome or "").strip() or "Caroline Medeiros"
    proposta.observacoes_proposta = (dados.observacoes_proposta or "").strip() or None
    proposta.anotacoes_internas = (dados.anotacoes_internas or "").strip() or None
    proposta.status = dados.status
    proposta.atualizado_em = datetime.now(timezone.utc)
    proposta.itens = [PropostaItem(**campos) for campos in novos_itens]


def _proposta_ou_404(db: Session, proposta_id: int) -> PropostaComercial:
    proposta = db.get(PropostaComercial, proposta_id)
    if proposta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposta não encontrada")
    return proposta


def _novo_numero_proposta(db: Session) -> str:
    numeros = [n for (n,) in db.query(PropostaComercial.numero).all()]
    return proximo_numero(numeros, hoje_brasilia())


@app.get("/propostas-dados/config")
def config_propostas(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Listas e padroes que a tela usa para montar o formulario."""
    funcoes = sorted(
        {f for (f,) in db.query(PropostaTabelaPreco.funcao).distinct()}
        | {f for (f,) in db.query(PropostaItem.funcao).distinct()}
        | {"Aux. Serviços Gerais", "Porteiro", "Recepcionista", "Zelador"},
        key=str.lower,
    )
    grupos = sorted({g for (g,) in db.query(PropostaItem.grupo).distinct()} | {"Limpeza", "Portaria", "Recepção"}, key=str.lower)
    return {
        "modos_calculo": MODOS_CALCULO,
        "status": STATUS_PROPOSTA,
        "dias_semana": DIAS_SEMANA,
        "meses": MESES,
        "semanas_mes_padrao": SEMANAS_MES_PADRAO,
        "empresa": EMPRESA_PROPOSTA,
        "funcoes": funcoes,
        "grupos": grupos,
        "padroes": {
            "cidade_emissao": "Florianópolis",
            "servico_subtitulo": "Limpeza e conservação",
            "mes_reajuste": "janeiro",
            "aviso_previo_dias": 30,
            "contato_nome": "Caroline Medeiros",
            "data_emissao": hoje_brasilia().isoformat(),
        },
    }


@app.post("/propostas-dados/calcular")
def calcular_proposta(
    dados: PropostaCalculoEntrada,
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Previa da conta enquanto a proposta e preenchida (nao grava nada).
    Linhas incompletas voltam com o erro em vez de derrubar a previa toda."""
    itens = []
    for ordem, entrada in enumerate(dados.itens):
        try:
            itens.append({"ok": True, **_serializar_item_proposta(_montar_item_proposta(entrada, ordem))})
        except HTTPException as erro:
            itens.append({"ok": False, "erro": erro.detail})
    return {"itens": itens, "valor_total": round(sum(i["valor_mensal"] for i in itens if i["ok"]), 2)}


@app.get("/propostas-dados/sugerir-preco")
def sugerir_preco_proposta(
    funcao: str,
    modo_calculo: str,
    vezes_por_semana: int,
    horas_por_dia: float | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Preco de referencia da tabela para a funcao/frequencia (valor da hora ou por visita)."""
    tabela = db.query(PropostaTabelaPreco).all()
    sugestao = sugerir_preco(tabela, funcao, modo_calculo, vezes_por_semana, horas_por_dia)
    if sugestao is None:
        return {"encontrado": False}
    linha = sugestao["linha"]
    return {
        "encontrado": True,
        "exata": sugestao["exata"],
        "valor": linha.valor,
        "referencia": _serializar_tabela_preco(linha),
    }


def _serializar_tabela_preco(t: PropostaTabelaPreco) -> dict:
    return {
        "id": t.id,
        "funcao": t.funcao,
        "modo_calculo": t.modo_calculo,
        "vezes_por_semana": t.vezes_por_semana,
        "horas_por_dia": t.horas_por_dia,
        "valor": t.valor,
        "observacao": t.observacao,
    }


def _validar_tabela_preco(dados: PropostaTabelaPrecoEntrada) -> dict:
    funcao = (dados.funcao or "").strip()
    if not funcao:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe a função")
    if dados.modo_calculo not in ("posto", "visita"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A tabela vale para posto (valor da hora) ou visita (valor por visita)")
    if not 1 <= dados.vezes_por_semana <= 7:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Vezes por semana precisa ser de 1 a 7")
    if dados.horas_por_dia is not None and not 0 < dados.horas_por_dia <= 24:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Horas por dia precisa ser entre 0 e 24")
    if not dados.valor or dados.valor <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o valor")
    return {
        "funcao": funcao,
        "modo_calculo": dados.modo_calculo,
        "vezes_por_semana": dados.vezes_por_semana,
        "horas_por_dia": dados.horas_por_dia,
        "valor": round(dados.valor, 2),
        "observacao": (dados.observacao or "").strip() or None,
    }


@app.get("/propostas-dados/tabela-precos")
def listar_tabela_precos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    linhas = db.query(PropostaTabelaPreco).all()
    linhas.sort(key=lambda t: (t.funcao.lower(), t.modo_calculo, t.vezes_por_semana, t.horas_por_dia or 0))
    return [_serializar_tabela_preco(t) for t in linhas]


@app.post("/propostas-dados/tabela-precos", status_code=status.HTTP_201_CREATED)
def criar_tabela_preco(
    dados: PropostaTabelaPrecoEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    campos = _validar_tabela_preco(dados)
    repetida = db.query(PropostaTabelaPreco).filter_by(
        funcao=campos["funcao"], modo_calculo=campos["modo_calculo"],
        vezes_por_semana=campos["vezes_por_semana"], horas_por_dia=campos["horas_por_dia"],
    ).first()
    if repetida is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Já existe um preço para essa função e frequência - edite o existente")
    linha = PropostaTabelaPreco(**campos)
    db.add(linha)
    db.commit()
    db.refresh(linha)
    return _serializar_tabela_preco(linha)


@app.put("/propostas-dados/tabela-precos/{linha_id}")
def editar_tabela_preco(
    linha_id: int,
    dados: PropostaTabelaPrecoEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    linha = db.get(PropostaTabelaPreco, linha_id)
    if linha is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preço não encontrado")
    for campo, valor in _validar_tabela_preco(dados).items():
        setattr(linha, campo, valor)
    linha.atualizado_em = datetime.now(timezone.utc)
    db.commit()
    db.refresh(linha)
    return _serializar_tabela_preco(linha)


@app.delete("/propostas-dados/tabela-precos/{linha_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_tabela_preco(
    linha_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    linha = db.get(PropostaTabelaPreco, linha_id)
    if linha is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preço não encontrado")
    db.delete(linha)
    db.commit()


@app.get("/propostas-dados")
def listar_propostas(
    status_filtro: str | None = None,
    busca: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    query = db.query(PropostaComercial)
    if status_filtro:
        query = query.filter(PropostaComercial.status == status_filtro)
    if busca and busca.strip():
        termo = f"%{busca.strip()}%"
        query = query.filter(
            PropostaComercial.cliente_nome.ilike(termo)
            | PropostaComercial.numero.ilike(termo)
            | PropostaComercial.destinatario.ilike(termo)
        )
    propostas = query.order_by(PropostaComercial.data_emissao.desc(), PropostaComercial.id.desc()).all()
    lista = [serializar_proposta(p, com_itens=False) for p in propostas]
    totais = {s["chave"]: {"quantidade": 0, "valor": 0.0} for s in STATUS_PROPOSTA}
    for p in lista:
        totais[p["status"]]["quantidade"] += 1
        totais[p["status"]]["valor"] = round(totais[p["status"]]["valor"] + p["valor_total"], 2)
    return {"propostas": lista, "totais_por_status": totais}


@app.post("/propostas-dados", status_code=status.HTTP_201_CREATED)
def criar_proposta(
    dados: PropostaEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    proposta = PropostaComercial(numero=_novo_numero_proposta(db), criado_por_id=usuario.id)
    _aplicar_dados_proposta(db, proposta, dados)
    db.add(proposta)
    db.commit()
    db.refresh(proposta)
    return serializar_proposta(proposta)


@app.get("/propostas-dados/{proposta_id}")
def detalhe_proposta(
    proposta_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    return serializar_proposta(_proposta_ou_404(db, proposta_id))


@app.put("/propostas-dados/{proposta_id}")
def editar_proposta(
    proposta_id: int,
    dados: PropostaEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    proposta = _proposta_ou_404(db, proposta_id)
    _aplicar_dados_proposta(db, proposta, dados)
    db.commit()
    db.refresh(proposta)
    return serializar_proposta(proposta)


@app.patch("/propostas-dados/{proposta_id}/status")
def mudar_status_proposta(
    proposta_id: int,
    dados: PropostaStatusUpdate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    if dados.status not in CHAVES_STATUS_PROPOSTA:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Situação da proposta inválida")
    proposta = _proposta_ou_404(db, proposta_id)
    proposta.status = dados.status
    proposta.atualizado_em = datetime.now(timezone.utc)
    db.commit()
    db.refresh(proposta)
    return serializar_proposta(proposta, com_itens=False)


@app.post("/propostas-dados/{proposta_id}/duplicar", status_code=status.HTTP_201_CREATED)
def duplicar_proposta(
    proposta_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Copia uma proposta (todas as linhas) como rascunho novo, com a data de hoje -
    o jeito rapido de fazer a proposta de um cliente parecido."""
    origem = _proposta_ou_404(db, proposta_id)
    copia = PropostaComercial(
        numero=_novo_numero_proposta(db),
        status="rascunho",
        cliente_id=origem.cliente_id,
        cliente_nome=origem.cliente_nome,
        destinatario=origem.destinatario,
        cidade_emissao=origem.cidade_emissao,
        data_emissao=hoje_brasilia(),
        servico_subtitulo=origem.servico_subtitulo,
        validade_dias=origem.validade_dias,
        mes_reajuste=origem.mes_reajuste,
        aviso_previo_dias=origem.aviso_previo_dias,
        contato_nome=origem.contato_nome,
        observacoes_proposta=origem.observacoes_proposta,
        anotacoes_internas=f"Copiada da proposta {origem.numero}.",
        criado_por_id=usuario.id,
    )
    colunas = [c.name for c in PropostaItem.__table__.columns if c.name not in ("id", "proposta_id")]
    copia.itens = [PropostaItem(**{c: getattr(i, c) for c in colunas}) for i in origem.itens]
    db.add(copia)
    db.commit()
    db.refresh(copia)
    return serializar_proposta(copia)


@app.delete("/propostas-dados/{proposta_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_proposta(
    proposta_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    db.delete(_proposta_ou_404(db, proposta_id))
    db.commit()


@app.get("/propostas-dados/{proposta_id}/pdf")
def pdf_proposta(
    proposta_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    proposta = _proposta_ou_404(db, proposta_id)
    conteudo = gerar_pdf_proposta(serializar_proposta(proposta))
    nome_cliente = re.sub(r"[^A-Za-z0-9]+", "-", unicodedata.normalize("NFKD", proposta.cliente_nome)
                          .encode("ascii", "ignore").decode()).strip("-") or "cliente"
    nome_arquivo = f"Proposta-CORDSUL-{proposta.numero}-{nome_cliente}.pdf"
    return StreamingResponse(
        BytesIO(conteudo),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nome_arquivo}"'},
    )


# ---------------------------------------------------------------------------
# Solicitacoes de proposta (menu Gerencia > Solicitacoes de Proposta)
# Pedido do cliente antes da proposta: hoje preenchido a mao, no futuro
# gravado pelo agente de IA do WhatsApp via POST/PATCH abaixo. A gerencia
# confere, aprova/recusa e gera a PropostaComercial (reaproveita
# _aplicar_dados_proposta, sem mudar a tela de propostas). Regras em
# solicitacoes_proposta.py.
# Acesso: ver/editar/gerar = modulo "propostas"; aprovar/recusar = gerencia.
# ---------------------------------------------------------------------------

# subtitulo da capa da proposta para cada tipo de servico (o padrao do modelo para limpeza)
SUBTITULO_PROPOSTA_POR_SERVICO = {
    **{t["chave"]: t["label"] for t in TIPOS_SERVICO_COMERCIAL},
    "limpeza": "Limpeza e conservação",
    "outros": "Prestação de serviços",
}


def serializar_solicitacao_proposta(s: SolicitacaoProposta, completo: bool = True) -> dict:
    dados = {
        "id": s.id,
        "criado_em": s.criado_em.isoformat() if s.criado_em else None,
        "atualizado_em": s.atualizado_em.isoformat() if s.atualizado_em else None,
        "origem": s.origem,
        "origem_label": _label_por_chave(ORIGENS_SOLICITACAO, s.origem),
        "cliente_nome": s.cliente_nome,
        "cliente_empresa": s.cliente_empresa,
        "cliente_cnpj": s.cliente_cnpj,
        "cliente_telefone": s.cliente_telefone,
        "cliente_email": s.cliente_email,
        "tipo_servico": s.tipo_servico,
        "tipo_servico_label": _label_por_chave(TIPOS_SERVICO_COMERCIAL, s.tipo_servico),
        "endereco_local": s.endereco_local,
        "cidade": s.cidade,
        "tipo_contrato": s.tipo_contrato,
        "dias_semana": s.dias_semana or [],
        "turno": s.turno,
        "horario_inicio": s.horario_inicio,
        "horario_fim": s.horario_fim,
        "quantidade_pessoas": s.quantidade_pessoas,
        "data_inicio_desejada": s.data_inicio_desejada.isoformat() if s.data_inicio_desejada else None,
        "status": s.status,
        "status_label": _label_por_chave(STATUS_SOLICITACAO, s.status),
        "validado_por": s.validado_por.nome if s.validado_por else None,
        "validado_em": s.validado_em.isoformat() if s.validado_em else None,
        "motivo_recusa": s.motivo_recusa,
        "proposta_id": s.proposta_id,
        "proposta_numero": s.proposta.numero if s.proposta else None,
        "criado_por": s.criado_por.nome if s.criado_por else None,
        "campos_faltando": campos_faltando(s),
    }
    if completo:
        dados["descricao_atividades"] = s.descricao_atividades
        dados["observacoes"] = s.observacoes
        dados["historico_conversa"] = s.historico_conversa
    return dados


def _solicitacao_proposta_ou_404(db: Session, solicitacao_id: int) -> SolicitacaoProposta:
    solicitacao = db.get(SolicitacaoProposta, solicitacao_id)
    if solicitacao is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Solicitação de proposta não encontrada")
    return solicitacao


def _aplicar_dados_solicitacao(solicitacao: SolicitacaoProposta, dados: SolicitacaoPropostaEntrada, campos: set[str]) -> None:
    """Grava so os campos enviados (no POST, todos). Valida o que o Pydantic nao cobre."""
    valores = dados.model_dump(include=campos)
    if valores.get("tipo_servico") is not None and valores["tipo_servico"] not in CHAVES_TIPO_SERVICO_COMERCIAL:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo de serviço inválido")

    novo_status = valores.pop("status", None)
    for campo, valor in valores.items():
        if campo == "dias_semana":
            valor = valor or []
        setattr(solicitacao, campo, valor)

    if not (solicitacao.cliente_nome or solicitacao.cliente_empresa or solicitacao.cliente_telefone):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe pelo menos o nome, a empresa ou o telefone do cliente",
        )

    if novo_status is not None and novo_status != solicitacao.status:
        if novo_status == "aguardando_validacao":
            faltando = campos_faltando(solicitacao)
            if faltando:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Para mandar para validação, preencha: " + ", ".join(faltando),
                )
        if solicitacao.status not in STATUS_EDITAVEIS:
            # reabrindo uma solicitacao aprovada/recusada: a validacao anterior deixa de valer
            solicitacao.validado_por_id = None
            solicitacao.validado_em = None
            solicitacao.motivo_recusa = None
        solicitacao.status = novo_status
    solicitacao.atualizado_em = datetime.now(timezone.utc)


@app.get("/solicitacoes-proposta-dados/config")
def config_solicitacoes_proposta(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Listas que as telas usam e o que o usuario logado pode fazer."""
    return {
        "status": STATUS_SOLICITACAO,
        "origens": ORIGENS_SOLICITACAO,
        "tipos_servico": TIPOS_SERVICO_COMERCIAL,
        "tipos_contrato": TIPOS_CONTRATO,
        "turnos": TURNOS,
        "dias_semana": DIAS_SEMANA,
        "status_editaveis": sorted(STATUS_EDITAVEIS),
        "pode_validar": eh_gerencia(usuario),
    }


@app.get("/solicitacoes-proposta-dados")
def listar_solicitacoes_proposta(
    status_filtro: str | None = None,
    data_de: date | None = None,
    data_ate: date | None = None,
    busca: str | None = None,
    origem: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    query = db.query(SolicitacaoProposta)
    # as conversas de teste do Simulador do agente so aparecem filtrando por elas
    if origem:
        query = query.filter(SolicitacaoProposta.origem == origem)
    else:
        query = query.filter(SolicitacaoProposta.origem != "simulador")
    # o periodo e pela data de criacao no horario de Brasilia
    fuso_brasilia = timezone(timedelta(hours=-3))
    if data_de:
        query = query.filter(SolicitacaoProposta.criado_em >= datetime.combine(data_de, datetime.min.time(), fuso_brasilia))
    if data_ate:
        query = query.filter(
            SolicitacaoProposta.criado_em < datetime.combine(data_ate + timedelta(days=1), datetime.min.time(), fuso_brasilia)
        )
    if busca and busca.strip():
        termo = f"%{busca.strip()}%"
        query = query.filter(
            SolicitacaoProposta.cliente_nome.ilike(termo)
            | SolicitacaoProposta.cliente_empresa.ilike(termo)
            | SolicitacaoProposta.cidade.ilike(termo)
            | SolicitacaoProposta.cliente_telefone.ilike(termo)
        )
    todas = query.order_by(SolicitacaoProposta.criado_em.desc(), SolicitacaoProposta.id.desc()).all()
    # os totais por status ignoram o filtro de status (para os cartoes do topo)
    totais = {s["chave"]: 0 for s in STATUS_SOLICITACAO}
    for s in todas:
        totais[s.status] = totais.get(s.status, 0) + 1
    if status_filtro:
        todas = [s for s in todas if s.status == status_filtro]
    return {
        "solicitacoes": [serializar_solicitacao_proposta(s, completo=False) for s in todas],
        "totais_por_status": totais,
    }


@app.post("/solicitacoes-proposta-dados", status_code=status.HTTP_201_CREATED)
def criar_solicitacao_proposta(
    dados: SolicitacaoPropostaEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Cria uma solicitacao (tela "Nova solicitacao" ou, no futuro, o agente de IA).
    Status aceitos: novo (padrao), em_preenchimento ou aguardando_validacao."""
    solicitacao = SolicitacaoProposta(status="novo", criado_por_id=usuario.id, dias_semana=[])
    campos = set(SolicitacaoPropostaEntrada.model_fields) - {"status"}
    if dados.status is not None:
        campos.add("status")
    _aplicar_dados_solicitacao(solicitacao, dados, campos)
    db.add(solicitacao)
    db.commit()
    db.refresh(solicitacao)
    return serializar_solicitacao_proposta(solicitacao)


@app.get("/solicitacoes-proposta-dados/{solicitacao_id}")
def detalhe_solicitacao_proposta(
    solicitacao_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    return serializar_solicitacao_proposta(_solicitacao_proposta_ou_404(db, solicitacao_id))


@app.patch("/solicitacoes-proposta-dados/{solicitacao_id}")
def editar_solicitacao_proposta(
    solicitacao_id: int,
    dados: SolicitacaoPropostaEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Atualiza so os campos enviados. Aprovar/recusar tem rota propria (gerencia);
    "enviado" fica para a etapa do WhatsApp."""
    solicitacao = _solicitacao_proposta_ou_404(db, solicitacao_id)
    if solicitacao.status == "enviado":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Esta solicitação já foi enviada ao cliente e não pode mais ser alterada",
        )
    _aplicar_dados_solicitacao(solicitacao, dados, dados.model_fields_set)
    db.commit()
    db.refresh(solicitacao)
    return serializar_solicitacao_proposta(solicitacao)


@app.post("/solicitacoes-proposta-dados/{solicitacao_id}/aprovar")
def aprovar_solicitacao_proposta(
    solicitacao_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_gerencia),
):
    solicitacao = _solicitacao_proposta_ou_404(db, solicitacao_id)
    if solicitacao.status in ("aprovado", "enviado"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esta solicitação já foi aprovada")
    faltando = campos_faltando(solicitacao)
    if faltando:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Antes de aprovar, preencha: " + ", ".join(faltando),
        )
    agora = datetime.now(timezone.utc)
    solicitacao.status = "aprovado"
    solicitacao.validado_por_id = usuario.id
    solicitacao.validado_em = agora
    solicitacao.motivo_recusa = None
    solicitacao.atualizado_em = agora
    db.commit()
    db.refresh(solicitacao)
    return serializar_solicitacao_proposta(solicitacao)


@app.post("/solicitacoes-proposta-dados/{solicitacao_id}/recusar")
def recusar_solicitacao_proposta(
    solicitacao_id: int,
    dados: SolicitacaoPropostaRecusa,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_gerencia),
):
    solicitacao = _solicitacao_proposta_ou_404(db, solicitacao_id)
    motivo = (dados.motivo or "").strip()
    if not motivo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe o motivo da recusa")
    if solicitacao.status == "recusado":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esta solicitação já foi recusada")
    if solicitacao.status == "enviado":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esta solicitação já foi enviada ao cliente")
    agora = datetime.now(timezone.utc)
    solicitacao.status = "recusado"
    solicitacao.validado_por_id = usuario.id
    solicitacao.validado_em = agora
    solicitacao.motivo_recusa = motivo
    solicitacao.atualizado_em = agora
    db.commit()
    db.refresh(solicitacao)
    return serializar_solicitacao_proposta(solicitacao)


@app.post("/solicitacoes-proposta-dados/{solicitacao_id}/gerar-proposta", status_code=status.HTTP_201_CREATED)
def gerar_proposta_da_solicitacao(
    solicitacao_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Cria uma Proposta Comercial em rascunho com os dados da solicitacao
    (mesma gravacao da tela de propostas) e guarda o vinculo. Os valores
    vem da tabela de precos; o que nao tem preco fica para a gerencia
    completar na proposta."""
    solicitacao = _solicitacao_proposta_ou_404(db, solicitacao_id)
    if solicitacao.status == "recusado":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esta solicitação foi recusada")
    if solicitacao.proposta is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Esta solicitação já gerou a proposta {solicitacao.proposta.numero}",
        )

    cliente_id = None
    cnpj = so_digitos(solicitacao.cliente_cnpj)
    if cnpj:
        cliente = next(
            (c for c in db.query(Cliente).filter(Cliente.cnpj.isnot(None)).order_by(Cliente.id) if so_digitos(c.cnpj) == cnpj),
            None,
        )
        cliente_id = cliente.id if cliente else None

    padroes = config_propostas(db=db, usuario=usuario)["padroes"]
    try:
        dados, avisos = montar_dados_proposta(
            solicitacao,
            labels_servico=SUBTITULO_PROPOSTA_POR_SERVICO,
            labels_turno={t["chave"]: t["label"] for t in TURNOS},
            tabela_precos=db.query(PropostaTabelaPreco).all(),
            cliente_id=cliente_id,
            hoje_iso=hoje_brasilia().isoformat(),
            padroes=padroes,
        )
    except ValueError as erro:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro))

    proposta = PropostaComercial(numero=_novo_numero_proposta(db), criado_por_id=usuario.id)
    _aplicar_dados_proposta(db, proposta, PropostaEntrada(**dados))
    db.add(proposta)
    db.flush()
    solicitacao.proposta_id = proposta.id
    solicitacao.atualizado_em = datetime.now(timezone.utc)
    db.commit()
    db.refresh(proposta)
    db.refresh(solicitacao)
    if cliente_id:
        avisos.insert(0, "O CNPJ bate com um cliente já cadastrado: a proposta foi vinculada a ele.")
    return {
        "proposta": serializar_proposta(proposta, com_itens=False),
        "avisos": avisos,
        "solicitacao": serializar_solicitacao_proposta(solicitacao),
    }


# ---------------------------------------------------------------------------
# Agente de solicitacao de proposta (etapa 1: Simulador do agente)
# O motor da conversa (agente_proposta.py) nao sabe de onde vem a mensagem:
# aqui ele e usado pela tela Gerencia > Simulador do agente (canal
# "simulador"); na etapa seguinte o webhook da Cloud API oficial do WhatsApp
# (Meta) chama o mesmo processar_mensagem_da_conversa com canal "whatsapp".
# Cada mensagem atualiza a SolicitacaoProposta ligada a conversa (origem
# "simulador", que fica fora da lista de solicitacoes salvo filtrando).
# Acesso: modulo "propostas", o mesmo das solicitacoes.
# ---------------------------------------------------------------------------

FUSO_BRASILIA = timezone(timedelta(hours=-3))


def serializar_conversa_agente(c: ConversaAgente, completo: bool = True) -> dict:
    estado = c.estado or {}
    dados_coletados = estado.get("dados") or {}
    cenario = CENARIOS_POR_CHAVE.get(c.cenario) if c.cenario else None
    dados = {
        "id": c.id,
        "criado_em": c.criado_em.isoformat() if c.criado_em else None,
        "atualizado_em": c.atualizado_em.isoformat() if c.atualizado_em else None,
        "canal": c.canal,
        "telefone": c.telefone,
        "encerrada": c.encerrada,
        "etapa": estado.get("etapa"),
        "etapa_label": ETAPAS_LABEL.get(estado.get("etapa"), estado.get("etapa")),
        "cenario": c.cenario,
        "cenario_nome": cenario["nome"] if cenario else None,
        "cliente": dados_coletados.get("cliente_empresa") or dados_coletados.get("cliente_nome"),
        "total_mensagens": len(c.mensagens or []),
        "solicitacao_id": c.solicitacao_id,
        "solicitacao_status_label": _label_por_chave(STATUS_SOLICITACAO, c.solicitacao.status) if c.solicitacao else None,
        "usuario": c.usuario.nome if c.usuario else None,
        "confirmada": bool(estado.get("confirmada")),
        "pediu_atendente": bool(estado.get("pediu_atendente")),
        "cancelada": bool(estado.get("cancelada")),
    }
    if completo:
        dados["mensagens"] = c.mensagens or []
        dados["dados"] = dados_coletados
        dados["observacoes"] = observacoes_do_estado(estado)
        if cenario:
            dados["cenario_mensagens"] = cenario["mensagens"]
            dados["verificacao"] = verificar_cenario(cenario, estado)
    return dados


def _conversa_agente_ou_404(db: Session, conversa_id: int) -> ConversaAgente:
    conversa = db.get(ConversaAgente, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversa não encontrada")
    return conversa


def _historico_para_solicitacao(mensagens: list) -> list:
    """Mensagens da conversa no formato que a tela da solicitacao mostra (autor, texto, em)."""
    historico = []
    for m in mensagens:
        try:
            quando = datetime.fromisoformat(m["em"]).astimezone(FUSO_BRASILIA).strftime("%d/%m/%Y %H:%M")
        except (KeyError, TypeError, ValueError):
            quando = ""
        historico.append({"autor": "Cliente" if m.get("autor") == "cliente" else "Agente", "texto": m.get("texto", ""), "em": quando})
    return historico


def _gravar_solicitacao_da_conversa(db: Session, conversa: ConversaAgente, usuario_id: int | None) -> str | None:
    """Copia os dados coletados para a solicitacao da conversa (cria na primeira
    informacao util, alem do telefone). Devolve um aviso se nao conseguiu gravar."""
    estado = conversa.estado or {}
    dados = dict(estado.get("dados") or {})
    historico = _historico_para_solicitacao(conversa.mensagens or [])
    solicitacao = conversa.solicitacao
    if solicitacao is None:
        if not any(v for campo, v in dados.items() if campo != "cliente_telefone"):
            return None
        solicitacao = SolicitacaoProposta(status="em_preenchimento", criado_por_id=usuario_id, dias_semana=[])
    elif solicitacao.status not in STATUS_EDITAVEIS:
        # a gerencia ja aprovou/recusou: a conversa nao mexe mais nos dados, so no historico
        solicitacao.historico_conversa = historico
        return None

    valores = {
        **dados,
        "origem": "simulador" if conversa.canal == "simulador" else "whatsapp",
        "observacoes": observacoes_do_estado(estado),
        "historico_conversa": historico,
    }
    try:
        entrada = SolicitacaoPropostaEntrada(**valores)
        _aplicar_dados_solicitacao(solicitacao, entrada, entrada.model_fields_set)
    except (ValidationError, HTTPException) as erro:
        if solicitacao.id is not None:
            db.refresh(solicitacao)  # descarta o que ficou pela metade
        detalhe = erro.detail if isinstance(erro, HTTPException) else "; ".join(e["msg"] for e in erro.errors())
        return f"A solicitação não foi atualizada: {detalhe}"

    if estado.get("confirmada") and solicitacao.status in STATUS_EDITAVEIS:
        # cliente confirmou o resumo: com o minimo preenchido ja vai para a validacao da gerencia
        solicitacao.status = "em_preenchimento" if campos_faltando(solicitacao) else "aguardando_validacao"
    if conversa.solicitacao is None:
        db.add(solicitacao)
        conversa.solicitacao = solicitacao
    return None


def processar_mensagem_da_conversa(db: Session, conversa: ConversaAgente, texto: str, usuario_id: int | None) -> str | None:
    """Passa a mensagem do cliente pelo motor, guarda a conversa e atualiza a
    solicitacao. Usado pelo simulador e, depois, pelo webhook do WhatsApp.
    Nao faz commit. Devolve o aviso de gravacao (ou None)."""
    agora = datetime.now(timezone.utc)
    resultado = processar_mensagem(conversa.estado or None, texto, hoje_brasilia(), telefone=conversa.telefone)
    mensagens = list(conversa.mensagens or [])
    mensagens.append({"autor": "cliente", "texto": texto, "em": agora.isoformat()})
    if resultado["reiniciada"]:
        # "novo pedido" depois de encerrar: a solicitacao anterior fica como esta e nasce outra
        conversa.solicitacao = None
        mensagens = mensagens[-1:]
    mensagens.extend({"autor": "agente", "texto": r, "em": agora.isoformat()} for r in resultado["respostas"])

    conversa.estado = resultado["estado"]
    conversa.mensagens = mensagens
    conversa.encerrada = resultado["estado"].get("etapa") == "encerrada"
    conversa.atualizado_em = agora
    aviso = _gravar_solicitacao_da_conversa(db, conversa, usuario_id)

    if resultado["finalizada"] and conversa.solicitacao is not None:
        db.flush()
        conversa.mensagens = mensagens + [
            {"autor": "agente", "texto": f"Número do seu pedido: *{conversa.solicitacao.id}*.", "em": agora.isoformat()}
        ]
        conversa.solicitacao.historico_conversa = _historico_para_solicitacao(conversa.mensagens)
    return aviso


@app.get("/simulador-agente-dados/config")
def config_simulador_agente(
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    return {
        "telefone_padrao": TELEFONE_TESTE,
        "cenarios": [{"chave": c["chave"], "nome": c["nome"], "total_mensagens": len(c["mensagens"])} for c in CENARIOS],
    }


@app.get("/simulador-agente-dados/conversas")
def listar_conversas_simulador(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    conversas = (
        db.query(ConversaAgente)
        .filter(ConversaAgente.canal == "simulador")
        .order_by(ConversaAgente.atualizado_em.desc(), ConversaAgente.id.desc())
        .limit(50)
        .all()
    )
    return [serializar_conversa_agente(c, completo=False) for c in conversas]


@app.post("/simulador-agente-dados/conversas", status_code=status.HTTP_201_CREATED)
def criar_conversa_simulador(
    dados: ConversaAgenteEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    if dados.cenario and dados.cenario not in CENARIOS_POR_CHAVE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cenário de teste não encontrado")
    telefone = (dados.telefone or "").strip() or TELEFONE_TESTE
    conversa = ConversaAgente(
        canal="simulador", telefone=telefone, estado={}, mensagens=[], cenario=dados.cenario, usuario_id=usuario.id
    )
    db.add(conversa)
    db.commit()
    db.refresh(conversa)
    return serializar_conversa_agente(conversa)


@app.get("/simulador-agente-dados/conversas/{conversa_id}")
def detalhe_conversa_simulador(
    conversa_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    return serializar_conversa_agente(_conversa_agente_ou_404(db, conversa_id))


@app.post("/simulador-agente-dados/conversas/{conversa_id}/mensagens")
def enviar_mensagem_simulador(
    conversa_id: int,
    dados: MensagemAgenteEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """O usuario faz o papel do cliente; a resposta do agente volta na conversa."""
    conversa = _conversa_agente_ou_404(db, conversa_id)
    if conversa.canal != "simulador":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Só é possível escrever em conversas do simulador")
    texto = dados.texto.strip()
    if not texto:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Escreva a mensagem do cliente")
    aviso = processar_mensagem_da_conversa(db, conversa, texto, usuario.id)
    db.commit()
    db.refresh(conversa)
    return {"conversa": serializar_conversa_agente(conversa), "aviso": aviso}


@app.delete("/simulador-agente-dados/conversas/{conversa_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_conversa_simulador(
    conversa_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(exigir_modulo("propostas")),
):
    """Apaga a conversa de teste e a solicitacao de teste que ela criou
    (se essa solicitacao ja gerou proposta, a solicitacao fica)."""
    conversa = _conversa_agente_ou_404(db, conversa_id)
    if conversa.canal != "simulador":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Só é possível apagar conversas do simulador")
    solicitacao = conversa.solicitacao
    db.delete(conversa)
    if solicitacao is not None and solicitacao.origem == "simulador" and solicitacao.proposta_id is None:
        db.delete(solicitacao)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
