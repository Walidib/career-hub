"""Loading and validating CV and project content, and failing clearly on mistakes."""

from pathlib import Path
from textwrap import dedent

import pytest
from flask import Flask

from career_hub import create_app
from career_hub.config import Environment, Settings
from career_hub.content import (
    DEFAULT_CONTENT_DIR,
    ContentError,
    get_content,
    load_content,
    render_markdown,
)
from career_hub.db import Database

VALID_CV = """\
profile:
  name: Ada Example
  headline: Backend developer
  summary: Builds **reliable** systems.
experience:
  - title: Developer
    organisation: Example Ltd
    start: 2020-01
    end: 2023-06
    highlights: [Shipped things]
skills:
  - name: Languages
    skills: [Python]
links:
  - label: GitHub
    url: https://github.com/example
"""

VALID_PROJECT = """\
---
title: Example project
summary: Does a thing.
status: complete
tech: [Python]
order: 2
---
Some **Markdown**.
"""


def write_content(
    directory: Path, cv: str = VALID_CV, projects: dict[str, str] | None = None
) -> Path:
    """Write cv.yaml and project files into `directory` and return it."""
    (directory / "cv.yaml").write_text(cv, encoding="utf-8")
    project_dir = directory / "projects"
    project_dir.mkdir()
    # `projects or {...}` uses the default project when none are given.
    for name, text in (projects or {"example.md": VALID_PROJECT}).items():
        (project_dir / name).write_text(text, encoding="utf-8")
    return directory


def error_for(tmp_path: Path, cv: str = VALID_CV, projects: dict[str, str] | None = None) -> str:
    """Write content with the given overrides and return the ContentError message."""
    write_content(tmp_path, cv=cv, projects=projects)
    with pytest.raises(ContentError) as excinfo:
        load_content(tmp_path)
    return str(excinfo.value)


# --- valid content --------------------------------------------------------


def test_shipped_content_is_valid() -> None:
    """The CV and projects in the repository load without errors."""
    content = load_content(DEFAULT_CONTENT_DIR)

    assert content.cv.profile.name
    assert content.project("career-hub") is not None


def test_valid_content_loads(tmp_path: Path) -> None:
    """Every section of a valid CV and project becomes typed objects."""
    content = load_content(write_content(tmp_path))

    assert content.cv.experience[0].organisation == "Example Ltd"
    assert str(content.cv.links[0].url) == "https://github.com/example"
    project = content.project("example")
    assert project is not None
    assert project.meta.title == "Example project"
    assert "<strong>Markdown</strong>" in project.body_html


def test_projects_are_sorted_by_order_then_title(tmp_path: Path) -> None:
    """Lower `order` comes first; equal orders fall back to the title."""
    first = VALID_PROJECT.replace("Example project", "Zebra").replace("order: 2", "order: 1")
    second = VALID_PROJECT.replace("Example project", "Alpha")
    third = VALID_PROJECT.replace("Example project", "Beta")
    write_content(tmp_path, projects={"z.md": first, "b.md": third, "a.md": second})

    titles = [p.meta.title for p in load_content(tmp_path).projects]

    assert titles == ["Zebra", "Alpha", "Beta"]


def test_unknown_project_slug_returns_none(tmp_path: Path) -> None:
    """Looking up a project that doesn't exist gives None."""
    assert load_content(write_content(tmp_path)).project("missing") is None


def test_projects_folder_is_optional(tmp_path: Path) -> None:
    """With no projects/ folder, the site simply has no projects."""
    (tmp_path / "cv.yaml").write_text(VALID_CV, encoding="utf-8")

    assert load_content(tmp_path).projects == ()


def test_raw_html_in_markdown_is_not_rendered() -> None:
    """Markdown content can't inject HTML tags such as <script>."""
    html = render_markdown("Hello <script>alert(1)</script>")

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


# --- the done-when check: invalid content fails clearly --------------------


def test_missing_required_field(tmp_path: Path) -> None:
    """A missing field is named, with its full location."""
    message = error_for(tmp_path, cv=VALID_CV.replace("  headline: Backend developer\n", ""))

    assert "cv.yaml is invalid" in message
    assert "profile.headline: Field required" in message


def test_badly_formatted_date(tmp_path: Path) -> None:
    """Dates must be YYYY-MM, and the message says so."""
    message = error_for(tmp_path, cv=VALID_CV.replace("start: 2020-01", "start: January 2020"))

    assert "experience.0.start" in message
    assert "use the format YYYY-MM" in message


def test_end_before_start(tmp_path: Path) -> None:
    """A role can't end before it starts."""
    message = error_for(tmp_path, cv=VALID_CV.replace("end: 2023-06", "end: 2019-06"))

    assert "end (2019-06) is before start (2020-01)" in message


