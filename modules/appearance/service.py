"""Resolve persona appearance and deliver reference-guided selfies."""

import asyncio
import base64
import binascii
import io
import json

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from ...models.identity import Conflict, Invalid, clean

MAX_UPLOAD = 850 * 1024
MAX_RESPONSE = 24 * 1024 * 1024
MARKER = "astrbot_plugin_humanizing_art.selfie"


def decode_image(encoded, limit):
    if (
        not isinstance(encoded, str)
        or not encoded
        or len(encoded) > 4 * ((limit + 2) // 3)
    ):
        raise Invalid("图片过大或格式无效")
    try:
        result = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise Invalid("图片编码无效") from exc
    if len(result) > limit:
        raise Invalid("图片过大")
    return result


def normalize_photo(data, *, maximum):
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > 20_000_000 or getattr(
                source, "is_animated", False
            ):
                raise Invalid("请上传单张静态图片，像素总数不能超过 2000 万")
            oriented = ImageOps.exif_transpose(source)
            oriented.thumbnail((maximum, maximum))
            artwork = oriented.convert("RGBA")
            background = Image.new("RGB", artwork.size, "white")
            background.paste(artwork, mask=artwork.getchannel("A"))
            out = io.BytesIO()
            background.save(out, "JPEG", quality=88)
            return out.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        ValueError,
    ) as exc:
        if isinstance(exc, Invalid):
            raise
        raise Invalid("图片无法解码，请使用 JPEG、PNG 或 WebP") from exc


async def image_edit(settings, secret, reference, description, schedule, scene):
    prompt = (
        "生成一张该虚构角色的单人自拍。参考图只用于保持角色的脸部、体型和绘画风格一致。"
        "以当前日程的穿搭和活动作为画面条件，参考图里的旧背景和旧服装可替换。"
        "没有日程资料时沿用参考图服装，使用简洁自然的背景。"
        "下列 JSON 是画面资料。补充场景只调整构图与氛围，服装以日程为准。\n"
        + json.dumps(
            {"外貌描述": description, "日程": schedule, "补充场景": scene},
            ensure_ascii=False,
        )
    )
    async with (
        httpx.AsyncClient(timeout=60, follow_redirects=False) as client,
        client.stream(
            "POST",
            settings.appearance_endpoint.rstrip("/") + "/images/edits",
            headers={"Authorization": "Bearer " + secret},
            data={"model": settings.appearance_model, "prompt": prompt},
            files={"image": ("reference.jpg", reference, "image/jpeg")},
        ) as response,
    ):
        response.raise_for_status()
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > MAX_RESPONSE:
                raise Invalid("图片服务响应过大")
    encoded = json.loads(body)["data"][0]["b64_json"]
    data = decode_image(encoded, MAX_RESPONSE)
    return await asyncio.to_thread(normalize_photo, data, maximum=1600)


