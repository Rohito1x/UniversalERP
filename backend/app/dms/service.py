"""Phase 10D/E Document Management, Versioning, Approvals, E-Signature & Collaboration services."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.business.file_security import validate_and_sanitize_document
from app.business.storage import (
    assert_key_belongs_to_tenant,
    build_document_storage_key,
    get_object_storage,
)
from app.core.exceptions import AppError
from app.dms.models import (
    CollabConversation,
    CollabMessage,
    DmsDocument,
    DmsDocumentAccessLog,
    DmsDocumentApproval,
    DmsDocumentVersion,
    DmsFolder,
    DmsSignatureEvent,
    DmsSignatureRequest,
)
from app.dms.signature_adapter import UnconfiguredESignatureAdapter


class FolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    parent_folder_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None


class ConversationCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=180)
    channel_type: str = Field(default="project", pattern="^(project|department|direct)$")
    project_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None


class MessageCreate(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)
    mentions: list[str] = Field(default_factory=list)


def create_folder(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: FolderCreate
) -> DmsFolder:
    f = DmsFolder(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        parent_folder_id=payload.parent_folder_id,
        project_id=payload.project_id,
        created_by=actor_user_id,
    )
    session.add(f)
    session.flush()
    session.refresh(f)
    session.commit()
    return f


def upload_document_version(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    raw_bytes: bytes,
    filename: str,
    title: str | None = None,
    document_id: uuid.UUID | None = None,
    folder_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    category: str = "general",
    entity_type: str = "general",
    entity_id: uuid.UUID | None = None,
) -> tuple[DmsDocument, DmsDocumentVersion]:
    """Validate, hash (SHA-256), store privately in S3, and version a document."""
    sanitized = validate_and_sanitize_document(raw_bytes=raw_bytes, raw_filename=filename)
    digest = sanitized.sha256_hex
    ext = sanitized.extension
    storage_key = build_document_storage_key(tenant_id, category, ext)
    assert_key_belongs_to_tenant(storage_key, tenant_id)
    get_object_storage().put_object(
        key=storage_key, data=sanitized.data, content_type=sanitized.mime_type
    )

    if document_id is not None:
        doc = session.get(DmsDocument, document_id)
        if doc is None or doc.tenant_id != tenant_id:
            raise AppError(
                code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404
            )
        # New version resets approval status so approved docs cannot be silently altered.
        doc.current_version += 1
        doc.approval_status = "draft"
        ver_num = doc.current_version
    else:
        doc = DmsDocument(
            tenant_id=tenant_id,
            folder_id=folder_id,
            project_id=project_id,
            entity_type=entity_type,
            entity_id=entity_id,
            title=(title or filename).strip()[:220],
            category=category,
            current_version=1,
            approval_status="draft",
            owner_user_id=actor_user_id,
        )
        session.add(doc)
        session.flush()
        ver_num = 1

    ver = DmsDocumentVersion(
        tenant_id=tenant_id,
        document_id=doc.id,
        version_number=ver_num,
        filename=sanitized.original_filename[:240],
        content_type=sanitized.mime_type,
        storage_key=storage_key,
        sha256_checksum=digest,
        size_bytes=sanitized.file_size,
        uploaded_by=actor_user_id,
    )
    session.add(ver)
    session.add(
        DmsDocumentAccessLog(
            tenant_id=tenant_id,
            document_id=doc.id,
            actor_user_id=actor_user_id,
            action=f"upload_v{ver_num}",
        )
    )
    session.flush()
    session.refresh(doc)
    session.refresh(ver)
    session.commit()
    return doc, ver


def decide_document_approval(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    approver_user_id: uuid.UUID,
    document_id: uuid.UUID,
    decision: str,
    comments: str | None = None,
) -> DmsDocument:
    doc = session.get(DmsDocument, document_id)
    if doc is None or doc.tenant_id != tenant_id:
        raise AppError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    if decision not in ("approved", "rejected", "revision_requested"):
        raise AppError(code="INVALID_DECISION", message="Unsupported decision.", status_code=400)
    doc.approval_status = decision
    session.add(
        DmsDocumentApproval(
            tenant_id=tenant_id,
            document_id=doc.id,
            version_number=doc.current_version,
            approver_user_id=approver_user_id,
            decision=decision,
            comments=comments,
        )
    )
    session.flush()
    session.refresh(doc)
    session.commit()
    return doc


def create_signature_request(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    document_id: uuid.UUID,
    signer_email: str,
) -> DmsSignatureRequest:
    doc = session.get(DmsDocument, document_id)
    if doc is None or doc.tenant_id != tenant_id:
        raise AppError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    ver = session.execute(
        select(DmsDocumentVersion).where(
            DmsDocumentVersion.tenant_id == tenant_id,
            DmsDocumentVersion.document_id == doc.id,
            DmsDocumentVersion.version_number == doc.current_version,
        )
    ).scalar_one_or_none()
    if ver is None:
        raise AppError(code="VERSION_MISSING", message="Document version missing.", status_code=404)
    dispatch = UnconfiguredESignatureAdapter().request_signature(
        document_sha256=ver.sha256_checksum, signer_email=signer_email, title=doc.title
    )
    req = DmsSignatureRequest(
        tenant_id=tenant_id,
        document_id=doc.id,
        version_number=ver.version_number,
        signer_email=signer_email.strip().lower(),
        document_sha256=ver.sha256_checksum,
        provider_status=dispatch.status,
        status="pending",
    )
    session.add(req)
    session.flush()
    session.add(
        DmsSignatureEvent(
            tenant_id=tenant_id,
            request_id=req.id,
            event_type="requested",
            details={"provider_status": dispatch.status, "sha256": ver.sha256_checksum},
        )
    )
    session.refresh(req)
    session.commit()
    return req


def create_conversation(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: ConversationCreate,
) -> CollabConversation:
    conv = CollabConversation(
        tenant_id=tenant_id,
        title=payload.title.strip(),
        channel_type=payload.channel_type,
        project_id=payload.project_id,
        department_id=payload.department_id,
        created_by=actor_user_id,
    )
    session.add(conv)
    session.flush()
    session.refresh(conv)
    session.commit()
    return conv


def post_message(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: MessageCreate,
) -> CollabMessage:
    conv = session.get(CollabConversation, conversation_id)
    if conv is None or conv.tenant_id != tenant_id:
        raise AppError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    msg = CollabMessage(
        tenant_id=tenant_id,
        conversation_id=conv.id,
        author_user_id=actor_user_id,
        body=payload.body.strip(),
        mentions=payload.mentions,
    )
    session.add(msg)
    session.flush()
    session.refresh(msg)
    session.commit()
    return msg


def soft_delete_message(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    message_id: uuid.UUID,
) -> dict[str, Any]:
    msg = session.get(CollabMessage, message_id)
    if msg is None or msg.tenant_id != tenant_id:
        raise AppError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    msg.is_deleted = True
    msg.body = "[deleted]"
    msg.updated_at = datetime.now(tz=UTC)
    session.flush()
    session.commit()
    return {"id": str(msg.id), "is_deleted": True}
