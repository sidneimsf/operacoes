"""
Adiciona as colunas valor e categoria_desconto na tabela colaborador_eventos -
usadas pelo lancamento "Desconto" (adiantamento salarial, segunda via VA/VT,
Metlife, multa de transito, outros).

Idempotente: pode rodar mais de uma vez sem problema.

COMO USAR
---------
Rode na VPS, dentro do container da aplicacao:
    docker compose exec app python migrar_desconto_colaborador.py
"""

from sqlalchemy import text

from database import engine


def main():
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE colaborador_eventos ADD COLUMN IF NOT EXISTS valor DOUBLE PRECISION"))
        conn.execute(text("ALTER TABLE colaborador_eventos ADD COLUMN IF NOT EXISTS categoria_desconto VARCHAR(30)"))
        print("executado: colunas valor e categoria_desconto adicionadas em colaborador_eventos")


if __name__ == "__main__":
    main()
