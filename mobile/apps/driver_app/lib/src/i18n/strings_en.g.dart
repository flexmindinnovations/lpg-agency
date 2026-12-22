///
/// Generated file. Do not edit.
///
// coverage:ignore-file
// ignore_for_file: type=lint, unused_import
// dart format off

part of 'strings.g.dart';

// Path: <root>
typedef DriverStringsEn = DriverStrings; // ignore: unused_element
class DriverStrings with BaseTranslations<DriverLocale, DriverStrings> {
	/// You can call this constructor and build your own translation instance of this locale.
	/// Constructing via the enum [DriverLocale.build] is preferred.
	DriverStrings({Map<String, Node>? overrides, PluralResolver? cardinalResolver, PluralResolver? ordinalResolver, TranslationMetadata<DriverLocale, DriverStrings>? meta})
		: assert(overrides == null, 'Set "translation_overrides: true" in order to enable this feature.'),
		  _meta = meta ?? TranslationMetadata(
		    locale: DriverLocale.en,
		    overrides: overrides ?? {},
		    cardinalResolver: cardinalResolver,
		    ordinalResolver: ordinalResolver,
		  ) {
		_meta.setFlatMapFunction(_flatMapFunction);
	}

	/// Metadata for the translations of <en>.
	final TranslationMetadata<DriverLocale, DriverStrings> _meta;
	@override TranslationMetadata<DriverLocale, DriverStrings> get $meta => _meta;

	/// Access flat map
	dynamic operator[](String key) => _meta.getTranslation(key);

	late final DriverStrings _root = this; // ignore: unused_field

	DriverStrings $copyWith({TranslationMetadata<DriverLocale, DriverStrings>? meta}) => DriverStrings(meta: meta ?? this.$meta);

	// Translations
	late final DriverStrings$app$en app = DriverStrings$app$en.internal(_root);
	late final DriverStrings$today$en today = DriverStrings$today$en.internal(_root);
	late final DriverStrings$stop$en stop = DriverStrings$stop$en.internal(_root);
	late final DriverStrings$returnCount$en returnCount = DriverStrings$returnCount$en.internal(_root);
}

// Path: app
class DriverStrings$app$en {
	DriverStrings$app$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'LPG Agency'
	String get title => 'LPG Agency';
}

// Path: today
class DriverStrings$today$en {
	DriverStrings$today$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations
	late final DriverStrings$today$stats$en stats = DriverStrings$today$stats$en.internal(_root);
}

// Path: stop
class DriverStrings$stop$en {
	DriverStrings$stop$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations
	late final DriverStrings$stop$failedSheet$en failedSheet = DriverStrings$stop$failedSheet$en.internal(_root);
}

// Path: returnCount
class DriverStrings$returnCount$en {
	DriverStrings$returnCount$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Count your van'
	String get title => 'Count your van';

	late final DriverStrings$returnCount$nudge$en nudge = DriverStrings$returnCount$nudge$en.internal(_root);

	/// en: 'Trip finished. Count every cylinder still on the van and type how many you see. The office checks it against the books.'
	String get intro => 'Trip finished. Count every cylinder still on the van and type how many you see. The office checks it against the books.';

	/// en: 'The books show nothing on this van. Tell the office if you still have cylinders on board.'
	String get nothingOnVan => 'The books show nothing on this van. Tell the office if you still have cylinders on board.';

	/// en: 'How many?'
	String get fieldHint => 'How many?';

	/// en: 'Send count'
	String get send => 'Send count';

	/// en: 'Enter a number for every line. Type 0 if none.'
	String get enterEveryLine => 'Enter a number for every line. Type 0 if none.';

	/// en: 'Send your count'
	String get confirmTitle => 'Send your count';

	/// en: 'You counted {total: int} cylinders on the van. The office will check it. Send it?'
	String confirmMessage({required int total}) => 'You counted ${total} cylinders on the van. The office will check it. Send it?';

	/// en: 'Count sent to the office.'
	String get sent => 'Count sent to the office.';

	/// en: 'Couldn't send your count: {error: String}'
	String sendFailed({required String error}) => 'Couldn\'t send your count: ${error}';

	/// en: 'Could not load this route. {error: String}'
	String loadFailed({required String error}) => 'Could not load this route.\n${error}';

	late final DriverStrings$returnCount$queued$en queued = DriverStrings$returnCount$queued$en.internal(_root);
	late final DriverStrings$returnCount$pending$en pending = DriverStrings$returnCount$pending$en.internal(_root);
	late final DriverStrings$returnCount$approved$en approved = DriverStrings$returnCount$approved$en.internal(_root);
}

