import html
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from agent import FinanceAgent
from database import DatabaseError, FinanceDB
from finance_core import (BudgetLimitError, ValidationError, filter_expenses, month_overview, pace_stats,
                          previous_month, serialize_expense, spending_insights)
from service import FinanceService
from tools import ToolExecutor

st.set_page_config(page_title="AI Finance Dashboard", page_icon="💰", layout="wide")

CAT_STYLE = {
    "Food": ("🍔", "#FF8A65"), "Transport": ("🚌", "#4FC3F7"), "Shopping": ("🛍️", "#BA68C8"),
    "Bills": ("💡", "#FFD54F"), "Health": ("💊", "#81C784"), "Education": ("📚", "#7986CB"),
    "Entertainment": ("🎬", "#F06292"), "Housing": ("🏠", "#A1887F"), "Other": ("📦", "#90A4AE"),
}
STATUS_COLOR = {"normal": "#22C55E", "warning": "#F59E0B", "full": "#EF4444"}
STATUS_LABEL = {"normal": "On track", "warning": "Almost full", "full": "Fully used"}
INSIGHT_COLOR = {"info": "#6D5DFC", "normal": "#22C55E", "warning": "#F59E0B", "full": "#EF4444"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
QUICK_PROMPTS = [
    ("📊 Monthly report", "Mujhe is mahine ki monthly financial report do"),
    ("🎯 Budget left", "Is mahine mera kitna budget bacha hai?"),
    ("🔥 Extra spending", "Is mahine ki extra spending dikhao"),
    ("🧮 Plan my cash", "Mere paas 3000 rupay hain aur 7 din guzarne hain, kaise manage karun?"),
]

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stMarkdown, button, input {font-family: 'Inter', sans-serif !important;}
.block-container {padding-top: 3.8rem; padding-bottom: 3rem; max-width: 1400px;}
.hero {background: linear-gradient(120deg, #6D5DFC 0%, #8B5CF6 45%, #EC4899 100%); border-radius: 22px; padding: 26px 30px; color: #fff; margin: 6px 0 18px; box-shadow: 0 12px 40px rgba(124,92,255,.28);}
.hero.extra {background: linear-gradient(120deg, #F97316 0%, #EF4444 55%, #DB2777 100%); box-shadow: 0 12px 40px rgba(239,68,68,.25);}
.hero h1 {font-size: 1.8rem; font-weight: 800; margin: 0; color: #fff; padding: 0; line-height: 1.25;}
.hero p {margin: 6px 0 0; opacity: .95; color: #fff;}
.hero .pill {display: inline-block; background: rgba(255,255,255,.2); color: #fff; padding: 5px 13px; border-radius: 999px; font-size: .8rem; margin: 14px 6px 0 0; font-weight: 600;}
.kpi-grid {display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: 14px; margin-bottom: 18px;}
@media (max-width: 900px) {.kpi-grid {grid-template-columns: repeat(2, minmax(0,1fr));}}
.kpi {background: #141A2E; border: 1px solid #222A44; border-radius: 18px; padding: 18px 18px 16px 22px; position: relative; overflow: hidden;}
.kpi::before {content: ""; position: absolute; inset: 0 auto 0 0; width: 5px; background: var(--accent);}
.kpi .label {color: #9AA3C0; font-size: .76rem; font-weight: 700; text-transform: uppercase; letter-spacing: .06em;}
.kpi .value {color: #F3F5FB; font-size: 1.5rem; font-weight: 800; margin-top: 8px;}
.kpi .sub {color: #9AA3C0; font-size: .82rem; margin-top: 4px;}
.kpi .icon {position: absolute; right: 16px; top: 14px; font-size: 1.5rem;}
.section {font-size: 1.05rem; font-weight: 700; color: #E6E9F2; margin: 8px 0 12px;}
.card {background: #141A2E; border: 1px solid #222A44; border-radius: 18px; padding: 16px 18px; margin-bottom: 12px; color: #C9CEE0;}
.cat-row {display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;}
.cat-name {font-weight: 700; color: #E6E9F2;}
.badge {font-size: .72rem; font-weight: 700; padding: 3px 10px; border-radius: 999px; color: #0B1020;}
.bar {height: 10px; background: #222A44; border-radius: 999px; overflow: hidden;}
.bar > div {height: 100%; border-radius: 999px;}
.cat-meta {display: flex; justify-content: space-between; color: #9AA3C0; font-size: .82rem; margin-top: 8px;}
.label-sm {color: #9AA3C0; font-size: .76rem; font-weight: 700; text-transform: uppercase; letter-spacing: .05em;}
.big-num {color: #F3F5FB; font-size: 1.7rem; font-weight: 800; margin: 4px 0 8px;}
.insight {background: #141A2E; border: 1px solid #222A44; border-left: 4px solid var(--accent); border-radius: 14px; padding: 12px 14px; margin-bottom: 10px; color: #DDE1EE; font-size: .9rem;}
.tx {display: flex; align-items: center; gap: 12px; padding: 10px 0; border-bottom: 1px solid #1E2540;}
.tx:last-child {border-bottom: none;}
.tx .ico {width: 40px; height: 40px; border-radius: 12px; display: flex; align-items: center; justify-content: center; font-size: 1.15rem; flex-shrink: 0;}
.tx .desc {flex: 1; color: #E6E9F2; font-weight: 600; font-size: .9rem; min-width: 0;}
.tx .desc span {display: block; color: #9AA3C0; font-weight: 400; font-size: .76rem;}
.tx .amt {color: #F3F5FB; font-weight: 700; white-space: nowrap;}
.empty {text-align: center; padding: 36px 20px;}
.empty .big-emoji {font-size: 2.4rem;}
.blocked {background: rgba(239,68,68,.10); border: 1px solid rgba(239,68,68,.45); border-radius: 16px; padding: 16px 18px; color: #FECACA; margin: 14px 0;}
.blocked .t {font-weight: 800; color: #FCA5A5; margin-bottom: 6px; font-size: 1rem;}
.danger {background: rgba(239,68,68,.08); border: 1px solid rgba(239,68,68,.35); border-radius: 16px; padding: 14px 16px; color: #FECACA; margin-bottom: 10px; font-size: .88rem;}
.hint {color: #9AA3C0; font-size: .85rem; margin: 6px 0 14px;}
.side-stat {background: #141A2E; border: 1px solid #222A44; border-radius: 14px; padding: 12px 14px; margin-bottom: 10px;}
.side-stat .l {color: #9AA3C0; font-size: .75rem; font-weight: 700; text-transform: uppercase; letter-spacing: .05em;}
.side-stat .v {color: #F3F5FB; font-size: 1.35rem; font-weight: 800;}
.stTabs [data-baseweb="tab-list"] {gap: 8px; overflow: visible; padding: 4px 0 10px; flex-wrap: wrap;}
.stTabs [data-baseweb="tab"] {height: auto; min-height: 42px; background: #141A2E; border-radius: 12px; padding: 8px 18px; border: 1px solid #222A44;}
.stTabs [data-baseweb="tab"] p {color: #C9CEE0; font-weight: 600; font-size: .92rem; margin: 0;}
.stTabs [aria-selected="true"] {background: linear-gradient(120deg, #6D5DFC, #8B5CF6) !important; border-color: transparent !important;}
.stTabs [aria-selected="true"] p {color: #FFFFFF !important;}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {display: none;}
div[data-testid="stForm"] {background: #141A2E; border: 1px solid #222A44; border-radius: 18px; padding: 20px;}
div[data-testid="stChatMessage"] {background: #141A2E; border: 1px solid #222A44; border-radius: 16px;}
</style>
"""


@st.cache_resource
def get_db():
    return FinanceDB()


def money(amount, currency):
    amount = float(amount)
    return f"{amount:,.0f} {currency}" if amount.is_integer() else f"{amount:,.2f} {currency}"


def month_name(month):
    return date.fromisoformat(f"{month}-01").strftime("%B %Y")


def html_block(content):
    st.markdown(content, unsafe_allow_html=True)


def style_fig(fig, height=340, cartesian=True):
    fig.update_layout(height=height, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Inter, sans-serif", color="#C9CEE0"),
                      margin=dict(l=10, r=10, t=60, b=20), title_font=dict(size=16, color="#E6E9F2"),
                      legend=dict(orientation="h", y=-0.18, x=0), hoverlabel=dict(bgcolor="#1B2238"))
    if cartesian:
        fig.update_xaxes(gridcolor="#1E2540", zeroline=False)
        fig.update_yaxes(gridcolor="#1E2540", zeroline=False, rangemode="tozero")
    return fig


def flash(kind, text):
    st.session_state.flash = (kind, text)
    st.rerun()


def table_key(kind):
    return f"{kind}_table_{st.session_state.get(f'{kind}_table_version', 0)}"


def reset_table(kind):
    st.session_state[f"{kind}_table_version"] = st.session_state.get(f"{kind}_table_version", 0) + 1


def init_session(service):
    if "executor" in st.session_state:
        return
    st.session_state.executor = ToolExecutor(service)
    st.session_state.messages = []
    st.session_state.agent = None
    st.session_state.agent_error = None
    try:
        st.session_state.agent = FinanceAgent(st.session_state.executor)
    except RuntimeError as e:
        st.session_state.agent_error = str(e)


def kpi(label, value, sub, icon, accent):
    return (f'<div class="kpi" style="--accent:{accent}"><div class="icon">{icon}</div>'
            f'<div class="label">{label}</div><div class="value">{value}</div><div class="sub">{sub}</div></div>')


def empty_card(emoji, title, text):
    return (f'<div class="card empty"><div class="big-emoji">{emoji}</div>'
            f'<div style="color:#E6E9F2;font-weight:700;margin:8px 0 4px">{title}</div><div>{text}</div></div>')


def expenses_df(records):
    df = pd.DataFrame([serialize_expense(r) for r in records]).rename(columns={
        "id": "ID", "date": "Date", "description": "Description", "category": "Category",
        "amount": "Amount", "currency": "Currency", "payment_method": "Payment Method", "note": "Note"})
    df["Category"] = df["Category"].map(lambda c: f"{CAT_STYLE[c][0]} {c}")
    return df


def sidebar(db):
    today = config.today()
    expenses = db.get_expenses()
    extras = db.get_extra_expenses()
    budgets = db.get_budgets()
    months = sorted({e["date"].strftime("%Y-%m") for e in expenses + extras}
                    | {b["month"] for b in budgets} | {today.strftime("%Y-%m")}, reverse=True)
    currencies = sorted({e["currency"] for e in expenses + extras}
                        | {b["currency"] for b in budgets} | {config.DEFAULT_CURRENCY})
    with st.sidebar:
        html_block('<div style="font-size:1.45rem;font-weight:800;color:#F3F5FB">💰 Finance Agent</div>'
                   '<div style="color:#9AA3C0;font-size:.85rem;margin:2px 0 18px">AI expense & budget tracker</div>')
        month = st.selectbox("📅 Month", months, format_func=month_name, key="sb_month")
        currency = st.selectbox("💱 Currency", currencies,
                                index=currencies.index(config.DEFAULT_CURRENCY), key="sb_currency")
        st.caption("Different currencies are never mixed in totals.")
        st.divider()
        html_block(f'<div class="side-stat"><div class="l">Expense records</div><div class="v">{len(expenses)}</div></div>'
                   f'<div class="side-stat"><div class="l">Extra records</div><div class="v">{len(extras)}</div></div>'
                   f'<div class="side-stat"><div class="l">Budgets saved</div><div class="v">{len(budgets)}</div></div>')
    return month, currency, currencies, expenses, budgets


def render_hero(month, currency, ov, pace):
    pills = [f"💱 {currency}", f"🧾 {ov['count']} transactions"]
    if pace["is_current"]:
        pills.append(f"⏳ {pace['days_left']} days left")
    html_block(f'<div class="hero"><h1>Finance Overview — {month_name(month)}</h1>'
               '<p>Track spending, stay within budget, and chat with your AI assistant.</p>'
               + "".join(f'<span class="pill">{p}</span>' for p in pills) + "</div>")


def render_kpis(ov, pace, currency):
    total = ov["total_spent"]
    cards = [kpi("Total Spent", money(total, currency),
                 f"Avg {money(pace['avg_daily'], currency)} / day", "💸", "#EC4899")]
    overall = ov["overall"]
    if overall:
        sc = STATUS_COLOR[overall["status"]]
        cards.append(kpi("Monthly Budget", money(ov["total_budget"], currency),
                         f"{min(overall['percent_used'], 100):.1f}% used · {STATUS_LABEL[overall['status']]}",
                         "🎯", sc))
        if overall["status"] == "full":
            sub = "Fully used · new spending goes to Extra"
        elif pace["safe_daily"]:
            sub = f"Safe to spend {money(pace['safe_daily'], currency)} / day"
        else:
            sub = "Left this month"
        cards.append(kpi("Remaining", money(overall["remaining"], currency), sub, "💰", sc))
    else:
        cards.append(kpi("Monthly Budget", "Not set", "Add budgets in the Budgets tab", "🎯", "#64748B"))
        cards.append(kpi("Remaining", "—", "Set a budget to track this", "💰", "#64748B"))
    top = ov["highest_category"]
    if top:
        share = ov["by_category"][top] / total * 100
        cards.append(kpi("Top Category", f"{CAT_STYLE[top][0]} {top}",
                         f"{money(ov['by_category'][top], currency)} · {share:.0f}% of spending", "🏆",
                         CAT_STYLE[top][1]))
    else:
        cards.append(kpi("Top Category", "—", "No expenses yet", "🏆", "#64748B"))
    html_block('<div class="kpi-grid">' + "".join(cards) + "</div>")


def trend_chart(records, month, ov, pace, currency):
    days = pd.date_range(f"{month}-01", periods=pace["days_in_month"], freq="D")
    df = pd.DataFrame(records)
    daily = (df.assign(date=pd.to_datetime(df["date"])).groupby("date")["amount"].sum()
             .reindex(days, fill_value=0))
    elapsed = max(pace["elapsed_days"], 1)
    shown = days[:elapsed]
    cumulative = daily.cumsum().values[:elapsed]
    fig = go.Figure()
    fig.add_bar(x=shown, y=daily.values[:elapsed], name="Daily", marker_color="#6D5DFC", opacity=0.65,
                hovertemplate="%{x|%d %b}: %{y:,.0f} " + currency + "<extra></extra>")
    fig.add_scatter(x=shown, y=cumulative, name="Cumulative", mode="lines+markers",
                    line=dict(color="#EC4899", width=3), fill="tozeroy", fillcolor="rgba(236,72,153,0.12)",
                    hovertemplate="Total by %{x|%d %b}: %{y:,.0f} " + currency + "<extra></extra>")
    if ov["total_budget"]:
        fig.add_hline(y=ov["total_budget"], line_dash="dash", line_color="#22C55E",
                      annotation_text=f"Budget {money(ov['total_budget'], currency)}",
                      annotation_font_color="#22C55E")
    fig.update_xaxes(range=[days[0], days[-1]])
    fig.update_layout(title="Spending trend", hovermode="x unified")
    return style_fig(fig, 380)


def gauge_chart(overall):
    pct = min(overall["percent_used"], 100)
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=pct,
        number={"suffix": "%", "font": {"size": 38, "color": "#F3F5FB"}, "valueformat": ".1f"},
        domain={"x": [0, 1], "y": [0, 0.85]},
        title={"text": "Budget used", "font": {"size": 16, "color": "#E6E9F2"}},
        gauge={"axis": {"range": [0, 100], "tickcolor": "#9AA3C0", "tickfont": {"color": "#9AA3C0"}},
               "bar": {"color": STATUS_COLOR[overall["status"]], "thickness": 0.75},
               "bgcolor": "#1B2238", "borderwidth": 0,
               "steps": [{"range": [0, 80], "color": "rgba(34,197,94,0.12)"},
                         {"range": [80, 100], "color": "rgba(245,158,11,0.16)"}]}))
    fig.update_layout(height=380, paper_bgcolor="rgba(0,0,0,0)", margin=dict(l=30, r=30, t=50, b=30),
                      font=dict(family="Inter, sans-serif", color="#C9CEE0"))
    return fig


def donut_chart(by_category, total, currency, title):
    labels = list(by_category)
    fig = go.Figure(go.Pie(
        labels=labels, values=list(by_category.values()), hole=0.64, sort=False,
        marker=dict(colors=[CAT_STYLE[c][1] for c in labels], line=dict(color="#0B1020", width=3)),
        textinfo="percent", hovertemplate="%{label}: %{value:,.0f} " + currency + "<extra></extra>"))
    fig.add_annotation(text=f"<b>{total:,.0f}</b><br>{currency}", showarrow=False,
                       font=dict(size=22, color="#F3F5FB"))
    fig.update_layout(title=title)
    return style_fig(fig, 380, cartesian=False)


def budget_chart(report, currency):
    labels = [f"{CAT_STYLE[b['category']][0]} {b['category']}" for b in report]
    fig = go.Figure()
    fig.add_bar(y=labels, x=[b["limit"] for b in report], orientation="h", name="Budget",
                marker_color="#2A3354", width=0.7, hovertemplate="Budget: %{x:,.0f}<extra></extra>")
    fig.add_bar(y=labels, x=[min(b["spent"], b["limit"]) for b in report], orientation="h", name="Spent",
                width=0.4, marker_color=[STATUS_COLOR[b["status"]] for b in report],
                text=[f"{min(b['percent_used'], 100):.0f}%" for b in report], textposition="auto",
                hovertemplate="Spent: %{x:,.0f}<extra></extra>")
    fig.update_layout(barmode="overlay", title=f"Budget vs spent ({currency})")
    return style_fig(fig, 380)


def category_chart(by_category, currency, title):
    items = list(by_category.items())[::-1]
    fig = go.Figure(go.Bar(
        y=[f"{CAT_STYLE[c][0]} {c}" for c, _ in items], x=[v for _, v in items], orientation="h",
        marker=dict(color=[CAT_STYLE[c][1] for c, _ in items]), text=[money(v, currency) for _, v in items],
        textposition="auto", hovertemplate="%{y}: %{x:,.0f}<extra></extra>"))
    fig.update_layout(title=title)
    return style_fig(fig, 380)


def weekday_chart(records, currency):
    df = pd.DataFrame(records)
    totals = (df.assign(day=pd.to_datetime(df["date"]).dt.day_name()).groupby("day")["amount"].sum()
              .reindex(WEEKDAYS, fill_value=0))
    fig = go.Figure(go.Bar(
        x=[d[:3] for d in WEEKDAYS], y=totals.values,
        marker=dict(color=totals.values, colorscale=[[0, "#2A3354"], [1, "#8B5CF6"]]),
        hovertemplate="%{x}: %{y:,.0f} " + currency + "<extra></extra>"))
    fig.update_layout(title="Spending by weekday")
    return style_fig(fig, 330)


def daily_bar_chart(records, currency, title, color):
    df = pd.DataFrame(records)
    daily = df.assign(date=pd.to_datetime(df["date"])).groupby("date")["amount"].sum()
    fig = go.Figure(go.Bar(x=daily.index, y=daily.values, marker_color=color,
                           hovertemplate="%{x|%d %b}: %{y:,.0f} " + currency + "<extra></extra>"))
    fig.update_layout(title=title)
    return style_fig(fig, 330)


def tx_list(records, currency):
    rows = []
    for r in records[:6]:
        emoji, color = CAT_STYLE[r["category"]]
        rows.append(f'<div class="tx"><div class="ico" style="background:{color}26">{emoji}</div>'
                    f'<div class="desc">{html.escape(r["description"])}'
                    f'<span>{r["category"]} · {r["date"].strftime("%d %b")} · {html.escape(r["payment_method"])}</span></div>'
                    f'<div class="amt">{money(r["amount"], currency)}</div></div>')
    return '<div class="card">' + "".join(rows) + "</div>"


def budget_card(b):
    emoji, _ = CAT_STYLE[b["category"]]
    sc = STATUS_COLOR[b["status"]]
    cur = b["currency"]
    pct = min(b["percent_used"], 100)
    right = "Fully used" if b["status"] == "full" else f"{money(b['remaining'], cur)} left"
    return (f'<div class="card"><div class="cat-row"><span class="cat-name">{emoji} {b["category"]}</span>'
            f'<span class="badge" style="background:{sc}">{STATUS_LABEL[b["status"]]} · {pct:.0f}%</span></div>'
            f'<div class="bar"><div style="width:{pct}%;background:{sc}"></div></div>'
            f'<div class="cat-meta"><span>{money(min(b["spent"], b["limit"]), cur)} of {money(b["limit"], cur)}</span>'
            f'<span>{right}</span></div></div>')


def unbudgeted_card(category, currency, amount):
    emoji, _ = CAT_STYLE[category]
    return (f'<div class="card"><div class="cat-row"><span class="cat-name">{emoji} {category}</span>'
            f'<span class="badge" style="background:#64748B;color:#fff">No own budget</span></div>'
            f'<div class="cat-meta"><span>Spent {money(amount, currency)}</span>'
            f'<span>Counts toward total budget</span></div></div>')


def room_card(service):
    today = config.today()
    month = today.strftime("%Y-%m")
    cur = config.DEFAULT_CURRENCY
    room = service.budget_room(month, cur)
    if not room["has_budget"]:
        return ('<div class="card"><div class="label-sm">This month</div>'
                f'<div style="color:#E6E9F2;font-weight:700;margin:6px 0">No {cur} budget set</div>'
                '<div>Expenses are not limited until you set a budget in the Budgets tab.</div></div>')
    rows = "".join(
        f'<div class="cat-meta"><span>{CAT_STYLE[b["category"]][0]} {b["category"]}</span>'
        f'<span>{money(min(b["remaining"], room["total_room"]), cur)} left</span></div>'
        for b in service.budget_report(month) if b["currency"] == cur)
    return ('<div class="card"><div class="label-sm">You can still spend this month</div>'
            f'<div class="big-num">{money(room["total_room"], cur)}</div>{rows}'
            '<div class="cat-meta" style="margin-top:12px"><span>Anything above this goes to 🔥 Extra Spending</span></div></div>')


def render_dashboard(service, expenses, budgets, month, currency):
    today = config.today()
    ov = month_overview(expenses, budgets, month, currency)
    pace = pace_stats(ov["total_spent"], ov["total_budget"], month, today)
    report = [b for b in service.budget_report(month) if b["currency"] == currency]
    records = filter_expenses(expenses, month=month, currency=currency)
    prev_records = filter_expenses(expenses, month=previous_month(month), currency=currency)
    if pace["is_current"]:
        prev_records = [e for e in prev_records if e["date"].day <= today.day]
        prev_label = "the same period last month"
    else:
        prev_label = "last month"
    prev_total = round(sum(e["amount"] for e in prev_records), 2)

    render_hero(month, currency, ov, pace)
    render_kpis(ov, pace, currency)

    if not records and not report:
        html_block(empty_card("🌱", f"No {currency} data for {month_name(month)} yet",
                              "Set a budget, add an expense, or just tell the AI assistant what you spent."))
        return

    c1, c2 = st.columns([2, 1])
    with c1:
        if records:
            st.plotly_chart(trend_chart(records, month, ov, pace, currency), key="chart_trend")
        else:
            html_block(empty_card("📈", "No expenses yet", "Your spending trend will appear here."))
    with c2:
        if ov["overall"]:
            st.plotly_chart(gauge_chart(ov["overall"]), key="chart_gauge")
        else:
            html_block(empty_card("🎯", "No budget set", "Set category budgets to see your overall usage."))

    c3, c4 = st.columns(2)
    with c3:
        if records:
            st.plotly_chart(donut_chart(ov["by_category"], ov["total_spent"], currency, "Where your money went"),
                            key="chart_donut")
    with c4:
        if report:
            st.plotly_chart(budget_chart(report, currency), key="chart_budget")
        elif records:
            st.plotly_chart(category_chart(ov["by_category"], currency, "Spending by category"),
                            key="chart_category")

    c5, c6, c7 = st.columns([1.2, 1.2, 1])
    with c5:
        html_block('<div class="section">✨ Insights</div>')
        for icon, text, kind in spending_insights(ov, pace, report, prev_total, prev_label):
            html_block(f'<div class="insight" style="--accent:{INSIGHT_COLOR[kind]}">{icon} {text}</div>')
    with c6:
        html_block('<div class="section">🧾 Recent transactions</div>')
        if records:
            html_block(tx_list(records, currency))
            html_block('<div class="hint">✏️ To edit or delete, open the 📋 Expenses tab and select a row.</div>')
        else:
            html_block(empty_card("🧾", "Nothing yet", "Recent expenses will show here."))
    with c7:
        if records:
            st.plotly_chart(weekday_chart(records, currency), key="chart_weekday")


def render_blocked(service, blocked):
    data, allowed, cur = blocked["data"], blocked["allowed"], blocked["currency"]
    amount = round(float(data["amount"]), 2)
    rest = round(amount - allowed, 2)
    html_block(f'<div class="blocked"><div class="t">🚫 This expense can\'t be added — the budget can\'t go below zero</div>'
               f'<div>{html.escape(blocked["message"])}</div></div>')
    c1, c2, c3 = st.columns([1.3, 1.6, 0.8])
    if c1.button(f"🔥 Save all {money(amount, cur)} as Extra", type="primary", key="blk_extra"):
        try:
            r = service.add_extra_expense({**data, "note": "Over budget"})
        except (ValidationError, DatabaseError) as e:
            st.error(str(e))
        else:
            st.session_state.pop("blocked_expense", None)
            flash("success", f"🔥 Saved as Extra expense #{r['id']}: {money(amount, cur)} · {data['category']}")
    if allowed > 0 and c2.button(f"✂️ Split: {money(allowed, cur)} in budget + {money(rest, cur)} extra",
                                 key="blk_split"):
        try:
            r1 = service.add_expense({**data, "amount": allowed})
            r2 = service.add_extra_expense({**data, "amount": rest, "note": "Split from over-budget expense"})
        except (ValidationError, DatabaseError) as e:
            st.error(f"{e} — check the Expenses and Extra Spending tabs before retrying.")
        else:
            st.session_state.pop("blocked_expense", None)
            flash("success", f"✂️ Split saved: Expense #{r1['id']} ({money(allowed, cur)}) + "
                             f"Extra #{r2['id']} ({money(rest, cur)})")
    if c3.button("Cancel", key="blk_cancel"):
        st.session_state.pop("blocked_expense", None)
        st.rerun()


def render_add_expense(service):
    today = config.today()
    left, right = st.columns([2, 1])
    with left:
        html_block('<div class="section">➕ Add an expense</div>')
        with st.form("add_expense_form", clear_on_submit=True):
            c1, c2 = st.columns([2, 1])
            amount = c1.number_input("Amount", min_value=0.0, step=100.0, format="%.2f", key="ae_amount")
            currency = c2.text_input("Currency", value=config.DEFAULT_CURRENCY, max_chars=3, key="ae_currency")
            description = st.text_input("Description", placeholder="e.g. Groceries", key="ae_desc")
            c3, c4, c5 = st.columns(3)
            category = c3.selectbox("Category", config.CATEGORIES,
                                    format_func=lambda c: f"{CAT_STYLE[c][0]} {c}", key="ae_category")
            expense_date = c4.date_input("Date", value=today, max_value=today, key="ae_date")
            payment = c5.selectbox("Payment Method", config.PAYMENT_METHODS, key="ae_payment")
            submitted = st.form_submit_button("💾 Save Expense", type="primary")
    with right:
        html_block('<div class="section">💰 Budget room</div>')
        html_block(room_card(service))
        html_block('<div class="card" style="font-size:.88rem;line-height:1.7">💬 Or tell the AI assistant:<br>'
                   '<b style="color:#E6E9F2">“Aaj 300 rupay transport par kharch kiye”</b></div>')
    if submitted:
        data = {"amount": amount or None, "currency": currency, "description": description,
                "category": category, "date": expense_date.isoformat(), "payment_method": payment}
        try:
            result = service.add_expense(data)
        except BudgetLimitError as e:
            st.session_state.blocked_expense = {"data": data, "allowed": e.allowed, "currency": e.currency,
                                                "message": str(e)}
        except (ValidationError, DatabaseError) as e:
            st.session_state.pop("blocked_expense", None)
            st.error(str(e))
        else:
            st.session_state.pop("blocked_expense", None)
            e = result["expense"]
            msg = f"✅ Expense #{result['id']} saved: {money(e['amount'], e['currency'])} · {e['category']} · {e['date']}"
            for b in result["budget_status"] or []:
                if b["status"] != "normal":
                    msg += f"  \n{'🔒' if b['status'] == 'full' else '🟠'} {b['category']} budget is {STATUS_LABEL[b['status']].lower()} ({min(b['percent_used'], 100):.0f}%)."
            flash("success", msg)
    blocked = st.session_state.get("blocked_expense")
    if blocked:
        render_blocked(service, blocked)


def render_record_editor(service, record, kind):
    rid = record["id"]
    is_extra = kind == "extra"
    label = "Extra expense" if is_extra else "Expense"
    p = f"ed_{kind}_{rid}"
    html_block(f'<div class="section">✏️ Manage {label} #{rid}</div>')
    edit_col, del_col = st.columns([3, 1])
    with edit_col:
        with st.form(f"{p}_form"):
            c1, c2 = st.columns([2, 1])
            amount = c1.number_input("Amount", min_value=0.0, value=float(record["amount"]), step=100.0,
                                     format="%.2f", key=f"{p}_amount")
            currency = c2.text_input("Currency", value=record["currency"], max_chars=3, key=f"{p}_currency")
            description = st.text_input("Description", value=record["description"], key=f"{p}_desc")
            c3, c4, c5 = st.columns(3)
            category = c3.selectbox("Category", config.CATEGORIES,
                                    index=config.CATEGORIES.index(record["category"]),
                                    format_func=lambda c: f"{CAT_STYLE[c][0]} {c}", key=f"{p}_category")
            expense_date = c4.date_input("Date", value=record["date"], max_value=max(config.today(), record["date"]),
                                         key=f"{p}_date")
            methods = list(config.PAYMENT_METHODS)
            if record["payment_method"] not in methods:
                methods.append(record["payment_method"])
            payment = c5.selectbox("Payment Method", methods, index=methods.index(record["payment_method"]),
                                   key=f"{p}_payment")
            note = st.text_input("Why was this extra?", value=record.get("note", ""), key=f"{p}_note") if is_extra else None
            save = st.form_submit_button("💾 Save changes", type="primary")
    with del_col:
        html_block(f'<div class="danger">🗑️ Delete {label.lower()} #{rid}<br>'
                   f'<b>{money(record["amount"], record["currency"])}</b> · {html.escape(record["description"])}<br>'
                   'This cannot be undone.</div>')
        confirm_key = f"{p}_confirm"
        if not st.session_state.get(confirm_key):
            if st.button("🗑️ Delete", key=f"{p}_delete"):
                st.session_state[confirm_key] = True
                st.rerun()
        else:
            st.warning("Delete permanently?")
            if st.button("Yes, delete", type="primary", key=f"{p}_yes"):
                try:
                    (service.delete_extra_expense if is_extra else service.delete_expense)(rid)
                except (ValidationError, DatabaseError) as e:
                    st.error(str(e))
                else:
                    st.session_state.pop(confirm_key, None)
                    reset_table(kind)
                    flash("success", f"🗑️ {label} #{rid} deleted.")
            if st.button("Cancel", key=f"{p}_no"):
                st.session_state.pop(confirm_key, None)
                st.rerun()
    if save:
        data = {"amount": amount or None, "currency": currency, "description": description,
                "category": category, "date": expense_date.isoformat(), "payment_method": payment}
        if is_extra:
            data["note"] = note
        try:
            (service.update_extra_expense if is_extra else service.update_expense)(rid, data)
        except BudgetLimitError as e:
            st.error(f"{e} Lower the amount, or record the difference in 🔥 Extra Spending.")
        except (ValidationError, DatabaseError) as e:
            st.error(str(e))
        else:
            reset_table(kind)
            flash("success", f"✅ {label} #{rid} updated.")


def render_manage_table(service, records, kind, file_name):
    df = expenses_df(records)
    event = st.dataframe(df, hide_index=True, on_select="rerun", selection_mode="single-row",
                         column_config={"Amount": st.column_config.NumberColumn(format="%.2f")},
                         key=table_key(kind))
    st.download_button("⬇️ Download CSV", df.to_csv(index=False).encode("utf-8"),
                       file_name=file_name, mime="text/csv", key=f"{kind}_download")
    rows = event.selection.rows if event and event.selection else []
    if not rows or rows[0] >= len(records):
        html_block('<div class="hint">👆 Click a row in the table to edit or delete it.</div>')
        return
    render_record_editor(service, records[rows[0]], kind)


def render_budgets(service, month):
    report = service.budget_report(month)
    html_block(f'<div class="section">🎯 Budgets — {month_name(month)}</div>')
    if not report:
        html_block(empty_card("🎯", "No budgets for this month", "Create one with the form below."))
    else:
        cols = st.columns(2)
        for i, b in enumerate(report):
            with cols[i % 2]:
                html_block(budget_card(b))

    budgeted = {(b["category"], b["currency"]) for b in report}
    summary = service.expense_summary(month=month)[1]
    missing = [(c, cur, v) for cur, s in summary.items() for c, v in s["by_category"].items()
               if (c, cur) not in budgeted]
    if missing:
        html_block('<div class="section">📌 Categories without their own budget</div>')
        cols = st.columns(2)
        for i, (c, cur, v) in enumerate(missing):
            with cols[i % 2]:
                html_block(unbudgeted_card(c, cur, v))

    html_block('<div class="section" style="margin-top:14px">✏️ Set or update a budget</div>')
    with st.form("budget_form"):
        c1, c2, c3, c4 = st.columns(4)
        b_month = c1.text_input("Month (YYYY-MM)", value=month, key="bf_month")
        b_cat = c2.selectbox("Category", config.CATEGORIES,
                             format_func=lambda c: f"{CAT_STYLE[c][0]} {c}", key="bf_category")
        b_limit = c3.number_input("Monthly Limit", min_value=0.0, step=500.0, format="%.2f", key="bf_limit")
        b_cur = c4.text_input("Currency", value=config.DEFAULT_CURRENCY, max_chars=3, key="bf_currency")
        review = st.form_submit_button("🔍 Review", type="primary")
    if review:
        try:
            st.session_state.budget_preview = service.budget_preview(b_month, b_cat, b_limit or None, b_cur)
        except (ValidationError, DatabaseError) as e:
            st.session_state.pop("budget_preview", None)
            st.error(str(e))

    p = st.session_state.get("budget_preview")
    if p:
        new = money(p["monthly_limit"], p["currency"])
        if p["existing"]:
            old = money(p["existing"]["monthly_limit"], p["existing"]["currency"])
            st.warning(f"A {p['category']} budget for {p['month']} already exists ({old}). Replace it with {new}?")
        else:
            st.info(f"Create a {p['category']} budget of {new} for {p['month']}?")
        c1, c2, _ = st.columns([1, 1, 4])
        if c1.button("✅ Confirm", type="primary", key="bf_confirm"):
            try:
                result = service.save_budget(p["month"], p["category"], p["monthly_limit"], p["currency"])
            except (ValidationError, DatabaseError) as e:
                st.error(str(e))
            else:
                st.session_state.pop("budget_preview", None)
                flash("success", f"✅ Budget {result['action']}: {p['category']} {p['month']} = {new}")
        if c2.button("Cancel", key="bf_cancel"):
            st.session_state.pop("budget_preview", None)
            st.rerun()

    if report:
        html_block('<div class="section" style="margin-top:14px">🗑️ Delete a budget</div>')
        c1, c2 = st.columns([3, 1])
        choice = c1.selectbox("Budget", range(len(report)), key="bd_choice", label_visibility="collapsed",
                              format_func=lambda i: f"{CAT_STYLE[report[i]['category']][0]} {report[i]['category']} — "
                                                    f"{money(report[i]['limit'], report[i]['currency'])}")
        if c2.button("🗑️ Delete budget", key="bd_delete"):
            st.session_state.budget_delete_target = report[choice]["category"]
        target = st.session_state.get("budget_delete_target")
        if target:
            st.warning(f"Delete the {target} budget for {month_name(month)} permanently?")
            d1, d2, _ = st.columns([1, 1, 4])
            if d1.button("Yes, delete", type="primary", key="bd_yes"):
                try:
                    service.delete_budget(month, target)
                except (ValidationError, DatabaseError) as e:
                    st.session_state.pop("budget_delete_target", None)
                    st.error(str(e))
                else:
                    st.session_state.pop("budget_delete_target", None)
                    flash("success", f"🗑️ {target} budget for {month_name(month)} deleted.")
            if d2.button("Cancel", key="bd_no"):
                st.session_state.pop("budget_delete_target", None)
                st.rerun()


def render_extra(service, month, currency):
    today = config.today()
    records, summary = service.extra_summary(month=month, currency=currency)
    s = summary.get(currency, {"total": 0.0, "count": 0, "by_category": {}, "highest_category": None})
    all_time = sum(e["amount"] for e in service.extra_expenses(currency=currency))
    html_block(f'<div class="hero extra"><h1>🔥 Extra Spending — {month_name(month)}</h1>'
               '<p>Expenses outside your budget. Tracked completely separately and never counted in your budget.</p>'
               f'<span class="pill">💱 {currency}</span><span class="pill">🧾 {s["count"]} extra transactions</span></div>')
    top = s["highest_category"]
    cards = [
        kpi("Extra This Month", money(s["total"], currency), "Outside your budget", "🔥", "#F97316"),
        kpi("Transactions", str(s["count"]), "Extra entries this month", "🧾", "#EF4444"),
        kpi("Top Extra Category", f"{CAT_STYLE[top][0]} {top}" if top else "—",
            money(s["by_category"][top], currency) if top else "No extra spending", "🏆",
            CAT_STYLE[top][1] if top else "#64748B"),
        kpi("All-time Extra", money(all_time, currency), "Across all months", "📚", "#DB2777"),
    ]
    html_block('<div class="kpi-grid">' + "".join(cards) + "</div>")

    left, right = st.columns([1.2, 1])
    with left:
        html_block('<div class="section">➕ Add an extra expense</div>')
        with st.form("extra_form", clear_on_submit=True):
            c1, c2 = st.columns([2, 1])
            amount = c1.number_input("Amount", min_value=0.0, step=100.0, format="%.2f", key="xe_amount")
            cur_in = c2.text_input("Currency", value=config.DEFAULT_CURRENCY, max_chars=3, key="xe_currency")
            description = st.text_input("Description", placeholder="e.g. Dinner with guests", key="xe_desc")
            c3, c4, c5 = st.columns(3)
            category = c3.selectbox("Category", config.CATEGORIES,
                                    format_func=lambda c: f"{CAT_STYLE[c][0]} {c}", key="xe_category")
            expense_date = c4.date_input("Date", value=today, max_value=today, key="xe_date")
            payment = c5.selectbox("Payment Method", config.PAYMENT_METHODS, key="xe_payment")
            note = st.text_input("Why was this extra?", placeholder="e.g. Emergency, unplanned trip", key="xe_note")
            submitted = st.form_submit_button("🔥 Save Extra Expense", type="primary")
    with right:
        if records:
            st.plotly_chart(donut_chart(s["by_category"], s["total"], currency, "Extra spending by category"),
                            key="chart_extra_donut")
        else:
            html_block(empty_card("✅", "No extra spending this month",
                                  "Great — everything so far fits inside your budget."))
    if submitted:
        try:
            r = service.add_extra_expense({"amount": amount or None, "currency": cur_in, "description": description,
                                           "category": category, "date": expense_date.isoformat(),
                                           "payment_method": payment, "note": note})
        except (ValidationError, DatabaseError) as e:
            st.error(str(e))
        else:
            e = r["expense"]
            reset_table("extra")
            flash("success", f"🔥 Extra expense #{r['id']} saved: {money(e['amount'], e['currency'])} · "
                             f"{e['category']} · {e['date']}")

    if records:
        st.plotly_chart(daily_bar_chart(records, currency, "Extra spending by day", "#F97316"),
                        key="chart_extra_daily")
        html_block('<div class="section">📋 Extra expense history</div>')
        render_manage_table(service, records, "extra", f"extra_expenses_{month}.csv")


def render_expenses(service, month, currencies):
    html_block(f'<div class="section">📋 Expense history — {month_name(month)}</div>')
    c1, c2 = st.columns(2)
    cat = c1.selectbox("Category filter", ["All"] + config.CATEGORIES, key="ex_category")
    cur = c2.selectbox("Currency filter", ["All"] + currencies, key="ex_currency")
    records, summary = service.expense_summary(month=month, category=None if cat == "All" else cat,
                                               currency=None if cur == "All" else cur)
    if not records:
        html_block(empty_card("🔍", "No matching expenses", "Try another filter or month."))
        return
    html_block('<div class="kpi-grid">' + "".join(
        kpi(f"Total ({c})", money(s["total"], c), f"{s['count']} transactions", "💸", "#8B5CF6")
        for c, s in summary.items()) + "</div>")
    render_manage_table(service, records, "expense", f"expenses_{month}.csv")


def render_chat():
    if st.session_state.agent_error:
        st.error(f"AI assistant unavailable: {st.session_state.agent_error}")
        return
    head, clear = st.columns([5, 1])
    with head:
        html_block('<div class="section">🤖 Ask anything about your money — English or Roman Urdu</div>')
    if clear.button("🧹 Clear chat", key="chat_clear"):
        st.session_state.messages = []
        st.session_state.agent.history = []
        st.rerun()

    clicked = None
    cols = st.columns(len(QUICK_PROMPTS))
    for i, (col, (label, text)) in enumerate(zip(cols, QUICK_PROMPTS)):
        if col.button(label, key=f"quick_{i}"):
            clicked = text

    if not st.session_state.messages:
        html_block(empty_card("👋", "Hi! I'm your finance assistant",
                              "Tell me what you spent, ask about your budgets, or request a monthly report."))
    for m in st.session_state.messages:
        with st.chat_message(m["role"], avatar="🧑" if m["role"] == "user" else "🤖"):
            st.markdown(m["content"])

    prompt = st.chat_input("e.g. Aaj 300 rupay transport par kharch kiye", key="chat_input") or clicked
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.spinner("Thinking..."):
            reply = st.session_state.agent.chat(prompt)
        receipts = st.session_state.executor.write_receipts
        if receipts:
            reply += "\n\n" + "\n".join(f"✓ *{r}*" for r in receipts)
        st.session_state.messages.append({"role": "assistant", "content": reply})
        st.rerun()


def main():
    html_block(CSS)
    try:
        db = get_db()
        service = FinanceService(db)
        init_session(service)
        if "flash" in st.session_state:
            kind, text = st.session_state.pop("flash")
            getattr(st, kind)(text)
        month, currency, currencies, expenses, budgets = sidebar(db)
        tabs = st.tabs(["📊 Dashboard", "➕ Add Expense", "🎯 Budgets", "🔥 Extra Spending",
                        "📋 Expenses", "🤖 AI Assistant"])
        with tabs[0]:
            render_dashboard(service, expenses, budgets, month, currency)
        with tabs[1]:
            render_add_expense(service)
        with tabs[2]:
            render_budgets(service, month)
        with tabs[3]:
            render_extra(service, month, currency)
        with tabs[4]:
            render_expenses(service, month, currencies)
        with tabs[5]:
            render_chat()
    except DatabaseError as e:
        st.error(f"Database error: {e}")


main()