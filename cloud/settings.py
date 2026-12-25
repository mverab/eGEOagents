"""App settings, read from the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping, Optional


@dataclass(frozen=True)
class Settings:
    db_path: str = "egeo-cloud.sqlite3"
    base_url: str = "http://localhost:8000"
    app_name: str = "E-GEO Cloud"
    mailer: str = "console"  # "console" (development) or "smtp"
    mail_from: str = "E-GEO Cloud <no-reply@localhost>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)
    stripe_secret_key: str = field(default="", repr=False)
    stripe_webhook_secret: str = field(default="", repr=False)
    stripe_price_id: str = ""  # the monthly price
    # Optional yearly price of the same plan. Set, the billing page offers monthly or yearly.
    stripe_price_id_yearly: str = ""
    # Links to the operator's terms of service and privacy policy, shown in the footer and on
    # sign-in. Empty hides them (a self-hosted instance for one team needs none).
    terms_url: str = ""
    privacy_url: str = ""
    # The whole environment, for engine keys (cloud.engines.build_engines).
    env: Mapping[str, str] = field(default_factory=dict, repr=False, compare=False)

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def billing_enabled(self) -> bool:
        """Billing is on only when every Stripe setting is present (self-hosting otherwise)."""
        return bool(self.stripe_secret_key and self.stripe_webhook_secret and self.stripe_price_id)

    def url(self, path: str) -> str:
        return self.base_url.rstrip("/") + path

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "Settings":
        env = dict(os.environ if env is None else env)
        get = env.get
        return cls(
            db_path=get("EGEO_CLOUD_DB", cls.db_path),
            base_url=get("EGEO_CLOUD_BASE_URL", cls.base_url),
            app_name=get("EGEO_CLOUD_APP_NAME", cls.app_name),
            mailer=get("EGEO_CLOUD_MAILER", cls.mailer),
            mail_from=get("EGEO_CLOUD_MAIL_FROM", cls.mail_from),
            smtp_host=get("EGEO_CLOUD_SMTP_HOST", ""),
            smtp_port=int(get("EGEO_CLOUD_SMTP_PORT", "587") or 587),
            smtp_user=get("EGEO_CLOUD_SMTP_USER", ""),
            smtp_password=get("EGEO_CLOUD_SMTP_PASSWORD", ""),
            stripe_secret_key=get("STRIPE_SECRET_KEY", ""),
            stripe_webhook_secret=get("STRIPE_WEBHOOK_SECRET", ""),
            stripe_price_id=get("STRIPE_PRICE_ID", ""),
            stripe_price_id_yearly=get("STRIPE_PRICE_ID_YEARLY", ""),
            terms_url=get("EGEO_CLOUD_TERMS_URL", ""),
            privacy_url=get("EGEO_CLOUD_PRIVACY_URL", ""),
            env=env,
        )
