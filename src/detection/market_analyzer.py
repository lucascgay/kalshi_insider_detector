"""Market analysis module for calculating market statistics."""

from typing import Dict, List, Optional, Any
from src.data_storage import MarketHistoryDB


CATEGORY_KEYWORDS = [
    ("Elections & Politics", [
        'election', 'ballot', 'vote', 'primary', 'caucus', 'runoff', 'president',
        'governor', 'senate', 'house', 'congress', 'mayor', 'parliament', 'nominee',
        'district', 'seat', 'campaign', 'incumbent'
    ]),
    ("Government & Policy", [
        'shutdown', 'bill', 'legislation', 'act', 'policy', 'regulation', 'federal',
        'congressional', 'white house', 'supreme court', 'court', 'hearing', 'tariff',
        'treaty', 'sanction'
    ]),
    ("Macroeconomics & Labor", [
        'inflation', 'cpi', 'ppi', 'jobs report', 'unemployment', 'payrolls', 'gdp',
        'growth', 'recession', 'interest rate', 'fomc', 'fed', 'reserve'
    ]),
    ("Corporate & Finance", [
        'earnings', 'profit', 'revenue', 'stock', 'share', 'ipo', 'merger',
        'acquisition', 'buyback', 'dividend', 'guidance', 'sec filing', 'company'
    ]),
    ("Product & Tech Releases", [
        'launch', 'product', 'release', 'update', 'app', 'software', 'hardware',
        'iphone', 'android', 'tesla', 'ai', 'chip', 'device', 'feature', 'beta'
    ]),
    ("Entertainment & Pop Culture", [
        'oscars', 'emmys', 'grammy', 'golden globe', 'movie', 'film', 'tv', 'series',
        'album', 'song', 'music', 'celebrity', 'actor', 'actress', 'festival',
        'box office', 'netflix', 'award'
    ]),
    ("Search & Internet Trends", [
        'google', 'search', 'trend', 'trending', 'wikipedia', 'x.com', 'twitter',
        'tiktok', 'youtube', 'reddit', 'social media'
    ]),
    ("Legal & Investigations", [
        'lawsuit', 'vs.', 'v.', 'indictment', 'trial', 'jury', 'plea', 'conviction',
        'charges', 'investigation', 'sec', 'doj'
    ]),
    ("Crypto & Digital Assets", [
        'bitcoin', 'crypto', 'ethereum', 'token', 'nft', 'blockchain', 'defi',
        'stablecoin'
    ]),
]

CATEGORY_OVERRIDES = {
    'politics': "Elections & Politics",
    'elections': "Elections & Politics",
    'government': "Government & Policy",
    'policy': "Government & Policy",
    'economics': "Macroeconomics & Labor",
    'finance': "Corporate & Finance",
    'corporate': "Corporate & Finance",
    'entertainment': "Entertainment & Pop Culture",
    'pop culture': "Entertainment & Pop Culture",
    'music': "Entertainment & Pop Culture",
    'movies': "Entertainment & Pop Culture",
    'legal': "Legal & Investigations",
    'technology': "Product & Tech Releases",
    'tech': "Product & Tech Releases",
    'crypto': "Crypto & Digital Assets",
}


