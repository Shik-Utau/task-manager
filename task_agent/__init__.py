from pathlib import Path

from dotenv import load_dotenv

# 加载 task_agent 目录下的 .env，override=True 确保项目配置优先于系统环境变量
load_dotenv(Path(__file__).parent / ".env", override=True)

from . import agent
from .scheduler import load_pending_reminders

# 启动时加载数据库中未过期的提醒
load_pending_reminders()
