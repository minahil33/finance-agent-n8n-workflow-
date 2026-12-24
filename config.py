import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
DB_PATH = os.getenv("DB_PATH", "finance.db")
DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "PKR").upper()
TIMEZONE = os.getenv("TIMEZONE", "Asia/Karachi")

CATEGORIES = ["Food", "Transport", "Shopping", "Bills", "Health",
              "Education", "Entertainment", "Housing", "Other"]
PAYMENT_METHODS = ["Cash", "Card", "Bank", "Mobile Wallet", "Other"]

WARNING_THRESHOLD = 80.0
EXCEEDED_THRESHOLD = 100.0
MAX_MEMORY_MESSAGES = 20
MAX_TOOL_ROUNDS = 6


def today():
    return datetime.now(ZoneInfo(TIMEZONE)).date()