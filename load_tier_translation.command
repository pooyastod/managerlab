#!/bin/bash
cd "$(dirname "$0")"
docker compose up -d >/dev/null 2>&1
export DATABASE_URL=postgresql+psycopg://fm:fm@localhost:5432/fm
python3 -u research/tier_translation/load_to_db.py > data/processed/research/load_tier_translation_out.txt 2>&1
