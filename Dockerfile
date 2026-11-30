FROM python:3.13-slim

WORKDIR /app
COPY . /app
RUN useradd --system --uid 10001 --create-home testatlas \
    && mkdir -p /data \
    && chown -R testatlas:testatlas /app /data

ENV HOST=0.0.0.0
ENV PORT=8000
ENV TESTATLAS_DB_PATH=/data/testatlas.sqlite3
EXPOSE 8000
VOLUME ["/data"]
USER testatlas
CMD ["python", "server.py"]
