import os
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

JWT_SECRET_KEY = os.environ["JWT_SECRET_KEY"]
JWT_ALGORITHM = "HS256"
JWT_EXPIRA_HORAS = 24 * 7  # 7 dias - equipe pequena, prioriza nao pedir login toda hora


def hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verificar_senha(senha: str, senha_hash: str) -> bool:
    return bcrypt.checkpw(senha.encode("utf-8"), senha_hash.encode("utf-8"))


def criar_token(usuario_id: int, papel: str) -> str:
    agora = datetime.now(timezone.utc)
    expira_em = agora + timedelta(hours=JWT_EXPIRA_HORAS)
    # iat (emitido em): permite derrubar os tokens emitidos antes de uma troca de senha
    payload = {"sub": str(usuario_id), "papel": papel, "iat": int(agora.timestamp()), "exp": expira_em}
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decodificar_token(token: str) -> dict:
    return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
