"""The CV page, rendered from content files."""

from pathlib import Path

import pytest
from flask.testing import FlaskClient

from career_hub import create_app
from career_hub.config import Environment, Settings
from career_hub.content import format_year_month
from career_hub.db import Database
from tests.test_content import write_content

FULL_CV = """\
profile:
  name: Ada Example
  headline: Backend developer · Python
  location: Leeds, UK
  summary: Builds **reliable** systems.
experience:
  - title: Senior Developer
    organisation: Current Co
    location: Remote
    start: 2023-07
    highlights: [Led the move to Python]
    projects:
      - name: Payments platform
        highlights:
          - "**Cut costs by 10%** with a new <b>queue</b>"
  - title: Developer
    organisation: Example Ltd
    start: 2020-01
    end: 2023-06
skills:
  - name: Languages
    skills: [Python, SQL]
certifications:
  - name: Cloud Cert
    issuer: Cloud Co
    status: in progress
  - name: Python Cert
    issuer: Py Co
    status: earned
    year: 2026
    url: https://verify.example/cert/123
education:
  - qualification: BSc Computing
    institution: Example University
    year: 2017
links:
  - label: GitHub
    url: https://github.com/example
"""

# Only the required parts: every optional section is empty.
MINIMAL_CV = """\
profile:
  name: Ada Example
  headline: Backend developer
  summary: Short summary.
"""


def _client_with_cv(tmp_path: Path, cv: str, database_url: str, database: Database) -> FlaskClient:
    """A test client for an app that loads `cv` from a temporary content folder."""
    write_content(tmp_path, cv=cv)
    settings = Settings(
        environment=Environment.TESTING,
        secret_key="test",
        database_url=database_url,
        content_dir=tmp_path,
    )
    return create_app(settings, database=database).test_client()


@pytest.fixture
def cv_html(tmp_path: Path, database_url: str, database: Database) -> str:
    """The CV page's HTML for FULL_CV."""
    response = _client_with_cv(tmp_path, FULL_CV, database_url, database).get("/cv")
    assert response.status_code == 200
    return response.get_data(as_text=True)


# --- the done-when check: the page renders from content ---------------------


def test_shipped_cv_renders(client: FlaskClient) -> None:
    """The real content/cv.yaml renders without errors."""
    response = client.get("/cv")

    assert response.status_code == 200
    assert "<title>CV · Walid Ibrahim</title>" in response.get_data(as_text=True)


def test_profile_and_links(cv_html: str) -> None:
    """Name, headline, location and links come from the profile."""
    assert "<h1>Ada Example</h1>" in cv_html
    assert "Backend developer · Python" in cv_html
    assert "Leeds, UK" in cv_html
    assert '<a href="https://github.com/example" rel="me noopener">GitHub</a>' in cv_html


def test_summary_is_rendered_as_markdown(cv_html: str) -> None:
    """**bold** in the summary becomes <strong>."""
    assert "Builds <strong>reliable</strong> systems." in cv_html


def test_experience_dates(cv_html: str) -> None:
    """Dates show as month and year, with machine-readable <time> tags."""
    assert '<time datetime="2020-01">Jan 2020</time>' in cv_html
    assert '<time datetime="2023-06">Jun 2023</time>' in cv_html


def test_current_role_shows_present(cv_html: str) -> None:
    """A role without an end date is shown as ongoing, with its location and highlights."""
    current = cv_html.split("Current Co")[1].split("</li>")[0]

    assert "present" in current
    assert "Remote" in current
    assert "Led the move to Python" in cv_html


def test_skills_certifications_and_education(cv_html: str) -> None:
    """The remaining sections list their entries."""
    assert "<dd>Python, SQL</dd>" in cv_html
    assert 'class="badge badge-in-progress">in progress</span>' in cv_html
    assert "Py Co · 2026" in cv_html
    assert "BSc Computing" in cv_html
    assert "Example University · 2017" in cv_html


def test_earned_certifications_have_no_badge(cv_html: str) -> None:
    """Only certifications still in progress (or planned) get a status badge."""
    python_cert = cv_html.split("Python Cert")[1].split("</li>")[0]

    assert "badge" not in python_cert


def test_empty_sections_are_hidden(tmp_path: Path, database_url: str, database: Database) -> None:
    """Sections without entries don't show an empty heading."""
    html = (
        _client_with_cv(tmp_path, MINIMAL_CV, database_url, database)
        .get("/cv")
        .get_data(as_text=True)
    )

    for heading in ("Experience", "Skills", "Certifications", "Education"):
        assert f">{heading}</h2>" not in html
    assert "<h1>Ada Example</h1>" in html


def test_content_is_escaped(tmp_path: Path, database_url: str, database: Database) -> None:
    """HTML typed into content is shown as text, never run."""
    cv = MINIMAL_CV.replace("headline: Backend developer", "headline: <script>alert(1)</script>")
    html = _client_with_cv(tmp_path, cv, database_url, database).get("/cv").get_data(as_text=True)

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_cv_is_in_the_navigation(client: FlaskClient) -> None:
    """The navigation links to the CV and marks it as the current page."""
    html = client.get("/cv").get_data(as_text=True)

    assert 'href="/cv"\n                 aria-current="page">CV</a>' in html


@pytest.mark.parametrize(
    ("value", "expected"),
    [("2024-03", "Mar 2024"), ("2019-12", "Dec 2019"), ("2020-01", "Jan 2020")],
)
def test_format_year_month(value: str, expected: str) -> None:
    """YYYY-MM becomes a short month name and the year."""
    assert format_year_month(value) == expected


def test_role_projects_group_highlights(cv_html: str) -> None:
    """Highlights grouped by project appear under the project's name."""
    assert '<h4 class="cv-role-project">Payments platform</h4>' in cv_html


def test_highlights_render_inline_markdown_safely(cv_html: str) -> None:
    """**bold** becomes <strong>, while HTML typed into a highlight stays escaped."""
    assert (
        "<li><strong>Cut costs by 10%</strong> with a new &lt;b&gt;queue&lt;/b&gt;</li>" in cv_html
    )


def test_certification_links_to_its_verification_page(cv_html: str) -> None:
    """A certification with a url links its name there; one without stays plain text."""
    assert (
        '<strong><a href="https://verify.example/cert/123" rel="noopener">Python Cert</a></strong>'
        in cv_html
    )
    assert "<strong>Cloud Cert</strong>" in cv_html
