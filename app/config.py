"""Configuração. Endereços e senhas vêm de variáveis de ambiente, nunca do código."""
import os

import redis

VERSAO = "1.0.0"
FINAL = "1313"                       # identificador de 4 dígitos
DEVICE_ID = f"caixa-dagua-{FINAL}"
FILA = f"{DEVICE_ID}:telemetria"


def conectar_fila() -> redis.Redis:
    return redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True,
                                socket_connect_timeout=10, socket_timeout=10)
