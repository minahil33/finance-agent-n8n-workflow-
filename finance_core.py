import ast
import calendar
import math
import operator
import re
from collections import defaultdict
from datetime import datetime

import config

CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_CATEGORY_LOOKUP = {c.lower(): c for c in config.CATEGORIES}
_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
            ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


class ValidationError(ValueError):
    pass


class BudgetLimitError(ValidationError):
    def __init__(self, message, allowed, requested, currency, limiting):
        super().__init__(message)
        self.allowed = allowed
        self.requested = requested
        self.currency = currency
        self.limiting = limiting


def normalize_category(value):
    key = str(value or "").strip().lower()
    if key not in _CATEGORY_LOOKUP:
        raise ValidationError(
            f"Invalid category '{value}'. Allowed: {', '.join(config.CATEGORIES)}.")
    return _CATEGORY_LOOKUP[key]


def normalize_currency(value):
    code = str(value or "").strip().upper()
    if not CURRENCY_RE.match(code):
        raise ValidationError("Currency is missing or invalid. Use a 3-letter code such as PKR or USD.")
    return code


def parse_amount(value):
    if value is None or isinstance(value, bool) or str(value).strip() == "":
        raise ValidationError("Amount is missing.")
    try:
        amount = float(str(value).replace(",", "").strip())
    except ValueError:
        raise ValidationError(f"Invalid amount '{value}'.") from None
    if not math.isfinite(amount) or amount <= 0:
        raise ValidationError("Amount must be a positive number.")
    if amount > 1_000_000_000:
        raise ValidationError("Amount looks unrealistically large; please confirm it.")
    return round(amount, 2)


def parse_iso_date(value, field="Date"):
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be in YYYY-MM-DD format.") from None


def validate_month(value):
    month = str(value or "").strip()
    if not MONTH_RE.match(month):
        raise ValidationError("Month must be in YYYY-MM format, e.g. 2026-11.")
    return month


def previous_month(month):
    year, mon = map(int, month.split("-"))
    return f"{year - 1}-12" if mon == 1 else f"{year}-{mon - 1:02d}"


def validate_expense(data, today):
    description = str(data.get("description") or "").strip()
    if not description:
        raise ValidationError("Description is missing.")
    expense_date = parse_iso_date(data.get("date"), "Expense date")
    if expense_date > today:
        raise ValidationError("Expense date is in the future. Ask the user for the correct date.")
    payment = str(data.get("payment_method") or "").strip()
    if re.search(r"\d{6,}", re.sub(r"[\s-]", "", payment)):
        raise ValidationError(
            "Payment method looks like a card/account number. Never store those; use 'Card' or 'Bank'.")
    return {
        "date": expense_date.isoformat(),
        "description": description[:200],
        "category": normalize_category(data.get("category")),
        "amount": parse_amount(data.get("amount")),
        "currency": normalize_currency(data.get("currency")),
        "payment_method": payment[:50] or "Not specified",
    }


def validate_extra_expense(data, today):
    row = validate_expense(data, today)
    row["note"] = str(data.get("note") or "").strip()[:200]
    return row


def filter_expenses(records, month=None, category=None, currency=None, start_date=None, end_date=None):
    return [
        r for r in records
        if (not month or r["date"].strftime("%Y-%m") == month)
        and (not category or r["category"] == category)
        and (not currency or r["currency"] == currency)
        and (not start_date or r["date"] >= start_date)
        and (not end_date or r["date"] <= end_date)
    ]


def summarize_expenses(records):
    groups = defaultdict(lambda: {"total": 0.0, "count": 0, "by_category": defaultdict(float)})
    for r in records:
        g = groups[r["currency"]]
        g["total"] += r["amount"]
        g["count"] += 1
        g["by_category"][r["category"]] += r["amount"]
    result = {}
    for cur, g in groups.items():
        cats = {k: round(v, 2) for k, v in sorted(g["by_category"].items(), key=lambda kv: -kv[1])}
        result[cur] = {
            "total": round(g["total"], 2),
            "count": g["count"],
            "by_category": cats,
            "highest_category": next(iter(cats), None),
        }
    return result


def budget_status(spent, limit):
    pct = (spent / limit * 100) if limit > 0 else 0.0
    if pct >= config.EXCEEDED_THRESHOLD:
        status = "full"
    elif pct >= config.WARNING_THRESHOLD:
        status = "warning"
    else:
        status = "normal"
    return {
        "limit": round(limit, 2),
        "spent": round(spent, 2),
        "remaining": round(max(limit - spent, 0), 2),
        "percent_used": round(pct, 1),
        "status": status,
    }


def build_budget_report(expenses, budgets, month, category=None):
    spent = defaultdict(float)
    for e in filter_expenses(expenses, month=month):
        spent[(e["category"], e["currency"])] += e["amount"]
    report = []
    for b in budgets:
        if b["month"] != month or (category and b["category"] != category):
            continue
        item = {"month": month, "category": b["category"], "currency": b["currency"],
                **budget_status(spent.get((b["category"], b["currency"]), 0.0), b["monthly_limit"])}
        other = {cur: round(v, 2) for (cat, cur), v in spent.items()
                 if cat == b["category"] and cur != b["currency"]}
        if other:
            item["other_currency_spending_not_compared"] = other
        report.append(item)
    return report


