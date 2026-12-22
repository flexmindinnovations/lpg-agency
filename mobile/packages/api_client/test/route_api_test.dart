import 'package:api_client/api_client.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_http_client_adapter.dart';

Map<String, dynamic> _routeJson({
  String status = 'in_progress',
  List<Map<String, dynamic>>? loadedLines,
  String? loadConfirmedAt,
}) => {
  'id': 'route-1',
  'tenant_id': 'tenant-1',
  'branch_id': 'branch-1',
  'driver_id': 'driver-1',
  'vehicle_id': 'vehicle-1',
  'date': '2026-09-01T00:00:00Z',
  'status': status,
  'version': 1,
  'stops': [
    {
      'id': 'stop-1',
      'route_id': 'route-1',
      'order_id': 'order-1',
      'order_number': 'ORD000027',
      'sequence_number': 0,
      'status': 'pending',
    },
  ],
  'loaded_lines': loadedLines ?? <Map<String, dynamic>>[],
  'load_confirmed_at': loadConfirmedAt,
};

void main() {
  group('RouteApi', () {
    test('getMyActiveRoute parses the route and its stops', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        expect(options.path, '/api/v1/routes/active');
        return jsonResponse(_routeJson(), 200);
      });

      final result = await RouteApi(client.dio).getMyActiveRoute();

      final route = result.when(onSuccess: (r) => r, onFailure: (_) => null);
      expect(route!.isInProgress, isTrue);
      expect(route.stops.single.orderId, 'order-1');
      expect(route.stops.single.orderNumber, 'ORD000027');
    });

    test(
      'getMyActiveRoute parses the route number and road of a plan',
      () async {
        final client = ApiClient(baseUrl: 'https://api.test');
        client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
          return jsonResponse({
            ..._routeJson(status: 'planned'),
            'date': '2026-12-16T18:30:00Z',
            'plan': {
              'number': 'RT-20261217-01',
              'start': {'label': 'Kondhwa, Pune, Maharashtra'},
              'end': {'label': 'Hadapsar, Pune, Maharashtra'},
            },
          }, 200);
        });

        final result = await RouteApi(client.dio).getMyActiveRoute();

        final route = result.when(onSuccess: (r) => r, onFailure: (_) => null)!;
        expect(route.routeNumber, 'RT-20261217-01');
        expect(route.road, 'Kondhwa to Hadapsar');
        // India midnight of the 17th is the 16th in UTC.
        expect(route.day, DateTime.utc(2026, 12, 17));
      },
    );

    test('a trip planned the old way has no route number or road', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter(
        (options) => jsonResponse(_routeJson(), 200),
      );

      final result = await RouteApi(client.dio).getMyActiveRoute();

      final route = result.when(onSuccess: (r) => r, onFailure: (_) => null)!;
      expect(route.routeNumber, isNull);
      expect(route.road, isNull);
    });

    test('getMyActiveRoute parses the van-load manifest', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        return jsonResponse(
          _routeJson(
            status: 'loaded',
            loadedLines: [
              {'cylinder_type_id': 'ct-14kg', 'quantity': 5},
              {'cylinder_type_id': 'ct-19kg', 'quantity': 2},
            ],
          ),
          200,
        );
      });

      final result = await RouteApi(client.dio).getMyActiveRoute();
      final route = result.when(onSuccess: (r) => r, onFailure: (_) => null)!;

      expect(route.loadedLines, hasLength(2));
      expect(route.loadedLines.first.cylinderTypeId, 'ct-14kg');
      expect(route.loadedLines.first.quantity, 5);
      expect(route.isLoadPending, isTrue);
    });

    test('confirmLoad posts to confirm-load with an idempotency key', () async {
      RequestOptions? captured;
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        captured = options;
        return jsonResponse(
          _routeJson(status: 'loaded', loadConfirmedAt: '2026-09-03T10:00:00Z'),
          200,
        );
      });

      final result = await RouteApi(client.dio).confirmLoad('route-1');

      expect(captured!.path, '/api/v1/routes/route-1/confirm-load');
      expect(captured!.method, 'POST');
      expect(captured!.headers['Idempotency-Key'], isNotNull);
      final route = result.when(onSuccess: (r) => r, onFailure: (_) => null)!;
      expect(route.loadConfirmedAt, isNotNull);
      expect(route.isLoadPending, isFalse);
    });

    test('getMyActiveRoute maps a 404 to Success(null)', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        return jsonResponse({'detail': 'no route'}, 404);
      });

      final result = await RouteApi(client.dio).getMyActiveRoute();

      final route = result.when(
        onSuccess: (r) => r,
        onFailure: (_) => throw StateError('should be Success(null)'),
      );
      expect(route, isNull);
    });

    test('listRoutes parses the page items and forwards status', () async {
      RequestOptions? captured;
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        captured = options;
        return jsonResponse({
          'items': [
            _routeJson(status: 'completed'),
            _routeJson(status: 'reconciled'),
          ],
          'total': 2,
          'page': 1,
          'page_size': 20,
        }, 200);
      });

      final result = await RouteApi(client.dio).listRoutes(status: 'completed');

      expect(captured!.path, '/api/v1/routes');
      expect(captured!.queryParameters['status'], 'completed');
      final routes = result.when(onSuccess: (r) => r, onFailure: (_) => null);
      expect(routes, hasLength(2));
      expect(routes!.first.status, 'completed');
    });

    test('listRoutes omits status when not given', () async {
      RequestOptions? captured;
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        captured = options;
        return jsonResponse({
          'items': <dynamic>[],
          'total': 0,
          'page': 1,
          'page_size': 20,
        }, 200);
      });

      await RouteApi(client.dio).listRoutes();

      expect(captured!.queryParameters.containsKey('status'), isFalse);
    });

    test('reportLocation posts the ping body and succeeds on 204', () async {
      RequestOptions? captured;
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        captured = options;
        return emptyResponse(204);
      });

      final result = await RouteApi(client.dio).reportLocation(
        'route-1',
        const DriverLocationReport(
          latitude: 9.93,
          longitude: 76.26,
          heading: 42,
        ),
      );

      expect(
        result.when(onSuccess: (_) => true, onFailure: (_) => false),
        isTrue,
      );
      expect(captured!.path, '/api/v1/routes/route-1/location');
      expect(captured!.data, {
        'latitude': 9.93,
        'longitude': 76.26,
        'heading': 42,
      });
    });

    test('planRoute posts the driver, van and branch', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        expect(options.method, 'POST');
        expect(options.path, '/api/v1/routes');
        expect(options.data, {
          'branch_id': 'branch-1',
          'driver_id': 'driver-1',
          'vehicle_id': 'vehicle-1',
        });
        return jsonResponse(_routeJson(status: 'planned'), 201);
      });

      final result = await RouteApi(client.dio).planRoute(
        branchId: 'branch-1',
        driverId: 'driver-1',
        vehicleId: 'vehicle-1',
      );

      final route = result.when(onSuccess: (r) => r, onFailure: (_) => null);
      expect(route!.status, 'planned');
    });

    test('loadAndDispatch sends the godown and the orders', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        expect(options.path, '/api/v1/routes/route-1/load-and-dispatch');
        expect(options.data, {
          'warehouse_id': 'wh-1',
          'order_ids': ['order-1'],
          'extra_lines': <Map<String, dynamic>>[],
        });
        return jsonResponse(_routeJson(status: 'loaded'), 200);
      });

      final result = await RouteApi(
        client.dio,
      ).loadAndDispatch('route-1', warehouseId: 'wh-1', orderIds: ['order-1']);

      final route = result.when(onSuccess: (r) => r, onFailure: (_) => null);
      expect(route!.status, 'loaded');
    });

    test('listRoutes filters by branch', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        expect(options.queryParameters['branch_id'], 'branch-1');
        expect(options.queryParameters['status'], 'planned');
        return jsonResponse({
          'items': [_routeJson(status: 'planned')],
        }, 200);
      });

      final result = await RouteApi(
        client.dio,
      ).listRoutes(status: 'planned', branchId: 'branch-1');

      final routes = result.when(onSuccess: (r) => r, onFailure: (_) => null);
      expect(routes, hasLength(1));
    });

    test('getReturnCount reads the lines to count and the state', () async {
      final client = ApiClient(baseUrl: 'https://api.test');
      client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
        expect(options.path, '/api/v1/routes/route-1/return-count');
        return jsonResponse({
          'route_id': 'route-1',
          'state': 'none',
          'slots': [
            {'cylinder_type_id': 'ct-1', 'status': 'filled'},
            {'cylinder_type_id': 'ct-1', 'status': 'empty'},
          ],
        }, 200);
      });

      final result = await RouteApi(client.dio).getReturnCount('route-1');

      final count = result.when(onSuccess: (c) => c, onFailure: (_) => null);
      expect(count!.needsCounting, isTrue);
      expect(count.slots.map((s) => s.status), ['filled', 'empty']);
    });

    test(
      'submitReturnCount posts every line with an idempotency key',
      () async {
        final client = ApiClient(baseUrl: 'https://api.test');
        client.dio.httpClientAdapter = FakeHttpClientAdapter((options) {
          expect(options.method, 'POST');
          expect(options.path, '/api/v1/routes/route-1/return-count');
          expect(options.headers['Idempotency-Key'], isNotNull);
          expect(options.data, {
            'lines': [
              {
                'cylinder_type_id': 'ct-1',
                'status': 'filled',
                'actual_quantity': 3,
              },
            ],
          });
          return jsonResponse({
            'route_id': 'route-1',
            'state': 'pending',
            'slots': <Object>[],
          }, 201);
        });

        final result = await RouteApi(client.dio).submitReturnCount('route-1', [
          const ReturnCountLine(
            cylinderTypeId: 'ct-1',
            status: 'filled',
            actualQuantity: 3,
          ),
        ]);

        final count = result.when(onSuccess: (c) => c, onFailure: (_) => null);
        expect(count!.isPending, isTrue);
      },
    );
  });
}
