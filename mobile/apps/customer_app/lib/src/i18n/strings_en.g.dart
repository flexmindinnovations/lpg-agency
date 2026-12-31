///
/// Generated file. Do not edit.
///
// coverage:ignore-file
// ignore_for_file: type=lint, unused_import
// dart format off

part of 'strings.g.dart';

// Path: <root>
typedef CustomerStringsEn = CustomerStrings; // ignore: unused_element
class CustomerStrings with BaseTranslations<CustomerLocale, CustomerStrings> {
	/// You can call this constructor and build your own translation instance of this locale.
	/// Constructing via the enum [CustomerLocale.build] is preferred.
	CustomerStrings({Map<String, Node>? overrides, PluralResolver? cardinalResolver, PluralResolver? ordinalResolver, TranslationMetadata<CustomerLocale, CustomerStrings>? meta})
		: assert(overrides == null, 'Set "translation_overrides: true" in order to enable this feature.'),
		  _meta = meta ?? TranslationMetadata(
		    locale: CustomerLocale.en,
		    overrides: overrides ?? {},
		    cardinalResolver: cardinalResolver,
		    ordinalResolver: ordinalResolver,
		  ) {
		_meta.setFlatMapFunction(_flatMapFunction);
	}

	/// Metadata for the translations of <en>.
	final TranslationMetadata<CustomerLocale, CustomerStrings> _meta;
	@override TranslationMetadata<CustomerLocale, CustomerStrings> get $meta => _meta;

	/// Access flat map
	dynamic operator[](String key) => _meta.getTranslation(key);

	late final CustomerStrings _root = this; // ignore: unused_field

	CustomerStrings $copyWith({TranslationMetadata<CustomerLocale, CustomerStrings>? meta}) => CustomerStrings(meta: meta ?? this.$meta);

	// Translations
	late final CustomerStrings$app$en app = CustomerStrings$app$en.internal(_root);
	late final CustomerStrings$dashboard$en dashboard = CustomerStrings$dashboard$en.internal(_root);
	late final CustomerStrings$payments$en payments = CustomerStrings$payments$en.internal(_root);
	late final CustomerStrings$orders$en orders = CustomerStrings$orders$en.internal(_root);
	late final CustomerStrings$invoice$en invoice = CustomerStrings$invoice$en.internal(_root);
}

// Path: app
class CustomerStrings$app$en {
	CustomerStrings$app$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations

	/// en: 'LPG Agency'
	String get title => 'LPG Agency';
}

// Path: dashboard
class CustomerStrings$dashboard$en {
	CustomerStrings$dashboard$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations
	late final CustomerStrings$dashboard$hero$en hero = CustomerStrings$dashboard$hero$en.internal(_root);
	late final CustomerStrings$dashboard$liveOrder$en liveOrder = CustomerStrings$dashboard$liveOrder$en.internal(_root);
}

// Path: payments
class CustomerStrings$payments$en {
	CustomerStrings$payments$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations
	late final CustomerStrings$payments$onlineSection$en onlineSection = CustomerStrings$payments$onlineSection$en.internal(_root);
}

// Path: orders
class CustomerStrings$orders$en {
	CustomerStrings$orders$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations
	late final CustomerStrings$orders$search$en search = CustomerStrings$orders$search$en.internal(_root);
	late final CustomerStrings$orders$tracking$en tracking = CustomerStrings$orders$tracking$en.internal(_root);
}

// Path: invoice
class CustomerStrings$invoice$en {
	CustomerStrings$invoice$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations

	/// en: 'INVOICE'
	String get title => 'INVOICE';

	/// en: 'Billed to'
	String get billedTo => 'Billed to';

	/// en: 'Order'
	String get order => 'Order';

	/// en: 'Item'
	String get item => 'Item';

	/// en: 'Amount'
	String get amount => 'Amount';

	/// en: 'Payments'
	String get payments => 'Payments';

	/// en: 'Issued {date}'
	String issued({required Object date}) => 'Issued ${date}';

	/// en: 'Status: {status}'
	String status({required Object status}) => 'Status: ${status}';

