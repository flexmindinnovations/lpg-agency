import 'dart:typed_data';

import 'package:core/core.dart';
import 'package:dio/dio.dart';

import 'failure_mapper.dart';
import 'models/models.dart';

/// Hand-written wrapper for the backend's `/invoices/*` routes. Only the
/// two read routes are exposed here — `payments`/`refunds` mutation
/// endpoints on this router are staff-only, not reachable by the
/// `customer` role this app authenticates as.
final class InvoiceApi {
  const InvoiceApi(this._dio);

  final Dio _dio;

  /// Fetch a paginated list of invoices (a customer sees their own; staff see
  /// the agency's, optionally narrowed by `search`/`status`). `page` is
  /// 1-indexed, matching the backend's `InvoicePageResponse`.
  Future<Result<InvoicePageResponse>> getMyInvoices({
    int page = 1,
    int pageSize = 50,
    String? search,
    String? status,
    String? customerId,
    String? orderId,
  }) async {
    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/api/v1/invoices',
        queryParameters: {
          'page': page,
          'page_size': pageSize,
          if (search != null && search.isNotEmpty) 'search': search,
          'status': ?status,
          'customer_id': ?customerId,
          'order_id': ?orderId,
        },
      );
      if (response.data == null) {
        return const FailureResult(Failure(message: 'Response data is null'));
      }
      return Success(InvoicePageResponse.fromJson(response.data!));
    } on DioException catch (e) {
      return FailureResult(mapDioError(e));
    } catch (e) {
      return FailureResult(Failure(message: e.toString()));
    }
  }

  Future<Result<InvoiceResponse>> getInvoice(String invoiceId) async {
    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/api/v1/invoices/$invoiceId',
      );
      if (response.data == null) {
        return const FailureResult(Failure(message: 'Response data is null'));
      }
      return Success(InvoiceResponse.fromJson(response.data!));
    } on DioException catch (e) {
      return FailureResult(mapDioError(e));
    } catch (e) {
      return FailureResult(Failure(message: e.toString()));
    }
  }

  /// The invoice as the agency's own PDF (`POST /print-jobs/document`,
  /// ADR-086). A customer can fetch only their own.
  Future<Result<Uint8List>> getInvoicePdf(String invoiceId) async {
    try {
      final response = await _dio.post<List<int>>(
        '/api/v1/print-jobs/document',
        data: {
          'document_type': 'invoice',
          'document_id': invoiceId,
          'format': 'pdf',
        },
        options: Options(responseType: ResponseType.bytes),
      );
      final bytes = response.data;
      if (bytes == null || bytes.isEmpty) {
        return const FailureResult(Failure(message: 'Response data is null'));
      }
      return Success(Uint8List.fromList(bytes));
    } on DioException catch (e) {
      return FailureResult(mapDioError(e));
    } catch (e) {
      return FailureResult(Failure(message: e.toString()));
    }
  }

  /// Records a payment received at the office (`POST /invoices/{id}/payments`).
  /// [method] is `cash`, `upi`, `card`, `cheque` or `bank_transfer`;
  /// [reference] is required for cheque and bank transfer. Partial payments
  /// are fine; more than the balance due is refused.
  Future<Result<InvoiceResponse>> recordPayment(
    String invoiceId, {
    required String method,
    required double amount,
    String? reference,
  }) => _invoice(
    () => _dio.post<Map<String, dynamic>>(
      '/api/v1/invoices/$invoiceId/payments',
      data: {
        'method': method,
        'amount': amount.toStringAsFixed(2),
        if (reference != null && reference.isNotEmpty) 'reference': reference,
      },
    ),
  );

  /// Sends the invoice to the customer by e-mail and push; safe to repeat as
  /// a reminder (`POST /invoices/{id}/send`).
  Future<Result<InvoiceResponse>> sendInvoice(String invoiceId) => _invoice(
    () => _dio.post<Map<String, dynamic>>('/api/v1/invoices/$invoiceId/send'),
  );

  Future<Result<InvoiceResponse>> _invoice(
    Future<Response<Map<String, dynamic>>> Function() request,
  ) async {
    try {
      final response = await request();
      if (response.data == null) {
        return const FailureResult(Failure(message: 'Response data is null'));
      }
      return Success(InvoiceResponse.fromJson(response.data!));
    } on DioException catch (e) {
      return FailureResult(mapDioError(e));
    } catch (e) {
      return FailureResult(Failure(message: e.toString()));
    }
  }
}
