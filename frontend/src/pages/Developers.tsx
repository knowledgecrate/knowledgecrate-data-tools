import { useEffect, useMemo } from "react";
import { Link } from "react-router-dom";
import { setPageSeo } from "@/lib/seo";
import { useApp } from "@/lib/app-context";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { CopyBtn } from "@/tools/client/common";

const B = "https://knowledgecrate.in";

function Code({ children }: { children: string }) {
  return (
    <div className="relative">
      <div className="absolute right-2 top-2"><CopyBtn text={children} /></div>
      <pre tabIndex={0} role="group" aria-label="Code example" className="overflow-x-auto rounded-xl border border-white/10 bg-ink-900/80 p-4 pr-24 font-mono text-xs leading-relaxed text-zinc-200">{children}</pre>
    </div>
  );
}

const CURL = `# 1. Start a job (here: Word to PDF). Files are sent as multipart form data.
curl -s ${B}/api/v1/jobs \\
  -H "Authorization: Bearer $KC_API_KEY" \\
  -F tool=word-to-pdf \\
  -F 'options={}' \\
  -F files=@report.docx
# -> {"job": {"id": "…", "state": "QUEUED", …}, "retrieval_token": "…"}

# 2. Check it until state is COMPLETED (or FAILED)
curl -s ${B}/api/v1/jobs/JOB_ID -H "Authorization: Bearer $KC_API_KEY"
# -> {"state": "COMPLETED", "outputs": [{"id": "FILE_ID", "name": "report.pdf", …}], …}

# 3. Download the result
curl -s -o report.pdf ${B}/api/v1/jobs/JOB_ID/files/FILE_ID -H "Authorization: Bearer $KC_API_KEY"`;

const PY = `import os, time, requests

API = "${B}/api/v1"
H = {"Authorization": f"Bearer {os.environ['KC_API_KEY']}"}

with open("report.docx", "rb") as f:
    r = requests.post(f"{API}/jobs", headers=H, data={"tool": "word-to-pdf", "options": "{}"},
                      files=[("files", ("report.docx", f))])
r.raise_for_status()
job = r.json()["job"]

while job["state"] not in ("COMPLETED", "FAILED", "CANCELLED", "EXPIRED"):
    time.sleep(2)
    job = requests.get(f"{API}/jobs/{job['id']}", headers=H).json()

if job["state"] != "COMPLETED":
    raise SystemExit(job["error"])
for out in job["outputs"]:
    data = requests.get(f"{API}/jobs/{job['id']}/files/{out['id']}", headers=H).content
    open(out["name"], "wb").write(data)`;

const OPTIONS = `# Options are a JSON object; names and allowed values come from the catalogue:
curl -s ${B}/api/v1/tools/compress-pdf | jq '.options'

curl -s ${B}/api/v1/jobs -H "Authorization: Bearer $KC_API_KEY" \\
  -F tool=merge-pdf -F 'options={}' -F files=@a.pdf -F files=@b.pdf`;

const URLJOB = `# Web page to PDF takes a web address instead of files (JSON body)
curl -s ${B}/api/v1/jobs/url -H "Authorization: Bearer $KC_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"tool": "weblink-to-pdf", "url": "https://example.com/", "options": {"page_size": "a4"}}'`;

const WORKFLOW = `# Run a saved workflow (here: watermark -> page numbers -> protect, password for step 3)
curl -s ${B}/api/v1/workflows/WORKFLOW_ID/run \\
  -H "Authorization: Bearer $KC_API_KEY" \\
  -F 'passwords={"3": "client-password"}' \\
  -F files=@contract.pdf
# -> {"job": {"id": "…", "tool": "workflow", "state": "QUEUED", …}, …}  then check and download as above`;

const HOOK_BODY = `{
  "delivery_id": 1234,
  "event": "job.completed",
  "job": {
    "id": "…", "tool": "workflow", "tool_name": "Send to a client", "state": "COMPLETED",
    "outputs": [{"id": "FILE_ID", "name": "contract-watermarked-numbered-protected.pdf", "size": 81234, "mime": "application/pdf"}],
    "error": null, "note": null, "created_at": "…", "finished_at": "…", "expires_at": "…"
  },
  "sent_at": "…"
}`;

const HOOK_VERIFY = `import hashlib, hmac, os, time

SECRET = os.environ["KC_WEBHOOK_SECRET"].encode()   # whsec_…

def is_from_knowledgecrate(signature_header: str, raw_body: bytes) -> bool:
    parts = dict(p.split("=", 1) for p in signature_header.split(","))
    if abs(time.time() - int(parts["t"])) > 300:     # older than 5 minutes: refuse (replay)
        return False
    expected = hmac.new(SECRET, parts["t"].encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"])`;

