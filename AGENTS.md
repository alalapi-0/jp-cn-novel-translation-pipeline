# Agent 入口说明

## Codex 条件入口

本节是 Codex 的启动路由；下文历史全量必读、Cursor 探针和交接要求不自动适用于 Codex。

- 默认读本文件本节与 `governance/round_state.yaml`。后者是唯一当前状态；`codex_governance` 是当前授权治理单元，其余历史字段和旧报告不能恢复旧轮次或证明整个作品已完成。
- 产品行为按 `docs/product_final_state_spec.md`；领域流程再读对应协议。审核/导出/TM 修复读 `src/workbench/` 对应实现和测试；不默认全文读取所有路线图。
- Codex 可以独立执行当前已授权任务，无需 Cursor 交接、探针、配置或进程。禁止从 Codex 执行 `.cursor`、`tool_probe.py`、`scan_repo_inventory.py` 或 Cursor MCP 检查。
- 所有者已授权本仓库每个实施轮结束时，将已验证且非敏感的工程变更提交并正常同步到既有 GitHub `main`，再继续下一轮；不逐轮重复询问。保护分支、CI 与当前明确的任务限制仍须遵守。
- 公开仓库只接收工程材料。真实正文、凭据、数据库、私人任务消息和运行审计明细留在本地。`governance/round_state.yaml` 与规划文档若包含这些本地细节，提交其脱敏工程检查点，保留本机完整文件；远端摘要不能代替本地运行证据或恢复已关闭的资料读取机会。
- 先按 README 的开发依赖说明建立项目 `.venv`（隔离工作树可使用自己的忽略环境），执行 `.venv/bin/python scripts/agent_gate.py --json`。门禁只运行当前隔离样例；不能在真实工作区上用样例覆盖已有运行数据。
- 正常验证：`npm run check:tooling -- --surface codex` 保留 gate、报告、引用、协议及完整 Python 测试；UI 变更另跑 `npm run test:ui`，使用隔离样例与独立服务，不复用未知端口服务。
- 每个有状态变化的执行单元更新唯一状态；报告是验收证据，不是第二个下一轮权威。`hub.connection.yaml` 只维护稳定映射；业务字段由状态源派生。
- `ALL-PROJECTS-CODEX-GOVERNANCE-V1` 已获所有者授权修复本项目并交付验收候选到远端主分支；仍须独立审查、正常推送、远端祖先和 CI 验证。其他任务按其当前授权，不继承本任务的主分支交付权限。
- 本治理单元内：不读取秘密或真实正文，不调用付费 API，不改变 scheduler 暂停、模型、预算、队列、原始素材或正式译文，不推进旧 FS/章节任务。保护原工作区，当前治理改动在隔离工作树完成。


## Agent与Hub生命周期

创建、接手及收尾读取当前宿主共享 `~/.agents/pch-project-contract.md`。开工用 `pch-project begin --project-id light-novel` 读取Hub管理意图与原唯一状态；实际写责者更新 `governance/round_state.yaml` 后，按契约以新请求、来源SHA/CAS执行finish并核对持久终态。Hub映射仍读取原 `codex_governance`，不复制业务台账；公开工程检查点不能替换本机完整唯一状态。登记、显式刷新、周期范围和客户端实际采用分别验收，规则落盘不表示活动会话热加载。

Hub治理不恢复翻译、研究或旧Goal，不改变现有review-save选择、`UNPROTECTED`、真实作品/风格/人工接受门。RR源码和隔离反馈测试不等于原生服务资格或部署；`deploy/rr` 的固定现场adopt/refresh脚本保留为历史候选，不作为开工或收尾动作执行。历史closure分支保留；不得以整合Git为由恢复旧macOS/固定角色交付链、替换当前来源绑定与显式选择导出，或上传私人State/执行记录。

本文件告诉 Agent 如何阅读、行动和避免风险。**Cursor 与 Codex 共用本文件。** `governance/repo_protocol_standard.yaml` 管理跨仓库安全与治理规则；本项目的产品目标、阶段顺序和验收终点以 `docs/product_final_state_spec.md` 为最高锚点（项目级 override 见 `project.yaml`）。Tool-aware Agent Layer 2.0 机器配置见 `agent_layer.yaml`。

## 🎯 最终成品规格（最高优先级，2026-06-10 起）

