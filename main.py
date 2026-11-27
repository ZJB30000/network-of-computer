import asyncio
import json
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "chat_history.sqlite3"
TIMEZONE = ZoneInfo("Asia/Shanghai")
ROOMS = [
    {"id": "general", "name": "综合讨论", "description": "课程与日常交流"},
    {"id": "course", "name": "课程交流", "description": "课程问题与实验交流"},
    {"id": "project", "name": "项目协作", "description": "小组项目协作"},
    {"id": "daily", "name": "日常闲聊", "description": "轻松交流"},
]
ROOM_BY_ID = {room["id"]: room for room in ROOMS}


def now_text() -> str:
    return datetime.now(TIMEZONE).isoformat(timespec="seconds")


@contextmanager
def open_database():
    connection = sqlite3.connect(DB_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database() -> None:
    with open_database() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id TEXT NOT NULL,
                nickname TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_room_id_id "
            "ON messages(room_id, id DESC)"
        )


def read_history(room_id: str, limit: int = 100) -> list[dict[str, Any]]:
    with open_database() as connection:
        rows = connection.execute(
            """SELECT id, room_id, nickname, content, created_at
               FROM messages WHERE room_id = ? ORDER BY id DESC LIMIT ?""",
            (room_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def save_message(room_id: str, nickname: str, content: str) -> dict[str, Any]:
    created_at = now_text()
    with open_database() as connection:
        cursor = connection.execute(
            "INSERT INTO messages(room_id, nickname, content, created_at) "
            "VALUES (?, ?, ?, ?)",
            (room_id, nickname, content, created_at),
        )
        message_id = cursor.lastrowid
    return {
        "id": message_id,
        "room_id": room_id,
        "nickname": nickname,
        "content": content,
        "created_at": created_at,
    }


class RoomConnections:
    # 记录每个聊天室当前有哪些连接，以及连接对应的昵称

    def __init__(self) -> None:
        self._members: dict[str, dict[WebSocket, str]] = {}

    async def add(self, room_id: str, websocket: WebSocket, nickname: str) -> None:
        await websocket.accept()
        self._members.setdefault(room_id, {})[websocket] = nickname

    def remove(self, room_id: str, websocket: WebSocket) -> Optional[str]:
        members = self._members.get(room_id, {})
        nickname = members.pop(websocket, None)
        if not members:
            self._members.pop(room_id, None)
        return nickname

    def names(self, room_id: str) -> list[str]:
        return list(self._members.get(room_id, {}).values())

    async def broadcast(self, room_id: str, payload: dict[str, Any]) -> None:
        members = list(self._members.get(room_id, {}).keys())
        if not members:
            return
        results = await asyncio.gather(
            *(socket.send_json(payload) for socket in members),
            return_exceptions=True,
        )
        for socket, result in zip(members, results):
            if isinstance(result, Exception):
                self.remove(room_id, socket)


connections = RoomConnections()


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="局域网聊天室", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/rooms")
async def list_rooms() -> list[dict[str, str]]:
    return ROOMS


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "lan-chat"}


@app.websocket("/ws/{room_id}")
async def chat_socket(websocket: WebSocket, room_id: str, nickname: str = "") -> None:
    if room_id not in ROOM_BY_ID:
        await websocket.close(code=1008, reason="聊天室不存在")
        return
    nickname = " ".join(nickname.strip().split())[:20]
    if not nickname:
        await websocket.close(code=1008, reason="昵称不能为空")
        return

    await connections.add(room_id, websocket, nickname)
    await websocket.send_json({"type": "history", "items": read_history(room_id)})
    await connections.broadcast(
        room_id,
        {
            "type": "presence",
            "members": connections.names(room_id),
            "notice": f"{nickname} 加入了聊天室",
        },
    )
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "message": "消息格式无效"})
                continue
            content = str(payload.get("content", "")).strip()
            if not content:
                continue
            if len(content) > 500:
                await websocket.send_json(
                    {"type": "error", "message": "单条消息最多 500 个字符"}
                )
                continue
            message = save_message(room_id, nickname, content)
            await connections.broadcast(room_id, {"type": "message", "item": message})
    except WebSocketDisconnect:
        pass
    finally:
        removed_nickname = connections.remove(room_id, websocket)
        if removed_nickname is not None:
            await connections.broadcast(
                room_id,
                {
                    "type": "presence",
                    "members": connections.names(room_id),
                    "notice": f"{removed_nickname} 离开了聊天室",
                },
            )
