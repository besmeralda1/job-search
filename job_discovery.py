#!/usr/bin/env python3
"""
job_discovery.py — Claude Code Job Discovery Tool
===================================================
Pulls job listings from JSearch (via RapidAPI), scores each result
based on salary match, skill match, job title match, and posting
freshness, then prints a ranked list to the terminal.

Requirements:
  - Python 3.8+
  - .env file in the same directory containing: JSEARCH_API_KEY=your_key
  - No third-party packages needed (uses only Python stdlib)

Usage:
  python3 job_discovery.py
"""

import os
import json
import ssl
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

# macOS ships Python without the system CA bundle installed.
# For this local tool calling a single known API, bypassing cert
# verification is acceptable and avoids requiring extra setup.
_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE


# ---------------------------------------------------------------------------
# Configuration — edit these to match your profile
# ---------------------------------------------------------------------------

# Target salary range used for salary scoring
SALARY_MIN = 75_000
SALARY_MAX = 100_000

# Locations used to generate search queries.
# Each location is paired with every role query, so more locations = more API calls.
LOCATIONS = [
    "DFW Texas",
    "Dallas Texas",
    "Irving Texas",
    "Coppell Texas",
    "Richardson Texas",
    "Greenville Texas",
    "Austin Texas",
    "Houston Texas",
]

# Jobs older than this many days are excluded from results
MAX_DAYS_OLD = 7

# Quality threshold (0–100): if the average score of a fetched batch
# drops below this value, stop fetching more pages for that query.
# Lower = more results (less selective); higher = fewer but better results.
QUALITY_THRESHOLD = 45

# Maximum pages to attempt per search query (each page ≈ 10 results).
# Actual pages fetched will be fewer if quality drops first.
MAX_PAGES = 4

# Only display jobs that score at or above this value (0–100).
# Raise to tighten results; lower to see more borderline matches.
MIN_DISPLAY_SCORE = 45

# Roles, companies, or keywords to exclude (case-insensitive substring match).
# Example: EXCLUSIONS = ["staffing", "recruiter", "entry level"]
EXCLUSIONS = []

# Title words that signal an over-qualified / senior role.
# Jobs matching these receive a score penalty unless "junior" also appears.
SENIORITY_PENALTY_TERMS = [
    "senior", "sr.", " sr ", "principal", "architect",
    "staff engineer", "lead ", "manager", "director",
    "vp ", "head of", "vice president",
]


# ---------------------------------------------------------------------------
# Resume data — derived from Bobbs Esmeralda's resume
# ---------------------------------------------------------------------------

# Skills the scorer looks for inside job descriptions.
# Add or remove items here to tune skill-match accuracy.
RESUME_SKILLS = [
    # Operating systems & CLI
    "linux", "unix", "bash", "powershell", "windows server",
    # Cloud & virtualization
    "azure", "azure vm", "vnet", "nsg", "virtualization", "vmware",
    # Identity & networking
    "active directory", "group policy",
    "tcp/ip", "dns", "dhcp", "vlan",
    "network troubleshooting", "structured cabling", "vpn",
    # Programming & automation
    "python", "automation", "scripting",
    # Security & certifications
    "security+", "comptia", "network+",
    "oracle cloud", "google cybersecurity",
    # Productivity & endpoint tools
    "microsoft 365", "office 365", "o365", "intune",
    "remote desktop", "rdp",
    # ITSM & ticketing
    "servicenow", "jira", "ticketing", "itsm",
    # General IT ops
    "asset management", "technical documentation",
    "ssh", "help desk", "it support", "it operations",
]

# Job title keywords that are considered good matches for this resume.
# Longer/more specific phrases score higher when matched.
TARGET_TITLES = [
    # Core sysadmin / IT
    "systems administrator", "sysadmin",
    "server administrator", "server administration",
    "it support specialist", "it support",
    "it technician",
    "help desk technician", "help desk analyst", "help desk",
    "tier 1", "tier 2",
    "desktop support", "endpoint support", "endpoint administrator",
    "field technician",
    # Networking
    "network administrator", "network technician", "network support",
    # Cloud & Azure
    "cloud administrator", "azure administrator",
    "azure engineer", "azure support", "cloud support",
    # Identity & access
    "active directory", "ad engineer", "ad analyst",
    "server administration",
    "identity and access", "iam analyst",
    # Operations & infrastructure
    "it operations", "it specialist", "it analyst",
    "infrastructure engineer", "infrastructure specialist",
    # Junior titles
    "junior systems", "junior network", "junior cloud",
    # Security
    "security analyst", "soc analyst",
]

