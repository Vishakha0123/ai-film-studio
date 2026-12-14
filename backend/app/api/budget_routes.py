"""Production Budget and Dashboard: budget categories/items, expenses, shoot days, tasks."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, get_current_user
from app.db import get_db
from app.models import (
    BudgetCategory, BudgetItem, ProductionBudget, ProductionExpense,
    ProductionTask, Project, ScriptBreakdown, ShootDay,
)
from app.providers import ProviderError, story_provider
from app.schemas import Schema, UTCDateTime
from app.services.access import project_access

log = logging.getLogger("cineai.budget")

router = APIRouter()


# ================================================================ schemas

# ---- Budget ----

class BudgetItemIn(Schema):
    name: str = Field(min_length=1, max_length=300)
    description: str = ""
    quantity: float = 1.0
    unit: str = "unit"
    rate: float = 0.0
    notes: str = ""


class BudgetItemOut(Schema):
    id: str
    name: str
    description: str
    quantity: float
    unit: str
    rate: float
    estimated: float
    actual: float
    sort_order: int
    notes: str


class CategoryIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    allocated: float = 0.0


class CategoryOut(Schema):
    id: str
    name: str
    sort_order: int
    allocated: float
    items: list[BudgetItemOut] = []


class BudgetIn(Schema):
    name: str = "Production Budget"
    currency: str = "INR"
    total_budget: float = 0.0
    notes: str = ""


class BudgetOut(Schema):
    id: str
    project_id: str
    name: str
    currency: str
    total_budget: float
    status: str
    notes: str
    ai_analysis: dict = {}
    categories: list[CategoryOut] = []
    total_estimated: float = 0.0
    total_actual: float = 0.0
    created_at: UTCDateTime
    updated_at: UTCDateTime


class BudgetUpdate(Schema):
    name: str | None = None
    currency: str | None = None
    total_budget: float | None = None
    status: str | None = None
    notes: str | None = None


# ---- Expenses ----

class ExpenseIn(Schema):
    item_id: str | None = None
    description: str = Field(min_length=1, max_length=500)
    amount: float
    date: str = ""
    receipt_url: str = ""
    notes: str = ""


class ExpenseOut(Schema):
    id: str
    project_id: str
    item_id: str | None
    description: str
    amount: float
    date: str
    receipt_url: str
    status: str
    approved_by: str
    submitted_by: str
    notes: str
    created_at: UTCDateTime


class ExpenseUpdate(Schema):
    description: str | None = None
    amount: float | None = None
    date: str | None = None
    notes: str | None = None
    status: str | None = None  # pending | approved | rejected (manage-only)


# ---- Shoot Days ----

class ShootDayIn(Schema):
    date: str = Field(min_length=10, max_length=10)
    title: str = ""
    location: str = ""
    call_time: str = ""
    wrap_time: str = ""
    scenes: list[int] = []
    notes: str = ""
    weather: str = ""


class ShootDayOut(Schema):
    id: str
    project_id: str
    date: str
    title: str
    location: str
    call_time: str
    wrap_time: str
    scenes: list
    status: str
    notes: str
    weather: str
    report: dict
    created_at: UTCDateTime
    updated_at: UTCDateTime


class ShootDayUpdate(Schema):
    date: str | None = None
    title: str | None = None
    location: str | None = None
    call_time: str | None = None
    wrap_time: str | None = None
    scenes: list[int] | None = None
    status: str | None = None
    notes: str | None = None
    weather: str | None = None
    report: dict | None = None


# ---- Tasks ----

class TaskIn(Schema):
    title: str = Field(min_length=1, max_length=500)
    description: str = ""
    assignee: str = ""
    department: str = ""
    priority: str = "medium"
    status: str = "todo"
    due_date: str = ""
    phase: str = "production"


class TaskOut(Schema):
    id: str
    project_id: str
    title: str
    description: str
    assignee: str
    department: str
    priority: str
    status: str
    due_date: str
    phase: str
    sort_order: int
    created_at: UTCDateTime
    updated_at: UTCDateTime


class TaskUpdate(Schema):
    title: str | None = None
    description: str | None = None
    assignee: str | None = None
    department: str | None = None
    priority: str | None = None
    status: str | None = None
    due_date: str | None = None
    phase: str | None = None


# ---- Dashboard summary ----

class DashboardOut(Schema):
    shoot_days: list[ShootDayOut] = []
    tasks: list[TaskOut] = []
    budget_summary: dict = {}


# ================================================================ helpers

def _get_budget(db: Session, project_id: str) -> ProductionBudget | None:
    return db.scalars(select(ProductionBudget).where(ProductionBudget.project_id == project_id)).first()


def _budget_out(budget: ProductionBudget) -> BudgetOut:
    total_estimated = 0.0
    total_actual = 0.0
    cats: list[CategoryOut] = []
    for cat in budget.categories:
        items = [BudgetItemOut.model_validate(it) for it in cat.items]
        total_estimated += sum(it.estimated for it in items)
        total_actual += sum(it.actual for it in items)
        cats.append(CategoryOut(id=cat.id, name=cat.name, sort_order=cat.sort_order,
                                allocated=cat.allocated, items=items))
    return BudgetOut(
        id=budget.id, project_id=budget.project_id, name=budget.name,
        currency=budget.currency, total_budget=budget.total_budget,
        status=budget.status, notes=budget.notes,
        ai_analysis=budget.ai_analysis or {},
        categories=cats, total_estimated=total_estimated, total_actual=total_actual,
        created_at=budget.created_at, updated_at=budget.updated_at,
    )


def _recalc_item(db: Session, item: BudgetItem) -> None:
    """Recompute estimated from quantity × rate, and actual from approved expenses."""
    item.estimated = round(item.quantity * item.rate, 2)
    total = db.scalar(select(func.coalesce(func.sum(ProductionExpense.amount), 0.0))
                      .where(ProductionExpense.item_id == item.id, ProductionExpense.status == "approved"))
    item.actual = round(float(total or 0), 2)


# ================================================================ Budget CRUD

@router.get("/projects/{project_id}/budget", response_model=BudgetOut)
def get_budget(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "view")
    budget = _get_budget(db, project_id)
    if budget is None:
        raise HTTPException(404, detail="No budget created yet")
    return _budget_out(budget)


@router.post("/projects/{project_id}/budget", response_model=BudgetOut, status_code=201)
def create_budget(project_id: str, body: BudgetIn, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    if _get_budget(db, project_id):
        raise HTTPException(409, detail="Budget already exists for this project")
    budget = ProductionBudget(project_id=project_id, name=body.name, currency=body.currency,
                              total_budget=body.total_budget, notes=body.notes)
    db.add(budget)
    db.flush()  # assign budget.id before creating categories
    # Create default categories
    defaults = ["Above the Line", "Below the Line", "Cast", "Crew", "Locations", "Equipment",
                "Art & Set Design", "Costumes & Makeup", "Post-Production", "Music & Sound",
                "Transportation", "Catering", "Insurance & Legal", "Contingency"]
    for i, name in enumerate(defaults):
        db.add(BudgetCategory(budget_id=budget.id, name=name, sort_order=i))
    db.commit()
    db.refresh(budget)
    return _budget_out(budget)


@router.patch("/projects/{project_id}/budget", response_model=BudgetOut)
def update_budget(project_id: str, body: BudgetUpdate, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    budget = _get_budget(db, project_id)
    if budget is None:
        raise HTTPException(404, detail="No budget created yet")
    for field in ("name", "currency", "total_budget", "status", "notes"):
        val = getattr(body, field, None)
        if val is not None:
            setattr(budget, field, val)
    db.commit()
    db.refresh(budget)
    return _budget_out(budget)


# ---- Categories ----

@router.post("/projects/{project_id}/budget/categories", response_model=CategoryOut, status_code=201)
def add_category(project_id: str, body: CategoryIn, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    budget = _get_budget(db, project_id)
    if budget is None:
        raise HTTPException(404, detail="Create a budget first")
    max_order = db.scalar(select(func.coalesce(func.max(BudgetCategory.sort_order), -1))
                          .where(BudgetCategory.budget_id == budget.id))
    cat = BudgetCategory(budget_id=budget.id, name=body.name, allocated=body.allocated,
                         sort_order=(max_order or 0) + 1)
    db.add(cat)
    db.commit()
    return CategoryOut.model_validate(cat)


@router.delete("/projects/{project_id}/budget/categories/{category_id}", status_code=204)
def remove_category(project_id: str, category_id: str, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    cat = db.get(BudgetCategory, category_id)
    if cat is None:
        raise HTTPException(404, detail="Category not found")
    # Verify it belongs to this project's budget
    budget = _get_budget(db, project_id)
    if budget is None or cat.budget_id != budget.id:
        raise HTTPException(404, detail="Category not found")
    db.delete(cat)
    db.commit()


# ---- Items ----

@router.post("/projects/{project_id}/budget/categories/{category_id}/items", response_model=BudgetItemOut, status_code=201)
def add_item(project_id: str, category_id: str, body: BudgetItemIn, db: Session = Depends(get_db),
             user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    cat = db.get(BudgetCategory, category_id)
    budget = _get_budget(db, project_id)
    if cat is None or budget is None or cat.budget_id != budget.id:
        raise HTTPException(404, detail="Category not found")
    max_order = db.scalar(select(func.coalesce(func.max(BudgetItem.sort_order), -1))
                          .where(BudgetItem.category_id == category_id))
    item = BudgetItem(category_id=category_id, name=body.name, description=body.description,
                      quantity=body.quantity, unit=body.unit, rate=body.rate,
                      estimated=round(body.quantity * body.rate, 2), notes=body.notes,
                      sort_order=(max_order or 0) + 1)
    db.add(item)
    db.commit()
    return BudgetItemOut.model_validate(item)


@router.patch("/projects/{project_id}/budget/items/{item_id}", response_model=BudgetItemOut)
def update_item(project_id: str, item_id: str, body: BudgetItemIn, db: Session = Depends(get_db),
                user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    item = db.get(BudgetItem, item_id)
    if item is None:
        raise HTTPException(404, detail="Item not found")
    # Verify ownership through the chain
    cat = db.get(BudgetCategory, item.category_id)
    budget = _get_budget(db, project_id)
    if cat is None or budget is None or cat.budget_id != budget.id:
        raise HTTPException(404, detail="Item not found")
    item.name = body.name
    item.description = body.description
    item.quantity = body.quantity
    item.unit = body.unit
    item.rate = body.rate
    item.notes = body.notes
    _recalc_item(db, item)
    db.commit()
    return BudgetItemOut.model_validate(item)


@router.delete("/projects/{project_id}/budget/items/{item_id}", status_code=204)
def remove_item(project_id: str, item_id: str, db: Session = Depends(get_db),
                user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    item = db.get(BudgetItem, item_id)
    if item is None:
        raise HTTPException(404, detail="Item not found")
    cat = db.get(BudgetCategory, item.category_id)
    budget = _get_budget(db, project_id)
    if cat is None or budget is None or cat.budget_id != budget.id:
        raise HTTPException(404, detail="Item not found")
    db.delete(item)
    db.commit()


# ================================================================ Expenses

@router.get("/projects/{project_id}/expenses", response_model=list[ExpenseOut])
def list_expenses(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "view")
    rows = db.scalars(select(ProductionExpense).where(ProductionExpense.project_id == project_id)
                      .order_by(ProductionExpense.created_at.desc())).all()
    return [ExpenseOut.model_validate(r) for r in rows]


@router.post("/projects/{project_id}/expenses", response_model=ExpenseOut, status_code=201)
def add_expense(project_id: str, body: ExpenseIn, db: Session = Depends(get_db),
                user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    # Validate item_id if provided
    if body.item_id:
        item = db.get(BudgetItem, body.item_id)
        if item is None:
            raise HTTPException(404, detail="Budget item not found")
    expense = ProductionExpense(project_id=project_id, item_id=body.item_id, description=body.description,
                                amount=body.amount, date=body.date, receipt_url=body.receipt_url,
                                notes=body.notes, submitted_by=user.email)
    db.add(expense)
    db.commit()
    return ExpenseOut.model_validate(expense)


@router.patch("/projects/{project_id}/expenses/{expense_id}", response_model=ExpenseOut)
def update_expense(project_id: str, expense_id: str, body: ExpenseUpdate, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(get_current_user)):
    acc = project_access(db, project_id, user, "edit")
    expense = db.get(ProductionExpense, expense_id)
    if expense is None or expense.project_id != project_id:
        raise HTTPException(404, detail="Expense not found")
    # Only managers can change status (approve/reject)
    if body.status is not None and body.status != expense.status:
        if not acc.can_manage:
            raise HTTPException(403, detail="Only the owner, director or producer can approve expenses")
        expense.status = body.status
        if body.status == "approved":
            expense.approved_by = user.email
        # Recalc the budget item's actual
        if expense.item_id:
            item = db.get(BudgetItem, expense.item_id)
            if item:
                _recalc_item(db, item)
    for field in ("description", "amount", "date", "notes"):
        val = getattr(body, field, None)
        if val is not None:
            setattr(expense, field, val)
    db.commit()
    return ExpenseOut.model_validate(expense)


@router.delete("/projects/{project_id}/expenses/{expense_id}", status_code=204)
def remove_expense(project_id: str, expense_id: str, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    expense = db.get(ProductionExpense, expense_id)
    if expense is None or expense.project_id != project_id:
        raise HTTPException(404, detail="Expense not found")
    item_id = expense.item_id
    db.delete(expense)
    db.flush()
    if item_id:
        item = db.get(BudgetItem, item_id)
        if item:
            _recalc_item(db, item)
    db.commit()


# ================================================================ Shoot Days

@router.get("/projects/{project_id}/shoot-days", response_model=list[ShootDayOut])
def list_shoot_days(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "view")
    rows = db.scalars(select(ShootDay).where(ShootDay.project_id == project_id)
                      .order_by(ShootDay.date)).all()
    return [ShootDayOut.model_validate(r) for r in rows]


@router.post("/projects/{project_id}/shoot-days", response_model=ShootDayOut, status_code=201)
def add_shoot_day(project_id: str, body: ShootDayIn, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    day = ShootDay(project_id=project_id, date=body.date, title=body.title, location=body.location,
                   call_time=body.call_time, wrap_time=body.wrap_time, scenes=body.scenes,
                   notes=body.notes, weather=body.weather)
    db.add(day)
    db.commit()
    return ShootDayOut.model_validate(day)


@router.patch("/projects/{project_id}/shoot-days/{day_id}", response_model=ShootDayOut)
def update_shoot_day(project_id: str, day_id: str, body: ShootDayUpdate, db: Session = Depends(get_db),
                     user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    day = db.get(ShootDay, day_id)
    if day is None or day.project_id != project_id:
        raise HTTPException(404, detail="Shoot day not found")
    for field in ("date", "title", "location", "call_time", "wrap_time", "scenes", "status", "notes", "weather", "report"):
        val = getattr(body, field, None)
        if val is not None:
            setattr(day, field, val)
    db.commit()
    return ShootDayOut.model_validate(day)


@router.delete("/projects/{project_id}/shoot-days/{day_id}", status_code=204)
def remove_shoot_day(project_id: str, day_id: str, db: Session = Depends(get_db),
                     user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    day = db.get(ShootDay, day_id)
    if day is None or day.project_id != project_id:
        raise HTTPException(404, detail="Shoot day not found")
    db.delete(day)
    db.commit()


# ================================================================ Production Tasks

@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def list_tasks(project_id: str, phase: str | None = None, status: str | None = None,
               db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "view")
    q = select(ProductionTask).where(ProductionTask.project_id == project_id)
    if phase:
        q = q.where(ProductionTask.phase == phase)
    if status:
        q = q.where(ProductionTask.status == status)
    rows = db.scalars(q.order_by(ProductionTask.sort_order, ProductionTask.created_at)).all()
    return [TaskOut.model_validate(r) for r in rows]


@router.post("/projects/{project_id}/tasks", response_model=TaskOut, status_code=201)
def add_task(project_id: str, body: TaskIn, db: Session = Depends(get_db),
             user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    max_order = db.scalar(select(func.coalesce(func.max(ProductionTask.sort_order), -1))
                          .where(ProductionTask.project_id == project_id))
    task = ProductionTask(project_id=project_id, title=body.title, description=body.description,
                          assignee=body.assignee, department=body.department, priority=body.priority,
                          status=body.status, due_date=body.due_date, phase=body.phase,
                          sort_order=(max_order or 0) + 1)
    db.add(task)
    db.commit()
    return TaskOut.model_validate(task)


@router.patch("/projects/{project_id}/tasks/{task_id}", response_model=TaskOut)
def update_task(project_id: str, task_id: str, body: TaskUpdate, db: Session = Depends(get_db),
                user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    task = db.get(ProductionTask, task_id)
    if task is None or task.project_id != project_id:
        raise HTTPException(404, detail="Task not found")
    for field in ("title", "description", "assignee", "department", "priority", "status", "due_date", "phase"):
        val = getattr(body, field, None)
        if val is not None:
            setattr(task, field, val)
    db.commit()
    return TaskOut.model_validate(task)


@router.delete("/projects/{project_id}/tasks/{task_id}", status_code=204)
def remove_task(project_id: str, task_id: str, db: Session = Depends(get_db),
                user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "edit")
    task = db.get(ProductionTask, task_id)
    if task is None or task.project_id != project_id:
        raise HTTPException(404, detail="Task not found")
    db.delete(task)
    db.commit()


# ================================================================ AI Budget — normalization

def _normalize_budget(data: dict, fallback_currency: str = "INR") -> dict:
    """Normalize AI budget response to match frontend BudgetScenario / AIBudgetItem types."""
    scenarios = data.get("scenarios") or []
    for s in scenarios:
        # scenario-level: totalEstimated → totalBudget, name → label
        if "totalBudget" not in s and "totalEstimated" in s:
            s["totalBudget"] = s.pop("totalEstimated")
        if "label" not in s:
            s["label"] = s.pop("name", s.get("level", "").title())
        if "currency" not in s:
            s["currency"] = fallback_currency
        if "assumptions" not in s:
            s["assumptions"] = s.pop("description", "")
        # category-level: allocated → subtotal
        for cat in s.get("categories") or []:
            if "subtotal" not in cat and "allocated" in cat:
                cat["subtotal"] = cat.pop("allocated")
            elif "subtotal" not in cat:
                cat["subtotal"] = sum(it.get("total", it.get("estimated", 0)) for it in cat.get("items") or [])
            # item-level: estimated → total
            for item in cat.get("items") or []:
                if "total" not in item and "estimated" in item:
                    item["total"] = item.pop("estimated")
                elif "total" not in item:
                    item["total"] = item.get("quantity", 1) * item.get("rate", 0)
                item.pop("description", None)  # frontend AIBudgetItem has no description
    return data


# ================================================================ AI Budget Generation

class AIBudgetRequest(Schema):
    currency: str = "INR"
    production_base: str = "Mumbai, India"


@router.post("/projects/{project_id}/budget/generate-ai")
async def generate_ai_budget(project_id: str, body: AIBudgetRequest,
                             db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Generate Low/Standard/High budget scenarios using AI analysis."""
    project_access(db, project_id, user, "edit")
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, detail="Project not found")

    mem = project.memory or {}

    # Get breakdown data for context
    row = db.scalars(
        select(ScriptBreakdown).where(ScriptBreakdown.project_id == project_id)
        .order_by(ScriptBreakdown.version.desc())
    ).first()
    if not row:
        raise HTTPException(409, detail="Run Script Breakdown first — the AI needs scene and location data.")

    totals = row.data.get("totals", {})
    locations = row.data.get("locations", [])
    cast = row.data.get("cast", [])

    provider = story_provider()
    try:
        result = await provider.generate_budget(
            title=mem.get("title") or project.title,
            genre=mem.get("genre") or project.genre or "drama",
            language=mem.get("language") or project.language or "Hindi",
            total_scenes=totals.get("scenes", 0),
            total_pages=totals.get("pages", 0),
            shooting_days=totals.get("shootDays", 20),
            cast_count=totals.get("cast", 0),
            location_count=totals.get("locations", 0),
            locations=json.dumps(locations[:20], default=str),
            cast=json.dumps(cast[:20], default=str),
            production_base=body.production_base,
            currency=body.currency,
        )
    except ProviderError as e:
        raise HTTPException(502, detail=str(e)) from e

    return _normalize_budget(result.data, body.currency)


# ================================================================ Dashboard (read-only overview)

@router.get("/projects/{project_id}/dashboard", response_model=DashboardOut)
def get_dashboard(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project_access(db, project_id, user, "view")
    shoot_days = db.scalars(select(ShootDay).where(ShootDay.project_id == project_id)
                            .order_by(ShootDay.date)).all()
    tasks = db.scalars(select(ProductionTask).where(ProductionTask.project_id == project_id)
                       .order_by(ProductionTask.sort_order)).all()
    # Budget summary
    budget = _get_budget(db, project_id)
    budget_summary: dict = {}
    if budget:
        total_estimated = 0.0
        total_actual = 0.0
        for cat in budget.categories:
            for item in cat.items:
                total_estimated += item.estimated
                total_actual += item.actual
        budget_summary = {
            "totalBudget": budget.total_budget,
            "totalEstimated": round(total_estimated, 2),
            "totalActual": round(total_actual, 2),
            "remaining": round(budget.total_budget - total_actual, 2),
            "currency": budget.currency,
            "status": budget.status,
        }
    return DashboardOut(
        shoot_days=[ShootDayOut.model_validate(d) for d in shoot_days],
        tasks=[TaskOut.model_validate(t) for t in tasks],
        budget_summary=budget_summary,
    )
