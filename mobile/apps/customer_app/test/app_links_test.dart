import 'package:customer_app/src/app_links.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('canonicalLocation', () {
    test('maps an order link to the order screen', () {
      expect(
        canonicalLocation(Uri.parse('/app/orders/abc-123')),
        '/orders/abc-123',
      );
      expect(
        canonicalLocation(Uri.parse('/app/orders/abc-123/')),
        '/orders/abc-123',
      );
    });

    test(
      'drops anything after the id (a query is not carried into the app)',
      () {
        expect(
          canonicalLocation(Uri.parse('/app/orders/abc-123?x=1&y=2')),
          '/orders/abc-123',
        );
      },
    );

    test('leaves any other address as it was', () {
      expect(canonicalLocation(Uri.parse('/orders/abc')), '/orders/abc');
      expect(canonicalLocation(Uri.parse('/profile?tab=1')), '/profile?tab=1');
    });

    test('does not map an id that could not be one of ours', () {
      for (final bad in [
        '/app/orders/',
        '/app/orders/a;b',
        '/app/orders/a b',
        '/app/orders/a/b',
        '/app/orders/${'x' * 65}',
      ]) {
        final uri = Uri.parse(bad);
        expect(canonicalLocation(uri), uri.toString(), reason: bad);
      }
    });
  });

  test('isAppLink tells a link from navigation inside the app', () {
    expect(isAppLink(Uri.parse('/app/orders/abc')), isTrue);
    expect(isAppLink(Uri.parse('/orders/abc')), isFalse);
    expect(isAppLink(Uri.parse('/')), isFalse);
  });

  group('safeReturnPath', () {
    test('keeps a place inside the app', () {
      expect(safeReturnPath('/orders/abc'), '/orders/abc');
      expect(safeReturnPath('/orders/abc?x=1'), '/orders/abc?x=1');
    });

    test('refuses anything that is not an in-app path', () {
      for (final bad in [
        null,
        '',
        'orders/abc',
        '//evil.example/x',
        'https://evil.example/x',
        'javascript:alert(1)',
      ]) {
        expect(safeReturnPath(bad), isNull, reason: '$bad');
      }
    });

    test('never returns to the start-up or sign-in screens', () {
      expect(safeReturnPath('/login'), isNull);
      expect(safeReturnPath('/login?from=%2Forders%2Fabc'), isNull);
      expect(safeReturnPath('/splash'), isNull);
    });
  });
}
