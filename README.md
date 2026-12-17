# Test
# Impalas QA Functional Guide — automation

Keeps one Confluence page up to date automatically: every time an Impalas
story moves to **Checkout QA informal**, this pipeline reads the story,
asks Claude to write the "how to test this" section (plain text, tables,
and a Mermaid flow diagram when the story has a branching validation
process), and publishes that section onto the guide page -- creating it if
the story is new, replacing it if the story has already been documented
before (e.g. after a scope change).

## Why this shape, not Power Automate

The Jira connector and the generic HTTP action in Power Automate are both
premium connectors. Jira's own built-in Automation is free on every plan
(with a monthly rule-run cap) and only needs **Project Administrator** on
the Impalas project to configure -- not full Jira instance admin. That's
the trigger. Everything after the trigger runs here, in GitHub Actions,
using your own personal API tokens.

## Architecture

```mermaid
flowchart LR
    A[Jira: story -> Checkout QA informal] -->|Automation rule: Send web request| B[GitHub repository_dispatch]
    B --> C[GitHub Actions workflow]
    C -->|1. GET issue| D[Jira REST API]
    C -->|2. generate section| E[Claude API]
    C -->|3. render diagram| F[mermaid-cli, local]
    C -->|4/5. upload image + update page| G[Confluence REST API]
```

## One-time setup

### 1. Repo secrets
Settings → Secrets and variables → Actions → **New repository secret**:

| Secret | Where it comes from |
|---|---|
| `JIRA_BASE_URL` | e.g. `https://novartisdevelop.atlassian.net` |
| `JIRA_EMAIL` | your Atlassian account email |
| `JIRA_API_TOKEN` | id.atlassian.com → Security → API tokens → Create. Needs no admin rights, just your own Jira read access. |
| `CONFLUENCE_BASE_URL` | usually `https://novartisdevelop.atlassian.net/wiki` |
| `CONFLUENCE_EMAIL` | same as Jira if it's one Atlassian site |
| `CONFLUENCE_API_TOKEN` | can be the same token as `JIRA_API_TOKEN` on a combined site |
| `CONFLUENCE_PAGE_ID` | open the QA guide page, the number near the end of the URL (`.../pages/210778685958/...`) |
| `ANTHROPIC_API_KEY` | your team's Anthropic API key |

`ANTHROPIC_MODEL` is an optional repo **variable** (not secret), defaults to
`claude-sonnet-5` -- set it if your org's key uses a different model string.

**Data handling note:** this sends the story's summary and description, and
the generated diagram, to Anthropic's API and through GitHub Actions. Mermaid
rendering is done locally in the Actions runner (not via a public rendering
service like Kroki) specifically so the diagram source never leaves this
pipeline. Confirm your repo is private and that sending Jira/Confluence
content through these two destinations is acceptable before wiring up the
Jira trigger.

### 2. The Jira Automation rule
In the **Impalas** project: Project settings → Automation → Create rule.

- **Trigger:** Issue transitioned
- **Condition:** Status → **to** `Checkout QA informal` (add `Project = Impalas`
  as a condition too if the rule isn't already scoped to this project)
- **Action:** Send web request
  - URL: `https://api.github.com/repos/<org>/<repo>/dispatches`
  - Method: `POST`
  - Headers:
    - `Authorization: Bearer <a GitHub PAT with "Contents: write" + "Actions: write" on this repo only>`
    - `Accept: application/vnd.github+json`
  - Body (custom data):
    ```json
    {"event_type": "jira-qa-transition", "client_payload": {"issue_key": "{{issue.key}}"}}
    ```

Store the PAT in Jira Automation's own secret/webhook-credential storage if
your plan offers it, rather than typing it directly into the header field.

### 3. Test before wiring it live
Run the workflow by hand first (Actions tab → "Update Impalas QA Functional
Guide" → Run workflow → paste an issue key, e.g. `LEAP-222840`) and check the
Confluence page before turning the real Jira trigger on.

## Files

- `.github/workflows/update-qa-guide.yml` -- the workflow; also runnable
  manually via `workflow_dispatch`.
- `scripts/generate_qa_guide.py` -- the pipeline itself.
- `scripts/adf_to_text.py` -- flattens Jira's rich-text format for the prompt.
- `scripts/prompt_template.md` -- the actual instructions sent to Claude;
  edit this, not the Python, to change tone or add rules (e.g. a required
  "regression impact" line).
- `scripts/puppeteer-config.json` -- sandbox flags mermaid-cli needs to run
  on GitHub-hosted runners.

## Known gaps to adapt

- `fetch_jira_issue` reads `summary`, `description`, `issuetype`, `status`,
  `components`. If your stories carry the test-relevant detail in a custom
  field (e.g. "Acceptance Criteria"), add its field id to the `fields`
  param and to the dict returned.
- The script assumes one Confluence page holds the whole guide and grows a
  `<h2>` section per story. If you'd rather have one Confluence page **per**
  story (linked from an index), that's a smaller change to
  `update_confluence_page`/`merge_into_page_body` -- say the word and I'll
  adjust it.
- Not yet tested end-to-end against a live Jira/Confluence site (no
  connector access from this chat) -- the logic for merging sections and
  talking to each API is unit-tested, but run the manual trigger once before
  trusting it on real stories.
