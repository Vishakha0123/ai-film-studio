"""Tests for the Production Budget and Dashboard API endpoints."""
import pytest
from conftest import auth


# ───────── helpers ─────────

def _project(client) -> str:
    """Create a project and return its id."""
    r = client.post("/api/v1/projects", json={"genres": ["drama"]}, headers=auth())
    assert r.status_code == 201
    return r.json()["id"]


# ───────── Budget CRUD ─────────

def test_budget_lifecycle(client, fresh_db):
    pid = _project(client)

    # No budget yet → 404
    r = client.get(f"/api/v1/projects/{pid}/budget", headers=auth())
    assert r.status_code == 404

    # Create budget
    r = client.post(f"/api/v1/projects/{pid}/budget", json={"name": "Test Budget", "totalBudget": 1000000}, headers=auth())
    assert r.status_code == 201
    budget = r.json()
    assert budget["name"] == "Test Budget"
    assert budget["totalBudget"] == 1000000
    assert budget["currency"] == "INR"
    assert budget["status"] == "draft"
    assert len(budget["categories"]) == 14  # default categories

    # Duplicate budget → 409
    r = client.post(f"/api/v1/projects/{pid}/budget", json={}, headers=auth())
    assert r.status_code == 409

    # Update budget
    r = client.patch(f"/api/v1/projects/{pid}/budget", json={"totalBudget": 2000000, "status": "active"}, headers=auth())
    assert r.status_code == 200
    assert r.json()["totalBudget"] == 2000000
    assert r.json()["status"] == "active"

    # Get budget
    r = client.get(f"/api/v1/projects/{pid}/budget", headers=auth())
    assert r.status_code == 200
    assert r.json()["totalBudget"] == 2000000


def test_budget_categories(client, fresh_db):
    pid = _project(client)
    client.post(f"/api/v1/projects/{pid}/budget", json={"totalBudget": 500000}, headers=auth())

    # Add a custom category
    r = client.post(f"/api/v1/projects/{pid}/budget/categories", json={"name": "Marketing", "allocated": 50000}, headers=auth())
    assert r.status_code == 201
    cat = r.json()
    assert cat["name"] == "Marketing"
    cat_id = cat["id"]

    # Remove category
    r = client.delete(f"/api/v1/projects/{pid}/budget/categories/{cat_id}", headers=auth())
    assert r.status_code == 204


def test_budget_items(client, fresh_db):
    pid = _project(client)
    r = client.post(f"/api/v1/projects/{pid}/budget", json={"totalBudget": 500000}, headers=auth())
    cat_id = r.json()["categories"][0]["id"]

    # Add item
    r = client.post(f"/api/v1/projects/{pid}/budget/categories/{cat_id}/items",
                    json={"name": "Camera Rental", "quantity": 10, "unit": "day", "rate": 5000}, headers=auth())
    assert r.status_code == 201
    item = r.json()
    assert item["name"] == "Camera Rental"
    assert item["estimated"] == 50000  # 10 × 5000
    assert item["actual"] == 0
    item_id = item["id"]

    # Update item
    r = client.patch(f"/api/v1/projects/{pid}/budget/items/{item_id}",
                     json={"name": "Camera Rental", "quantity": 12, "rate": 5000}, headers=auth())
    assert r.status_code == 200
    assert r.json()["estimated"] == 60000  # 12 × 5000

    # Delete item
    r = client.delete(f"/api/v1/projects/{pid}/budget/items/{item_id}", headers=auth())
    assert r.status_code == 204


# ───────── Expenses ─────────

def test_expenses(client, fresh_db):
    pid = _project(client)

    # Add expense (no budget item link)
    r = client.post(f"/api/v1/projects/{pid}/expenses",
                    json={"description": "Lunch catering", "amount": 2500, "date": "2025-01-15"}, headers=auth())
    assert r.status_code == 201
    exp = r.json()
    assert exp["description"] == "Lunch catering"
    assert exp["amount"] == 2500
    assert exp["status"] == "pending"
    exp_id = exp["id"]

    # List expenses
    r = client.get(f"/api/v1/projects/{pid}/expenses", headers=auth())
    assert r.status_code == 200
    assert len(r.json()) == 1

    # Update expense (approve)
    r = client.patch(f"/api/v1/projects/{pid}/expenses/{exp_id}", json={"status": "approved"}, headers=auth())
    assert r.status_code == 200
    assert r.json()["status"] == "approved"

    # Delete expense
    r = client.delete(f"/api/v1/projects/{pid}/expenses/{exp_id}", headers=auth())
    assert r.status_code == 204

    r = client.get(f"/api/v1/projects/{pid}/expenses", headers=auth())
    assert len(r.json()) == 0


