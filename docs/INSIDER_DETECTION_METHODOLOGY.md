# Insider Trading Detection Methodology

## Overview
This document explains the improved methodology for detecting potential insider trading on Kalshi prediction markets.

## Core Philosophy: Multi-Signal Detection

The system uses a **multi-signal approach** where trades must pass multiple filters to trigger alerts:

1. **Hard filter**: Order must be genuinely large (500+ contracts OR 20%+ of volume)
2. **Context multipliers**: Market type and timing amplify suspicion
3. **Conviction signals**: Price behavior and dollar commitment add confidence

## Scoring Components

### 1. Order Size Score (0.0 - 1.0)
**Weight: Base requirement**

- **< 2000 contracts**: Score = 0.0 (rejected immediately)
- **2000-10000 contracts**: Score = 0.4 to 0.9 (linear scale)
- **10000+ contracts**: Score = 1.0 (mega whale threshold)

**Relative size boost**:
- **60%+ of 24h volume**: Score = 1.0 (market dominance)
- **30-60% of volume**: Score = 0.5 to 1.0
- **< 30% of volume**: No boost

### 2. Insider Likelihood Score (0.0 - 1.0)
**Weight: 1.5x multiplier (up to 50% boost)**

Market categories ranked by insider potential:

- **0.8**: Awards, announcements, corporate decisions, M&A, financial results
- **0.6**: Press conferences, product releases, investigations
- **0.4**: Political events, elections, legislation
- **0.0**: Weather, sports, public market predictions (actively penalized)

**Key change**: No baseline score - markets must match insider keywords or score 0.0

### 3. Volume Relative Score (0.0 - 1.0)
**Weight: Alternative base requirement**

- **< 2000 contracts**: Score = 0.0
- **60%+ of volume**: Score = 1.0
- **30-60% of volume**: Score = 0.5 to 1.0
- **< 30% of volume**: Score = 0.0

**Special case**: New markets with no volume give 1.0 for large orders (2000+)

### 4. Dollar Value Score (0.0 - 1.0)
**Weight: +0.10 bonus**

- **< $500**: Score = 0.0 (not serious money)
- **$500-$5000**: Score = 0.3 to 1.0
- **$5000+**: Score = 1.0 (serious financial commitment)

### 5. Price Conviction Score (0.0 - 1.0)
**Weight: +0.15 bonus**

Measures willingness to pay extreme prices:

- **Buying YES at 90¢+**: Score = 1.0 (extreme confidence)
- **Buying YES at 75¢+**: Score = 0.6
- **Buying NO at 10¢+**: Score = 1.0 (YES price < 10¢)
- **Buying NO at 25¢+**: Score = 0.6
- **Moderate prices**: Score = 0.0

### 6. Timing Score (0.0 - 1.0)
**Weight: 1.3x multiplier (up to 30% boost)**

- **< 24 hours old**: Score = 1.0 (brand new market)
- **24-48 hours old**: Score = 0.5 (recently opened)
- **> 48 hours old**: Score = 0.0

### 7. Coordination Score (0.0 - 1.0) **[NEW]**
**Weight: 1.3x multiplier (up to 30% boost)**

**Note**: Since Kalshi doesn't expose user IDs in public trade data, we detect coordination through trading patterns:

**Detection Criteria** (3+ large trades in 10 minutes):
- **0.9 score**: 80%+ trades on same side + similar sizes (within 20%)
- **0.7 score**: 80%+ trades on same side
- **0.4 score**: 60-80% trades on same side
- **0.0 score**: Less than 3 large trades or random distribution

**Rationale**: Multiple large traders acting simultaneously in the same direction suggests:
- Coordinated insider group
- Single actor splitting orders to avoid detection
- Information leak to multiple parties

**Example**: Three 2500-contract YES bets within 5 minutes = coordination score 0.7-0.9

## Final Scoring Algorithm

```python
# Step 1: Calculate base score (MUST be > 0)
base_score = max(order_size_score, volume_relative_score)

if base_score == 0.0:
    suspicious_score = 0.0  # REJECT - not a large order
else:
    # Step 2: Apply context multipliers
    insider_multiplier = 1.0 + (insider_likelihood_score * 0.5)     # 1.0x to 1.5x
    timing_multiplier = 1.0 + (timing_score * 0.3)                  # 1.0x to 1.3x
    coordination_multiplier = 1.0 + (coordination_score * 0.3)      # 1.0x to 1.3x [NEW]
    
    # Step 3: Add conviction bonuses
    conviction_bonus = price_conviction_score * 0.15  # Up to +0.15
    dollar_bonus = dollar_value_score * 0.1          # Up to +0.10
    
    # Step 4: Calculate final score
    suspicious_score = base_score * insider_multiplier * timing_multiplier * coordination_multiplier + conviction_bonus + dollar_bonus
    suspicious_score = min(1.0, suspicious_score)
```

## Alert Threshold

**Threshold: 0.80**

Only trades scoring 0.80+ trigger alerts. This typically means:
- Large order (2000+ contracts or 30%+ volume) AND
- High insider likelihood market (awards/announcements) OR
- New market timing + moderate insider likelihood OR
- Extreme price conviction + dollar commitment

## Examples

### High Score Example (0.95)
- 10000 contracts on Critics Choice Awards market
- Market opened 12 hours ago
- Price = $0.50
- **Scores**: base=1.0, insider=0.8, timing=1.0
- **Calculation**: 1.0 * 1.4 * 1.3 + bonuses = 0.95+

### Low Score Example (0.0)
- 1000 contracts on weather market
- **Scores**: base=0.0 (too small, need 2000+)
- **Result**: Immediate rejection

### Moderate Score Example (0.45 - no alert)
- 3000 contracts on generic election poll
- Market is 3 months old
- **Scores**: base=0.5, insider=0.4, timing=0.0
- **Calculation**: 0.5 * 1.2 * 1.0 = 0.6
- **Result**: Below 0.80 threshold, no alert

## Key Improvements Over Old System

1. **Hard size filter**: Now requires 2000+ contracts (was 500), eliminating 99%+ of noise
2. **No baseline scores**: Markets/trades must earn their scores through signals
3. **Multi-signal requirement**: Can't trigger on size alone - need context
4. **Category filtering**: Sports/weather actively penalized
5. **Conviction signals**: Price and dollar commitment add confidence
6. **Multiplicative + additive**: Strong signals multiply, conviction adds

## Expected Results

- **V1 (threshold=100)**: 58,000+ alerts per run (way too much noise)
- **V2 (threshold=500)**: 346,000+ alerts per run (still way too much!)
- **V3 (threshold=2000)**: 10-50 alerts per run (only mega whales)
- **Precision**: Very high - only massive suspicious trades
- **Recall**: Lower - will miss small/medium insider trades, but focuses on actionable signals

## Tuning Parameters

All thresholds are configurable in `config.py`:

- `large_order_absolute_threshold`: Minimum contracts (default: 2000)
- `whale_order_threshold`: Massive order threshold (default: 10000)
- `large_order_relative_threshold`: % of volume (default: 0.30)
- `whale_relative_threshold`: % of volume for whale (default: 0.60)
- `suspicious_score_threshold`: Alert threshold (default: 0.80)
- `min_dollar_value`: Minimum $ commitment (default: $500)
- `whale_dollar_value`: Whale $ threshold (default: $5000)
- `new_market_hours`: Fresh market window (default: 48)

**Current settings are VERY STRICT** - designed to catch only the most massive whale trades.
Adjust these based on your tolerance for false positives vs false negatives.

