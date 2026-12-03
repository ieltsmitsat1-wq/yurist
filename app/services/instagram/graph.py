"""Helpers for choosing the Meta Graph API host for the configured access token."""

from app.core.config import settings

FACEBOOK_GRAPH_HOST = "https://graph.facebook.com"
INSTAGRAM_GRAPH_HOST = "https://graph.instagram.com"


def uses_instagram_login_token(token: str | None = None) -> bool:
    """Return True for Instagram Login user tokens (prefix "IG"), served by graph.instagram.com."""
    value = settings.INSTAGRAM_ACCESS_TOKEN if token is None else token
    return value.strip().startswith("IG")


def graph_base_url(token: str | None = None) -> str:
    """Return the Graph API host that accepts the configured access token."""
    return INSTAGRAM_GRAPH_HOST if uses_instagram_login_token(token) else FACEBOOK_GRAPH_HOST
