# CLAUDE.md — Job Discovery Tool

## What This Project Does
A Python CLI tool that queries the JSearch API (via RapidAPI) to find IT/sysadmin
job postings across Texas, scores each result against the owner's resume profile,
and prints a ranked list to the terminal. It runs on demand — no scheduler, no
background process. The owner runs it daily to surface fresh, relevant job leads.

---

## Tech Stack and Why We Chose It

| Technology | Reason |
|---|---|
| Python 3 (stdlib only) | No pip installs required — runs anywhere Python 3 is present |
| `urllib` | Built-in HTTP — avoids `requests` dependency |
| `.env` file (manual parse) | Standard credential storage without needing `python-dotenv` |
| JSearch API via RapidAPI | Aggregates jobs from multiple boards (Indeed, LinkedIn, etc.) into one API call |
| Terminal output only | Simplest possible output — no file I/O, no UI framework needed at this stage |

No third-party packages are used. This was a deliberate constraint to keep
setup to a single file and a single API key.

---

## File Structure

```
job-search/
├── job_discovery.py   # Entire tool — API client, scoring, display, config
├── .env               # API key — never commit this file
├── CLAUDE.md          # This file — project context for Claude Code sessions
└── README.md          # GitHub-facing documentation (not yet created)
```

---

## Environment Variables

| Variable | File | Purpose |
|---|---|---|
| `JSEARCH_API_KEY` | `.env` | RapidAPI key for JSearch endpoint |

The `.env` file is parsed manually in `load_env()` — no external library needed.
Format: `JSEARCH_API_KEY=your_key_here`

---

## Key Decisions Made During This Build Session

**Scoring formula**
Jobs are scored on a 0–100 scale using three equal-weight components averaged
into a base score, then modified by two multipliers:
- Title match (0–100): matched against `TARGET_TITLES` list; longer phrases score higher
- Skill match (0–100): counts resume skills found in job description; short descriptions (<200 chars) penalized ×0.70
- Salary match (0–100): compared against $75k–$100k target; "Salary Unknown" gets neutral 50
- Freshness multiplier (×0.85–×1.15): newer posts score higher; today = ×1.15, 7 days ago = ×0.85
- Seniority penalty (×0.65): applied when title contains "senior", "architect", "principal", etc. — unless "junior" also appears

**Dynamic result scaling**
The fetcher checks the average score of each page of API results. If the average
drops below `QUALITY_THRESHOLD` (default 45), it stops fetching more pages for
that query. Quality over volume.

**Minimum display score**
`MIN_DISPLAY_SCORE = 45` filters out low-relevance results before display.
The header shows how many were filtered out so the user knows what was cut.

**Query strategy — curated list, not matrix**
Early versions used a role × location matrix (6 roles × 8 locations = 48 queries).
Many returned 0 results. We replaced this with a curated `SEARCH_QUERIES` list of
~25 targeted queries covering: broad Texas, DFW metro, key DFW suburbs, Austin,
Houston, remote/hybrid variants, and entry-level/cert-focused queries.

**SSL fix**
macOS Python 3 ships without the system CA bundle, causing SSL cert failures.
Fixed by creating an unverified SSL context (`ssl.CERT_NONE`) for all API calls.
This is acceptable because the tool calls a single known endpoint.

**Deduplication — two passes**
First pass: by `job_id`. Second pass: by `(employer_name, job_title)` pair.
This catches the same posting appearing on multiple job boards under different IDs.

**Port conflict (usage-dashboard)**
macOS AirPlay Receiver occupies port 5000. The usage dashboard uses port 5050.

---

## Owner Profile (baked into job_discovery.py)

- **Name:** Bobbs Esmeralda, Plano TX
- **Target roles:** Systems Administrator, IT Support Specialist, Help Desk Technician,
  Network Administrator, SOC Analyst, Junior variants of all of the above
- **Key skills:** Linux, Azure, Active Directory, Python, PowerShell, Bash,
  CompTIA Security+, CompTIA Network+, DNS/DHCP/VLANs, ticketing systems
- **Salary target:** $75,000–$100,000+
- **Locations:** DFW metro, Irving, Richardson, Coppell, Greenville, Austin,
  Houston, remote/hybrid Texas

---

## Tunable Constants (top of job_discovery.py)

| Constant | Default | What to change it for |
|---|---|---|
| `SALARY_MIN` / `SALARY_MAX` | 75,000 / 100,000 | Adjust salary target |
| `MIN_DISPLAY_SCORE` | 45 | Raise to tighten results, lower to see more |
| `QUALITY_THRESHOLD` | 45 | Controls when the fetcher stops paging |
| `MAX_PAGES` | 4 | Max API pages per query |
| `MAX_DAYS_OLD` | 7 | Freshness cutoff |
| `EXCLUSIONS` | [] | Add strings to hard-exclude jobs (e.g. "staffing") |
| `SENIORITY_PENALTY_TERMS` | [...] | Title words that trigger the 35% penalty |
| `RESUME_SKILLS` | [...] | Skills matched against job descriptions |
| `TARGET_TITLES` | [...] | Title keywords used in title scoring |
| `SEARCH_QUERIES` | [...] | The actual queries sent to JSearch |

---

## Planned Next Steps (in order)

1. **Tracker** — Save results to CSV or JSON so the owner can mark jobs as
   seen / applied / rejected. On each run, show only new jobs not previously seen.
2. **README.md** — Write GitHub-facing documentation with setup instructions
   and sample output. Push both projects to separate GitHub repos.
3. **Cover letter generator** — Use the Claude API to generate a tailored
   cover letter per job using the job description + resume as input.
4. **Auto-apply** — Form automation starting with Indeed Easy Apply,
   which has a more consistent structure than other boards.

---

## Code Style Rules for This Project

- **Comment every section** — Each logical block of code gets a `# ---` section
  header and a docstring or inline comment explaining what it does and why.
- **Human-in-the-loop** — Before writing any code, confirm the approach with
  the owner. Show a plan or summary of changes before implementing, especially
  for anything that modifies existing logic.
- **No unnecessary abstractions** — This is a single-file tool. Do not split
  into modules unless the file becomes unmanageable. Do not add classes where
  functions are sufficient.
- **No external dependencies** — Keep it stdlib only unless the owner explicitly
  approves adding a package. If a package is needed, flag it clearly.
- **Ask before adding features** — Do not add error handling, fallbacks, or
  new functionality beyond what was asked. Propose first, build after approval.
- **Preserve existing comments** — When editing code, do not remove or
  rewrite existing comments unless they are factually wrong.
