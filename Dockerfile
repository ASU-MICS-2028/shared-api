# The portal is a React app in web/, built once here and served by the gateway from static/app
FROM node:22-slim AS portal
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
# Coolify health checks run curl inside the container
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY gateway gateway
COPY --from=portal /gateway/static/app gateway/static/app
# SQLite lives on a mounted volume at /data
RUN mkdir /data && chown nobody /data
VOLUME /data
USER nobody
EXPOSE 8000
CMD ["uvicorn", "gateway.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
