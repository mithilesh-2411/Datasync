"""Exception management service (05-api-blueprint.md §9)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import OrganizationContext
from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.core.enums import (
    Classification,
    DetailType,
    ExceptionCategory,
    ExceptionHistoryAction,
    ExceptionStatus,
    MemberRole,
    SortOrder,
)
from app.core.errors import ConflictError, ErrorCode, NotFoundError, ValidationAppError
from app.core.pagination import Page, escape_like, normalize_search_query, resolve_sort_column
from app.models.exceptions import ExceptionComment, ExceptionHistory, ExceptionRecord
from app.models.identity import OrganizationMember, User
from app.models.reconciliation import ReconciliationDetail, ReconciliationJob, ReconciliationResult
from app.schemas.exceptions import (
    ExceptionActorRef,
    ExceptionAssigneeRef,
    ExceptionCommentOut,
    ExceptionDetail,
    ExceptionHistoryOut,
    ExceptionJobRef,
    ExceptionListItem,
    ExceptionResultRef,
)
from app.schemas.reconciliation import ResultDetailOut
from app.services.audit_service import record_audit_event
from app.services.notification_service import notify_exception_assigned

# Exact transition graph from docs/phase-01/05-api-blueprint.md §9.3.
ALLOWED_TRANSITIONS: dict[ExceptionStatus, tuple[ExceptionStatus, ...]] = {
    ExceptionStatus.OPEN: (ExceptionStatus.IN_PROGRESS, ExceptionStatus.RESOLVED),
    ExceptionStatus.IN_PROGRESS: (ExceptionStatus.RESOLVED,),
    ExceptionStatus.RESOLVED: (ExceptionStatus.CLOSED, ExceptionStatus.REOPENED),
    ExceptionStatus.CLOSED: (ExceptionStatus.REOPENED,),
    ExceptionStatus.REOPENED: (ExceptionStatus.IN_PROGRESS, ExceptionStatus.RESOLVED),
}

NOTE_REQUIRED_TARGETS: frozenset[ExceptionStatus] = frozenset(
    {ExceptionStatus.RESOLVED, ExceptionStatus.CLOSED, ExceptionStatus.REOPENED}
)

EXCEPTION_SORT_ALLOWLIST = {
    "updated_at": ExceptionRecord.updated_at,
    "created_at": ExceptionRecord.created_at,
    "status": ExceptionRecord.status,
    "id": ExceptionRecord.id,
}


def available_transitions_for(current_status: str) -> list[ExceptionStatus]:
    return list(ALLOWED_TRANSITIONS.get(ExceptionStatus(current_status), ()))


def _user_ref_dict(user: User | None) -> ExceptionAssigneeRef | None:
    if user is None:
        return None
    return ExceptionAssigneeRef(id=user.id, full_name=user.full_name, email=user.email)


def _actor_ref(user: User | None) -> ExceptionActorRef | None:
    if user is None:
        return None
    return ExceptionActorRef(id=user.id, full_name=user.full_name)


def list_exceptions(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    status_filter: ExceptionStatus | None = None,
    category: ExceptionCategory | None = None,
    job_id: int | None = None,
    assignee_id: int | None = None,
    unassigned: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    sort_by: str = "updated_at",
    sort_order: SortOrder = SortOrder.DESC,
    page: int = 1,
    page_size: int = 20,
) -> Page[ExceptionListItem]:
    """Return a paginated, tenant-scoped exception inbox with zero N+1 queries."""

    if assignee_id is not None and unassigned:
        raise ValidationAppError(
            "Cannot combine assignee_id with unassigned=true.",
            code=ErrorCode.VALIDATION_ERROR,
            details=[{"field": "unassigned", "message": "Provide either assignee_id or unassigned=true, not both."}],
        )

    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=EXCEPTION_SORT_ALLOWLIST,
        default_key="updated_at",
        sort_order=sort_order,
    )

    stmt = (
        select(
            ExceptionRecord,
            ReconciliationJob.name.label("job_name"),
            ReconciliationResult.record_key.label("record_key"),
            User,
        )
        .join(ReconciliationJob, ReconciliationJob.id == ExceptionRecord.job_id)
        .join(ReconciliationResult, ReconciliationResult.id == ExceptionRecord.result_id)
        .outerjoin(User, User.id == ExceptionRecord.assignee_id)
        .where(ExceptionRecord.organization_id == org_ctx.organization_id)
    )

    if status_filter is not None:
        stmt = stmt.where(ExceptionRecord.status == status_filter.value)
    if category is not None:
        stmt = stmt.where(ExceptionRecord.category == category.value)
    if job_id is not None:
        stmt = stmt.where(ExceptionRecord.job_id == job_id)
    if assignee_id is not None:
        stmt = stmt.where(ExceptionRecord.assignee_id == assignee_id)
    if unassigned:
        stmt = stmt.where(ExceptionRecord.assignee_id.is_(None))
    if date_from is not None:
        stmt = stmt.where(ExceptionRecord.created_at >= datetime.combine(date_from, time.min))
    if date_to is not None:
        stmt = stmt.where(ExceptionRecord.created_at <= datetime.combine(date_to, time.max))
    if search:
        pattern = f"%{escape_like(search)}%"
        clauses = [
            ExceptionRecord.title.like(pattern, escape="!"),
            ReconciliationResult.record_key.like(pattern, escape="!"),
        ]
        if search.isdigit():
            clauses.append(ExceptionRecord.id == int(search))
        stmt = stmt.where(or_(*clauses))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, ExceptionRecord.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    items = [
        ExceptionListItem(
            id=exc.id,
            title=exc.title,
            category=ExceptionCategory(exc.category),
            status=ExceptionStatus(exc.status),
            record_key=record_key,
            job=ExceptionJobRef(id=exc.job_id, name=job_name),
            assignee=_user_ref_dict(assignee),
            created_at=exc.created_at,
            updated_at=exc.updated_at,
            resolved_at=exc.resolved_at,
            closed_at=exc.closed_at,
        )
        for exc, job_name, record_key, assignee in rows
    ]
    return Page.create(items=items, page=page, page_size=page_size, total=total)


def _load_scoped_exception(
    db: Session,
    org_id: int,
    exception_id: int,
    *,
    for_update: bool = False,
) -> ExceptionRecord:
    stmt = select(ExceptionRecord).where(
        ExceptionRecord.id == exception_id,
        ExceptionRecord.organization_id == org_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    exc = db.execute(stmt).scalar_one_or_none()
    if exc is None:
        raise NotFoundError("Exception not found.", code=ErrorCode.NOT_FOUND)
    return exc


def _resolve_assignment_label(raw_value: str | None, users_by_id: dict[int, User]) -> str:
    if raw_value is None or raw_value == "":
        return "Unassigned"
    try:
        uid = int(raw_value)
    except ValueError:
        return "Unknown user"
    user = users_by_id.get(uid)
    return user.full_name if user is not None else "Unknown user"


def _build_exception_detail(db: Session, exc: ExceptionRecord) -> ExceptionDetail:
    job = db.get(ReconciliationJob, exc.job_id)
    result = db.get(ReconciliationResult, exc.result_id)
    if job is None or result is None:
        raise NotFoundError("Exception evidence is unavailable.", code=ErrorCode.NOT_FOUND)

    details = list(
        db.execute(
            select(ReconciliationDetail)
            .where(ReconciliationDetail.result_id == result.id)
            .order_by(ReconciliationDetail.id.asc())
        ).scalars().all()
    )
    comments = list(
        db.execute(
            select(ExceptionComment)
            .where(ExceptionComment.exception_id == exc.id)
            .order_by(ExceptionComment.created_at.asc(), ExceptionComment.id.asc())
        ).scalars().all()
    )
    history = list(
        db.execute(
            select(ExceptionHistory)
            .where(ExceptionHistory.exception_id == exc.id)
            .order_by(ExceptionHistory.created_at.asc(), ExceptionHistory.id.asc())
        ).scalars().all()
    )

    user_ids: set[int] = set()
    if exc.assignee_id is not None:
        user_ids.add(exc.assignee_id)
    for c in comments:
        user_ids.add(c.author_id)
    for h in history:
        if h.actor_id is not None:
            user_ids.add(h.actor_id)
        if h.action in (ExceptionHistoryAction.ASSIGNED.value, ExceptionHistoryAction.UNASSIGNED.value):
            for raw in (h.from_value, h.to_value):
                if raw and raw.isdigit():
                    user_ids.add(int(raw))

    users_by_id: dict[int, User] = {}
    if user_ids:
        users = db.execute(select(User).where(User.id.in_(user_ids))).scalars().all()
        users_by_id = {u.id: u for u in users}

    history_out: list[ExceptionHistoryOut] = []
    for h in history:
        from_label: str | None = None
        to_label: str | None = None
        if h.action == ExceptionHistoryAction.CREATED.value:
            to_label = h.to_value
        elif h.action in (ExceptionHistoryAction.ASSIGNED.value, ExceptionHistoryAction.UNASSIGNED.value):
            from_label = _resolve_assignment_label(h.from_value, users_by_id)
            to_label = _resolve_assignment_label(h.to_value, users_by_id)

        actor = users_by_id.get(h.actor_id) if h.actor_id is not None else None
        history_out.append(
            ExceptionHistoryOut(
                id=h.id,
                action=ExceptionHistoryAction(h.action),
                actor=_actor_ref(actor),
                from_value=h.from_value,
                to_value=h.to_value,
                from_label=from_label,
                to_label=to_label,
                note=h.note,
                created_at=h.created_at,
            )
        )

    comments_out = [
        ExceptionCommentOut(
            id=c.id,
            body=c.body,
            author=_actor_ref(users_by_id.get(c.author_id))
            or ExceptionActorRef(id=c.author_id, full_name="Unknown user"),
            created_at=c.created_at,
        )
        for c in comments
    ]

    assignee = users_by_id.get(exc.assignee_id) if exc.assignee_id is not None else None
    return ExceptionDetail(
        id=exc.id,
        title=exc.title,
        category=ExceptionCategory(exc.category),
        status=ExceptionStatus(exc.status),
        record_key=result.record_key,
        job=ExceptionJobRef(id=job.id, name=job.name),
        assignee=_user_ref_dict(assignee),
        created_at=exc.created_at,
        updated_at=exc.updated_at,
        resolved_at=exc.resolved_at,
        closed_at=exc.closed_at,
        result=ExceptionResultRef(
            id=result.id,
            classification=Classification(result.classification),
            record_key=result.record_key,
            row_numbers_a=list(result.row_numbers_a) if result.row_numbers_a is not None else None,
            row_numbers_b=list(result.row_numbers_b) if result.row_numbers_b is not None else None,
            details=[
                ResultDetailOut(
                    id=d.id,
                    field_name=d.field_name,
                    detail_type=DetailType(d.detail_type),
                    dataset_a_value=d.dataset_a_value,
                    dataset_b_value=d.dataset_b_value,
                    difference_description=d.difference_description,
                )
                for d in details
            ],
        ),
        comments=comments_out,
        history=history_out,
        available_transitions=available_transitions_for(exc.status),
    )


def get_exception_detail(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    exception_id: int,
) -> ExceptionDetail:
    exc = _load_scoped_exception(db, org_ctx.organization_id, exception_id)
    return _build_exception_detail(db, exc)


def _validate_assignee(db: Session, org_id: int, assignee_id: int) -> User:
    """Ensure assignee is an active Admin or Analyst member of the active org."""

    row = db.execute(
        select(User, OrganizationMember)
        .join(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(
            OrganizationMember.organization_id == org_id,
            User.id == assignee_id,
            User.is_active.is_(True),
            OrganizationMember.role.in_((MemberRole.ADMINISTRATOR.value, MemberRole.ANALYST.value)),
        )
    ).first()
    if row is None:
        raise ValidationAppError(
            "Assignee must be an active Administrator or Analyst in this organization.",
            code=ErrorCode.INVALID_ASSIGNEE,
            details=[{"field": "assignee_id", "message": "Choose an active Administrator or Analyst from this organization."}],
        )
    return row[0]


def update_exception(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    exception_id: int,
    has_assignee_field: bool,
    assignee_id: int | None,
    target_status: ExceptionStatus | None,
    note: str | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    session_factory: sessionmaker[Session] | None = None,
    settings: Settings | None = None,
    clock: Clock = utcnow,
) -> ExceptionDetail:
    """Apply assignment and/or status transition inside a single row-locked transaction."""

    org_id = org_ctx.organization_id
    actor_id = org_ctx.principal.user.id
    exc = _load_scoped_exception(db, org_id, exception_id, for_update=True)

    assignee_changed = has_assignee_field and (assignee_id != exc.assignee_id)
    new_assignee_user: User | None = None
    if assignee_changed and assignee_id is not None:
        new_assignee_user = _validate_assignee(db, org_id, assignee_id)

    status_changed = False
    current_status = ExceptionStatus(exc.status)
    if target_status is not None:
        allowed = ALLOWED_TRANSITIONS.get(current_status, ())
        if target_status == current_status or target_status not in allowed:
            raise ConflictError(
                f"Cannot transition exception from '{current_status.value}' to '{target_status.value}'.",
                code=ErrorCode.INVALID_STATUS_TRANSITION,
                details=[
                    {
                        "field": "status",
                        "message": f"Allowed transitions from {current_status.value}: "
                        + (", ".join(s.value for s in allowed) or "none"),
                    }
                ],
            )
        if target_status in NOTE_REQUIRED_TARGETS and not note:
            raise ValidationAppError(
                f"A note is required when changing status to '{target_status.value}'.",
                code=ErrorCode.NOTE_REQUIRED,
                details=[{"field": "note", "message": f"Provide a note explaining the transition to {target_status.value}."}],
            )
        status_changed = True

    if not assignee_changed and not status_changed:
        return _build_exception_detail(db, exc)

    now = clock()
    notify_target: User | None = None

    if assignee_changed:
        prev_assignee_id = exc.assignee_id
        exc.assignee_id = assignee_id
        action = (
            ExceptionHistoryAction.ASSIGNED.value
            if assignee_id is not None
            else ExceptionHistoryAction.UNASSIGNED.value
        )
        audit_action = "exception.assigned" if assignee_id is not None else "exception.unassigned"
        db.add(
            ExceptionHistory(
                organization_id=org_id,
                exception_id=exc.id,
                actor_id=actor_id,
                action=action,
                from_value=str(prev_assignee_id) if prev_assignee_id is not None else None,
                to_value=str(assignee_id) if assignee_id is not None else None,
                note=None,
                created_at=now,
            )
        )
        db.flush()
        record_audit_event(
            db,
            action=audit_action,
            summary=f"Exception #{exc.id} {'assigned' if assignee_id is not None else 'unassigned'}.",
            organization_id=org_id,
            actor_user_id=actor_id,
            entity_type="exception",
            entity_id=exc.id,
            metadata={"from_assignee_id": prev_assignee_id, "to_assignee_id": assignee_id},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        notify_target = new_assignee_user

    if status_changed and target_status is not None:
        status_ts = now + timedelta(microseconds=1) if assignee_changed else now
        prev_status = exc.status
        exc.status = target_status.value
        if target_status == ExceptionStatus.RESOLVED:
            exc.resolved_at = status_ts
            exc.closed_at = None
        elif target_status == ExceptionStatus.CLOSED:
            exc.closed_at = status_ts
        elif target_status == ExceptionStatus.REOPENED:
            exc.resolved_at = None
            exc.closed_at = None

        db.add(
            ExceptionHistory(
                organization_id=org_id,
                exception_id=exc.id,
                actor_id=actor_id,
                action=ExceptionHistoryAction.STATUS_CHANGED.value,
                from_value=prev_status,
                to_value=target_status.value,
                note=note,
                created_at=status_ts,
            )
        )
        record_audit_event(
            db,
            action="exception.status_changed",
            summary=f"Exception #{exc.id} status changed from {prev_status} to {target_status.value}.",
            organization_id=org_id,
            actor_user_id=actor_id,
            entity_type="exception",
            entity_id=exc.id,
            metadata={"from_status": prev_status, "to_status": target_status.value},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

    exc.updated_at = now + timedelta(microseconds=1) if (assignee_changed and status_changed) else now
    exc_title = exc.title
    exc_id = exc.id
    db.commit()

    if notify_target is not None and session_factory is not None and settings is not None:
        notify_exception_assigned(
            session_factory,
            settings=settings,
            organization_id=org_id,
            assignee_id=notify_target.id,
            assignee_email=notify_target.email,
            assignee_name=notify_target.full_name,
            exception_id=exc_id,
            exception_title=exc_title,
            clock=clock,
        )

    return _build_exception_detail(db, exc)


def add_exception_comment(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    exception_id: int,
    body: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> ExceptionCommentOut:
    """Insert an immutable comment, history entry, and audit event without changing status."""

    org_id = org_ctx.organization_id
    actor = org_ctx.principal.user
    exc = _load_scoped_exception(db, org_id, exception_id)

    now = clock()
    comment = ExceptionComment(
        organization_id=org_id,
        exception_id=exc.id,
        author_id=actor.id,
        body=body,
        created_at=now,
        updated_at=now,
    )
    db.add(comment)
    db.flush()

    db.add(
        ExceptionHistory(
            organization_id=org_id,
            exception_id=exc.id,
            actor_id=actor.id,
            action=ExceptionHistoryAction.COMMENTED.value,
            from_value=None,
            to_value=None,
            note=body,
            created_at=now,
        )
    )
    record_audit_event(
        db,
        action="exception.commented",
        summary=f"Comment added to exception #{exc.id}.",
        organization_id=org_id,
        actor_user_id=actor.id,
        entity_type="exception",
        entity_id=exc.id,
        metadata={"comment_id": comment.id},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()

    return ExceptionCommentOut(
        id=comment.id,
        body=comment.body,
        author=ExceptionActorRef(id=actor.id, full_name=actor.full_name),
        created_at=comment.created_at,
    )
