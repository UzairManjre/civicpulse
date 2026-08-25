# PostGIS gives us geospatial (ST_DWithin, ST_Contains, ST_Intersects).
# pgvector gives us cosine similarity over nomic-embed-text embeddings for
# near-duplicate detection. We need both in one database, so we extend the
# official PostGIS image rather than run two.
FROM postgis/postgis:17-3.5

RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-17-pgvector \
 && rm -rf /var/lib/apt/lists/*
