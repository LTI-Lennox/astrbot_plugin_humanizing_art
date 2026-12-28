"""Bounded background jobs with same-event delivery and owner-bound retry."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx

from ...models.identity import Conflict, Invalid, clean
from .providers import draw, film

KINDS = {"image": "图片", "video": "视频", "sticker": "表情包"}
BUSY = {"排队", "生成中", "发送中"}
TOOL_MARK = "astrbot_plugin_humanizing_art.creation"


@dataclass
class Job:
    number: str
    kind: str
    prompt: str
    owner: tuple[str, str, str]
    status: str = "排队"
    progress: int | None = None
    error: str = ""

    def public(self):
        return {
            "id": self.number,
            "kind": KINDS[self.kind],
            "status": self.status,
            "progress": self.progress,
            "error": self.error,
        }


class CreationService:
    def __init__(self, identity, directory, logger):
        self.identity = identity
        self.directory = directory
        self.logger = logger
        self.jobs = {}
        self.tasks = set()
        self.slots = asyncio.Semaphore(2)
        self.closed = False

    def secret(self, media):
        return (self.identity.config or {}).get(f"creation_{media}_key", "")

    async def action(self, payload):
        if payload["action"] == "creation_jobs":
            return {
                "jobs": [job.public() for job in reversed(self.jobs.values())],
                "image_key_set": bool(self.secret("image")),
                "video_key_set": bool(self.secret("video")),
            }
        media = payload.get("media")
        if media not in ("image", "video"):
            raise Invalid("未知的创作服务")
        value = clean(payload.get("key", ""), "API Key", 512, optional=True)
        if value and not value.isascii():
            raise Invalid("请检查 API Key")
        async with self.identity._settings_lock:
            if (
                self.identity.config is None
                or not await self.identity.config.save_config_async(
                    {f"creation_{media}_key": value}
                )
            ):
                raise Conflict("密钥未保存，请刷新后重试")
        return {"key_set": bool(value)}

    @staticmethod
    def owner(event):
        owner = (
            str(event.unified_msg_origin or ""),
            str(event.get_self_id() or ""),
            str(event.get_sender_id() or ""),
        )
        if not all(owner):
            raise Invalid("无法确认当前会话或发言人")
        return owner

    def find(self, event, number):
        job = self.jobs.get(number.strip().lower())
        if not job or job.owner != self.owner(event):
            raise Invalid("当前会话没有这个任务")
        return job

    def submit(self, event, kind, prompt, deliver, *, tool=False):
        settings = self.identity.settings
        if (
            self.closed
            or not settings.creation_enabled
            or (tool and not settings.creation_tools)
        ):
            raise Invalid("创作功能未启用")
        if (
            event.get_group_id() or not event.is_private_chat()
        ) and not settings.creation_group:
            raise Invalid("当前仅允许私聊创作")
        if not isinstance(kind, str) or kind not in KINDS:
            raise Invalid("类型须为 image、video 或 sticker")
        if tool and event.get_extra(TOOL_MARK):
            raise Invalid("本轮已提交创作任务")
        if isinstance(prompt, str):
            prompt = prompt.replace("\r\n", "\n").replace("\n", " ")
        prompt = clean(prompt, "创作提示词", 1800)
        owner = self.owner(event)
        media = "video" if kind == "video" else "image"
        key = self.secret(media)
        if not key or (media == "image" and not settings.creation_image_endpoint):
            raise Invalid(f"请在创作页面配置{KINDS[media]}服务")
        active = [job for job in self.jobs.values() if job.status in BUSY]
        if len(active) >= 8:
            raise Invalid("创作队列已满，请稍后再试")
        if any(job.owner == owner for job in active):
            raise Invalid("当前已有生成任务，请等它完成")
        while len(self.jobs) >= 50:
            oldest = next(i for i, job in self.jobs.items() if job.status not in BUSY)
            del self.jobs[oldest]
        number = uuid4().hex[:10]
        job = Job(number, kind, prompt, owner)
        self.jobs[number] = job
        if tool:
            event.set_extra(TOOL_MARK, True)
        task = asyncio.create_task(self._run(event, job, settings, key, deliver))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return job

    def retry(self, event, number, deliver):
        job = self.find(event, number)
        if job.status != "失败":
            raise Invalid("仅失败任务可以重试")
        return self.submit(event, job.kind, job.prompt, deliver)

    async def _run(self, event, job, settings, key, deliver):
        try:
            async with self.slots:
                job.status = "生成中"
                async with asyncio.timeout(settings.creation_timeout):
                    if job.kind == "video":
                        self.directory.mkdir(parents=True, exist_ok=True)
                        with TemporaryDirectory(
                            prefix="video-", dir=self.directory
                        ) as temp:
                            path = await film(
                                settings,
                                key,
                                job.prompt,
                                Path(temp),
                                lambda n: setattr(job, "progress", n),
                            )
                            job.status = "发送中"
                            await deliver("video", path)
                    else:
                        picture = await draw(
                            settings, key, job.prompt, sticker=job.kind == "sticker"
                        )
                        job.status = "发送中"
                        await deliver(job.kind, picture)
                job.status, job.progress = "完成", 100
        except asyncio.CancelledError:
            job.status, job.error = "失败", "插件正在停用"
            raise
        except Exception as exc:  # noqa: BLE001 - keep provider messages and credentials private
            self.logger.warning(f"创作任务 {job.number} 未完成 ({type(exc).__name__})")
            if job.status == "发送中":
                error = "结果发送失败，请检查当前平台是否支持该媒体"
            elif isinstance(exc, Invalid):
                error = str(exc)
            elif isinstance(exc, TimeoutError):
                error = "生成超时"
            elif isinstance(exc, httpx.HTTPStatusError):
                error = f"服务返回 HTTP {exc.response.status_code}，请检查模型与参数"
            else:
                error = "创作服务暂不可用或返回异常结果"
            job.status, job.error = "失败", error
            try:
                await asyncio.wait_for(
                    event.send(
                        event.plain_result(
                            f"创作 {job.number} 失败。{error}。可用 /活人重试 {job.number} 重试。"
                        )
                    ),
                    timeout=15,
                )
            except Exception:  # noqa: BLE001 - failed deliveries remain visible in the dashboard
                self.logger.warning(f"无法向原会话发送创作状态 ({job.number})")

    async def close(self):
        self.closed = True
        tasks = tuple(self.tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
