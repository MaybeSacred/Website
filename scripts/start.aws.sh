#!/bin/sh
set -eu

cd /var/nginx
python=${1:-python3.13}
if ! sudo test -f /etc/website/data-ingestion.env; then
    echo "Create /etc/website/data-ingestion.env with POSTGRES_DSN before starting." >&2
    exit 1
fi
if [ ! -x data-ingestion-server/.venv/bin/python ]; then
    "$python" -m venv data-ingestion-server/.venv
fi
data-ingestion-server/.venv/bin/python -m pip install --upgrade ./data-ingestion-server

sudo install -m 644 scripts/website-core.service scripts/website-data-ingestion.service /etc/systemd/system/
sudo install -m 644 nginx/default /etc/nginx/sites-available/default
sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl enable website-core website-data-ingestion
sudo systemctl restart website-core website-data-ingestion

# Uvicorn only answers after database initialization has completed.
ready=false
for attempt in $(seq 1 60); do
    if curl --fail --silent --max-time 2 --output /dev/null http://127.0.0.1:8080/ &&
       curl --fail --silent --max-time 2 --output /dev/null http://127.0.0.1:8000/api/; then
        ready=true
        break
    fi
    sleep 1
done
if [ "$ready" != true ]; then
    sudo journalctl -u website-core -u website-data-ingestion -n 40 --no-pager
    echo "Website services did not become ready." >&2
    exit 1
fi
sudo systemctl reload nginx
curl --fail --silent --output /dev/null http://127.0.0.1/api/
curl --fail --silent --output /dev/null http://127.0.0.1/pi-website/libraries
curl --fail --silent --output /dev/null http://127.0.0.1/dist/assets/index.js
