/// One thing the driver counts on the van at the end of a trip: a cylinder
/// type in a status. The server sends no expected quantity — the count is
/// blind, so the difference it finds is honest.
class ReturnCountSlot {
  const ReturnCountSlot({required this.cylinderTypeId, required this.status});

  factory ReturnCountSlot.fromJson(Map<String, dynamic> json) =>
      ReturnCountSlot(
        cylinderTypeId: json['cylinder_type_id'] as String,
        status: json['status'] as String,
      );

  final String cylinderTypeId;
  final String status;
}

/// The backend's `RouteReturnCountResponse`
/// (`GET /routes/{id}/return-count`): what to count, and whether a count is
/// already waiting for a manager.
class RouteReturnCount {
  const RouteReturnCount({
    required this.routeId,
    required this.state,
    required this.slots,
  });

  factory RouteReturnCount.fromJson(Map<String, dynamic> json) =>
      RouteReturnCount(
        routeId: json['route_id'] as String,
        state: json['state'] as String,
        slots: [
          for (final slot in json['slots'] as List<dynamic>? ?? const [])
            ReturnCountSlot.fromJson(slot as Map<String, dynamic>),
        ],
      );

  final String routeId;

  /// `none` (not counted yet), `pending` (counted, waiting for approval) or
  /// `approved`.
  final String state;
  final List<ReturnCountSlot> slots;

  bool get needsCounting => state == 'none';
  bool get isPending => state == 'pending';
  bool get isApproved => state == 'approved';
}

/// One counted line sent to `POST /routes/{id}/return-count`.
class ReturnCountLine {
  const ReturnCountLine({
    required this.cylinderTypeId,
    required this.status,
    required this.actualQuantity,
  });

  final String cylinderTypeId;
  final String status;
  final int actualQuantity;

  Map<String, dynamic> toJson() => {
    'cylinder_type_id': cylinderTypeId,
    'status': status,
    'actual_quantity': actualQuantity,
  };
}
