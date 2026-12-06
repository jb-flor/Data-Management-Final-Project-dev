
#etl pipeline takes raw files, transforms to cleaned dataframes, and then relational dbs
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from db import DB, ROOT

RAW = ROOT / "data" / "raw"
CLEANED = ROOT / "data" / "cleaned"
SCHEMA = ROOT / "sql" / "schema.sql"
ANSWERS_DIR = RAW / "wrdl"   # NYT answers by date (github.com/mfilej/wrdl)

PUZZLE_ZERO = date(2021, 6, 19)   # the first wordle puzzle
MCM_SOURCE = "mcm2023"
PCT_SUM_MIN, PCT_SUM_MAX = 97, 103   # must match the human_results CHECK in sql/schema.sql
HARD_SHARE_MAX = 0.5
# typos in the MCM word column; peach -> phase is Wordle #349 (2022-06-03)
MCM_WORD_FIXES = {"tash": "trash", "marxh": "marsh", "clen": "clean", "rprobe": "probe",
                  "naïve": "naive", "peach": "phase"}
ANSWER_GAPS = {"2026-12-02": "dorky"}   # missing from wrdl; Wordle #1992
RARE = set("jqxz")
VOWELS = set("aeiou")


#helpers
def find_file(patterns, label, required=True):
    #look for a file directly inside raw data folder matching the pattern
    for pat in patterns:
        hits = sorted(p for p in RAW.glob(pat) if p.is_file())
        if hits:
            print(f"  {label}: {hits[0].name}")
            return hits[0]
    if required:
        sys.exit(f"\nERROR: could not find the {label} in {RAW}\n"
                 f"  looked for: {patterns}\n"
                 f"  files there now: {[p.name for p in RAW.iterdir()]}\n"
                 f"  -> put the file in data/raw/ or rename it so it matches one of those patterns.")
    print(f"  {label}: not found (skipping)")
    return None


#extract and clean
def load_answers() -> pd.DataFrame:
    files = sorted(ANSWERS_DIR.glob("solutions*.txt"))
    if not files:
        sys.exit(f"ERROR: no solutions*.txt files in {ANSWERS_DIR}")
    df = pd.concat([pd.read_csv(f, sep=r"\s+", header=None, names=["puzzle_date", "answer"], dtype=str)
                    for f in files] + [pd.DataFrame(ANSWER_GAPS.items(), columns=["puzzle_date", "answer"])])
    df["answer"] = df["answer"].str.strip().str.lower()
    df["puzzle_date"] = pd.to_datetime(df["puzzle_date"]).dt.date
    bad = ~df["answer"].str.fullmatch(r"[a-z]{5}")
    if bad.any():
        print(f"  WARNING: dropping {bad.sum()} answer rows that are not 5 lowercase letters:")
        print(df[bad].to_string(index=False))
        df = df[~bad]
    df = df.drop_duplicates("puzzle_date").sort_values("puzzle_date").reset_index(drop=True)
    df["puzzle_number"] = df["puzzle_date"].map(lambda d: (d - PUZZLE_ZERO).days)
    df = df[df["puzzle_number"] >= 0]
    gaps = (df["puzzle_number"].max() + 1) - len(df)
    if gaps:
        print(f"  WARNING: {gaps} dates between {df.puzzle_date.min()} and {df.puzzle_date.max()} have no answer")
    return df[["puzzle_date", "puzzle_number", "answer"]]


def load_word_list(path: Path) -> list[str]:
    # works regardless of file struct (reproducibility)
    text = path.read_text(encoding="utf-8", errors="ignore").lower()
    words = re.findall(r"(?<![a-z])[a-z]{5}(?![a-z])", text)
    return sorted(set(words))


