import 'package:admin_app/src/features/orders/domain/order_price_view.dart';
import 'package:admin_app/src/i18n/admin_strings.dart';
import 'package:api_client/api_client.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

Map<String, dynamic> _order({
  String status = 'booked',
  String? total,
  String? tax,
  String? payable,
  Map<String, dynamic>? estimate,
}) => {
  'id': 'o-1',
  'tenant_id': 't',
  'branch_id': 'b',
  'customer_id': 'c',
  'address_id': 'a',
  'delivery_address': {'address_line': '12 MG Road'},
  'status': status,
  'booking_source': 'customer_app',
  'requested_date': '2026-12-28T00:00:00Z',
  'metadata': <String, dynamic>{},
  'total_amount': total,
  'tax_amount': tax,
  'payable_amount': payable,
  'price_estimate': estimate,
  'lines': [
    {
      'id': 'l-1',
      'cylinder_type_id': 'c-1',
      'quantity_ordered': 2,
      'quantity_delivered': 0,
      'quantity_pending': 0,
      'quantity_collected_empty': 0,
      'is_backordered': false,
      'unit_price': total == null ? null : '905.50',
    },
  ],
};

Map<String, dynamic> _estimate({
  String? tax = '90.55',
  String? payable = '1901.55',
  bool includesGst = false,
}) => {
  'lines': [
    {'line_id': 'l-1', 'unit_price': '905.50'},
  ],
  'total_amount': '1811.00',
  'tax_amount': tax,
  'payable_amount': payable,
  'prices_include_gst': includesGst,
};

OrderPriceView _view(Map<String, dynamic> json) => OrderPriceView(
  OrderResponse.fromJson(json),
  adminStringsFor(const Locale('en')),
);

void main() {
  group('a booked order with an estimate', () {
    final view = _view(_order(estimate: _estimate()));
    final line = OrderResponse.fromJson(_order()).lines.single;

    test('is an estimate, not a price', () {
      expect(view.isPriced, isFalse);
      expect(view.isEstimate, isTrue);
      expect(view.hasAmounts, isTrue);
    });

    test('prices each line at the estimate times the quantity', () {
      expect(view.lineAmount(line), 1811.0);
    });

    test('shows the price, the GST and an estimated total to pay', () {
      expect(view.breakdown.map((r) => (r.label, r.amount)), [
        ('Price before GST', 1811.0),
        ('GST', 90.55),
      ]);
      expect(view.totalLabel, 'Estimated total to pay');
      expect(view.total, 1901.55);
    });

    test('says it is fixed on confirmation', () {
      expect(view.note, contains('fixed when you confirm'));
    });

    test('reads a price that includes GST as including it', () {
      final v = _view(_order(estimate: _estimate(includesGst: true)));
      expect(v.breakdown.first.label, 'Price including GST');
    });
  });

  test(
    'an estimate with no GST rate shows only a price, and says where to set it',
    () {
      final v = _view(_order(estimate: _estimate(tax: null, payable: null)));

      expect(v.breakdown, isEmpty);
      expect(v.totalLabel, 'Estimated price');
      expect(v.total, 1811.0);
      expect(v.note, contains('Cylinders & Prices'));
    },
  );

  test(
    'a booked order the server cannot estimate says the price comes on confirmation',
    () {
      final v = _view(_order());
      final line = OrderResponse.fromJson(_order()).lines.single;

      expect(v.isPriced, isFalse);
      expect(v.isEstimate, isFalse);
      expect(v.hasAmounts, isFalse);
      expect(v.lineAmount(line), isNull);
      expect(v.total, isNull);
      expect(v.totalLabel, 'Total amount');
      expect(v.note, isNull);
    },
  );

  test('a priced order shows its fixed price and ignores any estimate', () {
    final v = _view(
      _order(
        status: 'confirmed',
        total: '1811.00',
        tax: '90.55',
        payable: '1901.55',
        estimate: _estimate(payable: '1.00'),
      ),
    );
    final line = OrderResponse.fromJson(_order(total: '1811.00')).lines.single;

    expect(v.isPriced, isTrue);
    expect(v.isEstimate, isFalse);
    expect(v.lineAmount(line), 1811.0);
    expect(v.totalLabel, 'Total to pay');
    expect(v.total, 1901.55);
    expect(v.note, isNull);
    expect(v.breakdown.first.label, 'Price before GST');
  });

  test('a booked order that already has a price counts as priced', () {
    final v = _view(_order(total: '1811.00'));

    expect(v.isPriced, isTrue);
    expect(v.total, 1811.0);
  });
}
