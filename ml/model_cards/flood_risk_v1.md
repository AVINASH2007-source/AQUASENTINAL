# VELLAMAI Flood Risk Model Card — `vellamai-risk-v1-2026-12-28`

> [!WARNING]
> **Synthetic Benchmark Model — NOT Validated for Live Operations.** This artifact was trained on simulated coastal monsoon data (`synthetic_benchmark`). It must NOT be represented as a verified real-world flood forecast.


## Summary
- **Selected model**: `RandomForestEnsemble`
- **Trained at (UTC)**: `2026-12-28T05:45:36+00:00`
- **Risk classes**: `Low`, `Moderate`, `High`, `Critical`
- **Data provenance**: `synthetic_benchmark` (`is_synthetic=True`)
- **Validation status**: `unvalidated_prototype` (requires independent historical field validation)

## Data Pipeline
- **Input rows**: 2400
- **Retained rows**: 2400
- **Missing values imputed (median)**: 78
- **Split (chronological)**: Train 1560 / Validation 360 / Test 480

## Model Comparison (Held-Out Test Split)
| Model | Macro-F1 | Weighted-F1 | Critical Recall | Brier Score | ECE | Ordinal MAE |
|---|---:|---:|---:|---:|---:|---:|
| WeightedBaseline | 0.8769 | 0.8692 | 0.9204 | 0.2267 | 0.1488 | 0.1313 |
| SoftmaxLogisticRegression | 0.8496 | 0.8360 | 0.9381 | 0.2431 | 0.0304 | 0.1646 |
| RandomForestEnsemble | 0.8873 | 0.8815 | 0.9558 | 0.1669 | 0.0296 | 0.1187 |

## Per-Class Test Metrics (`RandomForestEnsemble`)
| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Low | 0.9449 | 0.7792 | 0.8541 | 154 |
| Moderate | 0.7857 | 0.9103 | 0.8435 | 145 |
| High | 0.8514 | 0.9265 | 0.8873 | 68 |
| Critical | 0.9730 | 0.9558 | 0.9643 | 113 |

## Top Feature Importances
| Feature | Description | Importance |
|---|---|---:|
| `water_level_pct_of_baseline` | Water level vs baseline | 0.1827 |
| `water_level_cm` | Water level (cm) | 0.1651 |
| `water_level_rate_cm_hr` | Water-level rise rate (cm/h) | 0.1030 |
| `antecedent_wetness_index` | Antecedent wetness index | 0.0809 |
| `rain_24h_mm` | 24-hour rainfall (mm) | 0.0724 |
| `rain_6h_mm` | 6-hour rainfall (mm) | 0.0617 |
| `low_lying_indicator` | Low-lying terrain indicator | 0.0559 |
| `water_level_delta_6h_cm` | 6-hour water-level change (cm) | 0.0535 |

## Documented Limitations & Safety Constraints
- Prototype model trained on an explicitly labelled synthetic coastal monsoon benchmark unless replaced with verified historical flood-gauge records.
- Risk classes (Low, Moderate, High, Critical) and score thresholds (0.25 / 0.50 / 0.75) are prototype decision bands, NOT official NDMA/IMD flood warning standards.
- Does not perform 2D hydrodynamic/hydraulic flood routing or street-level inundation depth simulation.
- Does not include live stormwater drainage blockage, reservoir sluice releases, tidal surge, or pumping-station status.
- Missing rainfall, water-level, or DEM elevation inputs degrade confidence and fall back to neutral defaults.
- Never use model outputs to automatically trigger public evacuation orders or dispatch rescue teams without authorized human officer review.
