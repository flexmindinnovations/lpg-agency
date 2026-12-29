import 'customer_models.dart';
import 'decimal_json.dart';

class OrderLineResponse {
  const OrderLineResponse({
    required this.id,
    required this.cylinderTypeId,
    required this.quantityOrdered,
    required this.quantityDelivered,
    required this.quantityPending,
    required this.quantityCollectedEmpty,
    required this.isBackordered,
    this.unitPrice,
    this.gstRatePercent,
  });

  factory OrderLineResponse.fromJson(Map<String, dynamic> json) =>
      OrderLineResponse(
        id: json['id'] as String,
        cylinderTypeId: json['cylinder_type_id'] as String,
        quantityOrdered: json['quantity_ordered'] as int,
        quantityDelivered: json['quantity_delivered'] as int,
        quantityPending: json['quantity_pending'] as int,
        quantityCollectedEmpty: json['quantity_collected_empty'] as int,
        isBackordered: json['is_backordered'] as bool,
        unitPrice: asDoubleOrNull(json['unit_price']),
        gstRatePercent: asDoubleOrNull(json['gst_rate_percent']),
      );

  final String id;
  final String cylinderTypeId;
  final int quantityOrdered;
  final int quantityDelivered;
  final int quantityPending;
  final int quantityCollectedEmpty;
  final bool isBackordered;

  /// The price before GST.
  final double? unitPrice;

  /// The GST rate quoted with the price; `null` on an order priced before it
  /// was recorded.
  final double? gstRatePercent;
}

/// What one line of a not-yet-confirmed order would cost per cylinder at
/// today's prices.
class OrderLineEstimate {
  const OrderLineEstimate({required this.lineId, required this.unitPrice});

  factory OrderLineEstimate.fromJson(Map<String, dynamic> json) =>
      OrderLineEstimate(
        lineId: json['line_id'] as String,
        unitPrice: asDouble(json['unit_price']),
      );

  final String lineId;
  final double unitPrice;
}

/// What a booked or draft order would cost at today's prices. Nothing is saved:
/// the price is fixed when the agency confirms the order. The server sends it
/// only on the order detail read, and only when every line has a price.
class OrderPriceEstimate {
  const OrderPriceEstimate({
    required this.lines,
    required this.totalAmount,
    this.taxAmount,
    this.payableAmount,
    this.pricesIncludeGst,
  });

  factory OrderPriceEstimate.fromJson(Map<String, dynamic> json) =>
      OrderPriceEstimate(
        lines: (json['lines'] as List<dynamic>)
            .map((e) => OrderLineEstimate.fromJson(e as Map<String, dynamic>))
            .toList(),
        totalAmount: asDouble(json['total_amount']),
        taxAmount: asDoubleOrNull(json['tax_amount']),
        payableAmount: asDoubleOrNull(json['payable_amount']),
        pricesIncludeGst: json['prices_include_gst'] as bool?,
      );

  final List<OrderLineEstimate> lines;

  /// Price times quantity: before GST, or including it when
  /// [pricesIncludeGst] is true.
  final double totalAmount;

  /// `null` (with [payableAmount]) while a cylinder type has no GST rate.
  final double? taxAmount;
  final double? payableAmount;
  final bool? pricesIncludeGst;

  /// The estimated price of the line with this id, per cylinder.
  double? unitPriceOf(String lineId) {
    for (final line in lines) {
      if (line.lineId == lineId) return line.unitPrice;
    }
    return null;
  }
}

class OrderResponse {
  const OrderResponse({
    required this.id,
    this.orderNumber,
    required this.tenantId,
    required this.branchId,
    required this.customerId,
    required this.addressId,
    required this.deliveryAddress,
    required this.status,
    required this.bookingSource,
    this.paymentMethodPreference,
    required this.requestedDate,
    required this.metadata,
    this.routeStopId,
    this.totalAmount,
    this.taxAmount,
    this.payableAmount,
    this.customerName,
    this.priceEstimate,
    required this.lines,
  });

