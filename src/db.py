#database layer so the ETL works on PostgreSQL (final) or SQLite (quick testing).


import os
import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SQLITE_PATH = ROOT / "data" / "wordle.db"


class DB:
    def __init__(self):
        self.url = os.environ.get("DATABASE_URL")
        if self.url:
            from sqlalchemy import create_engine  
            self.kind = "postgres"
            self.engine = create_engine(self.url)
            print(f"Database: PostgreSQL ({self.engine.url.render_as_string(hide_password=True)})")
        else:
            self.kind = "sqlite"
            SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
            self.con = sqlite3.connect(SQLITE_PATH)
            self.con.execute("PRAGMA foreign_keys = ON")
            print(f"Database: SQLite file at {SQLITE_PATH} (set DATABASE_URL to use PostgreSQL)")

    def run_script(self, sql_text: str):
        """Run a .sql file (statements separated by semicolons)."""
        no_comments = re.sub(r"--[^\n]*", "", sql_text)  # drop comments (they may contain semicolons)
        statements = [s.strip() for s in no_comments.split(";") if s.strip()]
        if self.kind == "postgres":
            with self.engine.begin() as c:
                for s in statements:
                    c.exec_driver_sql(s)
        else:
            for s in statements:
                self.con.execute(s)
            self.con.commit()

    def insert(self, df: pd.DataFrame, table: str):
        """Append a DataFrame to an existing table (the schema defines the types and constraints)."""
        if self.kind == "postgres":
            df.to_sql(table, self.engine, if_exists="append", index=False,
                      method="multi", chunksize=1000)
        else:
            df.to_sql(table, self.con, if_exists="append", index=False)
            self.con.commit()

    def query(self, sql: str) -> pd.DataFrame:
        if self.kind == "postgres":
            return pd.read_sql_query(sql, self.engine)
        return pd.read_sql_query(sql, self.con)
