# 贡献说明

先读 [安全范围](SECURITY.md) 和 [协作流程](docs/agent-workflow.md)。使用 Python 3.10+ 和 Git 2.30+。

1. 基于最新主分支建立小分支。用合成样例说明改动前的问题，保留无关的本地修改。
2. 运行以下检查，记录结果和环境限制。同步测试使用临时 Git 仓库，覆盖离线、并发与冲突处理。不能据此声称已验证真实 SSH、定时器或助手读取。

~~~sh
python -B -X utf8 -m unittest -v
python -B -X utf8 tools/test_check_repo.py -v
~~~

3. 按文件暂存后审查 git diff --cached，运行 git diff --cached --check 和 python -B -X utf8 tools/check_repo.py。增加公开文件时同步审查两个允许清单。不要绕过忽略规则。
4. 使用 PR 模板记录问题、改动、测试与回退方法。未经授权不对外上传或修改真实部署。

## 回退

回退前可用 schedule.ps1 Status 检查本机计划，暂停对应任务并备份队列和专用私库。只撤回工具版本，不重置私库历史。需要找回旧摘要时先查 history，核对后作为新记录追加。存在并列版本时保留冲突，由用户决定后再 resolve 和 sync。
