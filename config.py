"""Configuration settings for the Kalshi Whale Tracker."""

import os
from dataclasses import dataclass, field
from typing import Optional, List, Dict

CATEGORY_ENV_KEYS = {
    "Elections & Politics": "WEBHOOK_ELECTIONS_AND_POLITICS",
    "Government & Policy": "WEBHOOK_GOVERNMENT_AND_POLICY",
    "Macroeconomics & Labor": "WEBHOOK_MACROECONOMICS_AND_LABOR",
    "Corporate & Finance": "WEBHOOK_CORPORATE_AND_FINANCE",
    "Product & Tech Releases": "WEBHOOK_PRODUCT_AND_TECH_RELEASES",
    "Entertainment & Pop Culture": "WEBHOOK_ENTERTAINMENT_AND_POP_CULTURE",
    "Search & Internet Trends": "WEBHOOK_SEARCH_AND_INTERNET_TRENDS",
    "Legal & Investigations": "WEBHOOK_LEGAL_AND_INVESTIGATIONS",
    "Crypto & Digital Assets": "WEBHOOK_CRYPTO_AND_DIGITAL_ASSETS",
    "Other": "WEBHOOK_OTHER",
}


def _load_category_webhooks() -> Dict[str, str]:
    mapping = {}
    for category, env_key in CATEGORY_ENV_KEYS.items():
        url = os.getenv(env_key)
        if url:
            mapping[category] = url
    return mapping

@dataclass
class WhaleTrackerConfig:
    """Configuration for whale tracking parameters."""
    
    # Large order thresholds (VERY STRICT - only massive whales)
    large_order_absolute_threshold: int = 2000  # Minimum contract count (was 500)
    whale_order_threshold: int = 10000  # Massive order threshold (was 2000)
    large_order_relative_threshold: float = 0.30  # 30% of 24h volume (was 20%)
    whale_relative_threshold: float = 0.60  # 60%+ of volume = whale (was 50%)
    
    # Dollar value thresholds
    min_dollar_value: float = 500.0  # Minimum $500 notional value (was $100)
    whale_dollar_value: float = 5000.0  # $5000+ = serious money (was $1000)
    
    # Alert thresholds (VERY STRICT)
    suspicious_score_threshold: float = 0.75  # Score above this triggers alert (was 0.75)
    
    # Market context thresholds
    low_liquidity_threshold: float = 5000.0  # Markets with < $5k liquidity
    new_market_hours: int = 0  # Markets opened < 48 hours ago
    
    # Price impact thresholds
    high_price_premium_threshold: float = 0.10  # Paying 10%+ above mid
    extreme_price_threshold: float = 0.05  # Trading at < 5% or > 95%
    
    # Monitoring settings
    polling_interval_seconds: int = 60  # How often to poll markets
    
    # Market filters
    market_status_filter: Optional[str] = "active"  # Only monitor active markets (None = all statuses)
    excluded_categories: List[str] = field(default_factory=lambda: ["sports", "climate", "weather"])
    excluded_ticker_prefixes: List[str] = field(default_factory=lambda: [
        "KXMVENFLSINGLEGAME", "KXMVENFLMULTIGAMEEXTENDED", "KXMVENFLMULTIGAME",
        "KXMVENFL", "KXNFL", "KXNBA", "KXMLB", "KXNHL", "KXUCL", "KXUCLGOAL",
        "KXSPORT", "KXGOLF", "KXSOCCER", "KXATPMATCH", "KXNCAAMBGAME", "KXPGATOUR", "KXINXU"
    ])
    excluded_title_keywords: List[str] = field(default_factory=lambda: [
        "climate", "temperature", "rain", "snow", "hurricane", "storm",
        "heat wave", "heatwave", "cold wave", "blizzard", "precipitation",
        "weather", "tornado"
    ])
    
    # Data storage
    database_path: str = "data/market_history.db"
    alert_log_path: str = "data/alerts.log"
    discord_webhook_url: Optional[str] = field(default_factory=lambda: os.getenv("DISCORD_WEBHOOK_URL"))
    category_webhooks: Dict[str, str] = field(default_factory=_load_category_webhooks)
