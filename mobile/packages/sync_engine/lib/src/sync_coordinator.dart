// `SyncCoordinator`'s constructor takes `apiClient` (public) and assigns it
// to `_apiClient` (private) — an initializing formal can't do that because
// its named-parameter label is the field name itself, and every real
// caller of this constructor lives outside this library.
// ignore_for_file: prefer_initializing_formals

import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:api_client/api_client.dart';
import 'package:dio/dio.dart';
import 'package:drift/drift.dart' as drift;
import 'package:local_storage/local_storage.dart';
import 'package:uuid/uuid.dart';

import 'connectivity_monitor.dart';
import 'media_store.dart';

/// Statuses a [SyncOperation] can be `error`-retried from vs. the terminal
/// ones the driver has to look at.
const _retryableStatuses = ['pending', 'error'];

/// The driver-app mutation queue: every offline write is a durable, ordered
/// [SyncOperation] with a client-generated idempotency key, drained here
/// against the real backend when connectivity allows.
///
/// **Whose queue it is.** A phone can be used by more than one person, so each
/// operation is stamped with the user who queued it ([currentOwner]) and is
/// sent, counted and listed only while that user is signed in. Someone else's
/// operations stay in the queue (nothing is lost on a forced sign-out) and
/// resume when their owner signs in again; they are never sent under another
/// person's session. With nobody signed in, nothing is sent.
///
/// `_dispatch` hits `_apiClient.dio` directly rather than the `api_client`
/// wrapper classes: those return a `Result`, swallowing the `DioException`
/// (and its status code) into a plain `Failure`, and [_processOperation]
/// needs the real status to tell a 409 conflict from a retryable network
/// error.
class SyncCoordinator {
  SyncCoordinator({
    required AppDatabase database,
    required ApiClient apiClient,
    required String? Function() currentOwner,
    ConnectivityMonitor? connectivity,
    MediaStore? mediaStore,
    Duration pollInterval = const Duration(seconds: 30),
    int maxRetries = 8,
    void Function(String errorCode)? onDeviceRefused,
  }) : _onDeviceRefused = onDeviceRefused,
       _db = database,
       _apiClient = apiClient,
       _currentOwner = currentOwner,
       _connectivity = connectivity,
       _mediaStore = mediaStore,
       _pollInterval = pollInterval,
       _maxRetries = maxRetries;

  final AppDatabase _db;
  final ApiClient _apiClient;

  /// The signed-in user's id, read on every call so it follows sign-ins.
  final String? Function() _currentOwner;
  final ConnectivityMonitor? _connectivity;
  final MediaStore? _mediaStore;
  final Duration _pollInterval;
  final int _maxRetries;

  /// Called when the server refuses this phone (`DEVICE_PENDING`,
  /// `DEVICE_BLOCKED`, `DEVICE_REMOVED`, `DEVICE_REQUIRED`, ADR-071). The queue
  /// is left exactly as it was and sending resumes on the next pass once the
  /// phone is allowed again.
  final void Function(String errorCode)? _onDeviceRefused;
  bool _deviceRefused = false;

  bool _isSyncing = false;

  /// Sync passes and housekeeping runs that have started and not finished.
  final _inFlight = <Future<void>>{};
  DateTime? _lastTidyAt;
  Timer? _syncTimer;
  StreamSubscription<bool>? _connSub;

  /// Starts the background sync loop: a periodic poll (the fallback) plus an
  /// immediate drain whenever connectivity is regained (the common case).
  void start() {
    _syncTimer?.cancel();
    _syncTimer = Timer.periodic(_pollInterval, (_) => syncNow());
    // Best-effort housekeeping; never blocks start-up.
    _track(_tidyUp());

    _connSub?.cancel();
    _connSub = _connectivity?.onConnectivityChanged.listen((online) {
      // A connectivity transition is fresh evidence the network is back, so
      // drain everything now rather than waiting out each op's backoff.
      if (online) syncNow(ignoreBackoff: true);
    });
  }

