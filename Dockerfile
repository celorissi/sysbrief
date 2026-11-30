FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.json /app/config.json
COPY app /app/app
RUN mkdir -p /app/data

EXPOSE 8090
CMD ["gunicorn", "--chdir", "/app/app", "--bind", "0.0.0.0:8090", "--workers", "2", "--threads", "4", "main:app"]
