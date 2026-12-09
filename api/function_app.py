"""AURA API on Azure Functions (Python v2 programming model).

One HTTP function catches every ``/api/...`` path and hands it to :func:`aura_api.routes.dispatch`,
the same code the laptop dev server runs. Deploying therefore changes the host, not the behavior.

Two app settings decide how it runs (see docs/code-guide.md, "Azure SQL" and "Microsoft sign-in"):

* **Data:** with ``AURA_SQL_CONNECTION`` set, data is kept in Azure SQL (``aura_api/sql_store.py``), shared
  by every running copy of the app and kept across restarts. The connection string signs in with the
  Function App's managed identity (``Authentication=ActiveDirectoryDefault``), so it holds no password.
  Without it, data is kept in ``AURA_DATA_FILE`` or only in memory, which is lost when Azure restarts the
  app and is not shared between copies.
* **Sign-in:** with the app setting ``AURA_AUTH=entra``, the signed-in user arrives in the
  ``X-MS-CLIENT-PRINCIPAL`` header and is matched to a person on the People list (``aura_api/auth.py``).
  Without it, the person acting comes from the ``X-Aura-Person`` header ("Viewing as"). Turn it on only
  once Azure signs people in, and only when this app can be reached through the website alone, or anyone
  could send the header themselves (see docs/code-guide.md, "Microsoft sign-in").

Run locally with Azure Functions Core Tools: ``cd api && func start`` (needs ``local.settings.json``,
copy it from ``local.settings.sample.json``).
"""

import os
import sys
from pathlib import Path

import azure.functions as func

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "engine"), str(HERE)]  # the engine sits beside the API in this repository

from aura_api.routes import dispatch  # noqa: E402
from aura_api.store import Store  # noqa: E402
from aura_engine.jsx import js_json  # noqa: E402

def make_store() -> Store:
    conn_str = os.environ.get("AURA_SQL_CONNECTION")
    if conn_str:
        import mssql_python  # Microsoft's SQL Server driver; needs no separate ODBC install

        from aura_api.sql_store import SqlStore
        return SqlStore(lambda: mssql_python.connect(conn_str))
    return Store(os.environ.get("AURA_DATA_FILE") or None)


store = make_store()
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


@app.route(route="{*path}", methods=["GET", "POST"])
def api(req: func.HttpRequest) -> func.HttpResponse:
    """Every API request. Azure strips nothing: ``req.url`` still contains ``/api/...``."""
    path = "/" + req.url.split("://", 1)[-1].split("/", 1)[-1].split("?", 1)[0]
    body = None
    if req.method == "POST":
        try:
            body = req.get_json()
        except ValueError:
            return func.HttpResponse('{"error":"The request body is not valid JSON."}', status_code=400, mimetype="application/json")
    status, out = dispatch(store, req.method, path, dict(req.params), body, dict(req.headers))
    return func.HttpResponse(js_json(out), status_code=status, mimetype="application/json", charset="utf-8")
