"""M07 测试输出解析器的单元测试（纯函数，不需要数据库/沙箱）。"""

from __future__ import annotations

from app.modules.m07_test_center.service.test_parser import (
    ParsedCase,
    ParsedRun,
    failure_summary,
    parse_test_output,
)

OK_OUTPUT = """test_add (tests.test_customers.TestCustomers.test_add) ... ok
test_del (tests.test_customers.TestCustomers.test_del) ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.002s

OK
"""

FAIL_OUTPUT = """test_add (tests.test_customers.TestCustomers.test_add) ... ok
test_bad (tests.test_customers.TestCustomers.test_bad) ... FAIL
test_boom (tests.test_customers.TestCustomers.test_boom) ... ERROR
test_skip (tests.test_customers.TestCustomers.test_skip) ... skipped 'not ready'

======================================================================
FAIL: test_bad (tests.test_customers.TestCustomers.test_bad)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspaces/acme/demo/tests/test_customers.py", line 12, in test_bad
    self.assertEqual(1, 2)
AssertionError: 1 != 2

======================================================================
ERROR: test_boom (tests.test_customers.TestCustomers.test_boom)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspaces/acme/demo/tests/test_customers.py", line 20, in test_boom
    raise KeyError("id")
KeyError: 'id'

----------------------------------------------------------------------
Ran 4 tests in 0.010s

FAILED (failures=1, errors=1, skipped=1)
"""

ERROR_ONLY_OUTPUT = """test_import (tests.test_customers.TestCustomers.test_import) ... ERROR

======================================================================
ERROR: test_import (tests.test_customers.TestCustomers.test_import)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspaces/acme/demo/tests/test_customers.py", line 3, in <module>
    from app.customer import Customer
ModuleNotFoundError: No module named 'app.customer'
"""

EMPTY_OUTPUT = """----------------------------------------------------------------------
Ran 0 tests in 0.000s

NO TESTS RAN
"""


class TestParseTestOutput:
    def test_all_passed(self) -> None:
        run = parse_test_output(OK_OUTPUT)
        assert isinstance(run, ParsedRun)
        assert (run.total, run.passed, run.failed, run.errors, run.skipped) == (2, 2, 0, 0, 0)
        assert run.duration_ms == 2
        assert [case.status for case in run.cases] == ["passed", "passed"]

    def test_failures_errors_and_skips(self) -> None:
        run = parse_test_output(FAIL_OUTPUT)
        assert (run.total, run.passed, run.failed, run.errors, run.skipped) == (4, 1, 1, 1, 1)
        by_name = {case.name: case for case in run.cases}
        assert by_name["test_bad"].kind == "assertion"
        assert by_name["test_bad"].file_path == "tests/test_customers.py"
        assert by_name["test_bad"].line_no == 12
        assert "1 != 2" in by_name["test_bad"].message
        assert by_name["test_boom"].kind == "runtime"
        assert by_name["test_boom"].line_no == 20
        assert by_name["test_skip"].message == "not ready"

    def test_root_prefix_is_stripped_when_given(self) -> None:
        run = parse_test_output(
            FAIL_OUTPUT.replace("/workspaces/acme/demo/", "/tmp/project/"),
            root="/tmp/project",
        )
        bad = next(case for case in run.cases if case.name == "test_bad")
        assert bad.file_path == "tests/test_customers.py"

    def test_import_error_kind(self) -> None:
        run = parse_test_output(ERROR_ONLY_OUTPUT)
        assert run.total == 1
        assert run.errors == 1
        case = run.cases[0]
        assert case.kind == "import"
        assert case.file_path == "tests/test_customers.py"
        assert case.line_no == 3

    def test_zero_cases(self) -> None:
        run = parse_test_output(EMPTY_OUTPUT)
        assert (run.total, run.cases) == (0, [])
        assert "没有发现任何测试" in failure_summary(run)

    def test_empty_input_is_safe(self) -> None:
        run = parse_test_output("")
        assert run.total == 0
        assert run.cases == []

    def test_sandbox_header_is_ignored(self) -> None:
        wrapped = "exit_code=1 timed_out=False\nstdout:\n" + FAIL_OUTPUT
        run = parse_test_output(wrapped)
        assert run.total == 4
        assert run.failed == 1

    def test_relative_paths_are_kept(self) -> None:
        output = FAIL_OUTPUT.replace(
            "/workspaces/acme/demo/tests/test_customers.py", "tests/test_customers.py"
        )
        run = parse_test_output(output)
        bad = next(case for case in run.cases if case.name == "test_bad")
        assert bad.file_path == "tests/test_customers.py"


class TestFailureSummary:
    def test_all_passed(self) -> None:
        run = parse_test_output(OK_OUTPUT)
        assert failure_summary(run) == "全部通过：2/2。"

    def test_failed_summary_lists_locations_and_kinds(self) -> None:
        summary = failure_summary(parse_test_output(FAIL_OUTPUT))
        assert "共 4 条用例" in summary
        assert "[assertion] test_bad (tests/test_customers.py:12)" in summary
        assert "[runtime] test_boom (tests/test_customers.py:20)" in summary
        assert "test_add" not in summary

    def test_skipped_only_is_not_a_failure(self) -> None:
        output = """test_skip (tests.test_customers.TestCustomers.test_skip) ... skipped 'later'

----------------------------------------------------------------------
Ran 1 test in 0.001s

OK (skipped=1)
"""
        run = parse_test_output(output)
        assert run.skipped == 1
        assert failure_summary(run) == "全部通过：0/1。"


def test_parsed_case_is_frozen() -> None:
    case = ParsedCase(name="x", status="passed")
    try:
        case.name = "y"  # type: ignore[misc]
    except Exception as exc:  # frozen dataclass 应抛 FrozenInstanceError
        assert "frozen" in str(exc).lower() or "cannot assign" in str(exc).lower()
    else:  # pragma: no cover
        raise AssertionError("ParsedCase 应该是不可变的")
