# 混合策略时间解析实现指南

规则解析优先，LLM 兜底。在 add_task 内部实现，对 Agent 透明。

---

## 一、触发条件（满足任一则走 LLM）

1. **规则失败**：`parse_datetime` 或 `parse_recurring` 返回 `None`
2. **分钟丢失**：规则解析成功，但原文含「分」且 `result.minute == 0`（如「三点四十分」→ 15:00）

---

## 二、LLM 兜底

- **API**：复用 DeepSeek（DEEPSEEK_API_KEY）
- **模型**：deepseek-chat
- **输入**：时间文本 + 当前时间 + reminder_type
- **输出**：6 字段 cron

**校验失败**：重试 1 次，仍失败则返回 `None`，回退到规则结果（若有）
**回退**：LLM 失败时，若规则有结果则用规则结果；否则返回 `None`

---

## 三、数据流

```
reminder_value (自然语言)
  → 规则解析
  → 若规则成功且无分钟丢失 → 用规则结果
  → 若规则失败或分钟丢失 → 调用 LLM
  → LLM 返回 cron → 校验 → 使用
  → LLM 失败 → 回退规则结果（若有）或 None
```

---

## 四、模块修改

### time_parser.py

- `_parse_time_to_cron_with_llm(text, reminder_type)`：LLM 解析
- `_is_valid_cron_6(s)`：校验 6 字段格式
- `_text_has_minute(text)`：原文是否含「分」
- `parse_to_cron_hybrid(text, reminder_type)`：混合入口，返回 cron 或 None

### agent.py

- add_task 一次性/周期性：调用 `parse_to_cron_hybrid` 替代直接 `parse_datetime`/`parse_recurring`
- 一次性：`cron_str = parse_to_cron_hybrid(..., "once")` → `run_at = cron_to_datetime(cron_str)` → `schedule_once`，存储 cron_str
- 周期性：`cron_6 = parse_to_cron_hybrid(..., "recurring")` → `schedule_recurring`，存储 cron_6

### Agent instruction

- 强调 reminder_value 必须完整包含用户说的时间（含分钟），如「下午三点四十分」