def budget_totals(report):
    totals = defaultdict(lambda: {"limit": 0.0, "spent": 0.0})
    for b in report:
        totals[b["currency"]]["limit"] += b["limit"]
        totals[b["currency"]]["spent"] += b["spent"]
    return {c: budget_status(v["spent"], v["limit"]) for c, v in totals.items()}


def month_overview(expenses, budgets, month, currency):
    spent = defaultdict(float)
    count = 0
    for e in filter_expenses(expenses, month=month, currency=currency):
        spent[e["category"]] += e["amount"]
        count += 1
    by_category = {k: round(v, 2) for k, v in sorted(spent.items(), key=lambda kv: -kv[1])}
    limits = {b["category"]: b["monthly_limit"] for b in budgets
              if b["month"] == month and b["currency"] == currency}
    total_spent = round(sum(spent.values()), 2)
    total_budget = round(sum(limits.values()), 2)
    unbudgeted = {c: v for c, v in by_category.items() if c not in limits}
    return {
        "month": month,
        "currency": currency,
        "total_spent": total_spent,
        "count": count,
        "by_category": by_category,
        "highest_category": next(iter(by_category), None),
        "total_budget": total_budget,
        "overall": budget_status(total_spent, total_budget) if total_budget else None,
        "unbudgeted_spending": unbudgeted,
        "unbudgeted_total": round(sum(unbudgeted.values()), 2),
    }


def pace_stats(total_spent, total_budget, month, today):
    year, mon = map(int, month.split("-"))
    days_in_month = calendar.monthrange(year, mon)[1]
    current = today.strftime("%Y-%m")
    if month == current:
        elapsed, days_left = today.day, days_in_month - today.day + 1
    elif month < current:
        elapsed, days_left = days_in_month, 0
    else:
        elapsed, days_left = 0, days_in_month
    avg = total_spent / elapsed if elapsed else 0.0
    safe_daily = None
    if total_budget and days_left:
        safe_daily = round(max(total_budget - total_spent, 0) / days_left, 2)
    return {
        "days_in_month": days_in_month,
        "elapsed_days": elapsed,
        "days_left": days_left,
        "is_current": month == current,
        "avg_daily": round(avg, 2),
        "safe_daily": safe_daily,
    }


def spending_insights(overview, pace, report, previous_total=0.0, previous_label="last month"):
    cur = overview["currency"]
    total = overview["total_spent"]
    if not overview["count"]:
        return [("ℹ️", f"No {cur} expenses recorded for this month yet.", "info")]
    out = []
    top = overview["highest_category"]
    share = overview["by_category"][top] / total * 100
    out.append(("🏆", f"{top} is your highest spending category at {share:.0f}% of total spending.", "info"))
    for b in report:
        if b["status"] == "full":
            out.append(("🔒", f"{b['category']} budget is fully used. New {b['category']} spending can only go "
                              "to Extra Spending.", "full"))
        elif b["status"] == "warning":
            out.append(("⚠️", f"{b['category']} budget is {b['percent_used']}% used — "
                              f"{b['remaining']:,.0f} {cur} left.", "warning"))
    overall = overview["overall"]
    if overview["unbudgeted_total"] > 0 and overall:
        cats = ", ".join(overview["unbudgeted_spending"])
        out.append(("📌", f"{overview['unbudgeted_total']:,.0f} {cur} was spent in categories without their own "
                          f"budget ({cats}); it still counts toward your total budget.", "info"))
    if overall and overall["status"] == "full":
        out.append(("🔒", "Your total monthly budget is fully used. Any further spending goes to Extra Spending.",
                    "full"))
    elif overall and pace["is_current"] and pace["avg_daily"] > 0:
        days_cover = overall["remaining"] / pace["avg_daily"]
        if days_cover < pace["days_left"]:
            out.append(("⏳", f"At your current pace ({pace['avg_daily']:,.0f} {cur}/day), the remaining budget "
                              f"lasts about {days_cover:.0f} more days, but {pace['days_left']} days are left.",
                        "warning"))
    if pace["safe_daily"]:
        out.append(("💡", f"To stay within budget, keep daily spending under {pace['safe_daily']:,.0f} {cur} "
                          f"for the remaining {pace['days_left']} days.", "normal"))
    if previous_total:
        change = (total - previous_total) / previous_total * 100
        direction = "higher" if change > 0 else "lower"
        out.append(("📊", f"Spending is {abs(change):.0f}% {direction} than {previous_label} "
                          f"({previous_total:,.0f} {cur}).", "info"))
    return out


def safe_calculate(expression):
    expr = str(expression or "").replace(",", "").replace("×", "*").replace("÷", "/").strip()
    if not expr or len(expr) > 200:
        raise ValidationError("Provide a short arithmetic expression, e.g. 300/4.")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        raise ValidationError("Invalid expression. Use numbers and + - * / % ( ).") from None

    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 10:
                raise ValidationError("Exponent too large.")
            return _BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](evaluate(node.operand))
        raise ValidationError("Only numbers and + - * / % ( ) are allowed.")

    try:
        result = evaluate(tree)
    except ZeroDivisionError:
        raise ValidationError("Division by zero.") from None
    return round(result, 4)


def serialize_expense(r):
    data = {"id": r.get("id"), "date": r["date"].isoformat(), "description": r["description"],
            "category": r["category"], "amount": r["amount"], "currency": r["currency"],
            "payment_method": r["payment_method"]}
    if "note" in r:
        data["note"] = r["note"]
    return data