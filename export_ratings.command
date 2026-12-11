#!/bin/bash
cd "$(dirname "$0")"
docker compose up -d >/dev/null 2>&1
export DATABASE_URL=postgresql+psycopg://fm:fm@localhost:5432/fm
python3 -u research/export_for_ratings.py > data/processed/research/export_out.txt 2>&1
echo "== finished" >> data/processed/research/export_out.txt
