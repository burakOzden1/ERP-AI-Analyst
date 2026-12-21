# The analyst service: Python, ODBC Driver 18 and sqlcmd. Loads the demo data on first start, then serves the API.
FROM python:3.12-slim-bookworm

# Microsoft ODBC Driver 18 + sqlcmd (mssql-tools18), libgomp1 for LightGBM
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates libgomp1 \
 && curl -fsSL -o /tmp/packages-microsoft-prod.deb https://packages.microsoft.com/config/debian/12/packages-microsoft-prod.deb \
 && dpkg -i /tmp/packages-microsoft-prod.deb \
 && rm /tmp/packages-microsoft-prod.deb \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 mssql-tools18 unixodbc \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:/opt/mssql-tools18/bin:$PATH"

WORKDIR /app

# Dependencies first, so code changes do not reinstall them. Dev tools are kept so the tests can run in the container.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-install-project

COPY . .
RUN uv sync --locked \
 && useradd --create-home --uid 10001 analyst \
 && chown -R analyst /app \
 && chmod +x docker/entrypoint.sh

USER analyst
EXPOSE 8000
ENTRYPOINT ["/app/docker/entrypoint.sh"]
