"""Measure fixed synthetic workloads from installed wheels; retain every sample.

API timings exclude JSON request decoding and response serialization. CLI
samples include interpreter startup, input parsing, calculation, serialization,
and process/pipe overhead. Neither series measures network service latency.
"""
import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

FIXTURES = Path(__file__).resolve().parent/'fixtures'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stats(samples):
    ordered = sorted(samples)
    return {'samples': len(samples), 'minimum_ns': min(samples),
            'median_ns': statistics.median(samples),
            'p95_nearest_rank_ns': ordered[math.ceil(0.95*len(ordered))-1],
            'maximum_ns': max(samples)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--wheel-manifest', type=Path, required=True)
    parser.add_argument('--api-samples', type=int, default=100)
    parser.add_argument('--cli-samples', type=int, default=25)
    args = parser.parse_args()
    if not 10 <= args.api_samples <= 10000 or not 10 <= args.cli_samples <= 1000:
        raise SystemExit('Use 10..10000 API samples and10..1000 CLI samples')
    from prl_risk_component import analyze_v4
    from prl_treasury_concentration import analyze
    from prl_fiduciary_evidence import create_audit_bundle
    wheels = json.loads(args.wheel_manifest.read_text())
    versions = {name: importlib.metadata.version(name) for name in (
        'prl-risk-component', 'prl-treasury-concentration', 'prl-fiduciary-evidence')}
    assert all(versions[row['distribution']] == row['version'] for row in wheels)
    specs = [
        ('risk-v4', 'prl-risk-component', 'v4_multicurrency.json', 'v4_multicurrency_expected.json',
         lambda request: {'status':'OK', 'result':analyze_v4(request)}, ['prl_risk_component.v4'],
         {'accounts':2, 'positions':4, 'fx_rates':3, 'sector_caps':2, 'asset_class_caps':3}),
        ('treasury-v1', 'prl-treasury-concentration', 'treasury_limits.json', 'treasury_limits_expected.json',
         lambda request: {'status':'OK', 'result':analyze(request)}, ['prl_treasury_concentration'],
         {'exposures':4, 'counterparties':3, 'groups':2, 'fx_rates':3}),
        ('evidence-batch-v2', 'prl-fiduciary-evidence', 'batch_request.json', 'batch_bundle.json',
         create_audit_bundle, ['prl_fiduciary_evidence.batch','generate'], {'records':3}),
    ]
    rows, series = [], []
    for name, distribution, input_name, expected_name, function, cli_args, shape in specs:
        raw = (FIXTURES/input_name).read_bytes()
        request = json.loads(raw)
        expected = json.loads((FIXTURES/expected_name).read_bytes())
        if name == 'evidence-batch-v2':
            shape['original_document_bytes'] = sum(len(r['document_json'].encode()) for r in request['records'])
        for mode, count, warmup in [('python_api', args.api_samples, 20), ('python_cli', args.cli_samples, 3)]:
            samples = []
            for index in range(-warmup, count):
                start = time.perf_counter_ns()
                if mode == 'python_api':
                    value = function(request)
                    elapsed = time.perf_counter_ns()-start
                else:
                    result = subprocess.run([sys.executable,'-I','-B','-m',*cli_args], input=raw,
                                            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5,check=False)
                    elapsed = time.perf_counter_ns()-start
                    if result.returncode != 0 or result.stderr:
                        raise RuntimeError('CLI benchmark did not complete cleanly')
                    value = json.loads(result.stdout)
                if value != expected:
                    raise AssertionError('A measured calculation differs from the full golden response')
                if index >= 0:
                    samples.append(elapsed)
                    rows.append({'workload':name,'distribution':distribution,'version':versions[distribution],
                                 'interface':mode,'sample_index':index,'elapsed_ns':elapsed,'input_sha256':sha(raw)})
            series.append({'workload':name,'distribution':distribution,'version':versions[distribution],
                           'interface':mode,'warmup_samples_excluded':warmup,'summary':stats(samples),
                           'samples_ns':samples,'fixture':input_name,'input_bytes':len(raw),
                           'input_sha256':sha(raw),'expected_fixture':expected_name,
                           'expected_sha256':sha((FIXTURES/expected_name).read_bytes()),'workload_shape':shape})
    cpu_model = 'unknown'
    cpuinfo = Path('/proc/cpuinfo')
    if cpuinfo.exists():
        cpu_model = next((line.split(':',1)[1].strip() for line in cpuinfo.read_text().splitlines()
                          if line.startswith('model name')), 'unknown')
    evidence = {
        'schema_version':'1.0', 'scope':'One local synthetic run; no service SLA, comparative vendor claim or production guarantee.',
        'clock':'time.perf_counter_ns', 'correctness_check':'Every warmup and timed result compared to the entire recorded fixture outside the timed interval.',
        'timing_boundaries':{
            'python_api':'Loaded request object to returned Python object; no request JSON decode, result JSON serialization, startup, network or wrapper validation.',
            'python_cli':'Parent subprocess.run through process exit and captured pipes; includes interpreter startup, input decode, calculation, output serialization and process/pipe overhead; excludes subsequent result comparison.'},
        'environment':{'python':sys.version.split()[0], 'python_implementation':platform.python_implementation(),
                       'os':platform.system(),'kernel':platform.release(),'machine':platform.machine(),
                       'cpu_model':cpu_model,'os_reported_cpu_count':os.cpu_count(),
                       'allocated_cpu_quota':'Not measured','contention':'Uncontrolled shared execution environment',
                       'network_in_measurement':False,'concurrency':1},
        'wheel_manifest':wheels,'series':series,
        'limits':['Only three small fixed fixtures were timed; this is not a scaling or worst-case benchmark.',
                  'No fees, credit assessments, financial correctness certification or market-data validation are inferred.',
                  'A different machine, Python version, workload or concurrent load may change all timings.'],
    }
    args.output_dir.mkdir(parents=True,exist_ok=True)
    (args.output_dir/'synthetic_latency.json').write_text(json.dumps(evidence,indent=2,sort_keys=True)+'\n')
    with (args.output_dir/'synthetic_latency.csv').open('w',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print(json.dumps({'status':'PASS','series':len(series),'raw_samples':len(rows),
                      'correctness_comparisons':sum(s['summary']['samples']+s['warmup_samples_excluded'] for s in series)},sort_keys=True))


if __name__ == '__main__': main()
