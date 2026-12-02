import secrets

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import schemas as S
from .auth import (
    check_password, coordinator, current_user, hash_password, make_token, trusted, verified_volunteer,
)
from .db import (
    ROOT, SQLITE, Alert, Assignment, HelpRequest, Incident, Resource, Shelter, Task, User,
    create_tables, get_db, now, row,
)
from .logic import match, priority
from .ratelimit import (
    FAILED_SIGN_INS_PER_ACCOUNT, FAILED_SIGN_INS_PER_VISITOR, HELP_REQUESTS_PER_VISITOR, client_address, take,
)

# Statuses that occupy one of a task's volunteer places.
HOLDING = ("assigned", "accepted", "completed")

create_tables()
app = FastAPI(title="ReliefHub API", docs_url="/api/docs", openapi_url="/api/openapi.json")


def fetch(db: Session, model, item_id: int):
    item = db.get(model, item_id)
    if not item:
        raise HTTPException(404, f"{model.__name__} not found")
    return item


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))  # fails if the database cannot actually be reached
    return {"ok": True, "storage": "sqlite" if SQLITE else "postgres"}


# ---------------------------------------------------------------- accounts

@app.post("/api/auth/register", status_code=201)
def register(body: S.Register, db: Session = Depends(get_db)):
    # Role and verification are never taken from the request: sign-up only creates unverified volunteers.
    user = User(**body.model_dump(exclude={"password"}), password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "That email is already registered")
    return {"token": make_token(user), "user": row(user)}


@app.post("/api/auth/login")
def login(body: S.Login, request: Request, db: Session = Depends(get_db)):
    # Counted before the password is checked and given back on success, so only failures add up.
    visitor, refusal = client_address(request), "Too many failed sign-ins."
    counted = [
        take(db, f"sign-in {visitor} {body.email}", FAILED_SIGN_INS_PER_ACCOUNT, refusal),
        take(db, f"sign-in {visitor}", FAILED_SIGN_INS_PER_VISITOR, refusal),
    ]
    user = db.scalar(select(User).where(User.email == body.email))
    if not user or not check_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    for hit in counted:
        db.delete(hit)
    db.commit()
    return {"token": make_token(user), "user": row(user)}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)):
    return row(user)


