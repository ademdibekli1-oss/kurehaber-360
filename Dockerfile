FROM python:3.11-slim

ENV TZ_NAME=Europe/Istanbul \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir requests feedparser beautifulsoup4 tweepy google-genai \
    python-dotenv Pillow starlette uvicorn tzdata

COPY kurehaber.py index.html ./

EXPOSE 8000
CMD ["python", "kurehaber.py"]