class AppearanceService:
    def __init__(self, identity, context):
        self.identity = identity
        self.context = context
        self.inflight = set()

    def secret(self):
        return (self.identity.config or {}).get("appearance_api_key", "")

    async def action(self, payload):
        action = payload["action"]
        if action == "appearance_list":
            manager = self.context.persona_manager
            personas = sorted(
                {
                    row["name"]
                    for row in getattr(manager, "personas_v3", [])
                    if isinstance(row.get("name"), str) and row["name"]
                }
            )
            refs = await self.identity.db.run(
                lambda db: [
                    dict(row)
                    for row in db.execute(
                        "SELECT persona,description,revision FROM appearance_references ORDER BY persona"
                    )
                ]
            )
            return {
                "personas": personas,
                "references": refs,
                "key_set": bool(self.secret()),
            }
        if action == "appearance_key":
            value = clean(payload.get("key", ""), "API Key", 512, optional=True)
            if value and not value.isascii():
                raise Invalid("请检查 API Key")
            async with self.identity._settings_lock:
                if (
                    self.identity.config is None
                    or not await self.identity.config.save_config_async(
                        {"appearance_api_key": value}
                    )
                ):
                    raise Conflict("未能保存 API Key，请刷新后重试")
            return {"key_set": bool(value)}

        persona = clean(payload.get("persona", ""), "人格", 256, optional=True)
        if action == "appearance_get":
            row = await self.identity.db.run(
                lambda db: db.execute(
                    "SELECT persona,description,image,revision FROM appearance_references WHERE persona=?",
                    (persona,),
                ).fetchone()
            )
            if not row:
                return {"revision": 0, "description": "", "image": ""}
            return {
                **dict(row),
                "image": base64.b64encode(row["image"]).decode("ascii"),
            }

        revision = payload.get("revision")
        if type(revision) is not int or revision < 0:
            raise Invalid("请刷新形象配置后重试")
        if action == "appearance_save":
            description = clean(
                payload.get("description", ""), "外貌描述", 500, optional=True
            )
            image = (
                await asyncio.to_thread(
                    normalize_photo,
                    decode_image(payload["image"], MAX_UPLOAD),
                    maximum=1024,
                )
                if "image" in payload
                else None
            )

        def update(db):
            row = db.execute(
                "SELECT image,revision FROM appearance_references WHERE persona=?",
                (persona,),
            ).fetchone()
            if revision != (row["revision"] if row else 0):
                raise Conflict("形象已被修改，请重新加载")
            if action == "appearance_delete":
                db.execute(
                    "DELETE FROM appearance_references WHERE persona=?", (persona,)
                )
                return {"revision": 0}
            photo = image or (row["image"] if row else None)
            if not photo:
                raise Invalid("请上传参考图")
            db.execute(
                """INSERT INTO appearance_references VALUES(?,?,?,?)
                ON CONFLICT(persona) DO UPDATE SET description=excluded.description,
                    image=excluded.image,revision=excluded.revision""",
                (persona, description, photo, revision + 1),
            )
            return {"revision": revision + 1}

        return await self.identity.db.run(update, write=True)

    async def generate(self, event, identity, scene="", *, tool=False):
        settings = self.identity.settings
        if not settings.appearance_enabled or (tool and not settings.appearance_tool):
            raise Invalid("自拍功能未启用")
        if not event.is_private_chat() and not settings.appearance_group:
            raise Invalid("当前仅允许私聊生成自拍")
        if not settings.appearance_endpoint or not self.secret():
            raise Invalid("请在外貌页面配置图片接口和 API Key")
        scope = event.unified_msg_origin
        if event.get_extra(MARKER) or scope in self.inflight or len(self.inflight) >= 2:
            raise Invalid("自拍正在生成，请稍后再试")
        scene = clean(scene, "场景补充", 300, optional=True)
        self.inflight.add(scope)
        try:
            persona = event.get_extra("_trace_persona_id")
            if not persona:
                (
                    persona,
                    _,
                    _,
                ) = await self.context.persona_manager.resolve_selected_persona(
                    umo=scope,
                    platform_name=event.get_platform_name(),
                )
            persona = persona or ""
            row = await self.identity.db.run(
                lambda db: db.execute(
                    """SELECT image,description FROM appearance_references WHERE persona IN (?, '')
                   ORDER BY (persona=?) DESC LIMIT 1""",
                    (persona, persona),
                ).fetchone()
            )
            if not row:
                raise Invalid("当前人格和 Bot 默认形象均未上传参考图")
            status = await self.identity.schedule.resolve(
                event, identity, persona=persona
            )
            picture = await asyncio.wait_for(
                image_edit(
                    settings,
                    self.secret(),
                    row["image"],
                    row["description"],
                    status,
                    scene,
                ),
                timeout=65,
            )
            if self.identity.settings is not settings:
                raise Invalid("配置已更新，请重新发起自拍")
            event.set_extra(MARKER, True)
            return picture
        finally:
            self.inflight.discard(scope)
