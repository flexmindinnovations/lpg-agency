import 'dart:convert';

import 'package:api_client/api_client.dart';
import 'package:customer_app/src/features/payments/data/order_payments_provider.dart';
import 'package:customer_app/src/i18n/customer_strings.dart';
import 'package:customer_app/src/features/payments/presentation/pay_online_section.dart';
import 'package:customer_app/src/providers.dart';
import 'package:design_system/design_system.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/pump_screen.dart';

Map<String, dynamic> _payment({
  String id = 'op-1',
  String status = 'created',
  int failedAttempts = 0,
  String? failureReason,
  String? providerPaymentId,
  String? methodDetail,
}) => {
  'online_payment_id': id,
  'order_id': 'order-1',
  'invoice_id': null,
  'amount': '945.00',
  'currency': 'INR',
  'status': status,
  'provider': 'razorpay',
  'payment_url': 'https://rzp.io/i/abc',
  'expires_at': '2026-12-31T12:00:00Z',
  'paid_at': status == 'paid' ? '2026-12-30T10:09:00Z' : null,
  'payment_method': status == 'paid' ? 'card' : null,
  'applied_to_invoice': false,
  'created_at': '2026-12-30T10:00:00Z',
  'provider_payment_id': providerPaymentId,
  'method_detail': methodDetail,
  'failure_reason': failureReason,
  'failed_attempts': failedAttempts,
  'last_failed_at': failedAttempts > 0 ? '2026-12-30T10:05:00Z' : null,
};

/// What the server says: the order's tries, and how a refresh answers.
class _FakeServer implements HttpClientAdapter {
  _FakeServer(this.payments);

  List<Map<String, dynamic>> payments;

  /// The status a refresh of the open payment comes back with.
  String refreshStatus = 'created';
  final refreshed = <String>[];

  ResponseBody _json(Object body, [int status = 200]) =>
      ResponseBody.fromString(
        jsonEncode(body),
        status,
        headers: {
          Headers.contentTypeHeader: [Headers.jsonContentType],
        },
      );

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    final path = options.path;
    if (path.endsWith('/online-payments') && options.method == 'GET') {
      return _json({'items': payments});
    }
    if (path.endsWith('/refresh')) {
      final id = path.split('/').reversed.elementAt(1);
      refreshed.add(id);
      final open = payments.firstWhere((p) => p['online_payment_id'] == id);
      final updated = {
        ...open,
        'status': refreshStatus,
        'paid_at': refreshStatus == 'paid' ? '2026-12-30T10:09:00Z' : null,
        'payment_method': refreshStatus == 'paid' ? 'upi' : null,
        'provider_payment_id': refreshStatus == 'paid' ? 'pay_late' : null,
      };
      payments = [
        for (final p in payments)
          if (p['online_payment_id'] == id) updated else p,
      ];
      return _json(updated);
    }
    return _json({'detail': 'not faked'}, 404);
  }

  @override
  void close({bool force = false}) {}
}

Widget _screen(_FakeServer server, {bool canPay = true, VoidCallback? onPaid}) {
  final dio = Dio()..httpClientAdapter = server;
  return ProviderScope(
    overrides: [
      paymentApiProvider.overrideWithValue(PaymentApi(dio)),
      onlinePaymentAvailableProvider.overrideWith((ref) async => true),
    ],
    child: MaterialApp(
      theme: LpgTheme.light,
      localizationsDelegates: customerLocalizationsDelegates,
      home: Scaffold(
        body: SingleChildScrollView(
          child: PayOnlineSection(
            orderId: 'order-1',
            canPay: canPay,
            onPaid: onPaid,
          ),
        ),
      ),
    ),
  );
}

