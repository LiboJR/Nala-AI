"""
N.A.L.A. — Financial Advisor Agent Tool
Exposes the Financial Advisor CLI engine as NALA-callable actions.

Instead of the interactive CLI loop, NALA calls each function directly
via the engine API, then speaks the results back to the user.
"""

import importlib
import importlib.util
import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

logger = logging.getLogger(__name__)

# ── Locate project ────────────────────────────────────────────────

def _get_project_path() -> Path:
    env = os.environ.get("FINANCIAL_ADVISOR_PATH", "")
    if env:
        return Path(env)

    base = Path(__file__).resolve().parent
    candidates = [base / "financial_advisor_tool", base / "financial_advisor"]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _import_engine():
    """Dynamically import the financial advisor engine and return a callable adapter."""
    project = _get_project_path()
    if not project.exists():
        raise FileNotFoundError(
            f"Financial advisor project not found at {project}. "
            f"Set FINANCIAL_ADVISOR_PATH env var."
        )

    if str(project) not in sys.path:
        sys.path.insert(0, str(project))

    candidates = [
        project / "core" / "engine.py",
        project / "core" / "engine" / "__init__.py",
    ]

    for candidate in candidates:
        if candidate.exists():
            spec = importlib.util.spec_from_file_location("financial_advisor_engine", candidate)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = module
                spec.loader.exec_module(module)
                for attr in ("FinancialAdvisorEngine", "engine", "Engine"):
                    engine_cls = getattr(module, attr, None)
                    if callable(engine_cls):
                        return engine_cls()

    try:
        mod = importlib.import_module("core.engine")
        for attr in ("FinancialAdvisorEngine", "engine", "Engine"):
            engine_cls = getattr(mod, attr, None)
            if callable(engine_cls):
                return engine_cls()
        raise ImportError("Could not find a callable financial advisor engine in core.engine")
    except Exception as e:
        raise ImportError(f"Failed to import financial advisor engine: {e}")


class _NalaFinancialAdvisorAdapter:
    """Compatibility layer so NALA can use the available engine implementation."""

    def __init__(self) -> None:
        project = _get_project_path()
        module_path = project / "core" / "engine.py"
        if str(project) not in sys.path:
            sys.path.insert(0, str(project))
        if module_path.exists():
            spec = importlib.util.spec_from_file_location("financial_advisor_engine_models", module_path)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = module
                spec.loader.exec_module(module)
                Category = getattr(module, "Category")
            else:
                raise ImportError("Unable to load advisor engine module")
        else:
            from core.engine import Category

        self._engine = _import_engine()
        self._category_cls = Category
        self._state: dict[str, Any] = {
            "profile": None,
            "expenses": [],
            "goals": [],
            "current_savings": 0.0,
        }

    def _ensure_profile(self):
        profile = self._state["profile"]
        if profile is None:
            raise ValueError("No profile found. Create one first.")
        return profile

    def _coerce_category(self, category: Any):
        if category is None:
            return self._category_cls.MISCELLANEOUS
        if isinstance(category, self._category_cls):
            return category
        try:
            return self._category_cls(str(category))
        except Exception:
            for member in self._category_cls:
                if str(member.value).lower() == str(category).lower():
                    return member
            return self._category_cls.MISCELLANEOUS

    def load_profile(self):
        return self._state["profile"]

    def create_profile(self, *, username: str, email: str, monthly_income: float,
                       monthly_savings_goal_percentage: float, risk_tolerance: int,
                       current_savings: float = 0.0):
        from data.models import UserProfile

        profile = UserProfile(
            user_id=f"user-{abs(hash(username))}",
            username=username,
            email=email,
            monthly_income=float(monthly_income),
            monthly_savings_goal_percentage=float(monthly_savings_goal_percentage),
            risk_tolerance=int(risk_tolerance),
        )
        self._state["profile"] = profile
        self._state["expenses"] = []
        self._state["goals"] = []
        self._state["current_savings"] = float(current_savings)
        return profile

    def get_expenses(self):
        return list(self._state["expenses"])

    def _expense_for_engine(self, expense):
        return SimpleNamespace(
            user_id=expense.user_id,
            amount=float(expense.amount),
            category=SimpleNamespace(value=expense.category),
            description=expense.description,
            date=expense.date,
        )

    def add_expense(self, *, description: str, amount: float, category: Any,
                    expense_date: date | None = None):
        from data.models import Expense

        profile = self._ensure_profile()
        exp_date = expense_date or date.today()
        category_value = self._coerce_category(category)
        expense = Expense(
            user_id=profile.user_id,
            amount=float(amount),
            category=category_value.value,
            description=description,
            date=datetime.combine(exp_date, datetime.min.time()),
        )
        self._state["expenses"].append(expense)
        return expense

    def get_financial_goals(self):
        return list(self._state["goals"])

    def set_financial_goal(self, *, name: str, target_amount: float, target_date: date):
        from data.models import FinancialGoal

        profile = self._ensure_profile()
        goal = FinancialGoal(
            user_id=profile.user_id,
            name=name,
            target_amount=float(target_amount),
            target_date=datetime.combine(target_date, datetime.min.time()),
            priority=1,
            current_amount=0.0,
        )
        self._state["goals"].append(goal)
        return goal

    def get_savings_forecast(self):
        profile = self._ensure_profile()
        total = self._engine.forecast_savings(
            profile,
            self._state["current_savings"],
            years=10,
            annual_investment_rate=0.07,
        )
        return float(total), {}

    def get_personalized_advice(self):
        profile = self._ensure_profile()
        advice = self._engine.generate_financial_advice(
            profile,
            [self._expense_for_engine(expense) for expense in self.get_expenses()],
            self.get_financial_goals(),
        )
        out = []
        messages = getattr(advice, "advice_messages", []) or []
        recommendations = getattr(advice, "recommendations", []) or []
        warnings = getattr(advice, "warnings", []) or []
        for message in messages:
            out.append(SimpleNamespace(category="General", severity="info", advice_text=message, recommendations=[]))
        for recommendation in recommendations:
            out.append(SimpleNamespace(category="Recommendation", severity="info", advice_text=recommendation, recommendations=[]))
        for warning in warnings:
            out.append(SimpleNamespace(category="Warning", severity="warning", advice_text=warning, recommendations=[]))
        if not out:
            out.append(SimpleNamespace(category="General", severity="info", advice_text="Keep tracking your finances.", recommendations=[]))
        return out


