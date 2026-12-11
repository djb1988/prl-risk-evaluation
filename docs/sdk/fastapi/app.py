"""Local illustrative ASGI adapter, backed by a fixed installed-wheel CLI.

Authentication, tenant isolation, public deployment and production operations
are intentionally outside this example. No network service starts on import.
"""
import asyncio
import json
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

app = FastAPI(title='Local exact-input calculation example', docs_url=None, redoc_url=None)
MAX_INPUT = 4 * 1024 * 1024
MAX_OUTPUT = 8 * 1024 * 1024
TIMEOUT_SECONDS = 5
SLOTS = asyncio.Semaphore(4)


class BodyTooLarge(ValueError):
    pass


async def _body(request):
    chunks, length = [], 0
    async for chunk in request.stream():
        length += len(chunk)
        if length > MAX_INPUT:
            raise BodyTooLarge()
        chunks.append(chunk)
    return b''.join(chunks)


async def _read_limited(stream, maximum):
    chunks, length = [], 0
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            return b''.join(chunks)
        length += len(chunk)
        if length > maximum:
            raise ValueError('Child output exceeded the configured bound')
        chunks.append(chunk)


async def _run(raw):
    executable = os.environ.get('PRL_PYTHON')
    if not executable or not Path(executable).is_file():
        raise ValueError('PRL_PYTHON must identify the installed-wheel interpreter')
    process = await asyncio.create_subprocess_exec(
        executable, '-I', '-m', 'prl_risk_component.v4',
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE)
    tasks = []
    async def send_and_wait():
        process.stdin.write(raw)
        try:
            await process.stdin.drain()
        finally:
            process.stdin.close()
        return await process.wait()
    try:
        tasks = [asyncio.create_task(_read_limited(process.stdout, MAX_OUTPUT)),
                 asyncio.create_task(_read_limited(process.stderr, 4096)),
                 asyncio.create_task(send_and_wait())]
        stdout, stderr, code = await asyncio.wait_for(asyncio.gather(*tasks), TIMEOUT_SECONDS)
        return code, stdout, stderr
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def unavailable():
    return JSONResponse({'status': 'UNAVAILABLE', 'error': 'Local calculation did not complete.'}, status_code=503)


@app.post('/v4/analyze')
async def analyze(request: Request):
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        return JSONResponse({'status': 'INVALID_INPUT', 'error': 'Expected application/json.'}, status_code=415)
    try:
        raw = await asyncio.wait_for(_body(request), TIMEOUT_SECONDS)
    except BodyTooLarge:
        return JSONResponse({'status': 'INVALID_INPUT', 'error': 'Request exceeds 4MiB.'}, status_code=413)
    except (ValueError, asyncio.TimeoutError):
        return unavailable()
    # Forward raw bytes. Normal JSON parsing here would discard duplicate keys
    # before the component could reject them.
    acquired = False
    try:
        await asyncio.wait_for(SLOTS.acquire(), 1)
        acquired = True
        code, stdout, stderr = await _run(raw)
        if stderr:
            return unavailable()
        result = json.loads(stdout)
        if not isinstance(result, dict):
            return unavailable()
        if code == 2 and result.get('status') == 'INVALID_INPUT':
            return Response(stdout, status_code=400, media_type='application/json')
        body = result.get('result')
        if (code != 0 or result.get('status') != 'OK' or not isinstance(body, dict)
                or body.get('schema_version') != '4.0' or body.get('component_version') != '0.4.0'):
            return unavailable()
        return Response(stdout, status_code=200, media_type='application/json')
    except (OSError, ValueError, asyncio.TimeoutError):
        return unavailable()
    finally:
        if acquired:
            SLOTS.release()
