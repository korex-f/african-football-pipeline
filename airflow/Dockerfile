FROM apache/airflow:3.1.8

USER root

# Install system dependencies for Playwright
RUN apt-get update && apt-get install -y \
    libglib2.0-0 \
    libnss3 \
    libnspr4 \
    libdbus-1-3 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    libatspi2.0-0 \
    libatomic1 \
    && rm -rf /var/lib/apt/lists/*

USER airflow

# The project (decision 43). The DAG imports the package
# african_football; the tasks read config/ and write data/ in
# /opt/airflow/project (docker-compose.yaml mounts both folders, thus a change
# of the config or the data needs no new image). A change of src/ needs a new
# image: docker compose build.
WORKDIR /opt/airflow/project
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
COPY config/ ./config/
RUN pip install --no-cache-dir .

# The browser of the Playwright version that the project installed. The
# download tries 3 times, because one DNS failure must not stop the build.
RUN for attempt in 1 2 3; do \
        playwright install chromium && exit 0; \
        echo "playwright install failed (attempt $attempt)"; sleep 10; \
    done; exit 1
