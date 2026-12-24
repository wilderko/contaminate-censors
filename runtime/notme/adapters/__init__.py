"""Channel adapter factory (strictly Tier 2 + optional Tier 1 only)."""

from __future__ import annotations

from ..config import AccountConfig
from ..db import NotMeDB
from ..standard import NotMeStandard
from .base import BaseChannelAdapter
from .facebook_cdp import FacebookProfileCDPAdapter
from .linkedin_cdp import LinkedInCDPAdapter
from .matrix_bridge import MatrixBridgeAdapter
from .meta_graph import FacebookPageAdapter, InstagramGraphAdapter
from .nostr import NostrAdapter
from .postiz_loader import PostizCredentialLoader
from .socialcrabs_x import SocialCrabsXAdapter
from .wordpress_comments import WordPressCommentsAdapter
from .x_cookie_api import XCookieAPIAdapter

ADAPTER_REGISTRY: dict[str, type[BaseChannelAdapter]] = {
    "facebook_page": FacebookPageAdapter,
    "facebook_cdp": FacebookProfileCDPAdapter,
    "instagram": InstagramGraphAdapter,
    "matrix_meta": MatrixBridgeAdapter,
    "x_socialcrabs": SocialCrabsXAdapter,
    "x_cookie_api": XCookieAPIAdapter,
    "linkedin_cdp": LinkedInCDPAdapter,
    "nostr": NostrAdapter,
    "wordpress_comments": WordPressCommentsAdapter,
}


def build_adapter(
    account: AccountConfig,
    db: NotMeDB,
    standard: NotMeStandard,
    postiz: PostizCredentialLoader | None = None,
    runtime_settings: object | None = None,
) -> BaseChannelAdapter:
    """Instantiate the appropriate adapter after verifying Tier 0 exclusion."""
    standard.assert_not_tier_zero(account.platform)
    cls = ADAPTER_REGISTRY.get(account.platform)
    if cls is None:
        raise ValueError(
            f"Unsupported channel platform '{account.platform}'. "
            f"Supported: {', '.join(sorted(ADAPTER_REGISTRY))}"
        )
    if cls in (FacebookPageAdapter, InstagramGraphAdapter, NostrAdapter):
        adapter: BaseChannelAdapter = cls(account, db, standard, postiz=postiz)  # type: ignore[call-arg]
    else:
        adapter = cls(account, db, standard)
    adapter.runtime_settings = runtime_settings
    return adapter


__all__ = [
    "ADAPTER_REGISTRY",
    "BaseChannelAdapter",
    "FacebookPageAdapter",
    "FacebookProfileCDPAdapter",
    "InstagramGraphAdapter",
    "LinkedInCDPAdapter",
    "MatrixBridgeAdapter",
    "NostrAdapter",
    "PostizCredentialLoader",
    "SocialCrabsXAdapter",
    "WordPressCommentsAdapter",
    "XCookieAPIAdapter",
    "build_adapter",
]