  /// Stops the background sync loop.
  void stop() {
    _syncTimer?.cancel();
    _syncTimer = null;
    _connSub?.cancel();
    _connSub = null;
  }

  /// Completes when every sync pass and housekeeping run that has started has
  /// finished. [enqueueOperation] starts a pass without waiting for it, so
  /// anything that must not race it (closing the database on shutdown, a test
  /// checking the queue) awaits this first.
  Future<void> whenIdle() async {
    while (_inFlight.isNotEmpty) {
      await Future.wait([
        for (final f in _inFlight.toList()) f.catchError((Object _) {}),
      ]);
    }
  }

  void _track(Future<void> work) {
    _inFlight.add(work);
    work.whenComplete(() => _inFlight.remove(work)).ignore();
  }

  /// Enqueues a new sync operation and immediately attempts to sync.
  Future<void> enqueueOperation(String type, String payload) async {
    final uuid = const Uuid().v4();
    await _db
        .into(_db.syncOperations)
        .insert(
          SyncOperationsCompanion.insert(
            id: uuid,
            type: type,
            payload: payload,
            idempotencyKey: uuid,
            ownerId: drift.Value(_currentOwner()),
          ),
        );
    syncNow();
  }

  /// Manually triggers a synchronization of all pending operations, oldest
  /// first (which preserves per-aggregate ordering). Ops in an `error` state
  /// whose backoff window hasn't elapsed are skipped this pass unless
  /// [ignoreBackoff] is set (a connectivity-regained drain).
  Future<void> syncNow({bool ignoreBackoff = false}) {
    final pass = _syncNow(ignoreBackoff: ignoreBackoff);
    _track(pass);
    return pass;
  }

  Future<void> _syncNow({required bool ignoreBackoff}) async {
    // Nobody signed in: nothing to send, and an operation must never go out
    // under a session that is not its owner's.
    final owner = _currentOwner();
    if (owner == null) return;
    if (_isSyncing) return;
    _isSyncing = true;
    _deviceRefused = false;

    try {
      await _adoptUnownedOperations(owner);
      final ops =
          await (_db.select(_db.syncOperations)
                ..where(
                  (t) =>
                      t.status.isIn(_retryableStatuses) &
                      t.ownerId.equals(owner),
                )
                ..orderBy([(t) => drift.OrderingTerm.asc(t.createdAt)]))
              .get();

      final now = DateTime.now();
      for (final op in ops) {
        if (!ignoreBackoff && _isBackingOff(op, now)) continue;
        await _processOperation(op);
        // The agency has not let this phone in: every later operation would
        // be refused the same way, so stop and leave the rest untouched.
        if (_deviceRefused) break;
      }
    } finally {
      _isSyncing = false;
    }
    if (_tidyDue) _track(_tidyUp());
  }

  /// How often housekeeping may run while the app stays open.
  static const _tidyEvery = Duration(hours: 6);

  bool get _tidyDue =>
      _lastTidyAt == null ||
      DateTime.now().difference(_lastTidyAt!) >= _tidyEvery;

  /// Housekeeping: forget old finished operations and files nothing refers to.
  /// Best-effort: a failure here must never get in the way of sending.
  Future<void> _tidyUp() async {
    _lastTidyAt = DateTime.now();
    try {
      await pruneSyncedOperations();
      await pruneFailedOperations();
      await pruneConflictedOperations();
      await purgeOrphanedMedia();
    } catch (_) {
      // Tried again next time.
    }
  }

  /// Deletes operations that **failed for good** (retries used up, or a
  /// permanent refusal) more than [olderThan] ago, together with their photo
  /// and signature. Returns how many were removed.
  ///
  /// Unlike [pruneSyncedOperations] this throws away work that never reached
  /// the server, so the window is long (30 days by default): it is only for a
  /// failure that nobody retried or discarded in a month. A driver who looks at
  /// the sync screen can still retry or discard any of them before then.
  Future<int> pruneFailedOperations({
    Duration olderThan = const Duration(days: 30),
  }) => _pruneStale('failed', olderThan);

