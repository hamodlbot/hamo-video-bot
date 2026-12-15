# For running the bot on a real host later (Render, a VPS, anywhere with Docker).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data \
    PORT=8080

# ffmpeg merges video+audio and handles audio-only downloads.
# deno is the JavaScript runtime yt-dlp wants for YouTube; the build continues
# without it if the download fails, it just loses some YouTube formats.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates unzip \
 && rm -rf /var/lib/apt/lists/* \
 && (curl -fsSL https://github.com/denoland/deno/releases/latest/download/deno-x86_64-unknown-linux-gnu.zip -o /tmp/deno.zip \
     && unzip -o /tmp/deno.zip -d /usr/local/bin && chmod +x /usr/local/bin/deno && rm /tmp/deno.zip \
     || echo "deno install skipped")

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN mkdir -p /data

EXPOSE 8080
CMD ["python", "bot.py"]
