"""Column mapping profile service reusing Phase 7 engine validation."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext
from app.core.clock import Clock, utcnow
from app.core.enums import ComparisonType, Scenario, SortOrder
from app.core.errors import ConflictError, ErrorCode, NotFoundError, ValidationAppError
from app.core.pagination import Page, escape_like, normalize_search_query, resolve_sort_column
from app.engine.types import EngineConfigError, normalize_config
from app.models.identity import User
from app.models.mappings import ColumnMapping, ColumnMappingField
from app.schemas.mappings import (
    MappingCreatorSummary,
    MappingDetail,
    MappingFieldIn,
    MappingFieldOut,
    MappingSummary,
    format_tolerance_6,
)
from app.services.audit_service import record_audit_event

MAPPING_SORT_ALLOWLIST = {
    "updated_at": ColumnMapping.updated_at,
    "name": ColumnMapping.name,
    "created_at": ColumnMapping.created_at,
}


def _validate_and_normalize_fields(fields_in: list[MappingFieldIn]) -> list[dict]:
    """Validate mapping fields using the Phase 7 engine's configuration validator."""

    raw_entries: list[dict] = []
    key_fields: list[str] = []

    for position, field in enumerate(fields_in, start=1):
        # Reject duplicate date format patterns within a single field.
        if field.date_formats is not None:
            if len(set(field.date_formats)) != len(field.date_formats):
                raise ValidationAppError(
                    "Invalid mapping configuration.",
                    code=ErrorCode.MAPPING_INVALID,
                    details=[
                        {
                            "field": "fields",
                            "message": f"Field '{field.dataset_a_column}' has duplicate date format patterns.",
                        }
                    ],
                )
        raw_tol = None if field.numeric_tolerance is None else str(field.numeric_tolerance)
        raw_entries.append(
            {
                "position": position,
                "dataset_a_column": field.dataset_a_column,
                "dataset_b_column": field.dataset_b_column,
                "is_key": field.is_key,
                "comparison_type": field.comparison_type.value,
                "normalize_whitespace": field.normalize_whitespace,
                "normalize_case": field.normalize_case,
                "is_required": field.is_required,
                "numeric_tolerance": raw_tol,
                "date_formats": field.date_formats,
            }
        )
        if field.is_key:
            key_fields.append(field.dataset_a_column)

    try:
        validated = normalize_config(
            {
                "schema_version": 1,
                "key_fields": key_fields,
                "fields": raw_entries,
            }
        )
    except EngineConfigError as exc:
        raise ValidationAppError(
            "Invalid mapping configuration.",
            code=ErrorCode.MAPPING_INVALID,
            details=[{"field": "fields", "message": str(exc)}],
        ) from exc

    return [
        {
            "position": rule.position,
            "dataset_a_column": rule.dataset_a_column,
            "dataset_b_column": rule.dataset_b_column,
            "is_key": rule.is_key,
            "comparison_type": rule.comparison_type,
            "normalize_whitespace": rule.normalize_whitespace,
            "normalize_case": rule.normalize_case,
            "is_required": rule.is_required,
            "numeric_tolerance": rule.numeric_tolerance,
            "date_formats": list(rule.date_formats) if rule.date_formats is not None else None,
        }
        for rule in validated.fields
    ]


def _get_scoped_mapping(db: Session, org_id: int, mapping_id: int) -> ColumnMapping:
    mapping = db.execute(
        select(ColumnMapping).where(
            ColumnMapping.id == mapping_id,
            ColumnMapping.organization_id == org_id,
        )
    ).scalar_one_or_none()
    if mapping is None:
        raise NotFoundError("Column mapping not found.", code=ErrorCode.NOT_FOUND)
    return mapping


def _check_unique_name(db: Session, org_id: int, name: str, *, exclude_id: int | None = None) -> None:
    stmt = select(ColumnMapping.id).where(
        ColumnMapping.organization_id == org_id,
        func.lower(ColumnMapping.name) == name.lower(),
    )
    if exclude_id is not None:
        stmt = stmt.where(ColumnMapping.id != exclude_id)
    if db.execute(stmt).scalar_one_or_none() is not None:
        raise ConflictError(
            "A column mapping with this name already exists in this organization.",
            code=ErrorCode.MAPPING_NAME_EXISTS,
            details=[{"field": "name", "message": "Mapping name is already in use."}],
        )


