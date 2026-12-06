# Changes

This file records every change made to this dev copy, compared with the original download at
`C:\Users\jacob\Downloads\Data-Management-Final-Project-main\Data-Management-Final-Project-main`.
The newest entries are at the top.

Each entry has three parts:
- **Change:** what was done.
- **Fixes:** the problem it solves. "Issue N" refers to the numbered entry in the project's flagged-issues log (`issues/flagged-issues-log.md` in the project files).
- **Where it shows up:** the file and line it touches, and which output, table or step you'll see it in.

---

## 2026-12-06: Solvers

### 16. schema.sql drops the views before the tables
- **Change:** Added `DROP VIEW IF EXISTS v_model_input;` and `DROP VIEW IF EXISTS v_solver_difficulty;` at the top of `sql/schema.sql`, before the `DROP TABLE` lines.
- **Fixes:** Issue 10, the part about views. Once the planned views exist, PostgreSQL refuses to drop a table that a view depends on, so `etl.py` would fail on PostgreSQL. SQLite accepts the lines now, even though the views don't exist yet.
- **Where it shows up:** `sql/schema.sql` lines 3–5. Nothing visible changes until `views.sql` is written. After that, `etl.py` keeps working on PostgreSQL.

### 17. New script `src/solvers.py`: three simulated players
- **Change:** a new file, approved before it was created. It reads `words` from the database and plays every answer word (1,964) with three solvers, then reloads `solvers` and `solver_runs`. It follows the Master Doc's solver plan:
  - **Feedback rule:** greens are marked first. A yellow is marked only while the answer still has an unmatched copy of that letter. The three test cases from the Master Doc are checked with `assert` every time the script runs: speed vs abide = BBYBY, llama vs hello = YYBBB, hello vs llama = BBYYB.
  - **Shared rules:** every solver opens with `crane`. A game keeps going past 6 guesses until it's solved, and `solved` = 6 guesses or fewer. Solvers can guess any of the 14,855 valid words and don't know which ones are answers. This matches the "solvers know no vocabulary" limitation.
  - **random:** picks a random word that is still consistent with all the feedback so far. It's seeded per word with `default_rng([210, word_id])`, which gives one reproducible game per word, as issue 10 asks.
  - **greedy:** picks the consistent word whose letters are most common among the remaining candidates.
  - **entropy:** picks any valid word that splits the remaining candidates most evenly. Ties go to a word that could still be the answer, and results are cached for each candidate set.
  - **Speed:** feedback for every pair of guess and answer is computed once with numpy as a 14,855 × 14,855 matrix, which takes about 35 seconds and about 220 MB of RAM. The full run takes about 4 minutes.
  - **Solver IDs:** the script inserts ids 1–3 itself, because `solver_id` isn't auto-generated.
  - **Re-runnable:** the script clears both tables before loading, so it can run again on its own.
- **Fixes:** fills the two tables that were empty, `solvers` and `solver_runs`. H3 (human vs solver difficulty) and the green-tiles chart need them.
- **Where it shows up:**
  - **Code:** `src/solvers.py`.
  - **Run config:** a new "Solvers: play every answer (src/solvers.py)" entry in `.vscode/launch.json`. The Flatten config is now labelled "unused".
  - **Run order:** `etl.py`, then `solvers.py`.
  - **Output:**
    ```
    random   mean 4.78 guesses, 88.6% solved in 6, max 12
    greedy   mean 4.48 guesses, 93.4% solved in 6, max 10
    entropy  mean 4.00 guesses, 100.0% solved in 6, max 6
    ```
  - **Database:**
    - `solvers` has 3 rows.
    - `solver_runs` has 5,892 rows (3 × 1,964), each with its `guess_path`. For example, entropy solves manly as `crane,tanas,midgy,manky,manly`.

---

## 2026-12-06: Real NYT answers through 2026-12-05