  /// Deletes operations the server **rejected as stale** (a `409`: someone
  /// else, usually the office, had already moved that order on) more than
  /// [olderThan] ago, together with their photo and signature. Returns how many
  /// were removed.
  ///
  /// The server is authoritative for a conflict, so what is thrown away is a
  /// change it already decided against; the driver only ever had to
  /// acknowledge it. The window is still 30 days by default, so a driver who
  /// has not looked at the sync screen in a month is the only one who loses
  /// the note. Waiting, retrying and failed rows are untouched.
  Future<int> pruneConflictedOperations({
    Duration olderThan = const Duration(days: 30),
  }) => _pruneStale('conflict', olderThan);

  /// Deletes operations in [status] whose last attempt (or creation, if none
  /// was recorded) is older than [olderThan], with their media.
  Future<int> _pruneStale(String status, Duration olderThan) async {
    final cutoff = DateTime.now().subtract(olderThan);
    final stale =
        await (_db.select(_db.syncOperations)..where(
              (t) =>
                  t.status.equals(status) &
                  (t.lastAttemptAt.isSmallerThanValue(cutoff) |
                      (t.lastAttemptAt.isNull() &
                          t.createdAt.isSmallerThanValue(cutoff))),
            ))
            .get();
    for (final op in stale) {
      await _deleteMediaOf(op); // nothing else will ever send them
      await (_db.delete(
        _db.syncOperations,
      )..where((t) => t.id.equals(op.id))).go();
    }
    return stale.length;
  }

  /// Deletes operations that were sent successfully more than [olderThan] ago.
  ///
  /// A sent operation is never retried (its idempotency key lives on the
  /// server) and nothing in the apps reads it, but its payload still holds
  /// customer details, so it should not sit on the phone for ever. A week is
  /// kept as a short window for finding out what a driver sent. Operations
  /// that are waiting, retrying, failed or in conflict are **never** touched:
  /// they are unsent work. Returns how many rows were removed.
  Future<int> pruneSyncedOperations({
    Duration olderThan = const Duration(days: 7),
  }) {
    final cutoff = DateTime.now().subtract(olderThan);
    return (_db.delete(_db.syncOperations)..where(
          (t) =>
              t.status.equals('synced') &
              // When it was sent; the creation time for the rare row with no
              // attempt recorded.
              (t.lastAttemptAt.isSmallerThanValue(cutoff) |
                  (t.lastAttemptAt.isNull() &
                      t.createdAt.isSmallerThanValue(cutoff))),
        ))
        .go();
  }

  /// Operations queued before owners existed belong to whoever signs in first
  /// after the upgrade: on a phone with one driver that is their owner, and
  /// leaving them unowned would strand their unsent deliveries.
  Future<void> _adoptUnownedOperations(String owner) async {
    await (_db.update(_db.syncOperations)..where((t) => t.ownerId.isNull()))
        .write(SyncOperationsCompanion(ownerId: drift.Value(owner)));
  }

  /// A `Stream` of the count of the signed-in user's operations still working
  /// through the queue (`pending` / `error` / `syncing`) — drives the shell's
  /// sync badge. The owner is fixed when the stream is created; the apps
  /// rebuild their providers when a session ends (`SessionScope`).
  Stream<int> watchPendingCount() {
    final owner = _currentOwner();
    final count = _db.syncOperations.id.count();
    final query = _db.selectOnly(_db.syncOperations)
      ..addColumns([count])
      ..where(
        _db.syncOperations.status.isIn(['pending', 'error', 'syncing']) &
            _db.syncOperations.ownerId.equalsNullable(owner),
      );
    return query.map((row) => row.read(count) ?? 0).watchSingle();
  }

