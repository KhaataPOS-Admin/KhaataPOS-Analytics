FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY schema.sql clickhouse.sql clickhouse_wh.py sync.py transform.py curated.py lookups.py .

ENV PYTHONUNBUFFERED=1
CMD ["python", "sync.py"]
