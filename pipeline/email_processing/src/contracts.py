"""Compatibility export for the canonical shared KubIQ contracts."""

from pipeline.shared.contracts import ExtractedTxn, RawEmail, Txn

__all__ = ["RawEmail", "ExtractedTxn", "Txn"]
