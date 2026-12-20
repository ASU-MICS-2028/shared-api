# Compute: build from the repo root with  docker build -f compute/Dockerfile .
# No public domain: only the kit reaches it, over the Coolify network.
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY compute compute
RUN mkdir /data && chown nobody /data
VOLUME /data
USER nobody
EXPOSE 8000
CMD ["uvicorn", "compute.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
