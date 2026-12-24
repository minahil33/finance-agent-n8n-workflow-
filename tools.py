import json

import config
from database import DatabaseError
from finance_core import (BudgetLimitError, ValidationError, budget_totals, filter_expenses, month_overview,
                          normalize_currency, pace_stats, safe_calculate, serialize_expense, summarize_expenses,
                          validate_month)

EXPENSE_PROPERTIES = {
    "date": {"type": "string", "description": "YYYY-MM-DD, resolved from today/yesterday/aaj/kal etc."},
    "description": {"type": "string", "description": "Short description, e.g. 'Groceries'"},
    "category": {"type": "string", "enum": config.CATEGORIES},
    "amount": {"type": "number", "description": "Positive number, no currency symbol"},
    "currency": {"type": "string", "description": "3-letter ISO code, e.g. PKR, USD"},
    "payment_method": {"type": "string", "description": "Cash, Card, Bank, etc. Omit if not given"},
}

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "add_expense",
        "description": "Save ONE normal (in-budget) expense. The system blocks it if it would exceed the budget "
                       "(returns blocked_by_budget=true). Call once per expense.",
        "parameters": {"type": "object", "properties": EXPENSE_PROPERTIES,
                       "required": ["date", "description", "category", "amount", "currency"]}}},
    {"type": "function", "function": {
        "name": "add_extra_expense",
        "description": "Save ONE Extra (over-budget) expense in the separate Extra Spending section. It is never "
                       "counted in budgets. Only call when the user explicitly says it is extra/over budget or "
                       "chooses this option after add_expense was blocked.",
        "parameters": {"type": "object", "properties": {
            **EXPENSE_PROPERTIES,
            "note": {"type": "string", "description": "Why it was extra, e.g. 'Emergency'. Optional"},
        }, "required": ["date", "description", "category", "amount", "currency"]}}},
    {"type": "function", "function": {
        "name": "get_expenses",
        "description": "Retrieve normal (in-budget) expenses with totals per currency and per category.",
        "parameters": {"type": "object", "properties": {
            "month": {"type": "string", "description": "YYYY-MM"},
            "category": {"type": "string", "enum": config.CATEGORIES},
            "currency": {"type": "string"},
            "start_date": {"type": "string", "description": "YYYY-MM-DD"},
            "end_date": {"type": "string", "description": "YYYY-MM-DD"},
            "include_records": {"type": "boolean", "description": "true to list individual expenses"},
        }}}},
    {"type": "function", "function": {
        "name": "get_extra_expenses",
        "description": "Retrieve Extra (over-budget) expenses with totals. These are separate from budgets.",
        "parameters": {"type": "object", "properties": {
            "month": {"type": "string", "description": "YYYY-MM"},
            "category": {"type": "string", "enum": config.CATEGORIES},
            "currency": {"type": "string"},
            "include_records": {"type": "boolean"},
        }}}},
    {"type": "function", "function": {
        "name": "get_month_overview",
        "description": "Complete month picture per currency: total spent, categories, total budget, % used, "
                       "money still allowed (budget_room), safe daily spend, and Extra spending shown separately.",
        "parameters": {"type": "object", "properties": {
            "month": {"type": "string", "description": "YYYY-MM"},
            "currency": {"type": "string"},
        }, "required": ["month"]}}},
    {"type": "function", "function": {
        "name": "set_budget",
        "description": "Create or update a monthly category budget. Two-step: first call with confirmed=false "
                       "to get a preview; ask the user; only after they say yes in a new message, call again "
                       "with identical values and confirmed=true. Refused if lower than what is already spent.",
        "parameters": {"type": "object", "properties": {
            "month": {"type": "string", "description": "YYYY-MM"},
            "category": {"type": "string", "enum": config.CATEGORIES},
            "monthly_limit": {"type": "number"},
            "currency": {"type": "string", "description": "3-letter ISO code"},
            "confirmed": {"type": "boolean"},
        }, "required": ["month", "category", "monthly_limit", "currency", "confirmed"]}}},
    {"type": "function", "function": {
        "name": "get_budgets",
        "description": "Category budgets for a month with spent, remaining, percent_used and status "
                       "(normal / warning / full).",
        "parameters": {"type": "object", "properties": {
            "month": {"type": "string", "description": "YYYY-MM"},
            "category": {"type": "string", "enum": config.CATEGORIES},
        }, "required": ["month"]}}},
    {"type": "function", "function": {
        "name": "calculate",
        "description": "Exact arithmetic for ANY math not already returned by another tool, e.g. '300/4'.",
        "parameters": {"type": "object", "properties": {
            "expression": {"type": "string", "description": "e.g. (15000-12500)/10"},
        }, "required": ["expression"]}}},
]


