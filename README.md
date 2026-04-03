# Job Discovery Tool

A Python CLI that queries the JSearch API (via RapidAPI) to find IT/sysadmin
job postings across Texas, scores each result against a resume profile, and
prints a ranked list to the terminal.

## Features

- Searches 25+ targeted queries across DFW, Austin, Houston, and remote/hybrid Texas
- Scores each job on title match, skill match, salary fit, and posting freshness
- Applies a seniority penalty to over-qualified roles
- Deduplicates across job boards (by job ID and by employer+title pair)
- Stops fetching pages when result quality drops below a configurable threshold
- Zero dependencies — Python 3 stdlib only

## Requirements

- Python 3.8+
- A [RapidAPI](https://rapidapi.com) account with the [JSearch API](https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch) enabled

## Setup

1. Clone the repo
2. Create a `.env` file in the project root:
   ```
   JSEARCH_API_KEY=your_rapidapi_key_here
   ```
3. Run:
   ```
   python3 job_discovery.py
   ```

## Sample output

```
  ══════════════════════════════════════════════════════════════════════
  Claude Code Job Discovery Tool
  Profile  : Systems Admin / IT Support  ·  DFW / Austin / Houston TX
  Salary   : $75,000 – $100,000+
  Freshness: Last 7 days  ·  Quality threshold: 45/100
  ══════════════════════════════════════════════════════════════════════

  ┌─ #1  [HIGH MATCH  ]  Score: 84.5/100  ★★★★☆
  │
  │  Title    : IT Support Specialist II
  │  Company  : Acme Corp
  │  Location : Irving, TX
  │  Salary   : $70,000 – $90,000 / yr
  │  Posted   : Today
  ...
```

## Tunable settings

All configuration is at the top of `job_discovery.py`:

| Constant | Default | Purpose |
|---|---|---|
| `SALARY_MIN` / `SALARY_MAX` | 75,000 / 100,000 | Target salary range |
| `MIN_DISPLAY_SCORE` | 45 | Minimum score to show a result |
| `QUALITY_THRESHOLD` | 45 | When to stop fetching more pages |
| `MAX_PAGES` | 4 | Max API pages per query |
| `MAX_DAYS_OLD` | 7 | Freshness cutoff in days |
| `RESUME_SKILLS` | [...] | Skills matched against job descriptions |
| `TARGET_TITLES` | [...] | Title keywords used in scoring |
| `SEARCH_QUERIES` | [...] | Queries sent to JSearch |