class MarketAnalyzer:
    """Analyzes markets and calculates statistics."""
    
    def __init__(self, db: MarketHistoryDB, config):
        """Initialize the market analyzer.
        
        Args:
            db: MarketHistoryDB instance for data storage
            config: WhaleTrackerConfig instance
        """
        self.db = db
        self.config = config
    
    def calculate_insider_likelihood_score(self, market_data: Dict[str, Any]) -> float:
        """Calculate likelihood that this market could have insider information.
        
        STRICTER: Only markets with clear insider potential score high.
        No more baseline scores for everything.
        
        Args:
            market_data: Dictionary containing market information
            
        Returns:
            Float between 0.0 and 1.0 indicating insider information likelihood
        """
        title = market_data.get('title', '').lower()
        subtitle = market_data.get('subtitle', '').lower()
        full_text = f"{title} {subtitle}"
        
        score = 0.0
        
        # CRITICAL: Awards, announcements, corporate decisions = HIGH insider potential
        critical_keywords = [
            'award', 'awards', 'nomination', 'winner', 'win',  # Awards ceremonies
            'announcement', 'announce',  # Corporate announcements
            'decision', 'ruling', 'verdict',  # Legal/regulatory decisions
            'earnings', 'profit', 'revenue',  # Financial results
            'merge', 'acquisition', 'deal',  # M&A activity
            'feature', 'product', 'launch',  # Product releases
        ]
        if any(keyword in full_text for keyword in critical_keywords):
            score = max(score, 0.8)
        
        # HIGH: Time-sensitive events with insider knowledge potential
        high_keywords = [
            'speech', 'press conference', 'testimony',
            'release', 'releasing', 'debut',
            'unveil', 'reveal',
            'leak', 'scandal', 'investigation'
        ]
        if any(keyword in full_text for keyword in high_keywords):
            score = max(score, 0.6)
        
        # MEDIUM: Political/government events
        medium_keywords = [
            'election', 'vote', 'poll', 'senate', 'congress',
            'president', 'governor', 'legislation', 'bill'
        ]
        if score < 0.6 and any(keyword in full_text for keyword in medium_keywords):
            score = max(score, 0.4)
        
        # LOW SIGNAL categories (should be ignored mostly)
        # Sports, weather, generic forecasts = NOT insider trading territory
        low_signal_keywords = [
            'weather', 'temperature', 'rain', 'snow', 'temp'
            'sports', 'game', 'match', 'score',
            'price of', 'stock price', 'market will'  # Public market predictions
        ]
        if any(keyword in full_text for keyword in low_signal_keywords):
            score = max(0.0, score - 0.3)  # Reduce score for these
        
        # NO baseline score - if no keywords match, score stays at 0.0
        # This is KEY to reducing false positives
        
        return max(0.0, min(1.0, score))
    
    def get_market_statistics(self, ticker: str) -> Dict[str, Any]:
        """Get or calculate statistics for a market.
        
        Args:
            ticker: Market ticker symbol
            
        Returns:
            Dictionary with market statistics
        """
        # Try to get cached stats
        stats = self.db.get_market_stats(ticker)
        
        if not stats:
            # Calculate and store stats
            stats = self.db.calculate_market_stats(ticker)
        
        return stats or {'avg_trade_size': 0, 'total_trades': 0, 'unique_trade_ids': 0}
    
    def filter_active_markets(self, markets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter markets based on status only.
        
        Args:
            markets: List of market dictionaries
            
        Returns:
            Filtered list of markets (status filter only)
        """
        filtered = []
        skipped_status = 0
        
        for market in markets:
            # Status filter (if configured)
            if self.config.market_status_filter:
                market_status = market.get('status', '').lower()
                filter_status = self.config.market_status_filter.lower()
                if market_status != filter_status:
                    skipped_status += 1
                    continue
            
            filtered.append(market)
        
        return filtered

    def categorize_market(self, market_data: Dict[str, Any]) -> str:
        """Assign a human-readable category for an alert."""
        raw_category = (market_data.get('category') or '').strip().lower()
        if raw_category:
            for key, label in CATEGORY_OVERRIDES.items():
                if raw_category == key or raw_category.startswith(key):
                    return label
        
        text_fields = [
            market_data.get('title', ''),
            market_data.get('subtitle', ''),
            market_data.get('event_title', ''),
            market_data.get('series_title', ''),
        ]
        text = " ".join(tf for tf in text_fields if tf).lower()
        
        for label, keywords in CATEGORY_KEYWORDS:
            if any(keyword in text for keyword in keywords):
                return label
        
        return "Other"
