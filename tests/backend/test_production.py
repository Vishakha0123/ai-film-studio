"""Production: AI Script Breakdown, Script Revision Intelligence and Team Collaboration."""

from conftest import auth

from app.services import breakdown as bd

SCRIPT_V1 = """FADE IN:

INT. MEERA'S HOUSE - KITCHEN - DAY

Meera chops onions. Her phone buzzes on the counter.

MEERA
Not now, Amma.

ARJUN
(O.S.)
Meera! The bus is leaving!

EXT. BUS STAND - DAY

A crowd waits in the heat. Arjun holds two tickets and a suitcase.

ARJUN
We will miss it again.

MEERA
Then we take the next one.

INT. TEMPLE - EVENING

Meera lights a candle. Arjun watches from the door.

PRIEST
The gods are patient. Are you?
"""

# Scene 2 now happens at night in the rain, the temple scene is unchanged, a new scene at the station brings in RAVI.
SCRIPT_V2 = """FADE IN:

INT. MEERA'S HOUSE - KITCHEN - DAY

Meera chops onions. Her phone buzzes on the counter.

MEERA
Not now, Amma.

ARJUN
(O.S.)
Meera! The bus is leaving!

EXT. BUS STAND - NIGHT

Heavy rain. A crowd waits under one light. Arjun holds two tickets and a suitcase.

ARJUN
We will miss it again.

MEERA
Then we take the next one.

INT. TEMPLE - EVENING

Meera lights a candle. Arjun watches from the door.

PRIEST
The gods are patient. Are you?

EXT. RAILWAY STATION - NIGHT

RAVI runs along the platform with a letter.

RAVI
Meera! Wait!
"""


def _film(client, headers=None):
    """A planned film whose screenplay is SCRIPT_V1."""
    headers = headers or auth()
    p = client.post("/api/v1/projects", json={"genres": ["Drama"]}, headers=headers).json()
    client.post(f"/api/v1/projects/{p['id']}/brief", json={"prompt": "Two friends miss every bus", "genres": ["Drama"]}, headers=headers)
    client.post(f"/api/v1/projects/{p['id']}/plan", json={}, headers=headers)
    r = client.patch(f"/api/v1/projects/{p['id']}/memory", json={"screenplay": SCRIPT_V1}, headers=headers)
    assert r.status_code == 200
    return p["id"]


def _run_breakdown(client, pid, body=None, headers=None):
    job = client.post(f"/api/v1/projects/{pid}/breakdown", json=body or {}, headers=headers or auth())
    assert job.status_code == 202, job.text
    done = client.get(f"/api/v1/jobs/{job.json()['id']}", headers=headers or auth()).json()
    assert done["status"] == "completed", done
    return done


# ---------------------------------------------------------------- splitting and lists

def test_split_and_parse_headings():
    blocks = bd.split_scenes(SCRIPT_V1)
    assert [b.heading for b in blocks] == ["INT. MEERA'S HOUSE - KITCHEN - DAY", "EXT. BUS STAND - DAY", "INT. TEMPLE - EVENING"]
    assert bd.parse_heading("INT. MEERA'S HOUSE - KITCHEN - NIGHT") == ("INT", "MEERA'S HOUSE - KITCHEN", "NIGHT")
    assert bd.parse_heading("12 EXT./INT. CAR - MOVING - DAY") == ("INT/EXT", "CAR - MOVING", "DAY")
    assert bd.parse_heading("EXT BEACH") == ("EXT", "BEACH", "")
    assert bd.split_scenes("Just a story with no headings at all.") == []


def test_pages_are_measured_in_eighths():
    assert bd.pages_of("word " * 200) == 1.0
    assert bd.pages_of("word " * 25) == 0.125
    assert bd.pages_of("") == 0.125


