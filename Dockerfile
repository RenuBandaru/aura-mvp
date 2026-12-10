# AURA in one container: the React screens, the API and the engine, with the invented sample data.
#
#   docker compose up --build          then open http://localhost:7071
#
# or without compose:
#
#   docker build -t aura-mvp .
#   docker run -p 7071:7071 -v aura-data:/data aura-mvp
#
# The first start with an empty /data loads the sample data. Sign-in, Azure SQL and email stay off,
# because their settings (AURA_AUTH, AURA_SQL_CONNECTION, AURA_MAIL) are not set in the image.

# ---- Stage 1: build the React screens into web/dist ----
FROM node:22-alpine AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# ---- Stage 2: run the API, which also serves the built screens ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
# The local server uses only the Python standard library, so there is nothing to pip install.
COPY engine/aura_engine ./engine/aura_engine
COPY api/dev_server.py ./api/dev_server.py
COPY api/aura_api ./api/aura_api
COPY --from=web /src/web/dist ./web/dist

# Data lives in a SQLite file on a volume, through the same SQL store code Azure SQL uses.
RUN useradd --create-home aura && mkdir /data && chown aura /data
USER aura
VOLUME /data
EXPOSE 7071
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7071/')" || exit 1
CMD ["python", "api/dev_server.py", "--host", "0.0.0.0", "--port", "7071", "--sqlite", "/data/aura.db"]
