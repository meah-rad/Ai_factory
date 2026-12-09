import unittest

from app.modules.m03_agents.service.dev_runner import _tester_verdict


class TesterVerdictTests(unittest.TestCase):
    def test_accepts_explicit_pass_heading(self):
        self.assertIs(_tester_verdict("## 结论：通过\n已覆盖核心功能"), True)

    def test_rejects_explicit_failure_heading(self):
        self.assertIs(_tester_verdict("## 结论：未通过\n发现一项缺陷"), False)
        self.assertIs(_tester_verdict("结论：不通过"), False)

    def test_unknown_or_missing_verdict_fails_closed(self):
        self.assertIsNone(_tester_verdict("检查完毕，详情如下"))
        self.assertIsNone(_tester_verdict(""))


if __name__ == "__main__":
    unittest.main()
