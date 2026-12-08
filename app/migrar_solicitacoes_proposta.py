"""
Cria a tabela solicitacoes_proposta (menu Gerencia > Solicitacoes de
Proposta). So cria essa tabela - nao mexe em nenhuma outra.

Idempotente: pode rodar mais de uma vez sem problema (checkfirst).

COMO USAR
---------
Rode na VPS, dentro do container da aplicacao:
    docker compose exec app python migrar_solicitacoes_proposta.py
"""

import models  # noqa: F401  (registra usuarios/propostas_comerciais, alvos das chaves estrangeiras)
from database import engine
from models import SolicitacaoProposta


def main():
    SolicitacaoProposta.__table__.create(bind=engine, checkfirst=True)
    print("executado: tabela solicitacoes_proposta criada (ou ja existia)")


if __name__ == "__main__":
    main()