# Curated search queries — a targeted mix of broad Texas coverage,
# DFW-specific, key cities, remote/hybrid variants, and entry-level focused.
# More targeted than a full role×location matrix, which produces many empty results.
SEARCH_QUERIES = [
    # Broad Texas — highest coverage
    "IT Support Specialist Active Directory Texas",
    "Help Desk Technician CompTIA Texas",
    "Systems Administrator Linux Texas",
    "SOC Analyst Security+ Texas",
    "Network Administrator Texas",
    "IT Operations Azure PowerShell Texas",

    # DFW metro
    "IT Support Specialist DFW Texas",
    "Help Desk Analyst Dallas Fort Worth",
    "Junior Systems Administrator DFW Texas",
    "IT Analyst Active Directory Dallas",

    # Key DFW cities
    "IT Support Specialist Irving Texas",
    "Help Desk Technician Richardson Texas",
    "IT Analyst Coppell Texas",

    # Austin & Houston
    "Systems Administrator Houston Texas",
    "IT Support Analyst Austin Texas",
    "Help Desk Technician Austin Texas",
    "SOC Analyst Houston Texas",

    # Remote / hybrid variants — surfaces postings not indexed by city
    "IT Support Specialist remote Texas",
    "Help Desk Analyst hybrid Texas",
    "SOC Analyst remote Texas",
    "Systems Administrator hybrid Dallas",

    # Entry-level / cert-focused — targets the right experience tier
    "entry level IT support Texas",
    "CompTIA certified help desk Texas",
    "Tier 1 Tier 2 support DFW",
    "junior IT analyst Texas",
    "junior network administrator Texas",
]


# ---------------------------------------------------------------------------
# .env loader — reads KEY=VALUE pairs without any external dependencies
# ---------------------------------------------------------------------------

def load_env(env_path: Path = None):
    """
    Read a .env file and inject its KEY=VALUE pairs into os.environ.
    Skips blank lines and lines starting with '#'.
    Does not overwrite variables already set in the environment.
    """
    if env_path is None:
        env_path = Path(__file__).parent / ".env"
    if not env_path.exists():
        return
    with open(env_path, "r") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key   = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


# ---------------------------------------------------------------------------
# JSearch API client
# ---------------------------------------------------------------------------

JSEARCH_HOST = "jsearch.p.rapidapi.com"
JSEARCH_URL  = f"https://{JSEARCH_HOST}/search"