**`docs/product_final_state_spec.md` 是本仓库最高级别目标锚点**，优先级高于普通 Roadmap、Round Report、临时 Prompt 与单轮执行指令。任何冲突以它为准。任何 Agent 不得删除、弱化或绕过该文件。

每轮推进前必读（按序）：

1. `docs/product_final_state_spec.md` —— 最终成品规格 / 防跑偏锚点
2. `docs/next_agent_execution_protocol.md` —— 每轮标准执行流程
3. `docs/final_state_implementation_roadmap.md` —— 总路线图（S0–S15 阶段）
4. `docs/final_state_round_task_list.md` —— 轮次任务（FS-000…FS-070，含状态）
5. `docs/phase_acceptance_criteria.md` —— 阶段验收（可检查条件）
6. `docs/definition_of_done.md` —— 各级 Done 定义
7. `docs/non_goals_and_guardrails.md` —— 非目标与防跑偏约束
8. `docs/local_scheduler_runbook.md` —— 本地调度（S1 完成后存在）
9. `docs/translation_production_protocol.md` —— API / Agent 额度双路径翻译协议
10. `docs/translation_consistency_protocol.md` —— 一致性治理 / 唯一最终译文协议

执行要点：

- **下一轮做什么**：在 `final_state_round_task_list.md` 中找第一个未完成的 FS 轮，按其"输入 / 文件 / 命令 / 验收 / 禁止 / 产物"执行；不重新发明路线。
- **当前状态以探针为准**：先运行 `python3 scripts/local_scheduler_status.py --json`、`python3 scripts/check_orphan_workers.py --json`、`python3 scripts/check_final_translation_singleton.py --json`；叙述性快照若与探针冲突，先修正文档再推进。2026-06-18 v2.0 实测为 `current_phase=final_ready`、scheduler paused、`next_round_id=null`、0 active / 0 orphan worker、singleton final PASS。
- **生产翻译有两条合法路径**：外部真实 API（cost guard + 预算限制 + pause file 尊重）或 Agent 自身额度（结构化写入 + 一致性校对 + 报告记录）。生产模型切换 / 并发 / 提价需用户确认。
- **Web UI 是主线**而非附属：UI 轮必须真实浏览器 before/after 检查（页面、console、network），中文优先，统一设计系统，危险操作二次确认。
- **旧 R-MR / refinement / production_candidate 路线已废弃**：不得作为下一轮主任务；旧文档只可作历史参考。
- **永远不得**：自动标记 human_approved_final、自动发布、覆盖 baseline / 原文、提交真实正文或密钥、`git add .`、留下 orphan worker。
- **门禁串行执行**：`agent_gate.py` 会运行诊断 worker；不要与 `local_scheduler_tick.py` 并行启动，避免安全门禁把瞬时诊断进程判为并发 worker。
- P0 / P1 未清零不做 P2 / P3；硬阻塞时停止并输出 BLOCKED（见 `non_goals_and_guardrails.md` §7）。

## Repo Mission

中日文小说互译生产流水线：双向翻译、术语/角色一致性、批量翻译、一致性校对、唯一最终译文导出与前端 Workbench。最终成品：本地 Web UI 驱动的全书"翻译 → 一致性检查 → baseline → singleton final export"生产系统（见最终规格 v2.0）。默认非生产发布。

## Tool-aware 每轮必读（Layer 2.0）

在下方治理顺序之前或并行读取：

1. `AGENTS.md`（本文件）
2. `agent_layer.yaml`
3. `agent_tools.yaml`
4. `docs/TOOL_USAGE_POLICY.md`
5. `docs/AGENT_RUNBOOK.md`
6. `reports/latest-agent-report.json`
7. `docs/TOOL_INVENTORY.md` 或 `reports/tool_probe_report.json`

## Read First（治理顺序）

1. `governance/repo_protocol_standard.yaml`
2. `docs/product_final_state_spec.md`
3. `project.yaml`
4. `governance/agent_policy.yaml`
5. `governance/round_state.yaml`
6. `governance/file_role_map.yaml`
7. `governance/novel_pipeline_contract.yaml`
8. `README.md`
9. `docs/index.md`

## 本仓库追加必读（治理与推进）

10. `docs/project_vision.md`
11. `docs/architecture_overview.md`
12. `docs/governance_rules.md`
13. `docs/repo_protocol_alignment.md`
14. `docs/agent_operating_manual.md`
15. `docs/agent_tooling_strategy.md`
16. `docs/translation_production_protocol.md`
17. `docs/translation_consistency_protocol.md`
18. 当前轮 Prompt（`prompts/round_XX_*.md` 或对应模板）

