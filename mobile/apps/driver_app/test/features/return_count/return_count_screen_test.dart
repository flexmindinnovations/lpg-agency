import 'dart:convert';

import 'package:api_client/api_client.dart';
import 'package:design_system/design_system.dart';
import 'package:dio/dio.dart';
import 'package:driver_app/src/features/return_count/data/return_count_provider.dart';
import 'package:driver_app/src/features/return_count/presentation/return_count_screen.dart';
import 'package:driver_app/src/features/van_load/data/van_load_provider.dart';
import 'package:driver_app/src/i18n/driver_strings.dart';
import 'package:driver_app/src/offline/pending_sync.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/offline_harness.dart';

class _OkAdapter implements HttpClientAdapter {
  @override
  Future<ResponseBody> fetch(RequestOptions options, _, _) async =>
      ResponseBody.fromString(
        '{}',
        200,
        headers: {
          Headers.contentTypeHeader: [Headers.jsonContentType],
        },
      );

  @override
  void close({bool force = false}) {}
}

RouteReturnCount _count({
  String state = 'none',
  List<ReturnCountSlot> slots = const [
    ReturnCountSlot(cylinderTypeId: 'ct-14kg', status: 'filled'),
    ReturnCountSlot(cylinderTypeId: 'ct-14kg', status: 'empty'),
  ],
}) => RouteReturnCount(routeId: 'r1', state: state, slots: slots);

Widget _host(
  OfflineHarness harness,
  RouteReturnCount count, {
  Set<String> queued = const {},
}) => ProviderScope(
  overrides: [
    ...harness.overrides,
    routeReturnCountProvider.overrideWith((ref, id) async => count),
    cylinderTypeNamesProvider.overrideWith(
      (ref) async => {'ct-14kg': '14.2 kg'},
    ),
    pendingSyncAggregatesProvider.overrideWith((ref) => Stream.value(queued)),
  ],
  child: MaterialApp(
    theme: LpgTheme.light,
    localizationsDelegates: driverLocalizationsDelegates,
    home: const ReturnCountScreen(routeId: 'r1'),
  ),
);

void main() {
  late OfflineHarness harness;

  setUp(() {
    harness = OfflineHarness(
      ApiClient(baseUrl: 'https://api.test')
        ..dio.httpClientAdapter = _OkAdapter(),
    );
  });
  tearDown(() => harness.dispose());

  testWidgets('shows a blank field per line, in the driver\'s words', (
    tester,
  ) async {
    await tester.pumpWidget(_host(harness, _count()));
    await tester.pumpAndSettle();

    expect(find.text('14.2 kg · Full'), findsOneWidget);
    expect(find.text('14.2 kg · Empty'), findsOneWidget);
    expect(find.widgetWithText(LpgButton, 'Send count'), findsOneWidget);
    // A blind count: no expected figure is shown anywhere.
    expect(find.textContaining('expected'), findsNothing);
  });

  testWidgets('asks for every line before anything is sent', (tester) async {
    await tester.pumpWidget(_host(harness, _count()));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField).first, '2');
    await tester.tap(find.widgetWithText(LpgButton, 'Send count'));
    await tester.pumpAndSettle();

    expect(
      find.textContaining('Enter a number for every line'),
      findsOneWidget,
    );
    expect((await harness.ops()), isEmpty);
  });

  testWidgets('sending queues a route_return_count op with every line', (
    tester,
  ) async {
    await tester.pumpWidget(_host(harness, _count()));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField).at(0), '2');
    await tester.enterText(find.byType(TextField).at(1), '5');
    await tester.tap(find.widgetWithText(LpgButton, 'Send count'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Confirm'));
    await tester.pumpAndSettle();

    final ops = await harness.ops();
    expect(ops.single.type, 'route_return_count');
    final payload = jsonDecode(ops.single.payload) as Map<String, dynamic>;
    expect(payload['path'], '/api/v1/routes/r1/return-count');
    expect(payload['aggregateId'], 'r1');
    expect(payload['body'], {
      'lines': [
        {
          'cylinder_type_id': 'ct-14kg',
          'status': 'filled',
          'actual_quantity': 2,
        },
        {
          'cylinder_type_id': 'ct-14kg',
          'status': 'empty',
          'actual_quantity': 5,
        },
      ],
    });
  });

  testWidgets('a count waiting for the office shows no form', (tester) async {
    await tester.pumpWidget(_host(harness, _count(state: 'pending')));
    await tester.pumpAndSettle();

    expect(find.text('Waiting for the office'), findsOneWidget);
    expect(find.widgetWithText(LpgButton, 'Send count'), findsNothing);
  });

  testWidgets('a count queued on this phone says it will sync', (tester) async {
    await tester.pumpWidget(_host(harness, _count(), queued: {'r1'}));
    await tester.pumpAndSettle();

    expect(find.text('Queued'), findsOneWidget);
    expect(find.widgetWithText(LpgButton, 'Send count'), findsNothing);
  });

  testWidgets('an approved count says nothing more is needed', (tester) async {
    await tester.pumpWidget(_host(harness, _count(state: 'approved')));
    await tester.pumpAndSettle();

    expect(find.text('Count approved'), findsOneWidget);
  });

  test('status words match what a driver says on the van', () {
    expect(returnCountStatusLabel('filled'), 'Full');
    expect(returnCountStatusLabel('leakage'), 'Leaking');
    expect(returnCountStatusLabel('quarantine'), 'Set aside');
  });
}
