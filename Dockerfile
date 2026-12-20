FROM node:24-slim AS web
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000
WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd --create-home appuser
COPY backend ./backend
COPY deploy ./deploy
COPY --from=web /build/dist ./frontend/dist
RUN mkdir -p /app/data/uploads && chown -R appuser:appuser /app/data
USER appuser
ENV UPLOAD_DIR=/app/data/uploads
EXPOSE 8000
CMD ["sh","-c","uvicorn deploy.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
