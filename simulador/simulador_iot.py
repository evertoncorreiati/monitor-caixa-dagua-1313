"""Simulador do sensor da caixa d'água (1000 L). Todos os dados são inventados.

Uso: python3 simulador/simulador_iot.py [endereço da API]
Envia 5 leituras válidas (2 com vazamento), repete uma e manda uma impossível.
"""
import json
import random
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone

DEVICE_ID = "caixa-dagua-1313"
API = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
CAPACIDADE_L = 1000
VAZAMENTO_EM = (2, 3)      # leituras com o registro fechado e água saindo

nivel = random.uniform(80.0, 95.0)


def gerar_evento(vazando=False):
    """Cada leitura representa 5 minutos de consumo."""
    global nivel
    vazao = random.uniform(2.0, 5.0) if vazando else random.uniform(6.0, 16.0)
    nivel -= vazao * 5 / CAPACIDADE_L * 100
    return {
        "event_id": str(uuid.uuid4()),   # identidade única da leitura
        "device_id": DEVICE_ID,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "nivel_pct": round(nivel, 1),
        "vazao_l_min": round(vazao, 1),
        "registro_aberto": not vazando,
    }


def log(texto):
    print(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} [{DEVICE_ID}] [INGESTAO] {texto}",
          flush=True)


def chamar(caminho, dados=None):
    corpo = json.dumps(dados).encode() if dados else None
    pedido = urllib.request.Request(API + caminho, data=corpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=120) as resposta:  # o Render gratuito demora a acordar
        return json.load(resposta)


def publicar(tipo, evento):
    resposta = chamar("/eventos", evento)
    log(f"PUBLICADO tipo={tipo} msg={resposta['mensagem_id']} {json.dumps(evento)}")


def esperar(alvo):
    """Espera o consumidor terminar; a fila é assíncrona."""
    for _ in range(60):
        resumo = chamar("/resumo")
        if all(resumo[campo] >= valor for campo, valor in alvo.items()):
            return resumo
        time.sleep(1)
    log("RESULTADO FALHA: o processamento não terminou em 1 minuto")
    sys.exit(1)


def contagem(titulo, r):
    log(f"{titulo}: validos={r['eventos_validos_unicos']} duplicados={r['duplicados_ignorados']} "
        f"invalidos={r['invalidos_isolados']} vazamentos={r['alertas']['vazamento']}")


def main():
    inicio = chamar("/resumo")
    contagem("INICIO", inicio)

    eventos = []
    for i in range(5):
        eventos.append(gerar_evento(vazando=i in VAZAMENTO_EM))
        publicar("valido", eventos[-1])
        time.sleep(1)
    antes = esperar({"eventos_validos_unicos": inicio["eventos_validos_unicos"] + 5})
    contagem("ANTES do duplicado e do invalido", antes)

    # O sensor não recebeu a resposta e enviou de novo: mesmo event_id.
    publicar("DUPLICADO", eventos[VAZAMENTO_EM[0]])
    # Sensor com defeito: formato certo, mas uma caixa não passa de 100%.
    publicar("INVALIDO", gerar_evento() | {"nivel_pct": 137.0})

    depois = esperar({"duplicados_ignorados": inicio["duplicados_ignorados"] + 1,
                      "invalidos_isolados": inicio["invalidos_isolados"] + 1})
    contagem("DEPOIS do duplicado e do invalido", depois)

    iguais = all(antes[c] == depois[c] for c in
                 ("eventos_validos_unicos", "alertas", "nivel_pct", "ultima_leitura"))
    log("RESULTADO OK: contagem, alertas e médias não mudaram" if iguais
        else "RESULTADO FALHA: o resumo dos válidos mudou")
    return 0 if iguais else 1


if __name__ == "__main__":
    sys.exit(main())
