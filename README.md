# Rubikon Z

An invitation-only homework desk with a private Hermes worker for each active student. Manage AI connections, assign per-person budgets, add homework, run an agent, review drafts, request changes and download PDFs.

## First use

1. Open the homepage and choose an administrator name and a password of at least 12 characters. Whoever completes setup first becomes administrator. After that, only invitations can create accounts.
2. Under **Admin**, add an OpenAI Chat Completions or Anthropic Messages connection. Include the API version in the HTTPS base URL where applicable. Models import on save, startup and hourly refresh. **Test connection** checks the saved key and imports new IDs immediately. Existing models and access assignments are retained. The check reads metadata without requesting a generation. Some compatible providers may lack a model-list endpoint.
3. In **Admin → People**, create an invitation. New accounts start without model access. Configure the allowance in the invitation dialog before sharing the link, or open the gear beside the name later. Copy the private link before closing and send it directly to that person. Links expire after 24 hours. A replacement link resets the password when redeemed.
4. In the person's settings, choose a provider and billing mode, search for the models you want to allow, check them and save. Filtering keeps checked items selected. New models start unchecked. Repeat for each connection. The administrator needs an allowance to run Hermes too. Accepting an invitation preserves the administrator's choices.
5. Add instructions or a text-based PDF, TXT, MD or CSV. Select **Run**, choose a model and review the result. Use **Request changes** for revisions. **Mark finished here** records a local decision only.

### Handwriting

Each person can add up to eight TTF or OTF fonts, 8 MB each, under **Account → Handwriting**. Fonts are private to that account. For natural variation, fill the same glyph sheet several times and build a separate font from each sample. Include Turkish letters in each sample if you want those to vary too. Exact duplicates are ignored.

Hermes marks a draft as handwritten when the assignment has to be done on paper. Rubikon Z then picks a font for each character from those that include it, varies each letter slightly and produces a grayscale, scan-style PDF of up to 12 A4 pages. While a draft is in review, **Use handwriting** and **Use typed PDF** switch it without another model request. **Render handwriting again** applies newly added fonts. A handwritten draft without a font is refused, never silently typed. Saved PDFs keep their appearance when fonts change and count towards the 250 MB file quota.

### Accounting

Under **Admin → People**, open the gear beside the name and select a connection. Optionally paste a separate provider-issued API key for that person. Leave the field blank to keep the existing key. A personal key takes precedence over the connection key. Both are encrypted at rest and tested from the server. A successful test confirms metadata access only. Workers receive a short-lived capability scoped to the selected model.

Choose a billing mode for each allowance. Existing allowances keep their historical totals and remain paused until a mode is selected. Request counts include retries. Removing all allowed models revokes access.

- **Until DeepSeek credits run out** relies on the spending limit configured in DeepSeek. Assign a key from the intended project. Everyone using a single project shares its budget. Without a personal key, the connection key applies. Rubikon Z counts requests without imposing a local request or dollar cap. An [insufficient balance response](https://api-docs.deepseek.com/quick_start/error_codes) or explicit project quota refusal stops the run. Retry after restoring credits or resetting the project limit. Rate limits are separate. The connection test displays the account balance, which does not tell you how much each project has left.
- **DeepSeek account balance change** reads the [account balance](https://api-docs.deepseek.com/api/get-user-balance/) before and after each completion. Use a USD-only account dedicated to this deployment. The single service process serializes DeepSeek calls across users and connections. Each observed decrease is assigned to the calling user. Multiple keys on the same account share that balance. Delayed deductions, top-ups, credit expiry and other activity can skew the estimate.
- **Provider-reported USD cost** requires a compatible provider that returns a numeric cost in USD in the usage.cost field.
- **Request limit only** enforces the request count without a dollar limit.

Local dollar limits stop subsequent calls once recorded spending reaches the allowance. The final request can overshoot because cost arrives after the request. Use provider-side controls for a hard monetary ceiling. If a charge cannot be confirmed, the allowance pauses. Rejected 4xx requests count as attempts with no charge.

For a correction, choose **Reconcile spending** and enter the verified cumulative USD total. Alternatively, load an unzipped, comma-separated CSV with headers, a key name or ID column and a non-negative USD charge column. Choose the correct key and verify the period and total. Include all activity since the allowance began, including prior keys if applicable. The CSV stays in the browser. Confirmation replaces the cumulative spending figure and clears the pending flag. Direct account balance checks do not import the console's per-key report.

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
.venv/bin/pip install -r requirements.txt pytest fonttools==4.69.1
.venv/bin/python -m pytest -q
.venv/bin/python network_check.py
.venv/bin/python smoke.py
```

The network test contacts example.org. The smoke test runs real Hermes and handwriting containers with simulated AI responses and does not need paid credentials. Run tests in a development checkout.

For a local start use `.venv/bin/uvicorn main:app --no-access-log` and visit http://localhost:8000. For a server use the included systemd unit with the checkout in /opt/rz and a dedicated rubikonz account. Give it write access to data only within the checkout. Set ORIGIN to the full external HTTPS origin in /etc/rubikonz.env. Use a single process. Terminate TLS at the reverse proxy, allow 9 MB request bodies, limit incoming requests and keep the application port private. Avoid logging OAuth query parameters.

Back up the SQLite store together with data/key using encrypted backups. The key protects provider and OAuth secrets. Uploaded assignments, drafts, fonts and handwritten PDFs are stored in SQLite. Operators with guest access can read these records. Never publish the data directory, private links or credentials.

## Isolation and limits

Each run starts a fresh non-root Docker container, with a read-only filesystem, no Linux capabilities, a bounded temporary workspace and no direct network interface beyond loopback. Two Unix sockets provide a filtered public IPv4 HTTPS tunnel on port 443 and the AI gateway. DNS answers are checked before connecting to the selected IP. The agent has no Docker socket or Google credentials. Work is retained in the service between runs. Limits are one run per user, four concurrent runs, 12 agent iterations and ten minutes per run.

Handwriting fonts are untrusted files. They are only parsed in a separate container from the same image, with the same restrictions, no sockets and a two-minute limit. Two of these can run at once. Rebuild the image after changing worker.py or handwriting.py.

Public web access can transmit content to external sites. Review assignments for sensitive information before sending them to a model. Isolate the deployment from private networks at the infrastructure layer as an additional precaution. The release has not undergone an independent security audit.
