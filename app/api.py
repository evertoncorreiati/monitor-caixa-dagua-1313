"""API REST. Não guarda nada na memória (stateless): fila e banco ficam fora dela."""
import os
import threading
from contextlib import asynccontextmanager

import psycopg
import redis
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import banco, consumidor
from app.config import DEVICE_ID, FILA, FINAL, VERSAO, conectar_fila
from app.validacao import Leitura

fila = conectar_fila()


@asynccontextmanager
async def ciclo(_: FastAPI):
    banco.criar_tabelas()
    parar = threading.Event()
    # No Compose o consumidor é outro contêiner. O plano gratuito do Render não tem
    # serviço de segundo plano, então lá ele roda em uma thread ao lado da API.
    if os.environ.get("CONSUMIDOR_NA_API") == "1":
        threading.Thread(target=consumidor.executar, args=(parar,), daemon=True).start()
    yield
    parar.set()


app = FastAPI(title=f"Monitor de caixa d'água {FINAL}", version=VERSAO, lifespan=ciclo)


@app.middleware("http")
async def identificar(request: Request, seguir):
    resposta = await seguir(request)
    resposta.headers["X-Matricula-Final"] = FINAL
    return resposta


@app.exception_handler(RequestValidationError)
async def entrada_invalida(_: Request, erro: RequestValidationError):
    """O FastAPI usaria 422; o contrato deste projeto é 400."""
    erros = [{"campo": ".".join(str(p) for p in e["loc"][1:]) or "corpo", "erro": e["msg"]}
             for e in erro.errors()]
    return JSONResponse({"matricula_final": FINAL, "erros": erros}, status_code=400)


@app.exception_handler(redis.RedisError)
@app.exception_handler(psycopg.OperationalError)
async def dependencia_fora(_: Request, erro: Exception):
    return JSONResponse({"matricula_final": FINAL, "erro": "fila ou banco indisponível"}, status_code=503)


@app.get("/")
def inicio():
    return {"servico": DEVICE_ID, "versao": VERSAO, "rotas": ["/health", "/resumo", "/dlq", "/docs"]}


@app.get("/health")
def health():
    """Diz só se a API está de pé. Não testa o banco: reiniciar a API não conserta o banco."""
    return {"status": "ok", "matricula_final": FINAL, "versao": VERSAO}


@app.post("/eventos", status_code=202)
def receber(leitura: Leitura):
    """202 = aceito para processar depois. Quem processa é o consumidor."""
    msg = fila.xadd(FILA, {"corpo": leitura.model_dump_json()})
    return {"situacao": "na fila", "mensagem_id": msg, "event_id": leitura.event_id}


@app.get("/resumo")
def resumo():
    return banco.resumo()


@app.get("/dlq")
def dlq():
    return banco.listar_dlq()
