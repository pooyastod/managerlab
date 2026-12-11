#!/bin/bash
# Start managerlab: the database (Docker) and the web app at http://localhost:8504
cd "$(dirname "$0")"
docker compose up -d
export DATABASE_URL=postgresql+psycopg://fm:fm@localhost:5432/fm
python3 -m pip install --quiet fastapi "uvicorn[standard]" httpx 2>/dev/null
lsof -ti :8504 | xargs kill 2>/dev/null; sleep 1
echo "Open http://localhost:8504  (the first page can take a few seconds while the tables load)"
python3 -m uvicorn web.api:app --host 127.0.0.1 --port 8504
