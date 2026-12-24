import { billTotals, lineFigures, paiseToRupees, parseScaled, roundOffToRupee } from './bill-math';

describe('bill figures', () => {
  it('reads decimals exactly and refuses what has too many', () => {
    expect(parseScaled('2389.2545', 4)).toBe(23892545n);
    expect(parseScaled('100', 4)).toBe(1000000n);
    expect(parseScaled('2389.25455', 4)).toBeNull();
    expect(parseScaled('abc', 4)).toBeNull();
    expect(parseScaled('-0.38', 2)).toBeNull();
    expect(parseScaled('-0.38', 2, true)).toBe(-38n);
  });

  it('works a line to the paisa, half-up, like the server', () => {
    // 55 x 2389.2545 = 131,408.9975 → 131,409.00; 18% of that = 23,653.62
    expect(lineFigures({ quantity: 55, rate: '2389.2545', gstRatePercent: '18' })).toEqual({
      amountPaise: 13140900,
      taxPaise: 2365362,
    });
    // half a paisa rounds up: 1 x 0.005 = 0.01
    expect(lineFigures({ quantity: 1, rate: '0.005', gstRatePercent: 0 }).amountPaise).toBe(1);
  });

  it('counts a line that is not filled in as nothing', () => {
    for (const line of [
      { quantity: null, rate: '10', gstRatePercent: 18 },
      { quantity: 0, rate: '10', gstRatePercent: 18 },
      { quantity: 2, rate: '', gstRatePercent: 18 },
      { quantity: 2, rate: 'x', gstRatePercent: 18 },
    ]) {
      expect(lineFigures(line)).toEqual({ amountPaise: 0, taxPaise: 0 });
    }
  });

  it('totals the lines and applies the round-off', () => {
    const totals = billTotals(
      [
        { quantity: 55, rate: '2389.2545', gstRatePercent: '18' },
        { quantity: 2, rate: '100.00', gstRatePercent: '5' },
      ],
      '-0.02',
    );
    expect(totals.subTotalPaise).toBe(13140900 + 20000);
    expect(totals.taxTotalPaise).toBe(2365362 + 1000);
    expect(totals.totalPaise).toBe(13140900 + 20000 + 2365362 + 1000 - 2);
  });

  it('suggests the round-off that makes a whole rupee', () => {
    expect(roundOffToRupee(13140900, 2365362)).toBe('0.38');
    expect(roundOffToRupee(10000, 1830)).toBe('-0.30');
    expect(roundOffToRupee(10000, 0)).toBe('0.00');
    expect(paiseToRupees(-5)).toBe('-0.05');
  });
});
