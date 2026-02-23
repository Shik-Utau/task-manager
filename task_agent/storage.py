"""事务存储层 - SQLite 持久化"""
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

# 数据库文件路径（相对于 agent 目录）
DB_PATH = Path(__file__).parent / "tasks.db"

# reminder_type: none | once | recurring
# status: pending | completed | cancelled


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                reminder_type TEXT NOT NULL DEFAULT 'none',
                reminder_value TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)


def add_task(
    content: str,
    reminder_type: str = "none",
    reminder_value: Optional[str] = None,
) -> dict:
    """添加事务。

    Args:
        content: 事务内容
        reminder_type: none | once | recurring
        reminder_value: 时间戳或 cron/规则字符串，reminder_type=none 时为 None

    Returns:
        包含 id 和 status 的字典
    """
    _init_db()
    now = datetime.now().isoformat()
    with _get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO tasks (content, reminder_type, reminder_value, status, created_at, updated_at)
            VALUES (?, ?, ?, 'pending', ?, ?)
            """,
            (content, reminder_type, reminder_value, now, now),
        )
        conn.commit()
        task_id = cur.lastrowid
    return {"id": task_id, "status": "success", "content": content}


def query_tasks(
    status_filter: Optional[str] = None,
    date_filter: Optional[str] = None,
) -> list[dict]:
    """查询事务。

    Args:
        status_filter: pending | completed | cancelled，不传则返回所有
        date_filter: 日期字符串 YYYY-MM-DD，用于筛选当天；不传则不过滤日期

    Returns:
        任务列表，每项为 dict
    """
    _init_db()
    conditions = []
    params = []
    if status_filter:
        conditions.append("status = ?")
        params.append(status_filter)
    if date_filter:
        conditions.append("date(created_at) = ?")
        params.append(date_filter)

    where = " AND ".join(conditions) if conditions else "1=1"
    sql = f"SELECT id, content, reminder_type, reminder_value, status, created_at FROM tasks WHERE {where} ORDER BY created_at DESC"

    with _get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()

    return [
        {
            "id": r["id"],
            "content": r["content"],
            "reminder_type": r["reminder_type"],
            "reminder_value": r["reminder_value"],
            "status": r["status"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def update_task(
    task_id: int,
    content: Optional[str] = None,
    reminder_type: Optional[str] = None,
    reminder_value: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    """更新事务。

    Returns:
        {"status": "success"} 或 {"status": "error", "error_message": "..."}
    """
    _init_db()
    updates = []
    params = []
    if content is not None:
        updates.append("content = ?")
        params.append(content)
    if reminder_type is not None:
        updates.append("reminder_type = ?")
        params.append(reminder_type)
    if reminder_value is not None:
        updates.append("reminder_value = ?")
        params.append(reminder_value)
    if status is not None:
        updates.append("status = ?")
        params.append(status)

    if not updates:
        return {"status": "error", "error_message": "没有要更新的字段"}

    updates.append("updated_at = ?")
    params.append(datetime.now().isoformat())
    params.append(task_id)

    with _get_conn() as conn:
        cur = conn.execute(
            f"UPDATE tasks SET {', '.join(updates)} WHERE id = ?",
            params,
        )
        conn.commit()
        if cur.rowcount == 0:
            return {"status": "error", "error_message": f"未找到 id={task_id} 的事务"}
    return {"status": "success"}


def delete_task(task_id: int) -> dict:
    """删除事务。

    Returns:
        {"status": "success"} 或 {"status": "error", "error_message": "..."}
    """
    _init_db()
    with _get_conn() as conn:
        cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
        if cur.rowcount == 0:
            return {"status": "error", "error_message": f"未找到 id={task_id} 的事务"}
    return {"status": "success"}


def get_task(task_id: int) -> Optional[dict]:
    """根据 id 获取单个事务。"""
    _init_db()
    with _get_conn() as conn:
        row = conn.execute("SELECT id, content, reminder_type, reminder_value, status, created_at FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "content": row["content"],
        "reminder_type": row["reminder_type"],
        "reminder_value": row["reminder_value"],
        "status": row["status"],
        "created_at": row["created_at"],
    }
