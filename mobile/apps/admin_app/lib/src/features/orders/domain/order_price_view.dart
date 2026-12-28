import 'package:api_client/api_client.dart';

/// How the lines and the total of an order read on its detail screen.
///
/// A booked order has no price until the agency confirms it, but the server
/// works out what it would cost at today's prices (`price_estimate`). That is
/// shown, labelled as an estimate, so the admin can see what they are about to
/// confirm. When the server cannot estimate (a cylinder size has no price), the
/// screen says the price comes on confirmation.
class OrderPriceView {
  OrderPriceView(OrderResponse order)
    : _order = order,
      isPriced = order.status != 'booked' || (order.totalAmount ?? 0) > 0,
      _estimate = order.status != 'booked' || (order.totalAmount ?? 0) > 0
          ? null
          : order.priceEstimate;

  final OrderResponse _order;
  final OrderPriceEstimate? _estimate;

  /// The order carries a price fixed at confirmation.
  final bool isPriced;

  /// There is no fixed price yet, but today's prices give one.
  bool get isEstimate => _estimate != null;

  /// Any amount can be shown: a fixed price or an estimate.
  bool get hasAmounts => isPriced || isEstimate;

  /// What the line costs (price times quantity, as the server prices it, so
  /// before GST unless the agency's prices include it); `null` when there is no
  /// price to show.
  double? lineAmount(OrderLineResponse line) {
    if (isPriced) return (line.unitPrice ?? 0.0) * line.quantityOrdered;
    final unit = _estimate?.unitPriceOf(line.id);
    return unit == null ? null : unit * line.quantityOrdered;
  }

  /// The rows above the total: the price and the GST on it. Empty when the GST
  /// is not known.
  List<({String label, double amount})> get breakdown {
    final estimate = _estimate;
    if (estimate != null) {
      final tax = estimate.taxAmount;
      if (estimate.payableAmount == null || tax == null) return const [];
      return [
        (
          label: estimate.pricesIncludeGst == true
              ? 'Price including GST'
              : 'Price before GST',
          amount: estimate.totalAmount,
        ),
        (label: 'GST', amount: tax),
      ];
    }
    final tax = _order.taxAmount;
    if (!isPriced || tax == null) return const [];
    return [
      (label: 'Price before GST', amount: _order.totalAmount ?? 0.0),
      (label: 'GST', amount: tax),
    ];
  }

  /// The label of the last line of the card.
  String get totalLabel {
    final estimate = _estimate;
    if (estimate != null) {
      return estimate.payableAmount != null && estimate.taxAmount != null
          ? 'Estimated total to pay'
          : 'Estimated price';
    }
    return isPriced && _order.taxAmount != null
        ? 'Total to pay'
        : 'Total amount';
  }

  /// The amount on the last line; `null` when there is none yet.
  double? get total {
    final estimate = _estimate;
    if (estimate != null) {
      return estimate.taxAmount != null
          ? estimate.payableAmount ?? estimate.totalAmount
          : estimate.totalAmount;
    }
    return isPriced ? (_order.amountToPay ?? 0.0) : null;
  }

  /// A sentence under an estimate; `null` for a fixed price. An estimate with
  /// no GST rate also says where to set it, as the dashboard does.
  String? get note {
    final estimate = _estimate;
    if (estimate == null) return null;
    final base =
        "At today's prices. The price is fixed when you confirm the order.";
    return estimate.payableAmount != null && estimate.taxAmount != null
        ? base
        : "At today's prices, without GST. Set each size's GST rate under "
              'Cylinders & Prices. The price is fixed when you confirm the order.';
  }
}
