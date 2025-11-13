# Market Fetching and Filtering System

## How It Works

When you run `main.py`, the whale tracker now:

### 1. **Fetches ALL Series from Kalshi**
- Queries `/trade-api/v2/series` endpoint
- Gets ~7,000 series/events (including politics, sports, entertainment, etc.)
- This ensures NO markets are missed

### 2. **Fetches Markets for Each Series (PARALLEL)**
- Uses 50 concurrent workers for parallel fetching
- Fetches markets using `series_ticker` filter
- This captures ALL markets including:
  - Politics markets (government, elections, etc.)
  - Sports markets (NFL, NBA, etc.)
  - Entertainment, finance, crypto, and more
- Takes ~1-2 minutes on first run (10-15x faster than sequential!)

### 3. **Filters by Status** 
- Default: Only keeps "active" markets (configurable in config.py)
- Can be set to None to include all statuses

### 4. **Filters by Volume**
- Removes ALL markets with volume = 0
- Only keeps markets where `volume > 0` OR `volume_24h > 0`
- This is the critical filter that removes dead/inactive markets

### 5. **Saves Market Dump**
- Automatically creates `all_markets_dump.txt` 
- Contains only markets with volume > 0
- Includes summary statistics and full market details
- Updates every time markets are re-fetched (every 10 minutes by default)

### 6. **Analyzes Only Active Markets**
- Only processes markets that passed all filters
- Fetches trades for each market with volume > 0
- Generates alerts for suspicious activity

## Result

You get:
- ✅ Complete scan of ALL Kalshi markets
- ✅ Automatic filtering of zero-volume markets  
- ✅ Market dump file for reference
- ✅ Only analyzes markets with actual trading activity
- ✅ Efficient caching (re-fetches every 10 minutes)

## Market Dump File Format

```
====================================================================================================
KALSHI MARKETS DUMP (Volume > 0 only) - Total: 12563 markets
Generated: 2024-11-09 15:18:45
====================================================================================================

SUMMARY BY STATUS:
----------------------------------------------------------------------------------------------------
  ACTIVE: 11597 markets
  FINALIZED: 966 markets

Filtered out 87437 markets with zero volume


    1. [ACTIVE  ] KXMV...
       Title: ...
       Category: ... | Event: ... | Volume: $154
----------------------------------------------------------------------------------------------------
```

## Configuration

Edit `config.py` to adjust:
- `market_status_filter`: "active", "closed", or None for all
- `polling_interval_seconds`: How often to re-fetch markets (default: 300s = 5 minutes)
- `suspicious_score_threshold`: Alert threshold (default: 0.25)

## Cache Behavior

- Markets are cached for 10 minutes
- After 10 minutes, automatically re-fetches and updates the dump
- Avoids hitting API rate limits while staying current
