/**
 * The figures of a vendor bill as the server works them out (feature 85), so the
 * form can show the same total the saved bill will have. Whole paise as integers
 * (BigInt for the products), rounded half-up like `to_cents` on the server: a
 * line is `quantity x rate` to the paisa, its GST is that amount x the line's
 * rate to the paisa, and the bill's tax is the sum of the lines' taxes.
 */

/** "2389.2545" → 23892545 (scaled by 10^decimals); null when it is not a number with that few decimals. */
export function parseScaled(
  value: unknown,
  decimals: number,
  allowNegative = false,
): bigint | null {
  const text = String(value ?? '').trim();
  const pattern = new RegExp(`^${allowNegative ? '-?' : ''}\\d+(\\.\\d{1,${decimals}})?$`);
  if (!pattern.test(text)) return null;
  const negative = text.startsWith('-');
  const [whole, fraction = ''] = text.replace('-', '').split('.');
  const scaled = BigInt(whole + fraction.padEnd(decimals, '0'));
  return negative ? -scaled : scaled;
}

function divideHalfUp(numerator: bigint, denominator: bigint): bigint {
  return (numerator * 2n + denominator) / (denominator * 2n);
}

export interface BillLineDraft {
  readonly quantity: number | null;
  readonly rate: unknown;
  readonly gstRatePercent: unknown;
}

export interface BillLineFigures {
  readonly amountPaise: number;
  readonly taxPaise: number;
}

export interface BillTotals {
  readonly lines: readonly BillLineFigures[];
  readonly subTotalPaise: number;
  readonly taxTotalPaise: number;
  readonly totalPaise: number;
}

/** A line with no usable quantity or rate counts as nothing until it is filled in. */
export function lineFigures(line: BillLineDraft): BillLineFigures {
  const rate = parseScaled(line.rate, 4);
  const quantity = line.quantity;
  if (rate === null || quantity === null || !Number.isInteger(quantity) || quantity < 1) {
    return { amountPaise: 0, taxPaise: 0 };
  }
  const amount = divideHalfUp(BigInt(quantity) * rate, 100n);
  const gst = parseScaled(line.gstRatePercent, 2) ?? 0n;
  const tax = divideHalfUp(amount * gst, 10000n);
  return { amountPaise: Number(amount), taxPaise: Number(tax) };
}

export function billTotals(lines: readonly BillLineDraft[], roundOff: unknown): BillTotals {
  const figures = lines.map(lineFigures);
  const subTotalPaise = figures.reduce((sum, line) => sum + line.amountPaise, 0);
  const taxTotalPaise = figures.reduce((sum, line) => sum + line.taxPaise, 0);
  const roundOffPaise = Number(parseScaled(roundOff, 2, true) ?? 0n);
  return {
    lines: figures,
    subTotalPaise,
    taxTotalPaise,
    totalPaise: subTotalPaise + taxTotalPaise + roundOffPaise,
  };
}

/** The round-off that brings the bill to a whole rupee, e.g. 155062.62 → "0.38". */
export function roundOffToRupee(subTotalPaise: number, taxTotalPaise: number): string {
  const paise = (subTotalPaise + taxTotalPaise) % 100;
  const adjustment = paise >= 50 ? 100 - paise : -paise;
  return paiseToRupees(adjustment);
}

export function paiseToRupees(paise: number): string {
  const negative = paise < 0;
  const absolute = Math.abs(paise);
  const rupees = Math.trunc(absolute / 100);
  const rest = String(absolute % 100).padStart(2, '0');
  return `${negative ? '-' : ''}${rupees}.${rest}`;
}
