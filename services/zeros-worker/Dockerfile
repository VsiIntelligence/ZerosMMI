# Zeros worker. Reproduces the host test environment: Python 3.12, ffmpeg with the encoders the pipelines use, and the pinned requirements.
# NOT BUILT in the environment this was written in (no Docker there). Build with: docker build -t zeros-worker services/zeros-worker
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
ENV ZEROS_WORKER_DATA=/data \
    ZEROS_WORKER_HOST=0.0.0.0 \
    ZEROS_WORKER_PORT=8790
VOLUME ["/data"]
EXPOSE 8790
# The API refuses a non-loopback bind without ZEROS_WORKER_TOKEN: set it in the environment (see docker-compose.worker.yml).
CMD ["python", "-m", "zeros_worker"]
