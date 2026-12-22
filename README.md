# Los Angeles Municipal Financial Intelligence

Independent reproducible expenditure screening project, using public Los Angeles Controller purchasing-card data: https://pcard.lacontroller.app/.

## Evidence status
- Published baseline (December 21, 2026): 113,121 transactions, approximately $31.3 million and 276 transactions above $5,000, FY2023–2025.
- Full transaction export is not yet archived or verified.
- Anomaly flags are review candidates, not evidence of fraud, waste or policy violations.
- Synthetic fixtures and dashboard previews must never be treated as a population sample.

## Project objectives
1. Archive original exports with timestamps, SHA-256 manifests and completeness checks; preserve duplicate-looking records.
2. Perform exploratory and financial analysis, duplicate and split-purchase screening, peer-group robust outlier detection and Isolation Forest modeling.
3. Validate review candidates with applicable card policy, receipts and authorization evidence before making compliance claims.

## Acquisition
Run on an internet-connected host:
```bash
pip install -r requirements-acquisition.txt
python -m playwright install chromium
python acquire.py
```
The collector is intended to preserve raw exports and validate the historical dashboard baseline. Live acquisition is not yet verified. See the original project package for full analysis and tests.

## Research limitations
Thresholds are investigative benchmarks, not universal card limits. Flagged expenditure is not loss. No population-level anomaly rankings or accuracy claims are supported before the full data is acquired and validated.
