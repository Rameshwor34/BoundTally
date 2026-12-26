FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
RUN python -m pip install --only-binary=:all: --no-cache-dir --disable-pip-version-check \
    numpy==2.3.5 scipy==1.17.1 pydantic==2.12.5 docstring-parser==0.17.0 \
    PyYAML==6.0.3 jsonschema==4.25.1 z3-solver==4.15.4.0 \
    annotated-types==0.8.0 attrs==26.1.0 jsonschema-specifications==2025.9.1 \
    pydantic-core==2.41.5 referencing==0.37.0 rpds-py==2026.12.2 \
    typing-inspection==0.4.5 typing-extensions==4.16.0
ENV PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 PYTHONHASHSEED=0 SECAGENT_GENERATE=False
USER 65534:65534
