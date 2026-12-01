from fastapi.responses import JSONResponse

from ..services.operations import OpResponse


def operation_response(resp: OpResponse) -> JSONResponse:
    """Stored responses are replayed verbatim; replays carry Idempotent-Replay: true."""
    headers = {"Idempotent-Replay": "true"} if resp.replayed else {}
    return JSONResponse(status_code=resp.http_status, content=resp.body, headers=headers)
