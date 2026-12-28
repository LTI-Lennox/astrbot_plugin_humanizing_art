"""Media generation adapters. Only validated, bounded media is sent to AstrBot."""

import asyncio
import io
import json
import re
import subprocess
from urllib.parse import urlsplit

import httpx
import imageio_ffmpeg
from PIL import Image, ImageOps

from ...models.identity import Invalid
from ..appearance.service import decode_image, normalize_photo

AGNES = "https://apihub.agnes-ai.com"
IMAGE_LIMIT = 24 * 1024 * 1024
VIDEO_LIMIT = 40 * 1024 * 1024
VIDEO_HOSTS = {"platform-outputs.agnes-ai.space", "apihub.agnes-ai.com"}


async def read_bytes(response, limit):
    response.raise_for_status()
    result = bytearray()
    async for chunk in response.aiter_bytes():
        if len(result) + len(chunk) > limit:
            raise Invalid("生成文件超过大小限制")
        result.extend(chunk)
    return bytes(result)


def sticker_png(data):
    with Image.open(io.BytesIO(data), formats=("PNG", "WEBP", "JPEG")) as image:
        if image.width * image.height > 20_000_000 or getattr(
            image, "is_animated", False
        ):
            raise Invalid("表情包源图片尺寸或格式无效")
        sticker = ImageOps.exif_transpose(image).convert("RGBA")
        sticker.thumbnail((480, 480))
        canvas = Image.new("RGBA", (512, 512))
        canvas.alpha_composite(
            sticker, ((512 - sticker.width) // 2, (512 - sticker.height) // 2)
        )
        output = io.BytesIO()
        canvas.save(output, "PNG")
        return output.getvalue()


async def draw(settings, key, prompt, *, sticker=False):
    options = {
        "model": settings.creation_sticker_model
        if sticker and settings.creation_sticker_model
        else settings.creation_image_model,
        "prompt": prompt,
        "size": "1024x1024" if sticker else settings.creation_image_size,
        "quality": settings.creation_image_quality,
        "n": 1,
        "output_format": "png",
    }
    if sticker:
        options["background"] = "transparent"
        options["prompt"] = (
            "创作一张原创聊天表情包。单个主体、清晰轮廓、透明背景、小尺寸下也易辨认。内容："
            + prompt
        )
    async with (
        httpx.AsyncClient(timeout=45, follow_redirects=False) as client,
        client.stream(
            "POST",
            settings.creation_image_endpoint.rstrip("/") + "/images/generations",
            headers={"Authorization": "Bearer " + key},
            json=options,
        ) as response,
    ):
        data = json.loads(await read_bytes(response, IMAGE_LIMIT))
    raw = decode_image(data["data"][0]["b64_json"], IMAGE_LIMIT)
    if sticker:
        return await asyncio.to_thread(sticker_png, raw)
    return await asyncio.to_thread(normalize_photo, raw, maximum=1600)


async def silent_video(source, target):
    executable = imageio_ffmpeg.get_ffmpeg_exe()
    process = await asyncio.create_subprocess_exec(
        executable,
        "-nostdin",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-c:v",
        "copy",
        "-an",
        "-map_metadata",
        "-1",
        "-movflags",
        "+faststart",
        str(target),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **(
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if hasattr(subprocess, "CREATE_NO_WINDOW")
            else {}
        ),
    )
    try:
        if await process.wait() != 0:
            raise Invalid("视频封装失败")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def film(settings, key, prompt, directory, progress):
    auth = {"Authorization": "Bearer " + key}
    options = {
        "model": settings.creation_video_model,
        "prompt": prompt + "\n请生成无声画面，不添加背景音乐或配音。",
        "mode": "text",
        "size": settings.creation_video_size,
        "seconds": str(settings.creation_video_seconds),
        "aspect_ratio": settings.creation_video_ratio,
        "n": 1,
    }
    async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
        async with client.stream(
            "POST", AGNES + "/v1/videos", headers=auth, json=options
        ) as response:
            job = json.loads(await read_bytes(response, 256 * 1024))
        video_id = job.get("video_id")
        if not isinstance(video_id, str) or not re.fullmatch(
            r"[\w.-]{1,128}", video_id, re.ASCII
        ):
            raise Invalid("视频服务未返回有效任务编号")
        while job.get("status") != "completed":
            if job.get("status") in ("failed", "cancelled", "expired"):
                raise Invalid("视频服务未能完成任务")
            amount = job.get("progress")
            if type(amount) is int:
                progress(max(0, min(amount, 99)))
            await asyncio.sleep(2)
            async with client.stream(
                "GET",
                AGNES + "/agnesapi",
                headers=auth,
                params={
                    "video_id": video_id,
                    "model_name": settings.creation_video_model,
                },
            ) as response:
                job = json.loads(await read_bytes(response, 256 * 1024))

        url = job.get("url", "")
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or parts.hostname not in VIDEO_HOSTS
            or parts.username is not None
            or parts.password is not None
            or parts.port not in (None, 443)
        ):
            raise Invalid("视频服务返回了无法验证的下载地址")
        progress(99)
        original = directory / "source.mp4"
        received = 0
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            with original.open("wb") as output:
                async for chunk in response.aiter_bytes():
                    received += len(chunk)
                    if received > VIDEO_LIMIT:
                        raise Invalid("视频超过 40 MB")
                    output.write(chunk)
        with original.open("rb") as source:
            if source.read(8)[4:8] != b"ftyp":
                raise Invalid("视频服务没有返回有效 MP4")
        result = directory / "video.mp4"
        await silent_video(original, result)
        return result
