"""Production: AI Script Breakdown, Script Revision Intelligence, Team Collaboration, and AI-enhanced production features."""

import json
import logging
import re
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, get_current_user
from app.db import get_db
from app.models import AIJob, Project, ProductionBudget, ProjectMember, ScriptBreakdown, User
from app.providers import ProviderError, story_provider
from app.schemas import JobOut, Schema, UTCDateTime
from app.services import breakdown as bd
from app.services.access import MAX_MEMBERS, ROLES, project_access
from app.services.jobs import create_job

log = logging.getLogger("cineai.production")

router = APIRouter()

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------- schemas

class BreakdownRequest(Schema):
    source: Literal["screenplay", "document"] = "screenplay"
    document_id: str | None = None


class BreakdownVersion(Schema):
    version: int
    source: str
    source_name: str
    created_by: str
    created_at: UTCDateTime
    summary: str = ""
    scenes: int = 0


class BreakdownOut(Schema):
    version: int
    source: str
    source_name: str
    document_id: str | None = None
    created_by: str
    created_at: UTCDateTime
    data: dict
    impact: dict
    stale: bool = False


class BreakdownState(Schema):
    breakdown: BreakdownOut | None = None
    versions: list[BreakdownVersion] = []
    screenplay_available: bool = False
    job: JobOut | None = None   # a breakdown still being made


class MemberIn(Schema):
    email: str = Field(min_length=3, max_length=320)
    role: str = "other"
    can_edit: bool = True


class MemberUpdate(Schema):
    role: str | None = None
    can_edit: bool | None = None


class MemberOut(Schema):
    id: str
    email: str
    role: str
    can_edit: bool
    status: str
    invited_by: str
    created_at: UTCDateTime


class TeamOut(Schema):
    owner_email: str
    members: list[MemberOut]
    me: dict
    roles: dict[str, str]


class InvitationOut(Schema):
    id: str
    project_id: str
    project_title: str
    role: str
    can_edit: bool
    invited_by: str
    created_at: UTCDateTime


# ---------------------------------------------------------------- breakdown

def _breakdown_out(db: Session, project: Project, row: ScriptBreakdown) -> BreakdownOut:
    return BreakdownOut(version=row.version, source=row.source, source_name=row.source_name, document_id=row.document_id,
                        created_by=row.created_by, created_at=row.created_at, data=row.data, impact=row.impact or {},
                        stale=bd.is_stale(db, project, row))


def _running(db: Session, project_id: str) -> AIJob | None:
    return db.scalars(select(AIJob).where(AIJob.project_id == project_id, AIJob.task == "breakdown",
                                          AIJob.status.in_(("queued", "running"))).order_by(AIJob.created_at.desc())).first()


@router.get("/projects/{project_id}/breakdown", response_model=BreakdownState)
def get_breakdown(project_id: str, version: int | None = None, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(get_current_user)):
    """The latest breakdown (or ?version=n), every version with what changed, and whether the screenplay changed since."""
    project = project_access(db, project_id, user, "view").project
    rows = db.scalars(select(ScriptBreakdown).where(ScriptBreakdown.project_id == project.id)
                      .order_by(ScriptBreakdown.version.desc())).all()
    row = next((r for r in rows if r.version == version), None) if version else (rows[0] if rows else None)
    if version and row is None:
        raise HTTPException(404, detail="That breakdown version doesn't exist")
    _, text = bd.film_screenplay(db, project)
    job = _running(db, project.id)
    return BreakdownState(
        breakdown=_breakdown_out(db, project, row) if row else None,
        versions=[BreakdownVersion(version=r.version, source=r.source, source_name=r.source_name, created_by=r.created_by,
                                   created_at=r.created_at, summary=(r.impact or {}).get("summary", ""),
                                   scenes=(r.data.get("totals") or {}).get("scenes", 0)) for r in rows],
        screenplay_available=len(text.split()) >= 20,
        job=JobOut.model_validate(job) if job else None,
    )


