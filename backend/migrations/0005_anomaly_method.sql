-- Replace the legacy phase-based anomaly method label with a neutral name.
UPDATE anomalies SET method = 'ANOMALY_DETECTION' WHERE method = 'M2_DETECT_ANOMALIES';
