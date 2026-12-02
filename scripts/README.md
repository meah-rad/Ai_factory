# 一键自检（Windows PowerShell）

用法：`pwsh -File scripts/check.ps1`

检查项：
1. docker compose 配置语法正确
2. 四个服务容器全部在运行
3. `/health` 返回 200 且 database / redis 均为 ok
4. 前端首页返回 200

任何一项失败即以非 0 退出码结束，便于接 CI。
