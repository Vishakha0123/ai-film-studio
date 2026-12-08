"""Who may open and change a film: its owner, and the team members the owner invited.

need="view"   → owner or any active member
need="edit"   → owner or a member with edit access
need="manage" → owner, or a director / producer with edit access (invite, change and remove members)
need="owner"  → only the owner (delete the film)

Someone with no access at all gets the same 404 as for a film that doesn't exist, so ids don't leak.
"""

from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.models import Project, ProjectMember

Need = Literal["view", "edit", "manage", "owner"]

# The departments a film team is made of (label shown in the studio)
ROLES: dict[str, str] = {
    "director": "Director",
    "producer": "Producer",
    "writer": "Writer",
    "cinematographer": "Cinematographer",
    "editor": "Editor",
    "assistant_director": "Assistant director",
    "production_manager": "Production manager",
    "art_director": "Art director",
    "costume": "Costume",
    "makeup": "Makeup",
    "sound": "Sound",
    "music": "Music",
    "vfx": "VFX",
    "actor": "Actor",
    "other": "Other",
}
MANAGER_ROLES = {"director", "producer"}
MAX_MEMBERS = 50


@dataclass
class Access:
    project: Project
    role: str            # "owner" or a member role
    can_edit: bool
    can_manage: bool
    is_owner: bool
    member: ProjectMember | None = None

    def out(self) -> dict:
        return {"role": self.role, "canEdit": self.can_edit, "canManage": self.can_manage, "isOwner": self.is_owner}


def active_membership(db: Session, project_id: str, user: CurrentUser) -> ProjectMember | None:
    return db.scalars(select(ProjectMember).where(ProjectMember.project_id == project_id,
                                                  ProjectMember.user_id == user.id,
                                                  ProjectMember.status == "active")).first()


def access_of(db: Session, project: Project, user: CurrentUser) -> Access | None:
    if project.user_id == user.id:
        return Access(project, "owner", True, True, True)
    m = active_membership(db, project.id, user)
    if m is None:
        return None
    return Access(project, m.role, bool(m.can_edit), bool(m.can_edit) and m.role in MANAGER_ROLES, False, m)


_DENIED = {
    "edit": "You can view this film but not change it. Ask the owner for edit access.",
    "manage": "Only the owner, or a director or producer with edit access, can change the team.",
    "owner": "Only the film's owner can do that.",
}


def project_access(db: Session, project_id: str, user: CurrentUser, need: Need = "view") -> Access:
    project = db.get(Project, project_id)
    acc = access_of(db, project, user) if project is not None else None
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Project not found")
    allowed = {"view": True, "edit": acc.can_edit, "manage": acc.can_manage, "owner": acc.is_owner}[need]
    if not allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=_DENIED[need])
    return acc


def shared_project_ids(db: Session, user: CurrentUser) -> list[str]:
    """Films other people own that this user is an active member of."""
    return list(db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id,
                                                                  ProjectMember.status == "active")).all())
