import 'package:admin_app/src/features/orders/data/orders_provider.dart';
import 'package:admin_app/src/features/orders/presentation/order_detail_screen.dart';
import 'package:admin_app/src/i18n/admin_strings.dart';
import 'package:api_client/api_client.dart';
import 'package:design_system/design_system.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

OrderResponse _booked({Map<String, dynamic>? estimate}) =>
    OrderResponse.fromJson({
      'id': 'o-1',
      'order_number': 'ORD000044',
      'tenant_id': 't',
      'branch_id': 'b',
      'customer_id': 'c',
      'address_id': 'a',
      'delivery_address': {'address_line': '12 MG Road'},
      'status': 'booked',
      'booking_source': 'customer_app',
      'requested_date': '2026-12-28T00:00:00Z',
      'metadata': <String, dynamic>{},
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
        },
      ],
    });

Future<void> _pump(WidgetTester tester, OrderResponse order) async {
  tester.view.physicalSize = const Size(400, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        adminOrderDetailProvider.overrideWith((ref, id) async => order),
        cylinderNamesProvider.overrideWith(
          (ref) async => {'c-1': '19 kg Commercial'},
        ),
        orderHistoryProvider.overrideWith((ref, id) async => const []),
      ],
      child: MaterialApp(
        theme: LpgTheme.light,
        localizationsDelegates: adminLocalizationsDelegates,
        home: const OrderDetailScreen(orderId: 'o-1'),
      ),
    ),
  );
  await tester.pump();
  await tester.pump();
}

void main() {
  testWidgets(
    'a booked order shows what it would cost, marked as an estimate',
    (tester) async {
      await _pump(
        tester,
        _booked(
          estimate: {
            'lines': [
              {'line_id': 'l-1', 'unit_price': '905.50'},
            ],
            'total_amount': '1811.00',
            'tax_amount': '90.55',
            'payable_amount': '1901.55',
            'prices_include_gst': false,
          },
        ),
      );

      expect(find.text('Estimate'), findsOneWidget);
      expect(find.text('Estimated total to pay'), findsOneWidget);
      expect(find.text('Price before GST'), findsOneWidget);
      expect(find.textContaining('fixed when you confirm'), findsOneWidget);
      expect(find.text('Priced on confirmation'), findsNothing);
      expect(find.text('On confirmation'), findsNothing);
      expect(find.textContaining('1,901.55'), findsOneWidget);
    },
  );

  testWidgets(
    'with no estimate the order says the price comes on confirmation',
    (tester) async {
      await _pump(tester, _booked());

      expect(find.text('Priced on confirmation'), findsOneWidget);
      expect(find.text('On confirmation'), findsOneWidget);
      expect(find.text('Estimate'), findsNothing);
    },
  );
}
