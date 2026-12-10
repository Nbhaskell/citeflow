# CiteFlow: the API, the MCP tools (in process) and the built web UI in one container.
# Build: docker build -t citeflow .   Steps to run and deploy: docs/DEPLOY.md

FROM node:24.24.0-alpine@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4 AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CITEFLOW_DEPLOYED=true \
    CITEFLOW_DB_PATH=/data/citeflow.db
WORKDIR /app
COPY requirements.txt ./
# requirements.txt pins every package, dependencies included, so pip resolves nothing itself.
RUN pip install --no-deps -r requirements.txt
COPY citeflow/ citeflow/
COPY universe/ universe/
COPY --from=web /web/dist web/dist
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin citeflow \
    && mkdir /data && chown citeflow /data
VOLUME /data
EXPOSE 8400
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8400/api/status', timeout=4)"]
# Starts as root only to give /data to the service user: a host volume (Fly.io) mounts root-owned,
# and a command run as root may have left files there. The service itself runs as uid 10001.
CMD ["sh", "-c", "chown -R citeflow:citeflow /data && exec setpriv --reuid=citeflow --regid=citeflow --clear-groups python -m citeflow"]
