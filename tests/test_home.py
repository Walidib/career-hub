"""The home page: introduction, key facts, featured projects, now, and contact links."""

import re
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from career_hub import create_app
from career_hub.config import Environment, Settings
from career_hub.content import ContentError, load_content
from career_hub.db import Database
from tests.test_content import VALID_PROJECT, write_content

HOME_CV = """\
profile:
  name: Ada Example
  headline: Backend developer · PHP
  home_headline: Backend developer, now in Python.
  summary: CV summary.
  intro: Hello, I build [things](/projects).
  key_facts:
    - value: +5%
      label: conversion
    - value: "3"
      label: developers led
  currently:
    - Learning **Flask**.
links:
  - label: LinkedIn
    url: https://linkedin.example/ada
  - label: GitHub
    url: https://github.com/ada
"""

MINIMAL_CV = """\
profile:
  name: Ada Example
  headline: Backend developer
  summary: CV summary.
"""

FEATURED = VALID_PROJECT.replace("Example project", "Star project").replace(
    "order: 2", "order: 2\nfeatured: true"
)
NOT_FEATURED = VALID_PROJECT.replace("Example project", "Quiet project")


def home_html(tmp_path: Path, database_url: str, database: Database, cv: str) -> str:
    """The home page's HTML for an app loading `cv` and two projects (one featured)."""
    write_content(tmp_path, cv=cv, projects={"star.md": FEATURED, "quiet.md": NOT_FEATURED})
    settings = Settings(
        environment=Environment.TESTING,
        secret_key="test",
        database_url=database_url,
        content_dir=tmp_path,
    )
    response = create_app(settings, database=database).test_client().get("/")
    assert response.status_code == 200
    return response.get_data(as_text=True)


@pytest.fixture
def page(tmp_path: Path, database_url: str, database: Database) -> str:
    """The home page for HOME_CV."""
    return home_html(tmp_path, database_url, database, HOME_CV)


def test_hero_uses_the_home_headline_and_intro(page: str) -> None:
    """The lead line is home_headline, and the intro is rendered from Markdown."""
    assert '<p class="lead">Backend developer, now in Python.</p>' in page
    assert 'Hello, I build <a href="/projects">things</a>.' in page


def test_hero_calls_to_action(page: str) -> None:
    """Booking a call is the main action; the CV and projects are secondary."""
    assert '<a class="button" href="/book/">Book a call</a>' in page
    assert '<a class="button button-secondary" href="/cv">Read my CV</a>' in page
    assert 'href="/projects">See my projects</a>' in page


def test_key_facts(page: str) -> None:
    """Each fact's value and label appear as a pair."""
    assert "<dt>conversion</dt>" in page
    assert "<dd>+5%</dd>" in page
    assert "<dd>3</dd>" in page


def test_only_featured_projects_are_shown(page: str) -> None:
    """Projects with featured: true appear; others don't."""
    assert 'href="/projects/star">Star project</a>' in page
    assert "Quiet project" not in page


def test_currently_list_renders_inline_markdown(page: str) -> None:
    """The "now" items support **bold** and links."""
    assert "<li>Learning <strong>Flask</strong>.</li>" in page


def test_contact_links_read_as_a_sentence(page: str) -> None:
    """Two links are joined with "or"."""
    assert (
        '<a href="https://linkedin.example/ada" rel="me noopener">LinkedIn</a> or '
        '<a href="https://github.com/ada" rel="me noopener">GitHub</a>,'
    ) in page
    assert 'or <a href="/book/">book a call</a> at a time that suits you.' in page


def test_empty_sections_are_hidden(tmp_path: Path, database_url: str, database: Database) -> None:
    """With only the required profile fields, optional sections don't appear."""
    page = home_html(tmp_path, database_url, database, MINIMAL_CV)

    assert '<p class="lead">Backend developer</p>' in page  # falls back to headline
    for heading in ("Key facts", "What I'm doing now", "Get in touch"):
        assert f">{heading}</h2>" not in page


def test_shipped_home_page_renders(client: FlaskClient) -> None:
    """The real content renders, with key facts and featured projects."""
    page = client.get("/").get_data(as_text=True)

    # The name and the statement share the page's one <h1>.
    assert page.count("<h1") == 1
    assert '<span class="hero-name">Walid Ibrahim</span>' in page
    # The statement's wording lives in cv.yaml, so only check it's there.
    assert re.search(r'<span class="hero-statement">[^<]+</span>', page)
    assert 'class="key-facts"' in page
    assert ">Featured projects</h2>" in page


@pytest.mark.parametrize(
    ("facts", "problem"),
    [
        ("    - {value: a value far too long, label: x}\n", "key_facts.0.value"),
        ("".join(f"    - {{value: '{n}', label: x}}\n" for n in range(6)), "key_facts"),
    ],
)
def test_key_facts_are_validated(tmp_path: Path, facts: str, problem: str) -> None:
    """Values must be short, and there can be at most five facts."""
    cv = MINIMAL_CV + "  key_facts:\n" + facts
    write_content(tmp_path, cv=cv)

    with pytest.raises(ContentError, match=problem):
        load_content(tmp_path)