def test_build_adds_up_the_lists():
    scenes = [bd.clean_scene({"characters": ["meera", "ARJUN (V.O.)"], "props": ["Phone", "phone"],
                              "requirements": [{"category": "stunt", "item": "Fall"}], "extras": "20 guests"}, 1,
                             bd.Block("INT. HOUSE - NIGHT", "INT. HOUSE - NIGHT\nword " + "word " * 199)),
              bd.clean_scene({"characters": ["MEERA"], "props": ["phone"]}, 2, bd.Block("EXT. ROAD - DAY", "EXT. ROAD - DAY\nx"))]
    data = bd.build(scenes, {"MEERA": "The lead"})
    assert [c["name"] for c in data["characters"]] == ["MEERA", "ARJUN"]
    assert data["characters"][0] == {"name": "MEERA", "description": "The lead", "scenes": [1, 2], "pages": 1.125}
    assert data["props"] == [{"name": "Phone", "scenes": [1, 2]}]
    assert {(r["category"], r["item"]) for r in data["requirements"]} == {("Stunts", "Fall"), ("Extras", "20 guests")}
    assert data["totals"]["nightScenes"] == 1 and data["totals"]["shootDays"] == 1 and data["totals"]["locations"] == 2


# ---------------------------------------------------------------- AI Script Breakdown

def test_breakdown_of_an_uploaded_screenplay(client):
    p = client.post("/api/v1/projects", json={}, headers=auth()).json()  # no film planned: just the script
    doc = client.post(f"/api/v1/projects/{p['id']}/documents", files={"file": ("bus.txt", SCRIPT_V1.encode(), "text/plain")},
                      headers=auth()).json()
    done = _run_breakdown(client, p["id"], {"source": "document", "documentId": doc["id"]})
    assert done["result"] == {"version": 1, "scenes": 3, "reused": 0}

    state = client.get(f"/api/v1/projects/{p['id']}/breakdown", headers=auth()).json()
    b = state["breakdown"]
    assert b["sourceName"] == "bus.txt" and b["version"] == 1 and b["stale"] is False and state["screenplayAvailable"] is False
    d = b["data"]
    assert [s["heading"] for s in d["scenes"]][1] == "EXT. BUS STAND - DAY"
    assert d["scenes"][0]["characters"] == ["MEERA", "ARJUN"]
    assert {c["name"] for c in d["characters"]} == {"MEERA", "ARJUN", "PRIEST"}
    assert [loc["name"] for loc in d["locations"]][0] in ("MEERA'S HOUSE - KITCHEN", "BUS STAND", "TEMPLE")
    assert {"phone", "suitcase", "candle"} <= {p["name"] for p in d["props"]}
    assert ("Extras", "Crowd") in {(r["category"], r["item"]) for r in d["requirements"]}
    assert d["totals"]["scenes"] == 3 and d["totals"]["interiors"] == 2 and d["totals"]["exteriors"] == 1


def test_breakdown_needs_a_script(client):
    p = client.post("/api/v1/projects", json={}, headers=auth()).json()
    r = client.post(f"/api/v1/projects/{p['id']}/breakdown", json={}, headers=auth())
    assert r.status_code == 409 and "no screenplay" in r.json()["detail"]
    r = client.post(f"/api/v1/projects/{p['id']}/breakdown", json={"source": "document"}, headers=auth())
    assert r.status_code == 422
    assert client.get(f"/api/v1/projects/{p['id']}/breakdown", headers=auth()).json()["breakdown"] is None


# ---------------------------------------------------------------- Script Revision Intelligence

