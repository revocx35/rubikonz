# Development log

## 0.5.0

Added private handwriting fonts per account and handwritten PDFs, using the renderer from Rubikon. It matches size, baseline and pen width across fonts, then mixes them per character. Hermes requests handwriting with a marker line and the student can switch a draft in review. Fonts are parsed in a container without network access because any invited user can upload one. The worker image needs a rebuild. New tables: fonts and papers.

Added favicon.svg, the header logo mark, served at /favicon.svg and linked from index.html. If the mark in desk.js or the accent colour changes, update favicon.svg too. Deploy it together with index.html and main.py.

## 0.4.0

Replaced manual model entry with automatic provider discovery. The People settings filter model names while preserving selections. Refreshes add new IDs without changing permissions.

## 0.3.0

Moved allowances into People settings and the invitation dialog. DeepSeek project credit mode relies on provider enforcement and stops a worker after an explicit credit refusal.

## 0.2.0

Added saved connection tests, encrypted user-specific keys, DeepSeek balance tracking, provider-reported charges, request-only limits and CSV reconciliation. Removed fixed token rates from the UI and gateway. Existing allowances require an explicit billing selection.

## 0.1.1

The homepage offers first-admin creation until one account exists. Subsequent visits show sign-in only. The promotional panel and setup key have been removed.

## 0.1.0

Initial standalone release with first-account setup, invitations, Google OAuth, per-provider spending and request limits, an internal two-format model proxy, isolated Hermes runs and PDF review. Tests cover tenant boundaries, atomic quota enforcement, network policy and simulated Classroom discovery and draft attachment. Live Google sign-in and billable provider responses require operator credentials.