  factory OrderResponse.fromJson(Map<String, dynamic> json) => OrderResponse(
    id: json['id'] as String,
    orderNumber: json['order_number'] as String?,
    tenantId: json['tenant_id'] as String,
    branchId: json['branch_id'] as String,
    customerId: json['customer_id'] as String,
    addressId: json['address_id'] as String,
    deliveryAddress: DeliveryAddressPayload.fromJson(
      json['delivery_address'] as Map<String, dynamic>,
    ),
    status: json['status'] as String,
    bookingSource: json['booking_source'] as String,
    paymentMethodPreference: json['payment_method_preference'] as String?,
    requestedDate: DateTime.parse(json['requested_date'] as String),
    metadata: json['metadata'] as Map<String, dynamic>,
    routeStopId: json['route_stop_id'] as String?,
    totalAmount: asDoubleOrNull(json['total_amount']),
    taxAmount: asDoubleOrNull(json['tax_amount']),
    payableAmount: asDoubleOrNull(json['payable_amount']),
    customerName:
        (json['customer'] as Map<String, dynamic>?)?['full_name'] as String?,
    priceEstimate: json['price_estimate'] == null
        ? null
        : OrderPriceEstimate.fromJson(
            json['price_estimate'] as Map<String, dynamic>,
          ),
    lines: (json['lines'] as List<dynamic>)
        .map((e) => OrderLineResponse.fromJson(e as Map<String, dynamic>))
        .toList(),
  );

  final String id;
  // Sequential, zero-padded (e.g. "ORD000044") — sorts correctly as a plain
  // string and, unlike `requestedDate` (an operational delivery-scheduling
  // field customers can set arbitrarily far in the future or leave in the
  // past), actually reflects when the order was *placed*. Nullable only
  // because the backend schema allows it; every order booked through this
  // app has one.
  final String? orderNumber;
  final String tenantId;
  final String branchId;
  final String customerId;
  final String addressId;
  final DeliveryAddressPayload deliveryAddress;
  final String status;
  final String bookingSource;
  final String? paymentMethodPreference;
  final DateTime requestedDate;
  final Map<String, dynamic> metadata;
  final String? routeStopId;

  /// The price of what was ordered, before GST.
  final double? totalAmount;

  /// GST on it; `null` on an order priced before GST was recorded on orders.
  final double? taxAmount;

  /// What the customer pays: the price plus GST. The server sends it for every
  /// priced order, equal to [totalAmount] where no GST was recorded.
  final double? payableAmount;

  /// The amount to collect or to put on the QR: [payableAmount], or the total
  /// for an answer from an older server that does not send it.
  double? get amountToPay => payableAmount ?? totalAmount;

  /// The customer's name (`null` when the server did not embed it).
  final String? customerName;

  /// The price at today's prices, for a booked or draft order only; `null`
  /// once the order is priced, on the list read, or when a size has no price.
  final OrderPriceEstimate? priceEstimate;
  final List<OrderLineResponse> lines;
}

/// One driver GPS reading, from the order-tracking read model or a live
/// `driver.location` real-time message.
class DriverLocationSnapshot {
  const DriverLocationSnapshot({
    required this.latitude,
    required this.longitude,
    this.heading,
    this.speedKph,
    this.accuracyM,
    required this.recordedAt,
  });

  factory DriverLocationSnapshot.fromJson(Map<String, dynamic> json) =>
      DriverLocationSnapshot(
        latitude: (json['latitude'] as num).toDouble(),
        longitude: (json['longitude'] as num).toDouble(),
        heading: (json['heading'] as num?)?.toDouble(),
        speedKph: (json['speed_kph'] as num?)?.toDouble(),
        accuracyM: (json['accuracy_m'] as num?)?.toDouble(),
        recordedAt: DateTime.parse(json['recorded_at'] as String),
      );

  final double latitude;
  final double longitude;
  final double? heading;
  final double? speedKph;
  final double? accuracyM;
  final DateTime recordedAt;
}

/// The assigned driver + vehicle — mirrors the backend's `TrackingDriverInfo`.
class TrackingDriver {
  const TrackingDriver({
    required this.name,
    this.phoneNumber,
    this.vehicleNumber,
    this.vehicleModel,
  });

  factory TrackingDriver.fromJson(Map<String, dynamic> json) => TrackingDriver(
    name: json['name'] as String,
    phoneNumber: json['phone_number'] as String?,
    vehicleNumber: json['vehicle_number'] as String?,
    vehicleModel: json['vehicle_model'] as String?,
  );

  final String name;
  final String? phoneNumber;
  final String? vehicleNumber;
  final String? vehicleModel;
}

/// The planned route an order is on (route-based dispatch). Known before the
/// van leaves, when the driver and van are not yet named.
class TrackingRoute {
  const TrackingRoute({
    required this.number,
    required this.startLabel,
    required this.endLabel,
    required this.routeDate,
  });

  factory TrackingRoute.fromJson(Map<String, dynamic> json) => TrackingRoute(
    number: json['number'] as String,
    startLabel: json['start_label'] as String,
    endLabel: json['end_label'] as String,
    routeDate: DateTime.parse(json['route_date'] as String),
  );