@app.put("/api/auth/me")
def edit_me(body: S.Profile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    for key, value in body.model_dump().items():
        setattr(user, key, value)
    db.commit()
    return row(user)


# ---------------------------------------------------------------- help requests

def request_dict(item: HelpRequest) -> dict:
    hours = (now() - item.created_at).total_seconds() / 3600
    return row(item) | {
        "priority": priority(item.urgency, item.category, item.people, item.vulnerable, hours)
    }


@app.post("/api/requests", status_code=201)
def ask_for_help(body: S.HelpRequestIn, request: Request, db: Session = Depends(get_db)):
    take(db, f"help {client_address(request)}", HELP_REQUESTS_PER_VISITOR,
         "Too many requests from your network. If anyone is in danger, call 112 now.")
    item = HelpRequest(**body.model_dump(), code=secrets.token_hex(5).upper())
    db.add(item)
    db.commit()
    return {"code": item.code, "status": item.status}


@app.get("/api/requests/track/{code}")
def track(code: str, db: Session = Depends(get_db)):
    item = db.scalar(select(HelpRequest).where(HelpRequest.code == code.strip().upper()))
    if not item:
        raise HTTPException(404, "No request has that code")
    # Public: no name, phone or location.
    data = row(item)
    return {key: data[key] for key in ("code", "status", "category", "urgency", "created_at")}


@app.get("/api/requests", dependencies=[Depends(coordinator)])
def list_requests(db: Session = Depends(get_db)):
    items = [request_dict(item) for item in db.scalars(select(HelpRequest))]
    done = ("resolved", "cancelled")
    return sorted(items, key=lambda r: (r["status"] in done, r["status"] != "open", -r["priority"]))


@app.patch("/api/requests/{item_id}", dependencies=[Depends(coordinator)])
def set_request_status(item_id: int, body: S.RequestStatus, db: Session = Depends(get_db)):
    item = fetch(db, HelpRequest, item_id)
    item.status = body.status
    db.commit()
    return request_dict(item)


# ---------------------------------------------------------------- tasks and assignments

def contact_of(task: Task) -> dict | None:
    if not task.request:
        return None
    return {"name": task.request.name, "phone": task.request.phone}


def workloads(db: Session) -> dict[int, int]:
    """Active (not yet finished) assignments per volunteer."""
    query = (
        select(Assignment.user_id, func.count())
        .join(Task)
        .where(Task.status == "open", Assignment.status.in_(("assigned", "accepted")))
        .group_by(Assignment.user_id)
    )
    return dict(db.execute(query).all())


def task_dict(task: Task, user: User, workload: int = 0) -> dict:
    data = row(task) | {
        "filled": sum(a.status in HOLDING for a in task.assignments),
        "incident": task.incident.title if task.incident else None,
    }
    if user.role == "coordinator":
        data["contact"] = contact_of(task)
        data["assignments"] = [
            {"id": a.id, "user_id": a.user_id, "name": a.user.name, "phone": a.user.phone, "status": a.status}
            for a in task.assignments
        ]
        return data

    mine = next((a for a in task.assignments if a.user_id == user.id), None)
    data["mine"] = {"id": mine.id, "status": mine.status} if mine else None
    data["match"] = match(user, task, workload)
    # Requester details: only for volunteers who committed to the task, and only while it is open.
    committed = mine and mine.status == "accepted" and task.status == "open"
    data["contact"] = contact_of(task) if committed else None
    return data


@app.get("/api/tasks")
def list_tasks(user: User = Depends(trusted), db: Session = Depends(get_db)):
    tasks = db.scalars(select(Task).order_by(Task.id.desc())).all()
    if user.role == "coordinator":
        return [task_dict(t, user) for t in tasks]

    load = workloads(db).get(user.id, 0)
    visible = []
    for task in tasks:
        data = task_dict(task, user, load)
        has_room = task.status == "open" and data["filled"] < task.needed
        if has_room or (data["mine"] and data["mine"]["status"] != "declined"):
            visible.append(data)
    return sorted(visible, key=lambda t: -t["match"]["score"])


@app.post("/api/tasks", status_code=201)
def create_task(body: S.TaskIn, user: User = Depends(coordinator), db: Session = Depends(get_db)):
    if body.incident_id is not None:
        fetch(db, Incident, body.incident_id)
    if body.request_id is not None:
        fetch(db, HelpRequest, body.request_id).status = "in_progress"
    task = Task(**body.model_dump())
    db.add(task)
    db.commit()
    return task_dict(task, user)


@app.patch("/api/tasks/{task_id}")
def close_task(
    task_id: int, body: S.TaskStatus, user: User = Depends(coordinator), db: Session = Depends(get_db)
):
    task = fetch(db, Task, task_id)
    # Claim the row before reading its volunteers, so nobody can join or close it in between.
    claimed = db.execute(update(Task).where(Task.id == task_id, Task.status == "open").values(status=body.status))
    if not claimed.rowcount:
        raise HTTPException(409, "This task is already closed")
    if body.status == "completed":
        for a in task.assignments:
            if a.status == "accepted":
                a.status = "completed"

    if task.request:
        db.flush()
        still_open = db.scalar(
            select(func.count(Task.id)).where(Task.request_id == task.request_id, Task.status == "open")
        )
        if not still_open:
            task.request.status = "resolved" if body.status == "completed" else "open"
    db.commit()
    return task_dict(task, user)


def place_volunteer(db: Session, task_id: int, user_id: int, status: str) -> None:
    # Write before counting: concurrent callers queue on this lock, so a task cannot be overfilled.
    locked = db.execute(update(Task).where(Task.id == task_id, Task.status == "open").values(status="open"))
    if not locked.rowcount:
        raise HTTPException(409, "This task is not open")

    existing = db.scalar(
        select(Assignment).where(Assignment.task_id == task_id, Assignment.user_id == user_id)
    )
    if existing and existing.status in HOLDING:
        raise HTTPException(409, "Already on this task")
    filled = db.scalar(
        select(func.count(Assignment.id)).where(
            Assignment.task_id == task_id, Assignment.status.in_(HOLDING)
        )
    )
    if filled >= db.get(Task, task_id).needed:
        raise HTTPException(409, "This task already has enough volunteers")

    if existing:
        existing.status = status
    else:
        db.add(Assignment(task_id=task_id, user_id=user_id, status=status))
    db.commit()


@app.post("/api/tasks/{task_id}/join", status_code=204)
def join_task(task_id: int, user: User = Depends(verified_volunteer), db: Session = Depends(get_db)):
    place_volunteer(db, task_id, user.id, "accepted")


@app.post("/api/tasks/{task_id}/assign", status_code=204, dependencies=[Depends(coordinator)])
def assign_volunteer(task_id: int, body: S.AssignIn, db: Session = Depends(get_db)):
    volunteer = fetch(db, User, body.user_id)
    if volunteer.role != "volunteer" or not volunteer.verified:
        raise HTTPException(409, "Only verified volunteers can be assigned")
    place_volunteer(db, task_id, volunteer.id, "assigned")


@app.get("/api/tasks/{task_id}/matches", dependencies=[Depends(coordinator)])
def suggest_volunteers(task_id: int, db: Session = Depends(get_db)):
    task = fetch(db, Task, task_id)
    already_asked = {a.user_id for a in task.assignments}
    load = workloads(db)
    volunteers = db.scalars(
        select(User).where(User.role == "volunteer", User.verified, User.available)
    )
    ranked = [
        {"user_id": v.id, "name": v.name, "area": v.area, "workload": load.get(v.id, 0)}
        | match(v, task, load.get(v.id, 0))
        for v in volunteers
        if v.id not in already_asked
    ]
    return sorted(ranked, key=lambda r: -r["score"])[:8]


@app.patch("/api/assignments/{item_id}", status_code=204)
def set_assignment_status(
    item_id: int, body: S.AssignmentStatus, user: User = Depends(trusted), db: Session = Depends(get_db)
):
    item = db.get(Assignment, item_id)
    if not item or (user.role != "coordinator" and item.user_id != user.id):
        raise HTTPException(404, "Assignment not found")
    allowed = {"assigned": ("accepted", "declined"), "accepted": ("completed", "declined")}
    if item.task.status != "open" or body.status not in allowed.get(item.status, ()):
        raise HTTPException(409, f"Cannot change this assignment from {item.status} to {body.status}")
    # Only if nobody else changed it since it was read.
    changed = db.execute(
        update(Assignment)
        .where(Assignment.id == item_id, Assignment.status == item.status)
        .values(status=body.status)
    )
    if not changed.rowcount:
        raise HTTPException(409, "This assignment just changed. Refresh and try again.")
    db.commit()


# ---------------------------------------------------------------- volunteers and overview

@app.get("/api/volunteers", dependencies=[Depends(coordinator)])
def list_volunteers(db: Session = Depends(get_db)):
    load = workloads(db)
    done = dict(
        db.execute(
            select(Assignment.user_id, func.count())
            .where(Assignment.status == "completed")
            .group_by(Assignment.user_id)
        ).all()
    )
    volunteers = db.scalars(select(User).where(User.role == "volunteer").order_by(User.verified, User.name))
    return [row(v) | {"active": load.get(v.id, 0), "completed": done.get(v.id, 0)} for v in volunteers]


@app.patch("/api/volunteers/{user_id}", dependencies=[Depends(coordinator)])
def verify_volunteer(user_id: int, body: S.Verification, db: Session = Depends(get_db)):
    volunteer = fetch(db, User, user_id)
    if volunteer.role != "volunteer":
        raise HTTPException(409, "Not a volunteer account")
    volunteer.verified = body.verified
    db.commit()
    return row(volunteer)


@app.get("/api/stats", dependencies=[Depends(coordinator)])
def stats(db: Session = Depends(get_db)):
    def count(model, *where):
        return db.scalar(select(func.count(model.id)).where(*where))

    open_tasks = db.scalars(select(Task).where(Task.status == "open")).all()
    capacity, occupancy = db.execute(
        select(func.coalesce(func.sum(Shelter.capacity), 0), func.coalesce(func.sum(Shelter.occupancy), 0))
    ).one()
    return {
        "active_incidents": count(Incident, Incident.status != "resolved"),
        "open_requests": count(HelpRequest, HelpRequest.status == "open"),
        "critical_requests": count(HelpRequest, HelpRequest.status == "open", HelpRequest.urgency == "critical"),
        "open_tasks": len(open_tasks),
        "unfilled_places": sum(
            max(0, t.needed - sum(a.status in HOLDING for a in t.assignments)) for t in open_tasks
        ),
        "available_volunteers": count(User, User.role == "volunteer", User.verified, User.available),
        "pending_volunteers": count(User, User.role == "volunteer", ~User.verified),
        "shelter_capacity": capacity,
        "shelter_occupancy": occupancy,
        "low_stock": count(Resource, Resource.quantity <= Resource.minimum),
    }


# ---------------------------------------------------------------- incidents, shelters, resources, alerts

def crud(path: str, model, schema, public_read: bool = True) -> None:
    """List, create, replace and delete. Only coordinators can change anything."""
    staff = [Depends(coordinator)]

    def list_items(db: Session = Depends(get_db)):
        return [row(x) for x in db.scalars(select(model).order_by(model.id.desc()))]

    def create_item(body: schema, db: Session = Depends(get_db)):
        item = model(**body.model_dump())
        db.add(item)
        db.commit()
        return row(item)

    def replace_item(item_id: int, body: schema, db: Session = Depends(get_db)):
        item = fetch(db, model, item_id)
        for key, value in body.model_dump().items():
            setattr(item, key, value)
        db.commit()
        return row(item)

    def delete_item(item_id: int, db: Session = Depends(get_db)):
        db.delete(fetch(db, model, item_id))
        db.commit()
        return Response(status_code=204)

    base = f"/api/{path}"
    app.get(base, dependencies=[] if public_read else staff, name=f"list_{path}")(list_items)
    app.post(base, status_code=201, dependencies=staff, name=f"create_{path}")(create_item)
    app.put(base + "/{item_id}", dependencies=staff, name=f"replace_{path}")(replace_item)
    app.delete(base + "/{item_id}", status_code=204, dependencies=staff, name=f"delete_{path}")(delete_item)


crud("incidents", Incident, S.IncidentIn)
crud("shelters", Shelter, S.ShelterIn)
crud("alerts", Alert, S.AlertIn)
crud("resources", Resource, S.ResourceIn, public_read=False)


@app.post("/api/resources/{item_id}/adjust", dependencies=[Depends(coordinator)])
def adjust_stock(item_id: int, body: S.Adjust, db: Session = Depends(get_db)):
    # One conditional UPDATE, so two dispatches at once cannot drive stock negative.
    changed = db.execute(
        update(Resource)
        .where(Resource.id == item_id, Resource.quantity + body.delta >= 0)
        .values(quantity=Resource.quantity + body.delta)
    )
    if not changed.rowcount:
        fetch(db, Resource, item_id)
        raise HTTPException(409, "Not enough stock")
    db.commit()
    return row(db.get(Resource, item_id))


# Serve the built frontend (npm run build) from the same process. Must stay last.
if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True))
