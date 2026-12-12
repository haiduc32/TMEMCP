"""Configuration passed by the MCP host through the process environment."""

from dataclasses import dataclass, field
import os
import re


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    secret: str = field(repr=False)
    country: str
    currency: str
    language: str = "en"

    @classmethod
    def from_env(cls) -> "Settings":
        required = ("TME_APP_TOKEN", "TME_APP_SECRET", "TME_APP_COUNTRY", "TME_APP_CURRENCY")
        missing = [key for key in required if not os.environ.get(key, "").strip()]
        if missing:
            raise ValueError(f"Missing required settings: {', '.join(missing)}")
        country = os.environ["TME_APP_COUNTRY"].strip().upper()
        currency = os.environ["TME_APP_CURRENCY"].strip().upper()
        language = os.environ.get("TME_APP_LANGUAGE", "en").strip().lower()
        if not re.fullmatch(r"[A-Z]{2}", country):
            raise ValueError("TME_APP_COUNTRY must be a two-letter country code")
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("TME_APP_CURRENCY must be a three-letter currency code")
        if not re.fullmatch(r"[a-z]{2}(?:-[a-z]{2})?", language):
            raise ValueError("TME_APP_LANGUAGE must be a language code, e.g. en")
        return cls(
            token=os.environ["TME_APP_TOKEN"].strip(),
            secret=os.environ["TME_APP_SECRET"].strip(),
            country=country,
            currency=currency,
            language=language,
        )