  final String number;
  final String startLabel;
  final String endLabel;
  final DateTime routeDate;
}

/// Mirrors the backend's `OrderTrackingResponse` — what the tracking map
/// needs beyond the order itself: the resolved route status, the driver's
/// last-known position (`driverLocation` is null until the driver starts
/// sharing), and the assigned driver + vehicle.
class OrderTrackingResponse {
  const OrderTrackingResponse({
    required this.orderId,
    required this.status,
    this.destinationLatitude,
    this.destinationLongitude,
    required this.destinationLabel,
    this.routeStatus,
    this.driverLocation,
    this.driver,
    this.route,
  });

  factory OrderTrackingResponse.fromJson(Map<String, dynamic> json) =>
      OrderTrackingResponse(
        orderId: json['order_id'] as String,
        status: json['status'] as String,
        destinationLatitude: (json['destination_latitude'] as num?)?.toDouble(),
        destinationLongitude: (json['destination_longitude'] as num?)
            ?.toDouble(),
        destinationLabel: json['destination_label'] as String,
        routeStatus: json['route_status'] as String?,
        driverLocation: json['driver_location'] == null
            ? null
            : DriverLocationSnapshot.fromJson(
                json['driver_location'] as Map<String, dynamic>,
              ),
        driver: json['driver'] == null
            ? null
            : TrackingDriver.fromJson(json['driver'] as Map<String, dynamic>),
        route: json['route'] == null
            ? null
            : TrackingRoute.fromJson(json['route'] as Map<String, dynamic>),
      );

  final String orderId;
  final String status;
  final double? destinationLatitude;
  final double? destinationLongitude;
  final String destinationLabel;
  final String? routeStatus;
  final DriverLocationSnapshot? driverLocation;
  final TrackingDriver? driver;

  /// The planned route, when the order is on one. The driver and van are
  /// named in [driver] only once the van has left.
  final TrackingRoute? route;
}

/// One line of a `POST /orders/{id}/deliver` submission — mirrors the
/// backend's `DeliveredLineRequest`.
class DeliveredLineRequest {
  const DeliveredLineRequest({
    required this.cylinderTypeId,
    required this.quantityDelivered,
    this.quantityCollectedEmpty = 0,
  });

  final String cylinderTypeId;
  final int quantityDelivered;
  final int quantityCollectedEmpty;

  Map<String, dynamic> toJson() => {
    'cylinder_type_id': cylinderTypeId,
    'quantity_delivered': quantityDelivered,
    'quantity_collected_empty': quantityCollectedEmpty,
  };
}

/// Empties of one size the driver may take back at a delivery: what the
/// customer was holding before it. From `GET /orders/{id}/empties`, which
/// lists every size held and every size on the order.
class HeldEmpties {
  const HeldEmpties({
    required this.cylinderTypeId,
    required this.cylinderTypeName,
    required this.quantityHeld,
  });

  factory HeldEmpties.fromJson(Map<String, dynamic> json) => HeldEmpties(
    cylinderTypeId: json['cylinder_type_id'] as String,
    cylinderTypeName: json['cylinder_type_name'] as String,
    quantityHeld: json['quantity_held'] as int,
  );

  final String cylinderTypeId;
  final String cylinderTypeName;
  final int quantityHeld;
}

/// Empties collected of a size that is not on the order — mirrors the
/// backend's `CollectedEmptyRequest`.
class CollectedEmptyRequest {
  const CollectedEmptyRequest({
    required this.cylinderTypeId,
    required this.quantity,
  });

  final String cylinderTypeId;
  final int quantity;

  Map<String, dynamic> toJson() => {
    'cylinder_type_id': cylinderTypeId,
    'quantity': quantity,
  };
}

/// Proof-of-delivery payload — mirrors the backend's
/// `ProofOfDeliverySubmission`. GPS, payment method and amount are
/// required; the signature and photo refs are optional and omitted when
/// null.
/// `dacCode` is the OMC's own separate Delivery Authentication Code
/// (Phase 20 subsystem 4) — optional (coverage is ~90%, not 100%),
/// distinct from `otpCode` on [DeliverOrderRequest], and never gates
/// delivery.
class ProofOfDeliverySubmission {
  const ProofOfDeliverySubmission({
    this.signatureBlobRef,
    this.photoBlobRef,
    required this.gpsLat,
    required this.gpsLng,
    required this.paymentMethod,
    required this.amountCollected,
    this.dacCode,
    this.balanceOnAccount = false,
  });

  final String? signatureBlobRef;
  final String? photoBlobRef;
  final double gpsLat;
  final double gpsLng;
  final String paymentMethod;
  final double amountCollected;
  final String? dacCode;