# ── Cached engine instance ────────────────────────────────────────
_engine_instance = None
_engine_error: str | None = None


def _get_engine():
    global _engine_instance, _engine_error
    if _engine_instance is not None:
        return _engine_instance
    if _engine_error:
        raise ImportError(_engine_error)
    try:
        _engine_instance = _NalaFinancialAdvisorAdapter()
        return _engine_instance
    except Exception as e:
        _engine_error = str(e)
        raise


# ── Formatters ───────────────────────────────────────────────────

def _fmt_profile(profile) -> str:
    if profile is None:
        return "No profile found."
    username = getattr(profile, "username", getattr(profile, "name", "Unknown"))
    income = getattr(profile, "monthly_income", 0.0)
    savings = getattr(profile, "current_savings", 0.0)
    return (
        f"Profile: {username} | "
        f"Monthly income: ${income:,.2f} | "
        f"Current savings: ${savings:,.2f}"
    )


def _fmt_expenses(expenses) -> str:
    if not expenses:
        return "No expenses recorded yet."
    lines = [f"{i + 1}. {e.description} — ${e.amount:,.2f} ({e.category}) on {e.date}" for i, e in enumerate(expenses[:10])]
    suffix = f"  ...and {len(expenses) - 10} more." if len(expenses) > 10 else ""
    return "Expenses:\n" + "\n".join(lines) + suffix


def _fmt_goals(goals) -> str:
    if not goals:
        return "No financial goals set yet."
    lines = [f"{i + 1}. {g.name} — target ${g.target_amount:,.2f} by {g.target_date}" for i, g in enumerate(goals)]
    return "Financial goals:\n" + "\n".join(lines)


def _fmt_forecast(forecast) -> str:
    if forecast is None:
        return "No forecast available."
    total, contributions = forecast if isinstance(forecast, tuple) else (forecast, {})
    lines = [f"Projected savings: ${total:,.2f}"]
    if contributions:
        for goal, amount in contributions.items():
            lines.append(f"  Toward '{goal}': ${amount:,.2f}")
    return "\n".join(lines)


