"""REST API (report section 28). Every route checks that the caller owns the project or is on its team."""

import json
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Response, UploadFile, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.db import get_db
from app.models import AIJob, Asset, FilmProduction, Project, ProjectDocument, ProjectMember, ScriptBreakdown, UsageEvent, User, WorkflowStep
from app.schemas import (ApproveRequest, AssetListItem, AssetOut, Brief, CostEstimate, DocumentOut, EditRequest, FilmProject, Transcript,
                         BulkDeleteRequest, BulkDeleteResult, CharacterInput, MemoryPatch, GenerateRequest, JobOut, LanguageVersionOut, LanguageVersionRequest, Me, PlanRequest, Preferences, ProjectCreate, ProjectOut, ProjectSummary,
                         ProjectUpdate, RenderRequest, VoicePreviewRequest, ChatLog)
from app.providers import ProviderError, stt_provider, tts_provider
from app.services import storage
from app.services.documents import MAX_FILES_PER_PROJECT, DocumentError, validate_and_extract
from app.services.jobs import create_job, dispatch
from app.services.languages import LANGUAGES, is_supported
from app.services.access import Need, access_of, project_access, shared_project_ids
from app.services.pipeline import EDIT_DEPENDENTS, LOOK_FIELDS, estimate, mark_outdated, queue_portraits, validate_film
from app.services.portraits import real_images_available
from app.services import reference_portraits
from app.services.reference_portraits import reference_url
from app.services.voices import VOICES, preview_line

router = APIRouter()


def _own_project(db: Session, project_id: str, user: CurrentUser, need: Need = "edit") -> Project:
    """The film, if the caller may do this with it: its owner, or a team member (services.access).
    The caller's access is kept on the object so the reply tells the studio what they may do."""
    acc = project_access(db, project_id, user, need)
    acc.project.caller_access = acc.out()
    return acc.project


def _memory_with_assets(project: Project) -> dict | None:
    """Project memory with the latest ready asset URLs filled in (imageUrl, videoUrl, audio url)."""
    if not project.memory:
        return None
    # Re-match reference portraits on the way out, so films made before the files were added get them too
    mem = reference_portraits.assign(dict(project.memory))
    latest: dict[tuple[str, str], Asset] = {}
    for a in project.assets:
        if a.status != "ready":
            continue
        key = (a.type, a.ref)
        if key not in latest or a.version > latest[key].version:
            latest[key] = a
    mem["characters"] = [{**c,
                          **({"imageUrl": latest[("character_image", c["id"])].url} if ("character_image", c["id"]) in latest else {}),
                          **({"referenceImageUrl": url} if (url := reference_url(c.get("portraitRef", ""))) else {})}
                         for c in mem.get("characters", [])]
    shots = []
    for s in mem.get("shots", []):
        ref = str(s["number"])
        extra = {}
        if ("storyboard_image", ref) in latest:
            extra["imageUrl"] = latest[("storyboard_image", ref)].url
        if ("video_clip", ref) in latest:
            extra["videoUrl"] = latest[("video_clip", ref)].url
        shots.append({**s, **extra})
    mem["shots"] = shots
    return mem


def _project_out(project: Project, access: dict | None = None) -> ProjectOut:
    mem = _memory_with_assets(project)
    return ProjectOut(
        access=access or getattr(project, "caller_access", None) or {"role": "owner", "canEdit": True, "canManage": True, "isOwner": True},
        id=project.id, title=project.title, genre=project.genre, language=project.language, status=project.status,
        brief={k: v for k, v in (project.brief or {}).items() if k != "chat"},
        memory=FilmProject.model_validate(mem) if mem else None,
        chat=project.chat or (project.brief or {}).get("chat") or [],  # older films kept it in the brief
        assets=[AssetOut.model_validate(a) for a in project.assets if a.status in ("ready", "outdated")],
        created_at=project.created_at, updated_at=project.updated_at,
    )


def _me(db: Session, user: CurrentUser) -> Me:
    row = db.get(User, user.id)
    prefs = Preferences.model_validate((row.profile or {}).get("preferences", {})) if row else Preferences()
    return Me(id=user.id, email=user.email, preferences=prefs)


