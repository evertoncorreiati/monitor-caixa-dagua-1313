"""Processamento em lote (batch): resume os dias inteiros de uma vez.

Pode rodar de novo sem duplicar: o dia que já existe é atualizado.
"""
from app import banco
from app.config import DEVICE_ID


def gerar() -> list[tuple]:
    with banco.conectar() as c:
        return c.execute("""
            INSERT INTO resumo_diario
            SELECT (momento AT TIME ZONE 'America/Sao_Paulo')::date, count(*), avg(nivel_pct),
                   count(*) FILTER (WHERE alerta = 'vazamento')
            FROM eventos GROUP BY 1
            ON CONFLICT (dia) DO UPDATE SET leituras = excluded.leituras,
                nivel_medio = excluded.nivel_medio, vazamentos = excluded.vazamentos
            RETURNING dia, leituras, nivel_medio, vazamentos""").fetchall()


if __name__ == "__main__":
    banco.criar_tabelas()
    for dia, leituras, nivel, vazamentos in gerar():
        print(f"[{DEVICE_ID}] [BATCH] dia={dia} leituras={leituras} "
              f"nivel_medio={nivel:.2f} vazamentos={vazamentos}")
