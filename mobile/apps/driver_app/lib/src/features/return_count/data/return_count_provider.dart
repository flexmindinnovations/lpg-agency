import 'package:api_client/api_client.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../api_provider.dart';
import '../../../offline/cached_resource.dart';
import '../../../offline/pending_sync.dart';
import '../../delivery/data/active_route_provider.dart';

/// What the driver counts on the van for one finished route, and whether a
/// count is already waiting for the office. Cached, so the screen opens at
/// the depot even with no signal. `autoDispose`.
final routeReturnCountProvider = FutureProvider.autoDispose
    .family<RouteReturnCount, String>((ref, routeId) async {
      final map = await ref
          .watch(cachedResourceProvider)
          .getMap(
            '/api/v1/routes/$routeId/return-count',
            type: 'route_return_count',
            id: routeId,
          );
      if (map == null) {
        throw Exception('This route is not available offline.');
      }
      return RouteReturnCount.fromJson(map);
    });

/// How many finished routes are checked for an uncounted van. The newest few
/// are enough: an older trip that was never counted is the office's to chase,
/// and each check is a request.
const _routesChecked = 3;

/// A finished route whose van the driver has not counted yet — drives the
/// "Count your van" nudge on Today. A route with a count already queued on
/// this phone is not nudged. A route whose check fails is skipped; a nudge
/// that cannot load is simply no nudge.
final pendingReturnCountsProvider =
    FutureProvider.autoDispose<List<RouteSummary>>((ref) async {
      final history = await ref.watch(routeHistoryProvider.future);
      final queued =
          ref.watch(pendingSyncAggregatesProvider).value ?? const <String>{};
      final api = ref.watch(routeApiProvider);
      final candidates = [
        for (final route in history)
          if (route.status == 'completed' && !queued.contains(route.id)) route,
      ].take(_routesChecked);
      final results = await Future.wait(
        candidates.map((route) async {
          final result = await api.getReturnCount(route.id);
          return result.when(
            onSuccess: (count) => count.needsCounting ? route : null,
            onFailure: (_) => null,
          );
        }),
      );
      return [for (final route in results) ?route];
    });

/// A status in the words a driver uses on the van.
String returnCountStatusLabel(String status) => switch (status) {
  'filled' => 'Full',
  'empty' => 'Empty',
  'damaged' => 'Damaged',
  'leakage' => 'Leaking',
  'quarantine' => 'Set aside',
  'repair' => 'Needs repair',
  'scrap' => 'Scrap',
  _ => status,
};
