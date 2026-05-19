FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /data

EXPOSE 8004

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=5 \
  CMD python3 -c "import urllib.request, sys; urllib.request.urlopen('http://localhost:8004/health') or sys.exit(1)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8004", "--log-level", "info"]
