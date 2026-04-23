"""
LinkedIn job scraper using Playwright.

First run opens a visible browser so you can log in manually.
After logging in, cookies are saved to `session.json` and all
subsequent runs are fully headless / automatic.
"""

import json
import re
import time
import random
from pathlib import Path
from typing import Callable

from playwright.sync_api import sync_playwright, Page, BrowserContext, TimeoutError as PWTimeout

import db

SESSION_FILE = Path(__file__).parent / "session.json"
JOBS_BASE_URL = "https://www.linkedin.com/jobs/search/"

# How long to wait between page actions (seconds) to avoid rate-limiting
DELAY_MIN = 1.5
DELAY_MAX = 3.5


def _pause():
    time.sleep(random.uniform(DELAY_MIN, DELAY_MAX))


def _save_session(ctx: BrowserContext):
    SESSION_FILE.write_text(json.dumps(ctx.cookies()))


def _load_session(ctx: BrowserContext):
    if SESSION_FILE.exists():
        ctx.add_cookies(json.loads(SESSION_FILE.read_text()))


def _is_logged_in(page: Page) -> bool:
    return "feed" in page.url or page.query_selector("a[data-control-name='nav.homepage']") is not None


def _login_flow(page: Page, ctx: BrowserContext):
    """Open login page and wait for the user to log in manually."""
    print("\n[auth] No saved session found. Opening browser for manual login...")
    print("[auth] Log in to LinkedIn, then press ENTER here to continue.\n")
    page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
    input("Press ENTER after you have logged in > ")
    _save_session(ctx)
    print("[auth] Session saved to session.json\n")


def _extract_linkedin_id(url: str) -> str | None:
    m = re.search(r"/jobs/view/(\d+)", url)
    return m.group(1) if m else None


def _extract_job_card(page: Page, card) -> dict | None:
    """Click a job card and extract full details from the detail panel."""
    try:
        card.click()
        page.wait_for_selector(".jobs-unified-top-card__job-title", timeout=8000)
        _pause()
    except PWTimeout:
        return None

    def txt(sel: str, default: str = "") -> str:
        el = page.query_selector(sel)
        return el.inner_text().strip() if el else default

    url = page.url
    linkedin_id = _extract_linkedin_id(url)

    title   = txt(".jobs-unified-top-card__job-title")
    company = txt(".jobs-unified-top-card__company-name")
    location_el = page.query_selector(".jobs-unified-top-card__bullet")
    location = location_el.inner_text().strip() if location_el else ""

    # Workplace type and employment type badges
    badge_els = page.query_selector_all(".jobs-unified-top-card__workplace-type, "
                                        ".job-details-jobs-unified-top-card__job-insight span")
    badges = [b.inner_text().strip() for b in badge_els if b.inner_text().strip()]

    workplace  = next((b for b in badges if b in ("Remote", "Hybrid", "On-site")), "")
    employment = next((b for b in badges if "time" in b.lower() or "contract" in b.lower()
                       or "internship" in b.lower()), "")

    # Salary
    salary_el = page.query_selector("[class*='salary'], [class*='compensation']")
    salary = salary_el.inner_text().strip() if salary_el else ""

    # Posted date
    posted_el = page.query_selector("span.jobs-unified-top-card__posted-date, "
                                    "span[class*='posted-date']")
    posted_at = posted_el.inner_text().strip() if posted_el else ""

    # Description
    desc_el = page.query_selector(".jobs-description-content__text, "
                                  "#job-details")
    description = desc_el.inner_text().strip() if desc_el else ""

    return {
        "linkedin_id": linkedin_id,
        "title":       title,
        "company":     company,
        "location":    location,
        "workplace":   workplace,
        "employment":  employment,
        "description": description,
        "url":         url,
        "salary":      salary,
        "posted_at":   posted_at,
    }


def _build_search_url(keywords: str, location: str, remote: bool = False,
                      distance_miles: int = 25) -> str:
    from urllib.parse import urlencode
    params = {
        "keywords": keywords,
        "location": location,
        "distance": distance_miles,
        "f_TPR":    "r86400",   # posted in last 24h  (remove to get all)
    }
    if remote:
        params["f_WT"] = "2"    # 2 = remote
    return JOBS_BASE_URL + "?" + urlencode(params)


def _scrape_page(page: Page, progress_cb: Callable[[int, int], None]) -> tuple[int, int]:
    """Scrape all job cards on the current search results page.
    Returns (new_jobs, updated_jobs)."""
    new_count = updated_count = 0

    page.wait_for_selector(".jobs-search-results__list", timeout=15000)
    _pause()

    cards = page.query_selector_all(".jobs-search-results__list-item")
    total = len(cards)

    for i, card in enumerate(cards):
        progress_cb(i + 1, total)
        job = _extract_job_card(page, card)
        if not job or not job.get("title"):
            continue
        is_new = db.upsert_job(job)
        if is_new:
            new_count += 1
        else:
            updated_count += 1
        _pause()

    return new_count, updated_count


def _next_page(page: Page) -> bool:
    """Click the next-page button. Returns False if none found."""
    btn = page.query_selector("button[aria-label='View next page']")
    if not btn:
        return False
    btn.click()
    _pause()
    return True


def run(keywords: str, location: str, remote: bool = False,
        distance_miles: int = 25, max_pages: int = 10,
        headless_override: bool | None = None,
        progress_cb: Callable[[str], None] | None = None):
    """
    Main entry point.

    Args:
        keywords:        Job search terms, e.g. "software engineer"
        location:        City/region, e.g. "Austin, TX"
        remote:          Filter for remote jobs only
        distance_miles:  Search radius (default 25)
        max_pages:       Stop after this many result pages
        headless_override: Force headless mode on/off. None = auto (headless if session exists)
        progress_cb:     Optional callback for status messages
    """
    db.init()

    log = progress_cb or print
    has_session = SESSION_FILE.exists()
    headless = headless_override if headless_override is not None else has_session

    total_new = total_updated = 0

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless,
                                     args=["--ignore-certificate-errors"])
        ctx = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        )
        _load_session(ctx)
        page = ctx.new_page()

        # Auth check
        page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
        _pause()
        if not _is_logged_in(page):
            if headless:
                # Re-launch visible so the user can log in
                browser.close()
                browser = pw.chromium.launch(headless=False,
                                             args=["--ignore-certificate-errors"])
                ctx = browser.new_context()
                page = ctx.new_page()
            _login_flow(page, ctx)
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            _pause()

        url = _build_search_url(keywords, location, remote, distance_miles)
        log(f"[scraper] Navigating to search: {keywords} | {location}")
        page.goto(url, wait_until="domcontentloaded")
        _pause()

        for page_num in range(1, max_pages + 1):
            log(f"[scraper] Page {page_num}/{max_pages} ...")

            def _progress(current: int, total: int):
                log(f"  card {current}/{total}")

            try:
                new, updated = _scrape_page(page, _progress)
            except PWTimeout:
                log(f"[scraper] Timed out on page {page_num}, stopping.")
                break

            total_new += new
            total_updated += updated
            log(f"  -> {new} new, {updated} updated")

            if not _next_page(page):
                log("[scraper] No more pages.")
                break

        _save_session(ctx)
        browser.close()

    log(f"\n[scraper] Done. {total_new} new jobs, {total_updated} updated.")
    return total_new, total_updated
