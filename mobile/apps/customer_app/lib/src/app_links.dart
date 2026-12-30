/// Android App Links (feature 88): `https://<site>/app/orders/<id>` opens an
/// order in the app. The address is public (it is what a payment page or a
/// message can link to), so it is mapped to the app's own screen here and
/// checked on the way, never trusted.
library;

final _orderLink = RegExp(r'^/app/orders/([A-Za-z0-9-]{1,64})/?$');

/// Where inside the app a link address leads: `/app/orders/<id>` is the order
/// screen `/orders/<id>`. Any other address is returned unchanged.
String canonicalLocation(Uri uri) {
  final match = _orderLink.firstMatch(uri.path);
  return match == null ? uri.toString() : '/orders/${match.group(1)}';
}

/// Whether [uri] came from outside the app as a link (as opposed to a
/// navigation inside it).
bool isAppLink(Uri uri) => uri.path.startsWith('/app/');

/// [from] if it is a place inside the app a person may be sent to after
/// start-up or sign-in, else `null`: an in-app path only, never another site,
/// and never the start-up or sign-in screens themselves.
String? safeReturnPath(String? from) {
  if (from == null || !from.startsWith('/') || from.startsWith('//')) {
    return null;
  }
  final path = Uri.tryParse(from)?.path;
  if (path == null || path == '/login' || path == '/splash') return null;
  return from;
}
