"""Demo data and account setup.

    python seed.py                       load demo data into an empty database
    python seed.py --reset               wipe the database, then load demo data
    python seed.py coordinator EMAIL     create a real coordinator (asks for a password)

The demo commands only work on the local SQLite database. Set DATABASE_URL first to create a
coordinator on a hosted database.

Demo sign-ins (local use only, never deploy a database seeded with these):
    coordinator@demo.test   volunteer@demo.test   newcomer@demo.test (not yet verified)
    password for all of them: the DEMO_PASSWORD value below
"""

import sys
from datetime import timedelta
from getpass import getpass

from sqlalchemy import select

from server.auth import hash_password
from server.db import (
    SQLITE, Alert, Assignment, Base, HelpRequest, Incident, Resource, SessionLocal, Shelter, Task, User,
    create_tables, engine, now,
)

DEMO_PASSWORD = "demo-pass-123"


def create_coordinator(email: str) -> None:
    print(f"Database: {engine.url.render_as_string(hide_password=True)}")
    name = input("Name: ").strip()
    phone = input("Phone: ").strip()
    password = getpass("Password (8+ characters): ")
    if not name or not phone or len(password) < 8:
        sys.exit("Name and phone are required, and the password needs 8 characters or more.")
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email.lower())):
            sys.exit("That email is already registered.")
        db.add(User(name=name, email=email.lower(), phone=phone, role="coordinator", verified=True,
                    password_hash=hash_password(password)))
        db.commit()
    print("Coordinator created.")


def demo(reset: bool) -> None:
    # The demo password is public, and --reset deletes everything: neither belongs on a hosted database.
    if not SQLITE:
        sys.exit("Demo data only loads into the local SQLite database. Remove DATABASE_URL and try again.")
    if reset:
        Base.metadata.drop_all(engine)
        create_tables()

    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            sys.exit("The database already has data. Use --reset to wipe it and load the demo.")

        def user(name, email, area, lat, lng, skills, role="volunteer", verified=True):
            person = User(name=name, email=email, phone="00000 00000", role=role, verified=verified,
                          area=area, lat=lat, lng=lng, skills=skills,
                          password_hash=hash_password(DEMO_PASSWORD))
            db.add(person)
            return person

        user("Demo Coordinator", "coordinator@demo.test", "Shivajinagar", 18.5308, 73.8475, [], role="coordinator")
        ravi = user("Demo Volunteer Ravi", "volunteer@demo.test", "Kothrud", 18.5074, 73.8077,
                    ["first_aid", "search_rescue", "swimming"])
        user("Demo Volunteer Meera", "meera@demo.test", "Hadapsar", 18.5089, 73.9259, ["medical", "first_aid", "counselling"])
        user("Demo Volunteer Imran", "imran@demo.test", "Aundh", 18.5590, 73.8070, ["driving", "logistics"])
        user("Demo Volunteer Neha", "neha@demo.test", "Sinhagad Road", 18.4780, 73.8250, ["cooking", "logistics", "translation"])
        user("Demo Newcomer", "newcomer@demo.test", "Baner", 18.5600, 73.7800, ["communication"], verified=False)

        flood = Incident(title="Mutha river flooding", kind="flood", severity="critical", area="Sinhagad Road, Pune",
                         lat=18.4825, lng=73.8220,
                         description="Dam discharge has flooded low-lying societies. Boats and food needed.")
        slide = Incident(title="Landslide on the ghat road", kind="landslide", severity="high", status="contained",
                         area="Lonavala", lat=18.7546, lng=73.4062, description="One lane cleared. Slope still unstable.")
        db.add_all([flood, slide])

        def ask(code, category, urgency, people, vulnerable, area, lat, lng, text, hours, status="open"):
            item = HelpRequest(code=code, name="Demo Resident", phone="00000 00000", category=category,
                               urgency=urgency, people=people, vulnerable=vulnerable, area=area, lat=lat,
                               lng=lng, description=text, status=status, created_at=now() - timedelta(hours=hours))
            db.add(item)
            return item

        stranded = ask("DEMO000001", "rescue", "critical", 5, True, "Ekta Nagari", 18.4790, 73.8205,
                       "Ground floor under water. Two elderly people cannot climb stairs.", 1, "in_progress")
        ask("DEMO000002", "medical", "high", 1, True, "Vitthalwadi", 18.4865, 73.8280,
            "Insulin running out, road is blocked.", 3)
        ask("DEMO000003", "water", "medium", 40, False, "Anand Nagar", 18.4745, 73.8160,
            "No drinking water in the society since morning.", 6)
        ask("DEMO000004", "food", "medium", 12, True, "Dandekar Bridge", 18.5005, 73.8430,
            "Families moved to the terrace and need food.", 2)

        rescue = Task(title="Evacuate elderly residents at Ekta Nagari", needed=2, area="Ekta Nagari",
                      lat=18.4790, lng=73.8205, skills=["search_rescue", "first_aid"], incident=flood,
                      request=stranded, description="Report to the fire brigade officer on site before entering water.")
        db.add(rescue)
        db.add(Task(title="Distribute food packets", needed=4, area="Sinhagad Road", lat=18.4780, lng=73.8250,
                    skills=["logistics", "driving"], incident=flood,
                    description="Collect packets from the central depot and deliver by society."))
        db.add(Task(title="Staff the medical desk at the school shelter", needed=2, area="Kothrud",
                    lat=18.5050, lng=73.8100, skills=["medical", "first_aid"], incident=flood))
        db.add(Assignment(task=rescue, user=ravi, status="assigned"))

        db.add_all([
            Shelter(name="Municipal School Shelter", area="Kothrud", lat=18.5050, lng=73.8100,
                    capacity=200, occupancy=162, contact="00000 00000"),
            Shelter(name="Community Hall", area="Sinhagad Road", lat=18.4700, lng=73.8300,
                    capacity=120, occupancy=118, contact="00000 00000"),
            Shelter(name="College Sports Complex", area="Shivajinagar", lat=18.5293, lng=73.8530,
                    capacity=500, occupancy=90),
            Resource(name="Drinking water", category="water", quantity=1800, unit="litres", location="Central depot", minimum=500),
            Resource(name="Food packets", category="food", quantity=640, unit="packets", location="Central depot", minimum=200),
            Resource(name="First aid kits", category="medical", quantity=18, unit="kits", location="Kothrud store", minimum=25),
            Resource(name="Blankets", category="shelter", quantity=300, unit="pieces", location="Central depot", minimum=100),
            Resource(name="Inflatable boats", category="equipment", quantity=4, unit="boats", location="Fire station", minimum=2),
            Alert(title="Move away from the river bank", severity="critical", area="Sinhagad Road, Pune",
                  message="Water discharge is increasing. Move to upper floors or the nearest shelter. (Demo alert)"),
            Alert(title="Boil drinking water", severity="moderate", area="Pune city",
                  message="Supply may be contaminated after the flooding. (Demo alert)"),
        ])
        db.commit()
    print("Demo data loaded. Sign-in details are at the top of seed.py.")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["coordinator"] and len(args) == 2:
        create_tables()
        create_coordinator(args[1])
    elif args in ([], ["--reset"]):
        create_tables()
        demo(reset=bool(args))
    else:
        sys.exit(__doc__)
