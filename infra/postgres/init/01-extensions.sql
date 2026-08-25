-- Runs once, on first cluster initialisation.
-- postgis/postgis's own entrypoint already creates postgis; we add the rest.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- fuzzy text search on street/node names
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
