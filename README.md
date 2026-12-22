# Monitor de caixa d'água 1313

Projeto final do Módulo 4, Computação em Nuvem (EMPREENDAIoT). Um sensor simulado informa o nível e a vazão de uma caixa d'água de 1000 L, e a nuvem avisa quando há vazamento ou nível baixo. Todos os dados são inventados.

```mermaid
flowchart LR
    S[Simulador IoT] -->|POST /eventos| A[API REST]
    A -->|400: formato errado| S
    A -->|leitura aceita, 202| F[(Fila<br/>Redis Streams)]
    F --> C[Consumidor<br/>streaming]
    C -->|válida| E[(Postgres<br/>eventos)]
    C -->|impossível| D[(Postgres<br/>DLQ)]
    C -.->|ACK depois de gravar| F
    E --> B[Relatório diário<br/>batch]
    E --> R[GET /resumo]
```

## Rodar

```bash
echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d --build --wait
python3 simulador/simulador_iot.py
docker compose logs consumidor
docker compose run --rm batch
```

## Rotas

| Rota | O que faz | Respostas |
|---|---|---|
| `GET /health` | diz se a API está de pé | 200 |
| `POST /eventos` | recebe uma leitura | 202 aceita, 400 formato errado, 503 fila fora |
| `GET /resumo` | mostra o resumo processado | 200, 503 banco fora |
| `GET /dlq` | mostra as leituras isoladas e o motivo | 200, 503 banco fora |

## Regras

- **Formato errado** (campo faltando, texto no lugar de número): a API devolve 400 e nada entra na fila.
- **Valor impossível** (nível de 137%): o formato está certo, então entra na fila, e o consumidor isola na DLQ.
- **Duplicado:** o `event_id` é a chave da tabela, então o banco não aceita a mesma leitura duas vezes.
- **ACK:** só é enviado depois de gravar. Se o consumidor cair antes, a fila entrega de novo.
- **Vazamento:** mais de 0,5 L/min com o registro fechado. **Nível baixo:** menos de 20%.

## Testes e versões

O GitHub Actions roda os testes em todo push. Uma tag como `v1.0.0` publica a imagem `1.0.0` no registry do GitHub, mas só se os testes passarem. O `render.yaml` aponta para essa versão exata.

## Limite conhecido

A rota `POST /eventos` é aberta, porque os dados são simulados. Em uso real, cada sensor teria a própria credencial.