@router.get("/me", response_model=Me)
def me(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return _me(db, user)


@router.patch("/me", response_model=Me)
def update_me(body: Preferences, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    if body.voice not in VOICES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown voice '{body.voice}'.")
    row = db.get(User, user.id)
    row.profile = {**(row.profile or {}), "preferences": body.model_dump(by_alias=True)}
    db.commit()
    return _me(db, user)


@router.get("/me/export")
def export_my_data(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Everything we keep about the creator — account, settings and every film — as one JSON file."""
    projects = db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.created_at)).all()
    films = []
    for p in projects:
        out = _project_out(p).model_dump(mode="json", by_alias=True)
        out["documents"] = [{"filename": d.filename, "text": d.extracted_text}
                            for d in db.scalars(select(ProjectDocument).where(ProjectDocument.project_id == p.id)).all()]
        films.append(out)
    data = {"account": _me(db, user).model_dump(mode="json", by_alias=True), "films": films}
    return Response(content=json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="cinema-ai-export.json"'})


@router.delete("/me", status_code=204)
def delete_my_account(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Deletes the creator's films, files, usage history and settings. Signing in again starts a fresh account."""
    for p in db.scalars(select(Project).where(Project.user_id == user.id)).all():
        _remove_project(db, p)
    db.query(UsageEvent).filter(UsageEvent.user_id == user.id).delete()
    db.query(ProjectMember).filter(ProjectMember.user_id == user.id).delete()
    row = db.get(User, user.id)
    if row:
        db.delete(row)
    db.commit()


@router.post("/voice/preview")
async def preview_voice(body: VoicePreviewRequest, user: CurrentUser = Depends(get_current_user)):
    """A short line in the chosen voice, pace and language (WAV) so the creator can hear it before saving."""
    if body.voice not in VOICES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown voice '{body.voice}'.")
    try:
        res = await tts_provider().generate_voice(preview_line(body.language), language=body.language,
                                                  speaker=body.voice, pace=body.pace)
    except ProviderError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"The voice service didn't answer: {e}") from e
    return Response(content=res.data, media_type="audio/wav")


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user),
                   settings: Settings = Depends(get_settings)):
    count = db.scalar(select(func.count()).select_from(Project).where(Project.user_id == user.id)) or 0
    if count >= settings.MAX_PROJECTS_PER_USER:
        raise HTTPException(429, detail="Project limit reached")
    project = Project(user_id=user.id, title=body.title or "Untitled Film", genre=" / ".join(body.genres),
                      language=body.language, brief={"genres": body.genres, "language": body.language})
    db.add(project)
    db.commit()
    db.refresh(project)
    return _project_out(project)


def _summary(p: Project, role: str = "owner", owner_email: str = "") -> ProjectSummary:
    ready = [a for a in p.assets if a.status in ("ready", "outdated")]
    frames = sorted((a for a in ready if a.type == "storyboard_image"), key=lambda a: (a.ref, -a.version))
    return ProjectSummary(id=p.id, title=p.title, genre=p.genre, status=p.status, language=p.language or "en",
                          logline=(p.memory or {}).get("logline", ""), thumbnail_url=frames[0].url if frames else None,
                          asset_count=len(ready), created_at=p.created_at, updated_at=p.updated_at,
                          role=role, shared=role != "owner", owner_email=owner_email)