void main() {
  group('PayOnlineSection', () {
    testWidgets('a paid order shows how it was paid and its payment id', (
      tester,
    ) async {
      final server = _FakeServer([
        _payment(
          status: 'paid',
          providerPaymentId: 'pay_abc123',
          methodDetail: 'Visa credit card ending 4242',
        ),
      ]);
      await pumpScreen(tester, _screen(server));

      expect(find.text('Paid online'), findsOneWidget);
      expect(
        find.textContaining('Visa credit card ending 4242'),
        findsOneWidget,
      );
      expect(find.textContaining('Paid 30 Dec 2026'), findsOneWidget);
      expect(find.text('Payment ID pay_abc123'), findsOneWidget);
      expect(find.text('Pay Online'), findsNothing);
      expect(server.refreshed, isEmpty);
    });

    testWidgets('the payment id is copied on a tap', (tester) async {
      final copied = <String>[];
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        (call) async {
          if (call.method == 'Clipboard.setData') {
            copied.add((call.arguments as Map)['text'] as String);
          }
          return null;
        },
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          SystemChannels.platform,
          null,
        ),
      );
      final server = _FakeServer([
        _payment(status: 'paid', providerPaymentId: 'pay_abc123'),
      ]);
      await pumpScreen(tester, _screen(server));

      await tester.tap(find.text('Payment ID pay_abc123'));
      await tester.pump();

      expect(copied, ['pay_abc123']);
      expect(find.text('Payment ID copied'), findsOneWidget);
      await tester.pumpAndSettle(const Duration(seconds: 5));
    });

    testWidgets('with no try yet it offers Pay Online and nothing else', (
      tester,
    ) async {
      final server = _FakeServer(const []);
      await pumpScreen(tester, _screen(server));

      expect(find.text('Pay Online'), findsOneWidget);
      expect(find.text('Check Payment Status'), findsNothing);
      expect(find.text('Waiting for your payment'), findsNothing);
      expect(server.refreshed, isEmpty);
    });

    testWidgets('a failed try says why and offers Try again', (tester) async {
      final server = _FakeServer([
        _payment(failedAttempts: 2, failureReason: 'Card declined by the bank'),
      ]);
      await pumpScreen(tester, _screen(server));

      expect(find.text('Your payment did not go through'), findsOneWidget);
      expect(find.text('Reason: Card declined by the bank'), findsOneWidget);
      expect(find.text('Try again'), findsOneWidget);
      expect(find.text('Pay Online'), findsNothing);
      expect(find.text('Check Payment Status'), findsOneWidget);
    });

    testWidgets(
      'a failed try with no reason still says it did not go through',
      (tester) async {
        final server = _FakeServer([_payment(failedAttempts: 1)]);
        await pumpScreen(tester, _screen(server));

        expect(find.text('Your payment did not go through'), findsOneWidget);
        expect(find.textContaining('Reason:'), findsNothing);
        expect(find.text('Try again'), findsOneWidget);
      },
    );

    testWidgets('an open link with no failure says it is waiting', (
      tester,
    ) async {
      final server = _FakeServer([_payment()]);
      await pumpScreen(tester, _screen(server));

      expect(find.text('Waiting for your payment'), findsOneWidget);
      expect(find.text('Pay Online'), findsOneWidget);
      expect(find.text('Try again'), findsNothing);
      expect(find.text('Check Payment Status'), findsOneWidget);
    });

    testWidgets(
      'a payment left open (the app was closed) is re-checked once, quietly, when the section opens',
      (tester) async {
        final server = _FakeServer([_payment()]);
        await pumpScreen(tester, _screen(server));

        expect(server.refreshed, ['op-1']);
        // Still open: no toast about it, the card just stays.
        expect(
          find.text('We have not received this payment yet.'),
          findsNothing,
        );
        expect(find.text('Waiting for your payment'), findsOneWidget);
      },
    );

    testWidgets(
      'if the re-check finds it paid, the card turns to paid and the parent is told',
      (tester) async {
        final server = _FakeServer([_payment()])..refreshStatus = 'paid';
        var told = 0;
        await pumpScreen(tester, _screen(server, onPaid: () => told++));

        expect(told, 1);
        expect(find.text('Paid online'), findsOneWidget);
        expect(find.text('Payment ID pay_late'), findsOneWidget);
        expect(find.text('Pay Online'), findsNothing);
        await tester.pumpAndSettle(const Duration(seconds: 5));
      },
    );

    testWidgets('an order that cannot be paid now is not re-checked', (
      tester,
    ) async {
      final server = _FakeServer([_payment()]);
      await pumpScreen(tester, _screen(server, canPay: false));

      expect(server.refreshed, isEmpty);
      expect(find.text('Waiting for your payment'), findsNothing);
    });

    testWidgets('coming back to the app re-checks the open payment again', (
      tester,
    ) async {
      final server = _FakeServer([_payment()]);
      await pumpScreen(tester, _screen(server));
      expect(server.refreshed, hasLength(1));

      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pumpAndSettle();

      expect(server.refreshed, hasLength(2));
    });

    testWidgets('Check Payment Status says so when nothing has arrived', (
      tester,
    ) async {
      final server = _FakeServer([_payment()]);
      await pumpScreen(tester, _screen(server));

      await tester.tap(find.text('Check Payment Status'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(server.refreshed, hasLength(2));
      expect(
        find.text('We have not received this payment yet.'),
        findsOneWidget,
      );
      await tester.pumpAndSettle(const Duration(seconds: 5));
    });

    testWidgets(
      'an expired link is not "waiting": Pay Online makes a new one',
      (tester) async {
        final server = _FakeServer([_payment(status: 'expired')]);
        await pumpScreen(tester, _screen(server));

        expect(find.text('Waiting for your payment'), findsNothing);
        expect(find.text('Check Payment Status'), findsNothing);
        expect(find.text('Pay Online'), findsOneWidget);
        expect(server.refreshed, isEmpty);
      },
    );
  });
}
