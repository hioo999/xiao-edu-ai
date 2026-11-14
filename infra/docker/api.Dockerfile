FROM python:3.11-slim
WORKDIR /app
COPY apps/api/pyproject.toml ./apps/api/pyproject.toml
# 走腾讯云内网 pip 源：本机实测 49ms，pypi.org 直接超时（12s）。换源前一次构建要 1h20m。
ARG PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple
RUN pip install --no-cache-dir --index-url "$PIP_INDEX_URL" \
    "argon2-cffi>=23,<26" \
    "cryptography>=43,<46" \
    "fastapi>=0.115,<1" \
    "httpx>=0.27,<1" \
    "pillow>=11,<12" \
    "python-dotenv>=1,<2" \
    "python-multipart>=0.0.9,<1" \
    "uvicorn[standard]>=0.34,<1"
COPY apps/api ./apps/api
COPY packages ./packages
COPY scripts ./scripts
RUN mkdir -p /data /backups && chown -R 10001:10001 /app /data /backups
ENV PYTHONPATH=/app
USER 10001
CMD ["uvicorn", "apps.api.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
