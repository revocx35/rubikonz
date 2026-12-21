# Development log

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
