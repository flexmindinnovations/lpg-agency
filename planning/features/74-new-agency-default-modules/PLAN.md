# Feature 74: New agencies start with every module but the extras

Owner report, 2026-12-03: AI Command Center, Scales and Cylinder Units should be
hidden for every newly created agency, but a new agency showed them in the
sidebar.

## Cause

ADR-077 made every module off for a new agency. The super admin then switches
modules on in the Platform Console, and its "All modules" switch turned on all
14, including these three. Nothing in the code treated them differently.

## Decision (owner, 2026-12-03)

A new agency starts with every module on **except** the three extras, and the
"All modules" switch leaves the extras alone; each has its own switch.

## Changes

- `backend/src/lpg/domain/license/modules.py`: `ToggleableModule.on_for_new_agency`
  (False for `ai_command_center`, `scales`, `cylinder_units`) and
  `MODULES_ON_FOR_NEW_AGENCY`.
- `backend/src/lpg/application/license/module_access.py`:
  `SwitchOnNewAgencyModulesUseCase`; `ModuleState.on_for_new_agency`.
- `backend/src/lpg/application/tenant/provision_tenant.py`: switches the modules
  on after the tenant is committed and before the admin is invited; a failure
  closes the half-created tenant.
- `backend/src/lpg/api/v1/routers/platform.py`: runs that step in the new
  tenant's own scope. `ModuleResponse.on_for_new_agency` in both module lists.
- `backend/openapi/openapi.json` and the generated client model.
- `frontend/libs/platform/feature-agencies/.../agency-modules.ts`: "All modules"
  turns on only the standard modules (and still turns everything off); the
  extras are marked in the dialog.
- ADR-077 addendum.

No migration: existing agencies keep their switches.

## Tests

- Unit: the starting set is every module but the three, and each starting
  module's requirements start on too; the use case switches them on in one
  commit; `ListModulesUseCase` reports the flag; provisioning order and the
  close-on-failure path.
- Integration: switching on a new agency's modules writes exactly that set
  under row-level security.
- Dashboard: the "All modules" switch skips the extras; the extras are marked.
