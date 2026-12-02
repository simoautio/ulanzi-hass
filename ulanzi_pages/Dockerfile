ARG BUILD_FROM=ghcr.io/home-assistant/base:latest
FROM ${BUILD_FROM}
RUN apk add --no-cache python3 py3-aiohttp py3-pillow tzdata
COPY app.py icons.py energy.py font.json index.html draw.js /app/
CMD ["python3", "-u", "/app/app.py"]