def load_mcm(path: Path) -> pd.DataFrame:
    # find header row
    raw = pd.read_excel(path, header=None)
    hdr = None
    for i in range(min(15, len(raw))):
        if raw.iloc[i].astype(str).str.contains("contest", case=False).any():
            hdr = i
            break
    if hdr is None:
        sys.exit("ERROR: could not find the header row (a cell containing 'Contest number') in the MCM file.")
    df = raw.iloc[hdr + 1:].copy()
    df.columns = [str(c).strip().lower() for c in raw.iloc[hdr]]

    def pick(pattern):
        cols = [c for c in df.columns if re.search(pattern, c)]
        if not cols:
            sys.exit(f"ERROR: MCM file has no column matching /{pattern}/. Columns: {list(df.columns)}")
        return cols[0]

    out = pd.DataFrame({
        "puzzle_date": pd.to_datetime(df[pick(r"^date")], errors="coerce").dt.date,
        "mcm_puzzle_number": pd.to_numeric(df[pick(r"contest")], errors="coerce"),
        "mcm_word": df[pick(r"^word")].astype(str).str.strip().str.lower().replace(MCM_WORD_FIXES),
        "n_reports": pd.to_numeric(df[pick(r"reported")], errors="coerce"),
        "n_hard_mode": pd.to_numeric(df[pick(r"hard")], errors="coerce"),
        "pct_1": pd.to_numeric(df[pick(r"^1 try")], errors="coerce"),
        "pct_2": pd.to_numeric(df[pick(r"^2 tries")], errors="coerce"),
        "pct_3": pd.to_numeric(df[pick(r"^3 tries")], errors="coerce"),
        "pct_4": pd.to_numeric(df[pick(r"^4 tries")], errors="coerce"),
        "pct_5": pd.to_numeric(df[pick(r"^5 tries")], errors="coerce"),
        "pct_6": pd.to_numeric(df[pick(r"^6 tries")], errors="coerce"),
        "pct_fail": pd.to_numeric(df[pick(r"or more|^7|\bx\b")], errors="coerce"),
    })
    out = out.dropna(subset=["puzzle_date", "n_reports", "pct_1", "pct_6", "pct_fail"])
    return out.reset_index(drop=True)


def load_freq_csv(path: Path | None) -> dict:
    if path is None:
        return {}
    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    df["word"] = df["word"].astype(str).str.strip().str.lower()
    df = df[df["word"].str.fullmatch(r"[a-z]{5}")].drop_duplicates("word")
    return dict(zip(df["word"], df["count"].astype("int64")))


# tranform data
def check_mcm_words(answers: pd.DataFrame, mcm: pd.DataFrame):
    # cross-check the (corrected) MCM words against the NYT answers, which stay the source of truth
    m = answers.merge(mcm[["puzzle_date", "mcm_puzzle_number", "mcm_word"]].drop_duplicates("puzzle_date"),
                      on="puzzle_date", how="left")
    word_diff = m[m["mcm_word"].notna() & (m["mcm_word"] != m["answer"])]
    num_diff = m[m["mcm_puzzle_number"].notna() & (m["mcm_puzzle_number"] != m["puzzle_number"])]
    issues = pd.concat([word_diff.assign(issue="word_mismatch"),
                        num_diff.assign(issue="puzzle_number_mismatch")])
    CLEANED.mkdir(parents=True, exist_ok=True)
    issues.to_csv(CLEANED / "mcm_mismatches.csv", index=False)   # always rewritten so it never goes stale
    print(f"  {'WARNING: ' if len(issues) else ''}{len(word_diff)} word mismatches and {len(num_diff)} "
          f"puzzle-number mismatches between MCM and the NYT answers -> data/cleaned/mcm_mismatches.csv")


def build_words(guesses: list[str], answers: pd.DataFrame) -> pd.DataFrame:
    answer_set = set(answers["answer"])
    all_words = sorted(set(guesses) | answer_set)
    missing = answer_set - set(guesses)
    if missing:
        print(f"  note: {len(missing)} answers were not in the guess list; added them as valid guesses")
    words = pd.DataFrame({"word": all_words})
    words.insert(0, "word_id", np.arange(1, len(words) + 1))
    words["is_valid_guess"] = True            # anything that can be an answer is also guessable
    words["is_answer"] = words["word"].isin(answer_set)
    return words


def build_puzzles(answers: pd.DataFrame, words: pd.DataFrame) -> pd.DataFrame:
    id_of = dict(zip(words["word"], words["word_id"]))
    p = answers.copy()
    p["word_id"] = p["answer"].map(id_of)
    p.insert(0, "puzzle_id", np.arange(1, len(p) + 1))
    p["puzzle_date"] = p["puzzle_date"].astype(str)
    return p[["puzzle_id", "puzzle_number", "puzzle_date", "word_id"]]


