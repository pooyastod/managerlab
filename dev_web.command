#!/bin/bash
# Same as start_web.command, but restarts the app whenever a file changes (for development)
cd "$(dirname "$0")"
docker compose up -d
export DATABASE_URL=postgresql+psycopg://fm:fm@localhost:5432/fm
export FMAP_ADMIN=1     # enables the /api/admin/job endpoints (data maintenance)
lsof -ti :8504 | xargs kill 2>/dev/null; sleep 1
echo "Open http://localhost:8504 (reloads on code changes)"
python3 -m uvicorn web.api:app --host 127.0.0.1 --port 8504 --reload
