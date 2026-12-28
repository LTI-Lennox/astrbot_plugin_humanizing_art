import asyncio
import io
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import httpx
from PIL import Image

sys.path.append(str(Path(__file__).resolve().parents[2]))
from astrbot_plugin_humanizing_art.core.config_manager import Settings
from astrbot_plugin_humanizing_art.models.identity import Invalid
from astrbot_plugin_humanizing_art.modules.creation.providers import film, sticker_png
from astrbot_plugin_humanizing_art.modules.creation.service import CreationService


def event(umo="qq:FriendMessage:member", sender="member"):
    extras = {}
    return SimpleNamespace(
        unified_msg_origin=umo,
        get_self_id=lambda: "bot",
        get_sender_id=lambda: sender,
        get_group_id=lambda: "",
        is_private_chat=lambda: True,
        get_extra=extras.get,
        set_extra=extras.__setitem__,
        send=AsyncMock(),
        plain_result=lambda text: text,
    )


class CreationTests(IsolatedAsyncioTestCase):
    async def test_queue_releases_caller_and_retry_is_scope_bound(self):
        config = Settings(
            creation_enabled=True,
            creation_tools=True,
            creation_image_endpoint="https://images.example/v1",
        )
        runner = CreationService(
            SimpleNamespace(settings=config, config={"creation_image_key": "mock"}),
            Path("."),
            Mock(),
        )
        self.addAsyncCleanup(runner.close)
        original = event()
        release = asyncio.Event()
        deliver = AsyncMock()

        async def generate(*_args, **_kwargs):
            await release.wait()
            raise TimeoutError

        target = "astrbot_plugin_humanizing_art.modules.creation.service.draw"
        with patch(target, side_effect=generate):
            record = runner.submit(original, "image", "原创小猫", deliver)
            self.assertEqual(record.status, "排队")
            with self.assertRaises(Invalid):
                runner.find(event(umo="qq:FriendMessage:else"), record.number)
            with self.assertRaises(Invalid):
                runner.find(event(sender="other"), record.number)
            release.set()
            await asyncio.gather(*runner.tasks)
        self.assertIn("超时", record.error)
        original.send.assert_awaited_once()
        with patch(target, new_callable=AsyncMock, return_value=b"picture"):
            retry = runner.retry(original, record.number, deliver)
            await asyncio.gather(*runner.tasks)
        self.assertEqual(retry.status, "完成")
        deliver.assert_awaited_once_with("image", b"picture")
        listing = await runner.action({"action": "creation_jobs"})
        self.assertNotIn("原创小猫", str(listing))
        self.assertNotIn("mock", str(listing))

    async def test_video_poll_and_download_do_not_send_key_to_cdn(self):
        visits = []

        async def receive(request):
            visits.append(request)
            if request.method == "POST":
                self.assertIn(b'"mode":"text"', await request.aread())
                self.assertIn(b'"seconds":"5"', request.content)
                return httpx.Response(
                    200, json={"video_id": "video_123", "status": "queued"}
                )
            if request.url.path == "/agnesapi":
                self.assertEqual(request.url.params["video_id"], "video_123")
                return httpx.Response(
                    200,
                    json={
                        "status": "completed",
                        "url": "https://platform-outputs.agnes-ai.space/test.mp4",
                    },
                )
            self.assertNotIn("authorization", request.headers)
            return httpx.Response(200, content=b"\x00\x00\x00\x18ftypmock")

        target = "astrbot_plugin_humanizing_art.modules.creation.providers"
        client = httpx.AsyncClient(transport=httpx.MockTransport(receive))
        with TemporaryDirectory() as directory:
            with (
                patch(target + ".httpx.AsyncClient", return_value=client),
                patch(target + ".asyncio.sleep", new_callable=AsyncMock),
                patch(target + ".silent_video", new_callable=AsyncMock) as remux,
            ):
                path = await film(
                    Settings(), "mock", "路过街头", Path(directory), Mock()
                )
            self.assertEqual(path.name, "video.mp4")
            remux.assert_awaited_once()
        self.assertEqual(len(visits), 3)

    def test_sticker_has_transparent_canvas(self):
        sample = io.BytesIO()
        Image.new("RGBA", (25, 25), (255, 0, 0, 255)).save(sample, "PNG")
        with Image.open(io.BytesIO(sticker_png(sample.getvalue()))) as output:
            self.assertEqual(output.size, (512, 512))
            self.assertEqual(output.getpixel((0, 0))[3], 0)
