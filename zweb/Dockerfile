# zweb —— Z-Library 网页网关（zlib CLI + FastAPI 单页前端）
FROM python:3.12-alpine

ARG ZLIB_VERSION=v0.0.16
# 国内网络拉 GitHub 慢就传 --build-arg GITHUB_MIRROR=https://ghproxy.net/
ARG GITHUB_MIRROR=
# pip 走国内源：--build-arg PIP_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
ARG PIP_INDEX=https://pypi.org/simple

ENV PYTHONUNBUFFERED=1 \
    HOME=/home/zlib \
    ZLIB_DOWNLOAD_DIR=/downloads

RUN apk add --no-cache ca-certificates tzdata curl tar && \
    set -eux; \
    arch="$(uname -m)"; \
    case "$arch" in x86_64) A=x86_64 ;; aarch64|arm64) A=arm64 ;; *) echo "unsupported $arch"; exit 1 ;; esac; \
    V="${ZLIB_VERSION#v}"; \
    URL="${GITHUB_MIRROR}https://github.com/heartleo/zlib/releases/download/${ZLIB_VERSION}/zlib_${V}_linux_${A}.tar.gz"; \
    echo "fetch: $URL"; \
    curl -fsSL --retry 3 -o /tmp/zlib.tgz "$URL"; \
    mkdir -p /tmp/zlib; \
    tar -xzf /tmp/zlib.tgz -C /tmp/zlib; \
    BIN="$(find /tmp/zlib -type f -name zlib | head -n1)"; \
    test -n "$BIN"; \
    install -m 0755 "$BIN" /usr/local/bin/zlib; \
    zlib version; \
    rm -rf /tmp/zlib /tmp/zlib.tgz

RUN pip install --no-cache-dir -i "$PIP_INDEX" \
    "fastapi==0.115.6" "uvicorn==0.34.0" "pydantic==2.10.4"

RUN mkdir -p /app/static /home/zlib /downloads /harvest /library
COPY app.py /app/app.py
COPY harvest.py /app/harvest.py
COPY harvest_loop.py /app/harvest_loop.py
COPY core/*.py /app/core/
COPY db/*.py /app/db/
COPY adapters/*.py /app/adapters/
COPY services/*.py /app/services/
COPY routers/*.py /app/routers/
COPY static/ /app/static/

WORKDIR /app
EXPOSE 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8090/healthz >/dev/null 2>&1 || exit 1
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8090", "--log-level", "info"]
