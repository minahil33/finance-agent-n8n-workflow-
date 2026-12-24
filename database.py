import sqlite3
import threading
from datetime import date

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    payment_method TEXT NOT NULL DEFAULT 'Not specified',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS extra_expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    payment_method TEXT NOT NULL DEFAULT 'Not specified',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month TEXT NOT NULL,
    category TEXT NOT NULL,
    monthly_limit REAL NOT NULL CHECK (monthly_limit > 0),
    currency TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (month, category)
);
DROP TRIGGER IF EXISTS no_expense_delete;
DROP TRIGGER IF EXISTS no_expense_update;
DROP TRIGGER IF EXISTS no_extra_delete;
DROP TRIGGER IF EXISTS no_extra_update;
"""

EXPENSE_COLS = ["date", "description", "category", "amount", "currency", "payment_method"]


class DatabaseError(Exception):
    pass


class FinanceDB:
    def __init__(self, path=None):
        self.path = path or config.DB_PATH
        self.lock = threading.Lock()
        try:
            self.conn = sqlite3.connect(self.path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.conn.executescript(SCHEMA)
        except sqlite3.Error as e:
            raise DatabaseError(f"Could not open database '{self.path}': {e}") from e

    def _write(self, action, sql, params):
        try:
            with self.lock, self.conn:
                cur = self.conn.execute(sql, params)
                return cur.lastrowid, cur.rowcount
        except sqlite3.Error as e:
            raise DatabaseError(f"Database error while {action}: {e}") from e

    def _read(self, action, sql, params=()):
        try:
            with self.lock:
                return [dict(r) for r in self.conn.execute(sql, params).fetchall()]
        except sqlite3.Error as e:
            raise DatabaseError(f"Database error while {action}: {e}") from e

    @staticmethod
    def _cols(row):
        return EXPENSE_COLS + (["note"] if "note" in row else [])

    def _verify(self, table, record_id, row, action):
        saved = self._read(action, f"SELECT date, amount, category, currency FROM {table} WHERE id = ?",
                           (record_id,))
        if (not saved or saved[0]["amount"] != row["amount"] or saved[0]["date"] != row["date"]
                or saved[0]["category"] != row["category"] or saved[0]["currency"] != row["currency"]):
            raise DatabaseError(f"Write could not be verified while {action}.")

    def _insert(self, table, row, action):
        cols = self._cols(row)
        new_id, _ = self._write(
            action, f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(row[c] for c in cols))
        self._verify(table, new_id, row, action)
        return new_id

    def _update(self, table, record_id, row, action):
        cols = self._cols(row)
        _, count = self._write(
            action, f"UPDATE {table} SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
            (*[row[c] for c in cols], record_id))
        if count == 0:
            raise DatabaseError(f"Record #{record_id} not found.")
        self._verify(table, record_id, row, action)
        return record_id

    def _delete(self, table, record_id, action):
        _, count = self._write(action, f"DELETE FROM {table} WHERE id = ?", (record_id,))
        if count == 0:
            raise DatabaseError(f"Record #{record_id} not found.")
        if self._read(action, f"SELECT id FROM {table} WHERE id = ?", (record_id,)):
            raise DatabaseError("Delete could not be verified.")

    def _select(self, table, action, extra_cols=""):
        rows = self._read(
            action,
            f"SELECT id, date, description, category, amount, currency, payment_method{extra_cols} "
            f"FROM {table} ORDER BY date DESC, id DESC")
        for r in rows:
            r["date"] = date.fromisoformat(r["date"])
        return rows

    def _select_one(self, table, record_id, action, extra_cols=""):
        rows = self._read(
            action,
            f"SELECT id, date, description, category, amount, currency, payment_method{extra_cols} "
            f"FROM {table} WHERE id = ?", (record_id,))
        if not rows:
            return None
        rows[0]["date"] = date.fromisoformat(rows[0]["date"])
        return rows[0]

    def add_expense(self, row):
        return self._insert("expenses", row, "saving expense")

    def update_expense(self, record_id, row):
        return self._update("expenses", record_id, row, "updating expense")

    def delete_expense(self, record_id):
        self._delete("expenses", record_id, "deleting expense")

    def get_expense(self, record_id):
        return self._select_one("expenses", record_id, "reading expense")

    def get_expenses(self):
        return self._select("expenses", "reading expenses")

    def add_extra_expense(self, row):
        return self._insert("extra_expenses", row, "saving extra expense")

    def update_extra_expense(self, record_id, row):
        return self._update("extra_expenses", record_id, row, "updating extra expense")

    def delete_extra_expense(self, record_id):
        self._delete("extra_expenses", record_id, "deleting extra expense")

    def get_extra_expense(self, record_id):
        return self._select_one("extra_expenses", record_id, "reading extra expense", ", note")

    def get_extra_expenses(self):
        return self._select("extra_expenses", "reading extra expenses", ", note")

    def get_budgets(self, month=None):
        sql = "SELECT month, category, monthly_limit, currency FROM budgets"
        if month:
            return self._read("reading budgets", sql + " WHERE month = ? ORDER BY category", (month,))
        return self._read("reading budgets", sql + " ORDER BY month DESC, category")

    def get_budget(self, month, category):
        rows = self._read(
            "reading budget",
            "SELECT month, category, monthly_limit, currency FROM budgets WHERE month = ? AND category = ?",
            (month, category))
        return rows[0] if rows else None

    def upsert_budget(self, month, category, monthly_limit, currency):
        self._write(
            "saving budget",
            "INSERT INTO budgets (month, category, monthly_limit, currency) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(month, category) DO UPDATE SET monthly_limit = excluded.monthly_limit, "
            "currency = excluded.currency, updated_at = CURRENT_TIMESTAMP",
            (month, category, monthly_limit, currency))
        saved = self.get_budget(month, category)
        if not saved or saved["monthly_limit"] != monthly_limit or saved["currency"] != currency:
            raise DatabaseError("Budget write could not be verified.")
        return saved

    def delete_budget(self, month, category):
        _, count = self._write("deleting budget", "DELETE FROM budgets WHERE month = ? AND category = ?",
                               (month, category))
        if count == 0:
            raise DatabaseError("Budget not found.")
        if self.get_budget(month, category):
            raise DatabaseError("Budget delete could not be verified.")