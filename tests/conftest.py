"""Os testes apagam as tabelas, por isso só aceitam um banco com "teste" no nome."""
import os
import uuid

import pytest
from fastapi.testclient import TestClient

assert "teste" in os.environ.get("DATABASE_URL", ""), "use um banco com 'teste' no nome"

from app import banco, consumidor
from app.api import app
from app.config import DEVICE_ID, FILA, conectar_fila


@pytest.fixture
def fila():
    banco.criar_tabelas()
    with banco.conectar() as c:
        c.execute("TRUNCATE brutos, eventos, dlq, resumo_diario")
    f = conectar_fila()
    f.delete(FILA)
    consumidor.preparar(f)
    return f


@pytest.fixture
def api(fila):
    with TestClient(app) as cliente:
        yield cliente


@pytest.fixture
def evento():
    def criar(**troca):
        return {"event_id": str(uuid.uuid4()), "device_id": DEVICE_ID,
                "timestamp": "2026-01-01T12:00:00Z", "nivel_pct": 60, "vazao_l_min": 3.0,
                "registro_aberto": False} | troca
    return criar