def _fmt_advice(advice_list) -> str:
    if not advice_list:
        return "No specific advice at this time. Keep tracking your finances."
    lines = []
    for a in advice_list[:5]:
        cat = getattr(a, "category", "General")
        text = getattr(a, "advice_text", str(a))
        recs = getattr(a, "recommendations", [])
        lines.append(f"[{cat}] {text}")
        for r in recs[:2]:
            lines.append(f"  • {r}")
    return "\n".join(lines)


# ── Main tool entry point ─────────────────────────────────────────

def financial_advisor_agent(parameters: dict, player=None, speak=None) -> str:
    """
    N.A.L.A. tool entry point for the Financial Advisor.

    Actions:
        profile         — show current user profile
        expenses        — list recent expenses
        add_expense     — add a new expense entry
        goals           — list financial goals
        set_goal        — set a new financial goal
        forecast        — show savings forecast
        advice          — get personalized financial advice
        create_profile  — create a new user profile
    """
    action = parameters.get("action", "advice").lower()

    def _say(text: str):
        if speak:
            speak(text)
        if player:
            player.write_log(f"AGT: FinAdvisor — {text}")

    try:
        eng = _get_engine()
    except (ImportError, FileNotFoundError) as e:
        return str(e)

    if action == "profile":
        profile = eng.load_profile()
        result = _fmt_profile(profile)
        _say(result)
        return result

    if action == "create_profile":
        try:
            profile = eng.create_profile(
                username=parameters.get("username", "user"),
                email=parameters.get("email", "user@nala.ai"),
                monthly_income=float(parameters.get("monthly_income", 0)),
                monthly_savings_goal_percentage=float(parameters.get("savings_goal_percentage", 20.0)),
                risk_tolerance=int(parameters.get("risk_tolerance", 3)),
                current_savings=float(parameters.get("current_savings", 0)),
            )
            result = f"Profile created: {_fmt_profile(profile)}"
            _say(result)
            return result
        except Exception as e:
            return f"Failed to create profile: {e}"

    if action == "expenses":
        expenses = eng.get_expenses()
        result = _fmt_expenses(expenses)
        _say(f"You have {len(expenses)} expense(s) recorded.")
        return result

    if action == "add_expense":
        desc = parameters.get("description", "Expense")
        amount = float(parameters.get("amount", 0))
        category = parameters.get("category", "General")
        date_str = parameters.get("date", "")
        try:
            exp_date = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else date.today()
        except ValueError:
            exp_date = date.today()
        try:
            eng.add_expense(description=desc, amount=amount, category=category, expense_date=exp_date)
            result = f"Expense added: {desc} — ${amount:,.2f} ({category}) on {exp_date}."
            _say(result)
            return result
        except Exception as e:
            return f"Failed to add expense: {e}"

    if action == "goals":
        goals = eng.get_financial_goals()
        result = _fmt_goals(goals)
        _say(f"You have {len(goals)} financial goal(s).")
        return result

    if action == "set_goal":
        name = parameters.get("name", "Goal")
        target_amount = float(parameters.get("target_amount", 0))
        target_date_s = parameters.get("target_date", "2026-12-31")
        try:
            target_date = datetime.strptime(target_date_s, "%Y-%m-%d").date()
        except ValueError:
            return f"Invalid date format: {target_date_s}. Use YYYY-MM-DD."
        try:
            eng.set_financial_goal(name=name, target_amount=target_amount, target_date=target_date)
            result = f"Goal set: {name} — ${target_amount:,.2f} by {target_date}."
            _say(result)
            return result
        except Exception as e:
            return f"Failed to set goal: {e}"

    if action == "forecast":
        try:
            forecast = eng.get_savings_forecast()
            result = _fmt_forecast(forecast)
            _say(f"Savings forecast: {result}")
            return result
        except Exception as e:
            return f"Could not generate forecast: {e}"

    if action == "advice":
        try:
            advice_list = eng.get_personalized_advice()
            result = _fmt_advice(advice_list)
            _say("Here is your personalized financial advice.")
            return result
        except Exception as e:
            return f"Could not retrieve advice: {e}"

    return (
        f"Unknown financial advisor action: {action}. "
        f"Use: profile, expenses, add_expense, goals, set_goal, "
        f"forecast, advice, create_profile."
    )
