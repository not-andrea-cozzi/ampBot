CREATE TABLE apple_music_artists (
    artist_id BIGINT PRIMARY KEY,
    artist_name VARCHAR(255),
    artist_type VARCHAR(50),
    artist_link_url TEXT,
    amg_artist_id BIGINT,
    primary_genre_name VARCHAR(100),
    primary_genre_id INTEGER,
    amp_metadata JSONB
);

CREATE TABLE apple_music_albums (
    collection_id BIGINT PRIMARY KEY,
    wrapper_type VARCHAR(50),
    collection_type VARCHAR(50),
    artist_id BIGINT REFERENCES apple_music_artists(artist_id) ON DELETE SET NULL,
    amg_artist_id BIGINT,
    artist_name VARCHAR(255),
    collection_name VARCHAR(255),
    collection_censored_name VARCHAR(255),
    collection_explicitness VARCHAR(20),
    content_advisory_rating VARCHAR(20),
    track_count INTEGER,
    country VARCHAR(10),
    currency VARCHAR(10),
    release_date TIMESTAMP,
    primary_genre_name VARCHAR(100),
    copyright TEXT,
    record_label VARCHAR(255),
    upc VARCHAR(20),
    amp_metadata JSONB,
    is_compilation BOOLEAN,
    is_single BOOLEAN
);

CREATE INDEX IF NOT EXISTS ix_albums_artist_id
    ON apple_music_albums (artist_id);

CREATE TABLE apple_music_tracks (
    track_id BIGINT PRIMARY KEY,
    artist_id BIGINT REFERENCES apple_music_artists(artist_id) ON DELETE SET NULL,
    collection_id BIGINT REFERENCES apple_music_albums(collection_id) ON DELETE CASCADE,
    artist_name VARCHAR(255),
    collection_name VARCHAR(255),
    collection_censored_name VARCHAR(255),
    track_name VARCHAR(255),
    track_censored_name VARCHAR(255),
    collection_artist_name VARCHAR(255),
    wrapper_type VARCHAR(50),
    kind VARCHAR(50),
    artwork_url TEXT,
    track_explicitness VARCHAR(20),
    collection_explicitness VARCHAR(20),
    content_advisory_rating VARCHAR(20),
    disc_count INTEGER,
    disc_number INTEGER,
    track_count INTEGER,
    track_number INTEGER,
    track_time_millis INTEGER,
    country VARCHAR(10),
    currency VARCHAR(10),
    release_date TIMESTAMP,
    primary_genre_name VARCHAR(100),
    isrc VARCHAR(12),
    composer_name TEXT,
    preview_url TEXT,
    has_lyrics BOOLEAN,
    amp_metadata JSONB
);

CREATE INDEX IF NOT EXISTS ix_tracks_isrc
    ON apple_music_tracks (isrc);

CREATE INDEX IF NOT EXISTS ix_tracks_artist_id
    ON apple_music_tracks (artist_id);

CREATE INDEX IF NOT EXISTS ix_tracks_collection_id
    ON apple_music_tracks (collection_id);

CREATE INDEX IF NOT EXISTS ix_tracks_track_name
    ON apple_music_tracks (track_name);

CREATE TABLE deezer_album_cache (
    deezer_album_id BIGINT PRIMARY KEY,
    upc VARCHAR(20),
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
