"""The portfolio: the project list and one page per project file."""

from collections.abc import Callable
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from career_hub import create_app
from career_hub.config import Environment, Settings
from career_hub.db import Database
from tests.test_content import VALID_PROJECT, write_content

# The type of the make_client fixture: a function from project files to a client.
ClientFactory = Callable[[dict[str, str]], FlaskClient]


def project_file(title: str, *, order: int = 100, extra: str = "") -> str:
    """A valid project file with this title and order, plus extra front matter lines."""
    return (
        VALID_PROJECT.replace("Example project", title)
        .replace("order: 2", f"order: {order}")
        .replace("tech: [Python]\n", f"tech: [Python, Flask]\n{extra}")
        .replace("Some **Markdown**.", f"Write-up for **{title}**.")
    )


@pytest.fixture
def make_client(tmp_path: Path, database_url: str, database: Database) -> ClientFactory:
    """A function that starts an app on the given project files and returns its client."""

    def build(projects: dict[str, str]) -> FlaskClient:
        """Write the files to a fresh content folder and start an app on it."""
        write_content(tmp_path, projects=projects)
        settings = Settings(
            environment=Environment.TESTING,
            secret_key="test",
            database_url=database_url,
            content_dir=tmp_path,
        )
        return create_app(settings, database=database).test_client()

    return build


def html(client: FlaskClient, path: str) -> str:
    """GET a page, check it returned 200, and return its HTML."""
    response = client.get(path)
    assert response.status_code == 200, path
    return response.get_data(as_text=True)


# --- the done-when check -------------------------------------------------------


def test_adding_a_project_file_adds_a_page(make_client: ClientFactory) -> None:
    """Each file in content/projects gets a page and a card, with no code changes."""
    client = make_client(
        {
            "first-thing.md": project_file("First thing"),
            "second-thing.md": project_file("Second thing"),
        }
    )

    listing = html(client, "/projects")
    assert 'href="/projects/first-thing"' in listing
    assert 'href="/projects/second-thing"' in listing
    assert "Write-up for <strong>Second thing</strong>." in html(client, "/projects/second-thing")


# --- the list -----------------------------------------------------------------


def test_list_follows_the_order_field(make_client: ClientFactory) -> None:
    """Projects appear in `order`, lowest first."""
    client = make_client(
        {"late.md": project_file("Late", order=9), "early.md": project_file("Early", order=1)}
    )

    listing = html(client, "/projects")

    assert listing.index("Early") < listing.index("Late")


def test_cards_show_summary_status_and_tech(make_client: ClientFactory) -> None:
    """Each card has the summary, a status badge and the technologies."""
    listing = html(make_client({"thing.md": project_file("Thing")}), "/projects")

    assert "Does a thing." in listing
    assert 'class="badge badge-complete">complete</span>' in listing
    assert "<li>Python</li><li>Flask</li>" in listing


def test_links_appear_only_when_set(make_client: ClientFactory) -> None:
    """Source and demo links show for projects that have them, and not otherwise."""
    with_links = project_file(
        "Linked",
        extra="repository: https://github.com/example/linked\ndemo: https://linked.example/\n",
    )
    client = make_client({"linked.md": with_links, "plain.md": project_file("Plain")})

    linked = html(client, "/projects/linked")
    plain = html(client, "/projects/plain")

    assert '<a href="https://github.com/example/linked" rel="noopener">Source code</a>' in linked
    assert '<a href="https://linked.example/" rel="noopener">Live demo</a>' in linked
    assert "Source code" not in plain
    assert "Live demo" not in plain


def test_cards_and_pages_say_employment_or_personal(make_client: ClientFactory) -> None:
    """A project with an employer is labelled employment work; one without, personal."""
    work = project_file("Work", extra="employer: Acme Ltd\n")
    client = make_client({"work.md": work, "own.md": project_file("Own")})

    listing = html(client, "/projects")
    work_page = html(client, "/projects/work")
    own_page = html(client, "/projects/own")

    employment = '<p class="project-context project-context-employment">Employment · Acme Ltd</p>'
    personal = '<p class="project-context project-context-personal">Personal project</p>'
    assert employment in listing
    assert personal in listing
    assert employment in work_page
    assert personal in own_page


def test_shipped_projects_are_labelled(client: FlaskClient) -> None:
    """The real projects: this site and the quiz app are personal, the client work is employment."""
    listing = html(client, "/projects")
    home = html(client, "/")

    assert listing.count("Employment · Catch Digital (now GAIN Ltd)") == 3
    assert listing.count("Personal project") == 2
    # The featured projects on the home page carry the same labels.
    assert "Personal project" in home
    assert "Employment · Catch Digital (now GAIN Ltd)" in home


def test_empty_portfolio(tmp_path: Path, database_url: str, database: Database) -> None:
    """With no project files, the page says so instead of showing an empty list."""
    (tmp_path / "cv.yaml").write_text(
        "profile: {name: A, headline: B, summary: C}\n", encoding="utf-8"
    )
    settings = Settings(
        environment=Environment.TESTING,
        secret_key="test",
        database_url=database_url,
        content_dir=tmp_path,
    )
    client = create_app(settings, database=database).test_client()

    assert "No projects yet." in html(client, "/projects")


# --- the project page ---------------------------------------------------------


def test_project_page(make_client: ClientFactory) -> None:
    """The page has the title, summary, page title and a link back to the list."""
    page = html(make_client({"thing.md": project_file("Thing")}), "/projects/thing")

    assert "<title>Thing · Walid Ibrahim</title>" in page
    assert '<meta name="description" content="Does a thing.">' in page
    assert '<p class="lead">Does a thing.</p>' in page
    assert 'href="/projects"><span aria-hidden="true">← </span>All projects</a>' in page


@pytest.mark.parametrize("path", ["/projects/missing", "/projects/Thing", "/projects/"])
def test_unknown_project_is_404(make_client: ClientFactory, path: str) -> None:
    """A slug with no matching file shows the custom 404 page."""
    response = make_client({"thing.md": project_file("Thing")}).get(path)

    assert response.status_code == 404
    assert "Page not found" in response.get_data(as_text=True)


def test_titles_are_escaped(make_client: ClientFactory) -> None:
    """HTML in a project's title is shown as text."""
    page = html(make_client({"x.md": project_file("<b>Bold</b>")}), "/projects")

    assert "<b>Bold</b>" not in page
    assert "&lt;b&gt;Bold&lt;/b&gt;" in page


# --- navigation and the shipped content ---------------------------------------


@pytest.mark.parametrize("path", ["/projects", "/projects/career-hub"])
def test_projects_is_current_in_the_navigation(client: FlaskClient, path: str) -> None:
    """The Projects link is marked current on the list and on each project page."""
    page = html(client, path)

    assert 'href="/projects" aria-current="page">Projects</a>' in page


def test_shipped_projects_render(client: FlaskClient) -> None:
    """Every project file in the repository renders without errors."""
    listing = html(client, "/projects")

    assert "Career hub" in listing
    assert "Career hub" in html(client, "/projects/career-hub")
