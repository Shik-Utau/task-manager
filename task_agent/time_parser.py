"""时间解析 - 将自然语言转换为具体时间，输出 6 字段 cron 格式。混合策略：规则优先，LLM 兜底。"""
import logging
import re
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

import dateparser

logger = logging.getLogger(__name__)

# 默认时区
DEFAULT_TZ = ZoneInfo("Asia/Shanghai")

# 模糊时间默认规则：早上=9:00, 下午=14:00, 晚上=19:00（仅当无具体点数时应用）
DEFAULT_HOURS = {
    "早上": 9,
    "上午": 9,
    "中午": 12,
    "下午": 14,
    "傍晚": 18,
    "晚上": 19,
    "夜里": 21,
}

# 中文数字映射
CN_NUMS = {
    "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


def _cn_num_to_arabic(text: str) -> str:
    """中文数字转阿拉伯数字。支持：六点、十点、十二点、十一点三十、二十点等。"""
    # 顺序重要：先匹配长模式
    # 二十X点
    text = re.sub(r"二十([一二三四五六七八九])点", lambda m: f"{20 + CN_NUMS[m.group(1)]}点", text)
    text = text.replace("二十点", "20点")
    # 十二点、十一点等（十+X点）
    text = re.sub(r"十([一二三四五六七八九])点", lambda m: f"{10 + CN_NUMS[m.group(1)]}点", text)
    text = text.replace("十点", "10点")
    # 二十X分、十二分、三十分等
    text = re.sub(r"二十([一二三四五六七八九])分", lambda m: f"{20 + CN_NUMS[m.group(1)]}分", text)
    text = re.sub(r"十([一二三四五六七八九])分", lambda m: f"{10 + CN_NUMS[m.group(1)]}分", text)
    text = re.sub(r"([一二三四五六七八九])十([一二三四五六七八九]?)分", lambda m: (
        f"{CN_NUMS[m.group(1)] * 10 + (CN_NUMS[m.group(2)] if m.group(2) else 0)}分"
    ), text)
    text = re.sub(r"三十分", "30分", text)
    text = re.sub(r"二十分", "20分", text)
    text = re.sub(r"点三十\b", "点30", text)
    #  single 一~九 点/分（最后处理，避免覆盖十二等）
    text = re.sub(r"([一二三四五六七八九])点", lambda m: f"{CN_NUMS[m.group(1)]}点", text)
    text = re.sub(r"([一二三四五六七八九])分", lambda m: f"{CN_NUMS[m.group(1)]}分", text)
    return text


def _parse_special_noon_midnight(text: str) -> Optional[tuple[int, int, bool]]:
    """处理中午十二点、凌晨十二点、晚上十二点等，返回 (hour, minute, add_day) 或 None。
    add_day: 晚上十二点需加一天（次日 0 点），凌晨/中午不加。"""
    text = text.strip()
    if "中午十二点" in text or "中午12点" in text:
        if "分" in text:
            m = re.search(r"(?:中午十二点|中午12点)([一二三四五六七八九十\d]{1,2})分", text)
            if m:
                try:
                    min_val = int(m.group(1))
                except ValueError:
                    min_val = CN_NUMS.get(m.group(1), 0)
                return (12, min_val, False)
        return (12, 0, False)
    if any(k in text for k in ["凌晨十二点", "凌晨零点", "晚上十二点", "凌晨12点", "晚上12点"]):
        add_day = "晚上" in text
        if "分" in text:
            m = re.search(r"(?:凌晨十二点|凌晨零点|晚上十二点|凌晨12点|晚上12点)([一二三四五六七八九十\d]{1,2})分", text)
            if m:
                try:
                    min_val = int(m.group(1))
                except ValueError:
                    min_val = CN_NUMS.get(m.group(1), 0)
                return (0, min_val, add_day)
        return (0, 0, add_day)
    return None


def _has_specific_hour(text: str) -> bool:
    """判断文本是否包含具体点数（如六点、9点），若有则不应套用 DEFAULT_HOURS。"""
    # 阿拉伯数字 X点
    if re.search(r"\d{1,2}点", text):
        return True
    # 中文数字 X点
    for cn in CN_NUMS:
        if f"{cn}点" in text:
            return True
    if "十点" in text or "十二点" in text or "十一点" in text:
        return True
    return False


def _normalize_time_text(text: str) -> str:
    """预处理中文时间表达，提高 dateparser 解析成功率。"""
    text = _cn_num_to_arabic(text)
    # 10点30分 -> 10:30
    text = re.sub(r"(\d{1,2})点(\d{1,2})分?", r"\1:\2", text)
    # 9点 -> 9:00
    text = re.sub(r"(\d{1,2})点\b", r"\1:00", text)
    return text


def parse_datetime(text: str) -> Optional[datetime]:
    """解析自然语言时间为 datetime（一次性）。

    支持：明天 9 点、下午六点、下周二下午、中午十二点、晚上十二点等。

    Args:
        text: 自然语言时间描述

    Returns:
        datetime 或 None（解析失败）
    """
    if not text or not text.strip():
        return None

    # 1) 优先处理特殊 12 点/0 点
    special = _parse_special_noon_midnight(text)
    if special is not None:
        hour, minute, add_day = special
        settings = {"TIMEZONE": "Asia/Shanghai", "RETURN_AS_TIMEZONE_AWARE": True, "PREFER_DATES_FROM": "future"}
        # 提取日期部分
        date_text = re.sub(r"中午十二点|中午12点|凌晨十二点|凌晨零点|晚上十二点|凌晨12点|晚上12点|\d{1,2}分", "", text).strip()
        if not date_text:
            date_text = "今天"
        base = dateparser.parse(date_text, settings=settings)
        if base is None:
            base = datetime.now(DEFAULT_TZ)
        if base.tzinfo is None:
            base = base.replace(tzinfo=DEFAULT_TZ)
        result = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if add_day:
            from datetime import timedelta
            result = result + timedelta(days=1)
        return result

    # 2) 常规解析
    text = _normalize_time_text(text)
    settings = {
        "TIMEZONE": "Asia/Shanghai",
        "RETURN_AS_TIMEZONE_AWARE": True,
        "PREFER_DATES_FROM": "future",
    }
    result = dateparser.parse(text, settings=settings)
    if result is None:
        return None

    # 3) 仅当无具体点数且结果为 00:00 时，应用 DEFAULT_HOURS
    if result.hour == 0 and result.minute == 0 and not _has_specific_hour(text):
        for keyword, hour in DEFAULT_HOURS.items():
            if keyword in text:
                result = result.replace(hour=hour, minute=0, second=0)
                break

    # 4) 仅时间无日期时：若已过该时刻则用次日
    now = datetime.now(DEFAULT_TZ)
    if result.tzinfo is None:
        result = result.replace(tzinfo=DEFAULT_TZ)
    # 若结果日期是今天且时间已过，则改为明天
    if result.date() == now.date() and result <= now:
        from datetime import timedelta
        result = result + timedelta(days=1)

    return result


def datetime_to_cron(dt: datetime) -> str:
    """将 datetime 转为 6 字段 cron 格式：分 时 日 月 周几 年。"""
    if dt.tzinfo:
        dt = dt.astimezone(DEFAULT_TZ)
    return f"{dt.minute} {dt.hour} {dt.day} {dt.month} * {dt.year}"


def parse_recurring(text: str) -> Optional[dict]:
    """解析周期性时间描述，返回 6 字段 cron。

    支持：每周一 9 点、每月 1 号、每天 8 点 等。
    """
    if not text or not text.strip():
        return None

    # 每天 X 点
    if "每天" in text or "每日" in text:
        dt = parse_datetime(text.replace("每天", "今天").replace("每日", "今天"))
        if dt:
            cron_5 = f"{dt.minute} {dt.hour} * * *"
            return {"type": "daily", "hour": dt.hour, "minute": dt.minute, "cron": f"{cron_5} *"}
        return {"type": "daily", "hour": 9, "minute": 0, "cron": "0 9 * * * *"}

    # 每周X
    weekdays = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 0, "天": 0}
    for day_cn, day_num in weekdays.items():
        if f"周{day_cn}" in text or f"星期{day_cn}" in text:
            dt = parse_datetime(text)
            hour = dt.hour if dt else 9
            minute = dt.minute if dt else 0
            cron_5 = f"{minute} {hour} * * {day_num}"
            return {"type": "weekly", "weekday": day_num, "hour": hour, "minute": minute, "cron": f"{cron_5} *"}

    # 每月 X 号
    if "每月" in text:
        match = re.search(r"(\d{1,2})\s*号", text)
        day = int(match.group(1)) if match else 1
        dt = parse_datetime(text)
        hour = dt.hour if dt else 9
        minute = dt.minute if dt else 0
        cron_5 = f"{minute} {hour} {day} * *"
        return {"type": "monthly", "day": day, "hour": hour, "minute": minute, "cron": f"{cron_5} *"}

    return None


