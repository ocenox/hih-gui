"""What the interface shows and does. All rules come from hih-kit; nothing is decided here."""

from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

import yaml
from hih_core import inbox, spec, statemachine, yamlio
from hih_core.docs import page
from hih_core.store import RuleError, Store, StoreError, open_store
from hih_core.store.common import MANAGED

ADR_STATUS = ("proposed", "accepted", "superseded", "deprecated")
SECTIONS = {
    "title": "Title",
    "requirement": "Requirement",
    "acceptance_criteria": "Acceptance criteria",
    "applied_decisions": "Applied ADRs",
    "implementation": "Implementation",
    "falsification_criteria": "Falsification criteria",
    "assumptions": "Assumptions",
    "open_questions": "Open questions",
    "expected_annotations": "Expected annotations",
    "knowledge_context": "Context",
    "work_item": "Ticket",
    "covered_items": "Covered tickets",
    "participants": "Participants",
    "base_commit": "Code state",
}


class ServiceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _rev(value) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _one_line(e: Exception) -> str:
    return " ".join(str(e).split())


class Service:
    def __init__(self, roots: list[Path], user: str):
        self.roots = [Path(r).resolve() for r in roots]
        self.actor = {"kind": "human", "name": user}
        self._lock = threading.Lock()

    # -- reading ------------------------------------------------------------------

    def _store(self, index) -> Store:
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(self.roots):
            raise ServiceError("Project not found", 404)
        return open_store(self.roots[index])

    def state(self) -> dict:
        return {"user": self.actor["name"], "projects": [self._project(i) for i in range(len(self.roots))]}

    def _project(self, index: int) -> dict:
        root = self.roots[index]
        out = {
            "index": index,
            "name": root.name,
            "path": str(root),
            "error": None,
            "tasks": [],
            "hihs": [],
            "adrs": [],
            "changes": self._changes(root),
        }
        try:
            store = open_store(root)
            out["name"] = store.config().get("project", root.name)
            out["tasks"] = inbox.items(store)
            states = spec.status_machine()["states"]
            out["hihs"] = [
                {
                    "id": h["id"],
                    "title": h.get("title", ""),
                    "status": h.get("status"),
                    "phase": states.get(h.get("status"), {}).get("phase"),
                    "blocked": bool(h.get("blocked")),
                    "version": h.get("version"),
                }
                for h in store.all_hihs()
            ]
            out["adrs"] = sorted(
                ({"id": a["id"], "title": a.get("title", ""), "status": a.get("status")} for a in store.adl()),
                key=lambda a: str(a["id"]),
            )
        except (StoreError, RuleError, yaml.YAMLError, OSError, ValueError) as e:
            out["error"] = _one_line(e)
        return out

    @staticmethod
    def _changes(root: Path) -> list[str]:
        """Uncommitted files below `.hih/` and `hih/`; empty without Git."""
        try:
            proc = subprocess.run(
                ["git", "-C", str(root), "status", "--porcelain", "-uall", "--", ".hih", "hih"],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        return [line[3:] for line in proc.stdout.splitlines()] if proc.returncode == 0 else []

    def docs(self, index: int) -> str:
        return page.build(self._store(index))[0]

    def hih(self, index: int, hih_id: str) -> dict:
        store = self._store(index)
        doc, thread = store.load_hih(hih_id), store.load_thread(hih_id)
        state = spec.status_machine()["states"][doc["status"]]
        editable = "human" in (state.get("editable_by") or [])
        waiting = statemachine.open_items(thread) if doc.get("blocked") else set()
        return {
            "rev": _rev([doc, thread]),
            "id": doc["id"],
            "title": doc.get("title", ""),
            "status": doc["status"],
            "status_text": state.get("description", ""),
            "version": doc["version"],
            "blocked": bool(doc.get("blocked")),
            "editable": editable,
            "options": inbox.options(doc, store.adl()),
            "adr_status": {a["id"]: a.get("status") for a in store.adl()},
            "sections": [
                {"key": k, "label": label, "value": doc.get(k), "yaml": yamlio.dumps(doc[k]) if k in doc else ""}
                for k, label in SECTIONS.items()
                if k in doc or (editable and k in ("applied_decisions", "assumptions", "open_questions"))
            ],
            "thread": [{**m, "waiting": m["id"] in waiting} for m in thread],
            "log": doc.get("status_log", []),
        }

    def adr(self, index: int, adr_id: str) -> dict:
        store = self._store(index)
        for path, front, body in store.adr_files():
            if isinstance(front, dict) and front.get("id") == adr_id:
                used_by = [
                    {"id": h["id"], "title": h.get("title", ""), "status": h.get("status")}
                    for h in store.all_hihs()
                    if adr_id in {d.get("adr") for d in h.get("applied_decisions", [])}
                ]
                revision = store.revisions().get(adr_id)
                return {
                    "rev": _rev([front, body, revision and revision[1:]]),
                    "front": front,
                    "body": body.strip("\n"),
                    "file": store.rel(path),
                    "revision": revision
                    and {
                        "title": str(revision[1].get("title", "")),
                        "body": revision[2].strip("\n"),
                        "file": store.rel(revision[0]),
                    },
                    # an accepted ADR stays in force; changes to it are a revision, not a proposal
                    "statuses": [s for s in ADR_STATUS if s != "proposed" or front.get("status") != "accepted"],
                    "others": [a["id"] for a in store.adl() if a["id"] != adr_id],
                    "used_by": used_by,
                }
        raise ServiceError(f"{adr_id} not found", 404)

    # -- writing ------------------------------------------------------------------

    def act(self, name: str, data: dict) -> dict:
        """Run one action. `rev` is the state the human saw; a newer one is never overwritten."""
        action: Callable[[Store, dict], None] | None = getattr(self, f"_do_{name}", None)
        if action is None:
            raise ServiceError("Unknown action", 404)
        index, id_ = data.get("project"), str(data.get("id") or "")
        with self._lock:
            store = self._store(index)
            load = self.adr if name.startswith("adr_") else self.hih
            if load(index, id_)["rev"] != data.get("rev"):
                raise ServiceError(
                    f"{id_} has changed in the meantime, for example by an agent. Nothing was saved.",
                    409,
                )
            action(store, data)
            return load(index, id_)

    @staticmethod
    def _text(data: dict, key: str, what: str) -> str:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ServiceError(f"{what} is missing")
        return value.strip()

    def _do_adr_status(self, store: Store, data: dict) -> None:
        status = data.get("status")
        if status not in ADR_STATUS:
            raise ServiceError("Unknown status")
        if status == "accepted" and data["id"] in store.revisions():
            store.accept_adrs([data["id"]])
            return
        store.write_adr(data["id"], status=status, superseded_by=data.get("superseded_by") or None)

    def _do_adr_reject(self, store: Store, data: dict) -> None:
        store.reject_revision(data["id"])

    def _do_adr_text(self, store: Store, data: dict) -> None:
        store.write_adr(data["id"], title=self._text(data, "title", "Title"), body=self._text(data, "body", "Text"))

    def _do_hih_section(self, store: Store, data: dict) -> None:
        key = data.get("key")
        if key not in SECTIONS or key in MANAGED:
            raise ServiceError("Unknown section")
        text = str(data.get("yaml") or "")
        if key == "title":
            value = self._text(data, "yaml", "Title")
        else:
            try:
                value = yamlio.loads(text) if text.strip() else None
            except yaml.YAMLError as e:
                raise ServiceError(f"Not valid YAML: {_one_line(e)}") from None
        store.update_hih(data["id"], {key: value}, self.actor)

    def _do_hih_question(self, store: Store, data: dict) -> None:
        answer = self._text(data, "answer", "Answer")
        questions = [dict(q) for q in store.load_hih(data["id"]).get("open_questions", [])]
        question = next((q for q in questions if q["id"] == data.get("question")), None)
        if question is None:
            raise ServiceError("Question not found", 404)
        question.update(answer=answer, resolved=True)
        store.update_hih(data["id"], {"open_questions": questions}, self.actor)

    def _do_hih_status(self, store: Store, data: dict) -> None:
        name = data.get("transition")
        option = next((o for o in inbox.options(store.load_hih(data["id"]), store.adl()) if o["name"] == name), None)
        if option is None:
            raise ServiceError("This status change is not possible right now")
        reason = str(data.get("reason") or "").strip() if option["takes_reason"] else ""
        if option["needs_reason"] and not reason:
            raise ServiceError("Reason is missing")
        inbox.decide(store, data["id"], name, self.actor, reason=reason or None)

    def _do_hih_message(self, store: Store, data: dict) -> None:
        message = {"type": "comment", "author": self.actor, "body": self._text(data, "body", "Text")}
        if data.get("in_reply_to"):
            message.update(type="answer", in_reply_to=str(data["in_reply_to"]))
        store.message(data["id"], message)
