# Rubikon Z

An invitation-only homework desk with a private Hermes worker for each active student. Manage AI connections, assign per-person budgets, add homework, run an agent, review drafts, request changes and download PDFs.

## First use

1. Open the private setup link. Choose the administrator name and a password of at least 12 characters. The setup key is consumed once.
2. Under **Admin**, add an OpenAI Chat Completions or Anthropic Messages connection. Include the API version in the HTTPS base URL where applicable. Save the exact model ID and its maximum input and output prices in USD per million tokens.
3. Create a person, copy the private link and send it directly to that person. Links expire after 24 hours. A replacement link resets the password when redeemed.
4. Under **Allowances**, choose a person and provider, set the dollar and request caps, check the allowed models and save. Do this for the administrator too. To give two people $6 and $3 on DeepSeek, save two allowances against the same connection. Models on that connection share the allowance.
5. Add instructions or a text-based PDF, TXT, MD or CSV. Select **Run**, choose a model and review the result. Use **Request changes** for revisions. **Mark finished here** records a local decision only.

### Accounting

Limits are cumulative and start at zero access. Raise the totals to add credit. Removing every model revokes the connection. Each upstream request counts, including retries. The gateway serializes reservations in SQLite, estimates input from serialized bytes with a safety margin and reserves up to 4096 output tokens. It reconciles against returned usage and retains the reservation when billing is ambiguous. Rejected 4xx calls consume a request but release the cost estimate. Prices and usage are tracked in millionths of a dollar.

This is local accounting. The operator supplies rates and must account for tiered pricing and provider fees. Use provider-side caps where available. A request can be refused near the limit if its reservation would exceed the balance. The internal proxy supports non-streaming text and function tools. Provider credentials stay in the service. Workers get a temporary capability bound to one user's selected model.

### Optional Google Classroom

Enable Classroom and Drive APIs in a Google Cloud project. Create a web OAuth client, register the redirect URI displayed in **Admin**, and enter its client ID and secret there. Configure consent and test users as appropriate for your organization. Requested scopes are classroom.courses.readonly, classroom.coursework.me and drive.file. The user signs in on Google's own site and can disconnect from Account. Manual uploads stay available.

Connected accounts check for dated, upcoming, open assignments on connection and hourly. **Find assignments** starts a manual check. Review any discovered item before queueing it. Add relevant materials manually. Automatic discovery imports descriptions and dates, without downloading private attachments. The student explicitly requests each draft attachment. Google may restrict [attachment changes](https://developers.google.com/workspace/classroom/reference/rest/v1/courses.courseWork.studentSubmissions/modifyAttachments) to the originating developer project. If denied after upload, the PDF is still in Drive. No turn-in action is implemented.

## Installation

Use a dedicated Linux guest with Docker Engine, Python 3.13, Git and DejaVu Sans. The service account needs Docker access, which is privileged within the guest. Avoid sharing its Docker daemon with other workloads.

Run from the checkout. Build the image from the pinned upstream [Hermes Agent](https://github.com/NousResearch/hermes-agent) source.

```sh
git clone --no-checkout https://github.com/NousResearch/hermes-agent.git ../hermes-source
git -C ../hermes-source archive 4d04303818b61bf3aa09278af48356315515965b > hermes.tar
docker build -t rz-worker .
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q
.venv/bin/python network_check.py
.venv/bin/python smoke.py
```

The network test contacts example.org. The smoke test runs real Hermes containers with simulated AI responses and does not need paid credentials. Run tests in a development checkout.

For a local start use `.venv/bin/uvicorn main:app --no-access-log` and visit http://localhost:8000 with a hash sign followed by the contents of the private data/setup file. For a server use the included systemd unit with the checkout in /opt/rz and a dedicated rubikonz account. Give it write access to data only within the checkout. Set ORIGIN to the full external HTTPS origin in /etc/rubikonz.env. Use a single process. Terminate TLS at the reverse proxy, allow 9 MB request bodies, limit incoming requests and keep the application port private. Avoid logging OAuth query parameters.

Back up the SQLite store together with data/key using encrypted backups. The key protects provider and OAuth secrets. Uploaded assignments and drafts are stored in SQLite. Operators with guest access can read these records. Never publish the data directory, private links or credentials.

## Isolation and limits

Each run starts a fresh non-root Docker container, with a read-only filesystem, no Linux capabilities, a bounded temporary workspace and no direct network interface beyond loopback. Two Unix sockets provide a filtered public IPv4 HTTPS tunnel on port 443 and the AI gateway. DNS answers are checked before connecting to the selected IP. The agent has no Docker socket or Google credentials. Work is retained in the service between runs. Limits are one run per user, four concurrent runs, 12 agent iterations and ten minutes per run.

Public web access can transmit content to external sites. Review assignments for sensitive information before sending them to a model. Isolate the deployment from private networks at the infrastructure layer as an additional precaution. The release has not undergone an independent security audit.
