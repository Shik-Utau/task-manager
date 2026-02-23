"""事务管理助手 Agent - 使用 DeepSeek 模型"""
from typing import Optional

from google.adk.agents import Agent
from google.adk.models.lite_llm import LiteLlm

from . import storage


def get_current_time() -> dict:
    """返回当前时间，用于 Agent 了解当前时刻。

    Returns:
        dict: 包含 status 和 report 的字典。
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Asia/Shanghai")
    now = datetime.now(tz)
    report = now.strftime("%Y-%m-%d %H:%M:%S %Z")
    return {"status": "success", "report": report}


def add_task(
    content: str,
    reminder_type: str = "none",
    reminder_value: Optional[str] = None,
) -> dict:
    """添加事务。

    Args:
        content: 事务内容描述
        reminder_type: 提醒类型。'none' 表示无提醒（需后续补充时间），'once' 表示一次性提醒，'recurring' 表示周期性提醒
        reminder_value: 提醒时间。reminder_type=none 时留空；once 时传自然语言如「明天9点」或 ISO 时间；recurring 时传「每周一9点」或 cron 表达式

    Returns:
        dict: 包含 id, status, content 的字典
    """
    result = storage.add_task(content, reminder_type, reminder_value)
    if result.get("status") != "success":
        return result

    task_id = result["id"]

    # 一次性提醒：混合策略解析，存储 6 字段 cron
    if reminder_type == "once" and reminder_value:
        from .time_parser import parse_to_cron_hybrid, cron_to_datetime
        from .scheduler import schedule_once

        cron_str = parse_to_cron_hybrid(reminder_value, "once")
        if cron_str:
            run_at = cron_to_datetime(cron_str)
            if run_at:
                schedule_once(task_id, content, run_at)
            storage.update_task(task_id, reminder_value=cron_str)
            result["reminder_scheduled"] = True
        else:
            result["reminder_scheduled"] = False
            result["hint"] = "无法解析提醒时间，请用更明确的格式如「明天9点」「下午三点四十分」"

    # 周期性提醒：混合策略解析，存储 6 字段 cron
    elif reminder_type == "recurring" and reminder_value:
        from .time_parser import parse_to_cron_hybrid
        from .scheduler import schedule_recurring

        cron_6 = parse_to_cron_hybrid(reminder_value, "recurring")
        if cron_6:
            schedule_recurring(task_id, content, cron_6)
            storage.update_task(task_id, reminder_value=cron_6)
            result["reminder_scheduled"] = True
        else:
            result["reminder_scheduled"] = False
            result["hint"] = "无法解析周期规则，请用「每周一9点」「每月1号」等格式"

    return result


def query_tasks(
    status_filter: Optional[str] = None,
    date_filter: Optional[str] = None,
) -> list[dict]:
    """查询事务列表。

    Args:
        status_filter: 状态筛选。'pending' 未完成，'completed' 已完成，'cancelled' 已取消。不传则返回全部
        date_filter: 日期筛选，格式 YYYY-MM-DD。如 '2025-02-23' 表示当天创建的事务。不传则不过滤日期

    Returns:
        list: 任务列表，每项含 id, content, reminder_type, reminder_value, status, created_at
    """
    return storage.query_tasks(status_filter, date_filter)


def update_task(
    task_id: int,
    content: Optional[str] = None,
    reminder_type: Optional[str] = None,
    reminder_value: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    """更新事务。

    Args:
        task_id: 事务 ID
        content: 新内容（可选）
        reminder_type: 新提醒类型（可选）
        reminder_value: 新提醒时间（可选）
        status: 新状态。'completed' 标记完成，'cancelled' 取消

    Returns:
        dict: {"status": "success"} 或 {"status": "error", "error_message": "..."}
    """
    return storage.update_task(task_id, content, reminder_type, reminder_value, status)


def delete_task(task_id: int) -> dict:
    """删除事务。

    Args:
        task_id: 事务 ID

    Returns:
        dict: {"status": "success"} 或 {"status": "error", "error_message": "..."}
    """
    return storage.delete_task(task_id)


root_agent = Agent(
    name="task_agent",
    model=LiteLlm(model="deepseek/deepseek-chat"),
    description="事务管理助手，帮助用户添加、查询、更新、删除事务，并在合适时间提醒。",
    instruction=(
        "你是一个事务管理助手。你可以：\n"
        "1. 使用 get_current_time 获取当前时间\n"
        "2. 使用 add_task 添加事务。content 为事务内容；若用户说明了提醒时间：\n"
        "   - 一次性（如「明天9点」「下午三点四十分」）用 reminder_type='once'，reminder_value 必须完整包含用户说的时间（含分钟）\n"
        "   - 周期性（如「每周一9点」「每月1号」「每天8点」）用 reminder_type='recurring'，reminder_value 必须完整包含时间描述\n"
        "   - 未说明时间时用 reminder_type='none'，并友好提示用户补充时间\n"
        "3. 使用 query_tasks 查询事务。status_filter 可为 'pending'/'completed'/'cancelled'；date_filter 为 YYYY-MM-DD 格式\n"
        "4. 使用 update_task 更新事务或标记完成/取消\n"
        "5. 使用 delete_task 删除事务\n"
        "6. 用简洁清晰的中文回复用户\n\n"
        "当用户添加事务但未说明时间时，务必提示「请补充提醒时间」。"
    ),
    tools=[get_current_time, add_task, query_tasks, update_task, delete_task],
)
