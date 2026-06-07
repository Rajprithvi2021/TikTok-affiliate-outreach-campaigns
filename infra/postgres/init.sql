CREATE SCHEMA IF NOT EXISTS affiliate;
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

\i /docker-entrypoint-initdb.d/schema/001_initial_schema.sql
\i /docker-entrypoint-initdb.d/schema/002_partitioning.sql
\i /docker-entrypoint-initdb.d/schema/003_indexes.sql
