"""`python -m unittest discover -v` 输出的解析器（纯函数，可单测）。

为什么不用 `unittest` 自身的 TestResult：测试跑在沙箱容器里，backend 只能拿到
标准输出/标准错误。解析是唯一不引入「在沙箱里装 backend 代码」的路径。

输出示例：

    test_add (tests.test_customers.TestCustomers.test_add) ... ok
    test_bad (tests.test_customers.TestCustomers.test_bad) ... FAIL

    ======================================================================
    FAIL: test_bad (tests.test_customers.TestCustomers.test_bad)
    ----------------------------------------------------------------------
    Traceback (most recent call last):
      File "/workspaces/acme/demo/tests/test_customers.py", line 12, in test_bad
        self.assertEqual(1, 2)
    AssertionError: 1 != 2

    ----------------------------------------------------------------------
    Ran 2 tests in 0.001s

    FAILED (failures=1)

注意：`unittest` 默认把结果写到 **stderr**，所以调用方要把两路输出都交给这里。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CASE_LINE = re.compile(
    r"^(?P<name>[A-Za-z_][\w]*(?:\.[\w]+)*)\s+\((?P<qual>[^)]+)\)\s+\.\.\.\s+"
    r"(?P<result>ok|FAIL|ERROR|skipped(?:\s+.*)?)\s*$",
    re.MULTILINE,
)
STATUS_HEADER = re.compile(
    r"^(?P<kind>FAIL|ERROR):\s+(?P<name>\S+?)(?:\s+\((?P<qual>[^)]+)\))?\s*$",
    re.MULTILINE,
)
RAN_SUMMARY = re.compile(r"^Ran (\d+) tests? in ([\d.]+)s\s*$", re.MULTILINE)
FAILED_SUMMARY = re.compile(r"^FAILED \(([^)]*)\)\s*$", re.MULTILINE)
OK_SUMMARY = re.compile(r"^OK(?: \(([^)]*)\))?\s*$", re.MULTILINE)
FRAME = re.compile(r'File "(?P<path>[^"]+)", line (?P<line>\d+), in (?P<func>.+)')

_SEPARATOR = re.compile(r"^(?:={20,}|-{20,})\s*$", re.MULTILINE)

_KIND_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("syntax", ("SyntaxError", "IndentationError", "TabError")),
    ("import", ("ModuleNotFoundError", "ImportError")),
    ("timeout", ("TimeoutError", "timed out", "TimeoutExpired")),
    (
        "environment",
        ("FileNotFoundError", "PermissionError", "OSError", "No such file or directory"),
    ),
    (
        "assertion",
        ("AssertionError", "assertEqual", "assertTrue", "assertIn", "assertRaises"),
    ),
    (
        "runtime",
        (
            "AttributeError",
            "TypeError",
            "KeyError",
            "IndexError",
            "ValueError",
            "ZeroDivisionError",
            "RuntimeError",
        ),
    ),
)

MAX_MESSAGE_CHARS = 2000
MAX_TRACEBACK_CHARS = 20_000


@dataclass(frozen=True, slots=True)
class ParsedCase:
    name: str
    status: str  # passed / failed / error / skipped
    message: str = ""
    traceback: str = ""
    file_path: str = ""
    line_no: int | None = None
    kind: str = "unknown"
    duration_ms: int | None = None


@dataclass(frozen=True, slots=True)
class ParsedRun:
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    cases: list[ParsedCase] = field(default_factory=list)
    duration_ms: int = 0


def _relative(path: str, root: str | None) -> str:
    value = path.replace("\\", "/")
    if root:
        prefix = root.replace("\\", "/").rstrip("/") + "/"
        if value.startswith(prefix):
            return value[len(prefix) :]
    # 沙箱里的绝对路径形如 /workspaces/<team>/<project>/app.py
    marker = "/workspaces/"
    index = value.find(marker)
    if index >= 0:
        rest = value[index + len(marker) :].split("/", 2)
        if len(rest) == 3:
            return rest[2]
    return value


def _classify(text: str) -> str:
    for kind, needles in _KIND_RULES:
        if any(needle in text for needle in needles):
            return kind
    return "unknown"


def _extract_message(body: str) -> str:
    """取 traceback 最后一个非空行（通常是 `AssertionError: ...`）。"""
    for line in reversed(body.splitlines()):
        stripped = line.strip()
        if stripped and not _SEPARATOR.match(stripped):
            return stripped[:MAX_MESSAGE_CHARS]
    return ""


def _extract_location(body: str, root: str | None) -> tuple[str, int | None]:
    frames = FRAME.findall(body)
    if not frames:
        return "", None
    path, line, _func = frames[-1]
    try:
        line_no: int | None = int(line)
    except ValueError:
        line_no = None
    return _relative(path, root), line_no


def _split_blocks(text: str) -> list[tuple[str, str, str]]:
    """返回 [(status, name, body)]，body 不含状态头与分隔线。"""
    blocks: list[tuple[str, str, str]] = []
    matches = list(STATUS_HEADER.finditer(text))
    for index, match in enumerate(matches):
        start = match.end()
        # 跳过紧跟的一行短横线
        rest = text[start:]
        rest = re.sub(r"^\s*-{20,}\s*\n", "\n", rest, count=1)
        end = len(text)
        for separator in _SEPARATOR.finditer(rest):
            if separator.start() > 0:
                end = separator.start()
                break
        body = rest[:end].strip()
        blocks.append((match.group("kind").lower(), match.group("name"), body))
        if index + 1 < len(matches):
            continue
    return blocks


def parse_test_output(text: str, *, root: str | None = None) -> ParsedRun:
    """把 `unittest -v` 的输出解析成运行摘要与用例列表。"""
    body_text = text or ""
    # 沙箱工具的输出带 exit_code/timed_out 头与 stdout/stderr 分节，这里只剥开头。
    body_text = re.sub(r"^exit_code=-?\d+ timed_out=\w+\n", "", body_text)
    body_text = re.sub(r"^stdout:\n", "", body_text)

    cases: list[ParsedCase] = []
    blocks = _split_blocks(body_text)
    block_by_name = {name: (status, body) for status, name, body in blocks}

    for match in CASE_LINE.finditer(body_text):
        name = match.group("name")
        result = match.group("result")
        if result == "ok":
            status = "passed"
        elif result == "FAIL":
            status = "failed"
        elif result == "ERROR":
            status = "error"
        else:
            status = "skipped"

        message = ""
        traceback_text = ""
        file_path = ""
        line_no: int | None = None
        kind = "unknown"
        if status in {"failed", "error"}:
            block = block_by_name.get(name)
            if block is None:
                # 名字带点（subTest）或带参数：退化为按后缀匹配
                for key, value in block_by_name.items():
                    if key.endswith(name) or name.endswith(key):
                        block = value
                        break
            if block is not None:
                traceback_text = block[1][:MAX_TRACEBACK_CHARS]
                message = _extract_message(block[1])
                file_path, line_no = _extract_location(block[1], root)
                kind = _classify(block[1])
        elif status == "skipped":
            message = result[len("skipped") :].strip().strip("'\"")[:MAX_MESSAGE_CHARS]

        cases.append(
            ParsedCase(
                name=name,
                status=status,
                message=message,
                traceback=traceback_text,
                file_path=file_path,
                line_no=line_no,
                kind=kind,
            )
        )

    passed = sum(1 for case in cases if case.status == "passed")
    failed = sum(1 for case in cases if case.status == "failed")
    errors = sum(1 for case in cases if case.status == "error")
    skipped = sum(1 for case in cases if case.status == "skipped")

    total = len(cases)
    ran = RAN_SUMMARY.search(body_text)
    duration_ms = int(float(ran.group(2)) * 1000) if ran else 0
    if ran:
        total = max(total, int(ran.group(1)))
    if total == 0:
        return ParsedRun(0, 0, 0, 0, 0, [], duration_ms)

    return ParsedRun(total, passed, failed, errors, skipped, cases, duration_ms)


def failure_summary(run: ParsedRun) -> str:
    """给修复方（Coder / 人）看的一段失败摘要。"""
    if run.total == 0:
        return "没有发现任何测试（unittest discover 未收集到用例）。"
    if run.failed == 0 and run.errors == 0:
        return f"全部通过：{run.passed}/{run.total}。"
    lines = [
        f"共 {run.total} 条用例：通过 {run.passed}，失败 {run.failed}，错误 {run.errors}，跳过 {run.skipped}。",
    ]
    for case in run.cases:
        if case.status not in {"failed", "error"}:
            continue
        location = f" ({case.file_path}:{case.line_no})" if case.file_path else ""
        lines.append(f"- [{case.kind}] {case.name}{location}: {case.message or case.status}")
    return "\n".join(lines)
