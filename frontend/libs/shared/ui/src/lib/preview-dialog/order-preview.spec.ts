import { orderPreviewData, type OrderPreviewSource } from './order-preview';

function order(overrides: Partial<OrderPreviewSource> = {}): OrderPreviewSource {
  return {
    id: 'o1',
    order_number: 'ORD-1',
    status: 'out_for_delivery',
    requested_date: '2026-12-16',
    booking_source: 'staff',
    payment_method_preference: 'cash',
    total_amount: '1500.00',
    delivery_address: { address_line: '8, Albahar Society, Pune' },
    lines: [
      {
        cylinder_type_id: 'ct1',
        quantity_ordered: 2,
        quantity_delivered: 1,
        unit_price: '750.00',
      },
    ],
    ...overrides,
  };
}

describe('orderPreviewData', () => {
  const name = (id: string) => (id === 'ct1' ? '14.2 kg' : id);

  it('titles the order by its number and tags its status', () => {
    const data = orderPreviewData(order(), name);

    expect(data.title).toBe('ORD-1');
    expect(data.tags).toEqual([{ label: 'Out for delivery', severity: 'warn' }]);
  });

  it('says who the order is for, first, and leaves it out when the customer is not known', () => {
    const customer = {
      full_name: 'Suresh Babu',
      phone_number: '9876543210',
      consumer_number: '123',
    };

    const known = orderPreviewData(order({ customer }), name).fields;
    expect(known.slice(0, 3)).toEqual([
      { label: 'Customer', value: 'Suresh Babu' },
      { label: 'Phone', value: '9876543210' },
      { label: 'Consumer No', value: '123' },
    ]);

    const noNumber = orderPreviewData(
      order({ customer: { ...customer, consumer_number: null } }),
      name,
    );
    expect(noNumber.fields.map((f) => f.label)).not.toContain('Consumer No');
    expect(orderPreviewData(order(), name).fields.map((f) => f.label)).not.toContain('Customer');
  });

  it('falls back to the id when the order has no number', () => {
    expect(orderPreviewData(order({ order_number: null }), name).title).toBe('o1');
  });

  it('shows the address on its own row and a dash for what is missing', () => {
    const data = orderPreviewData(
      order({ payment_method_preference: null, total_amount: null }),
      name,
    );

    expect(data.fullWidthFields).toEqual([
      { label: 'Delivery Address', value: '8, Albahar Society, Pune' },
    ]);
    const values = Object.fromEntries(data.fields.map((f) => [f.label, f.value]));
    expect(values['Payment Method']).toBe('—');
    expect(values['Total Amount']).toBe('—');
  });

  it('lists each line with the cylinder type, what was ordered and delivered, and its price', () => {
    const [line] = orderPreviewData(order(), name).lines ?? [];

    expect(line.name).toBe('14.2 kg');
    expect(line.detail).toBe('Ordered 2 · Delivered 1');
    expect(line.amount).toContain('750');
  });
});
