"""Поддельный API ASBR для разработки — выдуманные сотрудники, без реальных данных.

    python scripts/fake_asbr.py            # слушает :9999
    ASBR_API_URL=http://localhost:9999/api/v1/mobile  ASBR_API_KEY=dev  в .env

Для проверки (как делают диспетчеры):
  POST /transfer?employee_id=…&company_id=…&number=…  — удалить запись и завести новую
  POST /remove?employee_id=…                          — уволить
  POST /hire?company_id=…&name=…&number=…             — принять
"""
import json
import random
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

rnd = random.Random(7)
SURN = ["Абдуллаев", "Жумабаев", "Сериков", "Нурланов", "Ахметов", "Касымов", "Утегенов", "Бекмуратов",
        "Тлеуов", "Иманалиев", "Ермеков", "Досжанов", "Курманов", "Сапаров", "Есенов", "Байжанов"]
NAMES = ["Ерлан", "Нурлан", "Асхат", "Бауыржан", "Даурен", "Руслан", "Талгат", "Арман", "Ержан", "Марат"]
PATR = ["Серикович", "Амангельдиевич", "Жумабекович", "Кайратович", "Ахметович", "Болатович"]
DEPTS = ["Цех добычи нефти и газа №1", "Цех добычи нефти и газа №2", "Цех ППД", "Аппарат управления",
         "Служба ОТ и ТБ", "Ремонтный цех", "Автоколонна №3"]
POS = ["Оператор по добыче нефти и газа", "Слесарь-ремонтник", "Инженер", "Мастер", "Водитель автомобиля",
       "Электромонтёр", "Машинист"]
COMPANIES = {8: "НГДУ-1", 7: "УОС-2", 12: "УАТ", 44: '"ОзенМунайСервис"'}

state = {"next": 1000, "emps": {}}


def hire(cid, name=None, number=None):
    state["next"] += 1
    eid = state["next"]
    state["emps"][eid] = {
        "employee_id": eid,
        "full_name": name or f"{rnd.choice(SURN)} {rnd.choice(NAMES)} {rnd.choice(PATR)}",
        "employee_number": number or str(rnd.randint(100, 9999)),
        "position_name": rnd.choice(POS), "company_name": COMPANIES[cid],
        "department_name": rnd.choice(DEPTS), "_cid": cid,
    }
    return eid


for cid, n in ((8, 140), (7, 90), (12, 60), (44, 40)):
    for _ in range(n):
        hire(cid)


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("X-API-Key") != "dev":
            return self._send(401, {"detail": "bad key"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path.endswith("/companies"):
            return self._send(200, {"items": [{"company_id": c, "company_name": n} for c, n in COMPANIES.items()]})
        items = [e for e in state["emps"].values() if "company_id" not in q or e["_cid"] == int(q["company_id"])]
        items.sort(key=lambda e: e["full_name"])
        off, lim = int(q.get("offset", 0)), int(q.get("limit", 500))
        page = [{k: v for k, v in e.items() if k != "_cid"} for e in items[off:off + lim]]
        self._send(200, {"total": len(items), "items": page})

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/remove":            # увольнение
            state["emps"].pop(int(q["employee_id"]), None)
            return self._send(200, {})
        if u.path == "/hire":              # приём
            return self._send(200, {"employee_id": hire(int(q["company_id"]), q.get("name"), q.get("number"))})
        old = state["emps"].pop(int(q["employee_id"]))   # /transfer
        eid = hire(int(q["company_id"]), old["full_name"], q.get("number"))
        self._send(200, {"employee_id": eid})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 9999), H).serve_forever()
