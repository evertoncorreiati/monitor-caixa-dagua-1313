"""As duas validações do projeto.

1. Formato (Leitura): a API confere na entrada. Se estiver errado, devolve 400 e
   quem enviou precisa corrigir.
2. Regra física (fora_da_faixa): o consumidor confere depois da fila. O formato está
   certo, mas o valor é impossível, sinal de sensor com defeito. Vai para a DLQ.
"""
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StrictBool

from app.config import DEVICE_ID

LIMITES = {"nivel_pct": (0.0, 100.0), "vazao_l_min": (0.0, 60.0)}
VAZAO_VAZAMENTO = 0.5   # L/min saindo com o registro fechado
NIVEL_BAIXO = 20.0      # % da caixa

Numero = Annotated[float, Field(strict=True, allow_inf_nan=False)]


def em_utc(momento: datetime) -> datetime:
    if momento.tzinfo is None:
        raise ValueError("informe o fuso, por exemplo 2026-12-22T10:00:00Z")
    try:
        return momento.astimezone(timezone.utc)
    except OverflowError:
        raise ValueError("data fora do intervalo aceito") from None


class Leitura(BaseModel):
    event_id: UUID
    device_id: Literal[DEVICE_ID]
    timestamp: Annotated[datetime, AfterValidator(em_utc)]
    nivel_pct: Numero
    vazao_l_min: Numero
    registro_aberto: StrictBool


def fora_da_faixa(leitura: Leitura) -> list[str]:
    """Devolve os motivos; lista vazia significa leitura possível."""
    return [f"{campo}: {getattr(leitura, campo):g} fora da faixa de {minimo:g} a {maximo:g}"
            for campo, (minimo, maximo) in LIMITES.items()
            if not minimo <= getattr(leitura, campo) <= maximo]


def classificar_alerta(leitura: Leitura) -> str:
    """Água saindo com o registro fechado é vazamento, e tem prioridade sobre nível baixo."""
    if not leitura.registro_aberto and leitura.vazao_l_min > VAZAO_VAZAMENTO:
        return "vazamento"
    if leitura.nivel_pct < NIVEL_BAIXO:
        return "nivel_baixo"
    return "nenhum"
