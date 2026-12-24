import config
from finance_core import (BudgetLimitError, ValidationError, build_budget_report, filter_expenses,
                          normalize_category, normalize_currency, parse_amount, parse_iso_date,
                          summarize_expenses, validate_expense, validate_extra_expense, validate_month)


class FinanceService:
    def __init__(self, db, today_fn=None):
        self.db = db
        self.today_fn = today_fn or config.today

    def budget_room(self, month, currency, category=None, exclude_id=None):
        month = validate_month(month)
        currency = normalize_currency(currency)
        category = normalize_category(category) if category else None
        budgets = [b for b in self.db.get_budgets(month) if b["currency"] == currency]
        if not budgets:
            return {"has_budget": False, "allowed": None}
        spent = [e for e in filter_expenses(self.db.get_expenses(), month=month, currency=currency)
                 if e["id"] != exclude_id]
        limits = {b["category"]: b["monthly_limit"] for b in budgets}
        total_budget = round(sum(limits.values()), 2)
        total_spent = round(sum(e["amount"] for e in spent), 2)
        result = {"has_budget": True, "total_budget": total_budget, "total_spent": total_spent,
                  "total_room": round(max(total_budget - total_spent, 0), 2)}
        allowed, limiting = result["total_room"], "total monthly budget"
        if category and category in limits:
            cat_spent = sum(e["amount"] for e in spent if e["category"] == category)
            room = round(max(limits[category] - cat_spent, 0), 2)
            result["category_room"] = room
            if room < allowed:
                allowed, limiting = room, f"{category} budget"
        result["allowed"] = allowed
        result["limiting"] = limiting
        return result

    def _ensure_room(self, row, exclude_id=None):
        room = self.budget_room(row["date"][:7], row["currency"], row["category"], exclude_id)
        if room["has_budget"] and row["amount"] > room["allowed"] + 1e-9:
            raise BudgetLimitError(
                f"Cannot save {row['amount']:,.2f} {row['currency']}: your {room['limiting']} can't go below zero. "
                f"Only {room['allowed']:,.2f} {row['currency']} is available. Save it as an Extra expense, "
                "split it, or increase the budget.",
                allowed=room["allowed"], requested=row["amount"], currency=row["currency"],
                limiting=room["limiting"])

    def add_expense(self, data):
        row = validate_expense(data, self.today_fn())
        self._ensure_room(row)
        new_id = self.db.add_expense(row)
        report = self.budget_report(row["date"][:7], row["category"])
        status = [b for b in report if b["currency"] == row["currency"]]
        return {"id": new_id, "expense": row, "budget_status": status or None}

    def update_expense(self, expense_id, data):
        if not self.db.get_expense(expense_id):
            raise ValidationError(f"Expense #{expense_id} not found.")
        row = validate_expense(data, self.today_fn())
        self._ensure_room(row, exclude_id=expense_id)
        self.db.update_expense(expense_id, row)
        return {"id": expense_id, "expense": row}

    def delete_expense(self, expense_id):
        if not self.db.get_expense(expense_id):
            raise ValidationError(f"Expense #{expense_id} not found.")
        self.db.delete_expense(expense_id)

    def add_extra_expense(self, data):
        row = validate_extra_expense(data, self.today_fn())
        new_id = self.db.add_extra_expense(row)
        return {"id": new_id, "expense": row}

    def update_extra_expense(self, expense_id, data):
        if not self.db.get_extra_expense(expense_id):
            raise ValidationError(f"Extra expense #{expense_id} not found.")
        row = validate_extra_expense(data, self.today_fn())
        self.db.update_extra_expense(expense_id, row)
        return {"id": expense_id, "expense": row}

    def delete_extra_expense(self, expense_id):
        if not self.db.get_extra_expense(expense_id):
            raise ValidationError(f"Extra expense #{expense_id} not found.")
        self.db.delete_extra_expense(expense_id)

    def _filters(self, month, category, currency, start_date=None, end_date=None):
        return {
            "month": validate_month(month) if month else None,
            "category": normalize_category(category) if category else None,
            "currency": normalize_currency(currency) if currency else None,
            "start_date": parse_iso_date(start_date, "start_date") if start_date else None,
            "end_date": parse_iso_date(end_date, "end_date") if end_date else None,
        }

    def expenses(self, month=None, category=None, currency=None, start_date=None, end_date=None):
        return filter_expenses(self.db.get_expenses(),
                               **self._filters(month, category, currency, start_date, end_date))

    def expense_summary(self, **filters):
        records = self.expenses(**filters)
        return records, summarize_expenses(records)

    def extra_expenses(self, month=None, category=None, currency=None, start_date=None, end_date=None):
        return filter_expenses(self.db.get_extra_expenses(),
                               **self._filters(month, category, currency, start_date, end_date))

    def extra_summary(self, **filters):
        records = self.extra_expenses(**filters)
        return records, summarize_expenses(records)

    def _check_budget_floor(self, month, category, limit, currency):
        spent = filter_expenses(self.db.get_expenses(), month=month, currency=currency)
        cat_spent = round(sum(e["amount"] for e in spent if e["category"] == category), 2)
        if limit < cat_spent:
            raise ValidationError(
                f"The {category} budget can't be lower than what is already spent on {category} "
                f"this month ({cat_spent:,.2f} {currency}).")
        limits = {b["category"]: b["monthly_limit"] for b in self.db.get_budgets(month)
                  if b["currency"] == currency}
        limits[category] = limit
        total_spent = round(sum(e["amount"] for e in spent), 2)
        total_budget = round(sum(limits.values()), 2)
        if total_budget < total_spent:
            uncovered = sorted({e["category"] for e in spent} - set(limits))
            hint = f" Add budgets for: {', '.join(uncovered)}." if uncovered else ""
            raise ValidationError(
                f"Total budget would be {total_budget:,.2f} {currency}, but {total_spent:,.2f} {currency} is "
                f"already spent this month. The budget can't go below zero, so set a higher amount.{hint}")

    def budget_preview(self, month, category, monthly_limit, currency):
        proposal = {
            "month": validate_month(month),
            "category": normalize_category(category),
            "monthly_limit": parse_amount(monthly_limit),
            "currency": normalize_currency(currency),
        }
        self._check_budget_floor(proposal["month"], proposal["category"],
                                 proposal["monthly_limit"], proposal["currency"])
        proposal["existing"] = self.db.get_budget(proposal["month"], proposal["category"])
        return proposal

    def save_budget(self, month, category, monthly_limit, currency):
        p = self.budget_preview(month, category, monthly_limit, currency)
        saved = self.db.upsert_budget(p["month"], p["category"], p["monthly_limit"], p["currency"])
        return {"action": "updated" if p["existing"] else "created", "budget": saved}

    def delete_budget(self, month, category):
        month = validate_month(month)
        category = normalize_category(category)
        existing = self.db.get_budget(month, category)
        if not existing:
            raise ValidationError(f"No {category} budget found for {month}.")
        currency = existing["currency"]
        others = [b for b in self.db.get_budgets(month) if b["currency"] == currency and b["category"] != category]
        if others:
            total_budget = round(sum(b["monthly_limit"] for b in others), 2)
            total_spent = round(sum(e["amount"] for e in filter_expenses(
                self.db.get_expenses(), month=month, currency=currency)), 2)
            if total_budget < total_spent:
                raise ValidationError(
                    f"Can't delete: the remaining budgets ({total_budget:,.2f} {currency}) would be less than "
                    f"what is already spent this month ({total_spent:,.2f} {currency}). The budget can't go "
                    "below zero — increase another budget first.")
        self.db.delete_budget(month, category)

    def budget_report(self, month, category=None):
        month = validate_month(month)
        category = normalize_category(category) if category else None
        return build_budget_report(self.db.get_expenses(), self.db.get_budgets(month), month, category)