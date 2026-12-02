"""Чтение справочника сотрудников из API ASBR.

GET {ASBR_API_URL}/employees?company_id=&limit=500&offset= и /companies,
ключ в заголовке X-API-Key. Ключ только читает. В корпоративной сети имя
asbr.omg.kmg.kz закреплено за 10.28.222.110 (extra_hosts в compose), так что
запросы не уходят наружу, а сертификат HTTPS проверяется по имени.
"""
import httpx

from app.core.config import settings

PAGE = 500


class AsbrError(Exception):
    pass


class AsbrClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None, transport=None):
        self.base_url = (base_url or settings.ASBR_API_URL).rstrip("/")
        self.api_key = api_key or settings.ASBR_API_KEY
        self.transport = transport

    async def __aenter__(self):
        self._http = httpx.AsyncClient(
            base_url=self.base_url, headers={"X-API-Key": self.api_key},
            timeout=httpx.Timeout(60, connect=10), transport=self.transport,
        )
        return self

    async def __aexit__(self, *exc):
        await self._http.aclose()

    async def _get(self, path: str, **params) -> dict:
        try:
            r = await self._http.get(path, params=params)
        except httpx.HTTPError as e:
            raise AsbrError(f"ASBR не отвечает: {type(e).__name__}") from e
        if r.status_code in (401, 403):
            raise AsbrError("ASBR не принял ключ (ASBR_API_KEY)")
        if r.status_code != 200:
            raise AsbrError(f"ASBR ответил {r.status_code} на {path}")
        return r.json()

    async def companies(self) -> list[dict]:
        return (await self._get("/companies"))["items"]

    async def employees(self, company_id: int) -> list[dict]:
        """Все работающие одной организации, постранично."""
        out: list[dict] = []
        offset = 0
        while True:
            data = await self._get("/employees", company_id=company_id, limit=PAGE, offset=offset,
                                   active_only="true")
            items = data.get("items") or []
            out += items
            offset += PAGE
            if not items or offset >= int(data.get("total") or 0):
                return out
