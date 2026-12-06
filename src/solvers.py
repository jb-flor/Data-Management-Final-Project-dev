
#simulated wordle players: plays every answer word with each solver and loads solvers + solver_runs
#run after etl.py (its schema.sql resets both tables)
import sys
import time

import numpy as np
import pandas as pd

from db import DB

OPENER = "crane"   # every solver starts with the same word
MAX_TRIES = 6      # solved = found within 6 guesses; solvers keep going past it
SEED = 210
SOLVERS = [
    (1, "random", "Guesses a random word that is still consistent with all feedback so far"),
    (2, "greedy", "Guesses the consistent word whose letters are most common among the remaining candidates"),
    (3, "entropy", "Guesses whichever valid word splits the remaining candidates most evenly (max entropy)"),
]


#feedback
def encode(words: list[str]) -> np.ndarray:
    return np.array([[ord(c) - 97 for c in w] for w in words], dtype=np.int8)


def feedback_row(g: np.ndarray, answers: np.ndarray) -> np.ndarray:
    # pattern of guess g against every answer, as a base-3 code (0 grey, 1 yellow, 2 green per position)
    green = answers == g
    code = np.zeros(len(answers), dtype=np.int16)
    used = {}
    for i in range(5):
        c = g[i]
        if c not in used:
            used[c] = np.zeros(len(answers), dtype=np.int8)
        avail = ((answers == c) & ~green).sum(axis=1)   # copies of c the answer has left after greens
        yellow = ~green[:, i] & (avail > used[c])
        used[c] += yellow
        code += np.where(green[:, i], 2, yellow.astype(np.int16)) * 3 ** i
    return code


def pattern(guess: str, answer: str) -> str:
    code = int(feedback_row(encode([guess])[0], encode([answer]))[0])
    return "".join("BYG"[code // 3 ** i % 3] for i in range(5))


def build_matrix(words: list[str]) -> np.ndarray:
    # feedback for every (guess, answer) pair among all valid words
    enc = encode(words)
    m = np.empty((len(words), len(words)), dtype=np.uint8)
    for i in range(len(words)):
        m[i] = feedback_row(enc[i], enc)
    return m


#solvers
class Game:
    def __init__(self, words: list[str], fb: np.ndarray):
        self.words, self.fb = words, fb
        self.idx = {w: i for i, w in enumerate(words)}
        self.enc = encode(words)
        self.entropy_cache = {}

    def play(self, answer: str, pick) -> list[str]:
        target = self.idx[answer]
        cand = np.arange(len(self.words))
        guess = self.idx[OPENER]
        path = [guess]
        while guess != target:
            cand = cand[self.fb[guess, cand] == self.fb[guess, target]]
            guess = pick(cand)
            path.append(guess)
        return [self.words[g] for g in path]

    def pick_random(self, rng):
        return lambda cand: int(rng.choice(cand))

    def pick_greedy(self, cand: np.ndarray) -> int:
        letters = self.enc[cand]
        counts = np.zeros(26)
        for row in letters:
            counts[np.unique(row)] += 1
        scores = [counts[np.unique(row)].sum() for row in letters]
        return int(cand[int(np.argmax(scores))])

    def pick_entropy(self, cand: np.ndarray) -> int:
        if len(cand) <= 2:
            return int(cand[0])
        key = cand.tobytes()
        if key not in self.entropy_cache:
            sub = self.fb[:, cand].astype(np.int64) + 243 * np.arange(len(self.words))[:, None]
            counts = np.bincount(sub.ravel(), minlength=243 * len(self.words)).reshape(-1, 243)
            p = counts / len(cand)
            with np.errstate(divide="ignore", invalid="ignore"):
                ent = -np.nansum(p * np.log2(p), axis=1)
            ent[cand] += 1e-9   # on ties prefer a word that could be the answer
            self.entropy_cache[key] = int(np.argmax(ent))
        return self.entropy_cache[key]


# main func
def main():
    assert pattern("speed", "abide") == "BBYBY"
    assert pattern("llama", "hello") == "YYBBB"
    assert pattern("hello", "llama") == "BBYYB"

    print("1. Reading words from the database")
    db = DB()
    words = db.query("SELECT word_id, word, is_answer FROM words ORDER BY word_id")
    words["is_answer"] = words["is_answer"].astype(bool)
    answers = words[words["is_answer"]]
    if OPENER not in set(words["word"]):
        sys.exit(f"ERROR: opener '{OPENER}' is not a valid guess")
    print(f"  {len(words):,} valid guesses, {len(answers):,} answer words to play")

    print("\n2. Building the feedback matrix")
    t = time.time()
    word_list = words["word"].tolist()
    game = Game(word_list, build_matrix(word_list))
    print(f"  {len(word_list):,} x {len(word_list):,} patterns in {time.time() - t:.0f}s")

    print("\n3. Playing")
    rows = []
    for sid, name, _ in SOLVERS:
        t = time.time()
        for wid, word in zip(answers["word_id"], answers["word"]):
            if name == "random":
                pick = game.pick_random(np.random.default_rng([SEED, int(wid)]))
            else:
                pick = getattr(game, f"pick_{name}")
            path = game.play(word, pick)
            rows.append({"solver_id": sid, "word_id": int(wid), "num_guesses": len(path),
                         "solved": len(path) <= MAX_TRIES, "guess_path": ",".join(path)})
        runs = pd.DataFrame(rows)
        mine = runs[runs["solver_id"] == sid]
        print(f"  {name:<8} mean {mine.num_guesses.mean():.2f} guesses, "
              f"{mine.solved.mean():.1%} solved in {MAX_TRIES}, max {mine.num_guesses.max()} ({time.time() - t:.0f}s)")

    print("\n4. Load")
    db.run_script("DELETE FROM solver_runs; DELETE FROM solvers;")
    db.insert(pd.DataFrame(SOLVERS, columns=["solver_id", "name", "description"]), "solvers")
    db.insert(pd.DataFrame(rows), "solver_runs")
    n = int(db.query("SELECT COUNT(*) AS n FROM solver_runs")["n"][0])
    print(f"  loaded {len(SOLVERS)} solvers and {n:,} solver_runs")
    print("\nDone.")


if __name__ == "__main__":
    main()
