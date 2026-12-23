# Architecture

## Components

- **Service** (main.py): one uvicorn process behind a TLS reverse proxy. It serves the UI and JSON API and starts containers through Docker.
- **Store** (db.py): SQLite in `data/desk.db`. `data/key` encrypts provider keys and OAuth tokens.
- **Worker** (worker.py): a fresh Hermes container per run. It reaches the service through two Unix sockets: a filtered HTTPS tunnel and the model proxy (gateway.py).
- **Handwriting box** (handwriting.py): a short-lived container from the same image, without sockets. paper.py talks to it over stdin and stdout.

## Run

1. `/do/run` checks model access and billing, sets the job to Running and starts one task per user, four in total.
2. The worker receives the instructions, file, model and a short-lived capability. The gateway adds the real key and counts each request.
3. The answer is stored and the job moves to Review. Failures keep any earlier draft.
4. The student requests changes, downloads the PDF, attaches a Classroom draft or marks the job finished.

## Handwriting

- `fonts` holds up to eight fonts per user, keyed by content hash. Upload order is preserved and the first font supplies the space width and characters no font has.
- The worker prompt asks Hermes to put `[HANDWRITTEN]` on the first line when paper is expected. `paper.split()` removes it. A revision prompt repeats the marker for a handwritten draft.
- A row in `papers` means the draft is handwritten. Its `pdf` stays NULL until rendering succeeds, and download, finish and attach return 409 until then. No row means typed.
- PDFs are saved, not rendered on download. The file reviewed is the file attached, and later font changes do not alter it.
- `/do/handwrite` renders outside the database lock and saves only if the draft has not changed since. `/do/typed` deletes the row. Both need a job in Review.
- The UI sends one font per request to stay within the 9 MB proxy limit. If one file is rejected, the others are still added.

The box reads JSON (`fonts` in base64, optional `text` and `seed`) and writes one JSON line followed by the PDF. Without `text` it only validates. The renderer:

1. Scales every face to one x-height and moves its letters onto the baseline.
2. Measures pen width and thickens lighter faces up to the boldest, by at most `MAX_STROKE` per side.
3. Picks a face for each character from those that contain it, then wraps lines using the same advances it draws with.
4. Varies width, slant, rotation, weight and position per letter, along a drifting baseline.
5. Adds paper shading, a slight skew and scanner grain.

The job ID seeds all of this, so the same text and fonts give the same pages. Output stops at 12 pages or 40,000 characters, and the activity log says when text is missing.

## Threat model

- **Strangers**: accounts need an invitation. Passwords use scrypt, sign-in is rate limited and session tokens are stored as hashes.
- **Cross-site requests**: SameSite cookies, an Origin check, a custom header and a strict CSP.
- **Other users**: every query on jobs, fonts and papers filters by the session's user.
- **Hostile font files**: FreeType and fontTools parse them, and the service can reach Docker. Parsing therefore happens as a non-root user with a read-only filesystem, no capabilities, no network, 1 GB of memory, a two-minute limit and capped output. A user runs one font upload or manual render at a time, and two boxes run in total.
- **Hostile assignments and websites**: the worker has no credentials beyond its capability and cannot reach private addresses.
- **Storage abuse**: assignment files and handwritten PDFs share a 250 MB quota per user. Fonts are limited by count and size.
- **Not covered**: operators with access to the guest can read assignments, drafts and fonts.
