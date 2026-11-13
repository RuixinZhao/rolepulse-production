FROM python:3.11-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get install -y --no-install-recommends \
        fonts-wqy-zenhei \
        chromium \
        libreoffice-writer \
        nodejs \
        npm \
    && rm -rf /var/lib/apt/lists/*

ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium \
    NODE_PATH=/usr/local/lib/node_modules

RUN npm install --global playwright@1.61.1

WORKDIR /app/backend

COPY backend/requirements.txt ./requirements.txt
RUN --mount=type=cache,id=jobgraph-pip,target=/root/.cache/pip \
    python -m pip install --retries 10 --timeout 120 --upgrade pip \
    && python -m pip install --retries 10 --timeout 120 -r requirements.txt

COPY backend/ /app/backend/

RUN mkdir -p \
    /app/backend/runtime \
    /app/backend/storage/resumes \
    /app/backend/data/knowledge-graphs \
    /app/Data

EXPOSE 5172

HEALTHCHECK --interval=15s --timeout=5s --start-period=45s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5172/api/v1/health', timeout=4).read()"

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5172", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
