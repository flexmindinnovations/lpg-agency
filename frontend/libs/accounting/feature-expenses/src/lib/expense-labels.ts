import type { ExpenseRequest } from '@lpg/shared/data-access';

export type PaymentMode = ExpenseRequest['mode'];

export const PAYMENT_MODES: { label: string; value: PaymentMode }[] = [
  { label: 'Cash', value: 'cash' },
  { label: 'Bank transfer', value: 'bank_transfer' },
  { label: 'UPI', value: 'upi' },
  { label: 'Cheque', value: 'cheque' },
];

export const MODE_LABELS: Record<string, string> = Object.fromEntries(
  PAYMENT_MODES.map((mode) => [mode.value, mode.label]),
);

/** What a row of the list is: an expense, a voided one, or a payment to a vendor. */
export type RowState = 'expense' | 'voided' | 'vendor_payment';

export const STATE_LABELS: Record<RowState, string> = {
  expense: 'Counted',
  voided: 'Voided',
  vendor_payment: 'Vendor payment',
};

export const STATE_SEVERITIES: Record<RowState, string> = {
  expense: 'success',
  voided: 'secondary',
  vendor_payment: 'info',
};

/** The name a payment to a vendor goes under in the list: it has no category. */
export const VENDOR_PURCHASES = 'Vendor purchases';

/** An expense may be dated this many days back by anyone but an agency admin. */
export const BACKDATE_LIMIT_DAYS = 90;

/** "2026-12-20" → that calendar day at local midnight (no UTC shift). */
export function fromIso(value: string | null | undefined): Date | null {
  if (!value) return null;
  const [y, m, d] = value.split('-').map(Number);
  return y && m && d ? new Date(y, m - 1, d) : null;
}

/** Anything up to two decimals and more than nothing, as the server requires. */
export const AMOUNT_PATTERN = /^\d+(\.\d{1,2})?$/;
