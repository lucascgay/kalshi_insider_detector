"""Detection modules for whale and insider trading detection."""

from .whale_detector import WhaleDetector
from .market_analyzer import MarketAnalyzer
from .trade_analyzer import TradeAnalyzer

__all__ = ['WhaleDetector', 'MarketAnalyzer', 'TradeAnalyzer']