  /// The balance not collected now stays on the customer's account.
  final bool balanceOnAccount;

  Map<String, dynamic> toJson() => {
    'signature_blob_ref': ?signatureBlobRef,
    'photo_blob_ref': ?photoBlobRef,
    'gps_lat': gpsLat,
    'gps_lng': gpsLng,
    'payment_method': paymentMethod,
    'amount_collected': amountCollected,
    if (dacCode != null) 'dac_code': dacCode,
    if (balanceOnAccount) 'balance_on_account': true,
  };
}

/// `POST /orders/{id}/deliver` body — mirrors `DeliverOrderRequest`.
class DeliverOrderRequest {
  const DeliverOrderRequest({
    required this.lines,
    required this.otpCode,
    required this.proofOfDelivery,
    this.otherEmpties = const [],
  });

  final List<DeliveredLineRequest> lines;
  final String otpCode;
  final ProofOfDeliverySubmission proofOfDelivery;

  /// Empties of sizes that are not on the order; the others go on [lines].
  final List<CollectedEmptyRequest> otherEmpties;

  Map<String, dynamic> toJson() => {
    'lines': lines.map((l) => l.toJson()).toList(),
    if (otherEmpties.isNotEmpty)
      'other_empties': [for (final e in otherEmpties) e.toJson()],
    'otp_code': otpCode,
    'proof_of_delivery': proofOfDelivery.toJson(),
  };
}

/// `POST /orders/{id}/pod-attachments` response.
class PodAttachmentResponse {
  const PodAttachmentResponse({required this.blobRef});

  factory PodAttachmentResponse.fromJson(Map<String, dynamic> json) =>
      PodAttachmentResponse(blobRef: json['blob_ref'] as String);

  final String blobRef;
}

/// `POST /orders/{id}/deliver` response — mirrors `DeliverOrderResponse`.
class DeliverOrderResponse {
  const DeliverOrderResponse({required this.order});

  factory DeliverOrderResponse.fromJson(Map<String, dynamic> json) =>
      DeliverOrderResponse(
        order: OrderResponse.fromJson(json['order'] as Map<String, dynamic>),
      );

  final OrderResponse order;
}

/// What is left to collect at the door for a delivery (ADR-069), from
/// `GET /orders/{id}/settlement`.
class DeliverySettlement {
  const DeliverySettlement({
    required this.paidOnline,
    this.payable,
    this.balanceDue,
  });

  factory DeliverySettlement.fromJson(Map<String, dynamic> json) =>
      DeliverySettlement(
        payable: asDoubleOrNull(json['payable_amount']),
        paidOnline: asDoubleOrNull(json['paid_online_amount']) ?? 0,
        balanceDue: asDoubleOrNull(json['balance_due']),
      );

  /// Price plus GST for the quantities delivered; `null` for an unpriced order.
  final double? payable;

  /// Already captured online (Razorpay): never collect it again.
  final double paidOnline;

  /// What the driver still has to collect; `null` when [payable] is.
  final double? balanceDue;
}

class OrderPageResponse {
  const OrderPageResponse({required this.items, required this.total});

  factory OrderPageResponse.fromJson(Map<String, dynamic> json) =>
      OrderPageResponse(
        items: (json['items'] as List<dynamic>)
            .map((e) => OrderResponse.fromJson(e as Map<String, dynamic>))
            .toList(),
        total: json['total'] as int,
      );

  final List<OrderResponse> items;
  final int total;
}

/// One cylinder type + quantity line in a [CreateOrderRequest] — mirrors the
/// backend's `CreateOrderLineRequest`.
class CreateOrderLineRequest {
  const CreateOrderLineRequest({
    required this.cylinderTypeId,
    required this.quantity,
  });

  final String cylinderTypeId;
  final int quantity;

  Map<String, dynamic> toJson() => {
    'cylinder_type_id': cylinderTypeId,
    'quantity': quantity,
  };
}

/// `POST /orders` body — mirrors the backend's `CreateOrderRequest`. Every
/// field is required server-side (no partial/draft creation) — `branchId`
/// and `customerId` are typically pre-filled from the signed-in customer's
/// own profile rather than chosen in the UI.
class CreateOrderRequest {
  const CreateOrderRequest({
    required this.branchId,
    required this.customerId,
    required this.addressId,
    required this.deliveryAddress,
    required this.bookingSource,
    required this.requestedDate,
    required this.lines,
    this.paymentMethodPreference,
  });

