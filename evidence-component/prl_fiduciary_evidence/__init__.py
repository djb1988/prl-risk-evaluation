"""Data-integrity evidence only; no regulatory, authenticity or legal assurance."""
from .receipt import (
    EvidenceError,
    canonical_json_bytes,
    generate_suitability_receipt,
    verify_suitability_receipt,
)

__version__ = "0.2.0"
__all__ = [
    "EvidenceError", "canonical_json_bytes", "generate_suitability_receipt",
    "verify_suitability_receipt", "__version__",
]


def create_audit_bundle(request):
    from .batch import create_audit_bundle as implementation
    return implementation(request)


def generate_inclusion_proof(bundle_json, record_id):
    from .batch import generate_inclusion_proof as implementation
    return implementation(bundle_json, record_id)


def verify_audit_bundle(bundle_json, *, expected_bundle_sha256):
    from .batch import verify_audit_bundle as implementation
    return implementation(bundle_json, expected_bundle_sha256=expected_bundle_sha256)


def verify_inclusion_proof(proof_json, *, expected_bundle_sha256):
    from .batch import verify_inclusion_proof as implementation
    return implementation(proof_json, expected_bundle_sha256=expected_bundle_sha256)


__all__ += ["create_audit_bundle", "generate_inclusion_proof", "verify_audit_bundle", "verify_inclusion_proof"]
