# Setting up the Impalas QA Guide automation — step by step

This assumes you've never used GitHub Actions or Jira Automation before.
Every step says exactly where to click. It should take about 30–40 minutes
the first time. Do the steps in order — later steps need things created in
earlier ones.

**Before you start, you'll end up needing these — nothing to do yet, just
know they're coming:**
- A GitHub account and one repo to hold these files
- An Atlassian API token (one token works for both Jira and Confluence if
  they're the same site, which they are here)
- A GitHub Personal Access Token (different from the Atlassian one — this
  one lets Jira talk to GitHub)
- An Anthropic API key (ask whoever manages your org's Claude/Anthropic
  access if you don't already have one)

---

## Part 1 — Get the files into a GitHub repo

### 1.1 Create the repo (skip if you already have one to use)
1. Go to **github.com** and log in.
2. Click the **+** icon in the top-right corner → **New repository**.
3. Name it something like `impalas-qa-guide-automation`.
4. Set visibility to **Private** (this handles internal Jira content —
   it should not be public).
5. Leave everything else default, click **Create repository**.

### 1.2 Upload the files
The easiest way, with no command-line tools:
1. On your new repo's page, click **Add file** → **Upload files**.
2. Drag in `README.md` and the `scripts` folder's contents first — GitHub's
   web uploader doesn't preserve empty folders, so for the workflow file:
3. Click **Add file** → **Create new file**.
4. In the "Name your file" box, type exactly:
   `.github/workflows/update-qa-guide.yml`
   (typing the slashes creates the folders automatically).
5. Paste in the contents of the `update-qa-guide.yml` file I gave you.
6. Scroll down, click **Commit changes**.
7. Repeat **Create new file** for each script, typing the path exactly:
   - `scripts/generate_qa_guide.py`
   - `scripts/adf_to_text.py`
   - `scripts/prompt_template.md`
   - `scripts/page_map.json`
   - `scripts/puppeteer-config.json`
   - `scripts/requirements.txt`
8. Paste each file's content in, **Commit changes** each time.

At the end, your repo's file list should show a `.github` folder, a
`scripts` folder, and `README.md` at the top level.

---

## Part 2 — Get your Atlassian API token

This token lets the automation read Jira and update Confluence as *you*.

1. Go to **id.atlassian.com/manage-profile/security/api-tokens**
   (log in with your Novartis Atlassian account if asked).
2. Click **Create API token**.
3. Give it a label like `qa-guide-automation`.
4. Click **Create**.
5. **Copy the token immediately** — Atlassian only shows it once. Paste it
   somewhere temporary (a Notepad window) until you use it in Part 4. Don't
   paste it into Slack, Teams, or email.

---

## Part 3 — Get your GitHub Personal Access Token

This is a *different* token — it lets Jira trigger your GitHub repo. Keep
it separate from the Atlassian one.

1. On GitHub, click your profile picture (top-right) → **Settings**.
2. In the left sidebar, scroll to the bottom → **Developer settings**.
3. Click **Personal access tokens** → **Fine-grained tokens**.
4. Click **Generate new token**.
5. **Token name:** `jira-qa-guide-webhook`.
6. **Expiration:** pick something reasonable, e.g. 90 days (you'll need to
   regenerate and update Jira when it expires — a calendar reminder helps).
7. **Repository access:** choose **Only select repositories** → pick the
   repo from Part 1.
8. Under **Permissions** → **Repository permissions**, find:
   - **Contents** → set to **Read and write**
   - **Actions** → set to **Read and write**
   Leave everything else as **No access**.
9. Click **Generate token**.
10. **Copy it immediately** (same rule as before — shown once). Paste it
    into the same temporary Notepad window.

---

## Part 4 — Add your secrets to the GitHub repo

These are the values the automation script reads — none of them are typed
into the code itself.

1. On your repo's page, click **Settings** (top menu of the repo, not your
   account settings).
2. Left sidebar → **Secrets and variables** → **Actions**.
3. You'll be on the **Secrets** tab. Click **New repository secret** for
   each row below, one at a time (name exactly as shown, then the value,
   then **Add secret**):

| Secret name | What to paste |
|---|---|
| `JIRA_BASE_URL` | `https://novartisdevelop.atlassian.net` |
| `JIRA_EMAIL` | your Novartis email address |
| `JIRA_API_TOKEN` | the Atlassian token from Part 2 |
| `CONFLUENCE_BASE_URL` | `https://novartisdevelop.atlassian.net/wiki` |
| `CONFLUENCE_EMAIL` | same email as `JIRA_EMAIL` |
| `CONFLUENCE_API_TOKEN` | the same Atlassian token from Part 2 |
| `CONFLUENCE_SPACE_KEY` | `LEAP` |
| `CONFLUENCE_PARENT_ID` | see Part 4a below for how to find this |
| `ANTHROPIC_API_KEY` | your team's Anthropic API key |

### 4a. Finding the Confluence parent folder ID
This is the folder the guide's pages live in, not any one page — new
functionality pages get created inside it automatically.
1. Open the "QA Functional Guide" folder in Confluence
   (the one at `.../folder/210779668719/QA+Functional+Guide`).
2. The long number right after `/folder/` in that web address **is** the
   folder ID — in that example it's `210779668719`.
3. Use that number as the value for `CONFLUENCE_PARENT_ID`.

(The existing Bridge Validations page already has its own id tracked inside
`scripts/page_map.json`, which you uploaded in Part 1 — you don't need to
add it as a secret.)

### 4b. The variable (not a secret, slightly different tab)
1. Still under **Secrets and variables** → **Actions**, click the
   **Variables** tab (next to Secrets).
2. Click **New repository variable**.
3. Name: `ANTHROPIC_MODEL`. Value: `claude-sonnet-5`
   (skip this step entirely if you're not sure — the script already
   defaults to this).

You can now close that Notepad window with the tokens in it — everything
is safely stored in GitHub.

---

## Part 5 — Test it manually (do this before touching Jira)

1. On your repo's page, click the **Actions** tab.
2. In the left sidebar, click **Update Impalas QA Functional Guide**.
3. You'll see a banner saying "This workflow has a workflow_dispatch
   event trigger." Click **Run workflow** (a dropdown button on the right).
4. In the box that appears, type a real Jira issue key you want to test
   with, e.g. `LEAP-222840`.
5. Click the green **Run workflow** button.
6. Wait a few seconds, then refresh the page — you'll see a new run
   appear with a yellow dot (running) then hopefully a green check
   (succeeded).
7. Click into the run → click the **update-guide** job → expand each step
   to see its output. If it succeeded, go check the Confluence page — you
   should see a new section for that issue key.

**If it fails:** click the red ✕ step to expand it and read the error.
Common ones:
- `401` or `403` from Jira/Confluence → a secret is wrong, or the token
  expired, or your account doesn't have access to that issue/page.
- Error about `mmdc` or Chromium → re-run the job once (transient runner
  issue); if it keeps failing, see the README's "Known gaps" section.
- JSON parsing error mentioning Claude's response → the `ANTHROPIC_API_KEY`
  secret is likely wrong, or the model name in `ANTHROPIC_MODEL` isn't
  valid for your account.

Don't move to Part 6 until a manual run succeeds and you've checked the
Confluence page looks right.

---

## Part 6 — Wire up the real Jira trigger

1. In Jira, open the **Impalas** project.
2. Left sidebar (you may need to scroll down) → **Project settings**.
3. **Automation** → **Create rule**.
4. **Trigger:** search for and select **Issue transitioned**. Click
   **Save**.
5. Still in the trigger's settings area, set:
   - **From status:** leave blank (any status) unless you want to restrict it
   - **To status:** `Checkout QA informal`
6. Click **+ Add** (below the trigger) → **Add condition** → **Project**.
   Set it to **Impalas** (skip this if the rule is already scoped to a
   single project by where you created it).
7. Click **+ Add** → **New action** → search for **Send web request**.
8. Fill in:
   - **Web request URL:**
     `https://api.github.com/repos/YOUR-ORG/YOUR-REPO-NAME/dispatches`
     (replace `YOUR-ORG` and `YOUR-REPO-NAME` with your actual GitHub
     organization/username and repo name)
   - **HTTP method:** `POST`
   - **Headers:** click **Add header** twice:
     - Name: `Authorization` — Value: `Bearer PASTE-YOUR-GITHUB-TOKEN-HERE`
       (the token from Part 3)
     - Name: `Accept` — Value: `application/vnd.github+json`
   - **Web request body:** choose **Custom data**, and paste:
     ```json
     {"event_type": "jira-qa-transition", "client_payload": {"issue_key": "{{issue.key}}"}}
     ```
9. Click **Save**.
10. Give the rule a name at the top, e.g. "Impalas: update QA guide on
    Checkout QA informal".
11. Turn the toggle at the top-right to **ON** (rules are off by default
    when first created).

---

## Part 7 — Confirm it works live

1. Pick a real story in the Impalas project (ideally a low-stakes one for
   this first test).
2. Transition it to **Checkout QA informal**.
3. Within a minute or two, check the **Actions** tab of your GitHub repo —
   a new run should appear automatically (not one you clicked "Run
   workflow" for).
4. If it succeeds, check the Confluence page for the new section.
5. If nothing appears after a few minutes: go back to the Jira Automation
   rule, click **Audit log** (left sidebar inside Automation) — it shows
   every time the rule fired and whether the web request succeeded or
   failed, including the response GitHub sent back.

---

## Ongoing: what you'll need to maintain

- The GitHub token from Part 3 expires on whatever date you picked — mark
  your calendar, regenerate it, and paste the new value into both the
  GitHub secret... actually no: that token lives **inside the Jira
  Automation rule's header**, not in a GitHub secret, so when it expires
  you'll edit the rule in Part 6 step 8 with a fresh token.
- The Atlassian token from Part 2 doesn't expire by default but can be
  revoked from the same page you created it — if things suddenly start
  failing with 401 errors, check it's still listed there.
