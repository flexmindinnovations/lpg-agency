import 'package:api_client/api_client.dart';

import 'package:design_system/design_system.dart';

/// Trip statuses a dispatcher still has to act on or watch.
const activeTripStatuses = ['planned', 'loaded', 'in_progress'];

/// Trips that are over, kept for the Past view.
const pastTripStatuses = ['completed', 'reconciled', 'cancelled'];

/// A trip's status in the office's words.
String tripStatusLabel(String status) => switch (status) {
  'planned' => 'Not loaded',
  'loaded' => 'Loaded',
  'in_progress' => 'On the road',
  'completed' => 'Completed',
  'reconciled' => 'Settled',
  'cancelled' => 'Cancelled',
  _ => LpgFormat.statusLabel(status),
};

LpgStatusSeverity tripStatusSeverity(String status) => switch (status) {
  'planned' => LpgStatusSeverity.neutral,
  'loaded' => LpgStatusSeverity.warning,
  'in_progress' => LpgStatusSeverity.info,
  'completed' || 'reconciled' => LpgStatusSeverity.success,
  _ => LpgStatusSeverity.danger,
};

/// Trips on the road first, then loaded, then not yet loaded.
int compareTrips(String a, String b) =>
    activeTripStatuses.indexOf(b).compareTo(activeTripStatuses.indexOf(a));

/// The trips a driver or van is busy on for [day]. A crew may have trips saved
/// for several days ahead but only one open trip per day, so a trip on another
/// day does not make its crew busy. A trip with no date counts on every day.
List<RouteSummary> tripsOnDay(List<RouteSummary> trips, DateTime day) => [
  for (final t in trips)
    if (t.day == null || t.day == day) t,
];
