# =====================================================================
# Mesa de Ayuda Híbrida · Dockerfile Multi-Stage
# Stage 1: Node 20 -> compila el frontend React (Vite)
# Stage 2: Python 3.11-slim -> FastAPI sirve API + estáticos compilados
# =====================================================================

# ---------------------------------------------------------------------
# Stage 1 · Build del frontend (React + Vite)
# ---------------------------------------------------------------------
FROM node:20-alpine AS frontend-build
WORKDIR /build

COPY frontend/package.json ./
RUN npm install --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------
# Stage 2 · Runtime de producción (FastAPI + estáticos React)
# ---------------------------------------------------------------------
FROM python:3.11-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Backend (paquete `app`): incluye las migraciones de esquema (Alembic)
COPY backend/ ./backend/
COPY data/ ./data/

# Frontend compilado (index.html, widget.html, widget-loader.js, assets/)
COPY --from=frontend-build /build/dist ./frontend/dist

# Manuales .pptx: los lee `_manual_context` desde MANUALS_DIR (fuente, no dist)
# y Vite los sirve además en /manuales/*.pptx desde dist.
COPY --from=frontend-build /build/public ./frontend/public

RUN useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "backend", "--proxy-headers", "--forwarded-allow-ips", "*"]
