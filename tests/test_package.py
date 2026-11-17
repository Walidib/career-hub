"""The installed package itself."""

from importlib.metadata import version

import career_hub


def test_version_matches_installed_metadata() -> None:
    """career_hub.__version__ comes from the installed package metadata."""
    assert career_hub.__version__ == version("career-hub")
