import pytest


def test_health(api):
    r = api.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.headers["X-Matricula-Final"] == "1313"


def test_leitura_correta_vai_para_a_fila(api, evento):
    assert api.post("/eventos", json=evento()).status_code == 202


@pytest.mark.parametrize("troca", [
    {"event_id": "abc"}, {"device_id": "outro"}, {"timestamp": "ontem"},
    {"timestamp": "2026-01-01T12:00:00"}, {"timestamp": "0001-01-01T00:00:00+14:00"},
    {"nivel_pct": "60"}, {"nivel_pct": None}, {"nivel_pct": True}, {"nivel_pct": 10**400},
    {"registro_aberto": "sim"},
])
def test_formato_errado_devolve_400(api, evento, troca):
    r = api.post("/eventos", json=evento(**troca))
    assert r.status_code == 400
    assert r.json()["erros"][0]["campo"] == next(iter(troca))


@pytest.mark.parametrize("corpo", ["", "nao-json", "[1]", "{}", '{"nivel_pct": NaN}'])
def test_corpo_que_nao_e_leitura_devolve_400(api, corpo):
    r = api.post("/eventos", content=corpo, headers={"Content-Type": "application/json"})
    assert r.status_code == 400


def test_verbo_e_rota_errados(api):
    assert api.get("/eventos").status_code == 405
    assert api.get("/nao-existe").status_code == 404
