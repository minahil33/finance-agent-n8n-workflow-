import json
from typing import Any

from fastapi import Body, FastAPI

import config
from agent import SYSTEM_PROMPT
from database import FinanceDB
from service import FinanceService
from tools import TOOL_SCHEMAS, ToolExecutor

app = FastAPI(title="Finance Agent API")
db = FinanceDB()
service = FinanceService(db)
executor = ToolExecutor(service)

TOOL_NAMES = {t["function"]["name"] for t in TOOL_SCHEMAS}
BOOL_KEYS = {"confirmed", "include_records"}
EMPTY = {"", "null", "none", "undefined"}


def clean_args(args):
    cleaned = {}
    for key, value in (args or {}).items():
        if isinstance(value, str):
            value = value.strip()
            if value.lower() in EMPTY:
                continue
            if key in BOOL_KEYS:
                value = value.lower() in {"true", "1", "yes"}
        if value is None:
            continue
        cleaned[key] = value
    return cleaned


def build_system_prompt():
    t = config.today()
    rupee = config.DEFAULT_CURRENCY if config.DEFAULT_CURRENCY in {"PKR", "INR", "LKR", "NPR"} else "PKR"
    content = SYSTEM_PROMPT.format(
        today=t.isoformat(), weekday=t.strftime("%A"), month=t.strftime("%Y-%m"),
        tz=config.TIMEZONE, currency=config.DEFAULT_CURRENCY, rupee_currency=rupee)
    snapshot = json.dumps(executor.snapshot(), default=str)
    return content + f"\nLIVE SNAPSHOT (current month, calculated by code, trust these numbers):\n{snapshot}\n"


@app.get("/api/health")
def health():
    return {"ok": True, "tools": sorted(TOOL_NAMES)}


@app.post("/api/n8n/turn")
def start_turn():
    executor.new_turn()
    t = config.today()
    return {"turn": executor.turn, "today": t.isoformat(), "month": t.strftime("%Y-%m"),
            "system_prompt": build_system_prompt()}


@app.post("/api/tools/{name}")
def run_tool(name: str, args: dict[str, Any] = Body(default={})):
    if name not in TOOL_NAMES:
        return {"ok": False, "error": f"Unknown tool '{name}'. Available: {', '.join(sorted(TOOL_NAMES))}"}
    result = executor.execute(name, clean_args(args))
    if executor.write_receipts:
        result["receipts"] = list(executor.write_receipts)
    return json.loads(json.dumps(result, default=str))