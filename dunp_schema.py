import os
import subprocess

pguser = os.getenv("PGUSER")
pgpassword = os.getenv("PGPASSWORD")
pghost = os.getenv("PGHOST")
pgport = os.getenv("PGPORT")
pgdatabase = os.getenv("PGDATABASE")

if not all([pguser, pgpassword, pghost, pgport, pgdatabase]):
    raise Exception("Missing required PG environment variables")

connection_url = f"postgresql://{pguser}:{pgpassword}@{pghost}:{pgport}/{pgdatabase}"

print("Exporting table schemas via psql...")

schema_dump = """
\\set ECHO all
\\o dev_schema.sql
SELECT table_name, column_name, data_type 
FROM information_schema.columns 
WHERE table_schema = 'public'
ORDER BY table_name, ordinal_position;
\\o
"""

with open("schema_query.sql", "w") as f:
    f.write(schema_dump)

subprocess.run(["psql", connection_url, "-f", "schema_query.sql"])
