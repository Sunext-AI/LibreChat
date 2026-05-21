FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
COPY scripts ./scripts
COPY README.md ./

RUN pip install --no-cache-dir .

EXPOSE 8002

CMD ["policy-mcp-server"]
