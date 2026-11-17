"""Personal career hub: recruiter booking, job tracker and DVA-C03 flashcards."""

from importlib.metadata import version

from career_hub.app import create_app

__version__: str = version("career-hub")

__all__ = ["__version__", "create_app"]
