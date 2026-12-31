"""Backend for the Sheets page in Hermes Desktop, mounted at ``/api/plugins/sheets/``.

The page writes a copy of each grid here while chat access is on, so the agent's sheets_* tools can
read it, and it collects what the agent sent (new grids, proposed changes) from the inbox. Files
live under ``<hermes home>/plugin-data/sheets/`` (see store.py).

Import and export also come through here: the page shows the system dialog, then asks this backend
to read or write the one file the person picked (see picked.py).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException

PLUGIN_DIR = Path(__file__).resolve().parent.parent


def _load(name: str, filename: str):
    """Always from the file: Hermes runs this one again after an update."""
    spec = importlib.util.spec_from_file_location(name, PLUGIN_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


store = _load("hermes_sheets_store", "store.py")
picked = _load("hermes_sheets_picked", "picked.py")

routes = APIRouter()
# What Hermes hands build_router. Its ``services`` belong to the profile of the current request.
_dashboard = None


class _Backend:
    """Hermes mounts the router ``build_router`` returns."""

    def build_router(self, dashboard):
        global _dashboard
        _dashboard = dashboard
        return routes


dashboard_backend = _Backend()


def _data_dir() -> Path:
    """The data folder of the profile this request is for."""
    try:
        path = _dashboard.services.data_dir
    except RuntimeError as exc:  # the plugin is not switched on in that profile
        raise HTTPException(404, str(exc)) from None
    return store.make_data_dir(path)


def _hermes_home() -> Path:
    """That profile's Hermes home, which picked files may not be in."""
    return _data_dir().parent.parent


@routes.get("/inbox")
def inbox() -> dict:
    return {"entries": store.Inbox(_data_dir()).list()}


@routes.post("/inbox/{entry_id}/ack")
def ack(entry_id: str) -> dict:
    return {"removed": store.Inbox(_data_dir()).ack(entry_id)}


@routes.post("/sharing")
def sharing(body: dict = Body(...)) -> dict:
    grids = store.Grids(_data_dir())
    grids.set_sharing(bool(body.get("on")))
    return grids.sharing()


@routes.put("/grids/{grid_id}")
def put_grid(grid_id: str, body: dict = Body(...)) -> dict:
    grids = store.Grids(_data_dir())
    if not grids.sharing()["on"] or str(body.get("id")) != grid_id:
        return {"stored": False}
    return {"stored": grids.put(body)}


@routes.delete("/grids/{grid_id}")
def delete_grid(grid_id: str) -> dict:
    return {"removed": store.Grids(_data_dir()).remove(grid_id)}


@routes.post("/grids/prune")
def prune(body: dict = Body(...)) -> dict:
    keep = body.get("keep") if isinstance(body.get("keep"), list) else []
    return {"removed": store.Grids(_data_dir()).prune([str(k) for k in keep])}


@routes.post("/picked-file/read")
def read_picked_file(body: dict = Body(...)) -> dict:
    return picked.read_text(body.get("path"), _hermes_home())


@routes.post("/picked-file/table")
def read_picked_table(body: dict = Body(...)) -> dict:
    return picked.read_table(body.get("path"), body.get("sheet"), _hermes_home())


@routes.post("/picked-file/write")
def write_picked_file(body: dict = Body(...)) -> dict:
    return picked.write_text(body.get("path"), body.get("text"), _hermes_home())


@routes.post("/picked-file/xlsx")
def write_picked_workbook(body: dict = Body(...)) -> dict:
    return picked.write_xlsx(body.get("path"), body.get("sheet"), _hermes_home())
