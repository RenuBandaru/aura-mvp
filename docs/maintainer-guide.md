# AURA maintainer guide

<p class="sub">AURA v1.0 · December 2026 · updated December 16, 2026</p>

This guide is for the team that runs and changes AURA after handover. It explains how the code is put
together, where each kind of change is made, how to test and release a change, how to set up and look
after a running copy in Azure, and who can do what in the app.

### How to use this guide

| If you want to | Read |
| --- | --- |
| Understand how AURA is built | Sections 1 to 3, then the glossary (section 13) for any unfamiliar term |
| Change the code and test it | Sections 5 and 6 |
| Release a change to dev or UAT | Section 7 |
| Set up or check the database, Microsoft sign-in or email in Azure, and see where they stand today | Section 8 |
| Add people and understand roles and sign-in | Section 9 |
| Look after a running copy | Sections 10 to 12 |

Two other documents sit beside this one. The code guide (`docs/code-guide.md`) is the place to start if
you are new to the code: it walks through one action step by step and lists the engine modules in
reading order. The README covers running AURA on a laptop or in Docker.

Two environments are mentioned throughout. **Dev** is the copy the team deploys by hand to try changes.
**UAT** (user acceptance testing) is the copy deployed by the pipeline for people to test before real use.

All data in this repository is invented sample data. The default rules (tiers, quorums, review days,
questions, controls) are placeholder values for the demo, not anyone's policy. Real people and use cases
belong only in a deployed copy's storage, never in the repository.

Other files in the repository mention "the wireframe" and "build 27". Section 14 explains what they are, and
where those files are out of date.

**New in this update (December 16, 2026):** section 7 now explains where the code lives and how to deploy
to dev and UAT. Section 8 (Azure setup for the database, sign-in and email, with where each one stands)
and section 9 (people, roles and sign-in) are new. Sections 10 to 14 were sections 8 to 12.

## Contents

