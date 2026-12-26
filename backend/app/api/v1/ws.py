import asyncio
import json
import uuid

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.deps import ACCESS_COOKIE_NAME
from app.core.database import SessionLocal
from app.models.auth import OrganizationMember, User
from app.models.operations import Branch
from app.models.scheduling import DisplayToken
from app.security.crypto import decode_token
from app.services.queue_engine import build_public_display_snapshot
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/ws", tags=["websocket"])


def _authenticate_ws(websocket: WebSocket, token_query: str | None) -> tuple[User | None, uuid.UUID | None]:
    raw_token = token_query or websocket.cookies.get(ACCESS_COOKIE_NAME)
    if not raw_token:
        return None, None
    try:
        payload = decode_token(raw_token, expected_type="access")
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        return None, None
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if not user or not user.is_active:
            return None, None
        return user, user.id


@router.websocket("/branch/{branch_id}")
async def ws_branch_updates(
    websocket: WebSocket,
    branch_id: uuid.UUID,
    token: str | None = Query(default=None),
) -> None:
    user, user_id = _authenticate_ws(websocket, token)
    if not user or not user_id:
        await websocket.close(code=4401, reason="Unauthorized")
        return

    with SessionLocal() as db:
        branch = db.get(Branch, branch_id)
        if not branch:
            await websocket.close(code=4404, reason="Branch not found")
            return
        if not user.is_platform_admin:
            member = db.execute(
                select(OrganizationMember).where(
                    OrganizationMember.organization_id == branch.organization_id,
                    OrganizationMember.user_id == user_id,
                    OrganizationMember.is_active.is_(True),
                )
            ).scalar_one_or_none()
            if not member:
                await websocket.close(code=4403, reason="Forbidden")
                return
        channel = f"org:{branch.organization_id}:branch:{branch.id}"

    await ws_manager.connect(channel, websocket)
    try:
        await websocket.send_text(json.dumps({"type": "CONNECTED", "channel": channel}))
        while True:
            try:
                msg = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                if msg == "ping":
                    await websocket.send_text(json.dumps({"type": "pong"}))
            except asyncio.TimeoutError:
                await websocket.send_text(json.dumps({"type": "heartbeat"}))
    except WebSocketDisconnect:
        pass
    finally:
        await ws_manager.disconnect(channel, websocket)


@router.websocket("/display/{display_token}")
async def ws_public_display(websocket: WebSocket, display_token: str) -> None:
    with SessionLocal() as db:
        dt = db.execute(
            select(DisplayToken).where(
                DisplayToken.token == display_token,
                DisplayToken.is_active.is_(True),
                DisplayToken.revoked_at.is_(None),
            )
        ).scalar_one_or_none()
        if not dt:
            await websocket.close(code=4404, reason="Invalid or revoked display token")
            return
        channel = f"display:branch:{dt.branch_id}"
        snapshot = build_public_display_snapshot(
            db,
            organization_id=dt.organization_id,
            branch_id=dt.branch_id,
            queue_id=dt.queue_id,
        )

    await ws_manager.connect(channel, websocket)
    try:
        await websocket.send_text(json.dumps({"type": "DISPLAY_SNAPSHOT", "data": snapshot}, default=str))
        while True:
            try:
                msg = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                if msg == "ping":
                    await websocket.send_text(json.dumps({"type": "pong"}))
            except asyncio.TimeoutError:
                await websocket.send_text(json.dumps({"type": "heartbeat"}))
    except WebSocketDisconnect:
        pass
    finally:
        await ws_manager.disconnect(channel, websocket)