def test_role_project_needs_highlights(tmp_path: Path) -> None:
    """A project inside a role must list at least one highlight."""
    cv = VALID_CV.replace(
        "    highlights: [Shipped things]\n",
        "    highlights: [Shipped things]\n"
        "    projects:\n"
        "      - name: Empty\n"
        "        highlights: []\n",
    )
    message = error_for(tmp_path, cv=cv)

    assert "experience.0.projects.0.highlights" in message


def test_misspelled_or_unsupported_key(tmp_path: Path) -> None:
    """Unknown keys are rejected: typos, and fields like a phone number."""
    cv = VALID_CV.replace("  headline:", "  phone: '07700 900000'\n  headline:")
    message = error_for(tmp_path, cv=cv)

    assert "profile.phone: Extra inputs are not permitted" in message


def test_invalid_url(tmp_path: Path) -> None:
    """Links must be real http(s) URLs."""
    message = error_for(
        tmp_path, cv=VALID_CV.replace("https://github.com/example", "github dot com")
    )

    assert "links.0.url" in message


def test_every_problem_is_listed_at_once(tmp_path: Path) -> None:
    """All mistakes in a file are reported together, not one per run."""
    cv = VALID_CV.replace("start: 2020-01", "start: soon").replace(
        "  headline: Backend developer\n", ""
    )
    message = error_for(tmp_path, cv=cv)

    assert "profile.headline" in message
    assert "experience.0.start" in message


def test_invalid_yaml(tmp_path: Path) -> None:
    """A YAML syntax error names the file."""
    message = error_for(tmp_path, cv="profile: [unclosed\n")

    assert message.startswith("cv.yaml: invalid YAML")


def test_missing_cv_file(tmp_path: Path) -> None:
    """A missing cv.yaml is reported, not a Python traceback."""
    with pytest.raises(ContentError, match=r"cv.yaml: file not found"):
        load_content(tmp_path)


def test_project_without_front_matter(tmp_path: Path) -> None:
    """Project files must start with front matter."""
    message = error_for(tmp_path, projects={"plain.md": "Just Markdown.\n"})

    assert "projects/plain.md: must start with front matter" in message


def test_project_with_invalid_status(tmp_path: Path) -> None:
    """Status must be one of the allowed values, which the message lists."""
    message = error_for(tmp_path, projects={"x.md": VALID_PROJECT.replace("complete", "finished")})

    assert "projects/x.md is invalid" in message
    assert "status: Input should be 'planned', 'in progress' or 'complete'" in message


def test_project_with_bad_file_name(tmp_path: Path) -> None:
    """File names become URLs, so they must be lower-case slugs."""
    message = error_for(tmp_path, projects={"My Project.md": VALID_PROJECT})

    assert "lower-case letters, digits and hyphens" in message


def test_project_with_empty_write_up(tmp_path: Path) -> None:
    """A project needs a write-up after its front matter."""
    empty = VALID_PROJECT.split("---\nSome")[0] + "---\n"
    message = error_for(tmp_path, projects={"x.md": empty})

    assert "the write-up after the front matter is empty" in message


def test_project_with_invalid_front_matter_yaml(tmp_path: Path) -> None:
    """A YAML error in front matter names the project file."""
    broken = dedent("""\
        ---
        title: [unclosed
        ---
        Body.
        """)
    message = error_for(tmp_path, projects={"x.md": broken})

    assert "projects/x.md: invalid YAML in front matter" in message


# --- start-up ---------------------------------------------------------------


def test_app_refuses_to_start_with_invalid_content(
    tmp_path: Path, database_url: str, database: Database
) -> None:
    """create_app raises ContentError, so a broken CV never reaches visitors."""
    write_content(tmp_path, cv=VALID_CV.replace("  name: Ada Example\n", ""))
    settings = Settings(
        environment=Environment.TESTING,
        secret_key="test",
        database_url=database_url,
        content_dir=tmp_path,
    )

    with pytest.raises(ContentError, match=r"profile\.name: Field required"):
        create_app(settings, database=database)


def test_app_makes_content_available(app: Flask) -> None:
    """The loaded content is available while handling a request."""
    with app.app_context():
        assert get_content().cv.profile.name


def test_markdown_filter_is_registered(app: Flask) -> None:
    """Templates can use `| markdown`."""
    with app.app_context():
        html = app.jinja_env.from_string("{{ text | markdown }}").render(text="*hi*")

    assert html.strip() == "<p><em>hi</em></p>"


def test_content_dir_comes_from_the_environment() -> None:
    """CONTENT_DIR points the app at another content folder."""
    assert Settings.from_env({}).content_dir is None
    assert Settings.from_env({"CONTENT_DIR": "/srv/content"}).content_dir == Path("/srv/content")
