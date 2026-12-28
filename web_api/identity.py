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
            if len(await request.body()) > 512 * 1024:
                return error_response("请求内容过长", status_code=413)
            payload = await request.json()
            return json_response(
                await self.service.action(payload),
                headers={"Cache-Control": "no-store"},
            )
        except Conflict as exc:
            return error_response(str(exc), status_code=409)
        except Invalid as exc:
            return error_response(str(exc))
        except Exception:
            self.logger.exception("活人术身份管理请求失败")
            return error_response("操作失败，请检查插件日志", status_code=500)