def build_human_results(mcm: pd.DataFrame, answers: pd.DataFrame, puzzles: pd.DataFrame) -> pd.DataFrame:
    #Attach MCM rows to puzzles by DATE (NYT answers are the ground truth)
    m = mcm.merge(answers, on="puzzle_date", how="left")
    no_match = m["answer"].isna()
    if no_match.any():
        print(f"  WARNING: {no_match.sum()} MCM dates have no puzzle in the answers archive (dropped)")
    m = m[~no_match]

    pid = dict(zip(puzzles["puzzle_date"], puzzles["puzzle_id"]))
    m = m.assign(puzzle_date=m["puzzle_date"].astype(str))
    m["puzzle_id"] = m["puzzle_date"].map(pid)
    m["source"] = MCM_SOURCE

    pct = ["pct_1", "pct_2", "pct_3", "pct_4", "pct_5", "pct_6", "pct_fail"]
    weights = np.array([1, 2, 3, 4, 5, 6, 7])
    totals = m[pct].sum(axis=1)                       # rounding makes this ~100, not exactly 100

    # Set aside rows whose percentages can't be right (same 97-103 band as the schema CHECK).
    # Known case: 2022-03-27 (nymph) adds up to 126 in the MCM file. These rows are logged, not loaded.
    bad_sum = ~totals.between(PCT_SUM_MIN, PCT_SUM_MAX)
    if bad_sum.any():
        CLEANED.mkdir(parents=True, exist_ok=True)
        m[bad_sum].assign(pct_total=totals[bad_sum]).to_csv(CLEANED / "mcm_bad_percentages.csv", index=False)
        print(f"  WARNING: {bad_sum.sum()} MCM rows have percentages that don't add up to "
              f"{PCT_SUM_MIN}-{PCT_SUM_MAX} (dates: {', '.join(m.loc[bad_sum, 'puzzle_date'])}) "
              f"-> data/cleaned/mcm_bad_percentages.csv (left out of human_results)")
        m, totals = m[~bad_sum], totals[~bad_sum]
    m["avg_tries"] = (m[pct].to_numpy() @ weights) / totals   # normalise, failures count as 7

    # a Hard Mode share far above the ~8% norm means the report count is a typo (2022-11-30: 2,405 of 2,569)
    odd_count = m["n_hard_mode"] / m["n_reports"] > HARD_SHARE_MAX
    if odd_count.any():
        print(f"  WARNING: n_reports set to NULL where Hard Mode is over {HARD_SHARE_MAX:.0%} of reports "
              f"(dates: {', '.join(m.loc[odd_count, 'puzzle_date'])})")
    m["n_reports"] = m["n_reports"].astype("Int64").mask(odd_count)
    m["n_hard_mode"] = m["n_hard_mode"].astype("Int64")
    cols = ["puzzle_id", "source", "n_reports", "n_hard_mode"] + pct + ["avg_tries"]
    return m[cols].drop_duplicates(["puzzle_id", "source"]).reset_index(drop=True)


def build_features(words: pd.DataFrame, freq_counts: dict) -> pd.DataFrame:
    w = words["word"].tolist()

    # positional letter frequency across the whole guess space
    pos_counts = [Counter(word[i] for word in w) for i in range(5)]
    n = len(w)

    # neighbor buckets
    buckets = defaultdict(int)
    for word in w:
        for i in range(5):
            buckets[word[:i] + "_" + word[i + 1:]] += 1

    try:
        from wordfreq import zipf_frequency
    except ImportError:
        zipf_frequency = None
        print("  note: wordfreq not installed, zipf_freq will be NULL (pip install wordfreq)")

    rows = []
    for wid, word in zip(words["word_id"], w):
        letters = Counter(word)
        neighbors = sum(buckets[word[:i] + "_" + word[i + 1:]] - 1 for i in range(5))
        rows.append({
            "word_id": wid,
            "freq_count": freq_counts.get(word),
            "zipf_freq": round(zipf_frequency(word, "en"), 3) if zipf_frequency else None,
            "n_vowels": sum(ch in VOWELS for ch in word),
            "n_unique_letters": len(letters),
            "has_repeat": len(letters) < 5,
            "n_rare_letters": sum(ch in RARE for ch in word),
            "letter_pos_score": round(sum(pos_counts[i][word[i]] / n for i in range(5)), 4),
            "neighbor_count": neighbors,
        })
    feats = pd.DataFrame(rows)
    feats["freq_count"] = feats["freq_count"].astype("Int64")
    return feats


