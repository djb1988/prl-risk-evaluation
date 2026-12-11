#!/usr/bin/env python3
"""Build a treasury wheel offline in a disposable source copy and verify it.

Requires preinstalled pip/setuptools/wheel build tooling. These are build-time
tools; the resulting package has zero third-party runtime requirements.
"""
from __future__ import annotations

import argparse
from email.parser import Parser
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DATE_EPOCH = "315532800"  # 1980-01-01 UTC: ZIP's minimum reproducible timestamp.
sys.path.insert(0, str(ROOT))
from prl_treasury_concentration import __version__ as DISTRIBUTION_VERSION


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Directory for the treasury wheel")
    args = parser.parse_args()
    try:
        output = args.output.expanduser().resolve()
        output.mkdir(parents=True, exist_ok=True)
        source = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in sorted((ROOT/"prl_treasury_concentration").glob("*.py"))}
        inputs = dict(source)
        build_files = [name for name in ("pyproject.toml", "setup.py", "setup.cfg", "MANIFEST.in") if (ROOT/name).is_file()]
        inputs.update({name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in build_files})
        recipe_digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        build_tools = {name: version(name) for name in ("pip", "setuptools", "wheel")}
        manifest = {"schema_version": 1, "build_input_sha256": inputs, "build_recipe_sha256": recipe_digest,
                    "python_version": platform.python_version(), "build_tools": build_tools,
                    "source_date_epoch": int(SOURCE_DATE_EPOCH), "pythonhashseed": "0"}
        manifest_digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                                    ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()
        with tempfile.TemporaryDirectory(prefix="prl-treasury-wheel-") as temporary:
            stage = Path(temporary)
            for name in build_files:
                shutil.copy2(ROOT/name, stage/name)
            shutil.copytree(ROOT/"prl_treasury_concentration", stage/"prl_treasury_concentration",
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for name, digest in inputs.items():
                if hashlib.sha256((stage/name).read_bytes()).hexdigest() != digest:
                    raise RuntimeError(f"Staged build-input mismatch: {name}")
            command = [sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check",
                       "--no-cache-dir", "wheel", "--no-index", "--no-deps", "--no-build-isolation",
                       "--wheel-dir", str(output), str(stage)]
            # Only ordinary OS path variables are forwarded. API credentials,
            # package-index settings and arbitrary caller environment are not.
            build_env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR") if key in os.environ}
            build_env.update(SOURCE_DATE_EPOCH=SOURCE_DATE_EPOCH, PYTHONHASHSEED="0")
            proc = subprocess.run(command, env=build_env, capture_output=True, text=True, timeout=120)
            if proc.returncode:
                raise RuntimeError(f"Offline wheel build failed: {proc.stderr[-2000:]}")
        wheel = output/f"prl_treasury_concentration-{DISTRIBUTION_VERSION}-py3-none-any.whl"
        if not wheel.is_file():
            raise RuntimeError(f"Expected {DISTRIBUTION_VERSION} pure-Python wheel was not produced.")
        with zipfile.ZipFile(wheel) as archive:
            metadata_paths = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
            if len(metadata_paths) != 1:
                raise RuntimeError("Unexpected wheel metadata layout.")
            metadata = Parser().parsestr(archive.read(metadata_paths[0]).decode())
            requirements = metadata.get_all("Requires-Dist", [])
            if metadata["Version"] != DISTRIBUTION_VERSION or requirements:
                raise RuntimeError("Wheel version or zero-runtime-dependency check failed.")
            for name, digest in source.items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise RuntimeError(f"Wheel/source mismatch: {name}")
        print(json.dumps({
            "status": "OK", "package_version": metadata["Version"], "wheel": str(wheel),
            "wheel_bytes": wheel.stat().st_size, "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
            "runtime_requires_dist": requirements, "wheel_source_sha256": source,
            "build_tools": build_tools, "python_version": platform.python_version(), "pythonhashseed": "0",
            "build_input_sha256": inputs, "build_recipe_sha256": recipe_digest,
            "build_manifest": manifest, "build_manifest_sha256": manifest_digest,
            "build_stdout": proc.stdout, "build_stderr": proc.stderr,
            "source_date_epoch": int(SOURCE_DATE_EPOCH),
            "reproducibility_scope": "Identical source, Python and build-tool versions; fixed ZIP timestamp and Python hash seed.",
            "build_policy": "isolated pip config; no cache/index/dependencies/build isolation; verified disposable source tree",
            "publication": "none_private_local_artifact_only",
        }, indent=2, sort_keys=True))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, zipfile.BadZipFile, KeyError) as exc:
        print(json.dumps({"status": "BUILD_FAILED", "error": str(exc)[:2000]}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
