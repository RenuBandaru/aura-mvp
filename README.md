# AURA MVP

AURA is a prototype workflow for proposing, reviewing and monitoring AI use cases: a person suggests an
idea, an advisor helps develop it, triage scores the risk, a review panel (and executives for critical
cases) decide, and approved cases go through a pilot and into monitored production.

This repository is the move from the build 27 wireframe (HTML and JavaScript in one page) to:

- a **Python engine** (`engine/aura_engine`) that holds all governance logic,
- a **Python API** (`api/`) that holds the data, knows who is acting and calls the engine. It runs on a
  laptop with plain Python, or on Azure Functions. In Azure it can keep data in Azure SQL, sign people in
  with Microsoft Entra ID and send emails through Microsoft Graph, each turned on by a setting
  (see [Settings in Azure](#settings-in-azure)),
- a **React app** (`web/`, Vite and TypeScript) for the screens.

All data in this repository is invented sample data. Default rules are placeholders, not policy.

## See the app on your laptop

You need Python 3.11 or newer and Node.js 18 or newer. The first time, from the project folder:

```bash
cd web && npm install && npm run build && cd ..   # builds the screens into web/dist
python api/dev_server.py
```

After that, `python api/dev_server.py` is enough. Restart it after any Python change, and run
`npm run build` again after any change in `web/`.

Then open http://localhost:7071. Use **Viewing as** at the top right to act as any of the 24 sample
people: Dana Whitfield (submitter), Elena Duarte (governance lead), Sam Okafor (panel), Margaret Hale
(executive) and so on. Changes are kept in `api/.data/aura.json`; switch Viewing as to Demo admin and use
**Data and demo** to reset to the sample data. Press Ctrl+C in the terminal to stop.

To load your own people and use cases, act as Demo admin and open **Data and demo**: download the CSV
templates, then use Remove sample use cases and tools, Import people, fix any gaps the Rules page reports
(business unit advisors, consult area experts), and Import use cases. People can also be added one at a
time on the **Organization** page (People section). Download a backup before any of these. Real data belongs only in the deployed
app's storage, never in this repository.

While changing the screens, use the live-reloading dev server instead:

```bash
cd web
npm install       # once
npm run dev       # then open http://localhost:5173; keep api/dev_server.py running too
```

`npm run build` refreshes `web/dist`.

### Try the Azure features on your laptop

`dev_server.py` can run the same code paths that Azure uses:

```bash
python api/dev_server.py --sqlite api/.data/aura.db                 # keep data through the SQL store, on SQLite
python api/dev_server.py --sign-in-as you@example.com               # Microsoft sign-in on, as this user
python api/dev_server.py --sign-in-as new@example.com --name "New Person"
```

With `--sign-in-as`, the header shows **Signed in as** instead of Viewing as. The person is matched on the
People list by Entra ID, then by email; someone not on the list is added as a Submitter for the admin to
review. Put an email on the Demo admin person first (Organization page, People) so you can sign in as the
admin. The flags can be combined. Email sending is not tried locally; the tests cover it without sending.

## Run the whole platform in Docker

One container runs the screens, the API and the engine, loaded with the invented sample data. You need
only [Docker Desktop](https://www.docker.com/products/docker-desktop/) (no Python or Node.js). From the
project folder:

```bash
docker compose up --build        # the first build takes a few minutes; then open http://localhost:7071
```

Press Ctrl+C to stop. The data is kept in a Docker volume (`aura-data`) as a SQLite file, through the same
SQL store code that Azure SQL uses, so cases you add are still there next time. To start again from fresh
sample data, run `docker compose down -v`, or act as Demo admin and use **Data and demo**.

Without compose:

```bash
docker build -t aura-mvp .
docker run -p 7071:7071 -v aura-data:/data aura-mvp
```

The image builds the React screens in a Node.js stage, then runs `api/dev_server.py` on Python 3.12 slim,
listening on every address (`--host 0.0.0.0`) so the browser on your computer can reach it. Sign-in, Azure
SQL and email stay off, because their settings are not set in the image. To save the image as one file to
hand in or copy to another computer: `docker save aura-mvp -o aura-mvp.tar`, and on the other computer
`docker load -i aura-mvp.tar`.

## Run the tests

You need Python 3.11 or newer. Node.js is needed only to build the screens, or to compare a golden check
with build 27.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest                   # about 4,800 tests, about 30 seconds
```

Try the engine on its own from a Python prompt (run from the `engine` folder):

```python
import aura_engine as E
NOW = 1793804400000                       # a fixed moment, in milliseconds since 1970
data = E.build_seed(NOW)                  # 18 sample use cases, sample AI tools, rules
case = data["cases"][0]
dana = E.by_id("p_dana")
ctx = {"rules": E.default_rules(), "now": NOW, "rv": 1, "training": data["meta"]["training"]}
[a["label"] for a in E.actions_for(case, dana, ctx)]   # what Dana can do with this case
```

## Settings in Azure

Everything new is off until its setting is added, so a deploy alone changes nothing people see. The full
steps for each (portal, Entra ID and Exchange), and where dev and UAT stand, are in
[docs/maintainer-guide.md](docs/maintainer-guide.md), section 8.

| Setting (Function App unless noted) | What it does | Code-guide section |
| --- | --- | --- |
| `AURA_DATA_FILE` | Keep data in a JSON file. Without it, and without SQL, data is in memory and lost on restart. | |
| `AURA_SQL_CONNECTION` | Keep data in Azure SQL, shared by every running copy of the API. Signs in with the Function App's managed identity, so it holds no password. Run `api/sql/schema.sql` once first. | Azure SQL |
| `AURA_AUTH=entra` | Microsoft sign-in. "Viewing as" is ignored, roles come only from AURA's People list, and unknown people are added as Submitters. | Microsoft sign-in |
| `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` (Static Web App) | The Entra app registration the website signs people in with. Also deploy the website with `deploy/staticwebapp.config.entra.json` in `dist`, with your tenant ID filled in (maintainer guide, section 7). | Microsoft sign-in |
| `AURA_MAIL=graph` | Send the emails AURA records, through Microsoft Graph. Every email is still kept in the Outbox, marked Sent, Not sent or Skipped. | Email |
| `AURA_MAIL_FROM` | The mailbox emails come from. | Email |
| `AURA_MAIL_REDIRECT` | Send every email to this one test address instead, marked [TEST]. Use it in UAT. | Email |
| `AURA_APP_URL` | The site's address, for the "Open in AURA" link in emails. | Email |

Suggested order: Azure SQL (download a backup first, restore it after), then the real People list with your
own email on the Demo admin, then sign-in, then email with `AURA_MAIL_REDIRECT` set.

## Deploy to UAT

`azure-pipelines.yml` deploys UAT from the Azure DevOps project. It runs the tests, packages the API with
the engine beside it, builds the website, and, after an approval on the `AURA-UAT` environment, deploys to
the Function App and Static Web App in the UAT resource group. It signs in through a federated service
connection and fetches the website's upload token during each run, so the repository holds no secrets.

To release: test on dev, merge to `main`, download a backup on UAT, then push `main` to the Azure Repos copy
(`git push bwc main`) and approve the run. Before the first run, set `serviceConnection` in the file to the
service connection's name. Deploys change code only; UAT's data (its data file, or its Azure SQL
database) stays as it is.

## How we know the port is right

- `tests/equivalence`: the build 27 JavaScript engine was run on fixed inputs and every result was
  fingerprinted (4,504 checks: the sample data, every engine function on every sample case, and 90
  repeatable walks of 24 workflow steps each). The Python engine must reproduce every fingerprint.
- `tests/behavior`: the 110 behavior checks that build 27 ran in node, rewritten as readable pytest tests.

See [docs/code-guide.md](docs/code-guide.md) for a tour of the code and how to read it, and
[docs/maintainer-guide.md](docs/maintainer-guide.md) for how to change, test, release and run it.
