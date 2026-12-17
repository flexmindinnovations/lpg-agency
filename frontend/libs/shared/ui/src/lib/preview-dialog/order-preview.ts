import { formatDisplayDate } from '@lpg/shared/util';
import { bookingSourceLabel, formatCurrencyInr } from '../format/format';
import { toSentenceCase, type ChipSeverity } from '../status-chip-cell/status-chip-cell';
import type { PreviewData } from './preview-dialog';

/** The part of an order the quick view reads; an `OrderResponse` has all of it. */
export interface OrderPreviewSource {
  id: string;
  order_number?: string | null;
  status: string;
  /** Who the order is for. */
  customer?: {
    full_name: string;
    phone_number: string;
    consumer_number?: string | null;
  } | null;
  requested_date: string;
  booking_source: string;
  payment_method_preference: string | null;
  total_amount: string | null;
  delivery_address: { address_line: string };
  lines: {
    cylinder_type_id: string;
    quantity_ordered: number;
    quantity_delivered: number;
    unit_price?: string | null;
  }[];
}

const ORDER_STATUS_SEVERITY: Record<string, ChipSeverity> = {
  draft: 'secondary',
  booked: 'info',
  confirmed: 'info',
  assigned: 'warn',
  ready_for_dispatch: 'warn',
  out_for_delivery: 'warn',
  delivered: 'success',
  failed_delivery: 'danger',
  cancelled: 'danger',
  closed: 'success',
};

/** Who placed the order: name, phone and, when there is one, the consumer number. */
function customerFields(customer: OrderPreviewSource['customer']): PreviewData['fields'] {
  if (!customer) return [];
  return [
    { label: 'Customer', value: customer.full_name },
    { label: 'Phone', value: customer.phone_number },
    ...(customer.consumer_number
      ? [{ label: 'Consumer No', value: customer.consumer_number }]
      : []),
  ];
}

/** What the shared quick-view dialog shows for an order. One mapping for every screen. */
export function orderPreviewData(
  order: OrderPreviewSource,
  cylinderTypeName: (cylinderTypeId: string) => string,
): PreviewData {
  return {
    title: order.order_number ?? order.id,
    tags: [
      {
        label: toSentenceCase(order.status),
        severity: ORDER_STATUS_SEVERITY[order.status] ?? 'secondary',
      },
    ],
    fields: [
      ...customerFields(order.customer),
      { label: 'Requested Date', value: formatDisplayDate(order.requested_date) },
      { label: 'Booking Source', value: bookingSourceLabel(order.booking_source) },
      {
        label: 'Payment Method',
        value: order.payment_method_preference
          ? toSentenceCase(order.payment_method_preference)
          : '—',
      },
      {
        label: 'Total Amount',
        value: order.total_amount ? formatCurrencyInr(order.total_amount) : '—',
      },
    ],
    fullWidthFields: [{ label: 'Delivery Address', value: order.delivery_address.address_line }],
    linesHeading: 'Line Items',
    lines: order.lines.map((line) => ({
      name: cylinderTypeName(line.cylinder_type_id),
      detail: `Ordered ${line.quantity_ordered} · Delivered ${line.quantity_delivered}`,
      amount: line.unit_price ? formatCurrencyInr(line.unit_price) : '—',
    })),
  };
}
