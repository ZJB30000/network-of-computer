from __future__ import annotations

import asyncio
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

import httpx
import uvicorn
import websockets

import main


class ChatAcceptanceTests(unittest.TestCase):
    def run_server(self, exercise):
        with tempfile.TemporaryDirectory(prefix="lan-chat-acceptance-") as directory:
            original_db = main.DB_PATH
            main.DB_PATH = Path(directory) / "acceptance.sqlite3"
            main.connections._members.clear()
            config = uvicorn.Config(
                main.app,
                host="127.0.0.1",
                port=0,
                log_level="error",
                access_log=False,
            )
            server = uvicorn.Server(config)
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 10
                while not server.started and time.monotonic() < deadline:
                    if not thread.is_alive():
                        self.fail("Uvicorn stopped before startup")
                    time.sleep(0.02)
                self.assertTrue(server.started, "Uvicorn did not start within 10 seconds")
                port = server.servers[0].sockets[0].getsockname()[1]
                exercise(port, Path(directory) / "acceptance.sqlite3")
            finally:
                server.should_exit = True
                thread.join(timeout=5)
                main.DB_PATH = original_db
                main.connections._members.clear()

    def test_health_and_room_list(self):
        def exercise(port, _db_path):
            with httpx.Client(trust_env=False, base_url=f"http://127.0.0.1:{port}") as client:
                health = client.get("/api/health")
                rooms = client.get("/api/rooms")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json()["status"], "ok")
            self.assertEqual(rooms.status_code, 200)
            self.assertEqual(
                [room["id"] for room in rooms.json()],
                ["general", "course", "project", "daily"],
            )

        self.run_server(exercise)

    def test_live_delivery_room_isolation_presence_and_history(self):
        def exercise(port, db_path):
            asyncio.run(self.exercise_live_flow(port, db_path))

        self.run_server(exercise)

    async def exercise_live_flow(self, port: int, db_path: Path) -> None:
        root = f"ws://127.0.0.1:{port}/ws"
        async with websockets.connect(f"{root}/general?nickname=Alice", proxy=None) as alice:
            self.assertEqual(json.loads(await asyncio.wait_for(alice.recv(), 2))["type"], "history")
            first_presence = json.loads(await asyncio.wait_for(alice.recv(), 2))
            self.assertEqual(first_presence["members"], ["Alice"])

            async with websockets.connect(f"{root}/general?nickname=Bob", proxy=None) as bob:
                self.assertEqual(json.loads(await asyncio.wait_for(bob.recv(), 2))["type"], "history")
                alice_presence = json.loads(await asyncio.wait_for(alice.recv(), 2))
                bob_presence = json.loads(await asyncio.wait_for(bob.recv(), 2))
                self.assertCountEqual(alice_presence["members"], ["Alice", "Bob"])
                self.assertCountEqual(bob_presence["members"], ["Alice", "Bob"])

                async with websockets.connect(f"{root}/course?nickname=Chen", proxy=None) as chen:
                    self.assertEqual(json.loads(await asyncio.wait_for(chen.recv(), 2))["type"], "history")
                    course_presence = json.loads(await asyncio.wait_for(chen.recv(), 2))
                    self.assertEqual(course_presence["members"], ["Chen"])

                    await alice.send(json.dumps({"content": "同房间实时消息"}, ensure_ascii=False))
                    alice_message, bob_message = await asyncio.gather(
                        asyncio.wait_for(alice.recv(), 2),
                        asyncio.wait_for(bob.recv(), 2),
                    )
                    for raw in (alice_message, bob_message):
                        payload = json.loads(raw)
                        self.assertEqual(payload["type"], "message")
                        self.assertEqual(payload["item"]["content"], "同房间实时消息")
                    with self.assertRaises(asyncio.TimeoutError):
                        await asyncio.wait_for(chen.recv(), 0.2)

                    await chen.send(json.dumps({"content": "课程房间独立消息"}, ensure_ascii=False))
                    course_message = json.loads(await asyncio.wait_for(chen.recv(), 2))
                    self.assertEqual(course_message["item"]["content"], "课程房间独立消息")
                    with self.assertRaises(asyncio.TimeoutError):
                        await asyncio.wait_for(alice.recv(), 0.2)
                    with self.assertRaises(asyncio.TimeoutError):
                        await asyncio.wait_for(bob.recv(), 0.2)

                await alice.close()
                leave_event = json.loads(await asyncio.wait_for(bob.recv(), 2))
                self.assertEqual(leave_event["type"], "presence")
                self.assertEqual(leave_event["members"], ["Bob"])

        async with websockets.connect(f"{root}/general?nickname=Dave", proxy=None) as dave:
            history = json.loads(await asyncio.wait_for(dave.recv(), 2))
            self.assertEqual(history["type"], "history")
            self.assertEqual([item["content"] for item in history["items"]], ["同房间实时消息"])
            presence = json.loads(await asyncio.wait_for(dave.recv(), 2))
            self.assertEqual(presence["members"], ["Dave"])

        with main.open_database() as connection:
            rows = connection.execute(
                "SELECT room_id, content FROM messages ORDER BY id"
            ).fetchall()
        self.assertEqual(
            [(row["room_id"], row["content"]) for row in rows],
            [("general", "同房间实时消息"), ("course", "课程房间独立消息")],
        )

    def test_nickname_and_message_boundaries(self):
        def exercise(port, _db_path):
            asyncio.run(self.exercise_boundaries(port))

        self.run_server(exercise)

    async def exercise_boundaries(self, port: int) -> None:
        root = f"ws://127.0.0.1:{port}/ws"
        long_name = "甲" * 25
        async with websockets.connect(
            f"{root}/general?nickname={quote(long_name)}", proxy=None
        ) as client:
            await asyncio.wait_for(client.recv(), 2)
            presence = json.loads(await asyncio.wait_for(client.recv(), 2))
            self.assertEqual(len(presence["members"][0]), 20)

            await client.send(json.dumps({"content": "界" * 501}, ensure_ascii=False))
            too_long = json.loads(await asyncio.wait_for(client.recv(), 2))
            self.assertEqual(too_long["type"], "error")

            await client.send(json.dumps({"content": "界" * 500}, ensure_ascii=False))
            accepted = json.loads(await asyncio.wait_for(client.recv(), 2))
            self.assertEqual(accepted["type"], "message")
            self.assertEqual(len(accepted["item"]["content"]), 500)

        invalid_uri = f"{root}/unknown?nickname=Nobody"
        with self.assertRaises(websockets.exceptions.InvalidStatus):
            async with websockets.connect(invalid_uri, proxy=None):
                pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
