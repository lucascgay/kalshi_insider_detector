"""Alert system for logging and handling suspicious trading activity."""

import logging
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

import requests

from src.data_storage import MarketHistoryDB


class AlertSystem:
    """Handles alert generation and logging."""
    
    def __init__(self, db: MarketHistoryDB, config, log_path: Optional[str] = None):
        """Initialize the alert system.
        
        Args:
            db: MarketHistoryDB instance for data storage
            config: WhaleTrackerConfig instance
            log_path: Optional path to alert log file
        """
        self.db = db
        self.config = config
        self.log_path = log_path or config.alert_log_path
        self.discord_webhook_url = config.discord_webhook_url
        self.category_webhooks = config.category_webhooks or {}
        
        # Setup logging
        self._setup_logging()
    
    def _setup_logging(self):
        """Setup logging configuration."""
        # Create log directory if it doesn't exist
        log_dir = Path(self.log_path).parent
        if log_dir:
            log_dir.mkdir(parents=True, exist_ok=True)
        
        # Configure logger
        self.logger = logging.getLogger('whale_tracker_alerts')
        self.logger.setLevel(logging.INFO)
        
        # Remove existing handlers
        self.logger.handlers.clear()
        
        # File handler
        file_handler = logging.FileHandler(self.log_path)
        file_handler.setLevel(logging.INFO)
        file_formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        self.logger.addHandler(file_handler)
        
        # No console handler - alerts only go to file (progress bar in terminal instead)
    
    def generate_alert(self, analysis_result: Dict[str, Any]) -> Optional[int]:
        """Generate an alert for suspicious activity.
        
        Args:
            analysis_result: Dictionary from whale detector analysis
            
        Returns:
            Alert ID if alert was created, None otherwise
        """
        suspicious_score = analysis_result.get('suspicious_score', 0.0)
        
        if suspicious_score < self.config.suspicious_score_threshold:
            return None
        
        ticker = analysis_result.get('ticker', 'UNKNOWN')
        market_title = analysis_result.get('market_title', 'Unknown Market')
        alert_category = analysis_result.get('alert_category', 'Other')
        trade_id = analysis_result.get('trade_id')
        order_size = analysis_result.get('order_size', 0) or 0
        display_price = analysis_result.get('price')
        if display_price is None:
            display_price = analysis_result.get('yes_price')
        price = display_price if display_price is not None else 0.0
        notional_value = order_size * price
        alert_type = 'suspicious_trade'
        
        # Build alert details with ALL scoring components
        details = {
            'suspicious_score': round(suspicious_score, 4),
            'order_size_score': round(analysis_result.get('order_size_score', 0), 4),
            'insider_likelihood_score': round(analysis_result.get('insider_likelihood_score', 0), 4),
            'volume_relative_score': round(analysis_result.get('volume_relative_score', 0), 4),
            'dollar_value_score': round(analysis_result.get('dollar_value_score', 0), 4),
            'price_conviction_score': round(analysis_result.get('price_conviction_score', 0), 4),
            'timing_score': round(analysis_result.get('timing_score', 0), 4),
            'coordination_score': round(analysis_result.get('coordination_score', 0), 4),
            'is_large_order': analysis_result.get('is_large_order', False),
            'order_size': order_size,
            'notional_value': round(notional_value, 2),
            'category': alert_category,
        }
        
        # Always include side/price/type if available
        if analysis_result.get('side'):
            details['side'] = analysis_result.get('side')
        if price:
            details['price'] = price
        else:
            details['price'] = 0.0
        if analysis_result.get('yes_price') is not None:
            details['yes_price'] = analysis_result.get('yes_price')
        if analysis_result.get('no_price') is not None:
            details['no_price'] = analysis_result.get('no_price')
        if analysis_result.get('type'):
            details['type'] = analysis_result.get('type')
        
        # Store alert in database
        alert_data = {
            'ticker': ticker,
            'market_title': market_title,
            'category': alert_category,
            'trade_id': trade_id,
            'suspicious_score': suspicious_score,
            'order_size': order_size,
            'notional_value': notional_value,
            'alert_type': alert_type,
            'details': json.dumps(details)
        }
        
        alert_id = self.db.insert_alert(alert_data)
        
        # Log alert
        self._log_alert(ticker, market_title, trade_id, suspicious_score, alert_type, details, analysis_result)
        
        # Send webhook notification if configured
        self._send_discord_alert(
            ticker=ticker,
            market_title=market_title,
            trade_id=trade_id,
            score=suspicious_score,
            alert_type=alert_type,
            details=details,
            analysis_result=analysis_result
        )
        
        return alert_id
    
    def _log_alert(self, ticker: str, market_title: str, trade_id: Optional[str], score: float, alert_type: str, details: Dict[str, Any], analysis_result: Dict[str, Any]):
        """Log an alert to file only (no console output).
        
        Args:
            ticker: Market ticker
            market_title: Market title/name
            trade_id: Trade ID (if applicable)
            score: Suspicious score
            alert_type: Type of alert
            details: Alert details dictionary
            analysis_result: Full analysis result with bet_description
        """
        message_parts = [
            f"ALERT [{alert_type.upper()}]",
            f"Category: {details.get('category', 'Other')}",
            f"Market: {market_title}",
            f"Ticker: {ticker}",
            f"Score: {score:.4f}",
        ]
        
        if trade_id:
            message_parts.append(f"Trade ID: {trade_id}")
        
        # Add the SPECIFIC BET that was taken - this is what the user needs!
        bet_description = analysis_result.get('bet_description')
        if bet_description:
            message_parts.append(f"BET: {bet_description}")
        elif details.get('side'):
            # Fallback to just showing the side
            side = details.get('side', '').upper()
            message_parts.append(f"Side: {side}")
        
        if details.get('order_size'):
            message_parts.append(f"Order Size: {details['order_size']}")
        
        if details.get('price') is not None:
            message_parts.append(f"Price: ${details['price']:.2f}")
        
        if details.get('notional_value'):
            message_parts.append(f"Notional: ${details['notional_value']:.2f}")
        
        insider_score = details.get('insider_likelihood_score', 0)
        coordination_score = details.get('coordination_score', 0)
        message_parts.append(f"Insider Score: {insider_score:.2f}")
        message_parts.append(f"Coordination Score: {coordination_score:.2f}")
        
        if insider_score >= 0.8:
            message_parts.append("Insider Likelihood: HIGH")
        elif insider_score >= 0.5:
            message_parts.append("Insider Likelihood: MEDIUM")
        elif insider_score > 0:
            message_parts.append("Insider Likelihood: LOW")
        
        if coordination_score >= 0.7:
            message_parts.append("⚠️ COORDINATED TRADING DETECTED")
        elif coordination_score >= 0.4:
            message_parts.append("⚠️ Possible Coordination")
        
        message = " | ".join(message_parts)
        self.logger.warning(message)
        
        # Also log full details
        self.logger.debug(f"Full details: {json.dumps(details, indent=2)}")
    
    def _send_discord_alert(
        self,
        ticker: str,
        market_title: str,
        trade_id: Optional[str],
        score: float,
        alert_type: str,
        details: Dict[str, Any],
        analysis_result: Dict[str, Any],
    ):
        """Send alert notification to Discord webhook if configured."""
        category = details.get('category') or "Other"
        webhook_url = self.category_webhooks.get(category, self.discord_webhook_url)
        if not webhook_url:
            return
        
        order_size = details.get('order_size') or 0
        price = details.get('price')
        notional = details.get('notional_value')
        side = details.get('side', '').upper() if details.get('side') else analysis_result.get('side', '').upper()
        description_parts = [
            f"**Ticker:** `{ticker}`",
            f"**Score:** `{score:.2f}`",
        ]
        if category:
            description_parts.append(f"**Category:** {category}")
        if trade_id:
            description_parts.append(f"**Trade ID:** `{trade_id}`")
        if side or order_size or price is not None:
            order_bits = []
            if side:
                order_bits.append(side)
            if order_size:
                order_bits.append(f"{order_size:,} contracts")
            if price is not None:
                order_bits.append(f"@ ${price:.2f}")
            description_parts.append("**Order:** " + " ".join(order_bits))
        if notional is not None:
            description_parts.append(f"**Notional:** `${notional:,.2f}`")
        insider_score = details.get('insider_likelihood_score', 0)
        description_parts.append(f"**Insider Likelihood Score:** `{insider_score:.2f}`")
        coordination_score = details.get('coordination_score', 0)
        description_parts.append(f"**Coordination Score:** `{coordination_score:.2f}`")
        
        embed = {
            "title": f"🚨 {market_title}",
            "description": "\n".join(description_parts),
            "color": 15158332,  # red
            "footer": {"text": f"Alert type: {alert_type}"},
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }
        
        payload = {
            "content": None,
            "embeds": [embed],
        }
        
        try:
            response = requests.post(webhook_url, json=payload, timeout=5)
            response.raise_for_status()
        except Exception as e:
            print(f"Warning: Failed to send Discord alert: {e}")
    
    def get_recent_alerts(self, limit: int = 50, sort_by: str = 'created_at', descending: bool = True) -> list:
        """Get recent alerts from database.
        
        Args:
            limit: Maximum number of alerts to return
            sort_by: Column to sort by (created_at, suspicious_score, order_size, notional_value)
            descending: Sort order
        
        Returns:
            List of alert dictionaries
        """
        return self.db.get_recent_alerts(limit=limit, sort_by=sort_by, descending=descending)

    def get_largest_alerts(self, limit: int = 50) -> list:
        """Convenience helper to fetch alerts sorted by notional size."""
        return self.get_recent_alerts(limit=limit, sort_by='notional_value', descending=True)
