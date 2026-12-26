FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    AGENTSHIELD_DATABASE_FILE=/run/secrets/database
WORKDIR /app
COPY deploy/controller-lock.txt /app/controller-lock.txt
RUN python -m pip install --no-cache-dir --disable-pip-version-check --no-deps --only-binary=:all: \
    --require-hashes -r /app/controller-lock.txt && python -m pip check
COPY src/agentshield/ /app/src/agentshield/
COPY deploy/probe.py /app/probe.py
USER 65534:65534
EXPOSE 8789
HEALTHCHECK --interval=20s --timeout=4s --start-period=5s --retries=3 CMD ["python","/app/probe.py"]
ENTRYPOINT ["python","-m","agentshield.enterprise.server"]
CMD ["--config","/run/secrets/access","--bind","0.0.0.0"]