旧 Round 路线图已移入 `docs/archive/legacy_roadmaps/`，仅作历史参考；与 v2 最终规格冲突时不得作为任务来源。

## 编辑前检查

- 使用 grep/glob 定位文件，避免全量读取大文件
- 禁止扫描：`.git/`、`node_modules/`、`.venv/`、`.cursor/`、`cache/`、`logs/`
- 禁止读取或打印 `.env` 内容
- 治理轮不得启动真实翻译或调用真实 API
- 运行 `scripts/agent_gate.py`（Round 41 起，实现前手动对照 `docs/agent_gate_and_protocol_check.md`）

## 编辑后检查

- 更新 `governance/round_state.yaml`
- 治理变更写入 `docs/reports/`（本地，默认不提交敏感报告正文）
- 用户或轮次 Prompt 明确要求时再 commit；commit 前确认无 `.env`/密钥/真实原文/真实译文
- push 需用户明确授权

## 硬阻塞

见 `docs/agent_operating_manual.md` 第 5.4 节。

## 工具链

见 `docs/agent_tooling_strategy.md`、`docs/mcp_playwright_setup_plan.md`、`docs/agent_skills/mcp_usage_skill.md`、`docs/agent_skills/translation_qa_skill.md`。

## MCP Tools

当前项目要求启用以下 **Workspace MCP Servers**（见 `.cursor/mcp.json`，与 Cursor 全局 MCP 合并，不覆盖已有全局配置）：

- `chrome-devtools`
- `context7`
- `filesystem`
- `github`
- `playwright`
- `stitch`

| Server | 用途 |
|--------|------|
| `chrome-devtools` | 浏览器调试、console、network、页面状态检查 |
| `context7` | 查询第三方库和框架文档 |
| `filesystem` | 安全读取和检查当前项目文件（仅 `${workspaceFolder}`） |
| `github` | 仓库、提交、分支、issue、PR 等相关操作 |
| `playwright` | 浏览器自动化、页面操作、E2E 检查 |
| `stitch` | UI 设计、原型、screen HTML/截图、DESIGN 输入（见 `docs/design/stitch/`） |

**自动推进轮约定：**

- 自动推进轮开始前，Agent **必须**确认上述 MCP 已在 Cursor Settings → MCP 中加载（修改 `mcp.json` 后通常需 **Reload / 重启 Cursor**）。
- 若某个 MCP 不可用，Agent 需记录原因，并使用可用替代方案继续推进（见 `docs/agent_skills/mcp_usage_skill.md`）。
- 涉及页面、审核台、生成结果、预览、发布流程的任务，**必须**使用 `chrome-devtools` 或 `playwright` 进行真实浏览器检查；不得仅凭代码推断成功。
- 文档和依赖不确定时，优先用 `context7` 查询。
- GitHub 操作前必须 `git diff`，避免泄露密钥或未授权内容。
- 缺少 token / API Key 时进入 mock / dry-run，**不要**卡死整体流程（除非该 token 为当前轮唯一硬阻塞）。

**验证：** `node scripts/check_mcp_config.js` 或 `npm run check:mcp`；`npm run check:stitch`；亦可 `python3 scripts/check_mcp_config.py`

**禁止：** 提交 token / cookie / API Key；filesystem 授权系统根目录或整个用户主目录。

## Stitch Design MCP

1. 本项目可使用 **Stitch** 作为 UI 设计工具（server 名：`stitch`）。
2. 涉及 UI、页面、审核台、预览页、管理后台、视觉检查页时，Agent **应先查看**：
   - `docs/design/DESIGN.md`
   - `docs/design/stitch/README.md`
   - `docs/design/stitch/UI_TASKS.md`
   - `docs/design/stitch/PROMPT_TEMPLATES.md`
3. 若 Stitch MCP 可用，Agent 可用其生成：UI 原型、screen、screenshot、HTML、DESIGN.md、多方案 variants。
4. Stitch 生成结果 **必须保存到**：
   - `docs/design/stitch/exports/`
   - `docs/design/stitch/screenshots/`
   - `docs/design/stitch/reviews/`
