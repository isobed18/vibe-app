FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /data

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=5 \
  CMD python3 -c "import urllib.request, sys; urllib.request.urlopen('http://localhost:8001/health') or sys.exit(1)"

# NOTE: Single worker — SQLite does not support safe concurrent multi-process
# writes. Switch to PostgreSQL + --workers N for production horizontal scaling.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001", "--log-level", "info"]