  /// A `Stream` of the operations still in flight (`pending` / `error` /
  /// `syncing`), oldest first — the app derives its optimistic-overlay set
  /// (which orders/routes have an unsynced mutation) from this.
  Stream<List<SyncOperation>> watchActive() {
    final owner = _currentOwner();
    return (_db.select(_db.syncOperations)
          ..where(
            (t) =>
                t.status.isIn(['pending', 'error', 'syncing']) &
                t.ownerId.equalsNullable(owner),
          )
          ..orderBy([(t) => drift.OrderingTerm.asc(t.createdAt)]))
        .watch();
  }

  /// A `Stream` of the operations that need the driver's attention —
  /// `failed` (retries exhausted or a permanent 4xx) and `conflict` (the
  /// server rejected a stale transition). Newest first.
  Stream<List<SyncOperation>> watchIssues() {
    final owner = _currentOwner();
    return (_db.select(_db.syncOperations)
          ..where(
            (t) =>
                t.status.isIn(['failed', 'conflict']) &
                t.ownerId.equalsNullable(owner),
          )
          ..orderBy([(t) => drift.OrderingTerm.desc(t.createdAt)]))
        .watch();
  }

  /// Puts a `failed` operation back in the queue (the driver tapped
  /// "retry"), clearing its attempt history.
  Future<void> retryOperation(String id) async {
    await (_db.update(_db.syncOperations)..where((t) => t.id.equals(id))).write(
      const SyncOperationsCompanion(
        status: drift.Value('pending'),
        retryCount: drift.Value(0),
        errorMessage: drift.Value(null),
      ),
    );
    syncNow();
  }

  /// Drops an operation from the queue (the driver acknowledged a `conflict`
  /// or gave up on a `failed` one). The server is authoritative, so the
  /// local optimistic state is reconciled separately by invalidating the
  /// affected read providers.
  Future<void> discardOperation(String id) async {
    final op = await (_db.select(
      _db.syncOperations,
    )..where((t) => t.id.equals(id))).getSingleOrNull();
    // Its photo and signature go with it: nothing else will ever send them.
    if (op != null) await _deleteMediaOf(op);
    await (_db.delete(_db.syncOperations)..where((t) => t.id.equals(id))).go();
  }

  /// The media keys a queued operation points at (`order_deliver` carries
  /// `media: [{key, ...}]`); empty for every other operation.
  static List<String> _mediaKeysOf(SyncOperation op) {
    try {
      final decoded = jsonDecode(op.payload);
      if (decoded is! Map || decoded['media'] is! List) return const [];
      return [
        for (final m in decoded['media'] as List)
          if (m is Map && m['key'] is String) m['key'] as String,
      ];
    } catch (_) {
      return const [];
    }
  }

  Future<void> _deleteMediaOf(SyncOperation op) async {
    final store = _mediaStore;
    if (store == null) return;
    for (final key in _mediaKeysOf(op)) {
      await store.delete(key);
    }
  }

  /// Deletes stored photos and signatures that no queued operation refers to
  /// any more (an operation discarded before this existed, a crash between
  /// writing a file and queueing its delivery). Files written within [grace]
  /// are kept: a delivery writes its media a moment before it is queued.
  /// Returns how many files were removed.
  Future<int> purgeOrphanedMedia({
    Duration grace = const Duration(hours: 1),
  }) async {
    final store = _mediaStore;
    if (store == null) return 0;
    final referenced = <String>{
      for (final op in await _db.select(_db.syncOperations).get())
        ..._mediaKeysOf(op),
    };
    final cutoff = DateTime.now().subtract(grace);
    var removed = 0;
    for (final file in await store.list()) {
      if (referenced.contains(file.key)) continue;
      if (file.modified.isAfter(cutoff)) continue;
      await store.delete(file.key);
      removed++;
    }
    return removed;
  }

  bool _isBackingOff(SyncOperation op, DateTime now) {
    if (op.status != 'error' || op.lastAttemptAt == null) return false;
    return now.isBefore(op.lastAttemptAt!.add(_backoff(op.retryCount)));
  }