def _to_detail(db: Session, mapping: ColumnMapping) -> MappingDetail:
    creator = db.get(User, mapping.created_by_id)
    creator_name = creator.full_name if creator is not None else "Unknown"
    fields = list(
        db.execute(
            select(ColumnMappingField)
            .where(ColumnMappingField.mapping_id == mapping.id)
            .order_by(ColumnMappingField.position.asc())
        ).scalars().all()
    )
    key_fields = [f.dataset_a_column for f in fields if f.is_key]
    return MappingDetail(
        id=mapping.id,
        name=mapping.name,
        description=mapping.description,
        scenario=Scenario(mapping.scenario),
        field_count=len(fields),
        key_fields=key_fields,
        created_by=MappingCreatorSummary(id=mapping.created_by_id, full_name=creator_name),
        created_at=mapping.created_at,
        updated_at=mapping.updated_at,
        fields=[
            MappingFieldOut(
                id=f.id,
                position=f.position,
                dataset_a_column=f.dataset_a_column,
                dataset_b_column=f.dataset_b_column,
                is_key=bool(f.is_key),
                comparison_type=ComparisonType(f.comparison_type),
                normalize_case=bool(f.normalize_case),
                normalize_whitespace=bool(f.normalize_whitespace),
                is_required=bool(f.is_required),
                numeric_tolerance=format_tolerance_6(f.numeric_tolerance),
                date_formats=list(f.date_formats) if f.date_formats is not None else None,
            )
            for f in fields
        ],
    )


def list_mappings(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    q: str | None = None,
    scenario: Scenario | None = None,
    sort_by: str = "updated_at",
    sort_order: SortOrder = SortOrder.DESC,
    page: int = 1,
    page_size: int = 20,
) -> Page[MappingSummary]:
    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=MAPPING_SORT_ALLOWLIST,
        default_key="updated_at",
        sort_order=sort_order,
    )

    stmt = (
        select(ColumnMapping, User.full_name)
        .join(User, User.id == ColumnMapping.created_by_id)
        .where(ColumnMapping.organization_id == org_ctx.organization_id)
    )
    if search:
        pattern = f"%{escape_like(search)}%"
        stmt = stmt.where(
            or_(
                ColumnMapping.name.like(pattern, escape="!"),
                ColumnMapping.description.like(pattern, escape="!"),
            )
        )
    if scenario is not None:
        stmt = stmt.where(ColumnMapping.scenario == scenario.value)

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, ColumnMapping.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    mapping_ids = [m.id for m, _ in rows]
    fields_by_mapping: dict[int, list[ColumnMappingField]] = {}
    if mapping_ids:
        all_fields = db.execute(
            select(ColumnMappingField)
            .where(ColumnMappingField.mapping_id.in_(mapping_ids))
            .order_by(ColumnMappingField.mapping_id.asc(), ColumnMappingField.position.asc())
        ).scalars().all()
        for f in all_fields:
            fields_by_mapping.setdefault(f.mapping_id, []).append(f)

    items = [
        MappingSummary(
            id=m.id,
            name=m.name,
            description=m.description,
            scenario=Scenario(m.scenario),
            field_count=len(fields_by_mapping.get(m.id, ())),
            key_fields=[f.dataset_a_column for f in fields_by_mapping.get(m.id, ()) if f.is_key],
            created_by=MappingCreatorSummary(id=m.created_by_id, full_name=creator_name),
            created_at=m.created_at,
            updated_at=m.updated_at,
        )
        for m, creator_name in rows
    ]
    return Page.create(items=items, page=page, page_size=page_size, total=total)


