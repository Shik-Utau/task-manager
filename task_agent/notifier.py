"""提醒输出 - 终端输出"""


def notify(title: str, message: str) -> bool:
    """发送提醒到终端。

    Args:
        title: 通知标题
        message: 通知内容

    Returns:
        True 表示已输出
    """
    print(f"\n[提醒] {title}: {message}\n")
    return True
