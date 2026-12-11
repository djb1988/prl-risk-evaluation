"""Install exactly the supplied wheels offline and verify public examples.

FastAPI and plotting run in the invoking development Python; every component
call goes to a fresh isolated virtualenv. Node and Go are used only if genuine
language runtimes are present. No package downloads or listening sockets.
"""
import argparse
from email.parser import BytesParser
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile

ROOT=Path(__file__).resolve().parent
EXPECTED={'prl-risk-component':'0.4.0','prl-treasury-concentration':'0.1.0','prl-fiduciary-evidence':'0.2.0'}


def run(command,env,timeout=60):
    result=subprocess.run(command,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          timeout=timeout,check=False,text=True)
    return {'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheel',type=Path,action='append',required=True)
    parser.add_argument('--output-dir',type=Path,default=ROOT/'verification')
    parser.add_argument('--benchmark-dir',type=Path,default=ROOT/'benchmarks')
    args=parser.parse_args()
    args.output_dir=args.output_dir.resolve();args.benchmark_dir=args.benchmark_dir.resolve()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    manifests=[];paths=[]
    for wheel in args.wheel:
        wheel=wheel.resolve();raw=wheel.read_bytes()
        with zipfile.ZipFile(wheel) as archive:
            metadata=[name for name in archive.namelist() if name.endswith('.dist-info/METADATA')]
            if len(metadata)!=1:raise ValueError('Wheel metadata is ambiguous')
            meta=BytesParser().parsebytes(archive.read(metadata[0]))
        distribution=meta['Name'].replace('_','-').lower()
        if distribution not in EXPECTED or meta['Version']!=EXPECTED[distribution] or meta.get_all('Requires-Dist',[]):
            raise ValueError('Unexpected wheel identity or runtime dependency')
        manifests.append({'distribution':distribution,'version':meta['Version'],'filename':wheel.name,
                          'sha256':hashlib.sha256(raw).hexdigest(),'runtime_requires_dist':[]})
        paths.append(str(wheel))
    if len(manifests)!=3 or {x['distribution'] for x in manifests}!=set(EXPECTED):
        raise ValueError('Supply each of the three accepted product wheels once')
    (args.output_dir/'wheels.json').write_text(json.dumps(manifests,indent=2,sort_keys=True)+'\n')
    fixture_manifest=json.loads((ROOT/'fixtures/MANIFEST.json').read_text())
    for row in fixture_manifest['fixtures']:
        if hashlib.sha256((ROOT/row['path']).read_bytes()).hexdigest()!=row['sha256']:
            raise ValueError('Fixture digest mismatch: '+row['path'])
    env={k:v for k,v in os.environ.items() if k not in {'PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','PRL_PYTHON'}}
    env['PYTHONDONTWRITEBYTECODE']='1';env['PYTHONHASHSEED']='0'
    results=[]
    with tempfile.TemporaryDirectory(prefix='prl-public-sdk-install-') as temporary:
        target=Path(temporary);venv.EnvBuilder(with_pip=True).create(target/'venv')
        python=target/'venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        installed=run([str(python),'-I','-m','pip','--isolated','--disable-pip-version-check','--no-cache-dir',
                       'install','--no-index','--no-deps',*paths],env)
        if installed['exit_code'] or installed['stderr']:
            raise RuntimeError('Offline wheel install failed: '+installed['stderr'])
        probe='''import importlib,importlib.metadata,json,pathlib,sys
rows=[]
for name in ['prl_risk_component','prl_treasury_concentration','prl_fiduciary_evidence']:
 m=importlib.import_module(name);p=pathlib.Path(m.__file__).resolve()
 rows.append({'module':name,'version':m.__version__,'inside_clean_venv':p.is_relative_to(pathlib.Path(sys.prefix).resolve()),'requires_dist':importlib.metadata.requires(name) or []})
print(json.dumps(rows,sort_keys=True))'''
        observed=run([str(python),'-I','-B','-c',probe],env)
        if observed['exit_code'] or observed['stderr']:raise RuntimeError('Installed import probe failed')
        modules=json.loads(observed['stdout'])
        if not all(row['inside_clean_venv'] and not row['requires_dist'] for row in modules):
            raise RuntimeError('Example must use the clean installed distributions')
        env['PRL_PYTHON']=str(python)
        def example(identifier,command):
            result=run(command,env)
            passed=result['exit_code']==0 and result['stderr']==''
            value=None
            try:
                value=json.loads(result['stdout'])
                passed=passed and value.get('status')=='PASS'
            except (ValueError,AttributeError):passed=False
            row={'id':identifier,'status':'PASS' if passed else 'FAILED','result':value,
                 'exit_code':result['exit_code'],'stderr':result['stderr']}
            if not passed:row['stdout']=result['stdout']
            results.append(row)
        for name in ('risk_v4','treasury_v1','evidence_batch'):
            example('python-'+name,[str(python),'-I','-B',str(ROOT/'python'/f'{name}.py')])
        node=shutil.which('node')
        node_version=None
        if node:
            node_probe=run([node,'--version'],env)
            node_version=node_probe['stdout'].strip()
            example('node-risk-v4',[node,str(ROOT/'node/risk_v4.mjs')])
            if node_version.startswith('v') and int(node_version[1:].split('.')[0])>=24:
                example('typescript-treasury-v1',[node,str(ROOT/'typescript/treasury_v1.ts')])
            else:
                results.append({'id':'typescript-treasury-v1','status':'UNEXECUTED','reason':'This example requires Node24 native type stripping or a separately configured compiler.'})
        else:
            results.extend({'id':name,'status':'UNEXECUTED','reason':'Node runtime is absent.'}
                           for name in ('node-risk-v4','typescript-treasury-v1'))
        framework={name:importlib.util.find_spec(name) is not None for name in ('fastapi','httpx')}
        if all(framework.values()):
            example('fastapi-risk-v4',[sys.executable,'-B',str(ROOT/'fastapi/check_adapter.py')])
        else:
            results.append({'id':'fastapi-risk-v4','status':'UNEXECUTED','reason':'Optional FastAPI/HTTPX development dependencies are absent.'})
        go=shutil.which('go');go_version=None
        if go:
            check=run([go,'version'],env);go_version=(check['stdout']+check['stderr']).strip()
            genuine=check['exit_code']==0 and go_version.startswith('go version go')
        else:genuine=False
        if genuine:
            go_env=dict(env,GOPROXY='off',GOSUMDB='off',GOTOOLCHAIN='local',GOCACHE=str(target/'gocache'))
            binary=target/('treasury.exe' if os.name=='nt' else 'treasury')
            compiled=run([go,'build','-trimpath','-o',str(binary),str(ROOT/'go/treasury/main.go')],go_env)
            if compiled['exit_code'] or compiled['stderr']:
                results.append({'id':'go-treasury-v1','status':'FAILED','reason':'Go compilation failed','compile':compiled})
            else:example('go-treasury-v1',[str(binary)])
        else:
            results.append({'id':'go-treasury-v1','status':'UNEXECUTED','reason':'No Go language toolchain was found. The available go command did not identify as the Go compiler.','runtime_probe':go_version})
        benchmark=run([str(python),'-I','-B',str(ROOT/'benchmark.py'),'--output-dir',str(args.benchmark_dir),
                       '--wheel-manifest',str(args.output_dir/'wheels.json')],env)
        plot=run([sys.executable,'-B',str(ROOT/'render_benchmark.py'),str(args.benchmark_dir/'synthetic_latency.json'),
                  str(args.benchmark_dir/'synthetic_latency.svg')],env) if benchmark['exit_code']==0 else {'exit_code':1,'stderr':'Benchmark failed.','stdout':''}
    failures=[row['id'] for row in results if row['status']=='FAILED']
    passed=sum(row['status']=='PASS' for row in results)
    status='PASS' if not failures and passed>=5 and benchmark['exit_code']==0 and not benchmark['stderr'] and plot['exit_code']==0 and not plot['stderr'] else 'FAILED'
    sources={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.rglob('*'))
             if p.is_file() and p.suffix in {'.py','.mjs','.ts','.go','.json'}
             and p.relative_to(ROOT).parts[0] not in {'verification','benchmarks'}}
    # Bind generated measurements/chart, human-readable guide and wheel manifest
    # as well as executable sources. The receipt excludes its own bytes only.
    public_files={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in sorted(ROOT.rglob('*')) if p.is_file()
                  and '__pycache__' not in p.parts and p.suffix!='.pyc'
                  and p.relative_to(ROOT).as_posix()!='verification/acceptance.json'}
    artifacts={name:sha for name,sha in public_files.items() if name not in sources}
    result={'schema_version':'1.0','status':status,'executed_pass_count':passed,'failed_examples':failures,
            'component_installation':{'offline':True,'no_dependencies':True,'source_checkout_not_imported':True,'modules':modules,'wheels':manifests},
            'examples':results,'environment':{'python':sys.version.split()[0],'node':node_version,
                                            'typescript_static_typecheck':'UNEXECUTED; native type stripping is execution, not typechecking.',
                                            'fastapi_optional_dependencies_present':framework},
            'benchmark_run':benchmark,'chart_run':plot,'source_sha256':sources,
            'artifact_sha256':artifacts,
            'publication_inventory':sorted(public_files),
            'scope':'Local synthetic examples and one benchmark run; no hosted endpoint, production integration, external connector, paid API or service SLA.'}
    (args.output_dir/'acceptance.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'status':status,'executed_pass_count':passed,'examples':[{k:v for k,v in row.items() if k in {'id','status','reason','stderr','stdout'}} for row in results],
                      'benchmark':benchmark,'chart':plot},sort_keys=True))
    raise SystemExit(0 if status=='PASS' else 1)


if __name__=='__main__':main()
