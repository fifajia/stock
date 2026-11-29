FROM python:3.12-slim

ENV PYTHONUTF8=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app

# MySQL 8.4 authentication needs RSA support without TLS (image only).
RUN pip install --no-cache-dir . "PyMySQL[rsa]>=1.1" \
    && useradd --create-home --uid 10001 stock

USER stock

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
