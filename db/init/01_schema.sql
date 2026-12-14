-- Schema bazei de date „ai”: CV-urile analizate și fragmentele lor, cu vectori pentru căutarea semantică.
-- Rulează o singură dată, la prima pornire a containerului.

CREATE EXTENSION IF NOT EXISTS vector;

-- Un rând pentru fiecare CV indexat.
CREATE TABLE IF NOT EXISTS cvs (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source     TEXT NOT NULL UNIQUE,          -- calea fișierului
    name       TEXT NOT NULL DEFAULT '',      -- numele extras din CV
    text_hash  TEXT NOT NULL,                 -- sha256 al textului: un CV neschimbat nu este indexat din nou
    data       JSONB NOT NULL,                -- datele extrase cu expresii regulate (CVData)
    indexed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Fragmentele unui CV (rezumat, fiecare loc de muncă, fiecare studiu, competențe...), fiecare cu vectorul lui.
-- 1024 este dimensiunea vectorilor dați de modelul bge-m3.
CREATE TABLE IF NOT EXISTS cv_chunks (
    id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cv_id     BIGINT NOT NULL REFERENCES cvs(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL,
    content   TEXT NOT NULL,
    embedding vector(1024) NOT NULL
);

CREATE INDEX IF NOT EXISTS cv_chunks_cv_id ON cv_chunks (cv_id);

-- Index HNSW pentru cei mai apropiați vecini, cu distanța cosinus (operatorul <=>).
CREATE INDEX IF NOT EXISTS cv_chunks_embedding ON cv_chunks USING hnsw (embedding vector_cosine_ops);
