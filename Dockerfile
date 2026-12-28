# 1. Build the React frontend
FROM node:22-slim AS web
WORKDIR /app
RUN npm install -g pnpm@10.34.3
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
# Empty means "the API is on the same origin as the site"
ENV VITE_API_URL=""
RUN pnpm build

# 2. Run FastAPI, which also serves the built frontend
FROM python:3.12-slim
WORKDIR /app
# CPU-only PyTorch: the default Linux build pulls in several GB of CUDA libraries
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt
COPY server server
COPY rag-reranker-crossencoder rag-reranker-crossencoder
COPY --from=web /app/dist dist
ENV DATABASE_PATH=/data/synthesis.db COOKIE_SECURE=true
# One worker only: live runs are held in memory
CMD ["sh", "-c", "exec uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
