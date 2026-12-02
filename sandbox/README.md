# sandbox/ — 开发沙箱镜像与命令白名单

Agent 生成的代码**只能在沙箱容器里执行**（ARCHITECTURE.md §7.2：用户代码半可信）。

## 铁律

1. 沙箱**不给**宿主目录写权限，只挂载 `WORKSPACE_ROOT/<project>` 一个子目录
2. 默认**无外联**，仅通过代理放行白名单域名（模型 API、包管理器）
3. 必须限 `--cpus`、`--memory`、`--pids-limit` 与执行超时
4. 禁止 `--privileged`、禁止挂载 `docker.sock`、禁止 `--network host`

## 命令白名单（`allowlist.yaml`）

```yaml
allow:
  - [git, status]
  - [git, diff]
  - [git, add, "-A"]
  - [git, commit, "-m"]
  - [npm, install]
  - [npm, run, build]
  - [pnpm, test]
  - [pytest]
  - [python, -m, pytest]
deny:
  - ["*", "curl*"]      # 禁止 curl | sh 类远程执行
  - ["*", "rm", "-rf", "/"]
```

匹配规则：**argv 前缀匹配 + 无 shell 解释**（`shell=False`），所以 `;`、`&&`、`$()` 天然无效。

## 待落地（Day 5）

- [ ] `sandbox/Dockerfile`：python + node + git 的基础镜像
- [ ] `sandbox/allowlist.yaml` 与校验函数
- [ ] 资源限额与超时（由 deploy-service 落实）

> 现在（Day 1）本目录为空。Day 5 才有第一个真正需要执行的命令。
