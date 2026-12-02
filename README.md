# ReliefHub: Disaster Management & Volunteer Coordination Platform

A full-stack web app where affected people ask for help, coordinators triage and dispatch, and volunteers respond.
React frontend, Python (FastAPI) backend. SQLite on your computer, Postgres when deployed.

## Run it

From this folder, install once:

```powershell
pip install -r requirements.txt
```

```powershell
npm.cmd install
```

Load the demo data and build the frontend:

```powershell
python seed.py
```

```powershell
npm.cmd run build
```

Start the app, then open http://localhost:8001:

```powershell
npm.cmd start
```

Demo sign-ins are listed at the top of [seed.py](seed.py).

**While editing the code**, run `npm.cmd run api` and `npm.cmd run dev` in two terminals and open http://localhost:5174.

**Tests:** `pip install pytest httpx`, then `npm.cmd test`. They use a temporary SQLite file. To run them on Postgres,
set `TEST_DATABASE_URL` to a **disposable** database: every table in it is deleted.

## Deploy on Vercel

Run these from this folder. The CLI is installed with `npm.cmd install -g vercel`.

**1. Create the project.**

```powershell
vercel.cmd login
```

```powershell
vercel.cmd
```

Set up and deploy: **yes**. Link to an existing project: **no** (create a new one, for example `reliefhub`).
Keep the other defaults. This first deployment cannot serve `/api` until steps 2 and 3 are done.

**2. Add a database.** In the Vercel dashboard open the project, then **Storage**, create a Postgres database (Neon)
and connect it to the project. Use a new database, not one that another app already uses.
This sets `DATABASE_URL`.

**3. Add a signing key.** Generate one:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Then run this and paste the value when asked:

```powershell
vercel.cmd env add SECRET_KEY production
```

**4. Deploy again** so both settings are picked up.

```powershell
vercel.cmd --prod
```

**5. Check it.** Open `https://<your-app>.vercel.app/api/health`. It should show `{"ok":true,"storage":"postgres"}`.
If it shows an error, the project's logs in the dashboard name the missing setting.

**6. Create your coordinator account** on the hosted database. Copy the `DATABASE_URL` value from the dashboard:

```powershell
$env:DATABASE_URL = "paste-the-connection-string-here"
```

```powershell
python seed.py coordinator you@example.com
```

```powershell
Remove-Item Env:DATABASE_URL
```

The command prints which database it is writing to. Use a long password that you use nowhere else.
Remove the variable afterwards, or `npm.cmd start` in the same window will use the live database.

The hosted site starts empty. Demo data cannot be loaded into it, so add shelters, stock, incidents and alerts
after signing in as the coordinator.

## Who can do what

| Role | Can |
|---|---|
| Anyone (no account) | Read alerts, incidents and shelters; request help; track a request by its code |
| New volunteer | Sign up and edit their profile; sees no tasks until verified |
| Verified volunteer | See tasks ranked by match, join, accept or decline, mark done; sees the requester's phone only after accepting |
| Coordinator | Triage requests, create tasks, assign and verify volunteers, manage incidents, shelters, stock and alerts |

Sign-up only ever creates volunteers. Create a coordinator from the command line:

```powershell
python seed.py coordinator you@example.com
```

## Rate limits

| What | Limit |
|---|---|
| Failed sign-ins, one visitor on one account | 5 per 15 minutes |
| Failed sign-ins, one visitor across all accounts | 30 per 15 minutes |
| Help requests from one visitor | 30 per 10 minutes |

A "visitor" is an IP address (a /64 block for IPv6). The help limit is generous because a shelter or mobile network
can share one address; a refused sender is told to call 112. Successful sign-ins are not counted.
Change the numbers at the top of [server/ratelimit.py](server/ratelimit.py).

Locked out of your own account? Wait 15 minutes, or empty the `rate_limit_hits` table.

## How it works

1. A person sends a help request and gets a tracking code.
2. The request is scored: urgency + type of need + number of people + vulnerability + hours waiting.
3. A coordinator turns it into a task. The request shows as *in progress*.
4. Volunteers are ranked for the task: skills (60), distance within 50 km (30), availability (10), minus 10 per active task.
5. Volunteers join or accept an assignment. A task never takes more people than it needs.
6. The coordinator marks the task completed, and the request becomes *resolved*.

Screens refresh themselves every 15 to 30 seconds.

## Code map

| File | Contents |
|---|---|
| `server/main.py` | REST API (interactive docs at `/api/docs`) |
| `server/db.py` | Database tables |
| `server/schemas.py` | Input validation |
| `server/auth.py` | Password hashing (scrypt), sign-in tokens, role checks |
| `server/logic.py` | Triage score and volunteer matching |
| `server/ratelimit.py` | Limits on sign-in and the help form, counted in the database |
| `src/` | React frontend: `pages/public.jsx`, `pages/volunteer.jsx`, `pages/coordinator.jsx` |
| `api/index.py`, `vercel.json` | Vercel entry point and routing |
| `tests/test_app.py` | API, permission and workflow tests |

## Settings

| Variable | Default | On Vercel |
|---|---|---|
| `DATABASE_URL` (or `POSTGRES_URL`) | `relief.db` in this folder | Required, Postgres |
| `SECRET_KEY` (32+ characters) | A random key saved to `.env.secret` on first run | Required |

## Before real use

This is a working prototype, not a certified emergency system.

- The rate limits slow abuse but do not stop someone using many addresses. There is no CAPTCHA, and sign-up and
  tracking-code lookups are not limited.
- No SMS, email or push notifications.
- No password reset.
- If you host it somewhere other than Vercel, serve it over HTTPS.
- Map tiles come from OpenStreetMap's public server, which needs internet access and is not meant for heavy traffic.
- The database tables are created on first start. Changing them later needs a migration or a reset.
