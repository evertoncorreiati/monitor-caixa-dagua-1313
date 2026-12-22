"""Do POST até o resumo, com fila e banco de verdade."""
import pytest

from app import banco, consumidor, relatorio_diario
from app.config import FILA
from app.validacao import Leitura, classificar_alerta


def pendentes(fila):
    return fila.xpending(FILA, consumidor.GRUPO)["pending"]


def test_duplicado_e_invalido_nao_mudam_o_resumo(api, fila, evento):
    primeiro = evento()
    api.post("/eventos", json=primeiro)
    api.post("/eventos", json=evento(nivel_pct=50))
    consumidor.ler(fila, ">")
    antes = api.get("/resumo").json()

    assert api.post("/eventos", json=primeiro).status_code == 202            # mesmo event_id
    assert api.post("/eventos", json=evento(nivel_pct=137.0)).status_code == 202
    consumidor.ler(fila, ">")
    depois = api.get("/resumo").json()

    assert antes["eventos_validos_unicos"] == 2 and antes["nivel_pct"]["media"] == 55
    assert depois == antes | {"mensagens_recebidas": 4, "duplicados_ignorados": 1, "invalidos_isolados": 1}
    assert "137" in api.get("/dlq").json()[0]["motivo"]


def test_ack_so_depois_de_gravar(fila, evento, monkeypatch):
    fila.xadd(FILA, {"corpo": Leitura(**evento()).model_dump_json()})

    def banco_fora(*_):
        raise RuntimeError("queda simulada")

    with monkeypatch.context() as m:
        m.setattr(consumidor, "gravar", banco_fora)
        with pytest.raises(RuntimeError):
            consumidor.ler(fila, ">")
    assert pendentes(fila) == 1                 # sem ACK, a mensagem continua na fila

    assert consumidor.ler(fila, "0") == 1       # ao voltar, é processada
    assert pendentes(fila) == 0
    assert banco.resumo()["eventos_validos_unicos"] == 1


def test_queda_entre_gravar_e_ack_nao_conta_duas_vezes(fila, evento):
    corpo = Leitura(**evento()).model_dump_json()
    msg = fila.xadd(FILA, {"corpo": corpo})
    fila.xreadgroup(consumidor.GRUPO, consumidor.NOME, {FILA: ">"})
    consumidor.gravar(msg, corpo)               # gravou e caiu antes do ACK
    antes = banco.resumo()
    assert consumidor.ler(fila, "0") == 1
    assert pendentes(fila) == 0
    assert banco.resumo() == antes


@pytest.mark.parametrize("corpo", ["", "nao-json", "\x00", "{}", "[" * 9000])
def test_lixo_na_fila_vai_para_a_dlq_sem_travar(fila, corpo):
    fila.xadd(FILA, {"corpo": corpo})
    consumidor.ler(fila, ">")
    assert banco.resumo()["invalidos_isolados"] == 1
    assert pendentes(fila) == 0


@pytest.mark.parametrize("aberto,vazao,nivel,esperado", [
    (False, 3, 60, "vazamento"), (False, 0.5, 60, "nenhum"), (True, 10, 60, "nenhum"),
    (True, 10, 19.9, "nivel_baixo"), (False, 3, 10, "vazamento"), (True, 10, 20, "nenhum"),
])
def test_alertas(evento, aberto, vazao, nivel, esperado):
    leitura = Leitura(**evento(registro_aberto=aberto, vazao_l_min=vazao, nivel_pct=nivel))
    assert classificar_alerta(leitura) == esperado


def test_batch_pode_rodar_de_novo(api, fila, evento):
    api.post("/eventos", json=evento())
    api.post("/eventos", json=evento(nivel_pct=50))
    consumidor.ler(fila, ">")
    primeira = relatorio_diario.gerar()
    assert primeira == relatorio_diario.gerar()
    assert primeira[0][1:] == (2, 55, 2)