// Path: today.stats
class DriverStrings$today$stats$en {
	DriverStrings$today$stats$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Delivered'
	String get delivered => 'Delivered';

	/// en: 'Remaining'
	String get remaining => 'Remaining';

	/// en: 'Failed'
	String get failed => 'Failed';
}

// Path: stop.failedSheet
class DriverStrings$stop$failedSheet$en {
	DriverStrings$stop$failedSheet$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Why did the delivery fail?'
	String get title => 'Why did the delivery fail?';
}

// Path: returnCount.nudge
class DriverStrings$returnCount$nudge$en {
	DriverStrings$returnCount$nudge$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Count your van'
	String get title => 'Count your van';

	/// en: 'Your {day: String} trip is finished. Count the cylinders left on the van so the office can close the trip.'
	String messageOnDay({required String day}) => 'Your ${day} trip is finished. Count the cylinders left on the van so the office can close the trip.';

	/// en: 'Your trip is finished. Count the cylinders left on the van so the office can close the trip.'
	String get message => 'Your trip is finished. Count the cylinders left on the van so the office can close the trip.';

	/// en: 'Count van'
	String get action => 'Count van';
}

// Path: returnCount.queued
class DriverStrings$returnCount$queued$en {
	DriverStrings$returnCount$queued$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Queued'
	String get title => 'Queued';

	/// en: 'Your count is saved. It will be sent once you are back online.'
	String get message => 'Your count is saved.\nIt will be sent once you are back online.';
}

// Path: returnCount.pending
class DriverStrings$returnCount$pending$en {
	DriverStrings$returnCount$pending$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Waiting for the office'
	String get title => 'Waiting for the office';

	/// en: 'Your count is with the office. They will check it, then the trip can be settled.'
	String get message => 'Your count is with the office. They will check it, then the trip can be settled.';
}

// Path: returnCount.approved
class DriverStrings$returnCount$approved$en {
	DriverStrings$returnCount$approved$en.internal(this._root);

	final DriverStrings _root; // ignore: unused_field

	// Translations

	/// en: 'Count approved'
	String get title => 'Count approved';

	/// en: 'The office approved the count. Nothing more to do.'
	String get message => 'The office approved the count. Nothing more to do.';
}

/// The flat map containing all translations for locale <en>.
/// Only for edge cases! For simple maps, use the map function of this library.
///
/// The Dart AOT compiler has issues with very large switch statements,
/// so the map is split into smaller functions (512 entries each).
extension on DriverStrings {
	dynamic _flatMapFunction(String path) {
		return switch (path) {
			'app.title' => 'LPG Agency',
			'today.stats.delivered' => 'Delivered',
			'today.stats.remaining' => 'Remaining',
			'today.stats.failed' => 'Failed',
			'stop.failedSheet.title' => 'Why did the delivery fail?',
			'returnCount.title' => 'Count your van',
			'returnCount.nudge.title' => 'Count your van',
			'returnCount.nudge.messageOnDay' => ({required String day}) => 'Your ${day} trip is finished. Count the cylinders left on the van so the office can close the trip.',
			'returnCount.nudge.message' => 'Your trip is finished. Count the cylinders left on the van so the office can close the trip.',
			'returnCount.nudge.action' => 'Count van',
			'returnCount.intro' => 'Trip finished. Count every cylinder still on the van and type how many you see. The office checks it against the books.',
			'returnCount.nothingOnVan' => 'The books show nothing on this van. Tell the office if you still have cylinders on board.',
			'returnCount.fieldHint' => 'How many?',
			'returnCount.send' => 'Send count',
			'returnCount.enterEveryLine' => 'Enter a number for every line. Type 0 if none.',
			'returnCount.confirmTitle' => 'Send your count',
			'returnCount.confirmMessage' => ({required int total}) => 'You counted ${total} cylinders on the van. The office will check it. Send it?',
			'returnCount.sent' => 'Count sent to the office.',
			'returnCount.sendFailed' => ({required String error}) => 'Couldn\'t send your count: ${error}',
			'returnCount.loadFailed' => ({required String error}) => 'Could not load this route.\n${error}',
			'returnCount.queued.title' => 'Queued',
			'returnCount.queued.message' => 'Your count is saved.\nIt will be sent once you are back online.',
			'returnCount.pending.title' => 'Waiting for the office',
			'returnCount.pending.message' => 'Your count is with the office. They will check it, then the trip can be settled.',
			'returnCount.approved.title' => 'Count approved',
			'returnCount.approved.message' => 'The office approved the count. Nothing more to do.',
			_ => null,
		};
	}
}