1. [Architecture](#1-architecture)
2. [Folder map](#2-folder-map)
3. [Data model and storage](#3-data-model-and-storage)
4. [Configuration](#4-configuration)
5. [Making changes](#5-making-changes)
6. [Testing](#6-testing)
7. [Build and deploy](#7-build-and-deploy): where the code lives, dev, UAT
8. [Azure setup: database, sign-in and email](#8-azure-setup-database-sign-in-and-email): status and next steps
9. [People, roles and sign-in](#9-people-roles-and-sign-in)
10. [Running it day to day](#10-running-it-day-to-day)
11. [Security notes](#11-security-notes)
12. [Known limits](#12-known-limits)
13. [Glossary](#13-glossary)
14. [Background: the wireframe and build 27](#14-background-the-wireframe-and-build-27)

## 1. Architecture

```
Browser: React app (web/)             screens only
    |  HTTP, JSON, /api/...
    v
API (api/aura_api)                    who is acting, load and save, views, email
    |  plain function calls              host: api/dev_server.py or api/function_app.py
    v
Engine (engine/aura_engine)           all governance logic; no database, network or clock
```

There are three layers, and each one has a single job.

- **The engine** decides everything about the workflow: which actions a person can take on a case, what
  each action does, triage and scoring, quorums, deadlines, the audit hash chain, and the text of every
  email. It is a library of pure functions. It takes dictionaries in, returns new dictionaries, and never
  changes what it was given.

- **The API** knows who is acting, loads and saves the data, asks the engine for answers, and shapes them
  for the screens (`views.py`). It is the only layer that sends email, and only when it is turned on.

- **The React app** only shows things. It draws buttons and dialogs from the list of actions the API
  sends, and it never decides who may act or what is missing.

Two rules keep this split intact. They are also in `CLAUDE.md` and `AGENTS.md`:

1. Put no governance rules in React. If a screen needs a decision, add it to the engine or to
    `api/aura_api/views.py` and have the screen show the answer.
2. Give the engine no input or output. Time comes in as `ctx["now"]`, and emails go into the case's
    `outbox` list. The API does the rest.

### The two hosts

`api/aura_api/routes.py` has one function, `dispatch(store, method, path, query, body, headers)`. Both
hosts call it, so the laptop, Docker and Azure all run the same code:

| Host | Used for | Storage |
| --- | --- | --- |
| `api/dev_server.py` | Laptop and Docker. Uses only the Python standard library. Also serves the built React app from `web/dist`. | JSON file (`api/.data/aura.json`), or SQLite with `--sqlite`, or memory with `--memory` |
| `api/function_app.py` | Azure Functions (Python v2 model). One HTTP function catches every `/api/...` path. | Azure SQL with `AURA_SQL_CONNECTION`, a JSON file with `AURA_DATA_FILE`, or memory |

In Azure, the React app is served by an Azure Static Web App, and the Function App is its API.

### One request

1. The React app calls `/api/...` through `web/src/api.ts`. While sign-in is off, it sends the person
    picked in **Viewing as** in the `X-Aura-Person` header.
2. `routes.dispatch` finds the route, works out who is acting (`acting_person`), and runs the handler
    inside `store.request()`. On Azure SQL, this reloads the data if another copy of the API saved first.
3. The handler is a function in `service.py`, `people_admin.py` or `org.py`. A change asks the engine for
    the new case (`E.perform(...)`) and saves it. The engine refuses anything not allowed by raising
    `EngineError`.
4. If email is on, `mailer.send_new` sends the emails this request added to any outbox.
5. Errors become JSON: `400` with the engine's message, `404`, `401` when not signed in, `409` when
    another copy saved at the same moment, and `500` for a bug. A `500` prints the traceback to the
    server log and gives the browser no details.

## 2. Folder map

| Path | What it holds | Change it when |
| --- | --- | --- |
| `engine/aura_engine/` | The governance engine. Module list in [code-guide.md, section 3](code-guide.md#3-the-modules-in-reading-order). | Workflow behavior changes |
| `engine/aura_engine/data/default_rules.json` | The rules a new or reset copy starts with | The shipped defaults change |
| `engine/aura_engine/seed.py` | The invented sample cases, tools, files and training records | The demo data changes |
| `engine/reference/` | The original JavaScript engine (build 27) that the Python engine was checked against | **Never.** It is kept only as history. |
| `api/aura_api/routes.py` | Every URL, listed at the top of the file | Adding an endpoint |
| `api/aura_api/service.py` | One function per thing the app can do | Adding or changing an endpoint |
| `api/aura_api/views.py` | Shapes engine data for screens: queue, list rows, case page, live form checks | A screen needs a new derived value |
| `api/aura_api/people_admin.py` | People page, CSV templates and imports, backup and restore, sign-in matching | People or data administration changes |
| `api/aura_api/org.py` | Business units, departments, advisors and consult-area experts | The organization model changes |
| `api/aura_api/rules_admin.py` | Rules page checks: usage, deletability, item checks, what-if | The rules editor changes |
| `api/aura_api/store.py` | In-memory and JSON-file store; `migrate()` for older saved data | The saved data shape changes |
| `api/aura_api/sql_store.py` | The same store on Azure SQL or SQLite; `schema()` makes the tables | The table layout changes (rare) |
| `api/aura_api/auth.py`, `mailer.py` | Reading the Entra sign-in header; sending through Microsoft Graph | Sign-in or email changes |
| `api/sql/schema.sql` | Generated from `sql_store.schema("mssql")`. A test checks they match. | Only by regenerating it |
| `api/requirements.txt` | Packages the Azure Functions host installs | Dependency upgrades |
| `web/src/App.tsx` | The frame: header, navigation, and the page switch | Adding a page |
| `web/src/pages/` | One file per page | Changing a page |
| `web/src/components/` | Shared pieces. `ActionDialog.tsx` and `fields.tsx` draw any action's form. `FormEditor.tsx` is the use case form. | Shared UI changes |
| `web/src/api.ts`, `state.ts`, `types.ts` | API calls, shared app state and hash routing, data shapes | Rarely |
| `web/src/styles.css` | All styling, with light and dark themes | Look and feel |
| `tests/behavior/` | Readable workflow tests, one short story each | With any engine change |
| `tests/equivalence/` | Golden fingerprints of engine results | When engine output changes on purpose |
| `tests/api/` | API tests through `dispatch`, run on both stores | With any API change |
| `azure-pipelines.yml` | Azure DevOps pipeline that tests, builds and deploys UAT | The release process changes |
| `Dockerfile`, `docker-compose.yml` | The whole app in one container with sample data | The local run changes |
| `deploy/staticwebapp.config.entra.json` | Static Web App config that requires sign-in | Turning on sign-in |
| `CLAUDE.md`, `AGENTS.md` | Standing rules for AI coding assistants working in this repository. Keep them the same. | The rules change |

## 3. Data model and storage

### The data set

The whole data set is one dictionary:

| Key | What it is |
| --- | --- |
| `cases` | Use cases (see below) |
| `tools` | The AI tool catalog: `id`, `name`, `vendor`, `status`, `purpose`, `ownerId`, `history`, `outbox` and more |
| `files` | Uploaded evidence files: `id`, `caseId`, `name`, `type`, `size`, `data` (the content) |
| `rules` | The current rules (see below) without the organization |
| `versions` | Every saved version of the rules: `n`, `at`, `by`, `reason`, `summary`, `json` |
| `org` | Business units with their departments and advisors, and the expert for each consult area (`org.py` describes the shape) |
| `people` | The People list. Roles come only from here, never from Entra. |
| `meta` | Demo clock offset (`clockOffsetMs`), training records (`training`), recent admin events (`adminLog`), email results (`mailLog`), and when the data was seeded |

Keys use camelCase names (`submitterId`, `panelNotes`) so the API can send them to
React unchanged.

### A use case

The main keys, as built by `forms.new_case` and the actions:

| Key | Meaning |
| --- | --- |
| `id`, `title`, `idea` | `UC-1001` and up; the title and the original idea |
| `stage` | One of `suggestion`, `use_case`, `vetting`, `panel`, `exec`, `pilot`, `production`, `closed` (`constants.STAGES`) |
| `tier` | `low`, `moderate`, `high` or `critical`, set by scoring |
| `submitterId`, `advisorId`, `unitId` | People and the business unit row |
| `form` | Every answer on the use case form |
| `triage`, `scoring` | Guardrail results and the risk score, each stamped with the rules version (`rv`) used |
| `vetting`, `consults`, `panelNotes`, `panelDecision`, `execDecision` | Review records |
| `attestations`, `evidenceItems` | Control confirmations and evidence |
| `pilot`, `production`, `measurements`, `acceptance` | After approval: pilot, KPIs and accepted risks |
| `audit` | The audit trail. Each entry has `ts`, `actor`, `action`, `note`, and `prev` and `hash` for the chain. |
| `outbox` | Every email this case produced: `to`, `subject`, `body`, `ts` |

To see a real example, build the seed in a Python prompt (see the README) and print a case.

### The rules

`rules.default_rules()` returns the defaults from `default_rules.json`. Its main sections are
`questions`, `rules` (guardrails, conditions, required controls, minimum tier rules and points),
`controls`, `tiers`, `quorum`, `execQuorum`, `deadlines`, `pilotDays`, `reviewCadenceDays`, `readiness`,
`consultAreas`, `trainings` and `goals`. A rule's `when` is a list of terms that must all hold; the format
is described at the top of `rules.py` and in `matching.py`.

The rules a case is judged by are the saved rules plus the organization (`Store.rules`, which calls
`org.merged_rules`).

### Storage

| Store | Where the data goes | How it saves |
| --- | --- | --- |
| `Store` with a path | One JSON file | The whole file, written to a temporary file and then swapped in, so a crash never leaves half a file |
| `Store` without a path | Memory only | Lost when the process stops |
| `SqlStore` | Azure SQL, or SQLite locally | Only the rows that changed, in one transaction |

The SQL tables (`api/sql/schema.sql`) hold each case, tool, file, person and rules version as one row
with the item as JSON text. `rules`, `meta` and `org` are rows of `aura_settings`. `aura_state` holds a
revision number. A new field on a case, the form, the rules or the organization therefore needs no
schema change.

With several copies of the API running, each request first checks the revision. If another copy saved
since, it reloads. A save only goes through if the revision has not moved; otherwise the API answers
409 and the person tries again.

### Older saved data

Two functions bring older data up to date when it is loaded:

- `store.migrate()` (API) handles the data set. For example, it renamed `adviserId` to `advisorId` and
  moved business units from the rules into `org`.

- `rules.norm_rules()` (engine) handles saved rules. Each migration sets a `migN` flag so it runs only once.

Audit entries are never rewritten. Their hashes would no longer verify.

## 4. Configuration

All settings are environment variables (Function App application settings in Azure). Everything is off
until its setting is added.

| Setting | Effect | Default |
| --- | --- | --- |
| `AURA_SQL_CONNECTION` | Keep data in Azure SQL, signing in as the Function App's managed identity | Not set: JSON file or memory |
| `AURA_DATA_FILE` | Keep data in this JSON file (when SQL is not set) | Not set: memory |
| `AURA_AUTH=entra` | Microsoft sign-in. "Viewing as" is ignored. | Off |
| `AURA_MAIL=graph` | Send the recorded emails through Microsoft Graph | Off: record only |
| `AURA_MAIL_FROM` | The mailbox emails come from | |
| `AURA_MAIL_REDIRECT` | Send every email to this one address instead, marked [TEST] | |
| `AURA_APP_URL` | The site address, for the "Open in AURA" link in emails | |
| `AURA_FIXED_NOW` | A fixed clock in milliseconds. For tests only. | Real clock |
| `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` | On the Static Web App: the Entra app registration it signs people in with | |

`dev_server.py` takes `--host`, `--port`, `--memory`, `--sqlite FILE`, `--sign-in-as EMAIL`, `--name` and
`--entra-id` (`python api/dev_server.py --help`). The Azure setup steps for each feature are in
[section 8](#8-azure-setup-database-sign-in-and-email).

The **demo clock** on the Data and demo page moves the app's "now" forward so deadlines and reminders can
be shown. It is stored in `meta.clockOffsetMs`. Reset it to 0 before real use.

## 5. Making changes

Start every change the same way: run `python -m pytest`, make the change, then run the tests again.
Commit the tests with the code they cover.

### Change a rule, question, control, quorum or deadline for a running copy

You don't need a code change for this. The admin edits the rules on the **Rules** page. Each save checks
the draft (`rules_admin.check`), asks for a reason, and stores a new numbered version in `versions`, so
every earlier version can be viewed and loaded again. Open cases keep the score they had until the
governance lead or admin uses **Re-score**. Rules can be exported and imported as JSON on the same page.

Business units, departments, advisors and consult-area experts are on the **Organization** page.

### Change the defaults that ship with the code

Edit `engine/aura_engine/data/default_rules.json`. The defaults are used by a new installation and by
**Reset rules** on the Data and demo page, not by a running copy's saved rules. Then:

1. Run the tests. Golden checks that depend on the rules will fail, which is expected. Update them as
    described in [section 6](#6-testing).
2. If the change renames or restructures something that saved rules already contain, add a migration
    to `norm_rules` with a new `migN` flag, so existing copies are brought up to date when they load.

### Change what an action does, or who can take it

1. Find the action in `engine/aura_engine/actions.py` (`actions_for`). This decides who sees it, at
    which stage, and which fields its dialog has.
2. Find the matching `do_<action id>` method in `engine/aura_engine/perform.py`. This applies it. Use
    `self.log(...)` for the audit trail and `self.mail(...)` for emails.
3. Add or change a test in `tests/behavior/`. Use the helpers in `tests/behavior/helpers.py`
    (`get`, `run`, `vote`, `fresh`, `throws`).
4. Update the golden checks it affects (section 6), and say why in the commit message.

### Add a new action

Do the same as above, with a new `A("my_action", "Button label", fields=[...])` in `actions_for` and a
new `do_my_action` method. You don't need to change the API or React: the case page shows every action
the engine returns, and `components/ActionDialog.tsx` draws its fields. The field types React knows are
`hidden`, `note`, `termgaps`, `textarea`, `number`, `select`, `checks`, `measures`, `stkblock`,
`smetable`, `overrides`, `support` and `panelnotes` (`components/fields.tsx`). A new field type needs a
new `case` there.

### Add a field to the use case form

The form fields are listed in `forms.FORM_FIELDS` and `forms.blank_form`. The form screen is
`web/src/components/FormEditor.tsx`. If the field affects scoring or what is missing, put that logic in
the engine (`matching.py`, `triage.py`) or `views.py`, not in React. Check the use case CSV import and
template in `people_admin.py`. Older cases simply lack the key, so read it with `.get()`.

### Add an endpoint and a screen

1. Write the function in `service.py`, or `people_admin.py` for admin features. It takes
    `(store, pid, ...)`. Check the person's role there, and raise `EngineError` with a message for people
    when they can't do it. Wrap changes in `with store.lock:` and call `store.save()`.
2. Add the route to `ROUTES` in `routes.py`, and to the endpoint list at the top of that file. Put
    fixed paths above patterns that would also match (see `/api/cases/export`).
3. Add a test in `tests/api/`. API tests run on both the memory store and the SQL store.
4. In React, call it with `get<T>('/path')` or `post<T>('/path', body)` from `api.ts`, and add the
    response shape to `types.ts`. Add a page in `pages/`, a `case` in `page()` in `App.tsx`, and a
    navigation entry if needed. Call `changed()` from `useApp()` after a change, so lists reload.

### Change the saved data shape

Add the change to `store.migrate()` so data saved before the change still loads, including restored
backups. Add a test that loads old-shaped data. If a new field needs looking up in SQL, add a column in
`sql_store.schema()`, regenerate the script with
`python -c "import sys; sys.path[:0]=['engine','api']; from aura_api.sql_store import schema_script; open('api/sql/schema.sql','w').write(schema_script())"`,
and plan how to add the column to the existing database. Most changes need neither.

### Change the look

Use `web/src/styles.css`, and keep the project palette: navy `#004677`, yellow `#ffc20e`, light
blue-grey `#b2c7d6` and grey `#aaaaaa`. Check both the light and dark themes. There are no automated
screen tests, so click through the pages you changed.

### Coding conventions

Use US spelling, plain words and sample data only. When a value ends up in an email, an audit entry, an
error message or a hash, use the helpers in `engine/aura_engine/jsx.py` (see
[code-guide.md, section 5](code-guide.md#5-why-jsxpy-exists)). Every engine docstring names the build 27
JavaScript function it came from. Keep that line on existing functions; new functions don't need one.

## 6. Testing

```bash
pip install -r requirements-dev.txt
python -m pytest                       # about 4,800 tests, about 30 seconds
python -m pytest tests/behavior        # workflow stories
python -m pytest tests/api             # the API, on both stores
python -m pytest tests/equivalence -x  # golden checks, stop at the first failure
cd web && npm run typecheck            # TypeScript check of the React app (npm run build also does it)
```

| Suite | What it proves |
| --- | --- |
| `tests/behavior/` | Workflow rules, as short readable stories. Start here to learn the rules. |
| `tests/api/` | Endpoints, permissions, imports, backup and restore, sign-in, email (never really sent: the tests replace `mailer.graph_send`), and the SQL store's reloads and conflicts |
| `tests/equivalence/` | 4,504 fingerprints of engine results: the sample data, engine functions on every sample case, and 90 repeatable walks of 24 workflow steps |

There are no browser or screen tests. Check UI changes by hand.

### The golden checks

`golden.json` started as a recording of the original JavaScript engine (build 27), made by `record.js`, and proved
the Python port matched it exactly. Since then, every intended change has been rebaselined into it from
the Python engine. **Running `record.js` again would undo those changes** (366 checks differ today). Use
it only to see what the original engine did.

The golden checks now catch unintended changes. Any change to an email's text, an audit entry, an error
message, a score or the sample data shows up as a failing check, named like `walk:UC-1012:4`.

When a change is intended:

1. Run the tests and read the failures. Make sure every failing check is one your change should affect.
    A failure you can't explain is a bug.
2. Rebaseline from the Python engine, from the repository root:

    ```bash
    python - <<'EOF'
    import json, sys
    sys.path[:0] = ["tests/equivalence", "engine"]
    import test_golden as G
    for ch in G.CHECKS:
       if ch["kind"] == "seed":
           ch["digest"] = G.digest(G.seed())
       elif ch["kind"] == "fn":
           got = G.run_fn_check(ch)
           ch.pop("error", None); ch.pop("digest", None)
           if "error" in got: ch["error"] = got["error"]
           else: ch["digest"] = G.digest(got["ok"])
       else:
           for i, st, out, _ in G.replay(ch):
               st.pop("error", None); st.pop("digest", None)
               st.update(out)
    with open("tests/equivalence/golden.json", "w", encoding="utf-8") as f:
       json.dump(G.GOLDEN, f, ensure_ascii=False, separators=(",", ":"))
    EOF
    ```

    On unchanged code this rewrites `golden.json` byte for byte, so `git diff` shows only the checks your
    change moved.
3. In the commit message, say which checks changed and why.

To see one check's full Python result, run `python tests/equivalence/test_golden.py walk:UC-1012:4:7`.

The golden checks now work as a regression safety net. `engine/reference/` and `record.js` are history:
AURA v1.0 doesn't use them to run, build or test.

## 7. Build and deploy

### Where the code lives

The code lives in **Azure Repos**, in the Azure DevOps project `PSU_AI_Capstone`. When `main` changes
there, `azure-pipelines.yml` runs: the tests, the build, then a deploy to UAT that waits for an approval.

To work on the code, clone the repository from Azure DevOps (**Repos**, then **Clone**), make changes on a
branch, open a pull request in Azure DevOps, and merge it to `main`. Merging starts the pipeline. If you
don't want UAT updated yet, reject the run on the approval screen; the code is merged either way.

If someone has the code in another copy (for example a clone on their own laptop that they worked in),
they bring Azure Repos up to date by pushing to it. Git calls each copy it can push to a **remote**, and
gives it a short name. `git remote -v` lists them. To add Azure Repos as a remote named `bwc`, copy the
clone URL from Azure DevOps (**Repos**, then **Clone**) and run `git remote add bwc <clone URL>`. Then:

```
git checkout main
git pull
git push bwc main
```

### The pipeline

The pipeline is defined in `azure-pipelines.yml`, at the top of the repository. Azure DevOps runs it
every time `main` changes in Azure Repos. Each run does five things, in this order:

1. **Test.** It runs `python -m pytest` on Python 3.13. If any test fails, the run stops here.
2. **Build the website.** It builds the React app (`npm ci && npm run build`) on Node.js 20.
3. **Package the API.** It copies `api/function_app.py`, `host.json`, `requirements.txt`, `aura_api` and
    `engine/aura_engine` into one folder, installs the packages in `api/requirements.txt` into it, and
    zips it.
4. **Wait for approval.** It pauses until someone approves the run on the `AURA-UAT` environment.
5. **Deploy.** It uploads the zip to the UAT Function App and the website to the UAT Static Web App.

The pipeline signs in to Azure through a federated service connection and fetches the Static Web App's deploy token
during the run, so the repository holds no secrets. The names of the service connection, resource group,
Function App and Static Web App are variables at the top of the file. Change them for a new environment.

A deploy changes code only. The data in Azure SQL or the data file stays as it is.

### Deploying to dev (by hand)

Dev has no pipeline. It is deployed from a laptop with the Azure CLI (`az login` first) and Node.js. Set
`REPO` to the repository folder, and use the dev names (resource group, Function App, Static Web App).

1. **Back up** dev on **Data and demo**.
2. **API.** Put the API and engine side by side in a zip and upload it:
    ```
    cd "$REPO" && git checkout main && git pull
    rm -rf ~/aura-deploy/dev && mkdir -p ~/aura-deploy/dev
    cp -R api/function_app.py api/host.json api/requirements.txt api/aura_api engine/aura_engine ~/aura-deploy/dev/
    cd ~/aura-deploy/dev && zip -r ../aura-dev.zip . -x '*__pycache__*'
    az functionapp deployment source config-zip -g <resource group> -n <function app> --src ../aura-dev.zip --build-remote true
    ```
    It is done when it prints a block of JSON with `"complete": true` (2 to 5 minutes).
3. **Website.** Build it, add the sign-in file if sign-in is set up for this site (see
    [Microsoft sign-in](#84-microsoft-sign-in)), and upload it:
    ```
    cd "$REPO"/web && npm install && npm run build
    sed 's/TENANT_ID/<tenant ID>/' ../deploy/staticwebapp.config.entra.json > dist/staticwebapp.config.json
    npx @azure/static-web-apps-cli deploy ./dist --env production \
        --deployment-token "$(az staticwebapp secrets list -n <static web app> -g <resource group> --query properties.apiKey -o tsv)"
    ```
    `npm run build` empties `dist`, so the `sed` line must run after every build. Leave it out only if the
    site should be open without sign-in. "Found configuration file" in the output confirms the file went up.
4. **Check** the site, the Storage card on **Data and demo**, and the Outbox if email is on.

### Deploying to UAT (pipeline)

First time only:

1. In Azure DevOps, **Project settings**, then **Service connections**: create an Azure Resource Manager
    connection (workload identity federation) to the UAT resource group. Put its name in
    `serviceConnection` at the top of `azure-pipelines.yml`.
2. **Pipelines**, then **New pipeline**: pick Azure Repos Git, the repository, and "Existing Azure Pipelines
    YAML file", `/azure-pipelines.yml`.
3. **Pipelines**, then **Environments**: open `AURA-UAT` (created by the first run), then **Approvals and
    checks**, and add the people who approve releases.

Every release:

1. Test the change on dev.
2. Download a backup on the UAT site (**Data and demo**, as an admin).
3. Merge the change to `main` in Azure Repos, or push `main` to it. This starts the pipeline.
4. In Azure DevOps, **Pipelines**: wait for the Build stage to pass, then approve the Deploy stage.
5. Check the UAT site, then the Outbox if email is on.

**Sign-in on UAT needs one more pipeline step.** The pipeline builds the website without
`staticwebapp.config.json`, so a site deployed by the pipeline has no sign-in lock. Before turning on
sign-in for UAT, add a step to the Build stage that writes the file into `web/dist` from a pipeline
variable holding the tenant ID (for example `AURA_TENANT_ID`), after `npm run build`. Without it, the next
pipeline run would remove UAT's sign-in. This step is not built yet.

### Rolling back

Revert the commit on `main` and release again. Deploys don't touch data, so this is usually enough. If
the release migrated saved data into a new shape that the old code doesn't understand, restore the
backup from step 2 of the release as well. Cases changed since then would be lost, so note them first.

### Docker

`docker compose up --build` runs everything in one container with the sample data, on SQLite in a
volume. It is meant for demos and for trying changes. Production runs on Azure Functions and Static Web
Apps.

### Dependencies

| Part | Pinned in | Notes |
| --- | --- | --- |
| Engine | `pyproject.toml` | Python 3.11 or newer, standard library only |
| API on Azure | `api/requirements.txt` | `azure-functions`, `mssql-python`, `azure-identity` |
| Local server | nothing | Standard library only |
| Tests | `requirements-dev.txt` | `pytest` |
| React | `web/package.json`, `web/package-lock.json` | React 18, Vite 5, TypeScript 5, with exact versions |

To upgrade, change the version, run all the tests and `npm run build`, click through the main pages, and
release as usual. `azure-pipelines.yml` and the Function App use Python 3.13, and the `Dockerfile` uses
3.12. Change them together when you move Python versions.

## 8. Azure setup: database, sign-in and email

AURA runs on Azure as two parts: a **Function App** (the API, with the engine inside) and a **Static Web
App** (the website). There is one of each per environment, plus an Azure SQL database once SQL is on.

Three features are switched on with settings, one at a time, in this order: Azure SQL, then Microsoft
sign-in, then email. Each one is off until its setting is added, so deploying code alone never turns
anything on. The settings are listed in [section 4](#4-configuration).

Some steps need a Bradford White administrator, because they change Entra ID or Exchange for the whole
company. Those steps are marked **(IT)**. Everything else can be done by anyone with Contributor rights on
the resource group.

Real values (tenant ID, client IDs, site addresses, mailbox) are not kept in this repository. Keep them
with the team's handover notes.

### 8.1 Where things stand

As of December 16, 2026:

| | Dev | UAT |
| --- | --- | --- |
| Code | Deployed by hand from `main` | Deployed by the pipeline |
| Azure SQL | **On.** Database created, tables made, the Function App has read and write access, `AURA_SQL_CONNECTION` set, backup restored. | Not started. Follow 8.2. |
| Microsoft sign-in | **On.** App registration (single tenant), client secret, sign-in file deployed, admin consent granted by IT, and `AURA_AUTH=entra` set on December 16. People sign in with Microsoft, and the header shows "Signed in as". | Not started. Needs the pipeline step in section 7 first. |
| Email | **Not started.** **Waiting on (IT):** the mailbox and Exchange permission. | Not started. |

The dev client secret expires on **June 15, 2027**. See 8.4, "When the client secret expires".

Every website deploy to dev must include the `sed` line (section 7), or sign-in is switched off again.

### 8.2 Azure SQL

What it does: AURA keeps its data in an Azure SQL database instead of a file, so the data survives
restarts and every running copy of the API sees the same data. AURA signs in to the database as the
Function App's **managed identity**, so there is no database password anywhere.

1. **Back up** the site: **Data and demo**, then **Backup**, then download.
2. **Create the database.** In the portal, **Create a resource**, then **SQL Database**.
    - Resource group: the environment's group. Database name: for example `aura-uat-db`.
    - Server: **Create new** (for example `aura-uat-sql`). Authentication: **Use Microsoft Entra-only
        authentication**, and set an Entra admin. An Entra group is easiest to hand over; the admin can be
        changed later on the server's **Microsoft Entra ID** page.
    - Workload environment: **Development**. Compute + storage: **Basic** (2 GB is plenty). Check it again
        after changing the workload environment.
    - Backup storage redundancy: **Locally-redundant**.
    - Networking: **Public endpoint**. **Allow Azure services and resources to access this server: Yes**.
        **Add current client IP address: Yes**.
    - Security: Microsoft Defender for SQL **Not now**. Leave the rest as it is.
3. **Turn on the Function App's identity.** Function App, **Settings**, **Identity**, **System assigned**,
    Status **On**, Save.
4. **Create the tables.** Open the database, then **Query editor**, and sign in with your Entra account.
    Paste the contents of `api/sql/schema.sql` **without the `GO` lines** and run it.
5. **Give AURA access.** In the Query editor, with the Function App's name:
    ```
    CREATE USER [aura-uat-api] FROM EXTERNAL PROVIDER;
    ALTER ROLE db_datareader ADD MEMBER [aura-uat-api];
    ALTER ROLE db_datawriter ADD MEMBER [aura-uat-api];
    ```
    This makes a database user for the identity, allowed to read and write rows but not to change tables.
6. **Point AURA at the database.** Function App, **Settings**, **Environment variables**, **+ Add**:
    `AURA_SQL_CONNECTION` =
    `Server=tcp:<server>.database.windows.net,1433;Database=<database>;Encrypt=yes;Authentication=ActiveDirectoryDefault`.
    Click **Apply**, then **Apply** and **Confirm** at the bottom. The app restarts.
7. **Check.** Reload the site. The Storage card at the bottom of **Data and demo** (as the Demo admin)
    should say "Saved in the Azure SQL database". If it still says "file", the setting was not saved: check
    the name and the second Apply, then **Restart** the Function App.
8. **Restore** the backup from step 1 on **Data and demo**. Restart the Function App and check that the
    data is still there.

If the site shows an error after step 6, delete the setting to go back to the old storage.

### 8.3 Looking at the database

The tables are described in [section 3](#3-data-model-and-storage). In short: one row per use case
(`aura_cases`), AI tool (`aura_tools`), file (`aura_files`), person (`aura_people`) and rules version
(`aura_versions`), each holding the item as JSON in `body`. `aura_settings` has three rows (`rules`,
`meta`, `org`), and `aura_state` holds one revision number.

To look: open the database in the portal, then **Query editor**, and sign in. If it says "Your IP address
isn't allowed", click the **Allowlist IP** link it shows and wait a minute. Old addresses can be removed
on the server's **Security**, **Networking** page. VS Code's MSSQL extension also works, with Entra sign-in.

Useful queries:

```
-- Use cases, in list order
SELECT item_id, JSON_VALUE(body, '$.title') AS title, JSON_VALUE(body, '$.stage') AS stage,
       JSON_VALUE(body, '$.tier') AS tier
FROM aura_cases ORDER BY sort_order;

-- People, in list order (the order matters, see section 9)
SELECT sort_order, JSON_VALUE(body, '$.name') AS name, JSON_VALUE(body, '$.role') AS role, email, entra_id
FROM aura_people ORDER BY sort_order;

-- How many of each
SELECT (SELECT COUNT(*) FROM aura_cases) AS cases, (SELECT COUNT(*) FROM aura_people) AS people;

-- Current revision (goes up by one on every save)
SELECT revision FROM aura_state;
```

**Look, don't edit.** Change data only through AURA (its screens, imports, and Backup and Restore).
Editing rows by hand skips AURA's checks and the audit trail, and an edited case fails **Verify audit
trail**.

### 8.4 Microsoft sign-in

What it does: people sign in with their Microsoft work account. Entra only says **who** someone is. What
they may do comes from their role on AURA's People list (section 9).

How it works: the Static Web App signs the person in with Entra, then passes their identity to the API in
the `X-MS-CLIENT-PRINCIPAL` header on every request. With `AURA_AUTH=entra`, the API reads that header,
finds the person on the People list, and ignores "Viewing as". `staticwebapp.config.json` makes every page
need a sign-in, points the website at the app registration, and turns off the other sign-in options Azure offers by default. People
sign in once; the browser keeps them signed in until the session ends or they click Sign out.

Who can sign in: accounts in the tenant the app is registered in, and that tenant's **guests**. People
from another organization (for example a university account) need to be invited as guests first, in
**Entra ID**, **Users**, **New user**, **Invite external user** (IT).

Steps:

1. **People first.** On **Organization**, put a real work email on the **Demo admin** person, and add the
    people who will use AURA with their roles (section 9). The email must be the address they sign in with.
2. **Register the app.** **Microsoft Entra ID**, **App registrations**, **New registration**:
    - Name: for example `AURA uat`. Supported account types: **Single tenant only**.
    - Redirect URI: platform **Web**, `https://<site address>/.auth/login/aad/callback`. The site address
        is on the Static Web App's Overview page. This is the only address Microsoft will send people back
        to after sign-in.
    - Register. From **Overview**, note the **Application (client) ID** and **Directory (tenant) ID**.
    - **Authentication** (or **Authentication (Preview)**, **Settings**): tick **ID tokens**, Save. The ID
        token is the signed note that says who signed in.
    - **Certificates & secrets**, **New client secret**: pick an expiry, **Add**, and copy the **Value**
        at once (it is shown only once). Write down the expiry date.
3. **Admin consent (IT).** **App registrations**, the app, **API permissions**, **Grant admin consent for
    (your organization)**, Yes. The app asks only for `User.Read` (sign-in and basic profile). Until this is
    done, everyone sees "Approval required". The button needs the Cloud Application Administrator or Global
    Administrator role; owning the app or the resource group is not enough.
4. **Website settings.** Static Web App: **Hosting plan** must be **Standard**. **Environment variables**:
    `AZURE_CLIENT_ID` = the client ID, `AZURE_CLIENT_SECRET` = the secret value. **APIs**: the Function App
    must be linked as the backend, so the API can only be reached through the website.
5. **Sign-in file.** Deploy the website with `staticwebapp.config.json` in `dist`, made from
    `deploy/staticwebapp.config.entra.json` with the tenant ID filled in (section 7). The tenant ID is not
    committed to the repository.
6. **Test the website.** In a private window, open the site. It should go to Microsoft sign-in and come
    back to AURA (still showing "Viewing as").
7. **Turn it on in the API.** Function App, **Environment variables**: `AURA_AUTH` = `entra`. Apply.
8. **Test again.** Reload the private window. The header should say "Signed in as" with your name.

Do step 7 only after step 6 works. With `AURA_AUTH` on and no sign-in on the website, every request is
refused.

**When the client secret expires**, sign-in stops working. Before the date: on the app registration,
create a new secret, paste its value into `AZURE_CLIENT_SECRET` on the Static Web App, then delete the old
secret.

**Problems:**

- "Approval required": step 3 is not done.

- "AADSTS50011" or "redirect URI mismatch": the redirect URI in step 2 does not match the site address.

- "Your email is linked to a different Microsoft account in AURA": use **Unlink** on that person.

- Someone who is on the People list arrives as a new Submitter instead: the email they signed in with
  differs from the one on their record. Delete the new Submitter record, correct the email on their
  original record, and ask them to sign in again.

### 8.5 Email

What it does: AURA records every email on the case and in the **Outbox** in any case. With email on, the
API also sends each new one through Microsoft Graph from one shared mailbox, as the Function App's managed
identity. Resets, restores and imports never send.

1. **Find the identity's IDs.** **Microsoft Entra ID**, **Enterprise applications**, change the
    Application type filter to **Managed Identities**, open the Function App. Note the **Application ID**
    and **Object ID**.
2. **Mailbox and permission (IT).** In Exchange Online:
    - Create a shared mailbox, for example `aura-uat@<domain>`.
    - Let the identity send from that mailbox only, with Exchange RBAC for Applications, in Exchange Online
        PowerShell:
        ```
        New-ServicePrincipal -AppId <Application ID> -ObjectId <Object ID> -DisplayName "AURA uat"
        New-ManagementScope -Name "AURA uat mailbox" -RecipientRestrictionFilter "PrimarySmtpAddress -eq '<mailbox>'"
        New-ManagementRoleAssignment -App <Application ID> -Role "Application Mail.Send" -CustomResourceScope "AURA uat mailbox"
        Test-ServicePrincipalAuthorization -Identity <Application ID> -Resource <mailbox>
        ```
        The test should say the role applies to the AURA mailbox, and not to any other mailbox.
    - Do **not** grant `Mail.Send` in Entra ID. That would let AURA send as anyone in the company.
3. **Settings.** Function App, **Environment variables**:
    - `AURA_APP_URL` = the site address (adds an "Open in AURA" link).
    - `AURA_MAIL_REDIRECT` = one test address. Every email then goes only there, marked [TEST]. Keep it on
        dev and UAT.
    - `AURA_MAIL_FROM` = the mailbox.
    - `AURA_MAIL` = `graph`, last. Apply.
    The first two can be added at any time; nothing is sent until `AURA_MAIL` is set.
4. **Test.** Submit a use case. On the **Outbox**, the email should show **Sent**, and it should arrive at
    the redirect address. Hover over **Not sent** to see the reason (usually a permission problem in step 2).
    **Skipped** means nobody involved has an email on the People list.

To stop sending at any time, delete `AURA_MAIL`. Emails are then only recorded again.

### 8.6 What to do next

Dev:

1. (IT) Create the dev mailbox and Exchange permission (8.5 step 2). Then set `AURA_MAIL_FROM` and
    `AURA_MAIL` (8.5 step 3) and test.

UAT:

1. Azure SQL (8.2).
2. Add the sign-in step to the pipeline (section 7). Register the UAT app; (IT) consent; settings; then
    `AURA_AUTH` (8.4).
3. Email with `AURA_MAIL_REDIRECT` set (8.5).

Then decide whether UAT, dev, or both are kept after handover. Running only one is fine; the steps are the
same for either.

## 9. People, roles and sign-in

### One person, one role

Every person on the People list has exactly one role, and every permission comes from it. The roles are
Submitter, Adoption advisor, Governance lead, Panel reviewer, Subject matter expert, Process stakeholder,
AI Governance Team member, Auditor (read-only) and Demo admin.

- The **Demo admin** manages rules, people, the organization and data. It cannot submit, vet, or vote on
  a use case. This keeps setup apart from decisions: whoever can change the rules and roles should not
  also approve cases. There can be several admins; the original **Demo admin** person can't be deleted
  and always keeps the admin role.

- The **Governance lead** runs the process: vets, chairs the panel, finalizes, sends reminders.

- **Panel reviewers** and governance leads vote at panel review. **AI Governance Team members** decide
  Critical cases and cases the panel sends up.

- The **Auditor** sees everything and changes nothing.

- Each use case also has an **owner** (named on the form, or the submitter). That is per case, not a role.

With sign-in off, "Viewing as" lets anyone act as anyone, which is how the demo works. With sign-in on,
each person is fixed to their one role. To test several roles, use several people.

### The order of the list matters

Where the workflow needs one governance lead, it uses the **first governance lead on the list**. That
person gets "Ready for vetting", "Response received", control attestation and "finalize" emails, and is
the default advisor for a business unit with no advisor. Other leads can still vet, vote and finalize,
but don't get those emails.

There is no reorder button. New people are added at the end, and an import keeps everyone's place. To
make someone the first lead, change the role of every lead above them (for example to Panel reviewer), or
delete those people. To check the order, see the People list, or the people query in 8.3.

All governance leads and panel reviewers on the list count toward the panel quorum, so remove or change
sample people before real use.

### Adding people

As the Demo admin, on **Organization**:

- **Add person**: name, **Work email** (the address they sign in with), role, business unit, and title or
  area. Each email can be on only one person.

- **Edit** to change a role or email. **Delete** is blocked for anyone named on a use case or AI tool;
  change their role instead.

Or in bulk, on **Data and demo**, **Import people**, from a CSV with columns such as name, work email,
role, business unit and title. People are matched by Entra ID, then email, then name. Choose **Keep them**
to leave people who are not in the file, or **Remove them** to delete them (the Demo admin and anyone
named on a use case always stay). Download a backup first.

### What happens at sign-in

When someone signs in, AURA looks for them on the People list:

1. By their **Entra ID** (the object ID Microsoft gives each account), if AURA has seen them before.
2. Otherwise by **email**, ignoring capitals. On the first match AURA saves their Entra ID on the person,
    so later sign-ins match even if the email changes. The People list then shows "Signed in with
    Microsoft".
3. Otherwise AURA **adds them as a new Submitter**, marked "Added at first sign-in", and notes it in the
    admin events. Anyone in the tenant can therefore sign in and submit ideas. The admin reviews new
    people on the People list and changes their role if needed; saving them clears the mark.

If an email on the list is already linked to a different Entra account, sign-in is refused with a message
to ask the admin. **Unlink** on the People list clears the link, so the next sign-in is matched by email
again. A sign-in without an email address is refused.

Roles never come from Entra groups. Being in an Entra group gives no rights in AURA.

## 10. Running it day to day

These tasks are done in the app by an admin (anyone with the Demo admin role). The original Demo admin
person can't be deleted, and every people import keeps it.

| Task | Where |
| --- | --- |
| Back up everything, or restore a backup | Data and demo: Download backup, Restore backup |
| Add or change people, import people from CSV | Organization (People), Data and demo |
| Set up business units, advisors and experts | Organization |
| Change rules | Rules |
| Re-score open cases after a rules change | Rules (governance lead or admin) |
| Send reminders now | Outbox (governance lead or admin) |
| Check the audit trail has not been changed | Audit log: Verify audit trail |
| See whether email is on and what was sent | Data and demo, and Outbox |

Other things to know:

- **Backups.** The backup is the whole data set as one JSON file, including uploaded files. Take one
  before every release and before any import. Azure SQL also keeps its own automatic backups.

- **Errors.** A server error prints a traceback to the Function App's log. The browser shows only "Something
  went wrong on the server."

- **People who sign in for the first time** are added as Submitters and marked for the admin to review
  on the People list (section 9).

- **An email linked to a different Entra ID** blocks sign-in until the admin uses **Unlink** on the People list.

- **The Entra client secret** on the app registration expires (dev: June 15, 2027). Before it does,
  create a new one and update `AZURE_CLIENT_SECRET` on the Static Web App (section 8.4).

- **Reset to sample data, Reset the rules and Remove sample use cases and tools** on the Data and demo
  page replace or remove data. Take a backup first.

## 11. Security notes

- **Roles come only from AURA's People list.** Entra only says who someone is.

- **With sign-in on, the API trusts the `X-MS-CLIENT-PRINCIPAL` header.** The Function App must be
  reachable only through the Static Web App (a linked backend), or anyone could send that header. With
  sign-in off, anyone who can reach the site can act as anyone, which is fine only for a demo.

- **No secrets in the repository.** Azure SQL and Graph use the Function App's managed identity. The
  pipeline uses a federated service connection.

- **Email** can only be sent from the one mailbox that Exchange's role-based access control allows
  (section 8.5). Never grant `Mail.Send` across the whole tenant.

- **The audit trail** is hash-chained. **Verify** detects an edited entry, but it doesn't stop someone
  with database access from rewriting the whole chain. Protect the database.

- **Uploads** are limited to 2 MB by the API, and the engine applies its own evidence limit. Files are
  stored with the data, not scanned.

## 12. Known limits

- **Whole data set in memory.** Each copy of the API loads the whole data set, and the JSON store writes
  all of it on every save. This suits hundreds of cases. Much larger volumes would need the store to read
  and write per item.

- **One change at a time.** With several copies of the API, two saves at the same moment give the second
  person a 409 and ask them to try again.

- **No screen tests**, and no automated accessibility checks.

- **The demo features stay in the app.** Viewing as appears whenever sign-in is off. The demo clock, the
  tamper demo and Reset to sample data are admin-only. Decide whether to remove them before production use.

- **Email is one way.** Replies to AURA's emails are not read.

- **Defaults are placeholders.** Review every tier, quorum, deadline, question and control before real use.

## 13. Glossary

| Term | Meaning |
| --- | --- |
| Suggestion, use case | An idea, and the same idea once its owner develops it into a full form |
| Adoption advisor | The person assigned to a business unit who helps submitters |
| Governance lead | Vets cases, runs the queue, re-scores, sends reminders |
| Vetting | The lead's check before review. There is no reject at this step. |
| Triage, guardrail | Automatic checks on the answers. A guardrail cannot be waived. |
| Condition | Something that must be cleared before approval. Conditions can be cleared. |
| Scoring, tier | Points from the answers give Low, Moderate, High or Critical. Minimum tier rules can raise a tier, never lower it. |
| Panel, quorum | Reviewers who vote. The quorum is how many firm votes a tier needs. |
| AI Governance Team (`exec`) | Executives who decide every Critical case and any case the panel sends up |
| Consult | A question to a subject matter expert or process stakeholder |
| Control, attestation, evidence | A safeguard the case claims, someone's confirmation of it, and the files behind it |
| Pilot, production | After approval: a time-boxed trial with KPIs, then monitored use with scheduled reviews |
| Outbox | Every email AURA produced, recorded whether or not it was sent |
| Rules version (`rv`) | The numbered version of the rules a score or decision used |
| Viewing as | The switcher in the header that lets anyone act as any person. It appears only while Microsoft sign-in is off, for demos. |
| Demo admin | The role that manages rules, people, the organization and data. It does not act on use cases. |
| Dev, UAT | The two Azure copies: dev is deployed by hand to try changes, UAT by the pipeline for testing before real use |
| Function App, Static Web App | The two Azure parts of each copy: the API (with the engine inside) and the website |
| Managed identity | An identity Azure gives the Function App, so it can sign in to Azure SQL and send email without a password |
| Tenant, Entra ID | An organization's Microsoft directory of accounts, and the Microsoft service that signs people in to it |
| App registration | The record in Entra ID that lets the website sign people in with Microsoft |
| Azure Repos, pipeline | Where the code lives in Azure DevOps, and the automatic test, build and deploy that runs when `main` changes |
| Build 27 | The last build of the wireframe, which v1.0 was ported from. Its engine is kept in `engine/reference/` as history. See section 14. |
| Wireframe | The single-page HTML and JavaScript prototype of AURA that came before this code. See section 14. |

## 14. Background: the wireframe and build 27

Other files in this repository mention "the wireframe" and "build 27": the README, `CLAUDE.md`, `AGENTS.md`,
code-guide.md, `engine/reference/README.md` and the engine docstrings. You don't need either one to run or
change AURA v1.0. This section explains what they are and corrects what those files now get wrong.

### What they are

Before this code existed, AURA was a wireframe: a single web page of HTML and JavaScript that ran the whole
workflow in the browser, with sample data and no server or database. It went through numbered builds, and
build 27 was the last one. AURA v1.0 is a port of build 27 to a React app, a Python API and a Python engine.

### Why the other files mention them

The port was checked closely against build 27, and most of the repository's documentation was written
during the port:

- Build 27's JavaScript engine, sample data and checks were copied unchanged into `engine/reference/`.

- `record.js` ran that engine on fixed inputs to make the first `golden.json`, which proved the Python
  engine gave the same results.

- The 110 checks build 27 ran in Node.js were rewritten as the pytest stories in `tests/behavior/`.

- Each engine docstring names the JavaScript function it replaced, so the two could be read side by side.

### What still matters in v1.0

- The data set keeps build 27's shape and camelCase key names, so the API sends it to React unchanged.

- `engine/aura_engine/jsx.py` still copies some JavaScript behavior (truthiness, number formatting, JSON
  text, dates in New York time). Keep using it. Changing it would change email text, audit entries and
  audit hashes.

- `engine/reference/` stays frozen. Never edit it.

### Misconceptions to correct

| Other files say | What is true in v1.0 |
| --- | --- |
| The Python engine "must give exactly the same results as build 27" (`CLAUDE.md`, `AGENTS.md`), and "must reproduce every fingerprint" (README) | The Python engine is now the reference. Intended changes have been rebaselined into `golden.json`, and 366 checks differ from build 27 today. The golden checks catch unintended changes to v1.0, not differences from build 27. |
| `engine/reference/` is "the specification" the Python engine is tested against (`CLAUDE.md`, `AGENTS.md`, `engine/reference/README.md`) | It is history. Where v1.0 and build 27 differ, v1.0 is right. |
| `record.js` is used "to regenerate `golden.json`" (`engine/reference/README.md`) | Never regenerate `golden.json` with `record.js`. It would undo every change made since the port. Rebaseline from the Python engine (section 6). Use `record.js` only to see what build 27 did. |
| code-guide.md "assumes you know the AURA workflow from the wireframe" | You don't need the wireframe. Learn the workflow from `tests/behavior/` and the glossary (section 13). |
| Node.js is needed "to compare a golden check with build 27" (README) | That comparison is only for history. Otherwise Node.js is needed only to build the React app. |
| `tests/behavior/` holds "the 110 build 27 behavior checks" (`CLAUDE.md`, `AGENTS.md`, README) | They started as those checks. They now describe how v1.0 behaves, and they change along with it. |

`CLAUDE.md` and `AGENTS.md` are also read by AI coding assistants, so until they are corrected, an assistant
may treat build 27 as the rule. Tell it that v1.0 and this guide win.

<p class="foot">AURA maintainer guide, December 2026, updated December 16, 2026. All names and data in AURA are invented sample data; default rules are placeholders, not policy.</p>
