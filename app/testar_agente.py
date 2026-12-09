"""
Roda todos os cenarios de cenarios_agente.py no motor do agente
(agente_proposta.py), sem banco e sem WhatsApp, e mostra o que passou.
Rode depois de qualquer mudanca no agente.

COMO USAR
---------
    docker compose exec app python testar_agente.py          # resumo
    docker compose exec app python testar_agente.py -v       # mostra as conversas
"""

import sys
from datetime import date

from agente_proposta import processar_mensagem
from cenarios_agente import CENARIOS, TELEFONE_TESTE, verificar


def rodar(cenario: dict, mostrar: bool) -> list[dict]:
    estado = None
    hoje = date.today()
    for texto in cenario["mensagens"]:
        resultado = processar_mensagem(estado, texto, hoje, telefone=TELEFONE_TESTE)
        estado = resultado["estado"]
        if mostrar:
            print(f"  cliente > {texto}")
            for resposta in resultado["respostas"]:
                print("  agente  > " + resposta.replace("\n", "\n            "))
    return verificar(cenario, estado)


def main():
    mostrar = "-v" in sys.argv
    falhas = 0
    for cenario in CENARIOS:
        if mostrar:
            print(f"\n=== {cenario['chave']} ===")
        checagens = rodar(cenario, mostrar)
        erros = [c for c in checagens if not c["ok"]]
        print(f"[{'OK  ' if not erros else 'FALHOU'}] {cenario['chave']} ({len(checagens) - len(erros)}/{len(checagens)})")
        for e in erros:
            print(f"         {e['campo']}: esperado {e['esperado']!r}, obtido {e['obtido']!r}")
        falhas += bool(erros)
    print(f"\n{len(CENARIOS) - falhas} de {len(CENARIOS)} cenarios passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
