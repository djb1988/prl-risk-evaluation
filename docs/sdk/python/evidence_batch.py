"""Create a deterministic bundle and check an inclusion proof against a fixed anchor."""
import json
from pathlib import Path
from prl_fiduciary_evidence import (create_audit_bundle, generate_inclusion_proof,
                                    verify_audit_bundle, verify_inclusion_proof)
from prl_fiduciary_evidence.receipt import canonical_json_bytes

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'
# Retained out of band for this synthetic fixture. Never trust an anchor merely
# because it is present in an incoming bundle/proof that is being verified.
TRUSTED_ANCHOR = '69959d25712bc65ed0dde97688d0226a6b2011661cb3c2b44903ed86a042d3d3'
request = json.loads((FIXTURES / 'batch_request.json').read_text())
bundle = create_audit_bundle(request)
assert bundle == json.loads((FIXTURES / 'batch_bundle.json').read_text())
bundle_raw = canonical_json_bytes(bundle)
verification = verify_audit_bundle(bundle_raw, expected_bundle_sha256=TRUSTED_ANCHOR)
assert verification == json.loads((FIXTURES / 'batch_verification.json').read_text())
proof = generate_inclusion_proof(bundle_raw, 'TREASURY-001')
assert proof == json.loads((FIXTURES / 'batch_proof.json').read_text())
proof_raw = canonical_json_bytes(proof)
assert verify_inclusion_proof(proof_raw, expected_bundle_sha256=TRUSTED_ANCHOR)['valid'] is True
assert verify_inclusion_proof(proof_raw, expected_bundle_sha256='0' * 64)['valid'] is False
print(json.dumps({'status': 'PASS', 'example': 'python-evidence-batch',
                  'record_count': bundle['record_count'], 'bundle_anchor': TRUSTED_ANCHOR,
                  'inclusion_record_id': 'TREASURY-001', 'wrong_anchor_rejected': True}, sort_keys=True))