  /// Capped exponential backoff: 5s, 10s, 20s, … up to 10 minutes.
  Duration _backoff(int retryCount) {
    final seconds = math.min(600, 5 * math.pow(2, math.max(0, retryCount - 1)));
    return Duration(seconds: seconds.toInt());
  }

  Future<void> _processOperation(SyncOperation op) async {
    await _write(
      op.id,
      const SyncOperationsCompanion(status: drift.Value('syncing')),
    );

    try {
      await _dispatch(op);
      await _write(
        op.id,
        SyncOperationsCompanion(
          status: const drift.Value('synced'),
          lastAttemptAt: drift.Value(DateTime.now()),
        ),
      );
    } on DioException catch (e) {
      await _handleDioFailure(op, e);
    } catch (e) {
      // A non-HTTP failure — an unknown op type, a malformed payload. It
      // will never succeed on replay, so surface it rather than retry.
      await _write(
        op.id,
        SyncOperationsCompanion(
          status: const drift.Value('failed'),
          errorMessage: drift.Value(e.toString()),
          lastAttemptAt: drift.Value(DateTime.now()),
        ),
      );
    }
  }

  Future<void> _handleDioFailure(SyncOperation op, DioException e) async {
    final status = e.response?.statusCode;
    final code = _errorCode(e.response?.data);

    if (code != null && code.startsWith('DEVICE_')) {
      // Not a problem with this delivery — the phone itself is not allowed in
      // right now. Put the operation back exactly as it was (not failed, not
      // counted as an attempt) so it goes through once the agency approves or
      // unblocks the phone. Nothing is discarded.
      await _write(
        op.id,
        const SyncOperationsCompanion(
          status: drift.Value('pending'),
          errorMessage: drift.Value(null),
        ),
      );
      _deviceRefused = true;
      _onDeviceRefused?.call(code);
      return;
    }

    if (status == 409 && code == 'IDEMPOTENCY_KEY_CONFLICT') {
      // The same key was replayed with a different body — a client bug, not
      // a network retry. Nothing to do but surface it.
      await _write(
        op.id,
        SyncOperationsCompanion(
          status: const drift.Value('failed'),
          errorMessage: const drift.Value(
            'Idempotency key reused with a different request.',
          ),
          lastAttemptAt: drift.Value(DateTime.now()),
        ),
      );
      return;
    }

    if (status == 409) {
      // A genuinely stale transition — another device or the office already
      // moved this aggregate. The server is authoritative; the driver
      // acknowledges and discards.
      await _write(
        op.id,
        SyncOperationsCompanion(
          status: const drift.Value('conflict'),
          errorMessage: drift.Value(e.response?.data.toString() ?? e.message),
          lastAttemptAt: drift.Value(DateTime.now()),
        ),
      );
      return;
    }

    if (status != null && status >= 400 && status < 500) {
      // A permanent bad request (422 validation, 404, …) — replaying the
      // identical payload will keep failing.
      await _write(
        op.id,
        SyncOperationsCompanion(
          status: const drift.Value('failed'),
          errorMessage: drift.Value('HTTP $status: ${e.message}'),
          lastAttemptAt: drift.Value(DateTime.now()),
        ),
      );
      return;
    }

    // Network error, timeout or 5xx — retryable. Back off, or give up once
    // the attempts are exhausted.
    final attempts = op.retryCount + 1;
    await _write(
      op.id,
      SyncOperationsCompanion(
        status: drift.Value(attempts >= _maxRetries ? 'failed' : 'error'),
        retryCount: drift.Value(attempts),
        errorMessage: drift.Value(e.message ?? 'Network error'),
        lastAttemptAt: drift.Value(DateTime.now()),
      ),
    );
  }

  Future<void> _write(String id, SyncOperationsCompanion values) async {
    await (_db.update(
      _db.syncOperations,
    )..where((t) => t.id.equals(id))).write(values);
  }

  static String? _errorCode(Object? data) {
    if (data is Map && data['error_code'] is String) {
      return data['error_code'] as String;
    }
    return null;
  }

