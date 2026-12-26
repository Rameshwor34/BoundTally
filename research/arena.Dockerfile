FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
COPY arena-linux.txt /opt/arena-linux.txt
RUN python -m pip install --only-binary=:all: --no-cache-dir uv==0.10.2 && \
    uv pip install --system --no-cache --only-binary :all: -r /opt/arena-linux.txt && \
    uv pip check --system
ENV PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 PYTHONHASHSEED=0 HOME=/tmp GIT_PYTHON_REFRESH=quiet
USER 65534:65534
WORKDIR /tmp