def is_recurring(text: str) -> bool:
    """判断描述是否为周期性。"""
    keywords = ["每", "每周", "每天", "每月", "星期", "周"]
    return any(k in text for k in keywords)


def _is_valid_cron_6(s: str) -> bool:
    """校验是否为合法 6 字段 cron：分 时 日 月 周几 年。"""
    parts = s.strip().split()
    if len(parts) != 6:
        return False
    try:
        m, h, d, mo = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
        w, y = parts[4], parts[5]
        if not (0 <= m <= 59 and 0 <= h <= 23 and 1 <= d <= 31 and 1 <= mo <= 12):
            return False
        if w != "*" and not (0 <= int(w) <= 6):
            return False
        if y != "*" and not (2020 <= int(y) <= 2100):
            return False
        return True
    except (ValueError, TypeError):
        return False


def _text_has_minute(text: str) -> bool:
    """原文是否包含分钟信息（如四十分、30分、:40）。"""
    if not text:
        return False
    if re.search(r"\d{1,2}分", text) or re.search(r":\d{1,2}", text):
        return True
    for cn in ["十分", "二十分", "三十分", "四十分", "五十分", "十五分", "四十五分"]:
        if cn in text:
            return True
    if re.search(r"[一二三四五六七八九]十分?", text):
        return True
    return False


