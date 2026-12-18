/// One stop on a delivery route — mirrors the backend's `RouteStopResponse`.
class RouteStopSummary {
  const RouteStopSummary({
    required this.id,
    required this.orderId,
    this.orderNumber,
    required this.sequenceNumber,
    required this.status,
  });

  factory RouteStopSummary.fromJson(Map<String, dynamic> json) =>
      RouteStopSummary(
        id: json['id'] as String,
        orderId: json['order_id'] as String,
        orderNumber: json['order_number'] as String?,
        sequenceNumber: json['sequence_number'] as int,
        status: json['status'] as String,
      );

  final String id;
  final String orderId;

  /// The order's number (e.g. "ORD000027"), as the dashboard shows it.
  /// Null only from an older server.
  final String? orderNumber;
  final int sequenceNumber;
  final String status;
}

/// One line of the van's load manifest — mirrors the backend's
/// `RouteLoadLineResponse`. Cylinder-type names are resolved client-side.
class RouteLoadLine {
  const RouteLoadLine({required this.cylinderTypeId, required this.quantity});

  factory RouteLoadLine.fromJson(Map<String, dynamic> json) => RouteLoadLine(
    cylinderTypeId: json['cylinder_type_id'] as String,
    quantity: (json['quantity'] as num).toInt(),
  );

  final String cylinderTypeId;
  final int quantity;
}

/// The India business day of [moment] as a date with no time.
DateTime indiaDay(DateTime moment) {
  final india = moment.toUtc().add(const Duration(hours: 5, minutes: 30));
  return DateTime.utc(india.year, india.month, india.day);
}

/// A delivery route — mirrors the backend's `RouteResponse`. Kept separate
/// from the dashboard's richer route model: the Driver App only needs the
/// status, the ordered stops and the van-load manifest.
class RouteSummary {
  const RouteSummary({
    required this.id,
    required this.status,
    required this.driverId,
    required this.vehicleId,
    required this.stops,
    this.date,
    this.loadedLines = const [],
    this.loadConfirmedAt,
    this.routeNumber,
    this.startLabel,
    this.endLabel,
  });

  factory RouteSummary.fromJson(Map<String, dynamic> json) => RouteSummary(
    id: json['id'] as String,
    status: json['status'] as String,
    driverId: json['driver_id'] as String,
    vehicleId: json['vehicle_id'] as String,
    date: json['date'] == null
        ? null
        : DateTime.tryParse(json['date'] as String),
    stops:
        (json['stops'] as List<dynamic>?)
            ?.map((e) => RouteStopSummary.fromJson(e as Map<String, dynamic>))
            .toList() ??
        const [],
    loadedLines:
        (json['loaded_lines'] as List<dynamic>?)
            ?.map((e) => RouteLoadLine.fromJson(e as Map<String, dynamic>))
            .toList() ??
        const [],
    loadConfirmedAt: json['load_confirmed_at'] == null
        ? null
        : DateTime.tryParse(json['load_confirmed_at'] as String),
    routeNumber: _plan(json)?['number'] as String?,
    startLabel: _placeLabel(_plan(json)?['start']),
    endLabel: _placeLabel(_plan(json)?['end']),
  );

  static Map<String, dynamic>? _plan(Map<String, dynamic> json) =>
      json['plan'] as Map<String, dynamic>?;

  static String? _placeLabel(Object? point) {
    final label = (point as Map<String, dynamic>?)?['label'] as String?;
    return label == null || label.trim().isEmpty ? null : label.trim();
  }

  final String id;
  final String status;
  final String driverId;
  final String vehicleId;
  final DateTime? date;
  final List<RouteStopSummary> stops;

  /// The route's number (e.g. "RT-20261217-01") and the two ends of its road,
  /// for a trip made by route-based dispatch; `null` for a trip planned the
  /// old way.
  final String? routeNumber;
  final String? startLabel;
  final String? endLabel;

  /// "Start to end", or `null` when the trip has no road.
  String? get road => startLabel == null || endLabel == null
      ? null
      : '${_firstPart(startLabel!)} to ${_firstPart(endLabel!)}';

  static String _firstPart(String label) => label.split(',').first.trim();

  /// The India business day of the trip, as a date with no time. A trip for
  /// 17 Dec starts at India midnight, which is 18:30 UTC on the 16th, so the
  /// UTC date is the wrong day. `null` when the server sent no date.
  DateTime? get day => date == null ? null : indiaDay(date!);

  /// What the office loaded onto the van (empty until the route is loaded).
  final List<RouteLoadLine> loadedLines;

  /// When the driver confirmed the van matches [loadedLines], or `null`.
  final DateTime? loadConfirmedAt;

  /// `true` once the vehicle has departed — the only state in which the
  /// backend accepts location pings.
  bool get isInProgress => status == 'in_progress';

  /// `true` when the office has loaded the van but the driver hasn't yet
  /// confirmed it — drives the Today "check your van load" nudge.
  bool get isLoadPending => status == 'loaded' && loadConfirmedAt == null;
}

/// `POST /routes/{id}/location` body — one GPS reading from the Driver App.
class DriverLocationReport {
  const DriverLocationReport({
    required this.latitude,
    required this.longitude,
    this.heading,
    this.speedKph,
    this.accuracyM,
  });

  final double latitude;
  final double longitude;
  final double? heading;
  final double? speedKph;
  final double? accuracyM;

  Map<String, dynamic> toJson() => {
    'latitude': latitude,
    'longitude': longitude,
    if (heading != null) 'heading': heading,
    if (speedKph != null) 'speed_kph': speedKph,
    if (accuracyM != null) 'accuracy_m': accuracyM,
  };
}

/// Result of re-ordering a trip's stops — mirrors `OptimizeRouteResponse`.
/// The distances are straight-line estimates, not road distances.
class RouteOptimization {
  const RouteOptimization({
    required this.route,
    required this.kmBefore,
    required this.kmAfter,
    required this.kmSaved,
  });

  factory RouteOptimization.fromJson(Map<String, dynamic> json) =>
      RouteOptimization(
        route: RouteSummary.fromJson(json['route'] as Map<String, dynamic>),
        kmBefore: (json['km_before'] as num).toDouble(),
        kmAfter: (json['km_after'] as num).toDouble(),
        kmSaved: (json['km_saved'] as num).toDouble(),
      );

  final RouteSummary route;
  final double kmBefore;
  final double kmAfter;
  final double kmSaved;
}
