# zlib CLI（heartleo/zlib）容器化封装
# 作用：自动探测当前网络能连通的 Z-Library 域名，然后搜书/下载
FROM alpine:3.20 AS fetch
ARG ZLIB_VERSION=v0.0.16
ARG GITHUB_MIRROR=
ARG TARGETARCH=amd64
RUN apk add --no-cache curl tar coreutils
RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64) A=x86_64 ;; \
      arm64) A=arm64 ;; \
      *) echo "unsupported TARGETARCH: ${TARGETARCH}"; exit 1 ;; \
    esac; \
    V="${ZLIB_VERSION#v}"; \
    URL="${GITHUB_MIRROR}https://github.com/heartleo/zlib/releases/download/${ZLIB_VERSION}/zlib_${V}_linux_${A}.tar.gz"; \
    echo "fetch: ${URL}"; \
    curl -fsSL --retry 3 -o /tmp/zlib.tar.gz "${URL}"; \
    mkdir -p /out; \
    tar -xzf /tmp/zlib.tar.gz -C /out; \
    BIN="$(find /out -type f -name zlib | head -n1)"; \
    test -n "${BIN}"; \
    install -m 0755 "${BIN}" /out/zlib-bin

FROM alpine:3.20
RUN apk add --no-cache ca-certificates tzdata && \
    mkdir -p /home/zlib /downloads
COPY --from=fetch /out/zlib-bin /usr/local/bin/zlib
ENV HOME=/home/zlib
WORKDIR /downloads
ENTRYPOINT ["zlib"]
CMD ["--help"]
