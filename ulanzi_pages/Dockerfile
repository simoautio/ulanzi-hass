ARG BUILD_FROM=ghcr.io/home-assistant/base:latest
FROM ${BUILD_FROM}
RUN apk add --no-cache python3 py3-aiohttp py3-pillow
COPY app.py icons.py font.json index.html /app/
CMD ["python3", "-u", "/app/app.py"]
