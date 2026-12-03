# 75 — Add driver: an employee who already has a driver profile

## Problem

Adding an employee with the Driver role creates their driver profile, with
licence number `PENDING`. **Add driver** still offered that employee, and the
server refused with "A driver with this employee code already exists." The
message pointed at the employee code. The check is on the employee, and no
other agency is involved.

## Change

- **Add driver** offers only employees without a driver profile. The lookup
  covers every profile, not only those the table's search is showing. If it
  fails, everyone is offered and the server still refuses a second profile.
- The field says that a Driver-role employee is already in the drivers list.
- **Edit** offers the driver's own employee and those without a profile.
- The message is now "This employee already has a driver profile." The error
  code `DUPLICATE_EMPLOYEE_CODE` is unchanged.

No API, database or mobile change.
