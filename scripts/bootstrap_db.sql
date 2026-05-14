-- One-shot bootstrap to create the role + database expected by .env.
--   DATABASE_URL=postgresql+psycopg://aro:aro@localhost:5432/aro
--
-- Run as the postgres superuser:
--   psql -U postgres -f scripts/bootstrap_db.sql
--
-- After this, run:
--   alembic -c api/alembic.ini upgrade head
-- to apply the initial schema migration (api/alembic/versions/0001_initial.py).

DO $$
BEGIN
   IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aro') THEN
      CREATE ROLE aro LOGIN PASSWORD 'aro';
   END IF;
END
$$;

CREATE DATABASE aro OWNER aro;
\c aro
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()
GRANT ALL PRIVILEGES ON SCHEMA public TO aro;
