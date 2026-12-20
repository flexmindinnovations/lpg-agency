import 'package:api_client/api_client.dart';
import 'package:design_system/design_system.dart';
import 'package:driver_app/src/features/cash_handover/data/cash_handover_provider.dart';
import 'package:driver_app/src/features/delivery/data/active_route_provider.dart';
import 'package:driver_app/src/features/profile/data/profile_provider.dart';
import 'package:driver_app/src/features/return_count/data/return_count_provider.dart';
import 'package:driver_app/src/features/delivery/data/location_sharing.dart';
import 'package:driver_app/src/features/delivery/presentation/today_screen.dart';
import 'package:driver_app/src/i18n/driver_strings.dart';
import 'package:driver_app/src/features/van_load/data/van_load_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

RouteCashHandover _cashView() => RouteCashHandover(
  routeId: 'route-9',
  driverId: 'driver-1',
  routeStatus: 'completed',
  routeDate: DateTime(2026, 8, 30),
  expectedAmount: 1200,
  cashStopCount: 2,
);

RouteSummary _route({
  String status = 'in_progress',
  DateTime? date,
  String? routeNumber,
  List<RouteStopSummary> stops = const [
    RouteStopSummary(
      id: 's1',
      orderId: 'aaaa1111bbbb',
      sequenceNumber: 1,
      status: 'delivered',
    ),
    RouteStopSummary(
      id: 's2',
      orderId: 'cccc2222dddd',
      orderNumber: 'ORD000027',
      sequenceNumber: 2,
      status: 'pending',
    ),
  ],
}) => RouteSummary(
  id: 'route-1',
  status: status,
  driverId: 'driver-1',
  vehicleId: 'vehicle-1',
  date: date ?? DateTime(2026, 10, 20),
  stops: stops,
  routeNumber: routeNumber,
);

class _FakeController extends LocationSharingController {
  _FakeController()
    : super(
        routeApi: RouteApi(ApiClient(baseUrl: 'https://test').dio),
        geolocator: const DriverGeolocator(),
      );

  @override
  Future<void> start(String routeId) async {}

  @override
  void stop() {}
}

Widget _screen({
  RouteSummary? route,
  RouteCashHandover? pendingCash,
  RouteSummary? pendingLoad,
  List<RouteSummary> pendingCounts = const [],
}) => ProviderScope(
  overrides: [
    activeRouteProvider.overrideWith((ref) async => route),
    driverProfileProvider.overrideWith(
      (ref) async => const DriverMe(
        driverId: 'driver-1',
        name: 'Ravi',
        phoneNumber: '+919000000001',
        licenseNumber: 'TS0920230001',
        status: 'active',
        vehicle: DriverMeVehicle(
          registrationNumber: 'TS09AB1234',
          make: 'Tata',
          model: 'Ace',
        ),
      ),
    ),
    pendingCashHandoversProvider.overrideWith((ref) async => [?pendingCash]),
    pendingLoadProvider.overrideWith((ref) async => pendingLoad),
    pendingReturnCountsProvider.overrideWith((ref) async => pendingCounts),
    locationSharingControllerProvider.overrideWithValue(_FakeController()),
    locationSharingStateProvider.overrideWith(
      (ref) => Stream.value(const LocationSharingState()),
    ),
  ],
  child: MaterialApp(
    theme: LpgTheme.light,
    localizationsDelegates: driverLocalizationsDelegates,
    home: const TodayScreen(),
  ),
);