def test_revision_finds_what_the_change_affects(client):
    pid = _film(client)
    _run_breakdown(client, pid)
    assert client.get(f"/api/v1/projects/{pid}/breakdown", headers=auth()).json()["breakdown"]["stale"] is False

    client.patch(f"/api/v1/projects/{pid}/memory", json={"screenplay": SCRIPT_V2}, headers=auth())
    assert client.get(f"/api/v1/projects/{pid}/breakdown", headers=auth()).json()["breakdown"]["stale"] is True

    done = _run_breakdown(client, pid)
    assert done["result"]["version"] == 2 and done["result"]["reused"] == 2  # kitchen + temple weren't asked again

    state = client.get(f"/api/v1/projects/{pid}/breakdown", headers=auth()).json()
    imp = state["breakdown"]["impact"]
    assert state["breakdown"]["stale"] is False and [v["version"] for v in state["versions"]] == [2, 1]
    assert imp["fromVersion"] == 1 and imp["toVersion"] == 2
    assert imp["scenes"]["added"] == [{"number": 4, "heading": "EXT. RAILWAY STATION - NIGHT"}]
    assert imp["scenes"]["removed"] == [] and imp["scenes"]["unchanged"] == 2
    [changed] = imp["scenes"]["changed"]
    assert changed["number"] == 2 and "Time: DAY → NIGHT" in changed["changes"]
    assert imp["characters"]["added"] == ["RAVI"]
    assert {a["name"] for a in imp["characters"]["affected"]} == {"ARJUN", "MEERA", "RAVI"}
    assert imp["locations"]["added"] == ["RAILWAY STATION"]
    assert "letter" in imp["props"]["added"]
    assert "Special effects: Rain" in imp["requirements"]["added"]
    assert imp["production"]["nightScenes"] == {"before": 1, "after": 3}  # evening counts as night
    assert any("RAILWAY STATION" in line for line in imp["budget"]) and any("RAVI" in line for line in imp["budget"])
    assert any("night scene" in line for line in imp["budget"])
    assert "Scene 2 moved from DAY to NIGHT." in imp["schedule"]
    assert imp["summary"].startswith("1 scene changed, 1 added.")

    old = client.get(f"/api/v1/projects/{pid}/breakdown?version=1", headers=auth()).json()["breakdown"]
    assert old["version"] == 1 and old["impact"] == {} and len(old["data"]["scenes"]) == 3


def test_removing_a_scene_frees_its_location_and_cast(client):
    pid = _film(client)
    _run_breakdown(client, pid)
    without_temple = SCRIPT_V1.split("INT. TEMPLE")[0]
    client.patch(f"/api/v1/projects/{pid}/memory", json={"screenplay": without_temple}, headers=auth())
    _run_breakdown(client, pid)
    imp = client.get(f"/api/v1/projects/{pid}/breakdown", headers=auth()).json()["breakdown"]["impact"]
    assert imp["scenes"]["removed"] == [{"number": 3, "heading": "INT. TEMPLE - EVENING"}]
    assert imp["characters"]["removed"] == ["PRIEST"] and imp["locations"]["removed"] == ["TEMPLE"]
    assert any("PRIEST no longer appears" in line for line in imp["budget"])
    assert any("TEMPLE" in line and "freed" in line for line in imp["schedule"])


# ---------------------------------------------------------------- Team Collaboration

OWNER, WRITER, VIEWER, DIRECTOR, STRANGER = (auth(e) for e in
    ("owner@studio.in", "writer@studio.in", "viewer@studio.in", "director@studio.in", "stranger@studio.in"))


def _join(client, pid, email, role, can_edit=True, by=OWNER):
    r = client.post(f"/api/v1/projects/{pid}/team", json={"email": email, "role": role, "canEdit": can_edit}, headers=by)
    assert r.status_code == 201, r.text
    invites = client.get("/api/v1/invitations", headers=auth(email)).json()
    inv = next(i for i in invites if i["projectId"] == pid)
    assert client.post(f"/api/v1/invitations/{inv['id']}/accept", headers=auth(email)).status_code == 200
    return r.json()["id"]


