# Agent Bridge · 离线工作流

工具读取本地合成 fixtures，完成达人筛选、邀请计划和议价数组对齐检查，并汇总已有的逐行邀请结果。输入先经过三个工具的参数校验，模拟适配器再解析项目、收件人和线程等权威数据。所有演示数据与错误响应均为合成数据。

运行要求 **Python 3.10+**，仅使用标准库。实测版本为 **Python 3.13.12**。HTTPS 适配器为预留替换点。真实身份认证、资源归属校验、配额、发信、投递重试及所有业务写操作由生产平台负责。离线测试只验证本地边界和状态处理。

## 文件与命令

```text
├── answer.md                      # 权限、工具和输出契约
├── agent_bridge/
│   ├── agent_bridge.py             # CLI、规则及可替换适配器
│   ├── fixtures/fixtures.json      # 合成平台快照、请求与逐行结果
│   ├── test_agent_bridge.py        # unittest、mock 和真实 CLI 子进程
│   ├── README.md
│   ├── report.md                  # 默认场景报告
│   └── errors.log                 # 默认与坏 JSON 两次运行的日志汇总
├── report.md                      # 内容与子目录报告一致
└── errors.log                     # 内容与子目录日志一致
```

从仓库根目录执行。指定独立输出目录可以保留提交版产物。

```powershell
python --version
python -m py_compile agent_bridge/agent_bridge.py agent_bridge/test_agent_bridge.py
python -m unittest discover -s agent_bridge -v
python agent_bridge/agent_bridge.py --output-dir tmp/demo
python agent_bridge/agent_bridge.py --fixtures agent_bridge/fixtures/fixtures.json --output-dir tmp/custom
```

`--fixtures` 默认为 `agent_bridge/fixtures/fixtures.json`，传入其他路径可切换快照和请求。JSON 顶层包含快照时间 `asOf`、`creators`、`projects`、`threads`、`requests` 与 `inviteResults`。项目历史按达人标识维护，逐行结果带匹配的项目标识时也参与防重。报告位置从 1 开始；`requests[1]/creators[2]` 指第一个请求匹配到的第二条来源达人记录。`--output-dir` 默认是 `agent_bridge/`。单次 CLI 运行会写入该次运行的报告和日志。

## 复现正式产物

下面的 PowerShell 命令在临时目录中执行四次 CLI。它两次运行默认场景并比较报告与日志字节，再运行纯正常场景和独立损坏 JSON 场景。最终保留默认报告的原始字节，按顺序拼接默认场景的 8 条日志和损坏 JSON 场景的 1 条日志，并同步根目录副本。

```powershell
@'
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path.cwd()
bridge = root / "agent_bridge"
source = bridge / "fixtures" / "fixtures.json"
original = source.read_bytes()

with tempfile.TemporaryDirectory(dir=root, suffix=".tmp") as directory:
    work = Path(directory)

    def run(name, fixture, expected):
        output = work / name
        result = subprocess.run(
            [sys.executable, str(bridge / "agent_bridge.py"), "--fixtures", str(fixture),
             "--output-dir", str(output)],
            capture_output=True, text=True,
        )
        if result.returncode != expected:
            raise SystemExit(f"{name}: unexpected exit code {result.returncode}\n{result.stderr}")
        print(f"{name}: exit {result.returncode}")
        return (output / "report.md").read_bytes(), (output / "errors.log").read_bytes()

    report, default_log = run("default-first", source, 0)
    assert (report, default_log) == run("default-second", source, 0)

    clean = json.loads(original)
    clean["requests"] = [
        {"tool": "screen_creators", "params": {"platform": "YouTube"}},
        {"tool": "plan_invite_batch", "params": {"projectId": "project-spring", "creatorIds": ["creator-amber"]}},
        {"tool": "draft_negotiation", "params": {"threadId": "thread-aligned"}},
    ]
    clean["inviteResults"] = [{"creatorId": "creator-next", "status": "queued"}]
    clean_input = work / "clean.json"
    clean_input.write_text(json.dumps(clean), encoding="utf-8")
    clean_report, clean_log = run("clean", clean_input, 0)
    assert not clean_log
    assert all(code in clean_report for code in (b"matched", b"eligible", b"aligned", b"queued"))

    broken_input = work / "broken.json"
    broken_input.write_text('{"fixture":', encoding="utf-8")
    _, broken_log = run("broken-json", broken_input, 1)
    assert json.loads(broken_log)["code"] == "invalid_json"
    assert source.read_bytes() == original

    merged_log = default_log + broken_log
    entries = [json.loads(line) for line in merged_log.splitlines()]
    assert {row["code"] for row in entries} == {
        "missing_field", "quota_429", "auth_401", "auth_403", "invalid_json",
    }
    for name, payload in (("report.md", report), ("errors.log", merged_log)):
        for folder in (bridge, root):
            (folder / name).write_bytes(payload)
        assert (bridge / name).read_bytes() == (root / name).read_bytes()
        print(f"{name}: {hashlib.sha256(payload).hexdigest()}")
    print(f"Log rows: {len(default_log.splitlines())} default + {len(broken_log.splitlines())} broken JSON")
'@ | python -
```

可再从仓库根目录独立对照两组文件哈希。

```powershell
Get-FileHash -Algorithm SHA256 -Path report.md, agent_bridge/report.md, errors.log, agent_bridge/errors.log
git status --short --ignored --untracked-files=all
```

## 已执行的验证

语法检查通过，`unittest` **24 项全部通过**，包括使用最新 `answer.md` 的契约一致性检查和两项独立 CLI 集成测试。默认场景两次均退出 `0`，两次报告和原始日志字节一致。纯正常场景退出 `0`，日志为空。损坏 JSON 场景退出 `1`，实际生成一条文件级诊断。默认输入中出现记录级或请求级错误时，后续独立对象仍继续处理。

生成报告的投递状态示例来自 `inviteResults[4]`。

```text
- **inviteResults[4]**（可推进）
  - 证据：invite_result / failed/drain_budget_exceeded。排空预算已耗尽，此行尚未投递。
  - 下一步：需服务端下轮重试；可查询后续投递状态。
```

提交日志使用 JSON Lines。以下三行分别来自默认场景的记录级、请求级诊断和损坏 JSON 场景的文件级诊断。

```jsonl
{"scope": "record", "source": "screen_creators", "object_id": "requests[1]/creators[6]", "code": "missing_field"}
{"scope": "request", "source": "screen_creators", "object_id": "requests[8]", "code": "quota_429", "retry_after_seconds": 30}
{"scope": "file", "source": "input_file", "object_id": "fixtures", "code": "invalid_json"}
```

默认场景另有 `auth_401` 和 `auth_403`。离线工具记录限流与权限错误，真人或受控调用方根据授权和 `Retry-After` 处理允许的查询。排空预算耗尽由服务端在下一轮重试投递。两份提交产物均已核对常见凭据特征、邮箱、原始请求和上游正文。
