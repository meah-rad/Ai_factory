"""内置项目模板（Day 22，ADR-038）。

模板是**只读常量**，不从数据库读：内置模板要随代码版本一起评审，复制成
团队模板后才入库（`m10_templates`）。每个模板的文件在这里生成成文本，
实例化时通过 M06 写入工作区，因此模板正文也可以被 diff/测试覆盖。

三套模板共用一份刻意保持零依赖的 `app.py`（标准库 HTTP 服务），差别在
`MODE`：crud 是增删改查、insight 是只读看板、tool 是内部请求单。共同能力：

- `aif_sid` cookie：首次访问发一个 UUID，beacon 端点回传，让 M11 能算精确 UV；
- i18n 脚手架：`i18n/{zh-CN,en,vi}.json`，按 `?lang=` / `Accept-Language` 选语言；
- `/healthz`、`requirements.txt`、README 与单测，保证能直接构建、部署、测试。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_APP = '''#!/usr/bin/env python3
"""{title} — Farch 内置模板（{key}）。

零依赖：只使用 Python 标准库，平台生成的 Dockerfile 直接 `python app.py` 即可。
第一次访问会种下 `aif_sid` cookie；页面里的 beacon 会把它回传，用于精确 UV。
"""

from __future__ import annotations

import json
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent
MODE = "{mode}"
LANGS = ("zh-CN", "en", "vi")
SID_COOKIE = "aif_sid"

{seed}


def pick_lang(query: str | None, accept: str | None) -> str:
    """显式 ?lang= 优先，其次 Accept-Language；未知语言回中文。"""
    if query in LANGS:
        return query
    for part in (accept or "").split(","):
        tag = part.split(";")[0].strip().lower()
        if tag.startswith("zh"):
            return "zh-CN"
        if tag.startswith("vi"):
            return "vi"
        if tag.startswith("en"):
            return "en"
    return "zh-CN"


def load_messages(lang: str) -> dict[str, str]:
    path = BASE / "i18n" / f"{{pick_lang(lang, None)}}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def ensure_sid(value: str | None) -> str:
    """只接受合法 UUID，其他一律重发；不信任客户端传来的任意字符串。"""
    try:
        if value:
            uuid.UUID(value)
            return value
    except (ValueError, AttributeError):
        pass
    return str(uuid.uuid4())


def summary() -> dict[str, int]:
    if MODE == "crud":
        return {{"total": len(ITEMS)}}
    if MODE == "insight":
        return {{
            "total": sum(row["orders"] for row in ROWS),
            "visitors": sum(row["visitors"] for row in ROWS),
        }}
    return {{"total": len(REQUESTS), "open": sum(1 for r in REQUESTS if r["status"] == "open")}}


{data_funcs}

CSS = """
:root { color-scheme: light dark; }
body { font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; margin: 0; background: #0f172a; color: #e2e8f0; }
main { max-width: 980px; margin: 0 auto; padding: 32px 20px 64px; }
h1 { font-size: 26px; margin: 0 0 6px; }
p.sub { color: #94a3b8; margin: 0 0 24px; }
.cards { display: flex; gap: 14px; flex-wrap: wrap; margin-bottom: 24px; }
.card { flex: 1 1 180px; background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 16px; }
.card b { display: block; font-size: 26px; color: #38bdf8; }
table { width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 12px; overflow: hidden; }
th, td { text-align: left; padding: 10px 14px; border-bottom: 1px solid #334155; font-size: 14px; }
th { color: #94a3b8; font-weight: 600; }
form { display: flex; gap: 8px; flex-wrap: wrap; margin: 18px 0; }
input, select { background: #0b1220; color: #e2e8f0; border: 1px solid #334155; border-radius: 8px; padding: 9px 11px; }
button { background: #0284c7; color: white; border: 0; border-radius: 8px; padding: 9px 14px; cursor: pointer; }
small { color: #64748b; }
"""


def render_page(lang: str, sid: str) -> str:
    t = load_messages(lang)
    if MODE == "crud":
        body = render_crud(t)
    elif MODE == "insight":
        body = render_insight(t)
    else:
        body = render_tool(t)
    return f"""<!doctype html>
<html lang="{{lang}}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{t['title']}}</title>
  <style>{{CSS}}</style>
</head>
<body>
<main>
  <h1>{{t['title']}}</h1>
  <p class="sub">{{t['subtitle']}}</p>
  {{body}}
  <p><small>{{t['cookie_note']}} aif_sid={{sid}}</small></p>
</main>
<script>
  document.cookie = "aif_sid={{sid}}; path=/; max-age=31536000; samesite=lax";
  navigator.sendBeacon && navigator.sendBeacon("/api/beacon", JSON.stringify(["sid", "{sid}", location.pathname]));
</script>
</body>
</html>"""


def render_crud(t: dict[str, str]) -> str:
    rows = "".join(
        f"<tr><td>{{item['name']}}</td><td>{{item['email']}}</td><td>{{item['role']}}</td></tr>"
        for item in ITEMS
    ) or f"<tr><td colspan='3'>{t['empty']}</td></tr>"
    return f"""
<div class="cards"><div class="card"><span>{t['total']}</span><b>{{len(ITEMS)}}</b></div></div>
<form method="post" action="/api/items">
  <input name="name" placeholder="{t['name']}" required>
  <input name="email" type="email" placeholder="{t['email']}" required>
  <select name="role"><option value="viewer">{t['role_viewer']}</option><option value="editor">{t['role_editor']}</option></select>
  <button type="submit">{t['add']}</button>
</form>
<table><thead><tr><th>{t['name']}</th><th>{t['email']}</th><th>{t['role']}</th></tr></thead><tbody>{{rows}}</tbody></table>"""


def render_insight(t: dict[str, str]) -> str:
    s = summary()
    rows = "".join(
        f"<tr><td>{{row['day']}}</td><td>{{row['visitors']}}</td><td>{{row['orders']}}</td><td>{{row['revenue']}}</td></tr>"
        for row in ROWS
    )
    return f"""
<div class="cards">
  <div class="card"><span>{t['orders']}</span><b>{{s['total']}}</b></div>
  <div class="card"><span>{t['visitors']}</span><b>{{s['visitors']}}</b></div>
</div>
<table><thead><tr><th>{t['day']}</th><th>{t['visitors']}</th><th>{t['orders']}</th><th>{t['revenue']}</th></tr></thead><tbody>{{rows}}</tbody></table>
<p><small>{t['readonly_note']}</small></p>"""


def render_tool(t: dict[str, str]) -> str:
    rows = "".join(
        f"<tr><td>{{r['title']}}</td><td>{{r['owner']}}</td><td>{{r['priority']}}</td><td>{{r['status']}}</td></tr>"
        for r in REQUESTS
    ) or f"<tr><td colspan='4'>{t['empty']}</td></tr>"
    return f"""
<div class="cards">
  <div class="card"><span>{t['total']}</span><b>{{len(REQUESTS)}}</b></div>
  <div class="card"><span>{t['open']}</span><b>{{summary()['open']}}</b></div>
</div>
<form method="post" action="/api/requests">
  <input name="title" placeholder="{t['request_title']}" required>
  <input name="owner" placeholder="{t['owner']}" required>
  <select name="priority"><option>low</option><option>normal</option><option>high</option></select>
  <button type="submit">{t['add']}</button>
</form>
<table><thead><tr><th>{t['request_title']}</th><th>{t['owner']}</th><th>{t['priority']}</th><th>{t['status']}</th></tr></thead><tbody>{{rows}}</tbody></table>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "FarchTemplate/1.0"

    def log_message(self, fmt: str, *args: object) -> None:  # 安静一点
        return

    def _sid(self) -> str:
        raw = self.headers.get("Cookie", "")
        for part in raw.split(";"):
            key, _, value = part.strip().partition("=")
            if key == SID_COOKIE:
                return ensure_sid(value)
        return ensure_sid(None)

    def _lang(self, query: dict[str, list[str]]) -> str:
        return pick_lang(query.get("lang", [None])[0], self.headers.get("Accept-Language"))

    def _send(self, status: int, body: bytes, content_type: str, sid: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie", f"{{SID_COOKIE}}={{sid}}; Path=/; Max-Age=31536000; SameSite=Lax")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _html(self, text: str, sid: str) -> None:
        self._send(200, text.encode("utf-8"), "text/html; charset=utf-8", sid)

    def _json(self, payload: object, sid: str, status: int = 200) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json", sid)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        sid = self._sid()
        if parsed.path == "/healthz":
            return self._json({{"status": "ok", "mode": MODE}}, sid)
        if parsed.path == "/api/data":
            return self._json({{"summary": summary(), "items": data_items()}}, sid)
        if parsed.path in ("/", "/index.html"):
            return self._html(render_page(self._lang(query), sid), sid)
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        sid = self._sid()
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if parsed.path == "/api/beacon":
            return self._send(204, b"", "text/plain", sid)
        form = {{k: v[0] for k, v in parse_qs(raw.decode("utf-8")).items()}}
        if parsed.path == "/api/items" and MODE == "crud":
            return self._json(add_item(form), sid, 201)
        if parsed.path == "/api/requests" and MODE == "tool":
            return self._json(add_request(form), sid, 201)
        self.send_error(404)

    def do_DELETE(self) -> None:  # noqa: N802
        sid = self._sid()
        parsed = urlparse(self.path)
        if MODE == "crud" and parsed.path.startswith("/api/items/"):
            item_id = parsed.path.rsplit("/", 1)[-1]
            if delete_item(item_id):
                return self._send(204, b"", "text/plain", sid)
        self.send_error(404)


def main() -> None:
    port = int(__import__("os").environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"{{MODE}} template listening on :{{port}}")
    server.serve_forever()


if __name__ == "__main__":
    main()
'''

_SEED = '''ITEMS = [
    {"id": "seed-1", "name": "Ada Lovelace", "email": "ada@example.com", "role": "editor"},
]
ROWS = [
    {"day": "2026-12-01", "visitors": 128, "orders": 31, "revenue": 1280},
    {"day": "2026-12-02", "visitors": 156, "orders": 42, "revenue": 1710},
    {"day": "2026-12-03", "visitors": 143, "orders": 38, "revenue": 1520},
]
REQUESTS = [
    {"title": "会议室预订", "owner": "ops", "priority": "normal", "status": "open"},
]
'''

_FUNCS = '''
def data_items() -> list[dict[str, object]]:
    if MODE == "crud":
        return ITEMS
    if MODE == "insight":
        return ROWS
    return REQUESTS


def add_item(form: dict[str, str]) -> dict[str, object]:
    item = {
        "id": str(uuid.uuid4()),
        "name": (form.get("name") or "").strip()[:80],
        "email": (form.get("email") or "").strip()[:120],
        "role": form.get("role") if form.get("role") in ("viewer", "editor") else "viewer",
    }
    ITEMS.append(item)
    return item


def delete_item(item_id: str) -> bool:
    before = len(ITEMS)
    ITEMS[:] = [item for item in ITEMS if item["id"] != item_id]
    return len(ITEMS) != before


def add_request(form: dict[str, str]) -> dict[str, object]:
    priority = form.get("priority") if form.get("priority") in ("low", "normal", "high") else "normal"
    request = {
        "title": (form.get("title") or "").strip()[:120],
        "owner": (form.get("owner") or "").strip()[:80],
        "priority": priority,
        "status": "open",
    }
    REQUESTS.append(request)
    return request
'''

_TEST = '''"""模板自带的最小单测：不需要安装依赖，平台测试中心可直接发现。"""

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("template_app", ROOT / "app.py")
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class TemplateTest(unittest.TestCase):
    def test_pick_lang(self):
        self.assertEqual(app.pick_lang("vi", "en"), "vi")
        self.assertEqual(app.pick_lang(None, "zh-CN,zh;q=0.9"), "zh-CN")
        self.assertEqual(app.pick_lang(None, "vi-VN"), "vi")
        self.assertEqual(app.pick_lang(None, "fr"), "zh-CN")

    def test_messages_have_three_languages(self):
        for lang in ("zh-CN", "en", "vi"):
            data = app.load_messages(lang)
            self.assertTrue(data["title"])
            self.assertEqual(set(data), set(app.load_messages("zh-CN")))

    def test_sid_is_uuid_and_rejects_garbage(self):
        sid = app.ensure_sid(None)
        self.assertEqual(len(sid), 36)
        self.assertEqual(app.ensure_sid(sid), sid)
        self.assertNotEqual(app.ensure_sid("not-a-uuid"), "not-a-uuid")

    def test_summary(self):
        self.assertGreaterEqual(app.summary()["total"], 0)


if __name__ == "__main__":
    unittest.main()
'''

_MESSAGES = {
    "crud": {
        "zh-CN": {
            "title": "客户管理后台",
            "subtitle": "模板自带 i18n 与 aif_sid 访问标识，可直接部署使用。",
            "total": "客户数",
            "name": "姓名",
            "email": "邮箱",
            "role": "角色",
            "role_viewer": "只读",
            "role_editor": "可编辑",
            "add": "新增客户",
            "empty": "还没有客户",
            "cookie_note": "本次访问标识",
        },
        "en": {
            "title": "Customer Admin",
            "subtitle": "Ships with i18n and the aif_sid cookie, ready to deploy.",
            "total": "Customers",
            "name": "Name",
            "email": "Email",
            "role": "Role",
            "role_viewer": "Viewer",
            "role_editor": "Editor",
            "add": "Add customer",
            "empty": "No customers yet",
            "cookie_note": "Visit id",
        },
        "vi": {
            "title": "Quản trị khách hàng",
            "subtitle": "Có sẵn i18n và cookie aif_sid, sẵn sàng triển khai.",
            "total": "Khách hàng",
            "name": "Họ tên",
            "email": "Email",
            "role": "Vai trò",
            "role_viewer": "Chỉ đọc",
            "role_editor": "Biên tập",
            "add": "Thêm khách hàng",
            "empty": "Chưa có khách hàng",
            "cookie_note": "Mã truy cập",
        },
    },
    "insight": {
        "zh-CN": {
            "title": "数据洞察看板",
            "subtitle": "只读指标卡与明细表，替换 ROWS 即可接入真实数据。",
            "orders": "订单",
            "visitors": "访客",
            "day": "日期",
            "revenue": "收入",
            "readonly_note": "只读模板：数据在 app.py 的 ROWS 中维护。",
            "cookie_note": "本次访问标识",
        },
        "en": {
            "title": "Data Insight",
            "subtitle": "Read-only KPI cards and a detail table; replace ROWS with real data.",
            "orders": "Orders",
            "visitors": "Visitors",
            "day": "Day",
            "revenue": "Revenue",
            "readonly_note": "Read-only template: data lives in ROWS in app.py.",
            "cookie_note": "Visit id",
        },
        "vi": {
            "title": "Bảng phân tích dữ liệu",
            "subtitle": "Thẻ KPI chỉ đọc và bảng chi tiết; thay ROWS bằng dữ liệu thật.",
            "orders": "Đơn hàng",
            "visitors": "Lượt khách",
            "day": "Ngày",
            "revenue": "Doanh thu",
            "readonly_note": "Mẫu chỉ đọc: dữ liệu nằm trong ROWS của app.py.",
            "cookie_note": "Mã truy cập",
        },
    },
    "tool": {
        "zh-CN": {
            "title": "内部请求工具",
            "subtitle": "收集内部请求并按优先级处理，适合运维/行政小工具。",
            "total": "请求数",
            "open": "未完成",
            "request_title": "请求标题",
            "owner": "负责人",
            "priority": "优先级",
            "status": "状态",
            "add": "提交请求",
            "empty": "还没有请求",
            "cookie_note": "本次访问标识",
        },
        "en": {
            "title": "Internal Requests",
            "subtitle": "Collect internal requests by priority — a small ops/admin tool.",
            "total": "Requests",
            "open": "Open",
            "request_title": "Request",
            "owner": "Owner",
            "priority": "Priority",
            "status": "Status",
            "add": "Submit request",
            "empty": "No requests yet",
            "cookie_note": "Visit id",
        },
        "vi": {
            "title": "Công cụ yêu cầu nội bộ",
            "subtitle": "Thu thập yêu cầu nội bộ theo mức ưu tiên — công cụ vận hành nhỏ.",
            "total": "Yêu cầu",
            "open": "Chưa xong",
            "request_title": "Tiêu đề",
            "owner": "Phụ trách",
            "priority": "Ưu tiên",
            "status": "Trạng thái",
            "add": "Gửi yêu cầu",
            "empty": "Chưa có yêu cầu",
            "cookie_note": "Mã truy cập",
        },
    },
}


@dataclass(frozen=True)
class TemplateSpec:
    key: str
    mode: str
    name: str
    name_i18n: dict[str, str]
    category: str
    description_i18n: dict[str, str]
    tech_stack: dict[str, Any]
    skills: tuple[str, ...]
    default_requirement: str
    files: dict[str, str]


def _render_files(key: str, mode: str, name: str, readme: str) -> dict[str, str]:
    app_py = (
        _APP.replace("{{", "{").replace("}}", "}")
        .replace("__TITLE__", name)
        .replace("{title}", name)
        .replace("__KEY__", key)
        .replace("{key}", key)
        .replace("__MODE__", mode)
        .replace("{mode}", mode)
        .replace("__SEED__", _SEED)
        .replace("{seed}", _SEED)
        .replace("__DATA_FUNCS__", _FUNCS)
        .replace("{data_funcs}", _FUNCS)
    )
    files = {
        "app.py": app_py,
        "requirements.txt": "# 模板只使用 Python 标准库，无需第三方依赖。\n",
        "README.md": readme,
        "farch.template.json": (
            '{\n'
            f'  "key": "{key}",\n'
            f'  "mode": "{mode}",\n'
            '  "i18n": ["zh-CN", "en", "vi"],\n'
            '  "cookie": "aif_sid"\n'
            '}\n'
        ),
        "tests/test_app.py": _TEST,
    }
    for lang, messages in _MESSAGES[mode].items():
        files[f"i18n/{lang}.json"] = (
            __import__("json").dumps(messages, ensure_ascii=False, indent=2) + "\n"
        )
    return files


def _readme(name: str, key: str, notes: str) -> str:
    return (
        f"# {name}\n\n"
        f"由 Farch 模板中心 `{key}` 初始化。\n\n"
        "## 本地运行\n\n"
        "```bash\n"
        "python app.py\n"
        "# 打开 http://localhost:8080/?lang=zh-CN\n"
        "```\n\n"
        "无需安装依赖（仅标准库）。平台构建时会自动识别 Python 并监听 8080。\n\n"
        "## 目录\n\n"
        "- `app.py`：HTTP 服务、路由与页面渲染\n"
        "- `i18n/zh-CN.json`、`en.json`、`vi.json`：三语文案（键集合必须一致）\n"
        "- `tests/test_app.py`：模板自带单测\n"
        "- `farch.template.json`：模板元数据\n\n"
        "## 访问标识\n\n"
        "首次访问会种 `aif_sid`（UUID）cookie，页面 beacon 会回传到 `/api/beacon`，\n"
        "让 M11 能算精确 UV；没有 beacon 时仍走 IP 哈希近似。\n\n"
        f"## 这个模板的约定\n\n{notes}\n"
    )


CRUD_ADMIN = TemplateSpec(
    key="crud-admin",
    mode="crud",
    name="CRUD 管理后台",
    name_i18n={"zh-CN": "CRUD 管理后台", "en": "CRUD Admin", "vi": "Quản trị CRUD"},
    category="admin",
    description_i18n={
        "zh-CN": "带三语、访问标识与内存数据的最小管理后台，适合客户/工单等列表场景。",
        "en": "A tiny admin console with i18n, visit cookie and in-memory records.",
        "vi": "Bảng quản trị nhỏ với i18n, cookie truy cập và dữ liệu trong bộ nhớ.",
    },
    tech_stack={"backend": "Python", "frontend": "HTML", "database": "memory"},
    skills=("crud-admin", "i18n-ui"),
    default_requirement="实现一个带新增/查询的客户管理后台，支持中英越三语与访问统计标识。",
    files=_render_files(
        "crud-admin",
        "crud",
        "CRUD 管理后台",
        _readme(
            "CRUD 管理后台",
            "crud-admin",
            "- 数据在 `ITEMS` 内存列表中，重启即重置；接数据库时替换 `add_item`/`delete_item`。\n"
            "- `POST /api/items` 新增，`DELETE /api/items/{id}` 删除，`GET /api/data` 查看快照。\n"
            "- 表单提交后由浏览器直接 POST 到 JSON 接口；前端可渐进替换为 Next.js。",
        ),
    ),
)

DATA_INSIGHT = TemplateSpec(
    key="data-insight",
    mode="insight",
    name="数据洞察看板",
    name_i18n={"zh-CN": "数据洞察看板", "en": "Data Insight", "vi": "Bảng phân tích dữ liệu"},
    category="analytics",
    description_i18n={
        "zh-CN": "只读指标卡与明细表，适合把 CSV/数据库结果快速变成可看的看板。",
        "en": "Read-only KPI cards and a detail table for quick dashboards.",
        "vi": "Thẻ KPI chỉ đọc và bảng chi tiết để tạo bảng điều khiển nhanh.",
    },
    tech_stack={"backend": "Python", "frontend": "HTML", "database": "memory"},
    skills=("data-insight", "i18n-ui"),
    default_requirement="实现一个只读数据看板，展示访客、订单、收入与按日明细，支持三语。",
    files=_render_files(
        "data-insight",
        "insight",
        "数据洞察看板",
        _readme(
            "数据洞察看板",
            "data-insight",
            "- 数据在 `ROWS` 中；接真实数据时替换 `ROWS` 的加载逻辑。\n"
            "- `GET /api/data` 返回汇总与明细，`GET /healthz` 用于探活。\n"
            "- 只读：没有写接口，避免看板被误改数据。",
        ),
    ),
)

INTERNAL_TOOL = TemplateSpec(
    key="internal-tool",
    mode="tool",
    name="内部请求工具",
    name_i18n={"zh-CN": "内部请求工具", "en": "Internal Tool", "vi": "Công cụ nội bộ"},
    category="tool",
    description_i18n={
        "zh-CN": "收集内部请求并按优先级处理，适合运维/行政小工具。",
        "en": "Collect internal requests by priority — a small ops/admin tool.",
        "vi": "Thu thập yêu cầu nội bộ theo mức ưu tiên — công cụ vận hành nhỏ.",
    },
    tech_stack={"backend": "Python", "frontend": "HTML", "database": "memory"},
    skills=("internal-tool", "i18n-ui"),
    default_requirement="实现一个内部请求登记工具，支持标题、负责人、优先级与三语。",
    files=_render_files(
        "internal-tool",
        "tool",
        "内部请求工具",
        _readme(
            "内部请求工具",
            "internal-tool",
            "- 请求在 `REQUESTS` 内存列表中，状态默认 `open`。\n"
            "- `POST /api/requests` 新增，`GET /api/data` 查看汇总与明细。\n"
            "- 适合扩展审批流、通知与负责人分配。",
        ),
    ),
)

BUILTIN_TEMPLATES: dict[str, TemplateSpec] = {
    spec.key: spec for spec in (CRUD_ADMIN, DATA_INSIGHT, INTERNAL_TOOL)
}
BUILTIN_ORDER = ("crud-admin", "data-insight", "internal-tool")


def builtin(key: str) -> TemplateSpec | None:
    return BUILTIN_TEMPLATES.get(key)


def builtin_list() -> list[TemplateSpec]:
    return [BUILTIN_TEMPLATES[key] for key in BUILTIN_ORDER]
