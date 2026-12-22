# Imagem pequena, com versão fixa do Python
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv

# Usuário comum, sem poderes de administrador
RUN useradd --no-create-home --shell /usr/sbin/nologin app1313

# As dependências mudam pouco e vêm primeiro. Assim o Docker reaproveita
# esta camada quando só o código muda.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# O código muda sempre e vem por último
COPY app/ app/

USER app1313
EXPOSE 8000

# O Render informa a porta na variável PORT; fora dele, usa 8000
CMD ["sh", "-c", "exec uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
