# One container for the hosted demo: the web app plus its own PostgreSQL and MongoDB.
# Data inside the container is temporary, which is fine for mock data.
FROM mongo:8

RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

WORKDIR /app
COPY requirements.txt .
RUN uv venv --python 3.13 /venv \
 && uv pip install --python /venv --no-cache -r requirements.txt

COPY repair_agent repair_agent
COPY data data
COPY db db
COPY deploy/start.sh /start.sh
RUN sed -i 's/\r$//' /start.sh && chmod +x /start.sh

ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2
EXPOSE 10000
ENTRYPOINT ["/start.sh"]
