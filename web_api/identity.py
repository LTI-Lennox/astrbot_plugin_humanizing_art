from astrbot.api.web import error_response, json_response, request

from ..models.identity import Conflict, Invalid


class IdentityAPI:
    def __init__(self, service, logger):
        self.service = service
        self.logger = logger

    async def handle(self):
        if not request.username:
            return error_response("请登录 AstrBot 管理面板", status_code=403)
        try:
            size = len(await request.body())
            if size > 3600 * 1024:
                return error_response("请求内容过长", status_code=413)
            payload = await request.json()
            if size > 512 * 1024 and (
                not isinstance(payload, dict)
                or payload.get("action")
                not in ("appearance_save", "appearance_asset_save")
            ):
                return error_response("请求内容过长", status_code=413)
            if isinstance(payload, dict) and payload.get("action") == "dashboard_page":
                result = await self.dashboard_page(request.username, payload)
            else:
                result = await self.service.action(payload)
            return json_response(
                result,
                headers={"Cache-Control": "no-store"},
            )
        except Conflict as exc:
            return error_response(str(exc), status_code=409)
        except Invalid as exc:
            return error_response(str(exc))
        except Exception:
            self.logger.exception("活人术身份管理请求失败")
            return error_response("操作失败，请检查插件日志", status_code=500)

    async def dashboard_page(self, username, payload):
        if "page" not in payload:
            row = await self.service.db.run(
                lambda db: db.execute(
                    "SELECT page FROM dashboard_preferences WHERE username=?",
                    (username,),
                ).fetchone()
            )
            return {"page": row["page"] if row else "identity"}
        page = payload["page"]
        if page not in (
            "identity",
            "memory",
            "soul",
            "schedule",
            "appearance",
            "creation",
        ):
            raise Invalid("未知的功能页面")
        await self.service.db.run(
            lambda db: db.execute(
                """INSERT INTO dashboard_preferences(username,page) VALUES (?,?)
                ON CONFLICT(username) DO UPDATE SET page=excluded.page""",
                (username, page),
            ),
            write=True,
        )
        return {"page": page}
