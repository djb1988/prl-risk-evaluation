"""Independent tree oracles, anchored mutation tests and bounded proof paths."""
import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from prl_fiduciary_evidence import (EvidenceError, canonical_json_bytes, create_audit_bundle,
    generate_inclusion_proof, verify_audit_bundle, verify_inclusion_proof, generate_suitability_receipt, __version__)
from prl_fiduciary_evidence import batch


def sample():return json.loads((ROOT/'examples/batch_request.json').read_text())
def encode(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(value):return hashlib.sha256(value).digest()
def request_n(n):
    d=sample();d['records']=[{'record_id':f'R{i:04d}','document_json':json.dumps({'index':i,'value':'1.25'})} for i in range(n)];return d


def oracle(bundle):
    domain=b'PRL-AUDIT-BUNDLE-V1\x00'
    leaves=[]
    for record in bundle['records']:
        leaves.append(sha(b'\x00'+domain+encode(record)))
    while len(leaves)>1:
        next_level=[]
        for i in range(0,len(leaves),2):
            next_level.append(sha(b'\x01'+domain+leaves[i]+leaves[i+1]) if i+1<len(leaves) else leaves[i])
        leaves=next_level
    header={k:v for k,v in bundle.items() if k not in {'records','tree_sha256','bundle_sha256'}}
    anchor=sha(b'\x02'+domain+encode(header)+leaves[0]).hex()
    return leaves[0].hex(),anchor


class BatchGenerationTests(unittest.TestCase):
    def test_three_leaf_tree_and_header_anchor_have_independent_oracles(self):
        bundle=create_audit_bundle(sample());tree,anchor=oracle(bundle)
        self.assertEqual(bundle['tree_sha256'],tree);self.assertEqual(bundle['bundle_sha256'],anchor)
        self.assertEqual(anchor,'69959d25712bc65ed0dde97688d0226a6b2011661cb3c2b44903ed86a042d3d3')

    def test_exact_original_bytes_and_canonical_document_hashes(self):
        data=sample();bundle=create_audit_bundle(data);source={r['record_id']:r['document_json'] for r in data['records']}
        for record in bundle['records']:
            original=source[record['record_id']].encode();doc=record['document']
            self.assertEqual(base64.b64decode(doc['content_base64']),original)
            self.assertEqual(doc['byte_length'],len(original))
            self.assertEqual(doc['raw_sha256'],hashlib.sha256(original).hexdigest())
            self.assertEqual(doc['canonical_sha256'],hashlib.sha256(encode(json.loads(original))).hexdigest())

    def test_deterministic_sorting_and_input_immutability(self):
        data=sample();saved=deepcopy(data);first=create_audit_bundle(data)
        self.assertEqual(data,saved);data['records'].reverse();self.assertEqual(create_audit_bundle(data),first)
        self.assertEqual([r['record_id'] for r in first['records']],sorted(r['record_id'] for r in first['records']))

    def test_whitespace_changes_raw_binding_and_anchor(self):
        first=create_audit_bundle(sample());data=sample();data['records'][0]['document_json']+='\n '
        second=create_audit_bundle(data)
        a,b=first['records'][0]['document'],second['records'][0]['document']
        self.assertEqual(a['canonical_sha256'],b['canonical_sha256']);self.assertNotEqual(a['raw_sha256'],b['raw_sha256'])
        self.assertNotEqual(first['bundle_sha256'],second['bundle_sha256'])

    def test_same_document_different_ids_is_unambiguous(self):
        data=request_n(2);data['records'][1]['document_json']=data['records'][0]['document_json']
        bundle=create_audit_bundle(data);self.assertNotEqual(batch._leaf(bundle['records'][0]),batch._leaf(bundle['records'][1]))

    def test_single_leaf_has_no_sibling_and_matches_oracle(self):
        bundle=create_audit_bundle(request_n(1));raw=encode(bundle);proof=generate_inclusion_proof(raw,'R0000')
        self.assertEqual(proof['audit_path'],[]);self.assertEqual(oracle(bundle),(bundle['tree_sha256'],bundle['bundle_sha256']))
        self.assertTrue(verify_inclusion_proof(encode(proof),expected_bundle_sha256=bundle['bundle_sha256'])['valid'])

    def test_proofs_for_odd_and_even_trees(self):
        for count in (2,3,4,5,6,7,8,9,16,17):
            bundle=create_audit_bundle(request_n(count));raw=encode(bundle)
            self.assertEqual(oracle(bundle),(bundle['tree_sha256'],bundle['bundle_sha256']))
            for i in range(count):
                proof=generate_inclusion_proof(raw,f'R{i:04d}')
                self.assertTrue(verify_inclusion_proof(encode(proof),expected_bundle_sha256=bundle['bundle_sha256'])['valid'],(count,i))

    def test_odd_final_leaf_is_promoted_without_duplicate_sibling(self):
        bundle=create_audit_bundle(request_n(5));proof=generate_inclusion_proof(encode(bundle),'R0004')
        self.assertEqual(len(proof['audit_path']),1)
        self.assertEqual(proof['audit_path'][0]['side'],'left')

    def test_maximum_count_and_logarithmic_proof_bound(self):
        bundle=create_audit_bundle(request_n(1024));raw=encode(bundle)
        for i in (0,511,1023):
            proof=generate_inclusion_proof(raw,f'R{i:04d}');self.assertEqual(len(proof['audit_path']),10)
            self.assertTrue(verify_inclusion_proof(encode(proof),expected_bundle_sha256=bundle['bundle_sha256'])['valid'])

    def test_original_v01_receipt_and_output_version_preserved(self):
        record=json.loads((ROOT/'examples/generate_record.json').read_text());receipt=generate_suitability_receipt(record)
        self.assertEqual(canonical_json_bytes(receipt),(ROOT/'examples/receipt.json').read_bytes())
        self.assertEqual(receipt['component_version'],'0.1.0');self.assertEqual(__version__,'0.2.0')


class BatchRejectionAndTamperTests(unittest.TestCase):
    def test_missing_anchor_is_not_a_self_consistency_success(self):
        raw=encode(create_audit_bundle(sample()))
        for anchor in (None,True,'','F'*64,'0'*63):
            with self.subTest(anchor=anchor),self.assertRaises(EvidenceError):verify_audit_bundle(raw,expected_bundle_sha256=anchor)
        with self.assertRaises(TypeError):verify_audit_bundle(raw)

    def test_wrong_validly_formatted_anchor_fails(self):
        bundle=create_audit_bundle(sample());result=verify_audit_bundle(encode(bundle),expected_bundle_sha256='0'*64)
        self.assertFalse(result['valid']);self.assertEqual(result['status'],'VERIFICATION_FAILED')

    def test_forged_content_with_rebuilt_tree_does_not_match_saved_anchor(self):
        original=create_audit_bundle(sample());altered=sample();altered['records'][0]['document_json']='{"household_total":"999"}'
        forged=create_audit_bundle(altered)
        result=verify_audit_bundle(encode(forged),expected_bundle_sha256=original['bundle_sha256'])
        self.assertFalse(result['valid'])

    def test_header_identity_timestamp_and_count_are_bound(self):
        original=create_audit_bundle(sample())
        for field,value in (('bundle_id','OTHER'),('issued_at','2026-12-11T12:00:00Z')):
            data=sample();data[field]=value;forged=create_audit_bundle(data)
            self.assertFalse(verify_audit_bundle(encode(forged),expected_bundle_sha256=original['bundle_sha256'])['valid'])
        broken=deepcopy(original);broken['record_count']=2
        self.assertFalse(verify_audit_bundle(encode(broken),expected_bundle_sha256=original['bundle_sha256'])['valid'])

    def test_self_consistent_other_proof_fails_original_anchor(self):
        original=create_audit_bundle(sample());data=sample();data['bundle_id']='OTHER';forged=create_audit_bundle(data)
        proof=generate_inclusion_proof(encode(forged),'TREASURY-001')
        self.assertFalse(verify_inclusion_proof(encode(proof),expected_bundle_sha256=original['bundle_sha256'])['valid'])

    def test_modified_metadata_hash_length_base64_and_extra_keys_fail(self):
        original=create_audit_bundle(sample());anchor=original['bundle_sha256']
        for mode in ('raw','canonical','length','bool_length','base64','media','extra'):
            broken=deepcopy(original);doc=broken['records'][0]['document']
            if mode=='raw':doc['raw_sha256']='0'*64
            elif mode=='canonical':doc['canonical_sha256']='0'*64
            elif mode=='length':doc['byte_length']+=1
            elif mode=='bool_length':doc['byte_length']=True
            elif mode=='base64':doc['content_base64']+='\n'
            elif mode=='media':doc['media_type']='text/plain'
            else:doc['extra']='not allowed'
            with self.subTest(mode=mode):self.assertFalse(verify_audit_bundle(encode(broken),expected_bundle_sha256=anchor)['valid'])

    def test_reordered_duplicate_and_missing_bound_records_fail(self):
        original=create_audit_bundle(sample())
        for mode in ('reversed','duplicate','missing'):
            broken=deepcopy(original)
            if mode=='reversed':broken['records'].reverse()
            elif mode=='duplicate':broken['records'][1]=deepcopy(broken['records'][0])
            else:broken['records'].pop()
            self.assertFalse(verify_audit_bundle(encode(broken),expected_bundle_sha256=original['bundle_sha256'])['valid'])

    def test_unsupported_header_versions_algorithms_and_shapes_fail(self):
        original=create_audit_bundle(sample())
        for key,value in (('schema_version','1.0'),('component_version','0.1.0'),('merkle_algorithm','sha256'),('record_count',True),('canonicalization','RFC8785')):
            broken=deepcopy(original);broken[key]=value
            self.assertFalse(verify_audit_bundle(encode(broken),expected_bundle_sha256=original['bundle_sha256'])['valid'])
        broken=deepcopy(original);broken['extra']=True
        self.assertFalse(verify_audit_bundle(encode(broken),expected_bundle_sha256=original['bundle_sha256'])['valid'])

    def test_missing_record_cannot_generate_proof(self):
        with self.assertRaises(EvidenceError):generate_inclusion_proof(encode(create_audit_bundle(sample())),'ABSENT')

    def test_bad_index_or_count_fails_proof(self):
        bundle=create_audit_bundle(sample());proof=generate_inclusion_proof(encode(bundle),'TREASURY-001')
        for key,value in (('leaf_index',-1),('leaf_index',3),('leaf_index',True),('leaf_index',0),('record_count',4),('record_count',0)):
            broken=deepcopy(proof);broken[key]=value
            self.assertFalse(verify_inclusion_proof(encode(broken),expected_bundle_sha256=bundle['bundle_sha256'])['valid'],(key,value))

    def test_bad_sibling_orientation_digest_missing_and_extra_path_fail(self):
        bundle=create_audit_bundle(request_n(4));proof=generate_inclusion_proof(encode(bundle),'R0000')
        for mode in ('direction','digest','missing','extra','shape','oversized'):
            broken=deepcopy(proof)
            if mode=='direction':broken['audit_path'][0]['side']='left'
            elif mode=='digest':broken['audit_path'][0]['sha256']='0'*64
            elif mode=='missing':broken['audit_path'].pop()
            elif mode=='extra':broken['audit_path'].append(deepcopy(broken['audit_path'][0]))
            elif mode=='shape':broken['audit_path'][0]['extra']=True
            else:broken['audit_path']=broken['audit_path']*6
            self.assertFalse(verify_inclusion_proof(encode(broken),expected_bundle_sha256=bundle['bundle_sha256'])['valid'],mode)

    def test_odd_tree_cannot_accept_duplicated_last_leaf_sibling(self):
        bundle=create_audit_bundle(request_n(3));proof=generate_inclusion_proof(encode(bundle),'R0002')
        proof['audit_path'].insert(0,{'side':'right','sha256':batch._leaf(proof['record']).hex()})
        self.assertFalse(verify_inclusion_proof(encode(proof),expected_bundle_sha256=bundle['bundle_sha256'])['valid'])

    def test_request_types_fields_and_duplicates(self):
        for bad in (None,[],{},True):
            with self.assertRaises(EvidenceError):create_audit_bundle(bad)
        for mode in ('extra','missing','schema','duplicate','bad_id'):
            data=sample()
            if mode=='extra':data['extra']=True
            elif mode=='missing':del data['bundle_id']
            elif mode=='schema':data['schema_version']=2
            elif mode=='duplicate':data['records'].append(deepcopy(data['records'][0]))
            else:data['records'][0]['record_id']='../bad'
            with self.subTest(mode=mode),self.assertRaises(EvidenceError):create_audit_bundle(data)

    def test_record_count_and_required_nonempty_records(self):
        for records in ([],None,{},[sample()['records'][0]]*1025):
            data=sample();data['records']=records
            with self.assertRaises(EvidenceError):create_audit_bundle(data)

    def test_document_must_be_original_strict_json_object_text(self):
        for bad in ({'a':1},b'{}','[]','null','true','{"a":1,"a":2}','{"x":1.0}','{"x":NaN}','{"x":1e2}','"\\ud800"'):
            data=sample();data['records'][0]['document_json']=bad
            with self.subTest(bad=bad),self.assertRaises(EvidenceError):create_audit_bundle(data)

    def test_invalid_timestamp_and_record_fields(self):
        for bad in ('2026-02-30T00:00:00Z','2026-12-10',True,None):
            data=sample();data['issued_at']=bad
            with self.assertRaises(EvidenceError):create_audit_bundle(data)
        data=sample();data['records'][0]['extra']=True
        with self.assertRaises(EvidenceError):create_audit_bundle(data)

    def test_document_byte_boundary(self):
        data=request_n(1);text='{"x":"'+'a'*(batch.MAX_RECORD_BYTES-8)+'"}'
        self.assertEqual(len(text.encode()),batch.MAX_RECORD_BYTES)
        data['records'][0]['document_json']=text;create_audit_bundle(data)
        data['records'][0]['document_json']=text+' '
        with self.assertRaises(EvidenceError):create_audit_bundle(data)

    def test_total_document_byte_boundary(self):
        text='{"x":"'+'a'*(batch.MAX_RECORD_BYTES-8)+'"}'
        data=request_n(32)
        for r in data['records']:r['document_json']=text
        bundle=create_audit_bundle(data);self.assertEqual(sum(x['document']['byte_length'] for x in bundle['records']),batch.MAX_TOTAL_DOCUMENT_BYTES)
        data['records'].append({'record_id':'EXTRA','document_json':'{}'})
        with self.assertRaises(EvidenceError):create_audit_bundle(data)

    def test_malformed_bundle_json_reports_failed_verification(self):
        for raw in (b'\xff',b'{',b'{"x":1,"x":2}',b'{"x":NaN}',b'[]'):
            result=verify_audit_bundle(raw,expected_bundle_sha256='0'*64)
            self.assertFalse(result['valid'])


class BatchCliTests(unittest.TestCase):
    def cli(self,args,raw):
        return subprocess.run([sys.executable,'-m','prl_fiduciary_evidence.batch',*args],input=raw,cwd=ROOT,capture_output=True,timeout=30)

    def test_generate_matches_fixture_without_newline(self):
        proc=self.cli(['generate'],json.dumps(sample()).encode())
        self.assertEqual(proc.returncode,0,proc.stderr);self.assertEqual(proc.stderr,b'')
        self.assertEqual(proc.stdout,(ROOT/'examples/batch_bundle.json').read_bytes())

    def test_proof_and_anchored_verification_cli(self):
        bundle=(ROOT/'examples/batch_bundle.json').read_bytes();anchor=json.loads(bundle)['bundle_sha256']
        generated=self.cli(['proof','--record-id','TREASURY-001'],bundle)
        self.assertEqual(generated.returncode,0,generated.stderr);self.assertEqual(generated.stdout,(ROOT/'examples/batch_proof.json').read_bytes())
        for operation,raw in (('verify',bundle),('verify-proof',generated.stdout)):
            proc=self.cli([operation,'--expected-bundle-sha256',anchor],raw)
            self.assertEqual(proc.returncode,0,proc.stderr);self.assertTrue(json.loads(proc.stdout)['valid']);self.assertEqual(proc.stderr,b'')

    def test_wrong_anchor_exit_one_and_missing_anchor_exit_two(self):
        bundle=(ROOT/'examples/batch_bundle.json').read_bytes()
        bad=self.cli(['verify','--expected-bundle-sha256','0'*64],bundle);self.assertEqual(bad.returncode,1);self.assertEqual(bad.stderr,b'')
        missing=self.cli(['verify'],bundle);self.assertEqual(missing.returncode,2);self.assertEqual(missing.stderr,b'')
        self.assertEqual(json.loads(missing.stdout)['status'],'INVALID_INPUT')

    def test_malformed_cli_input_is_structured(self):
        for raw in (b'{',b'\xff',b'{"x":NaN}',b'{"x":1,"x":2}'):
            proc=self.cli(['generate'],raw);self.assertEqual(proc.returncode,2);self.assertEqual(proc.stderr,b'')
            self.assertEqual(json.loads(proc.stdout)['status'],'INVALID_INPUT')


if __name__=='__main__':unittest.main()
