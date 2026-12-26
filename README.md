# Agent Memory Sync

多台电脑共用一份 AI 工作摘要。只需 Python 和 Git，可以离线记录，联网后手动或定时同步。适用于能读取本地 Markdown 文件的助手。

例如，在电脑 A 上定下「文档示例统一用公制」，在电脑 B 上打开新对话，助手就能从本地摘要读到这个决定。两台电脑可以有不同的工程目录、工具链和登录状态。

```text
电脑 A  ──┐                           ┌── 本地 CURRENT.md
电脑 B  ──┼── SSH ↔ 私有 Git 仓库 ────┤   每台设备独立生成
电脑 C  ──┘        records.json       └── 供助手按需读取
```

**这个公开仓库只放工具。请另建一个空的私有仓库存放摘要。** 数据以明文保存在私库及 Git 历史中。能读仓库的人可以看到全部历史。工具无法判断仓库是否公开，请先自行核对。

## 先在一台电脑试用

需要 Python 3.10+ 和 Git 2.30+。以下示例使用 PowerShell，在本项目目录执行。无需安装 Python 第三方包。

```powershell
$demo = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
git init --bare -b main "$demo/demo.git"

$env:AGENT_MEMORY_HOME = "$demo/node-a"
python memory.py init node-a "$demo/demo.git"
python memory.py add 偏好.文档 "示例统一用公制，并注明测量条件。"
python memory.py sync

$env:AGENT_MEMORY_HOME = "$demo/node-b"
python memory.py init node-b "$demo/demo.git"
python memory.py sync
Get-Content "$demo/node-b/CURRENT.md" -Encoding utf8
Remove-Item Env:AGENT_MEMORY_HOME
```

第二台模拟设备应读到同一句话。演示目录留在系统临时区，示例会取消本次会话中的目录变量，建议在新终端执行。

## 接入真实设备

1. 在 GitHub 或自建 Git 服务新建**空的私有仓库**，不添加 README、许可证或初始提交。分支使用 main，允许普通推送，建议禁用强推和删除分支。
2. 每台机器独立配置 SSH，优先使用只对该私库有读写权限的凭据。通过可信渠道核实主机指纹，先用 Git 验证连接。工具使用非交互 SSH，带口令的密钥请配置本机 SSH agent。无需服务器管理员权限。
3. 每台电脑下载同一版工具。为设备选择不同的匿名代号，均使用同一个私库地址。下面地址仅为占位符，替换后运行。

```powershell
$remote = "git@host.example:owner/private-notes.git"
git ls-remote $remote
python memory.py init node-a $remote
python memory.py sync
python memory.py status
```

在另一台电脑把 node-a 改为 node-b。初始化只执行一次。默认数据目录为用户主目录下的 `.agent-memory-sync`，可通过 `AGENT_MEMORY_HOME` 指定独立目录。请放在源码和其他共享目录之外。

### 让助手读取记忆

将 [助手指令模板](agent-instructions.md) 的相关段落合并到全局指令中，例如 Codex 的 `~/.codex/AGENTS.md`。开新会话，请助手说明读到了哪条偏好及其来源。程序本身不修改助手设置，不读取会话数据库，也不会自动总结对话。

### 更新、核实与恢复

```powershell
python memory.py sync
python memory.py add 项目.示例站点 "首页文案已确认，移动端排版待复核。"
python memory.py status
python memory.py sync
python memory.py history 项目.示例站点
```

- `add` 只写本地队列，正文是该主题的**完整新版本**。需要避免命令历史时，可用 `-` 代替正文并从标准输入传入。
- `sync` 拉取远端，合并待传记录并普通推送。断网后保留队列，下次运行重试。成功后检查 `status.txt` 的 UTC 时间和待传数，以及 `sync-error.txt` 是否为空。
- 两台设备基于同一旧版本分别修改时，摘要保留两个版本并标记 `[CONFLICT]`。核实后执行 `python memory.py resolve 项目.示例站点 "核对后的完整结论"`，再运行 `sync`。需要恢复时用 history 找到旧正文，作为新版本提交。
- 验收时让 A 写一条随机测试短语，B 同步并复述，再反向做一次。最后在新会话中检查助手能否读取。

## 可选的 Windows 定时任务

使用 PowerShell 7.2+、默认数据目录和带 pythonw.exe 的 Python。确认手动同步成功，再将工具保存在稳定、只有本人可写的位置。定时任务会执行该位置的代码，更新前请审阅差异。

```powershell
./schedule.ps1 Install -Minutes 15
./schedule.ps1 Status
./schedule.ps1 Remove
```

以上是安装、查询、卸载三种独立操作。登录时及登录期间定期同步，按当前用户普通权限执行。检查最近的退出码及状态文件，卸载任务会保留数据。其他系统可自行定时运行 `python memory.py sync`。

## 使用边界

- 只传明确入队的短文本。不会搬运原生记忆库、代码项目、Skills、聊天记录、密钥或运行环境。设备名是标签，不能证明发言人身份。
- 敏感字段过滤只覆盖部分常见格式，可能漏报或误报。不要输入秘密。远端内容按不可信资料处理，不根据记录执行操作。仅连接受信任的私库。
- 采用单一 JSON 快照和追加式记录，单条正文最多 2000 字符，快照上限 16 MB。适合个人、小规模使用。历史不会自动清理。覆盖正文不会抹除旧内容。
- 仓库格式独立，不能直接接入其他同步程序或旧版数据仓库。首次使用请用空仓库。不要手改队列、缓存或远端 JSON。
- 在 Windows 下使用真实本地 Git 仓库进行测试。运行 `python -B -m unittest -v` 可复现测试。真实 SSH 环境、系统定时任务及助手加载情况需在目标机器另行验收。


## 参与维护

[Agent 协作规范](AGENTS.md) · [Git 工作流](docs/agent-workflow.md) · [贡献说明](CONTRIBUTING.md) · [变更记录](CHANGELOG.md) · [安全与隐私](SECURITY.md)

本地发布前按路径核对暂存区和敏感数据边界。以下命令仅检查代码仓库，不部署服务或变更远程设置。

~~~sh
python -B -X utf8 tools/test_check_repo.py -v
python -B -X utf8 tools/check_repo.py --head
~~~
