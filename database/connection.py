import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
URL = os.getenv("DATABASE_URL", "postgresql+psycopg://fm:fm@localhost:5432/fm")
engine = create_engine(URL, future=True)
Session = sessionmaker(engine)
def init_schema():
    """Phase 2: apply schema.sql directly (Alembic baseline = this file)."""
    sql = open(os.path.join(os.path.dirname(__file__), "schema.sql")).read()
    with engine.begin() as c:
        c.exec_driver_sql(sql)
