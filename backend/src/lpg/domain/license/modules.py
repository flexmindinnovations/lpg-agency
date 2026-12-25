"""The modules a super admin switches on for an agency.

A fixed catalog in code (the same choice `PLAN_TIER_FEATURE_CATALOG` makes):
adding a module is a code change and never needs a migration for the catalog
itself. An agency can use a module only while it has an `enabled` row for it.
Home, Notifications, Settings and the Administration screens (branches,
godowns, cylinder types, pricing, users, employees, audit log) are always on.

Creating an agency switches on every module marked `on_for_new_agency`, which
is all of them except the extras (AI Command Center, Scales, Cylinder Units):
a super admin switches those on one by one, and the Platform Console's "All
modules" switch leaves them alone. An agency with no rows (one created before
this rule, or whose setup was undone) has nothing on.

A module that is off is hidden in the dashboard and its API refuses calls
with `MODULE_DISABLED` (`require_module_access`, which maps the request path to
its module through `module_for_path`, so a route cannot be forgotten by adding
it to a router).

Modules can depend on others (`requires`): a module can only be switched on
while the modules it needs are on, and a module can only be switched off while
no switched-on module needs it. The catalog is listed dependencies first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ToggleableModule:
    key: str
    label: str
    description: str
    #: Heading the module is listed under in the Platform Console.
    group: str
    #: Keys of modules that must be on for this one to be on.
    requires: tuple[str, ...] = ()
    #: Regexes over the API path below `/api/v1`; a request matching any of
    #: them belongs to this module (the first match in catalog order wins).
    path_patterns: tuple[str, ...] = ()
    #: Switched on when an agency is created. The extras are not.
    on_for_new_agency: bool = True


TOGGLEABLE_MODULES: tuple[ToggleableModule, ...] = (
    # -- Operations ----------------------------------------------------------------
    ToggleableModule(
        "customers",
        "Customers",
        "Customer records, onboarding, KYC and cylinder ledger.",
        "Operations",
        path_patterns=(r"^/customers(/|$)",),
    ),
    ToggleableModule(
        "inventory",
        "Inventory",
        "Godown and vehicle stock, goods receipts, transfers and reconciliation.",
        "Logistics",
        path_patterns=(
            r"^/inventory(/|-locations/|$)",
            r"^/reconciliation-records(/|$)",
            # Linking a receipt to a bill line is a purchases action, not stock handling.
            r"^/goods-receipt-notes(?!/[^/]+/link-bill-line$)(/|$)",
            # Vendors stay here: a goods receipt must name one, so receiving needs them.
            r"^/vendors(/|$)",
            r"^/warehouses/[^/]+/(goods-receipt-notes|omc-returns)(/|$)",
            r"^/vehicles/[^/]+/(collections|deliveries)(/|$)",
        ),
    ),
    ToggleableModule(
        "purchases",
        "Purchases",
        "Vendor bills, payments to vendors and the input GST on them.",
        "Logistics",
        requires=("inventory",),
        path_patterns=(r"^/vendor-bills(/|$)", r"^/goods-receipt-notes/[^/]+/link-bill-line$"),
    ),
    ToggleableModule(
        "expenses",
        "Expenses",
        "Day-to-day spending such as fuel, repairs and rent, reported by category and vehicle.",
        "Logistics",
        # Vehicle and trip links are optional, and payments to vendors are counted
        # only when Purchases is on, so Expenses needs no other module.
        path_patterns=(r"^/expenses(/|$)", r"^/expense-categories(/|$)"),
    ),
    ToggleableModule(
        "orders",
        "Orders",
        "Order booking, confirmation, delivery follow-up and proof of delivery.",
        "Operations",
        # Only cylinders in stock can be booked, and stock is recorded in Inventory.
        requires=("customers", "inventory"),
        path_patterns=(r"^/orders(/|$)",),
    ),
    ToggleableModule(
        "complaints",
        "Complaints",
        "Customer complaints, assignment and resolution.",
        "Operations",
        path_patterns=(r"^/complaints(/|$)",),
    ),
    # -- Logistics -----------------------------------------------------------------
    ToggleableModule(
        "drivers",
        "Drivers",
        "Driver records, licences and assignments.",
        "Logistics",
        path_patterns=(r"^/drivers(/|$)",),
    ),
    ToggleableModule(
        "vehicles",
        "Vehicles",
        "Vehicle records, papers and status.",
        "Logistics",
        path_patterns=(r"^/vehicles(?!/[^/]+/(?:collections|deliveries)(?:/|$))(?:/|$)",),
    ),
    ToggleableModule(
        "dispatch",
        "Dispatch",
        "Delivery routes and trips.",
        "Logistics",
        requires=("orders", "drivers", "vehicles"),
        path_patterns=(r"^/routes(/|$)",),
    ),
    ToggleableModule(
        "route_management",
        "Route management",
        "Daily routes with a start, an end and a crew; orders along a route join it automatically.",
        "Logistics",
        requires=("orders", "drivers", "vehicles", "dispatch"),
        on_for_new_agency=False,
        path_patterns=(r"^/route-management(/|$)",),
    ),
    ToggleableModule(
        "scales",
        "Scales",
        "Weighing scales and their calibration certificates.",
        "Logistics",
        path_patterns=(r"^/scales(/|$)",),
        on_for_new_agency=False,
    ),
    ToggleableModule(
        "cylinder_units",
        "Cylinder Units",
        "Individual cylinder identity, tracking and history.",
        "Logistics",
        path_patterns=(r"^/cylinder-units(/|$)",),
        on_for_new_agency=False,
    ),
    ToggleableModule(
        "compliance_calendar",
        "Compliance Calendar",
        "Licence and certificate expiry tracking.",
        "Logistics",
        path_patterns=(r"^/compliance-documents(/|$)",),
    ),
    # -- Accounting ----------------------------------------------------------------
    ToggleableModule(
        "invoices",
        "Invoices",
        "Invoices, printing and payment status.",
        "Accounting",
        requires=("orders",),
        path_patterns=(r"^/invoices(/|$)", r"^/print-jobs(/|$)"),
    ),
    ToggleableModule(
        "cash_handovers",
        "Cash Handovers",
        "Driver cash handover submission and review.",
        "Accounting",
        requires=("drivers",),
        path_patterns=(r"^/cash-handovers(/|$)",),
    ),
    # -- Insights ------------------------------------------------------------------
    ToggleableModule(
        "reports",
        "Reports",
        "Sales, stock and compliance reports and exports.",
        "Insights",
        path_patterns=(r"^/reporting(/|$)", r"^/tdt-rating(/|$)"),
    ),
    ToggleableModule(
        "ai_command_center",
        "AI Command Center",
        "Ask operational questions in plain language.",
        "Insights",
        path_patterns=(r"^/ai(/|$)",),
        on_for_new_agency=False,
    ),
)

MODULE_KEYS: frozenset[str] = frozenset(module.key for module in TOGGLEABLE_MODULES)

#: What a new agency starts with, in catalog (dependency) order.
MODULES_ON_FOR_NEW_AGENCY: tuple[str, ...] = tuple(
    module.key for module in TOGGLEABLE_MODULES if module.on_for_new_agency
)

_BY_KEY: dict[str, ToggleableModule] = {module.key: module for module in TOGGLEABLE_MODULES}

_COMPILED_PATHS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), module.key)
    for module in TOGGLEABLE_MODULES
    for pattern in module.path_patterns
)


def is_module_key(key: str) -> bool:
    return key in MODULE_KEYS


def module_for_path(path: str) -> str | None:
    """The module an API path (below `/api/v1`) belongs to, or `None` for the
    always-on parts of the product."""
    for pattern, key in _COMPILED_PATHS:
        if pattern.search(path):
            return key
    return None


def modules_needing(key: str) -> tuple[str, ...]:
    """Keys of the modules that list `key` in `requires`."""
    return tuple(m.key for m in TOGGLEABLE_MODULES if key in m.requires)


def requirements_of(key: str) -> tuple[str, ...]:
    return _BY_KEY[key].requires