### 15. New answer dataset: the NYT answers from mfilej/wrdl
- **Change:**
  - **New data:** added `data/raw/wrdl/solutions-era1.txt` and `data/raw/wrdl/solutions.txt`, unchanged from [github.com/mfilej/wrdl](https://github.com/mfilej/wrdl). They were downloaded on 2026-12-06 at commit `eeeab5d`. Each line is `YYYY-MM-DD WORD`. The repo fetches every day's answer from the NYT's own Wordle API (`nytimes.com/svc/wordle/v2/<date>.json`). It has no license; the files are only answers and dates.
  - **`load_answers()`:** now reads those two files from `data/raw/wrdl/` (`ANSWERS_DIR`). It used to read `data/cleaned/wordle_answers.csv`, which `flatten_answers` built from the TheDude53 archive. The same cleaning still applies: trim, lowercase, keep only 5-letter words, one answer per date, and puzzle number = days since 2021-06-19.
  - **Missing day:** the source skips 2026-12-02, so it's added by hand through `ANSWER_GAPS`. That day was Wordle #1992, DORKY, which [IBTimes](https://www.ibtimes.com.au/wordle-1992-hints-answer-december-2-2026-1879675) and [Tryhard Guides](https://tryhardguides.com/wordle-1992-answer/) both confirm.
  - **Gap warning:** `load_answers()` now warns if any date is still missing.
  - **MCM check:** `use_mcm_words()` is now `check_mcm_words()`. It no longer replaces answers or drops dates after 2022. It only checks the corrected MCM words against the NYT answers and writes `mcm_mismatches.csv`.
- **Fixes:** Issue 6, the proper fix, which replaces the stopgap in entry 14. Entry 14 dropped every puzzle after 2022. The database now has the real answer for every day from 2021-06-19 to 2026-12-05, including answers the NYT has reused since 2026-02-02, such as CIGAR. Issue 2 is also now fixed at the source, so the override from entry 11 isn't needed.
- **Cross-check:** for 2021-06-19 to 2022-12-31, the new answers match the 561 words from the earlier fixes exactly. The MCM file also agrees on all 358 days. This independently confirms entries 10–11, including peach → phase.
- **Where it shows up:**
  - **Code:**
    - `src/etl.py` line 18 (`ANSWERS_DIR`) and line 27 (`ANSWER_GAPS`)
    - lines 50–69 (`load_answers()`)
    - line 127 (`check_mcm_words()`) and line 297 (where it's called)
  - **Step 2 output:** `answers: 1,996 puzzles, 2021-06-19 to 2026-12-05`.
  - **Step 3 output:** `0 word mismatches and 0 puzzle-number mismatches between MCM and the NYT answers`. `mcm_mismatches.csv` now has only a header row.
  - **Database:**
    - `puzzles` has 1,996 rows, numbered 0 to 1995. 32 of them reuse an earlier word.
    - `words.is_answer` is True for 1,964 words, and now means "was a real NYT answer".
    - `human_results` still has 358 rows.
- **Unused, kept on purpose:** you decided to keep these files, which the pipeline no longer reads:
  - `src/flatten_answers`
  - `data/raw/wordle-answers-master/`, the original pre-NYT answer schedule
  - `data/cleaned/wordle_answers.csv`
  - the "Flatten answer archive" run config in `.vscode/launch.json`

  They're kept for reference and for a possible side analysis of which words the NYT removed or swapped. `etl.py` doesn't read any of them, and you don't need to run `flatten_answers` before `etl.py` anymore.

---

## 2026-12-06: Bad report count and the post-2022 schedule

### 13. The 2022-11-30 report count is stored as NULL
- **Change:**
  - **The check:** `build_human_results()` now works out each row's Hard Mode share, which is `n_hard_mode / n_reports`. Where that share is over `HARD_SHARE_MAX` (0.5), it sets `n_reports` to NULL and prints a warning.
  - **Everything else is kept:** the percentages, `avg_tries` and `n_hard_mode` for that row are unchanged.
  - **Type:** `n_reports` now uses pandas' `Int64` type, which can hold a blank, instead of `int`.
  - **Schema:** `NOT NULL` was removed from `n_reports` in `sql/schema.sql`. The `CHECK (n_reports > 0)` stays.
- **Fixes:** Issue 3. On 2022-11-30 (study), the row has 2,569 reports, and 2,405 of them (94%) are Hard Mode. Every other day has a Hard Mode share between 1% and 13%, with a median of 8%. The report count is almost certainly a typo, possibly for 25,569. The percentages look normal, so the row stays as a label. Only the count that can't be trusted is blanked.
- **Where it shows up:**
  - **Code:** `src/etl.py` line 23 (the constant) and lines 197–202 (the check). In `sql/schema.sql`, line 47.
  - **Step 3 output:** `WARNING: n_reports set to NULL where Hard Mode is over 50% of reports (dates: 2022-11-30)`.
  - **Database:** in `human_results`, `n_reports` is NULL for 2022-11-30, which has `avg_tries` 4.03.
  - **Analysis:** any feature that uses the report count or the Hard Mode share should skip NULLs.

### 14. Puzzles now stop at the end of the MCM data (2022-12-31)
- **Change:** `use_mcm_words()` now drops archive puzzles dated after the last MCM date and prints how many it dropped. Puzzles from 2021-06-19 to 2022-01-06 are kept. The archive follows the real answers for those dates, and the MCM file doesn't cover them.
- **Fixes:** Issue 6. After 2022, the archive follows the original schedule from before the NYT edited it, so it doesn't show the words actually played. It also ran to October 2027, past today's date. This had two effects:
  - Those 1,748 rows looked like real answers.
  - Every word in them was flagged `is_answer`.

  The proper fix would be a current answer archive, but that's a new dataset, so it wasn't added without your OK.
- **Where it shows up:**
  - **Code:** `src/etl.py` lines 139–143.
  - **Step 3 output:** `dropped 1748 archive puzzles after 2022-12-31 (old schedule, not the answers played)`.
  - **Database:**
    - `puzzles` has 561 rows covering 2021-06-19 to 2022-12-31. It used to have 2,309.
    - `words.is_answer` is now True for 561 words. It now means "was the answer on a day up to the end of 2022".
    - `words` still has 14,855 rows, because the dropped words are still valid guesses.
  - **Solvers:** anything that loops over `is_answer` (the "score every answer word" step) now runs on 561 real answers.

---

## 2026-12-06: Human results attached to the right words

### 10. Corrected the MCM word typos
- **Change:** Added the constant `MCM_WORD_FIXES` to `src/etl.py`, and `load_mcm()` now applies it to the MCM word column with `.replace()`. The six corrections are:

  | MCM word | Corrected word | Date |
  |---|---|---|
  | tash | trash | Apr 29 |
  | marxh | marsh | Oct 5 |
  | clen | clean | Nov 26 |
  | naïve | naive | Dec 11 |
  | rprobe | probe | Dec 16 |
  | peach | phase | Jun 3 (Wordle #349) |

  The raw Excel file is not edited.
- **Fixes:** Issue 4. Change 11 below makes the MCM word the answer, so these typos would otherwise have become fake answer words. Fixing only the five obvious typos isn't enough: June 3 would have been labelled "peach", so that row is corrected too.
- **Where it shows up:**
  - **Code:** `src/etl.py` lines 23–25 (the constant) and line 94 (where `load_mcm()` applies it).
  - **Database:** the `words` table, and the corrected word for each of those dates in `puzzles`.

### 11. On MCM dates, the MCM word now replaces the archive's answer
- **Change:** Added `use_mcm_words(answers, mcm)` to `src/etl.py` and call it first in step 3 of `main()`.
  - For each date the MCM file covers, it uses the corrected MCM word as the answer.
  - Every replacement goes to `mcm_mismatches.csv`.
  - If a corrected MCM word still isn't 5 lowercase letters, the run stops with a clear error.

  The old mismatch block in `build_human_results()` was removed because it now runs earlier, in `use_mcm_words()`. `build_human_results()` still joins by date, but the dates now carry the right words.
- **Fixes:** Issue 2. From 2022-11-07, the answer archive follows the original pre-NYT schedule. Before this change, 55 of the 358 human results (all of Nov 7 to Dec 31) carried stats for one word but were attached to a different word. For example, 2022-12-31 was stored as "pagan", but the word people played was "manly". This was the "quick fix" from the issues log, and it needs no new dataset.
- **Where it shows up:**
  - **Code:**
    - `src/etl.py` lines 120–137 (the new function)
    - line 291 (where `main()` calls it)
    - the start of `build_human_results()`, around line 162
  - **Step 3 output:** the line `55 archive answers replaced by the MCM word and 0 puzzle-number mismatches`.
  - **`data/cleaned/mcm_mismatches.csv`:** now lists only those 55 replaced dates. Each row shows the MCM word and the archive word it replaced.
  - **Database:** in `puzzles`, `words` and `human_results`, the words for 2022 dates now match what people played. For example, 2022-12-31 is now manly (4.38) and 2022-06-03 is phase. The "answer words not flagged is_answer" validation check passes.
  - **Hardest-puzzles preview:** 2022-12-26 is now "judge". It used to be "funny".

### 12. The mismatch log is rewritten on every run
- **Change:** `mcm_mismatches.csv` is now always written, even when it would be empty.
- **Fixes:** Issue 13. Before, the file was only written when there were mismatches, so an old version could stick around and look current.
- **Where it shows up:** `src/etl.py` line 129.

**Not changed:** the answer archive is still used for every date outside the MCM range (before 2022-01-07, and 2023 onward). Dates after 2022 still follow the old schedule. That is issue 6, and it doesn't affect the 2022 human data.

---

## 2026-12-05: etl.py now runs to the end

### 9. Rows whose percentages don't add up are set aside instead of crashing the load
- **Change:** `build_human_results()` in `src/etl.py` now adds up each MCM row's seven percentages before loading. A row whose total falls outside 97–103 is:
  - left out of `human_results`
  - written to a new file, `data/cleaned/mcm_bad_percentages.csv`, along with its total
  - named in a warning during step 3

  The 97–103 band is a new constant, `PCT_SUM_MIN, PCT_SUM_MAX`, which matches the CHECK in `sql/schema.sql` line 58. The raw Excel file was not edited.
- **Fixes:** Issue 1. The MCM row for 2022-03-27 (nymph, contest 281) has percentages 1, 2, 18, 44, 26, 26, 9, which add up to 126. The schema CHECK rejected it, and that one row stopped the whole `human_results` insert. As a result the table had 0 rows and the validation step never ran.
- **Where it shows up:**
  - **Code:** `src/etl.py` line 22 (the new constant) and lines 166–176 (the filter, the CSV and the warning).
  - **Step 3 output:** a new warning line, `1 MCM rows have percentages that don't add up to 97-103 (dates: 2022-03-27)`.
  - **New file:** `data/cleaned/mcm_bad_percentages.csv`.
  - **Database:** `human_results` in `data/wordle.db` now has 358 rows. It used to have 0.
  - **Validation:** all four checks now print OK. avg_tries runs from 3.13 to 5.99, with a mean of 4.19.
- **Why the row is dropped rather than corrected:**
  - Nothing in the file shows which of the seven numbers is the typo. For example, removing either 26 would make the row add up to exactly 100.
  - COMAP's problem statement tells teams to use only the supplied data file. As far as I could find, no corrected version of this row has been published.
  - Published MCM 2023 papers either dropped this day or rescaled each row to 100%. Rescaling would keep a row with a wrong number in it.
  - Losing 1 of 359 days doesn't change the analysis in any meaningful way.

---

## 2026-12-05: Dev copy and VS Code setup

### 1. Made a separate dev copy of the repo
- **Change:** Copied the inner project folder into `C:\Users\jacob\Downloads\Data-Management-Final-Project-dev`. The original is nested twice (`...-main\...-main`), so the copy is one level shallower. `src/__pycache__` was left out because it's compiled output.
- **Fixes:** There was no safe place to make changes. The original download stays untouched as a reference.
- **Where it shows up:** You open the dev folder in VS Code (File > Open Folder). All the paths below are relative to that folder.

### 2. Created a Python virtual environment (`.venv/`)
- **Change:** Created `.venv` with Python 3.14.2 and installed `requirements.txt` into it.
- **Fixes:** Before this, the project had no environment of its own, so packages would have gone into your system Python and could clash with other coursework.
- **Where it shows up:** The `.venv/` folder, and VS Code's interpreter in the bottom-right status bar, which shows `.venv`. Any terminal you open in VS Code activates it automatically.

### 3. Re-saved `requirements.txt` as UTF-8
- **Change:** Rewrote the file in plain UTF-8 without a BOM. It used to be UTF-16, which PowerShell's `pip freeze >` produces. The versions it pins are unchanged, including `wordfreq==3.1.1`.
- **Fixes:** Issue 5, encoding part. GitHub showed the file as binary, and some tools can't read UTF-16.
- **Where it shows up:** `requirements.txt`. It now displays as normal text on GitHub and in any editor.

### 4. Added `openpyxl` to `requirements.txt`
- **Change:** Added `openpyxl`, which installed version 3.1.5.
- **Fixes:** Issue 5, missing packages. pandas needs openpyxl to read `.xlsx` files, so on a fresh install `etl.py` crashed at step 2.
- **Where it shows up:** `src/etl.py` line 70, `pd.read_excel(path, header=None)` inside `load_mcm()`, which reads `data/raw/Problem_C_Data_Wordle.xlsx`. The step 2 line "MCM rows: 359, 2022-01-07 to 2022-12-31" now prints.

### 5. Added `SQLAlchemy` and `psycopg2-binary` to `requirements.txt`
- **Change:** Added `SQLAlchemy`, which installed version 2.1.10, and `psycopg2-binary`, which installed version 2.9.13.
- **Fixes:** Issue 5, missing packages. `db.py` imports SQLAlchemy whenever `DATABASE_URL` is set, so the PostgreSQL option crashed with `ModuleNotFoundError`.
- **Where it shows up:** `src/db.py` lines 19–21, where `from sqlalchemy import create_engine` and `create_engine(self.url)` run. This only matters if you set `DATABASE_URL`. The default SQLite run doesn't use either package.

### 6. Added VS Code settings (`.vscode/settings.json`)
- **Change:**
  - Pointed VS Code at `.venv/Scripts/python.exe`.
  - Added `src/` to the analysis path.
  - Hid `__pycache__` folders.
  - Told VS Code that `src/flatten_answers` is Python.
- **Fixes:**
  - VS Code used to pick whichever Python it found first.
  - Pylance showed `from db import DB, ROOT` in `src/etl.py` as unresolved.
  - `flatten_answers` has no `.py` extension, so it opened as plain text with no highlighting.
- **Where it shows up:**
  - The interpreter shown in the status bar.
  - No squiggle under the import on `src/etl.py` line 12.
  - Syntax colouring when you open `src/flatten_answers`.

### 7. Added run configs (`.vscode/launch.json`)
- **Change:** Added three entries to the Run and Debug dropdown. All of them run from the project root:
  - "Flatten answer archive (src/flatten_answers)"
  - "ETL: build database (src/etl.py)"
  - "Python: current file"
  
  The ETL config and the current-file config also put `src/` on `PYTHONPATH`.
- **Fixes:**
  - Issue 12. `flatten_answers` uses relative paths (`data/raw`), so it only works from the repo root, and the config makes sure it always runs from there.
  - Issue 11, partly. The error message on `src/etl.py` line 46 tells you to run `src/flatten_answers.py`, which doesn't exist. The config runs the real file. The message itself hasn't been edited.
- **Where it shows up:** The Run and Debug panel (Ctrl+Shift+D). Pick a config and press F5. Run them in this order:
  1. "Flatten answer archive" rebuilds `data/cleaned/wordle_answers.csv` (2,309 answers).
  2. "ETL" rebuilds `data/cleaned/*.csv` and `data/wordle.db`.

### 8. Added extension recommendations (`.vscode/extensions.json`)
- **Change:** VS Code now recommends three extensions: Python, Python Debugger and SQLite Viewer.
- **Fixes:** The run configs need the Python Debugger extension, and before this nothing in the project said so. SQLite Viewer lets you look at the tables without a database tool.
- **Where it shows up:** VS Code offers to install them the first time you open the folder. With SQLite Viewer installed, clicking `data/wordle.db` opens its tables.

### Not code changes: regenerated outputs
- Running the two scripts rewrote `data/cleaned/*.csv` and `data/wordle.db`. These are pipeline outputs, not hand edits.
- `src/`, `sql/` and `data/raw/` are still identical to the original.

### Still open (not fixed)
- **Issue 1:** Fixed in entry 9 above.
- **Issues 2 and 4:** Fixed in entries 10–11 above.
