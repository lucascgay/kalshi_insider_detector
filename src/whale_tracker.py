"""Main orchestrator for the Kalshi Whale Tracker."""

import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from src.clients import KalshiHttpClient
from src.data_storage import MarketHistoryDB
from src.detection.market_analyzer import MarketAnalyzer
from src.detection.trade_analyzer import TradeAnalyzer
from src.detection.whale_detector import WhaleDetector
from src.alerts import AlertSystem
from config import WhaleTrackerConfig

class WhaleTracker:
    """Main orchestrator for whale tracking."""
    
    def __init__(
        self,
        http_client: KalshiHttpClient,
        config: Optional[WhaleTrackerConfig] = None
    ):
        """Initialize the whale tracker.
        
        Args:
            http_client: KalshiHttpClient instance
            config: Optional WhaleTrackerConfig instance
        """
        self.http_client = http_client
        self.config = config or WhaleTrackerConfig()
        
        # Initialize data storage
        self.db = MarketHistoryDB(self.config.database_path)
        
        # Initialize components
        self.market_analyzer = MarketAnalyzer(self.db, self.config)
        self.trade_analyzer = TradeAnalyzer(self.db, self.config)
        self.whale_detector = WhaleDetector(self.db, self.config)
        self.alert_system = AlertSystem(self.db, self.config)
        
        self.running = False
        
        # Market caching to avoid re-fetching 50k markets every 60s
        self._cached_markets = []
        self._market_cache_time = None
        self._market_cache_ttl_seconds = 600  # Re-fetch markets every 10 minutes
        
        # Series/event metadata cache to enrich dumps/logs
        self._series_cache = {}
        self._series_cache_time = None
        self._series_cache_ttl_seconds = 3600  # Refresh series list every hour
        
        # Track when continuous monitoring began to ignore historical trades
        self._tracking_start_time = None
    
    def _build_status_query(self) -> Optional[str]:
        """Map config status filters to the API's expected values."""
        if not self.config.market_status_filter:
            return None

        status_map = {
            'active': 'open',  # Kalshi API expects 'open' but returns 'active'
        }

        statuses = [s.strip().lower() for s in str(self.config.market_status_filter).split(',') if s.strip()]
        if not statuses:
            return None

        normalized = []
        seen = set()
        for status in statuses:
            mapped = status_map.get(status, status)
            if mapped not in seen:
                seen.add(mapped)
                normalized.append(mapped)

        return ','.join(normalized) if normalized else None
    
    def _is_excluded_market(self, market: Dict[str, Any]) -> bool:
        """Determine if a market should be skipped based on config exclusions."""
        ticker = (market.get('ticker') or '').upper()
        event_ticker = (market.get('event_ticker') or '').upper()
        category = (market.get('category') or '').lower()
        title = (market.get('title') or '').lower()
        subtitle = (market.get('subtitle') or '').lower()
        text = f"{title} {subtitle}"
        
        for prefix in self.config.excluded_ticker_prefixes or []:
            pref = prefix.upper()
            if ticker.startswith(pref) or event_ticker.startswith(pref):
                return True
        
        for excluded_category in self.config.excluded_categories or []:
            cat = excluded_category.lower()
            if category and category.startswith(cat):
                return True
        
        for keyword in self.config.excluded_title_keywords or []:
            if keyword.lower() in text:
                return True
        
        return False

    def _get_series_map(self) -> Dict[str, Dict[str, Any]]:
        """Fetch and cache the full list of series/event metadata."""
        now = time.time()
        if self._series_cache and self._series_cache_time:
            cache_age = now - self._series_cache_time
            if cache_age < self._series_cache_ttl_seconds:
                return self._series_cache
        
        series_map = {}
        cursor = None
        page = 0
        
        while page < 200:
            page += 1
            try:
                response = self.http_client.get_series(limit=1000, cursor=cursor)
            except Exception as e:
                print(f"Warning: Could not fetch series metadata page {page}: {e}")
                break
            
            if not isinstance(response, dict):
                break
            
            for series in response.get('series', []) or []:
                ticker = series.get('ticker')
                if ticker:
                    series_map[ticker] = series
            
            cursor = response.get('cursor')
            if not cursor:
                break
        
        if series_map:
            self._series_cache = series_map
            self._series_cache_time = time.time()
        
        return self._series_cache

    def fetch_active_markets(self) -> List[Dict[str, Any]]:
        """Fetch ALL markets from Kalshi using paginated market calls.

        Uses caching to avoid re-fetching markets every cycle.

        Returns:
            List of active markets with volume > 0
        """
        # Check if we have cached markets that are still fresh
        now = time.time()
        if self._cached_markets and self._market_cache_time:
            cache_age = now - self._market_cache_time
            if cache_age < self._market_cache_ttl_seconds:
                print(f"[{datetime.now()}] Using cached markets ({len(self._cached_markets)} markets, cache age: {cache_age:.0f}s)")
                return self._cached_markets
            else:
                print(f"[{datetime.now()}] Market cache expired (age: {cache_age:.0f}s), re-fetching...")
        
        print(f"[{datetime.now()}] Fetching ALL markets from Kalshi via pagination...")

        api_status_filter = self._build_status_query()
        all_markets = []
        cursor = None
        page = 0

        while page < 1000:  # Safety cap; should finish far earlier
            page += 1
            try:
                response = self.http_client.get_markets(
                    limit=1000,
                    cursor=cursor,
                    status=api_status_filter,
                )
            except Exception as e:
                print(f"Error fetching markets page {page}: {e}")
                break

            if not isinstance(response, dict):
                print(f"Unexpected response type for markets page {page}: {type(response)}")
                break

            markets = response.get('markets', []) or []
            all_markets.extend(markets)
            cursor = response.get('cursor')

            if page == 1 or not page % 5 or not cursor:
                print(f"  Page {page}: fetched {len(markets)} markets (total {len(all_markets)})")

            if not cursor or not markets:
                break

        print(f"Total markets fetched: {len(all_markets)}")
        
        # Filter markets in Python after fetching
        if all_markets:
            # First filter by active status
            filtered = self.market_analyzer.filter_active_markets(all_markets)
            print(f"After status filtering: {len(filtered)} markets")
            
            # Then filter out markets with volume = 0 (dead markets)
            markets_with_volume = [m for m in filtered if (m.get('volume', 0) or m.get('volume_24h', 0) or 0) > 0]
            print(f"After volume > 0 filtering: {len(markets_with_volume)} markets")
            print(f"Filtered out {len(filtered) - len(markets_with_volume)} markets with zero volume")
            
            # Exclude sports/climate markets
            excluded_filtered = [m for m in markets_with_volume if not self._is_excluded_market(m)]
            excluded_count = len(markets_with_volume) - len(excluded_filtered)
            if excluded_count:
                print(f"Excluded {excluded_count} markets due to category/ticker filters")
            
            # Save market dump to file
            series_map = self._get_series_map()
            self._save_market_dump(excluded_filtered, len(all_markets), series_map)
            
            # Cache the filtered markets
            self._cached_markets = excluded_filtered
            self._market_cache_time = time.time()
            print(f"Cached {len(excluded_filtered)} markets with volume > 0 for {self._market_cache_ttl_seconds}s\n")
            
            return excluded_filtered
        return []
    
    def _save_market_dump(self, markets: List[Dict[str, Any]], total_fetched: int, series_map: Optional[Dict[str, Dict[str, Any]]] = None):
        """Save market dump to file for reference.
        
        Args:
            markets: List of markets with volume > 0
            total_fetched: Total number of markets fetched before filtering
        """
        output_file = "all_markets_dump.txt"
        
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write("=" * 100 + "\n")
                f.write(f"KALSHI MARKETS DUMP (Volume > 0 only) - Total: {len(markets)} markets\n")
                f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write("=" * 100 + "\n\n")
                
                # Group by status
                status_groups = {}
                for market in markets:
                    status = market.get('status', 'unknown')
                    if status not in status_groups:
                        status_groups[status] = []
                    status_groups[status].append(market)
                
                f.write("SUMMARY BY STATUS:\n")
                f.write("-" * 100 + "\n")
                for status, mkts in sorted(status_groups.items(), key=lambda x: len(x[1]), reverse=True):
                    f.write(f"  {status.upper()}: {len(mkts)} markets\n")
                f.write(f"\nFiltered out {total_fetched - len(markets)} markets with zero volume\n")
                f.write("\n\n")
                
                # Group by event ticker so users can search by event slug
                markets_sorted = sorted(
                    markets,
                    key=lambda m: (m.get('event_ticker', ''), m.get('ticker', ''))
                )
                
                current_event = None
                for i, market in enumerate(markets_sorted, 1):
                    ticker = market.get('ticker', 'UNKNOWN')
                    title = market.get('title', 'Unknown Market')
                    status = market.get('status', 'unknown')
                    volume = market.get('volume', 0) or market.get('volume_24h', 0) or 0
                    category = market.get('category', 'unknown')
                    event_ticker = market.get('event_ticker', 'N/A')
                    
                    if event_ticker != current_event:
                        current_event = event_ticker
                        event_info = (series_map or {}).get(event_ticker, {})
                        event_title = event_info.get('title') or event_info.get('name') or event_ticker
                        event_subtitle = event_info.get('subtitle') or event_info.get('description') or ''
                        event_detail = f"{event_title}"
                        if event_subtitle:
                            event_detail += f" — {event_subtitle}"
                        f.write(f"\nEvent: {event_ticker} ({category})\n")
                        f.write(f"       {event_detail.strip()}\n")
                        f.write("-" * 100 + "\n")
                    
                    f.write(f"{i:5d}. [{status.upper():8s}] {ticker}\n")
                    f.write(f"       Title: {title}\n")
                    f.write(f"       Category: {category} | Event: {event_ticker} | Volume: ${volume:,.0f}\n")
                    f.write("-" * 100 + "\n")
            
            print(f"✅ Saved market dump to {output_file}")
        except Exception as e:
            print(f"Warning: Could not save market dump: {e}")
    
    def _is_trade_after_start(self, trade: Dict[str, Any]) -> bool:
        """Return True if the trade occurred after tracking started."""
        if not self._tracking_start_time:
            return True
        created_time = trade.get('created_time')
        if not created_time:
            return True
        try:
            if isinstance(created_time, str):
                created_dt = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
            elif isinstance(created_time, (int, float)):
                # Kalshi sometimes returns epoch milliseconds
                created_dt = datetime.fromtimestamp(created_time / 1000.0, tz=timezone.utc)
            elif isinstance(created_time, datetime):
                created_dt = created_time if created_time.tzinfo else created_time.replace(tzinfo=timezone.utc)
            else:
                return True
            return created_dt >= self._tracking_start_time
        except ValueError:
            return True

    def _process_market_with_info(self, index: int, market: Dict[str, Any], total: int) -> List[Dict[str, Any]]:
        """Wrapper for process_market (used for parallel processing).
        
        Args:
            index: Market index in the list
            market: Market data dictionary
            total: Total number of markets being scanned
            
        Returns:
            List of alert dictionaries (if any suspicious activity found)
        """
        return self.process_market(market)
    
    def process_market(self, market: Dict[str, Any], max_retries: int = 3) -> List[Dict[str, Any]]:
        """Process a single market and check for suspicious activity.
        
        Args:
            market: Market dictionary
            max_retries: Maximum number of retries for failed requests
            
        Returns:
            List of alerts generated
        """
        alerts = []
        ticker = market.get('ticker')
        if not ticker:
            return alerts
        
        # Double-check filtering: skip if excluded
        if self._is_excluded_market(market):
            return alerts
        
        # Store market data (this is lightweight, should always work)
        try:
            self.db.upsert_market(market)
        except Exception:
            pass  # Silently skip database errors
        
        # Get recent trades with retry logic
        trades = []
        
        for attempt in range(max_retries):
            try:
                trades_response = self.http_client.get_trades(ticker=ticker, limit=100)
                
                # Try different possible response structures
                if isinstance(trades_response, dict):
                    trades = trades_response.get('trades', [])
                    if not trades:
                        # Try alternative keys
                        trades = trades_response.get('trade', [])
                        if not isinstance(trades, list):
                            trades = [trades] if trades else []
                    if not trades:
                        trades = trades_response.get('data', [])
                elif isinstance(trades_response, list):
                    trades = trades_response
                
                break  # Success
            except Exception as e:
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 2  # Exponential backoff
                    time.sleep(wait_time)
                else:
                    return alerts  # Skip this market
        
        # Process each trade
        new_trades_processed = 0
        skipped_trades = 0
        for trade in trades:
            try:
                if not self._is_trade_after_start(trade):
                    skipped_trades += 1
                    continue
                # Check if trade already processed
                is_new = self.db.insert_trade(trade)
                if not is_new:
                    skipped_trades += 1
                    continue  # Already processed
                
                new_trades_processed += 1
                
                # Analyze trade (pass all trades for pattern detection)
                analysis = self.whale_detector.analyze_trade(
                    trade,
                    market,
                    all_trades=trades,
                    store_trade=False,
                    update_market=False,
                )
                
                # Generate alert if suspicious
                if self.whale_detector.is_suspicious(analysis):
                    alert_id = self.alert_system.generate_alert(analysis)
                    if alert_id:
                        alerts.append(analysis)
            except Exception as e:
                # Silently skip failed trades
                continue
        
        return alerts
    
    def poll_markets(self):
        """Poll markets for suspicious activity."""
        print(f"Starting market polling (interval: {self.config.polling_interval_seconds}s)")
        
        while self.running:
            start_time = time.time()
            
            print(f"\n[{datetime.now()}] Fetching markets...")
            markets = self.fetch_active_markets()
            print(f"Found {len(markets)} active markets")
            
            # Show summary of what events we're monitoring
            if len(markets) > 0:
                print(f"\n📊 MARKET DIVERSITY SUMMARY:")
                event_groups = {}
                for market in markets:
                    event_ticker = market.get('event_ticker', 'UNKNOWN')
                    title = market.get('title', 'Unknown')
                    # Extract base event name (before any specific market details)
                    base_title = title.split('?')[0].strip() + '?' if '?' in title else title[:60]
                    
                    if event_ticker not in event_groups:
                        event_groups[event_ticker] = {
                            'title': base_title,
                            'count': 0,
                            'category': market.get('category', 'unknown')
                        }
                    event_groups[event_ticker]['count'] += 1
                
                # Show event distribution
                print(f"Monitoring {len(event_groups)} unique events:")
                sorted_events = sorted(event_groups.items(), key=lambda x: x[1]['count'], reverse=True)
                for i, (event_ticker, info) in enumerate(sorted_events[:15]):  # Show top 15
                    print(f"  {i+1}. [{info['category'].upper()}] {info['title'][:65]}... ({info['count']} markets)")
                if len(sorted_events) > 15:
                    print(f"  ... and {len(sorted_events) - 15} more events")
                print()
            
            # Process ALL markets with volume > 0 in parallel
            all_alerts = []
            processed = 0
            max_markets_to_process = len(markets)
            
            print(f"\n{'='*80}")
            print(f"📋 SCANNING {max_markets_to_process} MARKETS (6 parallel workers)")
            print(f"{'='*80}")
            
            # Process markets in parallel using ThreadPoolExecutor
            max_workers = 6
            markets_to_scan = markets
            
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                # Submit all market processing tasks
                future_to_market = {
                    executor.submit(self._process_market_with_info, i, market, max_markets_to_process): market
                    for i, market in enumerate(markets_to_scan)
                }
                
                # Collect results as they complete
                for future in as_completed(future_to_market):
                    try:
                        alerts = future.result()
                        if alerts:
                            all_alerts.extend(alerts)
                        processed += 1
                        
                        # Simple progress indicator (every 100 markets)
                        if processed % 100 == 0:
                            progress_pct = (processed / max_markets_to_process) * 100
                            print(f"  Progress: {processed}/{max_markets_to_process} ({progress_pct:.0f}%) - {len(all_alerts)} alerts")
                    except Exception as e:
                        processed += 1
                        continue
            
            print(f"\n✅ Scanned {processed} markets, generated {len(all_alerts)} alerts")
            print(f"{'='*80}\n")
            
            if len(all_alerts) == 0:
                print("Note: No alerts generated - this could mean:")
                print("  - Markets have no recent trades (most markets may be inactive)")
                print("  - All trades were already processed (stored in database)")
                print(f"  - Trade scores are below threshold ({self.config.suspicious_score_threshold})")
                print("  - Try checking markets with volume > 0 or lowering the threshold")
            
            # Calculate elapsed time and sleep
            elapsed = time.time() - start_time
            sleep_time = max(0, self.config.polling_interval_seconds - elapsed)
            
            if sleep_time > 0:
                print(f"Sleeping for {sleep_time:.1f}s until next poll...")
                time.sleep(sleep_time)
    
    def start(self):
        """Start the whale tracker."""
        self._tracking_start_time = datetime.now(timezone.utc)
        self.running = True
        
        try:
            self.poll_markets()
        except KeyboardInterrupt:
            print("\nStopping whale tracker...")
            self.stop()
    
    def stop(self):
        """Stop the whale tracker."""
        self.running = False
        self.db.close()
        print("Whale tracker stopped.")
    
    def get_recent_alerts(self, limit: int = 50, sort_by: str = 'created_at', descending: bool = True) -> List[Dict[str, Any]]:
        """Get recent alerts.
        
        Args:
            limit: Maximum number of alerts to return
            sort_by: Column to sort by (created_at, suspicious_score, order_size, notional_value)
            descending: Sort direction
        
        Returns:
            List of alert dictionaries
        """
        return self.alert_system.get_recent_alerts(limit=limit, sort_by=sort_by, descending=descending)
