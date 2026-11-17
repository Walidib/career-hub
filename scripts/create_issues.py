#!/usr/bin/env python3
"""Create GitHub milestones and issues from docs/backlog.md.

Each epic becomes a milestone and each task becomes an issue in that
milestone. Issues whose title already exists are skipped, so the script is
safe to run again after editing the backlog.

Usage (from the repository root):
    python3 scripts/create_issues.py --dry-run
    python3 scripts/create_issues.py --project "career-hub"

Requires the GitHub CLI (`gh`), signed in. Adding issues to a project also
needs the project scope: `gh auth refresh -s project`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

BACKLOG = Path(__file__).resolve().parent.parent / "docs" / "backlog.md"

EPIC_RE = re.compile(r"^## (Epic \d+: .+)$")
TASK_RE = re.compile(r"^- \[[ x]\] \*\*(CH-\d+) (.+?)\.\*\* (.+)$")
DONE_RE = re.compile(r"^\s+\*Done when:\* (.+)$")


@dataclass
class Task:
    """One backlog task, as read from docs/backlog.md."""

    key: str
    name: str
    description: str
    epic: str
    done_when: str = ""

    @property
    def title(self) -> str:
        """The issue title, for example 'CH-002 Project setup with uv'."""
        return f"{self.key} {self.name}"

    @property
    def body(self) -> str:
        """The issue description: the task text, its 'Done when' line and its epic."""
        return (
            f"{self.description}\n\n"
            f"**Done when:** {self.done_when}\n\n"
            f"_{self.epic}. Source: `docs/backlog.md`._"
        )


def parse_backlog(text: str) -> list[Task]:
    """Read every epic and task from the backlog text.

    Stops with an error if a task sits outside an epic or has no 'Done when' line.
    """
    tasks: list[Task] = []
    epic = ""
    for line in text.splitlines():
        if match := EPIC_RE.match(line):
            epic = match.group(1)
        elif match := TASK_RE.match(line):
            if not epic:
                sys.exit(f"Task outside an epic: {line}")
            key, name, description = match.groups()
            tasks.append(Task(key, name, description, epic))
        elif (match := DONE_RE.match(line)) and tasks:
            tasks[-1].done_when = match.group(1)
    missing = [t.key for t in tasks if not t.done_when]
    if missing:
        sys.exit(f"Tasks without a 'Done when' line: {', '.join(missing)}")
    return tasks


def gh(*args: str) -> str:
    """Run a GitHub CLI command and return its output, stopping the script if it fails."""
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"gh {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result.stdout


def existing_milestones() -> set[str]:
    """Titles of all milestones already in the repository."""
    output = gh(
        "api",
        "--paginate",
        "repos/{owner}/{repo}/milestones?state=all",
        "--jq",
        ".[].title",
    )
    return set(output.splitlines())


def existing_issue_titles() -> set[str]:
    """Titles of all issues already in the repository, open or closed."""
    output = gh("issue", "list", "--state", "all", "--limit", "1000", "--json", "title")
    return {issue["title"] for issue in json.loads(output)}


def ensure_project(title: str) -> None:
    """Create the GitHub project with this title, unless it already exists."""
    output = gh("project", "list", "--owner", "@me", "--format", "json")
    if any(p["title"] == title for p in json.loads(output)["projects"]):
        return
    gh("project", "create", "--owner", "@me", "--title", title)
    print(f"Created project: {title}")


def main() -> None:
    """Parse the arguments, then print a preview or create the milestones and issues."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--project", help="GitHub project title to add issues to (created if missing)"
    )
    parser.add_argument("--dry-run", action="store_true", help="print what would be created")
    args = parser.parse_args()

    tasks = parse_backlog(BACKLOG.read_text(encoding="utf-8"))
    epics = list(dict.fromkeys(t.epic for t in tasks))

    if args.dry_run:
        for epic in epics:
            print(f"\nMilestone: {epic}")
            for task in (t for t in tasks if t.epic == epic):
                print(f"  - {task.title}")
        print(f"\n{len(epics)} milestones, {len(tasks)} issues. Nothing was created.")
        return

    if args.project:
        ensure_project(args.project)

    milestones = existing_milestones()
    for epic in epics:
        if epic not in milestones:
            gh("api", "repos/{owner}/{repo}/milestones", "-f", f"title={epic}")
            print(f"Created milestone: {epic}")

    titles = existing_issue_titles()
    created = 0
    for task in tasks:
        if task.title in titles:
            print(f"Skipped (already exists): {task.title}")
            continue
        command = [
            "issue",
            "create",
            "--title",
            task.title,
            "--body",
            task.body,
            "--milestone",
            task.epic,
        ]
        if args.project:
            command += ["--project", args.project]
        url = gh(*command).strip()
        print(f"Created: {task.title} -> {url}")
        created += 1
        time.sleep(1)  # stay clear of GitHub's limits on creating content quickly

    print(f"\nDone: {created} issues created.")


if __name__ == "__main__":
    main()