  final String branchId;
  final String customerId;
  final String addressId;
  final DeliveryAddressPayload deliveryAddress;
  final String bookingSource;
  final DateTime requestedDate;
  final List<CreateOrderLineRequest> lines;
  final String? paymentMethodPreference;

  Map<String, dynamic> toJson() => {
    'branch_id': branchId,
    'customer_id': customerId,
    'address_id': addressId,
    'delivery_address': deliveryAddress.toJson(),
    'booking_source': bookingSource,
    'requested_date': requestedDate.toUtc().toIso8601String(),
    'lines': lines.map((line) => line.toJson()).toList(),
    if (paymentMethodPreference != null)
      'payment_method_preference': paymentMethodPreference,
  };
}

/// `POST /orders/{id}/cancel` body — mirrors the backend's
/// `CancelOrderRequest`.
class CancelOrderRequest {
  const CancelOrderRequest({required this.reason});

  final String reason;

  Map<String, dynamic> toJson() => {'reason': reason};
}

/// `POST /orders/{id}/cancel` response — mirrors the backend's
/// `CancelOrderResponse`. `pendingApproval` is true when the order had
/// already been dispatched: the order's own `status` is unchanged and a
/// Manager must approve the cancellation (D-19) — the UI should show
/// "Cancellation requested", not "Cancelled", in that case.
class CancelOrderResponse {
  const CancelOrderResponse({
    required this.order,
    required this.pendingApproval,
  });

  factory CancelOrderResponse.fromJson(Map<String, dynamic> json) =>
      CancelOrderResponse(
        order: OrderResponse.fromJson(json['order'] as Map<String, dynamic>),
        pendingApproval: json['pending_approval'] as bool,
      );

  final OrderResponse order;
  final bool pendingApproval;
}

/// A post-dispatch cancellation request waiting for a manager (D-19), from
/// `GET /orders/{id}/cancellation-request`.
class PendingCancellationResponse {
  const PendingCancellationResponse({
    required this.id,
    required this.orderId,
    required this.reason,
    required this.requestedAt,
  });

  factory PendingCancellationResponse.fromJson(Map<String, dynamic> json) =>
      PendingCancellationResponse(
        id: json['id'] as String,
        orderId: json['order_id'] as String,
        reason: json['reason'] as String,
        requestedAt: DateTime.parse(json['requested_at'] as String),
      );

  final String id;
  final String orderId;
  final String reason;
  final DateTime requestedAt;
}

/// One step of an order's status history (`GET /orders/{id}/history`).
/// [reason] explains a cancellation or a failed delivery.
class OrderStatusHistoryEntry {
  const OrderStatusHistoryEntry({
    this.fromStatus,
    required this.toStatus,
    required this.changedAt,
    this.reason,
  });

  factory OrderStatusHistoryEntry.fromJson(Map<String, dynamic> json) =>
      OrderStatusHistoryEntry(
        fromStatus: json['from_status'] as String?,
        toStatus: json['to_status'] as String,
        changedAt: DateTime.parse(json['changed_at'] as String),
        reason: json['reason'] as String?,
      );

  final String? fromStatus;
  final String toStatus;
  final DateTime changedAt;
  final String? reason;
}

/// The record of a delivery, mirroring `ProofOfDeliveryResponse`: when the
/// customer's code was checked, where, what was collected and how, with
/// short-lived links to the signature and photo when the driver took them.
class ProofOfDelivery {
  const ProofOfDelivery({
    required this.id,
    required this.recordedAt,
    required this.paymentMethod,
    required this.amountCollected,
    required this.gpsLat,
    required this.gpsLng,
    this.dacCode,
    this.signatureUrl,
    this.photoUrl,
  });

  factory ProofOfDelivery.fromJson(Map<String, dynamic> json) =>
      ProofOfDelivery(
        id: json['id'] as String,
        recordedAt: DateTime.parse(json['recorded_at'] as String),
        paymentMethod: json['payment_method'] as String,
        amountCollected: asDouble(json['amount_collected']),
        gpsLat: asDouble(json['gps_lat']),
        gpsLng: asDouble(json['gps_lng']),
        dacCode: json['dac_code'] as String?,
        signatureUrl: json['signature_url'] as String?,
        photoUrl: json['photo_url'] as String?,
      );

  final String id;
  final DateTime recordedAt;

  /// `cash`, `upi`, `card`, `credit`, and so on.
  final String paymentMethod;
  final double amountCollected;
  final double gpsLat;
  final double gpsLng;

  /// The oil company's own delivery authentication code, when given.
  final String? dacCode;

  /// Links that expire after a few minutes; load them when shown.
  final String? signatureUrl;
  final String? photoUrl;
}