def create_mapping(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    name: str,
    description: str | None,
    scenario: Scenario,
    fields: list[MappingFieldIn],
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> MappingDetail:
    normalized_fields = _validate_and_normalize_fields(fields)
    _check_unique_name(db, org_ctx.organization_id, name)

    now = clock()
    mapping = ColumnMapping(
        organization_id=org_ctx.organization_id,
        name=name,
        description=description,
        scenario=scenario.value,
        created_by_id=org_ctx.principal.user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(mapping)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "A column mapping with this name already exists in this organization.",
            code=ErrorCode.MAPPING_NAME_EXISTS,
        ) from exc

    for f in normalized_fields:
        db.add(
            ColumnMappingField(
                mapping_id=mapping.id,
                created_at=now,
                updated_at=now,
                **f,
            )
        )

    record_audit_event(
        db,
        action="mapping.created",
        summary=f"Created column mapping '{mapping.name}' ({len(normalized_fields)} fields).",
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="column_mapping",
        entity_id=mapping.id,
        metadata={"name": mapping.name, "scenario": mapping.scenario, "field_count": len(normalized_fields)},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return _to_detail(db, mapping)


def get_mapping_detail(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    mapping_id: int,
) -> MappingDetail:
    mapping = _get_scoped_mapping(db, org_ctx.organization_id, mapping_id)
    return _to_detail(db, mapping)


def replace_mapping(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    mapping_id: int,
    name: str,
    description: str | None,
    scenario: Scenario,
    fields: list[MappingFieldIn],
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> MappingDetail:
    mapping = _get_scoped_mapping(db, org_ctx.organization_id, mapping_id)
    normalized_fields = _validate_and_normalize_fields(fields)
    _check_unique_name(db, org_ctx.organization_id, name, exclude_id=mapping.id)

    now = clock()
    mapping.name = name
    mapping.description = description
    mapping.scenario = scenario.value
    mapping.updated_at = now

    # Replace child fields atomically in the same transaction.
    existing_fields = db.execute(
        select(ColumnMappingField).where(ColumnMappingField.mapping_id == mapping.id)
    ).scalars().all()
    for old_field in existing_fields:
        db.delete(old_field)
    db.flush()

    for f in normalized_fields:
        db.add(
            ColumnMappingField(
                mapping_id=mapping.id,
                created_at=now,
                updated_at=now,
                **f,
            )
        )

    record_audit_event(
        db,
        action="mapping.updated",
        summary=f"Updated column mapping '{mapping.name}' ({len(normalized_fields)} fields).",
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="column_mapping",
        entity_id=mapping.id,
        metadata={"name": mapping.name, "scenario": mapping.scenario, "field_count": len(normalized_fields)},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return _to_detail(db, mapping)


def duplicate_mapping(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    mapping_id: int,
    new_name: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> MappingDetail:
    source = _get_scoped_mapping(db, org_ctx.organization_id, mapping_id)
    _check_unique_name(db, org_ctx.organization_id, new_name)

    source_fields = list(
        db.execute(
            select(ColumnMappingField)
            .where(ColumnMappingField.mapping_id == source.id)
            .order_by(ColumnMappingField.position.asc())
        ).scalars().all()
    )
    now = clock()
    clone = ColumnMapping(
        organization_id=org_ctx.organization_id,
        name=new_name,
        description=source.description,
        scenario=source.scenario,
        created_by_id=org_ctx.principal.user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(clone)
    db.flush()

    for f in source_fields:
        db.add(
            ColumnMappingField(
                mapping_id=clone.id,
                dataset_a_column=f.dataset_a_column,
                dataset_b_column=f.dataset_b_column,
                is_key=f.is_key,
                comparison_type=f.comparison_type,
                normalize_case=f.normalize_case,
                normalize_whitespace=f.normalize_whitespace,
                is_required=f.is_required,
                numeric_tolerance=f.numeric_tolerance,
                date_formats=list(f.date_formats) if f.date_formats is not None else None,
                position=f.position,
                created_at=now,
                updated_at=now,
            )
        )

    record_audit_event(
        db,
        action="mapping.duplicated",
        summary=f"Duplicated column mapping '{source.name}' as '{clone.name}'.",
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="column_mapping",
        entity_id=clone.id,
        metadata={"source_mapping_id": source.id, "name": clone.name},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return _to_detail(db, clone)


def delete_mapping(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    mapping_id: int,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> None:
    mapping = _get_scoped_mapping(db, org_ctx.organization_id, mapping_id)
    meta = {"name": mapping.name}
    db.delete(mapping)
    record_audit_event(
        db,
        action="mapping.deleted",
        summary=f"Deleted column mapping '{meta['name']}'.",
        organization_id=org_ctx.organization_id,
        actor_user_id=org_ctx.principal.user.id,
        entity_type="column_mapping",
        entity_id=mapping_id,
        metadata=meta,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
