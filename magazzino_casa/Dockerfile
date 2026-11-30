FROM python:3.12-alpine

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN pip install --no-cache-dir aiohttp==3.10.11

WORKDIR /app
COPY app/ /app/

CMD ["python", "-u", "main.py"]
