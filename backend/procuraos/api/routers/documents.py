"""Document metadata and download."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ...core.permissions import Actor, Perm
from ...db.scoping import get_scoped
from ...integrations.storage import get_store
from ...modules.documents.models import Document
from .. import serializers
from ..deps import current_actor, db_session

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("/{document_id}")
def get_document(
    document_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    actor.require(Perm.RFQ_READ)
    document = get_scoped(
        session, Document, document_id, actor.organization_id, label="document"
    )
    return serializers.document_dict(document)


@router.get("/{document_id}/download")
def download_document(
    document_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> Response:
    actor.require(Perm.RFQ_READ)
    document = get_scoped(
        session, Document, document_id, actor.organization_id, label="document"
    )
    body = get_store().get(document.object_key)
    return Response(
        content=body,
        media_type=document.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{document.original_filename}"',
            "X-Content-SHA256": document.sha256,
        },
    )
