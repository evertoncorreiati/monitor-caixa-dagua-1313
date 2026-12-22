"""Armazenamento no Postgres."""
import os
import time

import psycopg

from app.config import DEVICE_ID, FINAL, VERSAO

TABELAS = """
-- Tudo o que chegou, como chegou, e o que foi feito com cada mensagem.
CREATE TABLE IF NOT EXISTS brutos (
    mensagem_id text PRIMARY KEY, corpo text NOT NULL, resultado text NOT NULL,
    recebido_em timestamptz NOT NULL DEFAULT now());
-- Leituras válidas. A chave primária event_id é o que impede contar duas vezes.
CREATE TABLE IF NOT EXISTS eventos (
    event_id uuid PRIMARY KEY, momento timestamptz NOT NULL,
    nivel_pct double precision NOT NULL, vazao_l_min double precision NOT NULL,
    registro_aberto boolean NOT NULL, alerta text NOT NULL);
-- Dead-Letter Queue: mensagens inválidas, com o motivo.
CREATE TABLE IF NOT EXISTS dlq (
    mensagem_id text PRIMARY KEY, corpo text NOT NULL, motivo text NOT NULL,
    isolado_em timestamptz NOT NULL DEFAULT now());
-- Resultado do processamento em lote (batch).
CREATE TABLE IF NOT EXISTS resumo_diario (
    dia date PRIMARY KEY, leituras int NOT NULL, nivel_medio double precision NOT NULL,
    vazamentos int NOT NULL);
"""


def conectar():
    """Usada com "with": confirma no fim do bloco ou desfaz tudo se houver erro."""
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10)


def criar_tabelas():
    """O banco pode demorar mais que a API para ligar, então tenta por até 1 minuto."""
    for tentativa in range(12):
        try:
            with conectar() as c:
                # A trava evita que API e consumidor criem as tabelas ao mesmo tempo.
                c.execute("SELECT pg_advisory_xact_lock(1313)")
                c.execute(TABELAS)
            return
        except psycopg.OperationalError:
            if tentativa == 11:
                raise
            time.sleep(5)


def resumo() -> dict:
    with conectar() as c:
        n, vazamentos, baixos, media, minimo, maximo, ultima = c.execute("""
            SELECT count(*), count(*) FILTER (WHERE alerta = 'vazamento'),
                   count(*) FILTER (WHERE alerta = 'nivel_baixo'),
                   avg(nivel_pct), min(nivel_pct), max(nivel_pct), max(momento)
            FROM eventos""").fetchone()
        recebidas, duplicados, invalidos = c.execute("""
            SELECT count(*), count(*) FILTER (WHERE resultado = 'duplicado'),
                   count(*) FILTER (WHERE resultado = 'invalido') FROM brutos""").fetchone()
    return {
        "matricula_final": FINAL,
        "device_id": DEVICE_ID,
        "versao": VERSAO,
        "mensagens_recebidas": recebidas,
        "eventos_validos_unicos": n,
        "duplicados_ignorados": duplicados,
        "invalidos_isolados": invalidos,
        "alertas": {"vazamento": vazamentos, "nivel_baixo": baixos},
        "nivel_pct": {"media": round(media, 2), "min": minimo, "max": maximo} if n else None,
        "ultima_leitura": ultima.isoformat() if n else None,
    }


def listar_dlq() -> list[dict]:
    with conectar() as c:
        linhas = c.execute("SELECT mensagem_id, corpo, motivo FROM dlq "
                           "ORDER BY isolado_em DESC LIMIT 50").fetchall()
    return [{"mensagem_id": m, "corpo": corpo, "motivo": motivo} for m, corpo, motivo in linhas]
