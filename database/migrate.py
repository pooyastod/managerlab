"""Idempotent upgrade for databases created before manual corrections existed (PostgreSQL only)."""
from sqlalchemy import text
def ensure(engine):
    if engine.dialect.name != "postgresql": return
    with engine.begin() as c:
        c.execute(text("ALTER TABLE manager_appointments DROP CONSTRAINT IF EXISTS manager_appointments_role_check"))
        c.execute(text("ALTER TABLE manager_appointments ADD CONSTRAINT manager_appointments_role_check CHECK (role IN ('permanent','interim','caretaker','unknown','coach_unverified','assistant'))"))
        c.execute(text("""CREATE TABLE IF NOT EXISTS manual_decisions (
          decision_id SERIAL PRIMARY KEY, club_id INT, manager_key TEXT, manager_id INT, span_start DATE, span_end DATE,
          action TEXT CHECK (action IN ('assistant','head_coach','keep_both','start_on','end_on','merge')), action_date DATE,
          pair_key TEXT, before_json TEXT, note TEXT, decided_at TIMESTAMP DEFAULT now())"""))
        c.execute(text("ALTER TABLE manual_decisions DROP CONSTRAINT IF EXISTS manual_decisions_action_check"))
        c.execute(text("ALTER TABLE manual_decisions ADD CONSTRAINT manual_decisions_action_check CHECK (action IN ('assistant','head_coach','keep_both','start_on','end_on','merge'))"))
