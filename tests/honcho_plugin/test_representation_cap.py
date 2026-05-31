"""Tests for the Honcho representation-token cap (context bloat fix).

Covers:
- representationTokens parsing: default applies when unset, host > root
  precedence, explicit 0/negative means uncapped (None).
- The cap is passed through to peer.context(tokens=...) on the prefetch path
  so the representation is truncated server-side, while cards/summary are not
  affected by it.
"""

from plugins.memory.honcho.client import (
    HonchoClientConfig,
    _parse_representation_tokens,
)
from plugins.memory.honcho.session import HonchoSessionManager
from unittest.mock import MagicMock

_DEFAULT = HonchoClientConfig.__dataclass_fields__["representation_tokens"].default


class TestParseRepresentationTokens:
    def test_unset_returns_default(self):
        assert _parse_representation_tokens(None, None, default=1500) == 1500

    def test_host_wins_over_root(self):
        assert _parse_representation_tokens(2000, 800, default=1500) == 2000

    def test_root_used_when_host_unset(self):
        assert _parse_representation_tokens(None, 800, default=1500) == 800

    def test_explicit_zero_means_uncapped(self):
        assert _parse_representation_tokens(0, None, default=1500) is None

    def test_negative_means_uncapped(self):
        assert _parse_representation_tokens(-1, None, default=1500) is None

    def test_garbage_falls_through_to_default(self):
        assert _parse_representation_tokens("nan", None, default=1500) == 1500

    def test_string_int_parsed(self):
        assert _parse_representation_tokens("2200", None, default=1500) == 2200


class TestDataclassDefault:
    def test_representation_tokens_has_bounded_default(self):
        """The default must be a bounded positive int, not None — an unset
        install must not inject an uncapped representation."""
        cfg = HonchoClientConfig()
        assert isinstance(cfg.representation_tokens, int)
        assert cfg.representation_tokens > 0


class TestCapThreadedToPeerContext:
    def _peer_returning(self, representation: str, card):
        peer = MagicMock()
        ctx = MagicMock()
        ctx.representation = representation
        ctx.peer_card = card
        peer.context.return_value = ctx
        return peer

    def test_cap_passed_as_tokens_kwarg(self):
        """A set representation_tokens must reach peer.context(tokens=...)."""
        mgr = HonchoSessionManager()
        mgr._config = HonchoClientConfig(representation_tokens=1500)
        peer = self._peer_returning("rep text", ["Name: X"])
        mgr._get_or_create_peer = MagicMock(return_value=peer)

        out = mgr._fetch_peer_context("peer-1", target="peer-1")

        assert out["representation"] == "rep text"
        _, kwargs = peer.context.call_args
        assert kwargs.get("tokens") == 1500

    def test_uncapped_omits_tokens_kwarg(self):
        """representation_tokens=None must NOT pass tokens= (uncapped)."""
        mgr = HonchoSessionManager()
        mgr._config = HonchoClientConfig(representation_tokens=None)
        peer = self._peer_returning("rep text", ["Name: X"])
        mgr._get_or_create_peer = MagicMock(return_value=peer)

        mgr._fetch_peer_context("peer-1", target="peer-1")

        _, kwargs = peer.context.call_args
        assert "tokens" not in kwargs

    def test_card_unaffected_by_cap(self):
        """The peer card comes back whole regardless of the representation cap."""
        mgr = HonchoSessionManager()
        mgr._config = HonchoClientConfig(representation_tokens=50)
        peer = self._peer_returning("rep", ["Name: X", "Role: dev", "Pref: dark"])
        mgr._get_or_create_peer = MagicMock(return_value=peer)

        out = mgr._fetch_peer_context("peer-1", target="peer-1")

        assert out["card"] == ["Name: X", "Role: dev", "Pref: dark"]
