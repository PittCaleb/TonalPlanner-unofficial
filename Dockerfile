# Tonal Planner (the tonalweb package), as run on the apps server behind Caddy.
#
# Data (the shared workout library, the sign-in log and the name cache) lives in /data: mount a volume there.
# To keep the library and log in MySQL instead, set TONALWEB_DATABASE=mysql and TONALWEB_MYSQL_URL.
# Settings come from the environment: TONAL_CLIENT_ID and TONALWEB_SECRET_KEY are required. Behind a reverse proxy
# that only it can reach, also set FORWARDED_ALLOW_IPS (e.g. "*") so the app sees https and marks cookies secure.
FROM python:3.14-slim
LABEL org.opencontainers.image.source="https://github.com/PittCaleb/TonalPlanner-unofficial" \
      org.opencontainers.image.description="Tonal Planner: an unofficial companion for Tonal owners" \
      org.opencontainers.image.licenses="MIT"

# MALLOC_ARENA_MAX: by default each busy thread can get its own pool of memory, and freed memory stays in them.
ENV PYTHONDONTWRITEBYTECODE=1 \
    MALLOC_ARENA_MAX=2 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TONALWEB_DATA_DIR=/data \
    TONALWEB_CACHE_DIR=/data/cache

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install ".[mysql]" \
    && useradd --create-home --uid 10001 app \
    && mkdir -p /data/cache \
    && chown -R app /data

# The date of the merge this image was built from (YYYY-MM-DD), shown on the About page. Last, so it doesn't undo the
# build cache for the steps above.
ARG MERGED_ON=""
ENV TONALWEB_MERGED_ON=$MERGED_ON

USER app
EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

# One worker on purpose: rate limits and short-lived caches are kept in memory.
# No request log here: it would keep IP addresses for as long as the container lives. The web server in front logs them.
CMD ["tonalweb", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
