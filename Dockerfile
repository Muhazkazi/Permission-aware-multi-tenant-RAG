FROM python:3.11-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY app ./app
ARG EMBEDDING_EXTRAS=""
RUN pip install --no-cache-dir ".${EMBEDDING_EXTRAS}" && pip check
COPY alembic ./alembic
COPY alembic.ini ./
COPY scripts/demo_runtime.py scripts/seed_demo.py scripts/run_benchmarks.py scripts/scale_benchmark.py ./scripts/
COPY scripts/feedback_totals.py scripts/company.py scripts/change_classification.py scripts/change_read_grant.py ./scripts/

RUN install -d -m 0700 /var/lib/rag/uploads

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--no-proxy-headers", "--host", "0.0.0.0", "--port", "8000"]
