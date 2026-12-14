from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, and_, cast, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import selectinload

from lpg.application.customer.ports import AddressNeedingLocation
from lpg.domain.customer.customer import Customer, CustomerAddress, KycDocument
from lpg.infrastructure.persistence.models.customer import (
    CustomerAddressModel,
    CustomerModel,
    CustomerNumberSequenceModel,
    KycDocumentModel,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import InstrumentedAttribute
    from sqlalchemy.sql.elements import ColumnElement

    from lpg.application.customer.ports import FieldEncryptor
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


_NON_ALNUM = "[^A-Za-z0-9]"
_LIKE_ESCAPE = "\\"


def compact_reference(value: str) -> str:
    """A reference number with separators and case removed, so "cn-000001",
    "CN 000001" and "CN000001" all compare equal (DO-05, DO-39)."""
    return re.sub(_NON_ALNUM, "", value).upper()


def compact_column(column: InstrumentedAttribute[str | None]) -> ColumnElement[str]:
    """SQL counterpart of `compact_reference`."""
    return func.upper(func.regexp_replace(column, _NON_ALNUM, "", "g"))


def _escape_like(value: str) -> str:
    return (
        value.replace(_LIKE_ESCAPE, _LIKE_ESCAPE * 2)
        .replace("%", _LIKE_ESCAPE + "%")
        .replace("_", _LIKE_ESCAPE + "_")
    )


def customer_search_clause(search: str | None) -> ColumnElement[bool] | None:
    """Matches a free-text staff search against name, contact person, phone,
    consumer number and GSTIN. Whitespace is collapsed on both sides, phone
    numbers are compared digits-only (so "+91 98765 43210" finds
    "+919876543210") and reference numbers ignore separators. `None` when
    there is nothing to search for.
    """
    if search is None:
        return None
    text_query = " ".join(search.split())
    if not text_query:
        return None
    pattern = f"%{_escape_like(text_query)}%"
    clauses: list[ColumnElement[bool]] = [
        func.regexp_replace(CustomerModel.full_name, r"\s+", " ", "g").ilike(
            pattern, escape=_LIKE_ESCAPE
        ),
        func.coalesce(CustomerModel.contact_person, "").ilike(pattern, escape=_LIKE_ESCAPE),
    ]
    digits = re.sub(r"\D", "", text_query)
    if len(digits) >= 3:
        clauses.append(
            func.regexp_replace(CustomerModel.phone_number, r"\D", "", "g").like(f"%{digits}%")
        )
    compact = compact_reference(text_query)
    if compact:
        clauses.append(compact_column(CustomerModel.consumer_number).like(f"%{compact}%"))
        clauses.append(compact_column(CustomerModel.gstin) == compact)
    return or_(*clauses)


_PINCODE = re.compile(r"^[1-9][0-9]{5}$")


class SqlAlchemyCustomerRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork, field_encryptor: FieldEncryptor) -> None:
        self._uow = unit_of_work
        self._field_encryptor = field_encryptor

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    def _to_domain(self, row: CustomerModel) -> Customer:
        addresses = [
            CustomerAddress(
                address_id=addr.id,
                line_1=addr.line_1,
                line_2=addr.line_2,
                landmark=addr.landmark,
                area=addr.area,
                city=addr.city,
                district=addr.district,
                state=addr.state,
                pincode=addr.pincode,
                address_type=addr.address_type,
                latitude=float(addr.latitude) if addr.latitude is not None else None,
                longitude=float(addr.longitude) if addr.longitude is not None else None,
                is_primary=addr.is_primary,
            )
            for addr in row.addresses
            if not addr.is_deleted
        ]

        kyc_docs = [
            KycDocument(
                document_id=doc.id,
                doc_type=doc.doc_type,
                document_number=self._field_encryptor.decrypt(doc.document_number),
                file_url=doc.file_url,
                issue_date=doc.issue_date,
                expiry_date=doc.expiry_date,
                verification_status=doc.verification_status,
                rejection_reason=doc.rejection_reason,
                verified_by=doc.verified_by,
                verified_at=doc.verified_at,
            )
            for doc in row.kyc_documents
            if not doc.is_deleted
        ]

        customer = Customer(
            customer_id=row.id,
            tenant_id=row.tenant_id,
            branch_id=row.branch_id,
            consumer_number=row.consumer_number,
            full_name=row.full_name,
            phone_number=row.phone_number,
            customer_type=row.customer_type,
            kyc_status=row.kyc_status,
            status=row.status,
            lpg_subsidy_id=row.lpg_subsidy_id,
            addresses=addresses,
            kyc_documents=kyc_docs,
            identity_user_id=row.identity_user_id,
            contact_person=row.contact_person,
            alternate_mobile=row.alternate_mobile,
            email=row.email,
            date_of_birth=row.date_of_birth,
            gstin=row.gstin,
            version=row.version,
        )
        self._uow.register_aggregate(customer)
        return customer

    async def get_by_id(self, customer_id: uuid.UUID) -> Customer | None:
        stmt = (
            select(CustomerModel)
            .options(
                selectinload(CustomerModel.addresses),
                selectinload(CustomerModel.kyc_documents),
            )
            .where(CustomerModel.id == customer_id, CustomerModel.is_deleted.is_(False))
        )
        result = await self._uow.session.execute(stmt)
        row = result.scalars().first()
        if row is None:
            return None
        return self._to_domain(row)

    async def get_by_phone(self, phone_number: str) -> Customer | None:
        stmt = (
            select(CustomerModel)
            .options(
                selectinload(CustomerModel.addresses),
                selectinload(CustomerModel.kyc_documents),
            )
            .where(CustomerModel.phone_number == phone_number, CustomerModel.is_deleted.is_(False))
        )
        result = await self._uow.session.execute(stmt)
        row = result.scalars().first()
        if row is None:
            return None
        return self._to_domain(row)

    async def get_by_consumer_number(self, consumer_number: str) -> Customer | None:
        stmt = (
            select(CustomerModel)
            .options(
                selectinload(CustomerModel.addresses),
                selectinload(CustomerModel.kyc_documents),
            )
            .where(
                compact_column(CustomerModel.consumer_number) == compact_reference(consumer_number),
                CustomerModel.is_deleted.is_(False),
            )
        )
        result = await self._uow.session.execute(stmt)
        row = result.scalars().first()
        if row is None:
            return None
        return self._to_domain(row)

    async def get_by_lpg_subsidy_id(self, lpg_subsidy_id: str) -> Customer | None:
        stmt = (
            select(CustomerModel)
            .options(
                selectinload(CustomerModel.addresses),
                selectinload(CustomerModel.kyc_documents),
            )
            .where(
                CustomerModel.lpg_subsidy_id == lpg_subsidy_id,
                CustomerModel.is_deleted.is_(False),
            )
        )
        result = await self._uow.session.execute(stmt)
        row = result.scalars().first()
        if row is None:
            return None
        return self._to_domain(row)

    async def get_by_identity_user_id(self, identity_user_id: uuid.UUID) -> Customer | None:
        stmt = (
            select(CustomerModel)
            .options(
                selectinload(CustomerModel.addresses),
                selectinload(CustomerModel.kyc_documents),
            )
            .where(
                CustomerModel.identity_user_id == identity_user_id,
                CustomerModel.is_deleted.is_(False),
            )
        )
        result = await self._uow.session.execute(stmt)
        row = result.scalars().first()
        if row is None:
            return None
        return self._to_domain(row)

    async def save(self, customer: Customer) -> None:
        # Check if row exists in database
        stmt = (
            select(CustomerModel)
            .options(
                selectinload(CustomerModel.addresses),
                selectinload(CustomerModel.kyc_documents),
            )
            .where(CustomerModel.id == customer.id)
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()

        if row is None:
            # Create new row
            row = CustomerModel(
                id=customer.id,
                tenant_id=customer.tenant_id,
                branch_id=customer.branch_id,
                consumer_number=customer.consumer_number,
                full_name=customer.full_name,
                phone_number=customer.phone_number,
                customer_type=customer.customer_type,
                kyc_status=customer.kyc_status,
                status=customer.status,
                lpg_subsidy_id=customer.lpg_subsidy_id,
                identity_user_id=customer.identity_user_id,
                contact_person=customer.contact_person,
                alternate_mobile=customer.alternate_mobile,
                email=customer.email,
                date_of_birth=customer.date_of_birth,
                gstin=customer.gstin,
            )
            self._uow.session.add(row)
        else:
            # Update existing row
            row.consumer_number = customer.consumer_number
            row.branch_id = customer.branch_id
            row.full_name = customer.full_name
            row.phone_number = customer.phone_number
            row.customer_type = customer.customer_type
            row.kyc_status = customer.kyc_status
            row.status = customer.status
            row.lpg_subsidy_id = customer.lpg_subsidy_id
            row.identity_user_id = customer.identity_user_id
            row.contact_person = customer.contact_person
            row.alternate_mobile = customer.alternate_mobile
            row.email = customer.email
            row.date_of_birth = customer.date_of_birth
            row.gstin = customer.gstin
            row.version = customer.version

        # Sync Addresses
        existing_addrs = {addr.id: addr for addr in row.addresses}
        domain_addrs = {addr.id: addr for addr in customer.addresses}

        for addr_id, domain_addr in domain_addrs.items():
            if addr_id in existing_addrs:
                existing_addr = existing_addrs[addr_id]
                existing_addr.line_1 = domain_addr.line_1
                existing_addr.line_2 = domain_addr.line_2
                existing_addr.landmark = domain_addr.landmark
                existing_addr.area = domain_addr.area
                existing_addr.city = domain_addr.city
                existing_addr.district = domain_addr.district
                existing_addr.state = domain_addr.state
                existing_addr.pincode = domain_addr.pincode
                existing_addr.address_type = domain_addr.address_type
                existing_addr.latitude = (
                    Decimal(str(domain_addr.latitude)) if domain_addr.latitude is not None else None
                )
                existing_addr.longitude = (
                    Decimal(str(domain_addr.longitude))
                    if domain_addr.longitude is not None
                    else None
                )
                existing_addr.is_primary = domain_addr.is_primary
                existing_addr.is_deleted = False
            else:
                new_addr = CustomerAddressModel(
                    id=domain_addr.id,
                    tenant_id=customer.tenant_id,
                    customer_id=customer.id,
                    line_1=domain_addr.line_1,
                    line_2=domain_addr.line_2,
                    landmark=domain_addr.landmark,
                    area=domain_addr.area,
                    city=domain_addr.city,
                    district=domain_addr.district,
                    state=domain_addr.state,
                    pincode=domain_addr.pincode,
                    address_type=domain_addr.address_type,
                    latitude=(
                        Decimal(str(domain_addr.latitude))
                        if domain_addr.latitude is not None
                        else None
                    ),
                    longitude=(
                        Decimal(str(domain_addr.longitude))
                        if domain_addr.longitude is not None
                        else None
                    ),
                    is_primary=domain_addr.is_primary,
                )
                self._uow.session.add(new_addr)

        # Soft delete addresses no longer in the domain model
        for addr_id, existing_addr in existing_addrs.items():
            if addr_id not in domain_addrs:
                existing_addr.is_deleted = True

        # Sync KYC Documents
        existing_docs = {doc.id: doc for doc in row.kyc_documents}
        domain_docs = {doc.id: doc for doc in customer.kyc_documents}

        for doc_id, domain_doc in domain_docs.items():
            if doc_id in existing_docs:
                existing_doc = existing_docs[doc_id]
                existing_doc.doc_type = domain_doc.doc_type
                existing_doc.document_number = self._field_encryptor.encrypt(
                    domain_doc.document_number
                )
                existing_doc.file_url = domain_doc.file_url
                existing_doc.issue_date = domain_doc.issue_date
                existing_doc.expiry_date = domain_doc.expiry_date
                existing_doc.verification_status = domain_doc.verification_status
                existing_doc.rejection_reason = domain_doc.rejection_reason
                existing_doc.verified_by = domain_doc.verified_by
                existing_doc.verified_at = domain_doc.verified_at
                existing_doc.is_deleted = False
            else:
                new_doc = KycDocumentModel(
                    id=domain_doc.id,
                    tenant_id=customer.tenant_id,
                    customer_id=customer.id,
                    doc_type=domain_doc.doc_type,
                    document_number=self._field_encryptor.encrypt(domain_doc.document_number),
                    file_url=domain_doc.file_url,
                    issue_date=domain_doc.issue_date,
                    expiry_date=domain_doc.expiry_date,
                    verification_status=domain_doc.verification_status,
                    rejection_reason=domain_doc.rejection_reason,
                    verified_by=domain_doc.verified_by,
                    verified_at=domain_doc.verified_at,
                )
                self._uow.session.add(new_doc)

        for doc_id, existing_doc in existing_docs.items():
            if doc_id not in domain_docs:
                existing_doc.is_deleted = True

        self._uow.register_aggregate(customer)

    async def list_customers(
        self,
        skip: int = 0,
        limit: int = 100,
        search: str | None = None,
    ) -> list[Customer]:
        stmt = (
            select(CustomerModel)
            .options(
                selectinload(CustomerModel.addresses),
                selectinload(CustomerModel.kyc_documents),
            )
            .where(CustomerModel.is_deleted.is_(False))
        )

        clause = customer_search_clause(search)
        if clause is not None:
            stmt = stmt.where(clause)

        stmt = stmt.order_by(CustomerModel.created_at.desc()).offset(skip).limit(limit)
        result = await self._uow.session.execute(stmt)
        return [self._to_domain(row) for row in result.scalars()]

    async def count_customers(self, search: str | None = None) -> int:
        stmt = select(func.count(CustomerModel.id)).where(CustomerModel.is_deleted.is_(False))
        clause = customer_search_clause(search)
        if clause is not None:
            stmt = stmt.where(clause)
        result = await self._uow.session.execute(stmt)
        return result.scalar() or 0

    @staticmethod
    def _needs_location_filter() -> ColumnElement[bool]:
        return and_(
            CustomerAddressModel.is_deleted.is_(False),
            CustomerAddressModel.address_type.in_(("delivery", "both")),
            or_(
                CustomerAddressModel.latitude.is_(None),
                CustomerAddressModel.longitude.is_(None),
                CustomerAddressModel.pincode.is_(None),
                CustomerAddressModel.pincode.not_regexp_match(r"^[1-9][0-9]{5}$"),
            ),
        )

    async def list_addresses_needing_location(
        self, *, skip: int = 0, limit: int = 50
    ) -> list[AddressNeedingLocation]:
        stmt = (
            select(CustomerAddressModel, CustomerModel)
            .join(CustomerModel, CustomerModel.id == CustomerAddressModel.customer_id)
            .where(CustomerModel.is_deleted.is_(False), self._needs_location_filter())
            .order_by(CustomerModel.created_at, CustomerAddressModel.id)
            .offset(skip)
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).all()
        found: list[AddressNeedingLocation] = []
        for address, customer in rows:
            missing: list[str] = []
            if address.latitude is None or address.longitude is None:
                missing.append("pin")
            if not address.pincode or not _PINCODE.match(address.pincode):
                missing.append("pincode")
            found.append(
                AddressNeedingLocation(
                    address_id=address.id,
                    customer_id=customer.id,
                    customer_name=customer.full_name,
                    phone_number=customer.phone_number,
                    line_1=address.line_1,
                    area=address.area,
                    city=address.city,
                    pincode=address.pincode,
                    missing=tuple(missing),
                )
            )
        return found

    async def count_addresses_needing_location(self) -> int:
        stmt = (
            select(func.count(CustomerAddressModel.id))
            .join(CustomerModel, CustomerModel.id == CustomerAddressModel.customer_id)
            .where(CustomerModel.is_deleted.is_(False), self._needs_location_filter())
        )
        return (await self._uow.session.execute(stmt)).scalar() or 0

    async def get_last_refill_nudge_sent_at(self, customer_id: uuid.UUID) -> datetime | None:
        stmt = select(CustomerModel.last_refill_nudge_sent_at).where(
            CustomerModel.id == customer_id
        )
        return (await self._uow.session.execute(stmt)).scalar_one_or_none()

    async def mark_refill_nudge_sent(self, customer_id: uuid.UUID) -> None:
        stmt = select(CustomerModel).where(CustomerModel.id == customer_id)
        row = (await self._uow.session.execute(stmt)).scalars().first()
        if row is not None:
            row.last_refill_nudge_sent_at = datetime.now(UTC)


class SqlAlchemyConsumerNumberSequence:
    """`INSERT ... ON CONFLICT ... DO UPDATE ... RETURNING` against
    `customer.customer_number_sequence` — Postgres serializes concurrent
    upserts to the same `tenant_id` row via its own row-level lock, so two
    staff registering customers at the same moment never get the same
    suggested number, without any application-level locking.
    """

    # "CN-000013" — the same series the agency's existing (seeded/imported)
    # numbers use. The counter is floored at the highest number already
    # issued in that series (with or without the hyphen), so a tenant whose
    # customers were imported before the counter existed never gets a
    # number that is already taken (DO-05).
    _PREFIX = "CN-"
    _PAD_WIDTH = 6
    _SERIES_PATTERN = "^CN-?([0-9]+)$"

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork, tenant_id: uuid.UUID) -> None:
        self._uow = unit_of_work
        self._tenant_id = tenant_id

    async def next(self) -> str:
        issued_number = cast(
            func.substring(func.upper(CustomerModel.consumer_number), self._SERIES_PATTERN),
            BigInteger,
        )
        highest_issued = (
            await self._uow.session.execute(
                select(func.coalesce(func.max(issued_number), 0)).where(
                    CustomerModel.tenant_id == self._tenant_id
                )
            )
        ).scalar_one()
        floor = int(highest_issued) + 1
        stmt = (
            pg_insert(CustomerNumberSequenceModel)
            .values(tenant_id=self._tenant_id, next_value=floor + 1)
            .on_conflict_do_update(
                index_elements=[CustomerNumberSequenceModel.tenant_id],
                set_={
                    "next_value": func.greatest(CustomerNumberSequenceModel.next_value, floor) + 1,
                },
            )
            .returning(CustomerNumberSequenceModel.next_value)
        )
        result = await self._uow.session.execute(stmt)
        # The row now holds the *next* value after this one — this call's
        # own number is one less than what was just written.
        new_next_value = result.scalar_one()
        this_value = new_next_value - 1
        return f"{self._PREFIX}{this_value:0{self._PAD_WIDTH}d}"
