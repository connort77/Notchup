# Notchup – LinkedIn Job Scraper

Pull every job listing from LinkedIn for your city into a local SQLite database,
then search and filter it however you want.

## Setup (one time)

```bash
pip install -r requirements.txt
playwright install chromium
```

## First scrape (requires manual login)

The first run opens a real browser window so you can log in to LinkedIn.
After you log in, the session is saved and all future runs are headless.

```bash
python cli.py scrape --keywords "software engineer" --location "Austin, TX"
```

You'll be prompted for any options you don't pass as flags.

### Useful scrape flags

| Flag | Default | Description |
|------|---------|-------------|
| `--keywords / -k` | (prompt) | Job title or search terms |
| `--location / -l` | (prompt) | City or region |
| `--remote / -r` | off | Remote jobs only |
| `--distance / -d` | 25 | Search radius in miles |
| `--pages / -p` | 10 | Pages to scrape (~25 jobs each) |

## Daily use

```bash
# List all jobs (newest first)
python cli.py list

# Search by keyword
python cli.py list --query "python"

# Filter by company
python cli.py list --company "stripe"

# Only show starred jobs, hide already-applied
python cli.py list --starred --hide-applied

# Read full description
python cli.py view 42

# Star a job to review later
python cli.py star 42

# Mark as applied
python cli.py apply 42

# Attach a note
python cli.py note 42 "Recruiter: Sarah — follow up Friday"

# Database summary
python cli.py stats
```

## Re-scraping

Run `python cli.py scrape` as often as you like.
Existing jobs are updated (not duplicated) via `ON CONFLICT` upsert.

## Data

Everything is stored in `jobs.db` (SQLite) in this directory.
You can open it directly in [DB Browser for SQLite](https://sqlitebrowser.org/)
or query it with any SQL tool.

```sql
-- 10 most-recent remote jobs
SELECT title, company, posted_at FROM jobs
WHERE workplace = 'Remote'
ORDER BY scraped_at DESC LIMIT 10;
```

## Notes on LinkedIn ToS

This tool is intended for personal job searching only.
Scraping is against LinkedIn's Terms of Service.
Use responsibly: don't hammer the API, keep delays high,
and consider using their official Jobs API for commercial use.
