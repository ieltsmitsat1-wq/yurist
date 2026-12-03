"""Tests for Graph API host selection by token type."""

from app.services.instagram.graph import (
    FACEBOOK_GRAPH_HOST,
    INSTAGRAM_GRAPH_HOST,
    graph_base_url,
    uses_instagram_login_token,
)


def test_instagram_login_token_uses_instagram_host() -> None:
    assert uses_instagram_login_token("IGAAexample")
    assert graph_base_url("IGAAexample") == INSTAGRAM_GRAPH_HOST


def test_facebook_token_uses_facebook_host() -> None:
    assert not uses_instagram_login_token("EAAexample")
    assert graph_base_url("EAAexample") == FACEBOOK_GRAPH_HOST
    assert graph_base_url("") == FACEBOOK_GRAPH_HOST
