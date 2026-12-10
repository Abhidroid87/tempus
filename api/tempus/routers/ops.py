"""Endpoints n8n calls on a timer. Each is safe to call repeatedly."""
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel

from tempus import graph, relay, vault
from tempus.db import get_session
from tempus.services import journal
from tempus.services.review import nightly

router = APIRouter(prefix="/v1", tags=["ops"])


@router.post("/review/nightly")
def nightly_review(use_llm: bool = True, s: Session = Depends(get_session)):
    report = nightly(s, use_llm=use_llm)
    s.commit()
    return report


@router.post("/vault/ingest")
def vault_ingest(s: Session = Depends(get_session)):
    report = vault.ingest(s)
    s.commit()
    return report


@router.post("/vault/project")
def vault_project(scope: Literal["live", "full"] = "live", s: Session = Depends(get_session)):
    written = graph.project(s, scope=scope)
    s.commit()
    return {"written": len(written)}


@router.post("/relay/sync")
def relay_sync(pc_state: Literal["online", "offline"] = "online", s: Session = Depends(get_session)):
    try:
        return relay.sync(s, pc_state=pc_state)
    except (relay.RelayError, OSError) as e:  # network trouble must never break the local loop
        raise HTTPException(502, f"Supabase relay: {e}") from e


@router.get("/relay/check")
def relay_check():
    """Walk the phone <-> PC chain and say which link is broken (tempus relay check)."""
    from tempus import relaycheck

    return relaycheck.run()


@router.get("/relay/status")
def relay_status():
    return {"enabled": relay.enabled()}


class JournalIn(BaseModel):
    did_today: str = ""
    next_ideas: str = ""


@router.get("/goals/{slug}/journal/{day}")
def get_journal(slug: str, day: date, s: Session = Depends(get_session)):
    try:
        return journal.read_journal(s, slug, day)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@router.put("/goals/{slug}/journal/{day}")
def put_journal(slug: str, day: date, body: JournalIn, s: Session = Depends(get_session)):
    try:
        path = journal.write_journal(s, slug, day, body.did_today, body.next_ideas)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    s.commit()
    return {"path": path, **journal.read_journal(s, slug, day)}
