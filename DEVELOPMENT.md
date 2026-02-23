# 开发流程

本文档基于 [PROJECT.md](./PROJECT.md) 中的项目描述，制定分阶段开发流程。

---

## 开发阶段总览

| 阶段 | 目标 | 预计产出 |
|------|------|----------|
| Phase 0 | 环境搭建与验证 | 可运行的 ADK 项目骨架 |
| Phase 1 | 基础事务管理 | 添加、查询事务，持久化存储 |
| Phase 2 | 一次性提醒 | 终端提醒 + 调度器 |
| Phase 3 | 周期性提醒 | 支持周期规则 |
| Phase 4 | 完善与优化 | 无时间提醒、状态管理、体验优化 |

---

## Phase 0：环境搭建与验证

### 目标

- 使用 uv 创建项目并安装 google-adk
- 验证 ADK 可正常运行
- 确定 Python 版本（≥ 3.10）

### 步骤

1. **初始化项目**
   ```bash
   uv init adk-task-manager
   cd adk-task-manager
   ```

2. **添加依赖**
   ```bash
   uv add google-adk
   ```

3. **创建最小 Agent**
   - 使用 `adk create` 或手动创建 `agent.py`
   - 定义 `root_agent`，配置 Gemini 模型

4. **配置 API Key**
   - 创建 `.env`，设置 `GOOGLE_API_KEY`
   - 将 `.env` 加入 `.gitignore`

5. **验证运行**
   ```bash
   uv run adk run .
   ```

### 验收标准

- [ ] `uv run adk run` 可启动交互式 CLI
- [ ] Agent 能正确响应简单对话

---

## Phase 1：基础事务管理

### 目标

- 实现事务的添加、查询、更新、删除
- 使用 SQLite 持久化
- 通过自然语言与 Agent 交互完成操作

### 步骤

1. **设计数据模型**
   - 表结构：`id`, `content`, `reminder_type`, `reminder_value`, `status`, `created_at`, `updated_at`
   - `reminder_type`: `none` | `once` | `recurring`
   - `reminder_value`: 时间戳或 cron/规则字符串
   - `status`: `pending` | `completed` | `cancelled`

2. **实现存储层**
   - 创建 `storage.py` 或 `db.py`
   - 封装 CRUD 接口：`add_task`, `query_tasks`, `update_task`, `delete_task`

3. **实现 Agent 工具（Tools）**
   - `add_task(content, reminder_time?)`：添加事务
   - `query_tasks(filter?)`：查询事务
   - `update_task(id, ...)`：更新事务
   - `delete_task(id)`：删除事务

4. **编写 Agent 指令（Instruction）**
   - 明确 Agent 如何理解用户意图（添加、查询、更新、删除）
   - 无时间时，提示用户补充时间

5. **集成与测试**
   - 在 CLI 中测试各类自然语言输入
   - 验证数据持久化与跨会话

### 验收标准

- [ ] 可通过自然语言添加事务（含/不含时间）
- [ ] 可查询「今天」「未完成」等条件
- [ ] 可更新、删除事务
- [ ] 重启后数据不丢失

---

## Phase 2：一次性提醒

### 目标

- 实现一次性提醒的调度与触发
- 使用终端输出送达提醒
- 确定运行模式（常驻进程）

### 步骤

1. **添加依赖**
   ```bash
   uv add apscheduler
   # 或 uv add apscheduler desktop-notifier
   ```

2. **实现时间解析**
   - 创建 `time_parser.py`
   - 使用 `dateparser` 或 `python-dateutil` 解析「明天 9 点」「下周二下午」等
   - 约定默认规则（如「下午」= 14:00）
   - 确定时区（如 `Asia/Shanghai`）

3. **实现提醒输出**
   - 创建 `notifier.py`
   - 封装终端输出接口

4. **实现调度器**
   - 创建 `scheduler.py`
   - 使用 APScheduler，在指定时间触发通知
   - 从存储中读取 `reminder_type=once` 且未过期的任务

5. **集成到主流程**
   - 添加事务时，若解析出时间，则注册到调度器
   - 主进程同时运行 Agent CLI 与调度器（或拆分为独立进程，按设计决策）

6. **处理「无时间」**
   - 添加时 Agent 即时回复「请补充提醒时间」
   - 存储时 `reminder_type=none`，`reminder_value=null`

### 验收标准

- [ ] 添加「明天 9 点开会」后，届时收到终端提醒
- [ ] 添加「记一下买牛奶」（无时间）时，收到补充时间的提示
- [ ] 通知内容正确显示事务内容

---

## Phase 3：周期性提醒

### 目标

- 支持「每周一 9 点」「每月 1 号」等周期规则
- 统一内部表示（cron 或自定义规则）

### 步骤

1. **设计周期表示**
   - 选择方案：cron 表达式 或 自定义结构（如 `{frequency: "weekly", weekday: 0, hour: 9}`）
   - 在存储中扩展 `reminder_value` 的格式

2. **实现周期解析**
   - 扩展 `time_parser.py`，解析「每周一」「每月 1 号」
   - 转换为内部表示

3. **扩展调度器**
   - APScheduler 支持 cron 触发器
   - 为周期性任务添加 cron job

4. **（可选）周期结束条件**
   - 若设计决策支持，增加 `end_date` 或 `repeat_count` 字段
   - 调度器检查并停止过期任务

### 验收标准

- [ ] 添加「每周一 9 点交周报」后，每周一收到通知
- [ ] 添加「每月 1 号还房贷」后，每月 1 号收到通知

---

## Phase 4：完善与优化

### 目标

- 实现待明确的设计决策
- 优化用户体验与稳定性

### 步骤

1. **无时间事务的定期提醒**（若采用）
   - 定时任务扫描 `reminder_type=none` 的任务
   - 发送「您有 X 个事务未设置提醒时间」的终端提醒
   - 确定频率（如每日一次）

2. **事务状态管理**
   - 支持「完成」「取消」
   - 查询时支持过滤已完成/已取消

3. **错误处理与日志**
   - 调度失败、通知失败的重试与日志
   - API 调用失败的友好提示

4. **文档与部署**
   - README：安装、配置、使用说明
   - 部署方式：systemd 服务、Docker（若需要）

### 验收标准

- [ ] 所有设计决策已实现或明确放弃
- [ ] 具备基本错误处理与日志
- [ ] 有可用的使用文档

---

## 开发规范建议

- **分支策略**：`main` 稳定，`develop` 开发，功能分支 `feature/xxx`
- **提交信息**：`feat: 添加事务存储层`、`fix: 修复时间解析歧义`
- **测试**：关键逻辑（时间解析、存储层）建议单元测试
- **依赖管理**：使用 `uv lock` 锁定版本，`uv.lock` 纳入版本控制

---

## 风险与应对

| 风险 | 应对 |
|------|------|
| uv 与 google-adk 兼容问题 | 备选：使用 pip + venv |
| 时间解析歧义多 | 优先支持明确格式，模糊情况由 Agent 追问 |
| 终端输出在无 TTY 时不可见 | 可考虑日志文件 |
| ADK 版本升级导致 API 变化 | 锁定 google-adk 版本，升级时单独验证 |
