"""Data-integrity evidence only; no regulatory, authenticity or legal assurance."""
from .receipt import (
    EvidenceError,
    canonical_json_bytes,
    generate_suitability_receipt,
    verify_suitability_receipt,
)

__version__ = "0.1.0"
__all__ = [
    "EvidenceError", "canonical_json_bytes", "generate_suitability_receipt",
    "verify_suitability_receipt", "__version__",
]