def _parse_time_to_cron_with_llm(text: str, reminder_type: str) -> Optional[str]:
    """用 LLM 将自然语言时间转为 6 字段 cron。失败返回 None。"""
    now = datetime.now(DEFAULT_TZ)
    now_str = now.strftime("%Y-%m-%d %H:%M")
    prompt = f"""当前时间：{now_str}（北京时间 Asia/Shanghai）

用户说的时间：{text}
提醒类型：{reminder_type}（once=一次性，recurring=周期性）

请输出 6 字段 cron 格式：分 时 日 月 周几 年
- 一次性(once)：用具体数字，周几用 *
- 周期性(recurring)：第6字段（年）用 *

示例：
- "下午三点四十分"（今天）→ 40 15 23 2 * 2026
- "明天9点" → 0 9 24 2 * 2026
- "每周一9点" → 0 9 * * 1 *

只输出一行 cron，不要解释或标点。"""

    for attempt in range(2):
        try:
            import litellm
            resp = litellm.completion(
                model="deepseek/deepseek-chat",
                messages=[{"role": "user", "content": prompt}],
            )
            raw = resp.choices[0].message.content.strip()
            # 去除可能的 markdown 或多余字符
            raw = re.sub(r"^```\w*\n?", "", raw).strip()
            raw = re.sub(r"\n.*", "", raw).strip()
            if _is_valid_cron_6(raw):
                return raw
        except Exception as e:
            logger.warning("LLM 时间解析失败 (attempt %d): %s", attempt + 1, e)
    return None


def parse_to_cron_hybrid(text: str, reminder_type: str) -> Optional[str]:
    """混合策略：规则优先，LLM 兜底。返回 6 字段 cron 或 None。"""
    if not text or not text.strip():
        return None

    rule_cron: Optional[str] = None
    need_llm = False

    if reminder_type == "once":
        dt = parse_datetime(text)
        if dt is None:
            need_llm = True
        else:
            rule_cron = datetime_to_cron(dt)
            if _text_has_minute(text) and dt.minute == 0:
                need_llm = True
    elif reminder_type == "recurring":
        rec = parse_recurring(text)
        if rec is None or not rec.get("cron"):
            need_llm = True
        else:
            rule_cron = rec["cron"]
            if _text_has_minute(text):
                parts = rule_cron.split()
                if len(parts) >= 1 and parts[0] == "0":
                    need_llm = True

    if not need_llm and rule_cron:
        return rule_cron

    llm_cron = _parse_time_to_cron_with_llm(text, reminder_type)
    if llm_cron:
        return llm_cron
    return rule_cron


def cron_to_datetime(cron_6: str) -> Optional[datetime]:
    """将 6 字段 cron 解析为 datetime，用于一次性任务调度。"""
    parts = cron_6.strip().split()
    if len(parts) != 6:
        return None
    try:
        minute, hour, day, month, _, year = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), parts[4], int(parts[5])
        return datetime(year, month, day, hour, minute, 0, tzinfo=DEFAULT_TZ)
    except (ValueError, IndexError):
        return None
