# Notes for agents

Rubikon Z is an invitation-only homework desk (FastAPI, SQLite, plain JS, Docker workers). Read [ARCHITECTURE.md](ARCHITECTURE.md) before changing structure. User-facing behavior is in [README.md](README.md), history in [docs/DEVLOG.md](docs/DEVLOG.md). It is a separate project from github.com/revocx35/rubikon and has no mobile client.

## Layout

| File | Purpose |
| --- | --- |
| main.py | Routes, sessions, admin configuration, job lifecycle, typed PDF |
| db.py | SQLite schema, encryption of secrets, `check()` |
| gateway.py | Worker containers, sandbox flags, HTTPS tunnel, model proxy |
| billing.py | Provider metadata, allowances, spending |
| classroom.py | Google OAuth, discovery, draft attachments |
| paper.py | Fonts per user, draft marker, runs the handwriting container |
| handwriting.py | Renderer. Runs inside the container, never imported by the service |
| worker.py | Hermes entry point inside the container |
| desk.js, desk.css, index.html, favicon.svg | Web UI, no build step. favicon.svg repeats the logo in desk.js |
| test_desk.py, test_handwriting.py | Tests without Docker or network |
| smoke.py, network_check.py | Checks with real containers |

## Commands

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest fonttools==4.69.1
.venv/bin/python -m pytest -q      # 38 tests
docker build -t rz-worker .        # needs hermes.tar, see README
.venv/bin/python smoke.py          # needs the image
node --check desk.js
```

The two test files can run at the same time from separate checkouts.

## Conventions

- Wrap database work in `with db() as c`. It takes the write lock at once, so never await inside it.
- Raise user-facing errors with `check(condition, message, status)`. Every query on user data filters by `uid`.
- State changes are POST requests. The middleware requires the matching Origin and the `x-rz` header.
- UI actions use `data-act="name:argument"`. Escape all values with `esc()`. The CSP blocks inline scripts and styles.
- Add new tables with `CREATE TABLE IF NOT EXISTS`. There are no migrations.
- Update README, ARCHITECTURE, DEVLOG and this file with the change.

## Never

- Parse a font, or any other uploaded binary, in the service process. It can reach the Docker daemon.
- Fall back to a typed PDF when a draft is marked handwritten.
- Weaken the flags in `docker_run()` or give workers a network, Docker socket or Google credentials.
- Return keys or tokens from an API, or commit `data/`, `.env` or `SETUP-PRIVATE.md`.
- Turn in Classroom work. Only draft attachments are allowed.

## Gotchas

- worker.py and handwriting.py are copied into the image. Rebuild it after changing them.
- Run a single service process. Running jobs and locks live in memory.
- Importing db.py creates `data/` in the working directory.
- The renderer is a port of rubikon's app/handwriting.py. Compare both when either changes.
- The job ID seeds a render. Changing the order of random calls changes how every new page looks.