5. Agent **不得** 将 Stitch 导出代码无审查地覆盖 `frontend/` 或 `src/` 业务代码。
6. 实现 UI 前须将 Stitch 结果拆成可落地任务（见 `docs/design/stitch/STITCH_WORKFLOW.md`）。
7. 实现 UI 后 **必须** 使用 Playwright 或 chrome-devtools 检查（见 `docs/testing/BROWSER_TESTING.md`）。
8. 若 Stitch MCP 不可用，记录原因（`governance/round_state.yaml` soft blockers 或轮次报告），并用文档模板继续推进。

配置：`STITCH_API_KEY` 环境变量；`npm run check:stitch`；详见 `docs/design/stitch/STITCH_MCP_SETUP.md`。

## Continuous Real API Multi-Agent Foundation

本仓库使用 `.agent_runtime/` 保存连续推进状态、任务队列、阻塞记录和本地检查报告。`.agent_runtime/status.json`、`.agent_runtime/queue.jsonl`、`.agent_runtime/blockers.jsonl` 可提交；各类运行报告、截图、日志和真实 API 摘要产物默认不提交。

使用 `scripts/agent.py` 管理轮次、队列和阻塞：

```bash
python3 scripts/agent.py status
python3 scripts/agent.py next
python3 scripts/agent.py queue
python3 scripts/agent.py enqueue --type bugfix --reason test_failure
python3 scripts/agent.py block --reason "..."
python3 scripts/agent.py unblock
```

每轮推进前应执行：

```bash
python3 scripts/agent.py status
python3 scripts/agent.py next
```

真实 API 小规模测试统一入口：

```bash
python3 scripts/run_real_api_smoke.py
python3 scripts/run_real_api_smoke.py --real
```

有 API Key 时优先真实 API 小测；没有 Key 时进入 dry-run 或 `missing_api_key`，不阻断可 mock / dry-run 的整体流程。脚本只从环境变量读取 Key，不读取 `.env`，不打印 Key，不保存完整真实 API 返回全文。

浏览器检查统一入口：

```bash
python3 scripts/run_browser_inspection.py
```

页面相关任务应由 Cursor 后续结合 MCP / Playwright / `chrome-devtools` 做真实浏览器检查。多 Agent 分工见 `docs/agent_workflow/`：

- `runner_agent.md`
- `browser_inspector_agent.md`
- `bugfix_agent.md`
- `quality_optimizer_agent.md`
- `continuous_multi_agent_loop.md`
- `quality_gate.md`

生成质量差时写入 `quality_optimization` 队列；流程 bug 时写入 `bugfix` 队列；页面显示问题写入 `browser_inspection` 或 `bugfix`。无硬阻塞时继续下一轮。

## Cursor Browser UI Workflow

浏览器 UI 推进须遵守 `docs/cursor_browser_ui_runbook.md` 与 `docs/cursor_tool_registry_check.md`。

1. Cursor 做 UI 优化时必须使用 **普通前台 Agent**。
2. **禁止 Multitask** 控制浏览器（子 Agent 通常不继承 Workspace MCP）。
3. 每轮 UI 实现必须先检查 **真实页面**（启动 dev server 后打开 URL）。
4. 每轮 UI 实现必须使用 **before / after** 浏览器检查（截图、console、network）。
5. **Stitch** 用作设计输入；导出物入 `docs/design/stitch/`，不得无审查覆盖业务代码。
6. **chrome-devtools** 用作页面调试（console、network、截图）。
7. **playwright** 用作回归测试（`npm run test:ui` 或 MCP）。
8. **filesystem** 用作文件真值检查（确认写入磁盘）。
9. **context7** 用作文档查询。
10. **github** 用作提交和远程状态（无 token 时降级 git/gh CLI）。
11. 微信已登录页面只允许 **wechat-chrome-session**（本项目通常不适用）。
12. 如果当前线程缺工具，输出 **`BLOCKED: MISSING_FROM_THREAD_TOOL_REGISTRY`**，不要继续假装执行。

**检查命令：** `npm run check:cursor-mcp`、`npm run check:mcp`、`npm run check:stitch`

**UI 轮 Prompt 模板：** `docs/prompts/CURSOR_UI_IMPLEMENTATION_PROMPT.md`

**Cursor Rules：** `.cursor/rules/cursor-browser-ui.mdc`、`.cursor/rules/no-multitask-for-browser.mdc`、`.cursor/rules/agent-layer.mdc`、`.cursor/rules/tool-usage.mdc`

