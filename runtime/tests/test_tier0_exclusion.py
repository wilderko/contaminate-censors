"""Structural verification of the `never-tier-zero` guardrail."""

from __future__ import annotations

import pytest

from notme.adapters import ADAPTER_REGISTRY, build_adapter
from notme.config import AccountConfig
from notme.models import ChannelTier, InboundMessage, MessageKind
from notme.standard import NotMeStandard, TierZeroForbiddenError


@pytest.mark.parametrize("platform", ["signal", "Signal", "signal-cli", "simplex", "SimpleX", "threema", "Threema"])
def test_standard_rejects_tier_zero_platforms(standard: NotMeStandard, platform: str) -> None:
    with pytest.raises(TierZeroForbiddenError):
        standard.assert_not_tier_zero(platform)


@pytest.mark.parametrize("platform", ["signal", "simplex", "threema", "signal_dm"])
def test_account_config_rejects_tier_zero(platform: str) -> None:
    with pytest.raises(TierZeroForbiddenError):
        AccountConfig(id="bad", name="Forbidden", platform=platform)


def test_channel_tier_enum_excludes_tier_zero() -> None:
    assert 0 not in [int(t) for t in ChannelTier]


def test_adapter_registry_contains_no_tier_zero() -> None:
    for key in ADAPTER_REGISTRY:
        for banned in ("signal", "simplex", "threema"):
            assert banned not in key.lower()


def test_guardrail_rejects_tier_zero_inbound(guardrails, sample_config) -> None:
    acc = sample_config.accounts[0]
    msg = InboundMessage(
        account_id="x-personal",
        platform="signal",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.DM,
        external_id="m1",
        thread_id="t1",
        author_id="u1",
        text="hello",
    )
    with pytest.raises(TierZeroForbiddenError):
        guardrails.check_inbound(msg, acc)


def test_build_adapter_rejects_tier_zero(db, standard) -> None:
    # Construct bypassing pydantic validator to prove second defense layer holds
    acc = AccountConfig.model_construct(id="x", name="x", platform="signal", tier=ChannelTier.TIER_2_READ)
    with pytest.raises(TierZeroForbiddenError):
        build_adapter(acc, db, standard)
