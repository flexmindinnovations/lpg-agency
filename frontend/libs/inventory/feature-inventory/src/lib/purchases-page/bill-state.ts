import type { VendorBillResponse } from '@lpg/shared/data-access';

/**
 * A bill's contents (vendor, lines, amounts) can be rewritten or the bill
 * cancelled only while it is live and no stock has been received or counted
 * payment made against it; its due date, terms and notes can always change.
 */
export function isBillUntouched(bill: VendorBillResponse | null): boolean {
  return (
    !!bill &&
    !bill.is_cancelled &&
    bill.lines.every((line) => line.received_quantity === 0) &&
    bill.payments.every((payment) => payment.is_voided)
  );
}
