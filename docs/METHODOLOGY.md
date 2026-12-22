# Research methodology

This independent project screens public expenditure for review. It does not identify fraud or establish legal or purchasing-policy violations.

## Data provenance
Source: https://pcard.lacontroller.app/. Historical expected baseline: 113,121 rows, FY2023–2025, 276 positive transactions above $5,000 and approximately $31.3 million net (the interpretation of the published total as net must be checked). Preserve the original file without removing apparent duplicates. Fail closed on baseline mismatch; retain failed captures for inspection. Validate date parsing and cents separately before analysis.

## Methods
- Exact normalized duplicate candidates: department, merchant, date, amount, state and category. Repeated legitimate purchases may match.
- Same-day threshold crossings: positive charges from the same department and normalized merchant, each no greater than the threshold, whose sum exceeds it. The $1,000 and $5,000 thresholds are investigative scenarios rather than established limits.
- Peer outliers: log-positive amounts, group median and IQR/1.349, minimum 30 observations, department/category/year followed by category/year and year fallback. Zero-scale groups are not scored.
- Isolation Forest: deterministic retrospective model with log amounts, peer scores, frequency, same-day aggregates and contextual features. Top 1% is an analyst review budget, not an estimated fraud prevalence.
- Credits: exact offset candidates within a 90-day lookback; absence of a match is not proof of missing money.
- Vendor concentration: HHI based on gross positive expenditure and conservatively normalized vendor names.
- Aggregate monthly spending and threshold sensitivity.

## Evaluation
Synthetic inserted cases test rule behavior, not real-world precision. Future evaluation: temporal holdout, rank stability, injection experiments with known labels, blinded analyst review and independent corroboration. Retrospective features cannot be used for prospective evaluation without recomputation from past data only.

## Interpretation
Flagged positive value is not loss. Report unique flagged rows separately from overlapping per-rule counts. Obtain applicable card policies, receipts, procurement contracts and authorized exceptions before compliance conclusions. Avoid individual accusations. No full-population findings until acquisition passes validation.