export default function Developers() {
  const { me, catalogue } = useApp();
  useEffect(() => setPageSeo("/developers"), []);
  const jobTools = useMemo(() => (catalogue?.tools ?? []).filter((t) => t.mode === "job"), [catalogue]);
  return (
    <div className="mx-auto max-w-4xl space-y-8 px-4 py-12">
      <div>
        <h1 className="font-display text-4xl font-bold">API for developers</h1>
        <p className="mt-3 text-zinc-300">Run KnowledgeCrate's server-side file tools from your own programs, for example to turn Word files into PDFs
          as part of your invoicing. The API is the same one the website uses, authenticated with a personal API key.</p>
      </div>

      <Card><CardHeader><CardTitle>1. Get a key</CardTitle></CardHeader><CardContent className="space-y-2 text-sm text-zinc-300">
        <p>API keys are for signed-in accounts with a verified email. Create one on your <Link to="/account#api" className="text-neon-cyan underline">account page</Link>{me ? "" : " (sign in first)"}.
          The key is shown once; we keep only a scrambled copy. Send it in the <code>Authorization: Bearer</code> header of every request.</p>
        <p>Keep it on your server. Don't put it in a web page, mobile app or public code. If it leaks, revoke it on your account page and create a new one.
          The API is meant for server-to-server use; browsers can't call it from other websites.</p>
      </CardContent></Card>

      <Card><CardHeader><CardTitle>2. Convert a file</CardTitle></CardHeader><CardContent className="space-y-4 text-sm text-zinc-300">
        <p>Every job has three steps: upload the files with the tool name, check the job until it finishes, then download the results.</p>
        <Code>{CURL}</Code>
        <p>The same in Python (with the <code>requests</code> library):</p>
        <Code>{PY}</Code>
        <Code>{OPTIONS}</Code>
        <Code>{URLJOB}</Code>
      </CardContent></Card>

      <Card><CardHeader><CardTitle>Limits</CardTitle></CardHeader><CardContent className="space-y-2 text-sm text-zinc-300">
        <ul className="list-disc space-y-1 pl-5">
          <li>Each account has a daily number of API jobs, separate from website use. Your allowance and what's left today are on your account page and at <code>GET /api/v1/quota</code>. It resets at midnight IST.</li>
          <li>Upload size, files per job and how long results are kept follow your plan, as on the website. Results and uploads are deleted automatically.</li>
          <li>Up to 60 new jobs a minute per key (Web page to PDF: 10 an hour). Please poll no more than once a second.</li>
        </ul>
      </CardContent></Card>

      <Card><CardHeader><CardTitle>Endpoints</CardTitle></CardHeader><CardContent className="overflow-x-auto text-sm">
        <table className="w-full text-left">
          <thead className="text-mute"><tr><th className="py-1 pr-4">Request</th><th>What it does</th></tr></thead>
          <tbody className="text-zinc-300 [&_td]:py-1.5 [&_td]:pr-4 [&_td:first-child]:font-mono [&_td:first-child]:text-xs [&_tr]:border-t [&_tr]:border-white/5">
            <tr><td>GET /api/v1/catalogue</td><td>All tools. Tools with <code>"mode": "job"</code> work through the API; others run only in the browser.</td></tr>
            <tr><td>GET /api/v1/tools/&#123;slug&#125;</td><td>One tool: accepted file types, file count and options.</td></tr>
            <tr><td>POST /api/v1/jobs</td><td>Multipart: <code>tool</code>, <code>options</code> (JSON text), <code>files</code> (one or more). Returns the job.</td></tr>
            <tr><td>POST /api/v1/jobs/url</td><td>JSON <code>&#123;tool, url, options&#125;</code> for Web page to PDF.</td></tr>
            <tr><td>GET /api/v1/jobs/&#123;id&#125;</td><td>Job state: CREATED, UPLOADING, VALIDATING, QUEUED, PROCESSING, then COMPLETED, FAILED, CANCELLED or EXPIRED. <code>outputs</code> when completed, <code>error</code> when failed.</td></tr>
            <tr><td>GET /api/v1/jobs/&#123;id&#125;/files/&#123;file_id&#125;</td><td>Download a result.</td></tr>
            <tr><td>POST /api/v1/jobs/&#123;id&#125;/cancel</td><td>Cancel a job that hasn't finished.</td></tr>
            <tr><td>DELETE /api/v1/jobs/&#123;id&#125;</td><td>Delete a finished job's files now instead of waiting.</td></tr>
            <tr><td>GET /api/v1/me/jobs</td><td>Your recent jobs.</td></tr>
            <tr><td>GET /api/v1/quota</td><td>Your daily allowance and what's left, plus your workflow limits.</td></tr>
            <tr><td>GET /api/v1/me/workflows</td><td>Your saved workflows (create and change them on the <Link to="/workflows" className="text-neon-cyan underline">website</Link>).</td></tr>
            <tr><td>POST /api/v1/workflows/&#123;id&#125;/run</td><td>Multipart: <code>files</code>, optional <code>passwords</code> (JSON, step number → password). Runs a saved workflow as one job.</td></tr>
            <tr><td>POST /api/v1/workflows/run</td><td>Multipart: <code>steps</code> (JSON list of <code>&#123;tool, options&#125;</code>), <code>name</code>, <code>files</code>. Runs a chain without saving it.</td></tr>
          </tbody>
        </table>
      </CardContent></Card>

      <Card id="workflows"><CardHeader><CardTitle>Workflows</CardTitle></CardHeader><CardContent className="space-y-3 text-sm text-zinc-300">
        <p>A <Link to="/workflows" className="text-neon-cyan underline">workflow</Link> chains several tools into one job, for example watermark, page numbers and a password.
          Build and save it on the website, then run it from your program by its id (from <code>GET /api/v1/me/workflows</code>). The result is one job: check and download it like any other.</p>
        <Code>{WORKFLOW}</Code>
        <p>A run counts one job per file when its first step handles files one at a time, otherwise one job. Steps and files per run follow your plan.
          Passwords are never stored: send them with each run.</p>
      </CardContent></Card>

      <Card id="webhooks" className="scroll-mt-24"><CardHeader><CardTitle>Webhooks</CardTitle></CardHeader><CardContent className="space-y-3 text-sm text-zinc-300">
        <p>Instead of checking a job until it finishes, add a webhook on your <Link to="/account#webhooks" className="text-neon-cyan underline">account page</Link> (paid plans).
          When a job started with one of your API keys finishes, we send a <code>POST</code> with JSON to your https address:</p>
        <Code>{HOOK_BODY}</Code>
        <ul className="list-disc space-y-1 pl-5">
          <li>Events: <code>job.completed</code> and <code>job.failed</code> (and <code>ping</code> from the test button). Header <code>KC-Event</code> names it, <code>KC-Delivery</code> numbers it: use it to ignore repeats.</li>
          <li>Answer with any 2xx status within 10 seconds. Otherwise we try again after 1 minute, 5 minutes, 30 minutes, 2 hours and 6 hours. Redirects are not followed.</li>
          <li>After 20 events in a row fail for good, the webhook is switched off; switch it on again on your account page.</li>
          <li>Only public https addresses are accepted. Download the results with your API key, using the output ids in the message.</li>
        </ul>
        <p><strong>Check the signature</strong> before trusting a message. <code>KC-Signature</code> is <code>t=&lt;unix time&gt;,v1=&lt;HMAC-SHA256&gt;</code> of{" "}
          <code>"&lt;t&gt;." + raw body</code> with your signing secret:</p>
        <Code>{HOOK_VERIFY}</Code>
      </CardContent></Card>

      <Card><CardHeader><CardTitle>Errors</CardTitle></CardHeader><CardContent className="text-sm text-zinc-300">
        <p className="mb-2">Errors return JSON <code>&#123;"detail": "message"&#125;</code> that is safe to show to people.</p>
        <ul className="list-disc space-y-1 pl-5">
          <li><strong>400</strong>: the file or options were refused (wrong type, damaged, too large, invalid option).</li>
          <li><strong>401</strong>: missing, wrong or revoked key. <strong>403</strong>: your plan has no API access, or the API is switched off.</li>
          <li><strong>404</strong>: unknown tool, or a job that isn't yours.</li>
          <li><strong>429</strong>: daily limit or rate limit reached; see <code>Retry-After</code>. <strong>503</strong>: the server is busy; try again in a few minutes.</li>
        </ul>
      </CardContent></Card>

      {jobTools.length > 0 && (
        <Card><CardHeader><CardTitle>Tools available through the API ({jobTools.length})</CardTitle></CardHeader><CardContent>
          <ul className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
            {jobTools.map((t) => <li key={t.slug}><code className="text-neon-cyan">{t.slug}</code> <span className="text-zinc-400">· {t.name}</span></li>)}
          </ul>
        </CardContent></Card>
      )}
      <p className="text-xs text-mute">Please don't send files you aren't allowed to process. The <Link to="/terms" className="underline">Terms of use</Link> and <Link to="/privacy" className="underline">Privacy policy</Link> apply to API use as to the website.</p>
    </div>
  );
}
