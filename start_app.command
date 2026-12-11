#!/bin/bash
cd "$(dirname "$0")"
docker compose up -d
export DATABASE_URL=postgresql+psycopg://fm:fm@localhost:5432/fm
python3 -m streamlit run app/streamlit_app.py --server.port 8503 --server.headless true
