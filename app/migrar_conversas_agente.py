"""
Cria a tabela conversas_agente (Gerencia > Simulador do agente; depois as
conversas do WhatsApp). So cria essa tabela - nao mexe em nenhuma outra.

Idempotente: pode rodar mais de uma vez sem problema (checkfirst).

COMO USAR
---------
Rode na VPS, dentro do container da aplicacao:
    docker compose exec app python migrar_conversas_agente.py
"""

import models  # noqa: F401  (registra usuarios/solicitacoes_proposta, alvos das chaves estrangeiras)
from database import engine
from models import ConversaAgente


def main():
    ConversaAgente.__table__.create(bind=engine, checkfirst=True)
    print("executado: tabela conversas_agente criada (ou ja existia)")


if __name__ == "__main__":
    main()
