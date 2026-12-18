import 'package:admin_app/src/features/dispatch/domain/trip_status.dart';
import 'package:api_client/api_client.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('trip statuses read in the office\'s words', () {
    expect(tripStatusLabel('planned'), 'Not loaded');
    expect(tripStatusLabel('in_progress'), 'On the road');
  });

  test('trips on the road sort before loaded and not-loaded ones', () {
    final statuses = ['planned', 'in_progress', 'loaded']..sort(compareTrips);
    expect(statuses, ['in_progress', 'loaded', 'planned']);
  });

  group('tripsOnDay', () {
    RouteSummary trip(String id, DateTime? date) => RouteSummary(
      id: id,
      status: 'planned',
      driverId: 'driver-1',
      vehicleId: 'vehicle-1',
      date: date,
      stops: const [],
    );

    test('keeps only the trips of that India day', () {
      // 17 Dec at India midnight is 18:30 UTC on the 16th.
      final onThe17th = trip('a', DateTime.utc(2026, 12, 16, 18, 30));
      final onThe18th = trip('b', DateTime.utc(2026, 12, 17, 18, 30));

      final busy = tripsOnDay([
        onThe17th,
        onThe18th,
      ], DateTime.utc(2026, 12, 18));

      expect(busy.map((t) => t.id), ['b']);
    });

    test('counts a trip with no date on every day', () {
      final busy = tripsOnDay([trip('a', null)], DateTime.utc(2026, 12, 18));

      expect(busy, hasLength(1));
    });
  });
}
