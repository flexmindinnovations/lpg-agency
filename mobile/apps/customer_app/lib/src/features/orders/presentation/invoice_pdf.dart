import 'dart:io';

import 'package:file_saver/file_saver.dart';
import 'package:flutter/foundation.dart';
import 'package:open_filex/open_filex.dart';
import 'package:printing/printing.dart';

// The PDF itself comes from the server (ADR-086), so the app and the agency
// hand out the same document. This file only saves, opens and shares it.

/// Where a downloaded invoice ended up.
class SavedInvoice {
  const SavedInvoice({required this.fileName, required this.openPath});

  /// The file name in Downloads.
  final String fileName;

  /// A real file path an installed PDF viewer can be pointed at.
  final String openPath;
}

/// Saves the invoice PDF in the device's Downloads folder (MediaStore on
/// Android 10+, so no storage permission is asked for). Returns null on
/// platforms with no shared Downloads folder, where the system save sheet is
/// shown instead. [reference] is the invoice number, used as the file name.
Future<SavedInvoice?> saveInvoicePdf(
  Uint8List bytes, {
  required String reference,
}) async {
  final fileName = '$reference.pdf';
  if (kIsWeb || !Platform.isAndroid) {
    await Printing.sharePdf(bytes: bytes, filename: fileName);
    return null;
  }
  await FileSaver.instance.saveToDownloads(
    name: reference,
    bytes: bytes,
    fileExtension: 'pdf',
    mimeType: MimeType.pdf,
  );
  // MediaStore hands back a content:// URI, which PDF viewers can't always
  // read; a cache copy opens reliably through the app's file provider.
  final cache = File('${Directory.systemTemp.path}/$fileName');
  await cache.writeAsBytes(bytes, flush: true);
  return SavedInvoice(fileName: fileName, openPath: cache.path);
}

/// Opens a saved invoice in the device's PDF viewer. False when none exists.
Future<bool> openInvoicePdf(SavedInvoice saved) async {
  final result = await OpenFilex.open(saved.openPath, type: 'application/pdf');
  return result.type == ResultType.done;
}

/// Opens the system share sheet with the invoice PDF.
Future<void> shareInvoicePdf(Uint8List bytes, {required String reference}) =>
    Printing.sharePdf(bytes: bytes, filename: '$reference.pdf');