void main() {
  group('TodayScreen', () {
    testWidgets('shows an empty state when there is no route', (tester) async {
      await tester.pumpWidget(_screen());
      await tester.pumpAndSettle();

      expect(find.text('No route assigned yet.'), findsOneWidget);
    });

    testWidgets('shows delivered, remaining and failed in the hero', (
      tester,
    ) async {
      await tester.pumpWidget(_screen(route: _route()));
      await tester.pumpAndSettle();

      expect(
        find.descendant(
          of: find.byType(LpgHeroCard),
          matching: find.byType(LpgHeroStats),
        ),
        findsOneWidget,
      );
      expect(find.text('Delivered'), findsOneWidget);
      expect(find.text('Remaining'), findsOneWidget);
      expect(find.text('Failed'), findsOneWidget);
    });

    testWidgets('calls a trip saved for a later day the next trip', (
      tester,
    ) async {
      final later = DateTime.now().add(const Duration(days: 3));
      await tester.pumpWidget(
        _screen(
          route: _route(
            status: 'planned',
            date: later,
            routeNumber: 'RT-20261221-01',
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Next trip'), findsOneWidget);
      expect(find.text("Today's route"), findsNothing);
      expect(find.textContaining('RT-20261221-01'), findsOneWidget);
    });

    testWidgets("calls a trip of today or earlier today's route", (
      tester,
    ) async {
      await tester.pumpWidget(_screen(route: _route()));
      await tester.pumpAndSettle();

      expect(find.text("Today's route"), findsOneWidget);
      expect(find.text('Next trip'), findsNothing);
    });

    testWidgets('lists the stops after the next one', (tester) async {
      const stops = [
        RouteStopSummary(
          id: 's1',
          orderId: 'a1',
          orderNumber: 'ORD000001',
          sequenceNumber: 1,
          status: 'pending',
        ),
        RouteStopSummary(
          id: 's2',
          orderId: 'a2',
          orderNumber: 'ORD000002',
          sequenceNumber: 2,
          status: 'pending',
        ),
        RouteStopSummary(
          id: 's3',
          orderId: 'a3',
          orderNumber: 'ORD000003',
          sequenceNumber: 3,
          status: 'pending',
        ),
      ];
      await tester.pumpWidget(_screen(route: _route(stops: stops)));
      await tester.pumpAndSettle();

      expect(find.text('Order ORD000001'), findsOneWidget);
      expect(find.text('Then · 2 more stops'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Order ORD000002'), 200);
      expect(find.text('Order ORD000002'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Order ORD000003'), 200);
      expect(find.text('Order ORD000003'), findsOneWidget);
    });

    testWidgets('lists only a few later stops of a long run, with See all', (
      tester,
    ) async {
      final stops = [
        for (var i = 1; i <= 40; i++)
          RouteStopSummary(
            id: 's$i',
            orderId: 'o$i',
            orderNumber: 'ORD${i.toString().padLeft(6, '0')}',
            sequenceNumber: i,
            status: 'pending',
          ),
      ];
      await tester.pumpWidget(_screen(route: _route(stops: stops)));
      await tester.pumpAndSettle();

      expect(find.text('Then · 39 more stops'), findsOneWidget);
      expect(find.text('See all'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Order ORD000004'), 200);
      expect(find.text('Order ORD000004'), findsOneWidget);
      expect(find.text('Order ORD000005'), findsNothing);
      expect(find.text('Order ORD000040'), findsNothing);
    });

    testWidgets('shows no later stops when only one is left', (tester) async {
      await tester.pumpWidget(_screen(route: _route()));
      await tester.pumpAndSettle();

      expect(find.textContaining('more stop'), findsNothing);
    });

    testWidgets('puts a large "Open this stop" button on the next stop', (
      tester,
    ) async {
      await tester.pumpWidget(_screen(route: _route()));
      await tester.pumpAndSettle();

      expect(find.widgetWithText(LpgButton, 'Open this stop'), findsOneWidget);
    });

    testWidgets('summarises progress and the next stop', (tester) async {
      await tester.pumpWidget(_screen(route: _route()));
      await tester.pumpAndSettle();

      expect(find.text('1 of 2 delivered'), findsOneWidget);
      // DR-11: the route card names its date and van.
      expect(find.textContaining('TS09AB1234'), findsOneWidget);
      expect(find.textContaining('Next stop · Stop 2'), findsOneWidget);
      expect(find.text('Order ORD000027'), findsOneWidget);
      // The live-location card sits below the fold on a phone-sized screen.
      await tester.scrollUntilVisible(find.text('Share live location'), 200);
      expect(find.text('Share live location'), findsOneWidget);
    });

    testWidgets('nudges the driver when a route needs cash reconciled', (
      tester,
    ) async {
      await tester.pumpWidget(_screen(pendingCash: _cashView()));
      await tester.pumpAndSettle();

      expect(find.text('Cash reconciliation pending'), findsOneWidget);
      expect(find.textContaining('Declare ₹1,200.00'), findsOneWidget);
    });

    testWidgets('nudges the driver to count the van after a finished trip', (
      tester,
    ) async {
      await tester.pumpWidget(
        _screen(pendingCounts: [_route(status: 'completed')]),
      );
      await tester.pumpAndSettle();

      expect(find.text('Count your van'), findsOneWidget);
      expect(find.text('Count van'), findsOneWidget);
    });

    testWidgets('no van-count nudge when nothing needs counting', (
      tester,
    ) async {
      await tester.pumpWidget(_screen());
      await tester.pumpAndSettle();

      expect(find.text('Count your van'), findsNothing);
    });

    testWidgets('nudges the driver to check the van load', (tester) async {
      await tester.pumpWidget(
        _screen(
          route: _route(status: 'loaded'),
          pendingLoad: _route(status: 'loaded'),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Check your van load'), findsOneWidget);
    });

    testWidgets('reports when every stop is done', (tester) async {
      await tester.pumpWidget(
        _screen(
          route: _route(
            stops: const [
              RouteStopSummary(
                id: 's1',
                orderId: 'aaaa1111bbbb',
                sequenceNumber: 1,
                status: 'delivered',
              ),
            ],
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.textContaining('All stops done'), findsOneWidget);
    });
  });
}