# ───────── Shoot Days ─────────

def test_shoot_days(client, fresh_db):
    pid = _project(client)

    # Add shoot day
    r = client.post(f"/api/v1/projects/{pid}/shoot-days",
                    json={"date": "2025-02-01", "title": "Day 1", "location": "Chennai Studio"}, headers=auth())
    assert r.status_code == 201
    day = r.json()
    assert day["date"] == "2025-02-01"
    assert day["location"] == "Chennai Studio"
    assert day["status"] == "planned"
    day_id = day["id"]

    # List shoot days
    r = client.get(f"/api/v1/projects/{pid}/shoot-days", headers=auth())
    assert r.status_code == 200
    assert len(r.json()) == 1

    # Update shoot day
    r = client.patch(f"/api/v1/projects/{pid}/shoot-days/{day_id}", json={"status": "in_progress", "weather": "Sunny"}, headers=auth())
    assert r.status_code == 200
    assert r.json()["status"] == "in_progress"
    assert r.json()["weather"] == "Sunny"

    # Delete shoot day
    r = client.delete(f"/api/v1/projects/{pid}/shoot-days/{day_id}", headers=auth())
    assert r.status_code == 204


# ───────── Production Tasks ─────────

def test_tasks(client, fresh_db):
    pid = _project(client)

    # Add task
    r = client.post(f"/api/v1/projects/{pid}/tasks",
                    json={"title": "Scout locations", "priority": "high", "phase": "pre_production"}, headers=auth())
    assert r.status_code == 201
    task = r.json()
    assert task["title"] == "Scout locations"
    assert task["priority"] == "high"
    assert task["phase"] == "pre_production"
    assert task["status"] == "todo"
    task_id = task["id"]

    # List tasks
    r = client.get(f"/api/v1/projects/{pid}/tasks", headers=auth())
    assert r.status_code == 200
    assert len(r.json()) == 1

    # List with filter
    r = client.get(f"/api/v1/projects/{pid}/tasks?phase=pre_production", headers=auth())
    assert len(r.json()) == 1
    r = client.get(f"/api/v1/projects/{pid}/tasks?phase=post_production", headers=auth())
    assert len(r.json()) == 0

    # Update task
    r = client.patch(f"/api/v1/projects/{pid}/tasks/{task_id}", json={"status": "in_progress", "assignee": "Vishakha"}, headers=auth())
    assert r.status_code == 200
    assert r.json()["status"] == "in_progress"
    assert r.json()["assignee"] == "Vishakha"

    # Delete task
    r = client.delete(f"/api/v1/projects/{pid}/tasks/{task_id}", headers=auth())
    assert r.status_code == 204


# ───────── Dashboard ─────────

def test_dashboard(client, fresh_db):
    pid = _project(client)

    # Empty dashboard
    r = client.get(f"/api/v1/projects/{pid}/dashboard", headers=auth())
    assert r.status_code == 200
    dash = r.json()
    assert dash["shootDays"] == []
    assert dash["tasks"] == []
    assert dash["budgetSummary"] == {}

    # Add some data
    client.post(f"/api/v1/projects/{pid}/shoot-days", json={"date": "2025-03-01"}, headers=auth())
    client.post(f"/api/v1/projects/{pid}/tasks", json={"title": "Prep props"}, headers=auth())
    client.post(f"/api/v1/projects/{pid}/budget", json={"totalBudget": 100000}, headers=auth())

    r = client.get(f"/api/v1/projects/{pid}/dashboard", headers=auth())
    assert r.status_code == 200
    dash = r.json()
    assert len(dash["shootDays"]) == 1
    assert len(dash["tasks"]) == 1
    assert dash["budgetSummary"]["totalBudget"] == 100000
    assert dash["budgetSummary"]["currency"] == "INR"


# ───────── Access control ─────────

def test_budget_requires_auth(client, fresh_db):
    pid = _project(client)

    # Different user can't access another user's project budget
    other = auth("other@test.com")
    r = client.get(f"/api/v1/projects/{pid}/budget", headers=other)
    assert r.status_code in (403, 404)
