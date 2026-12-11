# Tesla Robotaxi: North Dallas Expansion

## Goal
Answer: **Where should Tesla expand its Dallas Robotaxi service area next?**

- Split the DFW metro into H3 hex cells.
- Score each cell on predicted ride demand vs. autonomous-driving difficulty, using public proxies only (we have no Tesla or ride-hail data for Dallas).
- Run an optimizer that picks the best contiguous expansion from the current service boundary, in small, medium and large scenarios.
- Backtest it against Tesla's real past boundary changes (Dallas, and Austin if old maps exist).
- Hypothesis to **test, not assume**: the north corridor (DNT / US-75: Addison → Plano → Frisco → McKinney) scores best. If the data says otherwise, report that honestly.
- Stretch goal, only after Dallas is done: run the same pipeline on Miami.

Purpose: a portfolio project for a Tesla internship application. The student must be able to explain every part in an interview.

## Who I'm working with
- UT Austin data science student. Beginner in Python and SQL: understands how they work. Has done ML in Colab (logistic regression). New to mapping/geospatial and to Git.
- Wants it done reasonably fast this summer, but **teach as we go**: short, concrete explanations. After each piece, ask one question to check understanding.
- When there's a choice, recommend one option and say why.
- **The student writes the README and the final report.** Give outlines and review drafts; don't write them.

## Scope and timeline (agreed 2026-12-11)
- Claude Pro plan, so subagents run on Sonnet 5.5 to save usage. Student has 1–2 hrs/week; target: done before 2027-01-01.
- Lean scope: Week 1 = boundary research + H3 grid + Census population/jobs. Week 2 = demand index, difficulty score (crashes + OSM), optimizer. Week 3 = backtest, one shareable interactive map, README (student writes it).
- Deferred to January or later: ML transfer model (Chicago/RideAustin), Miami, the full dashboard with many layers and sliders, the Austin backtest.

## Git rule (strict)
- **Never run `git add`, `git commit` or `git push`, and never let a subagent run them.** `.claude/settings.json` denies them.
- Read-only git (`git status`, `git diff`, `git log`) is fine.
- At each small milestone, stop. Say what was finished in 1 or 2 sentences, then give the exact commands: `git add <specific files>` (not `git add .`), `git commit -m "<what changed and why>"`, `git push`.
- Everything goes on `main`. Aim for many small commits (30+). Wait for the student to confirm the push before moving on.
- On a Git error, explain what it means before giving the fix.

## Team (`.claude/agents/`)
- `researcher`: web research and data sourcing. Writes only to `research/`. No code.
- `coder`: heavy coding. The conductor (main session) plans, hands it one scoped task at a time, reviews the result and explains it.
- `resume-helper`: only when the student asks.

## Folder layout (provisional; confirm with the student before Step 4)
```
research/            findings.md, boundaries/*.geojson (service-area traces)
data/raw/            downloaded source files (gitignored; re-created by scripts)
data/interim/        intermediate files (gitignored)
data/processed/      small, final per-hex tables (committed if small)
src/download/        one download script per source
src/clean/           one cleaning script per source, all output on the same H3 grid
src/                 demand.py, difficulty.py, optimizer.py, backtest.py, sensitivity.py
notebooks/           exploration and explanations, numbered 01_, 02_, ...
tests/               tests for scoring and optimizer logic
app/                 dashboard (Streamlit + pydeck, or static site)
figures/             exported PNGs for the README/report
```

## Working principles
- Large raw data stays out of git; a script downloads it. API keys live in `.env`, never in code.
- Be upfront about limits: it's a model built on public proxies. Say how demand is validated (e.g. transfer from Chicago/RideAustin trip data).
- Python with `requirements.txt`; clear function names; comments explain *why*.
