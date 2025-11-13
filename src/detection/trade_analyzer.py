"""Trade analysis module for detecting large orders and unusual trading patterns."""

from typing import Dict, List, Optional, Any
import statistics
from datetime import datetime, timezone
from src.data_storage import MarketHistoryDB

class TradeAnalyzer:
    """Analyzes trades to detect large orders and unusual patterns."""
    
    def __init__(self, db: MarketHistoryDB, config):
        """Initialize the trade analyzer.
        
        Args:
            db: MarketHistoryDB instance for data storage
            config: WhaleTrackerConfig instance
        """
        self.db = db
        self.config = config
    
    def is_large_order(self, trade_data: Dict[str, Any], market_data: Optional[Dict[str, Any]] = None) -> bool:
        """Check if a trade represents a large order.
        
        Args:
            trade_data: Dictionary containing trade information
            market_data: Optional market data for relative comparisons
            
        Returns:
            True if trade is considered large, False otherwise
        """
        count = trade_data.get('count', 0) or 0
        
        # Absolute threshold
        if count >= self.config.large_order_absolute_threshold:
            return True
        
        # Relative threshold (if market data provided)
        if market_data:
            volume_24h = market_data.get('volume_24h', 0) or market_data.get('volume', 0) or 0
            if volume_24h > 0:
                relative_size = count / volume_24h
                if relative_size >= self.config.large_order_relative_threshold:
                    return True
        
        return False
    
    def calculate_order_size_score(self, trade_data: Dict[str, Any], market_data: Optional[Dict[str, Any]] = None) -> float:
        """Calculate a score for order size (0.0 to 1.0).
        
        STRICTER: Orders must be genuinely large to score high.
        No more minimum scores for tiny trades.
        
        Args:
            trade_data: Dictionary containing trade information
            market_data: Optional market data for relative comparisons
            
        Returns:
            Order size score between 0.0 and 1.0
        """
        count = trade_data.get('count', 0) or 0
        
        # Ignore tiny orders completely
        if count < self.config.large_order_absolute_threshold:
            return 0.0
        
        score = 0.0
        
        # Absolute size scoring (500+ contracts)
        if count >= self.config.whale_order_threshold:
            # 2000+ contracts = 1.0 score
            score = 1.0
        elif count >= self.config.large_order_absolute_threshold:
            # 500-2000 contracts = 0.4 to 0.9 score
            excess = count - self.config.large_order_absolute_threshold
            range_size = self.config.whale_order_threshold - self.config.large_order_absolute_threshold
            normalized = excess / range_size
            score = 0.4 + (normalized * 0.5)
        
        # Relative size boost (if market data available)
        if market_data:
            volume_24h = market_data.get('volume_24h', 0) or market_data.get('volume', 0) or 0
            if volume_24h > 0:
                relative_size = count / volume_24h
                
                # Whale-level relative size (50%+ of volume)
                if relative_size >= self.config.whale_relative_threshold:
                    score = max(score, 1.0)
                # Large relative size (20%+ of volume)
                elif relative_size >= self.config.large_order_relative_threshold:
                    relative_score = 0.5 + (relative_size / self.config.whale_relative_threshold) * 0.5
                    score = max(score, relative_score)
        
        return min(1.0, score)
    
    
    def calculate_volume_relative_score(self, trade_data: Dict[str, Any], market_data: Dict[str, Any]) -> float:
        """Calculate a score based on trade size relative to market volume (0.0 to 1.0).
        
        STRICTER: Only large relative sizes score high.
        
        Args:
            trade_data: Dictionary containing trade information
            market_data: Market data dictionary
            
        Returns:
            Volume relative score between 0.0 and 1.0
        """
        count = trade_data.get('count', 0) or 0
        volume_24h = market_data.get('volume_24h', 0) or market_data.get('volume', 0) or 0
        
        # Ignore tiny orders
        if count < self.config.large_order_absolute_threshold:
            return 0.0
        
        if volume_24h == 0:
            # New market with no volume - large order is very significant
            return 1.0 if count >= self.config.large_order_absolute_threshold else 0.0
        
        relative_size = count / volume_24h
        
        # Whale-level dominance (50%+ of volume)
        if relative_size >= self.config.whale_relative_threshold:
            return 1.0
        # Large relative size (20%-50% of volume)
        elif relative_size >= self.config.large_order_relative_threshold:
            normalized = (relative_size - self.config.large_order_relative_threshold) / \
                        (self.config.whale_relative_threshold - self.config.large_order_relative_threshold)
            return 0.5 + (normalized * 0.5)
        # Below threshold
        else:
            return 0.0
    
    def calculate_dollar_value_score(self, trade_data: Dict[str, Any]) -> float:
        """Calculate score based on dollar value of the trade (0.0 to 1.0).
        
        Real insiders put serious money on the line.
        
        Args:
            trade_data: Dictionary containing trade information
            
        Returns:
            Dollar value score between 0.0 and 1.0
        """
        count = trade_data.get('count', 0) or 0
        price = trade_data.get('price', 0) or 0
        
        # Dollar value = contracts * price (price is already in dollars, e.g., 0.35 = $0.35)
        dollar_value = count * price
        
        if dollar_value < self.config.min_dollar_value:
            return 0.0
        
        # $1000+ = whale-level commitment
        if dollar_value >= self.config.whale_dollar_value:
            return 1.0
        
        # $100-$1000 = moderate to high
        normalized = (dollar_value - self.config.min_dollar_value) / \
                    (self.config.whale_dollar_value - self.config.min_dollar_value)
        return 0.3 + (normalized * 0.7)
    
    def calculate_price_conviction_score(self, trade_data: Dict[str, Any], market_data: Dict[str, Any]) -> float:
        """Calculate score based on price conviction (willingness to pay premium).
        
        Insiders with information don't care about price - they want exposure.
        
        Args:
            trade_data: Dictionary containing trade information
            market_data: Market data dictionary
            
        Returns:
            Price conviction score between 0.0 and 1.0
        """
        price = trade_data.get('price', 0) or 0
        side = trade_data.get('taker_side', '')
        
        # Extreme conviction: betting at very high or very low prices
        if side == 'yes':
            # Buying YES at high price (> 90 cents) = very confident
            if price >= 0.90:
                return 1.0
            elif price >= 0.75:
                return 0.6
        elif side == 'no':
            # Buying NO when YES price is low (< 10 cents) = very confident
            if price <= 0.10:
                return 1.0
            elif price <= 0.25:
                return 0.6
        
        # Moderate prices don't signal special conviction
        return 0.0
    
    def calculate_timing_score(self, market_data: Dict[str, Any]) -> float:
        """Calculate score based on market timing (new markets = insider opportunity).
        
        Early trades in new markets are more suspicious.
        
        Args:
            market_data: Market data dictionary
            
        Returns:
            Timing score between 0.0 and 1.0
        """
        open_time = market_data.get('open_time')
        if not open_time:
            return 0.0
        
        try:
            if isinstance(open_time, str):
                market_opened = datetime.fromisoformat(open_time.replace('Z', '+00:00'))
                hours_old = (datetime.now(timezone.utc) - market_opened).total_seconds() / 3600
                
                # Brand new market (< 24 hours)
                if hours_old < 24:
                    return 1.0
                # Recently opened (24-48 hours)
                elif hours_old < self.config.new_market_hours:
                    return 0.5
                # Older market
                else:
                    return 0.0
        except:
            return 0.0
        
        return 0.0
    
    def detect_coordinated_trading(self, trades: List[Dict[str, Any]], market_data: Dict[str, Any]) -> float:
        """Detect suspicious trading patterns even without user IDs.
        
        Red flags:
        - Multiple large trades in short time window (5-10 minutes)
        - All on same side (coordinated accumulation)
        - Similar contract sizes (suggests same actor or coordination)
        
        Args:
            trades: List of recent trades (should be sorted by time, newest first)
            market_data: Market data dictionary
            
        Returns:
            Coordination score 0.0-1.0
        """
        if len(trades) < 3:
            return 0.0
        
        try:
            # Look for large trades in last 10 minutes
            now = datetime.now(timezone.utc)
            recent_large_trades = []
            
            for trade in trades:
                count = trade.get('count', 0) or 0
                if count < self.config.large_order_absolute_threshold:
                    continue
                
                # Parse trade time
                created_time = trade.get('created_time')
                if not created_time:
                    continue
                    
                trade_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                minutes_ago = (now - trade_time).total_seconds() / 60
                
                if minutes_ago <= 10:  # Last 10 minutes
                    recent_large_trades.append(trade)
            
            if len(recent_large_trades) < 3:
                return 0.0
            
            # Check if they're all on same side (coordinated direction)
            sides = [t.get('taker_side', '').lower() for t in recent_large_trades]
            sides = [s for s in sides if s in ['yes', 'no']]
            
            if len(sides) < 3:
                return 0.0
            
            same_side_count = max(sides.count('yes'), sides.count('no'))
            same_side_ratio = same_side_count / len(sides)
            
            # Strong coordination: 80%+ trades on same side
            if same_side_ratio >= 0.8:
                score = 0.7
                
                # Check for similar sizes (within 20% of each other)
                sizes = [t.get('count', 0) for t in recent_large_trades]
                avg_size = sum(sizes) / len(sizes)
                similar_sizes = sum(1 for s in sizes if abs(s - avg_size) / avg_size < 0.2)
                similar_ratio = similar_sizes / len(sizes)
                
                # If sizes are also similar, even more suspicious
                if similar_ratio >= 0.6:
                    score = 0.9
                
                return score
            
            # Moderate coordination: 60-80% on same side
            elif same_side_ratio >= 0.6:
                return 0.4
            
        except Exception:
            return 0.0
        
        return 0.0

