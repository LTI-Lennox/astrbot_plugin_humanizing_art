"""Resolve persona appearance and deliver reference-guided selfies."""

import asyncio
import base64
import binascii
import io
import json

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from ...models.identity import Conflict, Invalid, clean
from . import planner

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
    labels = []
    if isinstance(reference, list):
        labels = [label for label, _ in reference]
        images = [
            ("image[]", (f"reference-{index}.jpg", image, "image/jpeg"))
            for index, (_, image) in enumerate(reference, start=1)
        ]
        if len(images) == 1:
            images = [("image", images[0][1])]
    else:
        images = [("image", ("reference.jpg", reference, "image/jpeg"))]
    prompt = (
        "生成一张该虚构角色的单人自拍。参考图只用于保持角色的脸部、体型和绘画风格一致。"
        "以当前日程的穿搭和活动作为画面条件，参考图里的旧背景和旧服装可替换。"
        "按图片顺序和参考用途区分参考图。角色身材图只参考体型，人像图只参考脸部，"
        "动作图只参考姿势，服装图只参考服装。没有日程资料时优先使用配置服装，使用简洁自然的背景。"
        "下列 JSON 是画面资料。补充场景只调整构图与氛围，服装以日程为准。\n"
        + json.dumps(
            {
                "参考图顺序": labels,
                "外貌描述": description,
                "日程": schedule,
                "补充场景": scene,
            },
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
            files=images,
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

    async def planner_action(self, payload):
        action = payload["action"]
        db = self.identity.db
        if action == "appearance_planner":
            metadata = await self.action({"action": "appearance_list"})
            return {
                **(await db.run(planner.overview)),
                "personas": metadata["personas"],
            }
        if action == "appearance_asset_photo":
            return await db.run(lambda sql: planner.photo(sql, payload))
        if action == "appearance_asset_save":
            raw = payload.get("photos", {})
            if not isinstance(raw, dict) or set(raw) - set(planner.VIEWS):
                raise Invalid("参考图字段无效")
            photos = {
                view: await asyncio.to_thread(
                    normalize_photo, decode_image(encoded, MAX_UPLOAD), maximum=1024
                )
                if encoded is not None
                else None
                for view, encoded in raw.items()
            }
            return await db.run(
                lambda sql: planner.save_asset(sql, payload, photos), write=True
            )
        if action == "appearance_profile_save":
            return await db.run(
                lambda sql: planner.save_profile(sql, payload), write=True
            )
        if action == "appearance_bind":
            return await db.run(lambda sql: planner.bind(sql, payload), write=True)
        table = (
            "look_assets" if action == "appearance_asset_delete" else "look_profiles"
        )
        return await db.run(lambda sql: planner.delete(sql, payload, table), write=True)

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
            selection = await self.identity.db.run(
                lambda db: planner.selection(db, persona, False)
            )
            if not selection:
                raise Invalid("请为当前人格或 Bot 默认形象设置角色卡、人像或参考图")
            status = await self.identity.schedule.resolve(
                event, identity, persona=persona
            )
            selection = await self.identity.db.run(
                lambda db: planner.selection(
                    db, persona, bool(status and status.get("当前穿搭"))
                )
            )
            if not selection:
                raise Invalid("外貌配置已移除，请重新发起自拍")
            reference, description = selection
            picture = await asyncio.wait_for(
                image_edit(
                    settings,
                    self.secret(),
                    reference,
                    description,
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