	/// en: 'GSTIN: {gstin}'
	String gstin({required Object gstin}) => 'GSTIN: ${gstin}';

	/// en: 'Order {number}'
	String orderNumber({required Object number}) => 'Order ${number}';

	/// en: 'Could not get the PDF. Check your internet and try again.'
	String get downloadFailed => 'Could not get the PDF. Check your internet and try again.';

	/// en: 'Download PDF'
	String get download => 'Download PDF';

	/// en: 'Share'
	String get share => 'Share';

	/// en: 'Saved to Downloads as {file}'
	String saved({required Object file}) => 'Saved to Downloads as ${file}';

	/// en: 'Open'
	String get open => 'Open';

	/// en: 'No app on this device can open PDFs.'
	String get openFailed => 'No app on this device can open PDFs.';
}

// Path: dashboard.hero
class CustomerStrings$dashboard$hero$en {
	CustomerStrings$dashboard$hero$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations

	/// en: 'On the way'
	String get onTheWay => 'On the way';

	/// en: 'Orders placed'
	String get ordersPlaced => 'Orders placed';
}

// Path: dashboard.liveOrder
class CustomerStrings$dashboard$liveOrder$en {
	CustomerStrings$dashboard$liveOrder$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations

	/// en: 'On its way'
	String get title => 'On its way';

	/// en: 'Track'
	String get action => 'Track';
}

// Path: payments.onlineSection
class CustomerStrings$payments$onlineSection$en {
	CustomerStrings$payments$onlineSection$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Or pay by bank transfer'
	String get bankTransferTitle => 'Or pay by bank transfer';
}

// Path: orders.search
class CustomerStrings$orders$search$en {
	CustomerStrings$orders$search$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Search by order number, status or date'
	String get hint => 'Search by order number, status or date';

	/// en: 'Clear search'
	String get clear => 'Clear search';

	/// en: 'No orders match your search.'
	String get noMatch => 'No orders match your search.';
}

// Path: orders.tracking
class CustomerStrings$orders$tracking$en {
	CustomerStrings$orders$tracking$en.internal(this._root);

	final CustomerStrings _root; // ignore: unused_field

	// Translations

	/// en: 'On route {number: String}'
	String onRoute({required String number}) => 'On route ${number}';
}

/// The flat map containing all translations for locale <en>.
/// Only for edge cases! For simple maps, use the map function of this library.
///
/// The Dart AOT compiler has issues with very large switch statements,
/// so the map is split into smaller functions (512 entries each).
extension on CustomerStrings {
	dynamic _flatMapFunction(String path) {
		return switch (path) {
			'app.title' => 'LPG Agency',
			'dashboard.hero.onTheWay' => 'On the way',
			'dashboard.hero.ordersPlaced' => 'Orders placed',
			'dashboard.liveOrder.title' => 'On its way',
			'dashboard.liveOrder.action' => 'Track',
			'payments.onlineSection.bankTransferTitle' => 'Or pay by bank transfer',
			'orders.search.hint' => 'Search by order number, status or date',
			'orders.search.clear' => 'Clear search',
			'orders.search.noMatch' => 'No orders match your search.',
			'orders.tracking.onRoute' => ({required String number}) => 'On route ${number}',
			'invoice.title' => 'INVOICE',
			'invoice.billedTo' => 'Billed to',
			'invoice.order' => 'Order',
			'invoice.item' => 'Item',
			'invoice.amount' => 'Amount',
			'invoice.payments' => 'Payments',
			'invoice.issued' => ({required Object date}) => 'Issued ${date}',
			'invoice.status' => ({required Object status}) => 'Status: ${status}',
			'invoice.gstin' => ({required Object gstin}) => 'GSTIN: ${gstin}',
			'invoice.orderNumber' => ({required Object number}) => 'Order ${number}',
			'invoice.downloadFailed' => 'Could not get the PDF. Check your internet and try again.',
			'invoice.download' => 'Download PDF',
			'invoice.share' => 'Share',
			'invoice.saved' => ({required Object file}) => 'Saved to Downloads as ${file}',
			'invoice.open' => 'Open',
			'invoice.openFailed' => 'No app on this device can open PDFs.',
			_ => null,
		};
	}
}
