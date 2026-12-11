"""Run real FastAPI/ASGI requests locally; no listening socket or hosted service."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import app as adapter

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'


async def main():
    raw = (FIXTURES/'v4_multicurrency.json').read_bytes()
    expected = json.loads((FIXTURES/'v4_multicurrency_expected.json').read_text())
    checks = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=adapter.app), base_url='http://local.example') as client:
        async def post(body, expected_status, name, content_type='application/json'):
            response = await client.post('/v4/analyze', content=body, headers={'content-type': content_type})
            assert response.status_code == expected_status, (name, response.status_code, response.text)
            checks.append(name)
            return response
        response = await post(raw, 200, 'installed_wheel_exact_success')
        assert response.json() == expected
        missing = json.loads(raw)
        del missing['fx_rates']['EUR']
        await post(json.dumps(missing), 400, 'missing_rate_maps_to_400')
        await post(b'{"schema_version":"4.0","schema_version":"4.0"}', 400, 'duplicate_keys_reach_engine')
        await post(b'x' * (adapter.MAX_INPUT + 1), 413, 'oversized_body_rejected')
        await post(raw, 415, 'content_type_required', 'text/plain')
        with patch.object(adapter, '_run', AsyncMock(side_effect=asyncio.TimeoutError)):
            await post(raw, 503, 'timeout_never_returns_success')
        with patch.object(adapter, '_run', AsyncMock(return_value=(0, b'{"status":"OK","result":{"schema_version":"3.0"}}', b''))):
            await post(raw, 503, 'unexpected_backend_version_rejected')
        with patch.object(adapter, '_run', AsyncMock(return_value=(0, b'not JSON', b''))):
            await post(raw, 503, 'malformed_backend_response_rejected')
    print(json.dumps({'status': 'PASS', 'example': 'fastapi-risk-v4', 'checks': checks,
                      'network_scope': 'In-process ASGI transport; no listening port.'}, sort_keys=True))


if __name__ == '__main__':
    asyncio.run(main())
