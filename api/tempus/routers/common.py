import logging

from sqlalchemy.orm import Session

from tempus import graph

log = logging.getLogger(__name__)


def project_after_plan(s: Session) -> None:
    """Best effort: a vault write problem must never undo a committed plan."""
    try:
        graph.project(s, scope="live")
        s.commit()
    except OSError as e:
        s.rollback()
        log.warning("vault projection failed: %s", e)
