# Frozen email-processing evaluation splits

Source dataset: `data/email_processing/synthetic/stage5_v010_50_final` (generator 0.10.0, seed 42). Assignment seed 42; deterministic sorted-then-shuffle with `random.Random(42)`, requested 70/15/15, rounded train and validation sizes with remainder test.

| File | Entity | Train/validation/test entities | Actual ratios | Source rows train/validation/test |
|---|---|---:|---:|---:|
| `splits_family.csv` | `sender_family_id` | 28/6/6 of 40 | 70.0%/15.0%/15.0% | 69,362/14,447/6,574 emails |
| `splits_merchant.csv` | `merchant_norm` | 30/6/7 of 43 | 69.8%/14.0%/16.3% | 55,031/16,165/11,446 transaction rows |
| `splits_user.csv` | `user_id` | 35/8/7 of 50 | 70.0%/16.0%/14.0% | 63,551/14,082/12,750 emails |

Family grouping is used for E1/E2; merchant grouping for categorisation; user grouping for user-level evaluation. Prior CSVs were preserved as `*.pre_stage5` before the family and merchant assignments were refreshed because they omitted current entities. User assignments already covered all users.

## ID-only portability exports

`data/splits/e3_split_v1.csv` is a two-column (`merchant_norm,split`) export of the existing `splits_merchant.csv` assignment. `data/splits/user_split_v1.csv` is the corresponding `user_id,split` export of `splits_user.csv`. These are lossless projections: no entity was re-assigned. Each has a sibling JSON file recording source path/hash, seed, requested ratios, actual entity counts, and manifest SHA-256. The E1 manifest is `data/splits/e1_split_v2.csv` with metadata in `data/splits/e1_split_v2.json`.

The historical validation helper `docs/scripts/validate_split_manifests.py` is **not included in this checkout**: there is no `docs/scripts` directory, so the command `python docs/scripts/validate_split_manifests.py` cannot run here. Do not recreate it from memory. The manifests and their JSON sidecars are the authoritative record: each sidecar stores the source path and hash, the seed, the requested ratios, the actual entity counts and the manifest SHA-256, so the hashes can be checked directly with `sha256sum`.
