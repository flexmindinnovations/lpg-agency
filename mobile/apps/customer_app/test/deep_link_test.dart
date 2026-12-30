import 'package:api_client/api_client.dart';
import 'package:auth/auth.dart';
import 'package:core/core.dart';
import 'package:customer_app/main.dart';
import 'package:customer_app/src/auth_provider.dart';
import 'package:customer_app/src/features/orders/data/cylinder_types_provider.dart';
import 'package:customer_app/src/features/orders/data/invoices_provider.dart';
import 'package:customer_app/src/features/orders/data/orders_provider.dart';
import 'package:customer_app/src/features/orders/presentation/order_detail_screen.dart';
import 'package:customer_app/src/push/push_notification_service.dart';
import 'package:customer_app/src/providers.dart';
import 'package:customer_app/src/router.dart';
import 'package:flutter/widgets.dart' show Size;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

const _principal = Principal(
  userId: 'user-1',
  tenantId: 'tenant-1',
  role: 'customer',
  permissions: {},
);

const _orderId = 'b2f3c9e0-0000-4000-8000-000000000001';

OrderResponse _order() => OrderResponse(
  id: _orderId,
  orderNumber: 'ORD000042',
  tenantId: 't1',
  branchId: 'b1',
  customerId: 'c1',
  addressId: 'a1',
  deliveryAddress: const DeliveryAddressPayload(
    addressLine: '12 Baker Street, Marylebone',
  ),
  status: 'confirmed',
  bookingSource: 'mobile_app',
  requestedDate: DateTime(2026, 12, 30, 10, 30),
  metadata: const {},
  totalAmount: 999,
  lines: const [
    OrderLineResponse(
      id: 'l1',
      cylinderTypeId: 'ct1',
      quantityOrdered: 2,
      quantityDelivered: 0,
      quantityPending: 2,
      quantityCollectedEmpty: 0,
      isBackordered: false,
      unitPrice: 499.5,
    ),
  ],
);

/// What the order screen reads, faked, so it shows the order (an unfaked read
/// would fail with a very long message that overflows the test window).
final _orderScreenOverrides = [
  deliveryCodeProvider.overrideWith((ref, id) async => null),
  pendingCancellationProvider.overrideWith((ref, id) async => null),
  orderHistoryProvider.overrideWith((ref, id) async => const []),
  cylinderTypeNamesProvider.overrideWith(
    (ref) async => {'ct1': 'Domestic 14.2kg'},
  ),
  orderableCylinderTypesProvider.overrideWith((ref) async => const []),
  invoicesProvider.overrideWith((ref) async => const []),
  orderDetailProvider.overrideWith((ref, id) async => _order()),
  orderRealtimeProvider.overrideWith(
    (ref, id) => const Stream<Map<String, dynamic>>.empty(),
  ),
];

/// A signed-in or signed-out start; signing in always works.
class _Repository implements AuthRepository {
  _Repository({required this.signedIn});

  final bool signedIn;

  @override
  String? accessToken = 'fake-access-token';

  @override
  Future<Result<Principal>> restoreSession() async => signedIn
      ? const Success(_principal)
      : const FailureResult(Failure(message: 'none', errorCode: 'NO_SESSION'));

  @override
  Future<Result<Principal>> login({
    required String email,
    required String password,
  }) async => const Success(_principal);

  @override
  Future<Result<Principal>> verifyOtp({
    required String tenantId,
    required String phoneNumber,
    required String code,
  }) async => const Success(_principal);

  @override
  Future<Result<void>> requestOtp({
    required String tenantId,
    required String phoneNumber,
  }) async => const Success(null);

  @override
  Future<Result<void>> requestPasswordReset({required String email}) async =>
      const Success(null);

  @override
  Future<Result<void>> confirmPasswordReset({
    required String resetToken,
    required String newPassword,
  }) async => const Success(null);

  @override
  Future<void> logout() async {}
}

/// Starts the app the way Android does when a link opens it: with the link's
/// path as the platform's first route.
Future<AuthController> _openLink(
  WidgetTester tester, {
  required String link,
  required bool signedIn,
}) async {
  // A tall surface, like the other screen tests: the order screen's load-error
  // state overflows the default 800x600 window.
  tester.view.physicalSize = const Size(1200, 4000);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  tester.platformDispatcher.defaultRouteNameTestValue = link;
  addTearDown(tester.platformDispatcher.clearDefaultRouteNameTestValue);
  final controller = AuthController(_Repository(signedIn: signedIn));
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        authControllerProvider.overrideWithValue(controller),
        ..._orderScreenOverrides,
        pushNotificationServiceProvider.overrideWithValue(
          PushNotificationService(
            NotificationApi(ApiClient(baseUrl: 'https://api.test').dio),
          ),
        ),
      ],
      child: const CustomerApp(),
    ),
  );
  await tester.pumpAndSettle();
  return controller;
}

GoRouter _router(WidgetTester tester) => ProviderScope.containerOf(
  tester.element(find.byType(CustomerApp)),
).read(routerProvider);

void main() {
  group('opening the app from an order link', () {
    testWidgets('signed in: lands on that order', (tester) async {
      await _openLink(tester, link: '/app/orders/$_orderId', signedIn: true);

      expect(find.byType(OrderDetailScreen), findsOneWidget);
      expect(_router(tester).state.uri.toString(), '/orders/$_orderId');
    });

    testWidgets('signed out: asks to sign in, then lands on that order', (
      tester,
    ) async {
      final controller = await _openLink(
        tester,
        link: '/app/orders/$_orderId',
        signedIn: false,
      );

      expect(find.textContaining('Sign in'), findsWidgets);
      expect(find.byType(OrderDetailScreen), findsNothing);

      await controller.login(email: 'a@example.com', password: 'x');
      await tester.pumpAndSettle();

      expect(find.byType(OrderDetailScreen), findsOneWidget);
      expect(_router(tester).state.uri.toString(), '/orders/$_orderId');
    });

    testWidgets('a link opened while the app is running goes to the order', (
      tester,
    ) async {
      await _openLink(tester, link: '/', signedIn: true);
      expect(find.byType(OrderDetailScreen), findsNothing);

      _router(tester).go('/app/orders/$_orderId');
      await tester.pumpAndSettle();

      expect(find.byType(OrderDetailScreen), findsOneWidget);
    });

    testWidgets('an address that is not an order id is not taken for one', (
      tester,
    ) async {
      await _openLink(tester, link: '/app/orders/a;b', signedIn: true);

      expect(find.byType(OrderDetailScreen), findsNothing);
    });
  });

  group('signing in without a link', () {
    testWidgets('still lands on the home screen', (tester) async {
      final controller = await _openLink(tester, link: '/', signedIn: false);
      expect(find.textContaining('Sign in'), findsWidgets);

      await controller.login(email: 'a@example.com', password: 'x');
      await tester.pumpAndSettle();

      expect(find.text('Order Gas Refill'), findsOneWidget);
    });

    testWidgets(
      'after the session ends, the next sign-in does not return to the last order',
      (tester) async {
        final controller = await _openLink(tester, link: '/', signedIn: true);
        _router(tester).go('/orders/$_orderId');
        await tester.pumpAndSettle();
        expect(find.byType(OrderDetailScreen), findsOneWidget);

        controller.handleSessionExpired();
        await tester.pumpAndSettle();
        expect(find.textContaining('Sign in'), findsWidgets);

        await controller.login(email: 'b@example.com', password: 'x');
        await tester.pumpAndSettle();

        expect(find.byType(OrderDetailScreen), findsNothing);
        expect(find.text('Order Gas Refill'), findsOneWidget);
      },
    );
  });
}
