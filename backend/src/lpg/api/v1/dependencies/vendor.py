"""FastAPI dependency providers for vendors (feature 84)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.application.common.ports import UnitOfWork
from lpg.application.inventory.ports import VendorRepository


def get_vendor_repository(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> VendorRepository:
    from lpg.infrastructure.persistence.repositories.vendor import SqlAlchemyVendorRepository

    return SqlAlchemyVendorRepository(unit_of_work)  # type: ignore[arg-type]