---

## Tool-aware Agent Layer 2.0（Cursor + Codex）

### Tool Inventory

- 人类可读：`docs/TOOL_INVENTORY.md`
- 机器可读：`agent_tools.yaml`、`reports/tool_probe_report.json`
- 探针：`python3 scripts/tool_probe.py`

### Tool Usage Policy

`docs/TOOL_USAGE_POLICY.md` — 任务阶段 → 工具映射、禁止项、fallback。

### Search Policy

`docs/SEARCH_POLICY.md` — 何时必须搜索；结果写入 `docs/RESEARCH_NOTES.md`。

### Safe Operating Rules

- 默认禁止真实付费 API 与真实发布（见 `agent_layer.yaml`）
- 不读、不打印 `.env`
- 工具未知 → 只读探针；不可用 → 记录 `TOOL_UNAVAILABLE` / `BLOCKED_ENV`
- 详见 `docs/AGENT_SAFETY.md`、`docs/COST_CONTROL.md`

### Round Lifecycle

1. 读 Layer 2.0 必读文件 + `git status`
2. 工具探针 / 工具计划
3. 小范围实现（`docs/AGENT_ROADMAP.md` 中一条 AL-xxx）
4. 门禁：`python3 scripts/agent_gate.py --json`；必要时 `npm run check:tooling`
5. 报告：`reports/latest-agent-report.json` + `reports/agent_audit_log.jsonl`

### Common Commands

```bash
python3 scripts/tool_probe.py
python3 scripts/agent_gate.py --json
python3 scripts/user_view_test.py
npm run dev:frontend
npm run check:tooling
npm run test:py
npm run test:ui
python3 scripts/agent.py status
```

### Gate Commands

| 命令 | 输出 |
|------|------|
| `python3 scripts/agent_gate.py` | exit 0/1/2；`docs/reports/agent_gate_report.md` |
| `python3 scripts/agent_gate.py --json` | stdout JSON |
| — | `reports/gate_result.json` |

### Severity Rules

| 级别 | 含义 |
|------|------|
| P0 | 数据丢失、密钥泄露、无法启动、误触发真实 API/发布 |
| P1 | 主流程不可用、核心测试失败 |
| P2 | 非核心缺陷、UI 问题 |
| P3 | 文档、抛光 |

P0/P1 未清零不做 P2/P3。

### Report Format

Schema：`schemas/agent_round_report.schema.json`  
最新：`reports/latest-agent-report.json`  
说明：`docs/AGENT_REPORTING.md`

### Cursor-specific Notes

- 主力 Agent；MCP 见 `.cursor/mcp.json`
- UI 必须真实浏览器检查；禁止 Multitask 控浏览器
- Cloud Agent 额外依赖本文件中的命令与环境说明

### Codex-specific Notes

- 使用本文件顶部 Codex 条件入口；独立按当前所有者授权执行。
- `docs/CODEX_HANDOFF.md` 仅为历史交接模板，不是当前状态或启动依赖。

### MCP-specific Notes

见上文 MCP Tools 与 `docs/runbooks/mcp_browser_tools_runbook.md`。配置了就要在报告中说明是否使用。

### Browser / Playwright Notes

`docs/USER_VIEW_TESTING.md`、`docs/cursor_browser_ui_runbook.md`

### Real API / Real Publish Rules

仅当用户与环境变量显式允许且仓库协议允许。Agent Layer 轮默认 dry-run。

### Commit / Push Policy

用户或轮次 Prompt 明确要求才 commit；push 需用户授权；commit 前 `git diff` 查密钥与原文。

### Next Round Policy

读 `reports/latest-agent-report.json` 的 `next_recommended_round` 与 `docs/AGENT_ROADMAP.md`。

### Human Required Decisions

- 是否 push / 开 PR
- 是否启用真实 API 与成本上限
- 是否提交含 workspace 运行产物
- Codex 额度分配

### Prompt 模板

`docs/PROMPTS.md`

## Workspace Tooling Standard

本项目的通用 MCP 工具（chrome-devtools / playwright / context7 / github / stitch）与跨项目分工规则
遵循工作区级标准，详见：
`/Users/alalapi/PycharmProjects/.agent_workspace/docs/AGENT_TOOLING_STANDARD.md`

本项目专属、不可全局化的工具（如有）：见本文件 MCP 配置章节。
