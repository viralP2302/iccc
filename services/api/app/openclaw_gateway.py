from __future__ import annotations

import json
from urllib.parse import urlparse

from websockets.asyncio.client import connect as ws_connect

from app.config import settings


class OpenClawGatewayError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _resolve_gateway_ws_urls() -> list[str]:
    parsed = urlparse(settings.resolved_openclaw_base_url)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    candidate_hosts = [host]
    if host in {"host.docker.internal", "localhost", "127.0.0.1"}:
        candidate_hosts.extend(["host.docker.internal", "127.0.0.1", "localhost"])
    else:
        candidate_hosts.extend(["127.0.0.1", "localhost", "host.docker.internal"])

    urls: list[str] = []
    for candidate_host in candidate_hosts:
        ws_url = f"{scheme}://{candidate_host}:{port}"
        if ws_url not in urls:
            urls.append(ws_url)
    return urls


def _resolve_gateway_session_key(session_key: str) -> str:
    normalized = session_key.strip()
    if normalized.startswith(("agent:", "hook:")):
        return normalized
    return f"hook:iam:{normalized}"


def _candidate_session_keys(session_key: str) -> list[str]:
    normalized = session_key.strip()
    resolved = _resolve_gateway_session_key(normalized)
    candidates: list[str] = []

    def add(value: str) -> None:
        if value and value not in candidates:
            candidates.append(value)

    add(normalized)
    add(resolved)

    if not normalized.startswith(("agent:", "hook:")):
        add(f"agent:main:{normalized}")
        add(f"hook:iam:{normalized}:planner")
        add(f"hook:iam:{normalized}:responder")
        add(f"hook:iam:{normalized}:planner:planner")
        add(f"hook:iam:{normalized}:responder:responder")
    elif normalized.startswith("hook:iam:"):
        base = normalized.removeprefix("hook:iam:")
        add(f"agent:main:{base}")
        add(f"{normalized}:planner")
        add(f"{normalized}:responder")
    elif normalized.startswith("agent:main:"):
        base = normalized.removeprefix("agent:main:")
        add(f"hook:iam:{base}")
        add(f"hook:iam:{base}:planner")
        add(f"hook:iam:{base}:responder")

    return candidates


def _extract_error(frame: dict) -> str:
    error = frame.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message
    return str(error or frame)


async def delete_session(session_key: str) -> bool:
    gateway_token = settings.resolved_openclaw_gateway_token
    gateway_session_keys = _candidate_session_keys(session_key)

    connect_payload = {
        "minProtocol": 3,
        "maxProtocol": 4,
        "client": {
            "id": "gateway-client",
            "version": "iam-orchestrator",
            "platform": "python",
            "mode": "backend",
        },
        "role": "operator",
        "scopes": ["operator.admin", "operator.read", "operator.write"],
        "caps": [],
        "commands": [],
        "permissions": {},
        "locale": "en-US",
        "userAgent": "iam-orchestrator",
    }
    if gateway_token:
        connect_payload["auth"] = {"token": gateway_token}

    connection_errors: list[str] = []
    for ws_url in _resolve_gateway_ws_urls():
        try:
            async with ws_connect(ws_url, open_timeout=5, close_timeout=5, max_size=2**20) as ws:
                challenge = json.loads(await ws.recv())
                if challenge.get("event") != "connect.challenge":
                    raise OpenClawGatewayError(f"Unexpected OpenClaw handshake frame: {challenge}")

                await ws.send(
                    json.dumps(
                        {
                            "type": "req",
                            "id": "connect-1",
                            "method": "connect",
                            "params": connect_payload,
                        }
                    )
                )
                connect_response = json.loads(await ws.recv())
                if not connect_response.get("ok"):
                    raise OpenClawGatewayError(_extract_error(connect_response), status_code=502)

                deleted_any = False
                for index, gateway_session_key in enumerate(gateway_session_keys, start=1):
                    delete_request_id = f"delete-{index}"
                    await ws.send(
                        json.dumps(
                            {
                                "type": "req",
                                "id": delete_request_id,
                                "method": "sessions.delete",
                                "params": {"key": gateway_session_key},
                            }
                        )
                    )

                    while True:
                        frame = json.loads(await ws.recv())
                        if frame.get("type") != "res" or frame.get("id") != delete_request_id:
                            continue
                        if not frame.get("ok"):
                            message = _extract_error(frame)
                            if "Session not found" in message:
                                break
                            raise OpenClawGatewayError(message, status_code=502)
                        payload = frame.get("payload") or {}
                        deleted_any = bool(payload.get("deleted")) or deleted_any
                        break
                return deleted_any
        except OpenClawGatewayError:
            raise
        except OSError as exc:
            connection_errors.append(f"{ws_url}: {exc}")
            continue
        except Exception as exc:
            raise OpenClawGatewayError(f"OpenClaw session delete failed: {exc}", status_code=502) from exc

    raise OpenClawGatewayError(
        "OpenClaw gateway is not reachable at any configured candidate URL. "
        f"Tried: {', '.join(_resolve_gateway_ws_urls())}. "
        f"Errors: {' | '.join(connection_errors)}",
        status_code=503,
    )
