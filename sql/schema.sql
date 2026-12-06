-- Wordle difficulty database - Postgre SQL

-- views first: PostgreSQL won't drop a table a view still depends on
DROP VIEW IF EXISTS v_model_input;
DROP VIEW IF EXISTS v_solver_difficulty;
DROP TABLE IF EXISTS solver_runs;
DROP TABLE IF EXISTS solvers;
DROP TABLE IF EXISTS human_results;
DROP TABLE IF EXISTS word_features;
DROP TABLE IF EXISTS puzzles;
DROP TABLE IF EXISTS words;

-- Every word that a user can guess in the game + flag if it was an answer before
CREATE TABLE words (
    word_id         INTEGER PRIMARY KEY,
    word            VARCHAR(5) NOT NULL UNIQUE,
    is_valid_guess  BOOLEAN NOT NULL,
    is_answer       BOOLEAN NOT NULL,
    CHECK (length(word) = 5 AND word = lower(word))
);

-- One row per  puzzle starting to puzzle 0
CREATE TABLE puzzles (
    puzzle_id      INTEGER PRIMARY KEY,
    puzzle_number  INTEGER NOT NULL UNIQUE,
    puzzle_date    DATE NOT NULL UNIQUE,
    word_id        INTEGER NOT NULL REFERENCES words (word_id),
    CHECK (puzzle_number >= 0)
);
CREATE INDEX idx_puzzles_word ON puzzles (word_id);

-- Model inputs: familiarity + spelling structure + neighbor difficulty (words with many differnet word neighbors are harder) features included.
CREATE TABLE word_features (
    word_id          INTEGER PRIMARY KEY REFERENCES words (word_id),
    freq_count       BIGINT,            -- web usage count from the frequency CSV (NULL if not in file)
    zipf_freq        REAL,              -- wordfreq Zipf score (log scale, ~0 to 8; 0 = unseen)
    n_vowels         INTEGER NOT NULL,  -- a, e, i, o, u
    n_unique_letters INTEGER NOT NULL,
    has_repeat       BOOLEAN NOT NULL,  -- any letter appears twice or more
    n_rare_letters   INTEGER NOT NULL,  -- count of j, q, x, z
    letter_pos_score REAL NOT NULL,     -- sum over positions of how common that letter is in that slot
    neighbor_count   INTEGER NOT NULL,  -- other words differing by exactly one letter
    CHECK (n_unique_letters BETWEEN 1 AND 5)
);

-- human difficulty per puzzle and data source 
CREATE TABLE human_results (
    puzzle_id    INTEGER NOT NULL REFERENCES puzzles (puzzle_id),
    source       VARCHAR(30) NOT NULL,
    n_reports    INTEGER CHECK (n_reports > 0),     -- NULL when the count is a known typo
    n_hard_mode  INTEGER CHECK (n_hard_mode >= 0),
    pct_1    REAL CHECK (pct_1    BETWEEN 0 AND 100),
    pct_2    REAL CHECK (pct_2    BETWEEN 0 AND 100),
    pct_3    REAL CHECK (pct_3    BETWEEN 0 AND 100),
    pct_4    REAL CHECK (pct_4    BETWEEN 0 AND 100),
    pct_5    REAL CHECK (pct_5    BETWEEN 0 AND 100),
    pct_6    REAL CHECK (pct_6    BETWEEN 0 AND 100),
    pct_fail REAL CHECK (pct_fail BETWEEN 0 AND 100),
    avg_tries REAL NOT NULL CHECK (avg_tries BETWEEN 1 AND 7),  -- failures counted as 7
    PRIMARY KEY (puzzle_id, source),
    CHECK (pct_1 + pct_2 + pct_3 + pct_4 + pct_5 + pct_6 + pct_fail BETWEEN 97 AND 103)
);

-- simulated players (TO ADD)
CREATE TABLE solvers (
    solver_id    INTEGER PRIMARY KEY,
    name         VARCHAR(40) NOT NULL UNIQUE,
    description  TEXT
);

CREATE TABLE solver_runs (
    solver_id    INTEGER NOT NULL REFERENCES solvers (solver_id),
    word_id      INTEGER NOT NULL REFERENCES words (word_id),
    num_guesses  INTEGER NOT NULL CHECK (num_guesses >= 1),
    solved       BOOLEAN NOT NULL,
    guess_path   TEXT NOT NULL,         --progression of guesses from word to word
    PRIMARY KEY (solver_id, word_id)
);
CREATE INDEX idx_solver_runs_word ON solver_runs (word_id);
