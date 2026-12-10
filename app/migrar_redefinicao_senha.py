"""
Redefinicao de senha:
- adiciona a coluna senha_alterada_em em usuarios (derruba as sessoes
  abertas quando a senha muda);
- cria a tabela redefinicoes_senha (links de redefinicao gerados pelo
  administrador).

Idempotente: pode rodar mais de uma vez sem problema.

COMO USAR
---------
Rode na VPS, dentro do container da aplicacao:
    docker compose exec app python migrar_redefinicao_senha.py
"""

from sqlalchemy import text

from database import engine
from models import RedefinicaoSenha


def main():
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS senha_alterada_em TIMESTAMP WITH TIME ZONE"))
        print("executado: coluna senha_alterada_em adicionada em usuarios")
    RedefinicaoSenha.__table__.create(bind=engine, checkfirst=True)
    print("executado: tabela redefinicoes_senha criada (se ainda nao existia)")


if __name__ == "__main__":
    main()
