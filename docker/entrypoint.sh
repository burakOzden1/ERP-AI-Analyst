#!/bin/sh
# Container start: wait for SQL Server, load the demo data once, then serve the API.
set -eu

export SQLCMDPASSWORD="$DB_PASSWORD"

echo "Waiting for SQL Server at $DB_SERVER ..."
tries=0
until python -m analyst.check_db --create >/dev/null 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -ge 60 ]; then
        echo "SQL Server did not answer within 5 minutes:"
        python -m analyst.check_db --create
        exit 1
    fi
    sleep 5
done

data_loaded() {
    python - <<'EOF'
from sqlalchemy import inspect, text
from analyst.config import get_engine

engine = get_engine()
loaded = inspect(engine).has_table("STOCK_OUTLOOK", schema="dw")
if loaded:
    with engine.connect() as conn:
        loaded = conn.execute(text("SELECT COUNT(*) FROM dw.STOCK_OUTLOOK")).scalar() > 0
raise SystemExit(0 if loaded else 1)
EOF
}

if ! data_loaded; then
    echo "Loading the demo data (first start takes a few minutes) ..."
    for f in sql/*.sql; do
        echo "  $f"
        sqlcmd -S "$DB_SERVER" -U "$DB_USER" -d "$DB_NAME" -C -b -I -i "$f" >/dev/null
    done
    python -m analyst.generate_data --seed "${SEED:-42}"
    python -m analyst.etl
    python -m analyst.forecast
    python -m analyst.anomalies
    echo "Demo data loaded."
else
    echo "Demo data already loaded."
fi

exec python -m analyst.api