@router.get("/projects", response_model=list[ProjectSummary])
def list_projects(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Your films and the films you were invited to (newest change first)."""
    shared = shared_project_ids(db, user)
    rows = db.scalars(select(Project).where((Project.user_id == user.id) | Project.id.in_(shared))
                      .order_by(Project.updated_at.desc())).all()
    out = []
    for p in rows:
        if p.user_id == user.id:
            out.append(_summary(p))
        elif acc := access_of(db, p, user):
            owner = db.get(User, p.user_id)
            out.append(_summary(p, acc.role, owner.email if owner else ""))
    return out


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def rename_project(project_id: str, body: ProjectUpdate, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(get_current_user)):
    project = _own_project(db, project_id, user)
    project.title = body.title.strip()
    if project.memory:
        project.memory = {**project.memory, "title": project.title}
    db.commit()
    db.refresh(project)
    return _project_out(project)


def _remove_project(db: Session, project: Project) -> None:
    db.query(AIJob).filter(AIJob.project_id == project.id).delete()
    db.query(WorkflowStep).filter(WorkflowStep.project_id == project.id).delete()
    db.query(ProjectDocument).filter(ProjectDocument.project_id == project.id).delete()
    db.query(ProjectMember).filter(ProjectMember.project_id == project.id).delete()
    db.query(ScriptBreakdown).filter(ScriptBreakdown.project_id == project.id).delete()
    for prod in db.scalars(select(FilmProduction).where(FilmProduction.project_id == project.id)).all():
        db.delete(prod)  # its scenes and shots go with it
    db.delete(project)  # assets cascade


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    _remove_project(db, _own_project(db, project_id, user, "owner"))
    db.commit()


@router.post("/projects/bulk-delete", response_model=BulkDeleteResult)
def delete_projects(body: BulkDeleteRequest, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Delete several of your projects at once. Ids that aren't yours (or don't exist) are reported, not deleted."""
    ids = list(dict.fromkeys(body.ids))
    owned = db.scalars(select(Project).where(Project.id.in_(ids), Project.user_id == user.id)).all()
    for project in owned:
        _remove_project(db, project)
    db.commit()
    deleted = {p.id for p in owned}
    return BulkDeleteResult(deleted=[i for i in ids if i in deleted], not_found=[i for i in ids if i not in deleted])


@router.get("/assets", response_model=list[AssetListItem])
def list_assets(project_id: str | None = None, type: str | None = None, db: Session = Depends(get_db),
                user: CurrentUser = Depends(get_current_user)):
    q = (select(Asset, Project.title).join(Project, Asset.project_id == Project.id)
         .where((Project.user_id == user.id) | Project.id.in_(shared_project_ids(db, user)),
                Asset.status.in_(("ready", "outdated"))))
    if project_id:
        q = q.where(Asset.project_id == project_id)
    if type:
        q = q.where(Asset.type == type)
    rows = db.execute(q.order_by(Asset.created_at.desc())).all()
    return [AssetListItem(**AssetOut.model_validate(a).model_dump(), project_id=a.project_id, project_title=title,
                          created_at=a.created_at) for a, title in rows]


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return _project_out(_own_project(db, project_id, user, "view"))


@router.post("/projects/{project_id}/brief", response_model=ProjectOut)
def update_brief(project_id: str, body: Brief, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project = _own_project(db, project_id, user)
    project.brief = body.model_dump(by_alias=True)
    project.language = body.language
    if body.genres:
        project.genre = " / ".join(body.genres)
    db.commit()
    db.refresh(project)
    return _project_out(project)


@router.post("/projects/{project_id}/versions", response_model=LanguageVersionOut, status_code=202)
def create_language_version(project_id: str, body: LanguageVersionRequest, background: BackgroundTasks,
                            db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user),
                            settings: Settings = Depends(get_settings)):
    """Same film, another language — without the creator retyping the idea. Keeps the original."""
    source = _own_project(db, project_id, user, "view")
    if not is_supported(body.language):
        raise HTTPException(400, detail=f"Unsupported language. Choose one of: {', '.join(LANGUAGES)}")
    if body.language == source.language:
        raise HTTPException(400, detail="The film is already in that language.")
    if not source.memory:
        raise HTTPException(409, detail="Plan the film first — then it can be made in another language.")
    count = db.scalar(select(func.count()).select_from(Project).where(Project.user_id == user.id)) or 0
    if count >= settings.MAX_PROJECTS_PER_USER:
        raise HTTPException(429, detail="Project limit reached")
    version = Project(user_id=user.id, title=source.title, genre=source.genre, language=body.language,
                      brief={**{k: v for k, v in (source.brief or {}).items() if k != "chat"},
                             "language": body.language, "versionOf": source.id})
    db.add(version)
    db.flush()
    for d in db.scalars(select(ProjectDocument).where(ProjectDocument.project_id == source.id)).all():
        db.add(ProjectDocument(project_id=version.id, filename=d.filename, type=d.type, content_type=d.content_type,
                               size=d.size, file_url=d.file_url, extracted_text=d.extracted_text,
                               source_reference=d.source_reference))
    db.commit()
    job = create_job(db, background, project_id=version.id, user_id=user.id, task="translate",
                     params={"sourceProjectId": source.id, "language": body.language})
    db.refresh(version)
    return LanguageVersionOut(project=_project_out(version), job=JobOut.model_validate(job))


def _planned(db: Session, project_id: str, user: CurrentUser) -> Project:
    project = _own_project(db, project_id, user)
    if not project.memory:
        raise HTTPException(409, detail="Plan the film first — then you can change its characters.")
    return project


@router.patch("/projects/{project_id}/memory", response_model=ProjectOut)
def patch_memory(project_id: str, body: MemoryPatch, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(get_current_user)):
    """Save the creator's own edits (a dialogue line, a shot's camera, the visual style…) without the AI.

    Pictures that no longer match are marked outdated: a changed shot only its own frame, a new visual
    style every picture.
    """
    project = _planned(db, project_id, user)
    changes = body.model_dump(by_alias=True, exclude_none=True)
    if not changes:
        raise HTTPException(422, detail="Nothing to change.")
    before = project.memory
    try:
        project.memory = validate_film({**before, **changes})
    except ValueError as e:
        raise HTTPException(422, detail=f"That change doesn't fit the film's format: {e}") from e
    for key in changes:
        if key == "shots":
            old = {str(s.get("number")): s for s in before.get("shots", [])}
            changed = [str(s["number"]) for s in project.memory["shots"]
                       if {k: v for k, v in old.get(str(s["number"]), {}).items() if k not in ("imageUrl", "videoUrl")}
                       != {k: v for k, v in s.items() if k not in ("imageUrl", "videoUrl")}]
            if changed:
                mark_outdated(db, project.id, ["storyboard_image", "video_clip"], changed)
                mark_outdated(db, project.id, ["render"])
        elif before.get(key) != project.memory.get(key):
            mark_outdated(db, project.id, EDIT_DEPENDENTS.get(key, []))
    db.commit()
    db.refresh(project)
    return _project_out(project)


@router.post("/projects/{project_id}/characters", response_model=ProjectOut, status_code=201)
def add_character(project_id: str, body: CharacterInput, background: BackgroundTasks, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(get_current_user)):
    """Add a character written by the creator. (To have the AI write one, use the characters edit job.)"""
    project = _planned(db, project_id, user)
    if not (body.name or "").strip():
        raise HTTPException(422, detail="Give the character a name.")
    chars = list(project.memory.get("characters", []))
    next_id = str(max([int(c["id"]) for c in chars if str(c.get("id", "")).isdigit()] + [0]) + 1)
    chars.append({"id": next_id, **{k: (v or "").strip() for k, v in body.model_dump().items() if v is not None}})
    project.memory = validate_film({**project.memory, "characters": chars})
    db.commit()
    if job := queue_portraits(db, project, [next_id]):  # their photo portrait, made in the background
        dispatch(background, job)
    db.refresh(project)
    return _project_out(project)


@router.patch("/projects/{project_id}/characters/{character_id}", response_model=ProjectOut)
def update_character(project_id: str, character_id: str, body: CharacterInput, background: BackgroundTasks, db: Session = Depends(get_db),
                     user: CurrentUser = Depends(get_current_user)):
    project = _planned(db, project_id, user)
    chars = list(project.memory.get("characters", []))
    idx = next((i for i, c in enumerate(chars) if str(c.get("id")) == character_id), None)
    if idx is None:
        raise HTTPException(404, detail="Character not found")
    changes = {k: v.strip() for k, v in body.model_dump().items() if v is not None}
    if "name" in changes and not changes["name"]:
        raise HTTPException(422, detail="A character needs a name.")
    # A new look, age or gender means the portrait (and frames it appears in) no longer match
    looks_changed = any(k in changes and changes[k] != chars[idx].get(k, "") for k in LOOK_FIELDS if k != "name")
    language_changed = "language" in changes and changes["language"] != chars[idx].get("language", "")
    chars[idx] = {**chars[idx], **changes}
    project.memory = validate_film({**project.memory, "characters": chars})
    if looks_changed:
        mark_outdated(db, project.id, ["character_image"], [character_id])
    db.commit()
    if looks_changed and (job := queue_portraits(db, project, [character_id])):  # a new photo to match
        dispatch(background, job)
    if language_changed and next((c for c in project.memory["characters"] if str(c.get("id")) == character_id), {}).get("language"):
        # their existing lines are rewritten in the language they now speak (subtitles keep the old text)
        create_job(db, background, project_id=project.id, user_id=user.id, task="family_lines")
    db.refresh(project)
    return _project_out(project)


@router.delete("/projects/{project_id}/characters/{character_id}", response_model=ProjectOut)
def remove_character(project_id: str, character_id: str, db: Session = Depends(get_db),
                     user: CurrentUser = Depends(get_current_user)):
    project = _planned(db, project_id, user)
    chars = [c for c in project.memory.get("characters", []) if str(c.get("id")) != character_id]
    if len(chars) == len(project.memory.get("characters", [])):
        raise HTTPException(404, detail="Character not found")
    project.memory = validate_film({**project.memory, "characters": chars})
    mark_outdated(db, project.id, ["character_image"], [character_id])
    db.commit()
    db.refresh(project)
    return _project_out(project)


@router.post("/projects/{project_id}/dialogue/languages", response_model=JobOut, status_code=202)
def fix_dialogue_languages(project_id: str, background: BackgroundTasks, db: Session = Depends(get_db),
                           user: CurrentUser = Depends(get_current_user)):
    """Put every line into the language its speaker speaks (and subtitle lines in other languages)."""
    project = _planned(db, project_id, user)
    return create_job(db, background, project_id=project.id, user_id=user.id, task="family_lines")


@router.post("/projects/{project_id}/plan", response_model=JobOut, status_code=202)
def plan(project_id: str, body: PlanRequest, background: BackgroundTasks, db: Session = Depends(get_db),
         user: CurrentUser = Depends(get_current_user), idempotency_key: str | None = Header(default=None)):
    project = _own_project(db, project_id, user)
    return create_job(db, background, project_id=project.id, user_id=user.id, task="plan",
                      params=body.model_dump(exclude_none=True), idempotency_key=idempotency_key)


def _edit(action: str):
    def handler(project_id: str, body: EditRequest, background: BackgroundTasks, db: Session = Depends(get_db),
                user: CurrentUser = Depends(get_current_user), idempotency_key: str | None = Header(default=None)):
        project = _own_project(db, project_id, user)
        if body.language and not is_supported(body.language):
            raise HTTPException(422, detail=f"Unsupported language: {body.language}")
        instruction = body.instruction or {"continue": "Continue it naturally.", "complete": "Fill in anything missing.",
                                           "improve": "Improve the writing, emotion and pacing."}.get(action, "")
        return create_job(db, background, project_id=project.id, user_id=user.id, task="edit",
                          params={"target": body.target, "instruction": instruction, "action": action,
                                  **({"passage": body.passage} if body.passage else {}),
                                  **({"item": body.item} if body.item else {}),
                                  **({"language": body.language} if body.language else {})},
                          idempotency_key=idempotency_key)
    handler.__name__ = f"edit_{action}"
    return handler


for _action in ("continue", "complete", "improve", "transform"):
    router.add_api_route(f"/projects/{{project_id}}/{_action}", _edit(_action), methods=["POST"],
                         response_model=JobOut, status_code=202)


@router.post("/projects/{project_id}/approve")
def approve(project_id: str, body: ApproveRequest, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project = _own_project(db, project_id, user)
    prev = db.scalar(select(func.max(WorkflowStep.version)).where(WorkflowStep.project_id == project.id,
                                                                    WorkflowStep.step_type == body.step)) or 0
    step = WorkflowStep(project_id=project.id, step_type=body.step, status="approved" if body.approved else "rejected",
                        note=body.note, version=prev + 1)
    db.add(step)
    db.commit()
    return {"step": step.step_type, "status": step.status, "version": step.version}


@router.get("/projects/{project_id}/estimate", response_model=CostEstimate)
def cost_estimate(project_id: str, quality: str = "draft", db: Session = Depends(get_db),
                  user: CurrentUser = Depends(get_current_user)):
    project = _own_project(db, project_id, user, "view")
    return CostEstimate.model_validate(estimate(project.memory or {}, "final" if quality == "final" else "draft"))


@router.post("/projects/{project_id}/generate", response_model=JobOut, status_code=202)
def generate(project_id: str, body: GenerateRequest, background: BackgroundTasks, db: Session = Depends(get_db),
             user: CurrentUser = Depends(get_current_user), idempotency_key: str | None = Header(default=None)):
    project = _own_project(db, project_id, user)
    if not (project.memory or {}).get("shots"):
        raise HTTPException(409, detail="Plan the film before generating the teaser")
    est = estimate(project.memory, body.quality)
    if est["requiresConfirmation"] and not body.confirm_cost:
        raise HTTPException(402, detail=f"Estimated cost ${est['estimatedCost']:.2f} needs confirmation")
    return create_job(db, background, project_id=project.id, user_id=user.id, task="generate",
                      params={"quality": body.quality}, idempotency_key=idempotency_key)


@router.post("/projects/{project_id}/render", response_model=JobOut, status_code=202)
def render(project_id: str, body: RenderRequest, background: BackgroundTasks, db: Session = Depends(get_db),
           user: CurrentUser = Depends(get_current_user), idempotency_key: str | None = Header(default=None)):
    project = _own_project(db, project_id, user)
    return create_job(db, background, project_id=project.id, user_id=user.id, task="render",
                      params=body.model_dump(by_alias=True), idempotency_key=idempotency_key)


@router.post("/assets/{asset_id}/regenerate", response_model=JobOut, status_code=202)
def regenerate(asset_id: str, background: BackgroundTasks, db: Session = Depends(get_db),
               user: CurrentUser = Depends(get_current_user)):
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(404, detail="Asset not found")
    project = _own_project(db, asset.project_id, user)
    return create_job(db, background, project_id=project.id, user_id=user.id, task="regenerate",
                      params={"asset_id": asset.id})


class PortraitRequest(BaseModel):
    characterIds: list[str] | None = None


@router.post("/projects/{project_id}/portraits", response_model=JobOut, status_code=202)
def make_portraits(project_id: str, body: PortraitRequest, background: BackgroundTasks, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(get_current_user)):
    """Photorealistic portraits: the listed characters (a new photo each), or everyone without one."""
    project = _planned(db, project_id, user)
    if not real_images_available():
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Real photo portraits need an image model. In backend/.env set "
                            "IMAGE_PROVIDER=openai and OPENAI_API_KEY=…, then restart the backend.")
    ids = [c["id"] for c in project.memory.get("characters", []) if not body.characterIds or c["id"] in body.characterIds]
    if body.characterIds and not ids:
        raise HTTPException(404, detail="Character not found")
    return create_job(db, background, project_id=project.id, user_id=user.id, task="portraits",
                      params={"characterIds": body.characterIds} if body.characterIds else {})


CHAT_KEEP = 150  # newest messages kept per project


@router.put("/projects/{project_id}/chat", status_code=204)
def save_chat(project_id: str, body: ChatLog, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Keeps the AI Director conversation with the film, so refreshing the page doesn't lose it."""
    project = _own_project(db, project_id, user)
    lines = [m.model_dump(by_alias=True, exclude_defaults=True) for m in body.messages][-CHAT_KEEP:]
    project.chat = lines  # only the chat — never touches the brief (the film idea)
    db.commit()


@router.get("/projects/{project_id}/jobs", response_model=list[JobOut])
def project_jobs(project_id: str, active: bool = False, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(get_current_user)):
    """The film's jobs, newest first (active=true: only ones still queued or running) — lets a refreshed page pick up where it was."""
    _own_project(db, project_id, user, "view")
    q = select(AIJob).where(AIJob.project_id == project_id, AIJob.user_id == user.id)
    if active:
        q = q.where(AIJob.status.in_(("queued", "running")))
    return db.scalars(q.order_by(AIJob.created_at.desc()).limit(20)).all()


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    job = db.get(AIJob, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(404, detail="Job not found")
    return job


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    job = db.get(AIJob, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(404, detail="Job not found")
    if job.status in ("queued", "running"):
        job.status = "cancelled"
        db.commit()
    return job


@router.post("/webhooks/providers/{provider}", status_code=202)
def provider_webhook(provider: str):
    """Reserved for provider completion callbacks. Jobs currently poll providers directly."""
    return {"received": provider}


# ---------- Attached source material (report section 20) ----------

def _doc_out(d: ProjectDocument) -> DocumentOut:
    return DocumentOut(id=d.id, filename=d.filename, type=d.type, size=d.size, file_url=d.file_url,
                       source_reference=d.source_reference, preview=d.extracted_text[:280], created_at=d.created_at)


@router.post("/projects/{project_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(project_id: str, file: UploadFile = File(...), db: Session = Depends(get_db),
                          user: CurrentUser = Depends(get_current_user)):
    project = _own_project(db, project_id, user)
    count = db.scalar(select(func.count()).select_from(ProjectDocument).where(ProjectDocument.project_id == project.id)) or 0
    if count >= MAX_FILES_PER_PROJECT:
        raise HTTPException(409, detail=f"A project can have up to {MAX_FILES_PER_PROJECT} attached files")
    data = await file.read(10 * 1024 * 1024 + 1)
    name = (file.filename or "attachment").replace("/", "_").replace("\\", "_")[-200:]
    try:
        kind, text, ref = validate_and_extract(name, data)
    except DocumentError as e:
        raise HTTPException(422, detail=str(e))
    doc = ProjectDocument(project_id=project.id, filename=name, type=kind, content_type=file.content_type or "",
                          size=len(data), extracted_text=text, source_reference=ref)
    db.add(doc)
    db.flush()
    doc.file_url = await storage.save_bytes(f"projects/{project.id}/documents/{doc.id}-{name}", data, file.content_type)
    db.commit()
    return _doc_out(doc)


@router.get("/projects/{project_id}/documents", response_model=list[DocumentOut])
def list_documents(project_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    project = _own_project(db, project_id, user, "view")
    rows = db.scalars(select(ProjectDocument).where(ProjectDocument.project_id == project.id)
                      .order_by(ProjectDocument.created_at)).all()
    return [_doc_out(d) for d in rows]


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    doc = db.get(ProjectDocument, document_id)
    if doc is None:
        raise HTTPException(404, detail="Document not found")
    _own_project(db, doc.project_id, user)
    db.delete(doc)
    db.commit()


# ---------- Voice input ----------

@router.post("/transcribe", response_model=Transcript)
async def transcribe(audio: UploadFile = File(...), language: str = Form("en"),
                     user: CurrentUser = Depends(get_current_user), settings: Settings = Depends(get_settings)):
    if settings.STT_PROVIDER == "mock":
        raise HTTPException(501, detail="Voice transcription isn't connected on the server (STT_PROVIDER=mock)")
    data = await audio.read(10 * 1024 * 1024 + 1)
    if not data or len(data) > 10 * 1024 * 1024:
        raise HTTPException(422, detail="Recordings can be up to 10 MB (about 30 seconds works best)")
    try:
        res = await stt_provider().transcribe(data, filename=audio.filename or "voice.webm", language=language)
    except ProviderError as e:
        raise HTTPException(502, detail=f"Transcription failed: {e}")
    return Transcript(text=res.data, provider=res.provider)


@router.get("/projects/{project_id}/script")
def download_film_script(project_id: str, format: Literal["txt", "pdf"] = "txt",
                         part: Literal["story", "screenplay", "lyrics"] | None = None, db: Session = Depends(get_db),
                         user: CurrentUser = Depends(get_current_user)):
    """The film's script — story, characters, screenplay, dialogue, scenes and songs — as a text file or a PDF.
    Works for every film, a 1-minute short included. ?part= gives just the story, the screenplay or the songs."""
    from app.services.short_script import PART_KINDS, download_headers, has_script, only_part, short_script_pdf, short_script_text
    project = _own_project(db, project_id, user, "view")
    memory = project.memory or {}
    if part:
        memory = only_part(memory, part)
    if not has_script(memory):
        raise HTTPException(409, detail="This film has no script yet — describe your idea to the AI Director first.")
    title = project.title or (project.memory or {}).get("title") or "Untitled"
    headers = download_headers(title, format, PART_KINDS[part] if part else "script")
    if format == "pdf":
        return Response(short_script_pdf(memory, title), media_type="application/pdf", headers=headers)
    return PlainTextResponse(short_script_text(memory, title), headers=headers)