# validate data
def validate(db: DB):
    print("\nValidation")
    counts = {t: int(db.query(f"SELECT COUNT(*) AS n FROM {t}")["n"][0])
              for t in ["words", "puzzles", "word_features", "human_results", "solvers", "solver_runs"]}
    for t, c in counts.items():
        print(f"  {t:<14} {c:>7,} rows")

    checks = {
        "puzzles whose word is missing from words":
            "SELECT COUNT(*) AS n FROM puzzles p LEFT JOIN words w ON p.word_id = w.word_id WHERE w.word_id IS NULL",
        "answer words not flagged is_answer":
            "SELECT COUNT(*) AS n FROM puzzles p JOIN words w ON p.word_id = w.word_id WHERE NOT w.is_answer",
        "words without features":
            "SELECT COUNT(*) AS n FROM words w LEFT JOIN word_features f ON w.word_id = f.word_id WHERE f.word_id IS NULL",
        "human_results with no puzzle":
            "SELECT COUNT(*) AS n FROM human_results h LEFT JOIN puzzles p ON h.puzzle_id = p.puzzle_id WHERE p.puzzle_id IS NULL",
    }
    failed = False
    for label, sql in checks.items():
        n = int(db.query(sql)["n"][0])
        print(f"  {'OK  ' if n == 0 else 'FAIL'} {label}: {n}")
        failed |= n != 0

    s = db.query("SELECT MIN(avg_tries) AS lo, MAX(avg_tries) AS hi, AVG(avg_tries) AS mean FROM human_results")
    if counts["human_results"]:
        print(f"  avg_tries range {s['lo'][0]:.2f} to {s['hi'][0]:.2f} (mean {s['mean'][0]:.2f})")
    print("\nPreview: hardest puzzles for humans")
    print(db.query("""SELECT p.puzzle_date, w.word, h.avg_tries, f.neighbor_count, f.zipf_freq
                      FROM human_results h
                      JOIN puzzles p ON h.puzzle_id = p.puzzle_id
                      JOIN words w ON p.word_id = w.word_id
                      JOIN word_features f ON w.word_id = f.word_id
                      ORDER BY h.avg_tries DESC LIMIT 5""").to_string(index=False))
    if failed:
        sys.exit("\nSome validation checks FAILED, see above.")


# main func
def main():
    print("1. Finding input files")
    wordlist_path = find_file(["*valid*", "*guess*", "*allowed*", "*word*list*", "words*.txt", "*words*"], "valid guess list")
    mcm_path = find_file(["*.xlsx", "*.xls"], "MCM Excel file")
    freq_path = find_file(["*freq*.csv"], "word frequency CSV", required=False)

    print("\n2. Extract + clean")
    answers = load_answers()
    print(f"  answers: {len(answers):,} puzzles, {answers.puzzle_date.min()} to {answers.puzzle_date.max()}")
    guesses = load_word_list(wordlist_path)
    print(f"  valid guesses: {len(guesses):,} unique 5-letter words")
    mcm = load_mcm(mcm_path)
    print(f"  MCM rows: {len(mcm):,}, {mcm.puzzle_date.min()} to {mcm.puzzle_date.max()}")
    freq = load_freq_csv(freq_path)

    print("\n3. Transform")
    check_mcm_words(answers, mcm)
    words = build_words(guesses, answers)
    puzzles = build_puzzles(answers, words)
    human = build_human_results(mcm, answers, puzzles)
    feats = build_features(words, freq)
    CLEANED.mkdir(parents=True, exist_ok=True)
    for name, df in [("words", words), ("puzzles", puzzles), ("human_results", human), ("word_features", feats)]:
        df.to_csv(CLEANED / f"{name}.csv", index=False)   # inspectable copies of what gets loaded
    print(f"  wrote cleaned CSV copies to {CLEANED}")

    print("\n4. Load")
    db = DB()
    db.run_script(SCHEMA.read_text())
    db.insert(words, "words")
    db.insert(puzzles, "puzzles")
    db.insert(feats, "word_features")
    db.insert(human, "human_results")
    print("  loaded words, puzzles, word_features, human_results")

    validate(db)
    print("\nDone.")


if __name__ == "__main__":
    main()
