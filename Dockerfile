FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 AGENTSHIELD_CONTAINER=1
COPY src/ src/
COPY examples/finance/ examples/finance/
RUN mkdir /state && chown 65534:65534 /state && sed -i '/^rho =/a ask = true' examples/finance/policy.toml
USER 65534:65534
CMD ["python","-m","agentshield.cli","http","--policy","examples/finance/policy.toml","--state","/state","--","python","examples/finance/bank.py"]
