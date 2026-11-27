FROM python:3.12-slim AS build
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir setuptools==80.9.0
COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY migrations/ ./migrations/
RUN pip install --no-cache-dir --no-deps --no-build-isolation .

FROM python:3.12-slim
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 APP_ENV=production PORT=10000
RUN useradd --system --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin modelador
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
USER 10001:10001
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '10000') + '/healthz', timeout=4).close()"]
CMD ["python", "-m", "modelador.webapp.serve"]
