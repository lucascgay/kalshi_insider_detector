# Kalshi Whale Tracker

A sophisticated insider trading detection system for Kalshi prediction markets. Monitors large trades, detects suspicious patterns, and identifies potential insider activity using multi-signal analysis.

## Features

- **Real-time Monitoring**: Polls all active Kalshi markets every 60 seconds
- **Multi-Signal Detection**: Combines 7 different indicators for insider detection
- **Coordinated Trading Detection**: Identifies suspicious patterns even without user IDs
- **Smart Filtering**: Only analyzes markets with volume > 0
- **Parallel Processing**: Fast market scanning with concurrent API calls
- **Persistent Tracking**: SQLite database prevents duplicate alerts

## Quick Start

### Prerequisites

- Python 3.13+
- Kalshi API credentials (prod or demo)

### Installation

```bash
# Clone the repository
cd kalshi_whale_tracker

# Activate virtual environment
source myvenv/bin/activate  # On Unix/macOS
# or
myvenv\Scripts\activate  # On Windows

# Install dependencies (if needed)
pip install -r requirements.txt
```

### Configuration

1. Create a `.env` file:
```env
PROD_KEYID=your_prod_key_id
PROD_KEYFILE=path/to/prod_private_key.pem
DEMO_KEYID=your_demo_key_id  # Optional
DEMO_KEYFILE=path/to/demo_private_key.pem  # Optional
```

2. Adjust detection thresholds in `config.py`:
```python
large_order_absolute_threshold = 2000  # Minimum contracts
whale_order_threshold = 10000           # Mega whale threshold
suspicious_score_threshold = 0.80       # Alert threshold
```

### Usage

```bash
# Run the tracker
python main.py

# Alerts will be logged to: data/alerts.log
# Market data stored in: data/market_history.db
# All markets dump: all_markets_dump.txt
```

## Project Structure

```
kalshi_whale_tracker/
├── main.py                 # Entry point
├── config.py               # Configuration settings
├── README.md              # This file
├── src/                   # Source code
│   ├── __init__.py
│   ├── clients.py         # Kalshi API client
│   ├── whale_tracker.py   # Main orchestrator
│   ├── alerts.py          # Alert system
│   ├── data_storage.py    # Database management
│   └── detection/         # Detection modules
│       ├── __init__.py
│       ├── whale_detector.py     # Main scoring algorithm
│       ├── market_analyzer.py    # Market-level analysis
│       └── trade_analyzer.py     # Trade-level analysis
├── data/                  # Data files
│   ├── alerts.log         # Alert log file
│   ├── market_history.db  # Trade and market data
│   └── .gitkeep
├── docs/                  # Documentation
│   ├── INSIDER_DETECTION_METHODOLOGY.md
│   ├── COORDINATION_DETECTION.md
│   └── MARKET_FETCHING_EXPLAINED.md
└── myvenv/                # Virtual environment
```

## Detection Methodology

The system uses a **7-signal scoring algorithm**:

1. **Order Size Score** (base requirement): 2000+ contracts
2. **Insider Likelihood Score**: Market category analysis (awards, announcements)
3. **Volume Relative Score**: Trade size vs 24h volume (30%+)
4. **Dollar Value Score**: $500-$5000+ commitment
5. **Price Conviction Score**: Extreme prices (90¢+ or 10¢-)
6. **Timing Score**: New markets (<48 hours old)
7. **Coordination Score**: Pattern-based detection (3+ large trades in 10 min)

**Alert Threshold**: 0.80 suspicious score

See [docs/INSIDER_DETECTION_METHODOLOGY.md](docs/INSIDER_DETECTION_METHODOLOGY.md) for details.

## Key Thresholds

| Parameter | Value | Description |
|-----------|-------|-------------|
| Min Order Size | 2000 contracts | Trades below this are ignored |
| Whale Threshold | 10000 contracts | Massive order indicator |
| Alert Score | 0.80 | Suspicious score threshold |
| Min Dollar Value | $500 | Minimum trade value |
| Whale Dollar Value | $5000 | Serious money threshold |
| Volume Threshold | 30% | % of 24h volume |

## Output

### Alert Log (`data/alerts.log`)
```
2025-11-09 17:15:19 - WARNING - ALERT [SUSPICIOUS_TRADE] | 
Market: Will X win Best Album at the Grammys? | 
Ticker: GRAMMY-ALBUM-X | 
Score: 0.8500 | 
Trade ID: abc123 | 
BET: YES: Album X | 
Order Size: 3000 | 
Price: $0.45 | 
Insider Likelihood: HIGH | 
⚠️ COORDINATED TRADING DETECTED
```

### Market Dump (`all_markets_dump.txt`)
Auto-generated list of all markets with volume > 0 for manual verification.

## Documentation

- **[Insider Detection Methodology](docs/INSIDER_DETECTION_METHODOLOGY.md)**: Complete algorithm explanation
- **[Coordination Detection](docs/COORDINATION_DETECTION.md)**: Pattern-based detection details
- **[Market Fetching](docs/MARKET_FETCHING_EXPLAINED.md)**: How markets are retrieved

## Performance

- **Market Scan**: ~1-2 minutes for all active markets
- **Parallel Fetching**: 50 concurrent workers for market data
- **Trade Processing**: 6 parallel workers
- **Expected Alerts**: 10-50 per scan (with strict thresholds)

## Privacy & Limitations

- **No User Tracking**: Kalshi doesn't expose user IDs in public API
- **Pattern-Based**: Uses trading patterns instead of account age
- **Public Data Only**: Only analyzes publicly available trade data

## Troubleshooting

### No Alerts Generated
- Markets may have no recent trades
- Thresholds may be too strict (adjust in `config.py`)
- Check that trades are > 2000 contracts

### Import Errors
- Ensure you're in the project root directory
- Activate virtual environment
- Check Python path includes project root

### API Errors
- Verify API credentials in `.env`
- Check network connectivity
- Ensure you're using correct environment (PROD/DEMO)

## Development

### Running Tests
```bash
# Check imports
python -c "from src.whale_tracker import WhaleTracker; print('✓ Imports work')"

# Dry run
python main.py
# Press Ctrl+C after one cycle
```

### Adjusting Sensitivity
Lower thresholds in `config.py` for more alerts:
```python
large_order_absolute_threshold = 1000  # Was 2000
suspicious_score_threshold = 0.70       # Was 0.80
```

## License

Private project - not for distribution

## Version

v1.0.0 - November 2025