def test_team_members_work_on_the_same_film(client):
    pid = _film(client, OWNER)
    assert client.get(f"/api/v1/projects/{pid}", headers=WRITER).status_code == 404  # not invited yet

    r = client.post(f"/api/v1/projects/{pid}/team", json={"email": "Writer@Studio.in", "role": "writer"}, headers=OWNER)
    assert r.status_code == 201 and r.json()["status"] == "invited" and r.json()["email"] == "writer@studio.in"
    assert client.post(f"/api/v1/projects/{pid}/team", json={"email": "writer@studio.in"}, headers=OWNER).status_code == 409
    assert client.get(f"/api/v1/projects/{pid}", headers=WRITER).status_code == 404  # invited, not accepted

    [inv] = client.get("/api/v1/invitations", headers=WRITER).json()
    assert inv["projectId"] == pid and inv["role"] == "writer" and inv["invitedBy"] == "owner@studio.in"
    assert client.get("/api/v1/invitations", headers=STRANGER).json() == []
    assert client.post(f"/api/v1/invitations/{inv['id']}/accept", headers=STRANGER).status_code == 404
    assert client.post(f"/api/v1/invitations/{inv['id']}/accept", headers=WRITER).status_code == 200

    shared = client.get("/api/v1/projects", headers=WRITER).json()
    assert [(s["id"], s["role"], s["shared"], s["ownerEmail"]) for s in shared] == [(pid, "writer", True, "owner@studio.in")]
    own = client.get("/api/v1/projects", headers=OWNER).json()
    assert own[0]["role"] == "owner" and own[0]["shared"] is False

    proj = client.get(f"/api/v1/projects/{pid}", headers=WRITER).json()
    assert proj["access"] == {"role": "writer", "canEdit": True, "canManage": False, "isOwner": False}
    r = client.patch(f"/api/v1/projects/{pid}/memory", json={"screenplay": SCRIPT_V2}, headers=WRITER)
    assert r.status_code == 200 and r.json()["access"]["role"] == "writer"
    assert client.get(f"/api/v1/projects/{pid}", headers=OWNER).json()["memory"]["screenplay"] == SCRIPT_V2

    # the writer can break the script down; it's recorded as theirs
    _run_breakdown(client, pid, headers=WRITER)
    assert client.get(f"/api/v1/projects/{pid}/breakdown", headers=OWNER).json()["breakdown"]["createdBy"] == "writer@studio.in"

    # writers don't manage the team, and only the owner deletes the film
    assert client.post(f"/api/v1/projects/{pid}/team", json={"email": "x@y.in"}, headers=WRITER).status_code == 403
    assert client.delete(f"/api/v1/projects/{pid}", headers=WRITER).status_code == 403
    assert client.post("/api/v1/projects/bulk-delete", json={"ids": [pid]}, headers=WRITER).json()["notFound"] == [pid]


def test_view_only_members_and_strangers(client):
    pid = _film(client, OWNER)
    _join(client, pid, "viewer@studio.in", "editor", can_edit=False)
    assert client.get(f"/api/v1/projects/{pid}", headers=VIEWER).json()["access"]["canEdit"] is False
    assert client.get(f"/api/v1/projects/{pid}/breakdown", headers=VIEWER).status_code == 200
    r = client.patch(f"/api/v1/projects/{pid}/memory", json={"screenplay": SCRIPT_V2}, headers=VIEWER)
    assert r.status_code == 403 and "view" in r.json()["detail"]
    assert client.post(f"/api/v1/projects/{pid}/plan", json={}, headers=VIEWER).status_code == 403
    assert client.post(f"/api/v1/projects/{pid}/breakdown", json={}, headers=VIEWER).status_code == 403
    for path in (f"/api/v1/projects/{pid}", f"/api/v1/projects/{pid}/team", f"/api/v1/projects/{pid}/breakdown", f"/api/v1/projects/{pid}/film"):
        assert client.get(path, headers=STRANGER).status_code == 404


def test_directors_manage_the_team_and_members_can_leave(client):
    pid = _film(client, OWNER)
    director_id = _join(client, pid, "director@studio.in", "director")
    writer_id = _join(client, pid, "writer@studio.in", "writer", by=DIRECTOR)  # a director can invite

    team = client.get(f"/api/v1/projects/{pid}/team", headers=WRITER).json()
    assert team["ownerEmail"] == "owner@studio.in" and team["me"]["role"] == "writer" and "cinematographer" in team["roles"]
    assert [(m["email"], m["status"]) for m in team["members"]] == [("director@studio.in", "active"), ("writer@studio.in", "active")]

    r = client.patch(f"/api/v1/projects/{pid}/team/{writer_id}", json={"canEdit": False, "role": "cinematographer"}, headers=DIRECTOR)
    assert r.status_code == 200 and r.json()["role"] == "cinematographer" and r.json()["canEdit"] is False
    assert client.patch(f"/api/v1/projects/{pid}/team/{director_id}", json={"role": "producer"}, headers=DIRECTOR).status_code == 409
    assert client.patch(f"/api/v1/projects/{pid}/team/{writer_id}", json={"role": "boss"}, headers=OWNER).status_code == 422
    assert client.post(f"/api/v1/projects/{pid}/team", json={"email": "owner@studio.in"}, headers=OWNER).status_code == 409
    assert client.post(f"/api/v1/projects/{pid}/team", json={"email": "not-an-email"}, headers=OWNER).status_code == 422

    # the writer leaves; the owner removes the director
    assert client.delete(f"/api/v1/projects/{pid}/team/{writer_id}", headers=WRITER).status_code == 204
    assert client.get(f"/api/v1/projects/{pid}", headers=WRITER).status_code == 404
    assert client.delete(f"/api/v1/projects/{pid}/team/{director_id}", headers=OWNER).status_code == 204
    assert client.get("/api/v1/projects", headers=DIRECTOR).json() == []


