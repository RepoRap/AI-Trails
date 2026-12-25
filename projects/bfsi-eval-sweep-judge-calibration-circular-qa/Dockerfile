ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install --no-cache-dir . && mkdir -p /data && chown 65534:65534 /data
USER 65534:65534
ENV JUDGEGATE_DB=/data/judgegate.sqlite JUDGEGATE_TELEMETRY=/data/telemetry.jsonl
ENTRYPOINT ["judgegate"]
CMD ["--help"]
