FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY hmcp/ hmcp/
RUN useradd -u 1000 -m hmcp && git config --system --add safe.directory '*'
USER 1000:1000
EXPOSE 8000
CMD ["python", "-m", "hmcp.server"]
