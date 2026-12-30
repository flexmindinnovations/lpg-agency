import 'dart:typed_data';

import 'package:api_client/api_client.dart';
import 'package:customer_app/src/features/orders/data/cylinder_types_provider.dart';
import 'package:customer_app/src/features/orders/data/invoices_provider.dart';
import 'package:customer_app/src/features/orders/presentation/invoice_detail_screen.dart';
import 'package:customer_app/src/features/orders/presentation/invoice_paper.dart';
import 'package:customer_app/src/providers.dart';
import 'package:customer_app/src/i18n/customer_strings.dart';
import 'package:design_system/design_system.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../support/pump_screen.dart';

class _FixedStatus implements HttpClientAdapter {
  _FixedStatus(this.status);

  final int status;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async => ResponseBody.fromString('%PDF-1.7', status);

  @override
  void close({bool force = false}) {}
}

InvoiceResponse _invoice({
  String status = 'partially_paid',
  String number = '000042',
}) => InvoiceResponse(
  invoiceId: 'inv-abcd1234',
  invoiceNumber: number,
  tenantId: 't1',
  customerId: 'c1',
  orderId: 'o1',
  status: status,
  issuedAt: DateTime(2026, 8, 15),
  lines: const [
    InvoiceLineResponse(
      lineId: 'l1',
      cylinderTypeId: 'ct1',
      quantity: 2,
      unitPrice: 500,
      subtotal: 1000,
      taxAmount: 180,
      totalAmount: 1180,
    ),
  ],
  subtotal: 1000,
  taxAmount: 180,
  totalAmount: 1180,
  version: 1,
  amountPaid: 500,
);

Widget _screen({
  ThemeData? theme,
  bool nullInvoice = false,
  Object? error,
  String number = '000042',
  int pdfStatus = 200,
}) => ProviderScope(
  overrides: [
    invoiceApiProvider.overrideWithValue(
      InvoiceApi(Dio()..httpClientAdapter = _FixedStatus(pdfStatus)),
    ),
    invoiceDetailProvider.overrideWith((ref, id) async {
      if (error != null) throw error;
      return nullInvoice ? null : _invoice(number: number);
    }),
    cylinderTypesProvider.overrideWith((ref) async => const []),
  ],
  child: MaterialApp(
    theme: theme ?? LpgTheme.light,
    localizationsDelegates: customerLocalizationsDelegates,
    home: const InvoiceDetailScreen(invoiceId: 'inv-abcd1234'),
  ),
);

void main() {
  group('InvoiceDetailScreen', () {
    testWidgets('renders the invoice status', (tester) async {
      await pumpScreen(tester, _screen());

      expect(find.text('Invoice Details'), findsOneWidget);
      expect(find.textContaining('Partially'), findsWidgets);
      // CA-15: GST is named and shown per line as the invoice returns it.
      expect(find.text('GST'), findsOneWidget);
      expect(find.textContaining('GST ₹180'), findsOneWidget);
    });

    testWidgets(
      "doesn't double-prefix an invoice number that already has its own "
      '"INV-..." prefix',
      (tester) async {
        await pumpScreen(tester, _screen(number: 'INV-2026-000011'));

        expect(find.text('INV-2026-000011'), findsOneWidget);
        expect(find.text('INV-INV-2026-000011'), findsNothing);
      },
    );

    testWidgets('the invoice sheet follows the active theme', (tester) async {
      Color? sheetColor() {
        final paper = find.descendant(
          of: find.byType(InvoicePaper),
          matching: find.byType(Container),
        );
        return ((tester.widget<Container>(paper.first).decoration!)
                as BoxDecoration)
            .color;
      }

      await pumpScreen(tester, _screen());
      final light = sheetColor();
      await pumpScreen(tester, _screen(theme: LpgTheme.dark));
      final dark = sheetColor();

      expect(light, isNot(dark));
      expect(dark, isNot(Colors.white));
    });

    testWidgets('offers Download and Share as separate actions', (
      tester,
    ) async {
      await pumpScreen(tester, _screen());

      expect(find.text('Download PDF'), findsOneWidget);
      expect(find.text('Share'), findsOneWidget);
    });

    testWidgets('says so when the PDF cannot be fetched', (tester) async {
      await pumpScreen(tester, _screen(pdfStatus: 500));

      await tester.tap(find.text('Download PDF'));
      await tester.pumpAndSettle();

      expect(find.textContaining('Could not get the PDF'), findsOneWidget);
      await tester.pumpAndSettle(const Duration(seconds: 10));
    });

    testWidgets('shows a not-found state when the invoice is null', (
      tester,
    ) async {
      await pumpScreen(tester, _screen(nullInvoice: true));

      expect(find.text('This invoice could not be found.'), findsOneWidget);
    });

    testWidgets('shows an error state with retry when the load fails', (
      tester,
    ) async {
      await pumpScreen(tester, _screen(error: Exception('down')));

      expect(
        find.textContaining('Failed to load this invoice'),
        findsOneWidget,
      );
      expect(find.text('Retry'), findsOneWidget);
    });
  });
}