@router.post("/projects/{project_id}/breakdown", response_model=JobOut, status_code=202)
def start_breakdown(project_id: str, body: BreakdownRequest, background: BackgroundTasks, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(get_current_user)):
    """Break down the film's screenplay or an attached screenplay file. Runs in the background; poll the job."""
    project = project_access(db, project_id, user, "edit").project
    if body.source == "document" and not body.document_id:
        raise HTTPException(422, detail="Choose the screenplay file to break down.")
    try:  # say what's missing now, rather than in a failed job
        bd.source_material(db, project, body.source, body.document_id)
    except bd.BreakdownError as e:
        raise HTTPException(409, detail=str(e)) from e
    if running := _running(db, project.id):
        return running
    return create_job(db, background, project_id=project.id, user_id=user.id, task="breakdown",
                      params=body.model_dump(by_alias=True, exclude_none=True))


# ---------------------------------------------------------------- AI: song analysis

class SongAnalysisRequest(Schema):
    """Optional overrides — the endpoint pulls defaults from the film."""
    language: str | None = None


@router.post("/projects/{project_id}/analyze-songs")
async def analyze_songs(project_id: str, body: SongAnalysisRequest | None = None,
                        db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Analyze the screenplay and recommend songs (count, titles, purposes, moods)."""
    project = project_access(db, project_id, user, "edit").project
    mem = project.memory or {}
    screenplay = (mem.get("screenplay") or {}).get("content", "")
    if len(screenplay.split()) < 20:
        raise HTTPException(409, detail="Write a screenplay first — the AI needs it to recommend songs.")

    provider = story_provider()
    try:
        result = await provider.analyze_songs(
            screenplay,
            title=mem.get("title") or project.title,
            genre=mem.get("genre") or project.genre or "drama",
            tone=mem.get("tone", ""),
            language=(body.language if body else None) or mem.get("language") or project.language or "Hindi",
        )
    except ProviderError as e:
        raise HTTPException(502, detail=str(e)) from e

    return result.data


# ---------------------------------------------------------------- AI: location suggestions

class LocationSuggestRequest(Schema):
    country: str = "India"
    state: str = ""
    city: str = ""


@router.post("/projects/{project_id}/suggest-locations")
async def suggest_locations(project_id: str, body: LocationSuggestRequest,
                            db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Suggest filming locations based on breakdown locations and user's region."""
    project = project_access(db, project_id, user, "edit").project

    # Get the latest breakdown
    row = db.scalars(
        select(ScriptBreakdown).where(ScriptBreakdown.project_id == project.id)
        .order_by(ScriptBreakdown.version.desc())
    ).first()
    if not row:
        raise HTTPException(409, detail="Run Script Breakdown first — the AI needs location data.")

    locations = (row.data.get("locations") or [])
    if not locations:
        raise HTTPException(409, detail="The breakdown has no locations to analyze.")

    mem = project.memory or {}
    provider = story_provider()
    try:
        result = await provider.suggest_locations(
            locations,
            country=body.country,
            state=body.state,
            city=body.city,
            genre=mem.get("genre") or project.genre or "drama",
            tone=mem.get("tone", ""),
        )
    except ProviderError as e:
        raise HTTPException(502, detail=str(e)) from e

    return result.data


# ---------------------------------------------------------------- AI: production plan

class ProductionPlanRequest(Schema):
    """Optional context for the production plan generator."""
    pass


@router.post("/projects/{project_id}/generate-production-plan")
async def generate_production_plan(project_id: str, body: ProductionPlanRequest | None = None,
                                   db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Generate AI production plan from screenplay, breakdown, and budget data."""
    project = project_access(db, project_id, user, "edit").project
    mem = project.memory or {}

    # Get breakdown data
    row = db.scalars(
        select(ScriptBreakdown).where(ScriptBreakdown.project_id == project.id)
        .order_by(ScriptBreakdown.version.desc())
    ).first()
    if not row:
        raise HTTPException(409, detail="Run Script Breakdown first — the AI needs it.")

    totals = row.data.get("totals", {})
    locations = row.data.get("locations", [])
    cast = row.data.get("cast", [])

    # Check for budget
    budget = db.scalars(
        select(ProductionBudget).where(ProductionBudget.project_id == project.id)
        .order_by(ProductionBudget.created_at.desc())
    ).first()
    budget_status = "No budget created yet"
    if budget:
        budget_status = f"Budget '{budget.name}' exists, status: {budget.status}, currency: {budget.currency}"

    provider = story_provider()
    from datetime import date
    try:
        result = await provider.generate_production_plan(
            title=mem.get("title") or project.title,
            genre=mem.get("genre") or project.genre or "drama",
            total_scenes=totals.get("scenes", 0),
            shooting_days=totals.get("shootDays", 20),
            cast_count=totals.get("cast", 0),
            location_count=totals.get("locations", 0),
            locations=json.dumps(locations[:30], default=str),
            cast=json.dumps(cast[:30], default=str),
            budget_status=budget_status,
            current_date=date.today().isoformat(),
        )
    except ProviderError as e:
        raise HTTPException(502, detail=str(e)) from e

    return _normalize_plan(result.data)


# ---------------------------------------------------------------- AI production plan — normalization

def _normalize_plan(data: dict) -> dict:
    """Normalize AI production plan response to match frontend AIProductionPlanResult types."""
    from datetime import date, timedelta

    today = date.today()

    def _shift_date(d_str: str) -> str:
        """Shift any past date forward so it's at least today."""
        try:
            d = date.fromisoformat(d_str)
            if d < today:
                return today.isoformat()
            return d_str
        except (ValueError, TypeError):
            return today.isoformat()

    # overview: string → {totalDuration, startDate, endDate, summary}
    ov = data.get("overview")
    if isinstance(ov, str):
        data["overview"] = {"totalDuration": "26 weeks", "startDate": today.isoformat(),
                            "endDate": (today + timedelta(weeks=26)).isoformat(), "summary": ov}
    elif isinstance(ov, dict):
        ov.setdefault("totalDuration", "26 weeks")
        ov.setdefault("startDate", today.isoformat())
        ov.setdefault("endDate", (today + timedelta(weeks=26)).isoformat())
        ov.setdefault("summary", "")
        ov["startDate"] = _shift_date(ov["startDate"])
        ov["endDate"] = _shift_date(ov["endDate"])

    # milestones: title → name, weekOffset → targetDate
    for m in data.get("milestones") or []:
        if "name" not in m and "title" in m:
            m["name"] = m.pop("title")
        if "targetDate" not in m:
            week_off = m.pop("weekOffset", 0)
            m["targetDate"] = (today + timedelta(weeks=max(0, week_off))).isoformat()
        m["targetDate"] = _shift_date(m["targetDate"])
        m.setdefault("dependencies", [])
        m.setdefault("status", "pending")

    # tasks: add assignee, dueDate
    for t in data.get("tasks") or []:
        t.setdefault("assignee", t.get("department", "TBD"))
        if "dueDate" not in t:
            days = t.pop("estimatedDays", 7)
            t["dueDate"] = (today + timedelta(days=max(0, days))).isoformat()
        t["dueDate"] = _shift_date(t["dueDate"])

    # shootSchedule: dayNumber → day, add date
    schedule = data.get("shootSchedule") or []
    for i, entry in enumerate(schedule):
        if "day" not in entry and "dayNumber" in entry:
            entry["day"] = entry.pop("dayNumber")
        elif "day" not in entry:
            entry["day"] = i + 1
        if "date" not in entry:
            entry["date"] = (today + timedelta(days=i)).isoformat()
        entry["date"] = _shift_date(entry["date"])

    # approvals: item → title, department → requiredFrom
    for a in data.get("approvals") or []:
        if "title" not in a and "item" in a:
            a["title"] = a.pop("item")
        if "requiredFrom" not in a and "department" in a:
            a["requiredFrom"] = a.pop("department")
        a.setdefault("description", "")
        if "deadline" not in a:
            req_by = a.pop("requiredBy", "")
            a["deadline"] = (today + timedelta(weeks=2)).isoformat() if not req_by else ""
        if a.get("deadline"):
            a["deadline"] = _shift_date(a["deadline"])
        a.setdefault("status", "pending")

    return data


# ---------------------------------------------------------------- team

def _member_out(m: ProjectMember) -> MemberOut:
    return MemberOut.model_validate(m)


def _check_role(role: str) -> str:
    role = (role or "other").strip().lower()
    if role not in ROLES:
        raise HTTPException(422, detail=f"Unknown role. Choose one of: {', '.join(ROLES.values())}")
    return role


@router.get("/projects/{project_id}/team", response_model=TeamOut)
def get_team(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    acc = project_access(db, project_id, user, "view")
    owner = db.get(User, acc.project.user_id)
    members = db.scalars(select(ProjectMember).where(ProjectMember.project_id == project_id)
                         .order_by(ProjectMember.created_at)).all()
    return TeamOut(owner_email=owner.email if owner else "", members=[_member_out(m) for m in members],
                   me={**acc.out(), "email": user.email}, roles=ROLES)


@router.post("/projects/{project_id}/team", response_model=MemberOut, status_code=201)
def invite_member(project_id: str, body: MemberIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Invite someone by the email they sign in with. They see the invitation in Projects after signing in."""
    acc = project_access(db, project_id, user, "manage")
    email = body.email.strip().lower()
    if not _EMAIL.match(email):
        raise HTTPException(422, detail="Enter a valid email address.")
    owner = db.get(User, acc.project.user_id)
    if owner and owner.email.lower() == email:
        raise HTTPException(409, detail="That's the film's owner — they already have full access.")
    if db.scalars(select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.email == email)).first():
        raise HTTPException(409, detail="That person is already on the team.")
    count = db.scalar(select(func.count()).select_from(ProjectMember).where(ProjectMember.project_id == project_id)) or 0
    if count >= MAX_MEMBERS:
        raise HTTPException(409, detail=f"A film can have up to {MAX_MEMBERS} team members.")
    m = ProjectMember(project_id=project_id, email=email, role=_check_role(body.role), can_edit=body.can_edit,
                      status="invited", invited_by=user.email)
    db.add(m)
    db.commit()
    return _member_out(m)


def _member(db: Session, project_id: str, member_id: str) -> ProjectMember:
    m = db.get(ProjectMember, member_id)
    if m is None or m.project_id != project_id:
        raise HTTPException(404, detail="Team member not found")
    return m


@router.patch("/projects/{project_id}/team/{member_id}", response_model=MemberOut)
def update_member(project_id: str, member_id: str, body: MemberUpdate, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(get_current_user)):
    acc = project_access(db, project_id, user, "manage")
    m = _member(db, project_id, member_id)
    if acc.member is not None and acc.member.id == m.id:
        raise HTTPException(409, detail="You can't change your own role or access. Ask the owner.")
    if body.role is not None:
        m.role = _check_role(body.role)
    if body.can_edit is not None:
        m.can_edit = body.can_edit
    db.commit()
    return _member_out(m)


@router.delete("/projects/{project_id}/team/{member_id}", status_code=204)
def remove_member(project_id: str, member_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Remove someone from the team (owner, director or producer), or leave a film yourself."""
    acc = project_access(db, project_id, user, "view")
    m = _member(db, project_id, member_id)
    leaving = m.user_id == user.id
    if not leaving and not acc.can_manage:
        raise HTTPException(403, detail="Only the owner, or a director or producer with edit access, can change the team.")
    db.delete(m)
    db.commit()


# ---------------------------------------------------------------- invitations (for the person invited)

def _my_invites(db: Session, user: CurrentUser):
    if not user.email:
        return []
    return db.execute(select(ProjectMember, Project.title).join(Project, ProjectMember.project_id == Project.id)
                      .where(ProjectMember.email == user.email.lower(), ProjectMember.status == "invited",
                             Project.user_id != user.id)
                      .order_by(ProjectMember.created_at.desc())).all()


@router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return [InvitationOut(id=m.id, project_id=m.project_id, project_title=title, role=m.role, can_edit=m.can_edit,
                          invited_by=m.invited_by, created_at=m.created_at) for m, title in _my_invites(db, user)]


def _invite(db: Session, invitation_id: str, user: CurrentUser) -> ProjectMember:
    m = db.get(ProjectMember, invitation_id)
    if m is None or m.status != "invited" or not user.email or m.email != user.email.lower():
        raise HTTPException(404, detail="Invitation not found")
    return m


@router.post("/invitations/{invitation_id}/accept", response_model=InvitationOut)
def accept_invitation(invitation_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    m = _invite(db, invitation_id, user)
    m.user_id, m.status = user.id, "active"
    db.commit()
    project = db.get(Project, m.project_id)
    return InvitationOut(id=m.id, project_id=m.project_id, project_title=project.title if project else "", role=m.role,
                         can_edit=m.can_edit, invited_by=m.invited_by, created_at=m.created_at)


@router.post("/invitations/{invitation_id}/decline", status_code=204)
def decline_invitation(invitation_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    db.delete(_invite(db, invitation_id, user))
    db.commit()
