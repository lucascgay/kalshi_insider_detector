"""Whale detector module implementing heuristic scoring algorithm."""

from typing import Dict, List, Optional, Any, Tuple
from src.detection.market_analyzer import MarketAnalyzer
from src.detection.trade_analyzer import TradeAnalyzer
from src.data_storage import MarketHistoryDB

class WhaleDetector:
    """Detects potentially suspicious trading activity using heuristic scoring."""
    
    def __init__(self, db: MarketHistoryDB, config):
        """Initialize the whale detector.
        
        Args:
            db: MarketHistoryDB instance for data storage
            config: WhaleTrackerConfig instance
        """
        self.db = db
        self.config = config
        self.market_analyzer = MarketAnalyzer(db, config)
        self.trade_analyzer = TradeAnalyzer(db, config)
    
    def _normalize_price_value(self, value: Optional[Any]) -> Optional[float]:
        """Convert various price formats (ints, cents, strings) into dollar floats."""
        if value is None:
            return None
        try:
            if isinstance(value, str):
                value = value.strip()
                if not value:
                    return None
                value = float(value)
            else:
                value = float(value)
        except (TypeError, ValueError):
            return None
        if value > 1.0 and value <= 100.0:
            value = value / 100.0
        return max(0.0, min(1.0, value))
    
    def _get_trade_prices(self, trade_data: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
        """Extract YES and NO prices (in dollars) from trade payload."""
        yes_candidates = [
            trade_data.get('price'),
            trade_data.get('yes_price_dollars'),
            trade_data.get('yes_price'),
        ]
        no_candidates = [
            trade_data.get('no_price_dollars'),
            trade_data.get('no_price'),
        ]
        
        yes_price = None
        for candidate in yes_candidates:
            yes_price = self._normalize_price_value(candidate)
            if yes_price is not None:
                break
        
        no_price = None
        for candidate in no_candidates:
            no_price = self._normalize_price_value(candidate)
            if no_price is not None:
                break
        
        if yes_price is None and no_price is not None:
            yes_price = 1.0 - no_price
        if no_price is None and yes_price is not None:
            no_price = 1.0 - yes_price
        
        return yes_price, no_price
    
    def analyze_trade(
        self,
        trade_data: Dict[str, Any],
        market_data: Dict[str, Any],
        all_trades: Optional[List[Dict[str, Any]]] = None,
        store_trade: bool = True,
        update_market: bool = True,
    ) -> Dict[str, Any]:
        """Analyze a trade and calculate suspicious score.
        
        Args:
            trade_data: Dictionary containing trade information
            market_data: Dictionary containing market information
            all_trades: Optional list of all recent trades for pattern detection
            
        Returns:
            Dictionary with analysis results including suspicious_score
        """
        ticker = trade_data.get('ticker') or market_data.get('ticker')
        if not ticker:
            return {'suspicious_score': 0.0, 'error': 'Missing ticker'}
        
        # Store trade in database (optional, for callers that already persisted)
        if store_trade:
            self.db.insert_trade(trade_data)
        
        # Update market data if requested (callers often do this once per market)
        if update_market:
            self.db.upsert_market(market_data)
        
        yes_price, no_price = self._get_trade_prices(trade_data)
        taker_side = (trade_data.get('taker_side') or 'unknown').lower()
        display_price = yes_price
        if taker_side == 'no' and no_price is not None:
            display_price = no_price
        elif yes_price is not None:
            display_price = yes_price
        else:
            display_price = trade_data.get('price')
        
        # Calculate ALL component scores
        order_size_score = self.trade_analyzer.calculate_order_size_score(trade_data, market_data)
        insider_likelihood_score = self.market_analyzer.calculate_insider_likelihood_score(market_data)
        volume_relative_score = self.trade_analyzer.calculate_volume_relative_score(trade_data, market_data)
        dollar_value_score = self.trade_analyzer.calculate_dollar_value_score(trade_data)
        price_conviction_score = self.trade_analyzer.calculate_price_conviction_score(trade_data, market_data)
        timing_score = self.trade_analyzer.calculate_timing_score(market_data)
        
        # NEW: Detect coordinated trading patterns (since we don't have user IDs)
        coordination_score = 0.0
        if all_trades:
            coordination_score = self.trade_analyzer.detect_coordinated_trading(all_trades, market_data)
        
        # MULTI-SIGNAL SCORING ALGORITHM
        # Core requirement: MUST have large order (absolute or relative)
        # Then layer on additional signals
        
        # Base score: Order size (absolute OR relative dominance)
        base_score = max(order_size_score, volume_relative_score)
        
        # If no large order, suspicious score = 0 (reject immediately)
        if base_score == 0.0:
            suspicious_score = 0.0
        else:
            # Multipliers for additional signals (boost the base score)
            insider_multiplier = 1.0 + (insider_likelihood_score * 0.5)  # Up to 1.5x boost
            timing_multiplier = 1.0 + (timing_score * 0.3)  # Up to 1.3x boost
            coordination_multiplier = 1.0 + (coordination_score * 0.3)  # Up to 1.3x boost for coordinated activity
            
            # Additive bonuses for conviction signals
            conviction_bonus = price_conviction_score * 0.15  # Up to +0.15
            dollar_bonus = dollar_value_score * 0.1  # Up to +0.10
            
            # Calculate final score
            suspicious_score = base_score * insider_multiplier * timing_multiplier * coordination_multiplier + conviction_bonus + dollar_bonus
            suspicious_score = min(1.0, suspicious_score)  # Cap at 1.0
        
        # Check if order is large
        is_large = self.trade_analyzer.is_large_order(trade_data, market_data)
        
        # Get the specific bet information
        subtitle = market_data.get('yes_sub_title' if taker_side == 'yes' else 'no_sub_title')
        if not subtitle:
            subtitle = market_data.get('subtitle', '')
        
        alert_category = self.market_analyzer.categorize_market(market_data)
        
        # Create a clear bet description
        bet_description = f"{taker_side.upper()}: {subtitle}" if subtitle else market_data.get('title', 'Unknown Market')
        
        return {
            'suspicious_score': suspicious_score,
            'order_size_score': order_size_score,
            'insider_likelihood_score': insider_likelihood_score,
            'volume_relative_score': volume_relative_score,
            'dollar_value_score': dollar_value_score,
            'price_conviction_score': price_conviction_score,
            'timing_score': timing_score,
            'coordination_score': coordination_score,  # NEW: Pattern-based detection
            'is_large_order': is_large,
            'ticker': ticker,
            'market_title': market_data.get('title', 'Unknown Market'),
            'alert_category': alert_category,
            'bet_description': bet_description,  # The specific bet taken
            'trade_id': trade_data.get('trade_id'),
            'order_size': trade_data.get('count', 0),
            'side': taker_side,
            'price': display_price,
            'raw_price': trade_data.get('price'),
            'yes_price': yes_price,
            'no_price': no_price,
            'type': trade_data.get('type', 'trade')
        }
    
    def is_suspicious(self, analysis_result: Dict[str, Any]) -> bool:
        """Check if an analysis result is suspicious enough to alert.
        
        Args:
            analysis_result: Dictionary from analyze_trade
            
        Returns:
            True if suspicious score exceeds threshold
        """
        return analysis_result.get('suspicious_score', 0.0) >= self.config.suspicious_score_threshold
    
