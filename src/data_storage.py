"""Data storage module for tracking market history, trades, and detected patterns."""

import sqlite3
import os
import time
import threading
from datetime import datetime
from typing import Dict, List, Optional, Any
from pathlib import Path

class MarketHistoryDB:
    """SQLite database for storing market history, trades, and alerts."""
    
    def __init__(self, db_path: str):
        """Initialize the database connection.
        
        Args:
            db_path: Path to the SQLite database file
        """
        # Create data directory if it doesn't exist
        db_dir = os.path.dirname(db_path)
        if db_dir:
            Path(db_dir).mkdir(parents=True, exist_ok=True)
        
        self.db_path = db_path
        self._local = threading.local()
        self._create_tables()

    def _get_connection(self) -> sqlite3.Connection:
        """Return a per-thread SQLite connection configured for concurrency."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            setattr(self._local, "conn", conn)
        return conn
    
    def _create_tables(self):
        """Create database tables if they don't exist."""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Markets table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS markets (
                ticker TEXT PRIMARY KEY,
                series_ticker TEXT,
                event_ticker TEXT,
                title TEXT,
                open_time TIMESTAMP,
                close_time TIMESTAMP,
                status TEXT,
                volume INTEGER,
                volume_24h INTEGER,
                first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Trades table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                trade_id TEXT PRIMARY KEY,
                ticker TEXT,
                price REAL,
                count INTEGER,
                taker_side TEXT,
                created_time TIMESTAMP,
                recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (ticker) REFERENCES markets(ticker)
            )
        """)
        
        # Market statistics table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS market_stats (
                ticker TEXT PRIMARY KEY,
                avg_trade_size REAL,
                total_trades INTEGER,
                unique_trade_ids INTEGER,
                last_calculated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (ticker) REFERENCES markets(ticker)
            )
        """)
        
        # Alerts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT,
                market_title TEXT,
                category TEXT,
                trade_id TEXT,
                suspicious_score REAL,
                order_size INTEGER,
                notional_value REAL,
                alert_type TEXT,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (ticker) REFERENCES markets(ticker),
                FOREIGN KEY (trade_id) REFERENCES trades(trade_id)
            )
        """)
        
        # Add market_title column if it doesn't exist (for existing databases)
        try:
            cursor.execute("ALTER TABLE alerts ADD COLUMN market_title TEXT")
            conn.commit()
        except sqlite3.OperationalError:
            # Column already exists, ignore
            pass
        
        # Add notional_value column if it doesn't exist
        try:
            cursor.execute("ALTER TABLE alerts ADD COLUMN notional_value REAL")
            conn.commit()
        except sqlite3.OperationalError:
            pass
        
        # Add category column if it doesn't exist
        try:
            cursor.execute("ALTER TABLE alerts ADD COLUMN category TEXT")
            conn.commit()
        except sqlite3.OperationalError:
            pass
        
        # Create indexes
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_trades_ticker ON trades(ticker)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_trades_created_time ON trades(created_time)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_alerts_created_at ON alerts(created_at)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_markets_status ON markets(status)")
        
        conn.commit()
    
    def upsert_market(self, market_data: Dict[str, Any]):
        """Insert or update market data.
        
        Args:
            market_data: Dictionary containing market information
        """
        # Retry logic for database operations (handle concurrent writes)
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self._get_connection()
                cursor = conn.cursor()
                
                # Convert datetime fields to strings if they're datetime objects
                open_time = market_data.get('open_time')
                if open_time and isinstance(open_time, datetime):
                    open_time = open_time.isoformat()
                
                close_time = market_data.get('close_time')
                if close_time and isinstance(close_time, datetime):
                    close_time = close_time.isoformat()
                
                cursor.execute("""
                    INSERT OR REPLACE INTO markets 
                    (ticker, series_ticker, event_ticker, title, open_time, close_time, 
                     status, volume, volume_24h, last_updated)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (
                    market_data.get('ticker'),
                    market_data.get('series_ticker'),
                    market_data.get('event_ticker'),
                    market_data.get('title'),
                    open_time,
                    close_time,
                    market_data.get('status'),
                    market_data.get('volume'),
                    market_data.get('volume_24h'),
                ))
                conn.commit()
                return  # Success
            except (sqlite3.OperationalError, sqlite3.DatabaseError, sqlite3.InterfaceError) as e:
                # Database is locked or has an error
                if attempt < max_retries - 1:
                    wait_time = 0.01 * (2 ** attempt)
                    time.sleep(wait_time)
                else:
                    # Give up after retries, not critical
                    pass
    
    def insert_trade(self, trade_data: Dict[str, Any]) -> bool:
        """Insert a trade if it doesn't already exist.
        
        Args:
            trade_data: Dictionary containing trade information
            
        Returns:
            True if trade was inserted, False if it already existed
        """
        # Retry logic for database operations (handle concurrent writes)
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self._get_connection()
                cursor = conn.cursor()
                
                # Convert created_time to string if it's a datetime object
                created_time = trade_data.get('created_time')
                if created_time and isinstance(created_time, datetime):
                    created_time = created_time.isoformat()
                
                cursor.execute("""
                    INSERT INTO trades (trade_id, ticker, price, count, taker_side, created_time)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    trade_data.get('trade_id'),
                    trade_data.get('ticker'),
                    trade_data.get('price'),
                    trade_data.get('count'),
                    trade_data.get('taker_side'),
                    created_time,
                ))
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                # Trade already exists
                return False
            except (sqlite3.OperationalError, sqlite3.DatabaseError, sqlite3.InterfaceError) as e:
                # Database is locked or has an error
                if attempt < max_retries - 1:
                    # Exponential backoff: 0.01s, 0.02s, 0.04s, 0.08s, 0.16s
                    wait_time = 0.01 * (2 ** attempt)
                    time.sleep(wait_time)
                else:
                    # Give up after retries
                    print(f"Warning: Could not insert trade {trade_data.get('trade_id')} after {max_retries} attempts: {e}")
                    return False
        return False
    
    def get_market(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Get market data by ticker.
        
        Args:
            ticker: Market ticker symbol
            
        Returns:
            Dictionary with market data or None if not found
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM markets WHERE ticker = ?", (ticker,))
        row = cursor.fetchone()
        if row:
            return dict(row)
        return None
    
    def get_market_trades(self, ticker: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Get trades for a specific market.
        
        Args:
            ticker: Market ticker symbol
            limit: Maximum number of trades to return
            
        Returns:
            List of trade dictionaries
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        query = "SELECT * FROM trades WHERE ticker = ? ORDER BY created_time DESC"
        if limit:
            query += f" LIMIT {limit}"
        cursor.execute(query, (ticker,))
        return [dict(row) for row in cursor.fetchall()]
    
    def calculate_market_stats(self, ticker: str) -> Dict[str, Any]:
        """Calculate and store statistics for a market.
        
        Args:
            ticker: Market ticker symbol
            
        Returns:
            Dictionary with market statistics
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Calculate statistics
        cursor.execute("""
            SELECT 
                AVG(count) as avg_trade_size,
                COUNT(*) as total_trades,
                COUNT(DISTINCT trade_id) as unique_trade_ids
            FROM trades
            WHERE ticker = ?
        """, (ticker,))
        
        result = cursor.fetchone()
        if result and result['total_trades']:
            stats = {
                'avg_trade_size': result['avg_trade_size'],
                'total_trades': result['total_trades'],
                'unique_trade_ids': result['unique_trade_ids']
            }
            
            # Store stats
            cursor.execute("""
                INSERT OR REPLACE INTO market_stats 
                (ticker, avg_trade_size, total_trades, unique_trade_ids, last_calculated)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (ticker, stats['avg_trade_size'], stats['total_trades'], stats['unique_trade_ids']))
            conn.commit()
            
            return stats
        return {'avg_trade_size': 0, 'total_trades': 0, 'unique_trade_ids': 0}
    
    def get_market_stats(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Get stored market statistics.
        
        Args:
            ticker: Market ticker symbol
            
        Returns:
            Dictionary with market statistics or None
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM market_stats WHERE ticker = ?", (ticker,))
            row = cursor.fetchone()
            if row:
                return dict(row)
            return None
        except (sqlite3.OperationalError, sqlite3.InterfaceError, sqlite3.DatabaseError) as e:
            # Database error in parallel processing, return None
            return None
    
    def insert_alert(self, alert_data: Dict[str, Any]) -> int:
        """Insert an alert.
        
        Args:
            alert_data: Dictionary containing alert information
            
        Returns:
            The ID of the inserted alert
        """
        # Retry logic for database operations (handle concurrent writes)
        max_retries = 5
        for attempt in range(max_retries):
            try:
                conn = self._get_connection()
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO alerts 
                    (ticker, market_title, category, trade_id, suspicious_score, order_size, notional_value, alert_type, details)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    alert_data.get('ticker'),
                    alert_data.get('market_title'),
                    alert_data.get('category'),
                    alert_data.get('trade_id'),
                    alert_data.get('suspicious_score'),
                    alert_data.get('order_size'),
                    alert_data.get('notional_value'),
                    alert_data.get('alert_type'),
                    alert_data.get('details'),
                ))
                conn.commit()
                return cursor.lastrowid
            except (sqlite3.OperationalError, sqlite3.InterfaceError, sqlite3.DatabaseError) as e:
                # Database is locked or has an error
                if attempt < max_retries - 1:
                    wait_time = 0.01 * (2 ** attempt)
                    time.sleep(wait_time)
                else:
                    # Give up after retries
                    print(f"Warning: Could not insert alert after {max_retries} attempts: {e}")
                    return 0
        return 0
    
    def get_recent_alerts(
        self,
        limit: int = 100,
        sort_by: str = 'created_at',
        descending: bool = True
    ) -> List[Dict[str, Any]]:
        """Get recent alerts.
        
        Args:
            limit: Maximum number of alerts to return
            sort_by: Column to sort by (created_at, suspicious_score, order_size, notional_value)
            descending: Whether to sort descending
        
        Returns:
            List of alert dictionaries
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        allowed_columns = {
            'created_at': 'created_at',
            'suspicious_score': 'suspicious_score',
            'order_size': 'order_size',
            'notional_value': 'notional_value'
        }
        sort_column = allowed_columns.get(sort_by, 'created_at')
        order = 'DESC' if descending else 'ASC'
        query = f"""
            SELECT * FROM alerts 
            ORDER BY {sort_column} {order} 
            LIMIT ?
        """
        cursor.execute(query, (limit,))
        return [dict(row) for row in cursor.fetchall()]
    
    def close(self):
        """Close the database connection."""
        conn = getattr(self._local, "conn", None)
        if conn:
            conn.close()
            setattr(self._local, "conn", None)