def test_declining_and_deleting_cleans_up(client):
    pid = _film(client, OWNER)
    client.post(f"/api/v1/projects/{pid}/team", json={"email": "writer@studio.in", "role": "writer"}, headers=OWNER)
    [inv] = client.get("/api/v1/invitations", headers=WRITER).json()
    assert client.post(f"/api/v1/invitations/{inv['id']}/decline", headers=WRITER).status_code == 204
    assert client.get(f"/api/v1/projects/{pid}/team", headers=OWNER).json()["members"] == []

    _join(client, pid, "writer@studio.in", "writer")
    _run_breakdown(client, pid, headers=OWNER)
    assert client.delete(f"/api/v1/projects/{pid}", headers=OWNER).status_code == 204
    assert client.get("/api/v1/projects", headers=WRITER).json() == []
    assert client.get("/api/v1/invitations", headers=WRITER).json() == []


def test_a_scene_moved_to_night_is_changed_even_when_another_scene_is_cut(client):
    pid = _film(client)
    _run_breakdown(client, pid)
    v2 = (SCRIPT_V1.split("INT. TEMPLE")[0]
          .replace("EXT. BUS STAND - DAY\n\nA crowd waits in the heat.", "EXT. BUS STAND - NIGHT\n\nHeavy rain. A crowd waits."))
    client.patch(f"/api/v1/projects/{pid}/memory", json={"screenplay": v2}, headers=auth())
    _run_breakdown(client, pid)
    imp = client.get(f"/api/v1/projects/{pid}/breakdown", headers=auth()).json()["breakdown"]["impact"]
    assert [c["number"] for c in imp["scenes"]["changed"]] == [2]
    assert "Time: DAY → NIGHT" in imp["scenes"]["changed"][0]["changes"]
    assert imp["scenes"]["removed"] == [{"number": 3, "heading": "INT. TEMPLE - EVENING"}] and imp["scenes"]["added"] == []


def test_a_new_scene_in_place_of_a_cut_one_is_added_and_removed_not_changed(client):
    pid = _film(client)
    _run_breakdown(client, pid)
    station = "EXT. RAILWAY STATION - NIGHT\n\nRAVI runs along the platform with a letter.\n\nRAVI\nMeera! Wait!\n"
    client.patch(f"/api/v1/projects/{pid}/memory", json={"screenplay": SCRIPT_V1.split("INT. TEMPLE")[0] + station}, headers=auth())
    _run_breakdown(client, pid)
    imp = client.get(f"/api/v1/projects/{pid}/breakdown", headers=auth()).json()["breakdown"]["impact"]
    assert imp["scenes"]["changed"] == []
    assert imp["scenes"]["added"] == [{"number": 3, "heading": "EXT. RAILWAY STATION - NIGHT"}]
    assert imp["scenes"]["removed"] == [{"number": 3, "heading": "INT. TEMPLE - EVENING"}]
    assert imp["summary"].startswith("1 added, 1 removed.")


def test_a_scene_moved_to_another_place_with_the_same_people_is_changed(client):
    pid = _film(client)
    _run_breakdown(client, pid)
    moved = SCRIPT_V1.replace("INT. TEMPLE - EVENING", "EXT. TEMPLE TANK - EVENING")
    client.patch(f"/api/v1/projects/{pid}/memory", json={"screenplay": moved}, headers=auth())
    _run_breakdown(client, pid)
    imp = client.get(f"/api/v1/projects/{pid}/breakdown", headers=auth()).json()["breakdown"]["impact"]
    [changed] = imp["scenes"]["changed"]
    assert changed["number"] == 3 and "Location: TEMPLE → TEMPLE TANK" in changed["changes"]
