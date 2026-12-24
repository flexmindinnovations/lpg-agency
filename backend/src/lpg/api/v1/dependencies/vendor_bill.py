"""FastAPI dependency providers for vendor bills (feature 85)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.application.common.ports import UnitOfWork
from lpg.application.inventory.ports import VendorBillRepository


def get_vendor_bill_repository(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> VendorBillRepository:
    from lpg.infrastructure.persistence.repositories.vendor_bill import (
        SqlAlchemyVendorBillRepository,
    )

    return SqlAlchemyVendorBillRepository(unit_of_work)  # type: ignore[arg-type]