def search_jobs(query: str, api_key: str, page: int = 1) -> list:
    """
    Fetch one page (≈10 results) from JSearch for the given query.

    Parameters
    ----------
    query   : natural-language job search string
    api_key : RapidAPI key
    page    : 1-based page number

    Returns a list of raw job dicts (empty list on error).
    """
    params = urllib.parse.urlencode({
        "query":      query,
        "page":       str(page),
        "num_pages":  "1",
        "date_posted": "week",   # restrict to last 7 days server-side
        "country":    "us",
    })
    req = urllib.request.Request(
        f"{JSEARCH_URL}?{params}",
        headers={
            "X-RapidAPI-Key":  api_key,
            "X-RapidAPI-Host": JSEARCH_HOST,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15, context=_SSL_CTX) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("data", [])
    except urllib.error.HTTPError as e:
        print(f"    [API error {e.code}] query: {query}")
        return []
    except Exception as e:
        print(f"    [Request error] {e}")
        return []


# ---------------------------------------------------------------------------
# Scoring — each sub-scorer returns a float in the range 0–100
# ---------------------------------------------------------------------------

def score_title(job_title: str) -> float:
    """
    Reward job titles that match our target title list.
    Longer, more specific matches score higher than single-word matches.
    Returns 0–100.
    """
    title_lower = job_title.lower()
    best = 0.0

    for target in TARGET_TITLES:
        if target in title_lower:
            # Multi-word matches are more meaningful → reward specificity
            word_count   = len(target.split())
            specificity  = min(1.0, word_count / 3)
            score        = 60 + specificity * 40
            best         = max(best, score)

    # Fallback: partial word overlap gives a modest score
    if best == 0:
        title_words  = set(title_lower.split())
        target_words = set(w for t in TARGET_TITLES for w in t.split())
        overlap      = len(title_words & target_words)
        if overlap:
            best = min(50.0, overlap * 15)

    return best


def score_skills(description: str) -> float:
    """
    Count how many resume skills appear in the job description.
    Scaled so that matching ~40% of skills ≈ 70 points.
    Very short descriptions (< 200 chars) are penalized — they likely
    contain incomplete data and would produce misleadingly low skill counts.
    Returns 0–100.
    """
    if not description:
        return 0.0
    desc_lower = description.lower()
    matched    = sum(1 for skill in RESUME_SKILLS if skill in desc_lower)
    raw_ratio  = matched / len(RESUME_SKILLS)
    base       = min(100.0, raw_ratio * 250)
    # Penalize thin descriptions — incomplete data should rank lower
    if len(description) < 200:
        base *= 0.70
    return base


def score_salary(min_sal, max_sal) -> tuple:
    """
    Compare the job's salary range against the target range.
    Returns (score: float 0–100, display_label: str).
    Jobs with no salary listed get a neutral score and "Salary Unknown" label.
    """
    if min_sal is None and max_sal is None:
        return 50.0, "Salary Unknown"

    # Use whichever bound is available
    lo = float(min_sal or max_sal)
    hi = float(max_sal or min_sal)

    # Build a readable display string
    if lo == hi:
        label = f"${lo:,.0f} / yr"
    else:
        label = f"${lo:,.0f} – ${hi:,.0f} / yr"

    # Score based on overlap with target range
    if hi < SALARY_MIN:
        # Entirely below target — penalise proportionally to gap
        gap   = SALARY_MIN - hi
        score = max(0.0, 40.0 - gap / 1_000)
    elif lo > SALARY_MAX * 1.5:
        # Suspiciously high — probably a senior/exec role, not the right fit
        score = 30.0
    elif lo >= SALARY_MIN:
        # Comfortably within or above target
        score = 95.0
    else:
        # Partial overlap (bottom of range is below target but top is in range)
        overlap = hi - SALARY_MIN
        score   = min(90.0, 55.0 + overlap / 2_000)

    return score, label


def score_freshness(posted_utc_str: str) -> tuple:
    """
    Score how recently the job was posted.
    Newer = higher score; used as a multiplier on the base score.
    Returns (score: float 0–100, human_label: str).
    """
    if not posted_utc_str:
        return 50.0, "Unknown date"

    try:
        posted = datetime.fromisoformat(posted_utc_str.replace("Z", "+00:00"))
        now    = datetime.now(timezone.utc)
        days   = (now - posted).total_seconds() / 86_400

        # Map age in days to a score and readable label
        thresholds = [
            (1, 100.0, "Today"),
            (2, 90.0,  "1 day ago"),
            (3, 80.0,  "2 days ago"),
            (4, 70.0,  "3 days ago"),
            (5, 60.0,  "4 days ago"),
            (6, 50.0,  "5 days ago"),
            (7, 40.0,  "6 days ago"),
        ]
        for limit, score, label in thresholds:
            if days < limit:
                return score, label
        return 30.0, "7 days ago"

    except Exception:
        return 50.0, "Unknown date"


def seniority_penalty(job_title: str) -> float:
    """
    Return a score multiplier for roles that appear over-qualified.
    If the title contains "junior" or "jr", no penalty is applied.
    If it contains a senior-level term, return 0.65 (35% penalty).
    Otherwise return 1.0 (no change).
    """
    title_lower = job_title.lower()
    # Explicitly junior — never penalise
    if "junior" in title_lower or " jr" in title_lower:
        return 1.0
    for term in SENIORITY_PENALTY_TERMS:
        if term in title_lower:
            return 0.65
    return 1.0


def score_job(job: dict) -> dict:
    """
    Compute all sub-scores and an overall score for a single job dict.
    Augments the job dict in-place with '_*' scoring keys and returns it.

    Overall score formula:
      base   = average of title, skill, and salary scores (equal weight)
      final  = base × freshness_multiplier   (freshness adds ±15%)
    """
    title_score              = score_title(job.get("job_title", ""))
    skill_score              = score_skills(job.get("job_description", ""))
    salary_score, sal_label  = score_salary(
        job.get("job_min_salary"), job.get("job_max_salary")
    )
    fresh_score, fresh_label = score_freshness(
        job.get("job_posted_at_datetime_utc", "")
    )

    # Equal-weight combination of the three primary factors
    base_score = (title_score + skill_score + salary_score) / 3

    # Freshness multiplier: 100→×1.15, 50→×1.0, 0→×0.85
    fresh_mult    = 0.85 + (fresh_score / 100) * 0.30
    # Seniority penalty: 1.0 (no penalty) or 0.65 (over-qualified signal)
    senior_mult   = seniority_penalty(job.get("job_title", ""))
    overall       = min(100.0, base_score * fresh_mult * senior_mult)

    job["_title_score"]     = round(title_score, 1)
    job["_skill_score"]     = round(skill_score, 1)
    job["_salary_score"]    = round(salary_score, 1)
    job["_fresh_score"]     = fresh_score
    job["_fresh_label"]     = fresh_label
    job["_salary_label"]    = sal_label
    job["_senior_penalty"]  = senior_mult < 1.0   # True if penalized
    job["_overall_score"]   = round(overall, 1)
    return job


# ---------------------------------------------------------------------------
# Filtering & deduplication
# ---------------------------------------------------------------------------

def is_excluded(job: dict) -> bool:
    """
    Return True if any EXCLUSIONS keyword appears in the job's title,
    company name, or description (case-insensitive).
    """
    if not EXCLUSIONS:
        return False
    haystack = " ".join([
        job.get("job_title", ""),
        job.get("employer_name", ""),
        job.get("job_description", ""),
    ]).lower()
    return any(ex.lower() in haystack for ex in EXCLUSIONS)


def deduplicate(jobs: list) -> list:
    """
    Remove duplicate jobs using two passes:
      1. job_id (or apply link as fallback) — catches exact API duplicates
      2. (employer_name, job_title) pair — catches the same job posted on
         multiple boards under different IDs
    """
    seen_ids   = set()
    seen_pairs = set()
    unique     = []
    for job in jobs:
        jid  = job.get("job_id") or job.get("job_apply_link", "")
        pair = (
            (job.get("employer_name") or "").lower().strip(),
            (job.get("job_title")     or "").lower().strip(),
        )
        if jid in seen_ids or pair in seen_pairs:
            continue
        seen_ids.add(jid)
        seen_pairs.add(pair)
        unique.append(job)
    return unique


# ---------------------------------------------------------------------------
# Dynamic result fetching
# ---------------------------------------------------------------------------

def fetch_with_quality_control(api_key: str) -> list:
    """
    Iterate over SEARCH_QUERIES, fetching pages for each query.
    For every page fetched:
      - Score and filter the batch.
      - If the batch's average score falls below QUALITY_THRESHOLD, stop
        fetching additional pages for that query.
      - Otherwise continue up to MAX_PAGES.

    This keeps result quality high while allowing more results when the
    API is returning strong matches.

    Returns a flat, deduplicated, fully-scored list of jobs.
    """
    all_jobs = []

    for query in SEARCH_QUERIES:
        print(f"  Searching : {query}")
        query_jobs = []

        for page in range(1, MAX_PAGES + 1):
            raw_batch = search_jobs(query, api_key, page)
            if not raw_batch:
                break   # No more results from the API

            # Score and apply exclusion filter
            batch = [score_job(j) for j in raw_batch if not is_excluded(j)]
            if not batch:
                break

            query_jobs.extend(batch)

            # Measure quality of this specific page
            avg = sum(j["_overall_score"] for j in batch) / len(batch)

            if avg < QUALITY_THRESHOLD:
                # Results are getting weak — stop here for this query
                break

        all_jobs.extend(query_jobs)
        print(f"            → {len(query_jobs)} result(s) kept")

    # Final deduplication across all queries
    return deduplicate(all_jobs)


# ---------------------------------------------------------------------------
# Terminal display
# ---------------------------------------------------------------------------

WIDTH = 68

def stars(score: float) -> str:
    """Convert a 0–100 score to a ★/☆ string (out of 5)."""
    filled = round(score / 20)
    return "★" * filled + "☆" * (5 - filled)


def match_label(score: float) -> str:
    """Human label for the overall score tier."""
    if score >= 75:
        return "HIGH MATCH  "
    if score >= 50:
        return "GOOD MATCH  "
    return "PARTIAL     "


def display_results(jobs: list):
    """
    Print the ranked job list to the terminal in a clean, readable format.
    Jobs are sorted by overall score (descending).
    """
    if not jobs:
        print("\n  No jobs found. Try widening search queries or lowering the")
        print("  QUALITY_THRESHOLD / MIN_DISPLAY_SCORE in this file.\n")
        return

    # Apply minimum score filter, then sort best-first
    before_filter = len(jobs)
    jobs = [j for j in jobs if j["_overall_score"] >= MIN_DISPLAY_SCORE]
    jobs.sort(key=lambda j: j["_overall_score"], reverse=True)
    filtered_out = before_filter - len(jobs)

    if not jobs:
        print(f"\n  All {before_filter} results scored below MIN_DISPLAY_SCORE ({MIN_DISPLAY_SCORE}).")
        print("  Lower MIN_DISPLAY_SCORE in this file to see them.\n")
        return

    bar  = "─" * WIDTH
    dbar = "═" * WIDTH

    print(f"\n  {dbar}")
    print(f"  RESULTS — {len(jobs)} jobs  (score ≥ {MIN_DISPLAY_SCORE})  ·  {filtered_out} filtered out")
    print(f"  {dbar}\n")

    for i, job in enumerate(jobs, start=1):
        score   = job["_overall_score"]
        title   = job.get("job_title", "Unknown Title")
        company = job.get("employer_name", "Unknown Company")
        city    = job.get("job_city", "")
        state   = job.get("job_state", "")
        remote  = job.get("job_is_remote", False)
        link    = job.get("job_apply_link", "N/A")

        loc_parts = [p for p in [city, state] if p]
        location  = ", ".join(loc_parts) if loc_parts else "Location N/A"
        if remote:
            location += "  (Remote OK)"

        print(f"  ┌─ #{i}  [{match_label(score)}]  Score: {score}/100  {stars(score)}")
        print(f"  │")
        print(f"  │  Title    : {title}")
        print(f"  │  Company  : {company}")
        print(f"  │  Location : {location}")
        print(f"  │  Salary   : {job['_salary_label']}")
        print(f"  │  Posted   : {job['_fresh_label']}")
        print(f"  │")
        print(f"  │  Score Breakdown")
        print(f"  │    Title Match   : {job['_title_score']:>5.0f} / 100")
        print(f"  │    Skill Match   : {job['_skill_score']:>5.0f} / 100")
        print(f"  │    Salary Match  : {job['_salary_score']:>5.0f} / 100")
        print(f"  │    Freshness     : {job['_fresh_score']:>5.0f} / 100")
        if job.get("_senior_penalty"):
            print(f"  │    ⚠  Seniority penalty applied (over-qualified signal)")
        print(f"  │")
        print(f"  │  Apply : {link}")
        print(f"  └─ {bar}\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    print()
    print("  " + "═" * WIDTH)
    print("  Claude Code Job Discovery Tool")
    print(f"  Profile  : Systems Admin / IT Support  ·  DFW / Austin / Houston TX")
    print(f"  Salary   : ${SALARY_MIN:,} – ${SALARY_MAX:,}+")
    print(f"  Freshness: Last {MAX_DAYS_OLD} days  ·  Quality threshold: {QUALITY_THRESHOLD}/100")
    print("  " + "═" * WIDTH)

    # Load the API key from the .env file
    load_env()
    api_key = os.environ.get("JSEARCH_API_KEY", "").strip()
    if not api_key:
        print("\n  Error: JSEARCH_API_KEY not found.")
        print("  Ensure a .env file exists in this directory with:")
        print("    JSEARCH_API_KEY=your_key_here\n")
        return

    print(f"\n  Fetching jobs (posted in last {MAX_DAYS_OLD} days)…\n")

    jobs = fetch_with_quality_control(api_key)

    if not jobs:
        print("\n  No results returned. Check your API key or try again later.\n")
        return

    total = len(jobs)
    display_results(jobs)
    print(f"  Run again to refresh results.\n")


if __name__ == "__main__":
    main()
