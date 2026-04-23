#!/usr/bin/env python3
"""
Notchup – LinkedIn job scraper CLI

Commands:
  scrape   Pull jobs from LinkedIn into the local database
  list     Browse / filter stored jobs
  view     Show full details for one job
  star     Star a job (to review later)
  apply    Mark a job as applied
  note     Attach a note to a job
  stats    Show database summary
"""

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich import box

import db
import scraper

app = typer.Typer(help=__doc__, add_completion=False)
console = Console()


# ── helpers ───────────────────────────────────────────────────────────────────

def _job_table(rows, title: str = "") -> Table:
    t = Table(title=title, box=box.SIMPLE_HEAD, show_lines=False,
              header_style="bold cyan")
    t.add_column("ID",       style="dim",         width=5,  no_wrap=True)
    t.add_column("Title",    style="bold white",   width=30)
    t.add_column("Company",  style="yellow",       width=22)
    t.add_column("Location", style="green",        width=20)
    t.add_column("Type",     style="dim",          width=10)
    t.add_column("Posted",   style="dim",          width=12)
    t.add_column("★ App",    style="magenta",      width=6,  no_wrap=True)

    for r in rows:
        flags = ""
        if r["starred"]:
            flags += "★"
        if r["applied"]:
            flags += "✓"
        t.add_row(
            str(r["id"]),
            r["title"] or "",
            r["company"] or "",
            r["location"] or "",
            r["workplace"] or r["employment"] or "",
            r["posted_at"] or "",
            flags,
        )
    return t


# ── commands ──────────────────────────────────────────────────────────────────

@app.command()
def scrape(
    keywords: str = typer.Option(..., "--keywords", "-k",
                                 prompt="Job title / keywords",
                                 help="e.g. 'software engineer'"),
    location: str = typer.Option(..., "--location", "-l",
                                 prompt="City or region",
                                 help="e.g. 'Austin, TX'"),
    remote: bool   = typer.Option(False, "--remote/--no-remote", "-r",
                                  help="Filter for remote jobs only"),
    distance: int  = typer.Option(25, "--distance", "-d",
                                  help="Search radius in miles"),
    pages: int     = typer.Option(10, "--pages", "-p",
                                  help="Max result pages to scrape (25 jobs/page)"),
):
    """Pull jobs from LinkedIn into the local database."""
    console.rule("[bold cyan]Notchup Scraper")
    new, updated = scraper.run(
        keywords=keywords,
        location=location,
        remote=remote,
        distance_miles=distance,
        max_pages=pages,
        progress_cb=lambda msg: console.print(f"  {msg}", style="dim"),
    )
    console.print(f"\n[green]Done![/green] {new} new jobs, {updated} refreshed.")


@app.command(name="list")
def list_jobs(
    query:   str  = typer.Option("", "--query",   "-q", help="Full-text search"),
    company: str  = typer.Option("", "--company", "-c", help="Filter by company name"),
    loc:     str  = typer.Option("", "--loc",     "-l", help="Filter by location"),
    starred: bool = typer.Option(False, "--starred/--all", "-s",
                                 help="Show only starred jobs"),
    hide_applied: bool = typer.Option(False, "--hide-applied",
                                      help="Hide jobs you've already applied to"),
    limit:   int  = typer.Option(50, "--limit", "-n", help="Max rows to show"),
):
    """Browse and filter stored jobs."""
    rows = db.search_jobs(query=query, company=company, location=loc,
                          starred_only=starred, hide_applied=hide_applied,
                          limit=limit)
    if not rows:
        console.print("[yellow]No jobs match your filters.[/yellow]")
        raise typer.Exit()

    table = _job_table(rows, title=f"{len(rows)} jobs")
    console.print(table)
    console.print("[dim]Use 'notchup view <ID>' to see full description.[/dim]")


@app.command()
def view(job_id: int = typer.Argument(..., help="Job ID from the list")):
    """Show full details and description for a single job."""
    row = db.get_job(job_id)
    if not row:
        console.print(f"[red]No job with ID {job_id}[/red]")
        raise typer.Exit(1)

    flags = Text()
    if row["starred"]:
        flags.append("★ Starred  ", style="bold yellow")
    if row["applied"]:
        flags.append("✓ Applied", style="bold green")

    header = (
        f"[bold white]{row['title']}[/bold white]\n"
        f"[yellow]{row['company']}[/yellow]  [green]{row['location']}[/green]\n"
        f"{row['workplace'] or ''} {row['employment'] or ''}  "
        f"{row['salary'] or ''}  posted: {row['posted_at'] or 'unknown'}\n"
        f"{row['url'] or ''}"
    )
    console.print(Panel(header, title=f"Job #{job_id}", border_style="cyan"))

    if flags.plain:
        console.print(flags)

    if row["notes"]:
        console.print(Panel(row["notes"], title="Your notes", border_style="dim"))

    desc = row["description"] or "(no description)"
    # Truncate very long descriptions for readability
    if len(desc) > 3000:
        desc = desc[:3000] + "\n\n[dim]… (truncated)[/dim]"
    console.print(Panel(desc, title="Description", border_style="dim"))


@app.command()
def star(job_id: int = typer.Argument(..., help="Job ID to star")):
    """Star a job to review later."""
    row = db.get_job(job_id)
    if not row:
        console.print(f"[red]No job with ID {job_id}[/red]")
        raise typer.Exit(1)
    new_state = not bool(row["starred"])
    db.mark_starred(job_id, new_state)
    verb = "Starred" if new_state else "Unstarred"
    console.print(f"[yellow]{verb}:[/yellow] {row['title']} @ {row['company']}")


@app.command()
def apply(job_id: int = typer.Argument(..., help="Job ID to mark as applied")):
    """Mark a job as applied."""
    row = db.get_job(job_id)
    if not row:
        console.print(f"[red]No job with ID {job_id}[/red]")
        raise typer.Exit(1)
    db.mark_applied(job_id)
    console.print(f"[green]Marked as applied:[/green] {row['title']} @ {row['company']}")


@app.command()
def note(
    job_id: int = typer.Argument(..., help="Job ID"),
    text:   str = typer.Argument(..., help="Note text (wrap in quotes)"),
):
    """Attach a note to a job."""
    row = db.get_job(job_id)
    if not row:
        console.print(f"[red]No job with ID {job_id}[/red]")
        raise typer.Exit(1)
    db.add_note(job_id, text)
    console.print(f"[cyan]Note saved for job #{job_id}[/cyan]")


@app.command()
def stats():
    """Show database summary."""
    s = db.stats()
    console.print(Panel(
        f"[bold white]Total jobs:[/bold white]    {s['total']}\n"
        f"[green]Applied:[/green]        {s['applied']}\n"
        f"[yellow]Starred:[/yellow]        {s['starred']}\n"
        f"[cyan]Companies:[/cyan]      {s['companies']}\n\n"
        "[bold]Top companies:[/bold]\n" +
        "\n".join(f"  {co:30s} {n}" for co, n in s["top_companies"]),
        title="Notchup Stats",
        border_style="cyan",
    ))


if __name__ == "__main__":
    app()