  /// Routes a queued operation to its real backend endpoint by `op.type`.
  ///
  /// `op.idempotencyKey` (persisted per queued operation, unique in
  /// `SyncOperations`) is sent as the `Idempotency-Key` header — a retry
  /// after a dropped connection must replay the *same* key, or the backend
  /// applies it twice.
  ///
  /// Most driver ops carry a `{"path", "body"}` payload so this method stays
  /// a thin router; the payload is built app-side next to the screen that
  /// knows the real request shape. `order_deliver` is the exception — it
  /// carries local media that has to be uploaded first ([_dispatchDeliver]).
  Future<void> _dispatch(SyncOperation op) async {
    final options = Options(headers: {'Idempotency-Key': op.idempotencyKey});

    switch (op.type) {
      case 'order_gas':
        // Customer App order placement — payload is a `CreateOrderRequest`
        // body, posted to the same endpoint `OrderApi.createOrder` uses.
        await _apiClient.dio.post(
          '/api/v1/orders',
          data: jsonDecode(op.payload),
          options: options,
        );
      case 'order_deliver':
        await _dispatchDeliver(op, options);
      case 'order_depart':
      case 'order_failed_delivery':
      case 'order_reschedule':
      case 'cash_handover_declare':
      case 'route_confirm_load':
      case 'route_return_count':
        final decoded = jsonDecode(op.payload) as Map<String, dynamic>;
        await _apiClient.dio.post(
          decoded['path'] as String,
          data: decoded['body'],
          options: options,
        );
      default:
        throw StateError(
          'SyncCoordinator has no route for operation type "${op.type}".',
        );
    }
  }

  /// Proof-of-delivery sync, in order and resumable:
  /// 1. for each media entry without a `blobRef`, upload the local file and
  ///    write the returned `blob_ref` **back onto the op's payload** — a
  ///    mid-sequence failure then resumes from the next file, not the first;
  /// 2. `POST .../deliver` with the collected refs folded into
  ///    `proof_of_delivery` (same `Idempotency-Key`);
  /// 3. on success, delete the local media.
  ///
  /// `media` entries: `{field, key, filename, contentType, blobRef}` where
  /// `field` is `signature` / `photo` (→ `<field>_blob_ref`).
  Future<void> _dispatchDeliver(SyncOperation op, Options options) async {
    final store = _mediaStore;
    if (store == null) {
      throw StateError('order_deliver needs a MediaStore.');
    }

    final decoded = jsonDecode(op.payload) as Map<String, dynamic>;
    final media = (decoded['media'] as List).cast<Map<String, dynamic>>();

    for (final entry in media) {
      if (entry['blobRef'] != null) continue;
      final bytes = await store.read(entry['key'] as String);
      final form = FormData.fromMap({
        'file': MultipartFile.fromBytes(
          bytes,
          filename: entry['filename'] as String,
          contentType: DioMediaType.parse(entry['contentType'] as String),
        ),
      });
      final res = await _apiClient.dio.post<Map<String, dynamic>>(
        decoded['uploadPath'] as String,
        data: form,
        options: options,
      );
      entry['blobRef'] = res.data?['blob_ref'];
      // Persist after *each* upload — a failure on the next one then resumes
      // here, not from the first file.
      await _write(
        op.id,
        SyncOperationsCompanion(payload: drift.Value(jsonEncode(decoded))),
      );
    }

    final body = Map<String, dynamic>.from(decoded['body'] as Map);
    final pod = Map<String, dynamic>.from(body['proof_of_delivery'] as Map);
    for (final entry in media) {
      pod['${entry['field']}_blob_ref'] = entry['blobRef'];
    }
    body['proof_of_delivery'] = pod;

    await _apiClient.dio.post(
      decoded['path'] as String,
      data: body,
      options: options,
    );

    for (final entry in media) {
      await store.delete(entry['key'] as String);
    }
  }
}
