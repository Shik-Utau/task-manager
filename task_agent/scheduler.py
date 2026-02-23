"""提醒调度器 - 使用 APScheduler，支持 6 字段 cron 存储格式"""
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from . import storage
from .notifier import notify

logger = logging.getLogger(__name__)

TZ = ZoneInfo("Asia/Shanghai")


def _parse_cron_to_datetime(cron_6: str) -> datetime | None:
    """解析 6 字段 cron 为 datetime，用于一次性任务。格式：分 时 日 月 周几 年"""
    parts = cron_6.strip().split()
    if len(parts) != 6:
        return None
    try:
        minute, hour, day, month, _, year = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), parts[4], int(parts[5])
        dt = datetime(year, month, day, hour, minute, 0, tzinfo=TZ)
        return dt
    except (ValueError, IndexError):
        return None


def _cron_6_to_5(cron_str: str) -> str:
    """6 字段转 5 字段，去掉最后的年字段，供 CronTrigger 使用。"""
    parts = cron_str.strip().split()
    if len(parts) == 6:
        return " ".join(parts[:5])
    return cron_str

_scheduler: BackgroundScheduler | None = None


def _get_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler()
        _scheduler.start()
    return _scheduler


def _notify_once(task_id: int, content: str) -> None:
    """一次性提醒回调：发送通知并标记完成。"""
    notify(title="事务提醒", message=content)
    storage.update_task(task_id, status="completed")


def _notify_recurring(task_id: int, content: str) -> None:
    """周期性提醒回调：仅发送通知，不标记完成。"""
    notify(title="事务提醒", message=content)


def schedule_once(task_id: int, content: str, run_at: datetime) -> str | None:
    """注册一次性提醒。

    Args:
        task_id: 事务 ID
        content: 事务内容
        run_at: 提醒时间（建议带时区）

    Returns:
        job_id 或 None（若时间已过期）
    """
    now = datetime.now(TZ)
    if run_at.tzinfo is None:
        run_at = run_at.replace(tzinfo=TZ)
    if run_at <= now:
        return None

    def job():
        _notify_once(task_id, content)

    sched = _get_scheduler()
    job_id = f"task_{task_id}_once"
    sched.add_job(job, DateTrigger(run_date=run_at), id=job_id, replace_existing=True)
    logger.info("已注册一次性提醒: task_id=%s, run_at=%s", task_id, run_at)
    return job_id


def schedule_recurring(task_id: int, content: str, cron_expression: str) -> str:
    """注册周期性提醒。支持 5 或 6 字段 cron，内部转为 5 字段。

    Args:
        task_id: 事务 ID
        content: 事务内容
        cron_expression: cron 表达式，5 或 6 字段，如 "0 9 * * 1 *"

    Returns:
        job_id
    """
    cron_5 = _cron_6_to_5(cron_expression)
    parts = cron_5.split()
    if len(parts) != 5:
        parts = ["0", "9", "*", "*", "*"]

    trigger = CronTrigger(
        minute=parts[0],
        hour=parts[1],
        day=parts[2],
        month=parts[3],
        day_of_week=parts[4],
        timezone=TZ,
    )

    def job():
        _notify_recurring(task_id, content)

    sched = _get_scheduler()
    job_id = f"task_{task_id}_recurring"
    sched.add_job(job, trigger, id=job_id, replace_existing=True)
    logger.info("已注册周期性提醒: task_id=%s, cron=%s", task_id, cron_expression)
    return job_id


def cancel_job(job_id: str) -> bool:
    """取消已注册的提醒任务。"""
    sched = _get_scheduler()
    try:
        sched.remove_job(job_id)
        return True
    except Exception:
        return False


def _scan_no_time_reminders() -> None:
    """扫描无时间事务，发送提醒用户补充时间的通知。"""
    tasks = storage.query_tasks(status_filter="pending")
    no_time = [t for t in tasks if t["reminder_type"] == "none"]
    if no_time:
        count = len(no_time)
        notify(
            title="事务提醒",
            message=f"您有 {count} 个事务未设置提醒时间，请及时补充。",
        )


def load_pending_reminders() -> None:
    """启动时从数据库加载未过期的提醒并注册到调度器。支持 6 字段 cron 及旧格式。"""
    tasks = storage.query_tasks(status_filter="pending")
    now = datetime.now(TZ)
    for t in tasks:
        if t["reminder_type"] == "once" and t["reminder_value"]:
            rv = t["reminder_value"]
            run_at = None
            # 优先尝试 6 字段 cron
            if rv.strip().count(" ") >= 5:
                run_at = _parse_cron_to_datetime(rv)
            if run_at is None:
                from dateparser import parse as dp_parse
                run_at = dp_parse(rv)
            if run_at:
                if run_at.tzinfo is None:
                    run_at = run_at.replace(tzinfo=TZ)
                if run_at > now:
                    schedule_once(t["id"], t["content"], run_at)
        elif t["reminder_type"] == "recurring" and t["reminder_value"]:
            cron = t["reminder_value"]
            if cron and " " in cron:
                schedule_recurring(t["id"], t["content"], cron)

    # 每日 9 点扫描无时间事务并提醒
    sched = _get_scheduler()
    sched.add_job(
        _scan_no_time_reminders,
        CronTrigger(hour=9, minute=0, timezone=TZ),
        id="scan_no_time",
        replace_existing=True,
    )