class ToolExecutor:
    def __init__(self, service):
        self.service = service
        self.turn = 0
        self.pending_budget = None
        self.write_receipts = []

    def new_turn(self):
        self.turn += 1
        self.write_receipts = []

    def snapshot(self):
        try:
            return self._get_month_overview({"month": self.service.today_fn().strftime("%Y-%m")})
        except Exception:
            return {"error": "snapshot unavailable"}

    def execute(self, name, raw_args):
        handlers = {"add_expense": self._add_expense, "add_extra_expense": self._add_extra_expense,
                    "get_expenses": self._get_expenses, "get_extra_expenses": self._get_extra_expenses,
                    "get_month_overview": self._get_month_overview, "set_budget": self._set_budget,
                    "get_budgets": self._get_budgets, "calculate": self._calculate}
        handler = handlers.get(name)
        if handler is None:
            return {"ok": False, "error": f"Unknown tool '{name}'."}
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) and raw_args.strip() else (raw_args or {})
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return {"ok": False, "error": "Tool arguments were not valid JSON."}
        try:
            return {"ok": True, **handler(args)}
        except BudgetLimitError as e:
            return {"ok": False, "blocked_by_budget": True, "error": str(e),
                    "allowed_in_budget": e.allowed, "requested": e.requested, "currency": e.currency,
                    "limiting_budget": e.limiting,
                    "instruction": "Nothing was saved. Explain the budget can't go below zero and how much is "
                                   "left. Offer: 1) save the full amount as an Extra expense, 2) split it "
                                   "(allowed_in_budget as normal + the rest as Extra) if allowed_in_budget > 0, "
                                   "3) increase the budget. Wait for the user's choice."}
        except ValidationError as e:
            return {"ok": False, "error": str(e), "instruction": "Ask the user to clarify. Nothing was saved."}
        except DatabaseError as e:
            return {"ok": False, "error": str(e),
                    "instruction": "Tell the user the database operation failed. Do NOT claim success."}
        except Exception as e:
            return {"ok": False, "error": f"Unexpected error: {e}", "instruction": "Do NOT claim success."}

    def _add_expense(self, args):
        result = self.service.add_expense(args)
        e = result["expense"]
        self.write_receipts.append(
            f"Expense #{result['id']} saved: {e['amount']:,.2f} {e['currency']} · {e['category']} · {e['date']}")
        return {"saved": True, "type": "normal", **result}

    def _add_extra_expense(self, args):
        result = self.service.add_extra_expense(args)
        e = result["expense"]
        self.write_receipts.append(
            f"Extra expense #{result['id']} saved: {e['amount']:,.2f} {e['currency']} · {e['category']} · {e['date']}")
        return {"saved": True, "type": "extra", **result}

    def _get_expenses(self, args):
        filters = {k: args[k] for k in ("month", "category", "currency", "start_date", "end_date") if args.get(k)}
        records, summary = self.service.expense_summary(**filters)
        result = {"filters": filters, "record_count": len(records), "summary_by_currency": summary}
        if not records:
            result["message"] = "No matching expense records found."
        if args.get("include_records"):
            result["records"] = [serialize_expense(r) for r in records[:50]]
            result["records_truncated"] = len(records) > 50
        return result

    def _get_extra_expenses(self, args):
        filters = {k: args[k] for k in ("month", "category", "currency") if args.get(k)}
        records, summary = self.service.extra_summary(**filters)
        result = {"filters": filters, "record_count": len(records), "extra_summary_by_currency": summary}
        if not records:
            result["message"] = "No extra (over-budget) expenses found."
        if args.get("include_records"):
            result["records"] = [serialize_expense(r) for r in records[:50]]
            result["records_truncated"] = len(records) > 50
        return result

    def _get_month_overview(self, args):
        month = validate_month(args.get("month"))
        expenses = self.service.db.get_expenses()
        extras = filter_expenses(self.service.db.get_extra_expenses(), month=month)
        budgets = self.service.db.get_budgets(month)
        if args.get("currency"):
            currencies = [normalize_currency(args["currency"])]
        else:
            currencies = sorted({e["currency"] for e in filter_expenses(expenses, month=month)}
                                | {e["currency"] for e in extras}
                                | {b["currency"] for b in budgets}) or [config.DEFAULT_CURRENCY]
        today = self.service.today_fn()
        result = {}
        for cur in currencies:
            overview = month_overview(expenses, budgets, month, cur)
            overview["pace"] = pace_stats(overview["total_spent"], overview["total_budget"], month, today)
            overview["budget_room"] = self.service.budget_room(month, cur)
            overview["extra_spending_outside_budget"] = summarize_expenses(
                [e for e in extras if e["currency"] == cur]).get(cur, {"total": 0.0, "count": 0})
            result[cur] = overview
        return {"month": month, "overview_by_currency": result}

    def _set_budget(self, args):
        p = self.service.budget_preview(args.get("month"), args.get("category"),
                                        args.get("monthly_limit"), args.get("currency"))
        key = (p["month"], p["category"], p["monthly_limit"], p["currency"])
        pending = self.pending_budget
        confirmed_ok = (bool(args.get("confirmed")) and pending is not None
                        and pending["key"] == key and pending["turn"] < self.turn)
        if not confirmed_ok:
            self.pending_budget = {"key": key, "turn": self.turn}
            return {
                "needs_confirmation": True,
                "action": "update" if p["existing"] else "create",
                "current": p["existing"],
                "proposed": {"month": key[0], "category": key[1], "monthly_limit": key[2], "currency": key[3]},
                "instruction": "Show the details and ask the user to confirm. Nothing was saved yet.",
            }
        self.pending_budget = None
        result = self.service.save_budget(*key)
        self.write_receipts.append(f"Budget {result['action']}: {key[1]} {key[0]} = {key[2]:,.2f} {key[3]}")
        return {"saved": True, **result}

    def _get_budgets(self, args):
        report = self.service.budget_report(args.get("month"), args.get("category"))
        if not report:
            return {"month": args.get("month"), "budgets": [],
                    "message": "No budget found. Do not invent one; offer to set it."}
        return {"month": args.get("month"), "budgets": report, "totals_by_currency": budget_totals(report)}

    def _calculate(self, args):
        return {"expression": args.get("expression"), "result": safe_calculate(args.get("expression"))}