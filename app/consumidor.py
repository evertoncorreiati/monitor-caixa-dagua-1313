"""Consumidor da fila (streaming): processa cada leitura assim que ela chega.

A fila (Redis Streams) entrega "pelo menos uma vez", então a mesma leitura pode
aparecer de novo. Por isso o consumidor é idempotente: repetir não muda o resultado.
"""
import os
import threading
from datetime import datetime, timezone

import psycopg
import redis
from pydantic import ValidationError

from app import banco
from app.config import DEVICE_ID, FILA, conectar_fila
from app.validacao import Leitura, classificar_alerta, fora_da_faixa

GRUPO = "processador"
NOME = "consumidor-1"


def log(texto: str):
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(f"{agora} [{DEVICE_ID}] [PROCESSAMENTO] {texto}", flush=True)


def gravar(msg: str, corpo: str) -> tuple[str, str]:
    """Decide o destino da mensagem e grava. Devolve o resultado e um detalhe para o log."""
    leitura, motivos = None, []
    try:
        leitura = Leitura.model_validate_json(corpo)
        motivos = fora_da_faixa(leitura)
    except ValidationError:
        motivos = ["formato inválido"]
    corpo = corpo.replace("\x00", "\\0")  # o Postgres não aceita o caractere nulo

    # Uma transação só: ou tudo é gravado, ou nada é.
    with banco.conectar() as c:
        if c.execute("SELECT 1 FROM brutos WHERE mensagem_id = %s", (msg,)).fetchone():
            return "reentrega", ""   # gravada antes de uma queda; faltava só o ACK
        if motivos:
            resultado, detalhe = "invalido", "; ".join(motivos)
            c.execute("INSERT INTO dlq (mensagem_id, corpo, motivo) VALUES (%s, %s, %s)",
                      (msg, corpo, detalhe))
        else:
            alerta = classificar_alerta(leitura)
            novo = c.execute(
                """INSERT INTO eventos VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (event_id) DO NOTHING RETURNING 1""",
                (leitura.event_id, leitura.timestamp, leitura.nivel_pct,
                 leitura.vazao_l_min, leitura.registro_aberto, alerta)).fetchone()
            resultado = "processado" if novo else "duplicado"
            detalhe = f"event_id={leitura.event_id} alerta={alerta}"
        c.execute("INSERT INTO brutos (mensagem_id, corpo, resultado) VALUES (%s, %s, %s)",
                  (msg, corpo, resultado))
    return resultado, detalhe


def tratar(fila: redis.Redis, msg: str, corpo: str) -> str:
    resultado, detalhe = gravar(msg, corpo)
    # O ACK vem só agora, depois de gravar. Se o programa cair antes desta linha,
    # a fila entrega a mensagem de novo e nada se perde.
    fila.xack(FILA, GRUPO, msg)
    texto = {"processado": "PROCESSADO", "duplicado": "DUPLICADO ignorado",
             "invalido": "INVALIDO isolado na DLQ", "reentrega": "REENTREGA ignorada"}[resultado]
    log(f"{texto} msg={msg} {detalhe} ACK enviado")
    return resultado


def preparar(fila: redis.Redis):
    try:
        fila.xgroup_create(FILA, GRUPO, id="0", mkstream=True)
    except redis.ResponseError as erro:
        if "BUSYGROUP" not in str(erro):  # BUSYGROUP: o grupo já existe
            raise


def ler(fila: redis.Redis, a_partir_de: str) -> int:
    """">" lê mensagens novas; "0" lê as que este consumidor recebeu e não confirmou."""
    resposta = fila.xreadgroup(GRUPO, NOME, {FILA: a_partir_de}, count=20)
    mensagens = resposta[0][1] if resposta else []
    for msg, campos in mensagens:
        tratar(fila, msg, campos.get("corpo", ""))
    return len(mensagens)


def executar(parar: threading.Event):
    # Intervalo entre consultas à fila vazia: na nuvem é maior, para caber na cota gratuita.
    intervalo = float(os.environ.get("INTERVALO_FILA_S", "1"))
    fila = conectar_fila()
    while not parar.is_set():
        try:
            preparar(fila)
            while ler(fila, "0"):  # primeiro, o que ficou sem ACK
                pass
            log("aguardando leituras")
            while not parar.is_set():
                if not ler(fila, ">"):
                    parar.wait(intervalo)
        except (redis.RedisError, psycopg.Error) as erro:
            # Só o tipo do erro: a mensagem completa poderia mostrar o endereço do banco.
            log(f"conexão falhou ({type(erro).__name__}); nova tentativa em 5 s")
            parar.wait(5)


if __name__ == "__main__":
    import signal

    fim = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: fim.set())  # "docker stop" encerra com calma
    banco.criar_tabelas()
    executar(fim)
