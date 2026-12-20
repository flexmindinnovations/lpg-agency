import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:api_client/api_client.dart';
import 'package:dio/dio.dart';
import 'package:drift/native.dart';
import 'package:drift/drift.dart' as drift;
import 'package:flutter_test/flutter_test.dart';
import 'package:local_storage/local_storage.dart';
import 'package:sync_engine/sync_engine.dart';

class FakeAdapter implements HttpClientAdapter {
  int responseStatus = 200;
  String responseData = '{}';
  final List<RequestOptions> requests = [];

  RequestOptions? get lastRequest => requests.isEmpty ? null : requests.last;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<List<int>>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    return ResponseBody.fromString(
      responseData,
      responseStatus,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

class FakeConnectivityMonitor implements ConnectivityMonitor {
  final _controller = StreamController<bool>.broadcast();
  bool online = true;

  void emit(bool value) {
    online = value;
    _controller.add(value);
  }

  @override
  Stream<bool> get onConnectivityChanged => _controller.stream;

  @override
  Future<bool> get isOnline async => online;

  Future<void> dispose() => _controller.close();
}

String _departPayload(String orderId) =>
    jsonEncode({'path': '/api/v1/orders/$orderId/depart', 'body': null});

void main() {
  late AppDatabase db;
  late ApiClient apiClient;
  late SyncCoordinator coordinator;
  late FakeAdapter fakeAdapter;
  String? owner = 'driver-1';

  setUp(() {
    owner = 'driver-1';
    db = AppDatabase(NativeDatabase.memory());
    fakeAdapter = FakeAdapter();
    apiClient = ApiClient(baseUrl: 'http://localhost');
    apiClient.dio.httpClientAdapter = fakeAdapter;
    coordinator = SyncCoordinator(
      database: db,
      apiClient: apiClient,
      currentOwner: () => owner,
    );
  });

  tearDown(() async {
    coordinator.stop();
    await coordinator.whenIdle();
    await db.close();
  });

  /// Waits for the sync pass an enqueue started (no fixed sleep).
  Future<void> settle() => coordinator.whenIdle();

  Future<SyncOperation> onlyOp() async =>
      (await db.select(db.syncOperations).get()).single;

  test(
    'a driver op syncs to the structured path with the idempotency key',
    () async {
      fakeAdapter.responseStatus = 200;

      await coordinator.enqueueOperation(
        'order_depart',
        _departPayload('order-1'),
      );
      await settle();

      expect(fakeAdapter.lastRequest?.path, '/api/v1/orders/order-1/depart');
      expect(fakeAdapter.lastRequest?.headers['Idempotency-Key'], isNotNull);
      expect((await onlyOp()).status, 'synced');
    },
  );

  test('route_confirm_load routes to the structured path', () async {
    fakeAdapter.responseStatus = 200;
    await coordinator.enqueueOperation(
      'route_confirm_load',
      jsonEncode({
        'path': '/api/v1/routes/r1/confirm-load',
        'body': null,
        'aggregateId': 'r1',
      }),
    );
    await settle();

    expect(fakeAdapter.lastRequest?.path, '/api/v1/routes/r1/confirm-load');
    expect((await onlyOp()).status, 'synced');
  });

  test('route_return_count routes to the structured path', () async {
    fakeAdapter.responseStatus = 201;
    await coordinator.enqueueOperation(
      'route_return_count',
      jsonEncode({
        'path': '/api/v1/routes/r1/return-count',
        'body': {'lines': <Object>[]},
        'aggregateId': 'r1',
      }),
    );
    await settle();

    expect(fakeAdapter.lastRequest?.path, '/api/v1/routes/r1/return-count');
    expect((await onlyOp()).status, 'synced');
  });

  test('the same idempotency key is sent on every attempt', () async {
    fakeAdapter.responseStatus = 500;
    await coordinator.enqueueOperation(
      'order_depart',
      _departPayload('order-1'),
    );
    await settle();

    fakeAdapter.responseStatus = 200;
    await coordinator.retryOperation((await onlyOp()).id);
    await settle();

    final keys = fakeAdapter.requests
        .map((r) => r.headers['Idempotency-Key'])
        .toSet();
    expect(keys, hasLength(1));
    expect((await onlyOp()).status, 'synced');
  });

  test('order_gas still routes to POST /api/v1/orders', () async {
    fakeAdapter.responseStatus = 201;
    await coordinator.enqueueOperation(
      'order_gas',
      jsonEncode({
        'customer_id': 'c1',
        'lines': [
          {'cylinder_type_id': 'cyl', 'quantity': 1},
        ],
      }),
    );
    await settle();

    expect(fakeAdapter.lastRequest?.path, '/api/v1/orders');
    expect((await onlyOp()).status, 'synced');
  });

  test('whenIdle waits for the pass an enqueue started, and is instant when '
      'nothing is running', () async {
    await coordinator.whenIdle(); // nothing running: returns at once

    fakeAdapter.responseStatus = 200;
    await coordinator.enqueueOperation(
      'order_depart',
      _departPayload('order-1'),
    );
    // enqueueOperation does not wait for the send; whenIdle does.
    await coordinator.whenIdle();

    expect((await onlyOp()).status, 'synced');
  });

  test('a 409 stale transition is marked conflict', () async {
    fakeAdapter
      ..responseStatus = 409
      ..responseData = '{"error_code": "CONFLICT"}';

    await coordinator.enqueueOperation(
      'order_depart',
      _departPayload('order-1'),
    );
    await settle();

    expect((await onlyOp()).status, 'conflict');
  });

  test(
    'a 409 IDEMPOTENCY_KEY_CONFLICT is marked failed, not conflict',
    () async {
      fakeAdapter
        ..responseStatus = 409
        ..responseData = '{"error_code": "IDEMPOTENCY_KEY_CONFLICT"}';

      await coordinator.enqueueOperation(
        'order_depart',
        _departPayload('order-1'),
      );
      await settle();

      final op = await onlyOp();
      expect(op.status, 'failed');
      expect(op.errorMessage, contains('Idempotency key'));
    },
  );

  group('a phone the agency has not let in', () {
    for (final code in ['DEVICE_PENDING', 'DEVICE_BLOCKED', 'DEVICE_REMOVED']) {
      test('$code keeps the queue untouched and reports the refusal', () async {
        final refusals = <String>[];
        coordinator = SyncCoordinator(
          database: db,
          apiClient: apiClient,
          currentOwner: () => owner,
          onDeviceRefused: refusals.add,
        );
        fakeAdapter
          ..responseStatus = 403
          ..responseData = '{"error_code": "$code"}';

        await coordinator.enqueueOperation(
          'order_depart',
          _departPayload('order-1'),
        );
        await settle();

        final op = await onlyOp();
        expect(op.status, 'pending'); // not failed, not discarded
        expect(op.retryCount, 0);
        expect(op.errorMessage, isNull);
        expect(refusals, [code]);
      });
    }

    test(
      'stops the pass at the first refusal and leaves the rest alone',
      () async {
        coordinator = SyncCoordinator(
          database: db,
          apiClient: apiClient,
          currentOwner: () => owner,
        );
        fakeAdapter
          ..responseStatus = 403
          ..responseData = '{"error_code": "DEVICE_BLOCKED"}';

        await coordinator.enqueueOperation(
          'order_depart',
          _departPayload('o-1'),
        );
        await settle();
        await coordinator.enqueueOperation(
          'order_depart',
          _departPayload('o-2'),
        );
        await coordinator.enqueueOperation(
          'order_depart',
          _departPayload('o-3'),
        );
        await settle();

        final ops = await db.select(db.syncOperations).get();
        expect(ops.map((o) => o.status), everyElement('pending'));
        expect(ops, hasLength(3));
      },
    );

    test('sends everything once the phone is allowed again', () async {
      fakeAdapter
        ..responseStatus = 403
        ..responseData = '{"error_code": "DEVICE_BLOCKED"}';
      await coordinator.enqueueOperation('order_depart', _departPayload('o-1'));
      await coordinator.enqueueOperation('order_depart', _departPayload('o-2'));
      await settle();
      expect(
        (await db.select(db.syncOperations).get()).map((o) => o.status),
        everyElement('pending'),
      );

      fakeAdapter
        ..responseStatus = 200
        ..responseData = '{}';
      await coordinator.syncNow(ignoreBackoff: true);
      await settle();

      final ops = await db.select(db.syncOperations).get();
      expect(ops.map((o) => o.status), everyElement('synced'));
    });

    test('a plain 403 is still a permanent failure', () async {
      fakeAdapter
        ..responseStatus = 403
        ..responseData = '{"error_code": "PERMISSION_DENIED"}';

      await coordinator.enqueueOperation('order_depart', _departPayload('o-1'));
      await settle();

      expect((await onlyOp()).status, 'failed');
    });
  });

  test('a permanent 4xx (422) is marked failed immediately', () async {
    fakeAdapter
      ..responseStatus = 422
      ..responseData = '{"error_code": "VALIDATION_FAILED"}';

    await coordinator.enqueueOperation(
      'order_depart',
      _departPayload('order-1'),
    );
    await settle();

    final op = await onlyOp();
    expect(op.status, 'failed');
    expect(op.retryCount, 0);
  });

  test('a 500 increments retryCount and stays retryable', () async {
    fakeAdapter.responseStatus = 500;

    await coordinator.enqueueOperation(
      'order_depart',
      _departPayload('order-1'),
    );
    await settle();

    final op = await onlyOp();
    expect(op.status, 'error');
    expect(op.retryCount, 1);
    expect(op.lastAttemptAt, isNotNull);
  });

  test('a 500 becomes failed once retries are exhausted', () async {
    coordinator = SyncCoordinator(
      database: db,
      apiClient: apiClient,
      currentOwner: () => owner,
      maxRetries: 1,
    );
    fakeAdapter.responseStatus = 500;

    await coordinator.enqueueOperation(
      'order_depart',
      _departPayload('order-1'),
    );
    await settle();

    expect((await onlyOp()).status, 'failed');
  });

  test(
    'an errored op inside its backoff window is skipped by syncNow',
    () async {
      fakeAdapter.responseStatus = 500;
      await coordinator.enqueueOperation(
        'order_depart',
        _departPayload('order-1'),
      );
      await settle();
      expect(fakeAdapter.requests, hasLength(1));

      // Immediately re-drain: the op is backing off (5s for retry #1), so no
      // second HTTP call and retryCount is untouched.
      await coordinator.syncNow();
      await settle();
      expect(fakeAdapter.requests, hasLength(1));
      expect((await onlyOp()).retryCount, 1);
    },
  );

  test(
    'an unrecognized op type is marked failed with its type in the message',
    () async {
      await coordinator.enqueueOperation('some_future_op', '{}');
      await settle();

      final op = await onlyOp();
      expect(op.status, 'failed');
      expect(op.errorMessage, contains('some_future_op'));
    },
  );

  test('regained connectivity drains the queue', () async {
    final connectivity = FakeConnectivityMonitor();
    addTearDown(connectivity.dispose);
    coordinator = SyncCoordinator(
      database: db,
      apiClient: apiClient,
      currentOwner: () => owner,
      connectivity: connectivity,
      pollInterval: const Duration(hours: 1),
    );

    fakeAdapter.responseStatus = 500;
    await coordinator.enqueueOperation(
      'order_depart',
      _departPayload('order-1'),
    );
    await settle();
    expect((await onlyOp()).status, 'error');

    coordinator.start();
    fakeAdapter.responseStatus = 200;
    connectivity.emit(true);
    await settle();

    expect((await onlyOp()).status, 'synced');
  });

  test('watchPendingCount / watchIssues / discardOperation', () async {
    fakeAdapter
      ..responseStatus = 409
      ..responseData = '{"error_code": "CONFLICT"}';
    await coordinator.enqueueOperation('order_depart', _departPayload('a'));
    await settle();

    fakeAdapter.responseStatus = 500;
    await coordinator.enqueueOperation('order_depart', _departPayload('b'));
    await settle();

    expect(
      await coordinator.watchPendingCount().first,
      1,
    ); // just the errored one
    expect((await coordinator.watchActive().first).map((o) => o.status), [
      'error',
    ]);
    final issues = await coordinator.watchIssues().first;
    expect(issues.map((o) => o.status), contains('conflict'));

    await coordinator.discardOperation(issues.first.id);
    expect((await coordinator.watchIssues().first), hasLength(0));
  });

  group('order_deliver', () {
    late _DeliverAdapter deliverAdapter;
    late _FakeMediaStore mediaStore;

    setUp(() {
      deliverAdapter = _DeliverAdapter();
      apiClient.dio.httpClientAdapter = deliverAdapter;
      mediaStore = _FakeMediaStore()
        ..files['pod/x/sig.png'] = [1, 2]
        ..files['pod/x/photo.jpg'] = [3, 4];
      coordinator = SyncCoordinator(
        database: db,
        apiClient: apiClient,
        currentOwner: () => owner,
        mediaStore: mediaStore,
      );
    });

    String payload() => jsonEncode({
      'path': '/api/v1/orders/o1/deliver',
      'uploadPath': '/api/v1/orders/o1/pod-attachments',
      'aggregateId': 'o1',
      'media': [
        {
          'field': 'signature',
          'key': 'pod/x/sig.png',
          'filename': 'sig.png',
          'contentType': 'image/png',
          'blobRef': null,
        },
        {
          'field': 'photo',
          'key': 'pod/x/photo.jpg',
          'filename': 'photo.jpg',
          'contentType': 'image/jpeg',
          'blobRef': null,
        },
      ],
      'body': {
        'lines': <dynamic>[],
        'otp_code': '123456',
        'proof_of_delivery': {'gps_lat': 1, 'gps_lng': 2},
      },
    });

    test('discarding a delivery deletes its photo and signature', () async {
      deliverAdapter.failUploadsAfter = 0; // offline: it stays queued
      await coordinator.enqueueOperation('order_deliver', payload());
      await settle();
      expect(mediaStore.files, isNotEmpty);

      await coordinator.discardOperation((await onlyOp()).id);

      expect(mediaStore.files, isEmpty);
      expect(await db.select(db.syncOperations).get(), isEmpty);
    });

    group('purgeOrphanedMedia', () {
      test('removes old files no queued delivery refers to, keeps the '
          'rest', () async {
        deliverAdapter.failUploadsAfter = 0;
        await coordinator.enqueueOperation('order_deliver', payload());
        await settle();
        // An old orphan, and a fresh file whose delivery is not queued yet.
        mediaStore.files['pod/old/signature.png'] = [9];
        mediaStore.modified['pod/old/signature.png'] = DateTime.now().subtract(
          const Duration(days: 2),
        );
        mediaStore.files['pod/new/photo.jpg'] = [8];

        final removed = await coordinator.purgeOrphanedMedia();

        expect(removed, 1);
        expect(
          mediaStore.files.keys,
          containsAll([
            'pod/x/sig.png', // still queued
            'pod/x/photo.jpg',
            'pod/new/photo.jpg', // too new to judge
          ]),
        );
        expect(mediaStore.files.keys, isNot(contains('pod/old/signature.png')));
      });

      test('without a media store there is nothing to do', () async {
        final plain = SyncCoordinator(
          database: db,
          apiClient: apiClient,
          currentOwner: () => owner,
        );
        expect(await plain.purgeOrphanedMedia(), 0);
      });
    });

    test(
      'uploads both media, folds the blob refs into deliver, cleans up',
      () async {
        await coordinator.enqueueOperation('order_deliver', payload());
        await settle();

        expect(deliverAdapter.calls, [
          '/api/v1/orders/o1/pod-attachments',
          '/api/v1/orders/o1/pod-attachments',
          '/api/v1/orders/o1/deliver',
        ]);
        final pod =
            deliverAdapter.deliverBody!['proof_of_delivery']
                as Map<String, dynamic>;
        expect(pod['signature_blob_ref'], 'blob-1');
        expect(pod['photo_blob_ref'], 'blob-2');
        expect(mediaStore.files, isEmpty); // deleted on success
        expect((await onlyOp()).status, 'synced');
      },
    );

    test(
      'resumes from the failed upload — media 1 is not re-uploaded',
      () async {
        deliverAdapter.failUploadsAfter = 1; // first upload ok, second throws
        await coordinator.enqueueOperation('order_deliver', payload());
        await settle();
        expect((await onlyOp()).status, 'error');

        deliverAdapter.failUploadsAfter = null;
        await coordinator.retryOperation((await onlyOp()).id);
        await settle();

        expect((await onlyOp()).status, 'synced');
        // Exactly two *successful* uploads across both attempts — media 1's
        // stored blobRef meant it was skipped on the retry, not re-sent.
        expect(
          deliverAdapter.calls.where((c) => c.endsWith('/pod-attachments')),
          hasLength(2),
        );
      },
    );
  });

  group('pruning old sent operations', () {
    final longAgo = DateTime.now().subtract(const Duration(days: 30));
    final yesterday = DateTime.now().subtract(const Duration(days: 1));

    Future<void> insert(
      String id,
      String status, {
      DateTime? createdAt,
      DateTime? attemptedAt,
    }) => db
        .into(db.syncOperations)
        .insert(
          SyncOperationsCompanion.insert(
            id: id,
            type: 'order_depart',
            payload: '{"customer": "Asha Patil"}',
            idempotencyKey: 'key-$id',
            status: drift.Value(status),
            createdAt: drift.Value(createdAt ?? longAgo),
            lastAttemptAt: drift.Value(attemptedAt),
            ownerId: const drift.Value('driver-1'),
          ),
        );

    Future<Set<String>> ids() async => {
      for (final op in await db.select(db.syncOperations).get()) op.id,
    };

    test(
      'deletes operations sent more than a week ago, keeps recent ones',
      () async {
        await insert('old', 'synced', attemptedAt: longAgo);
        await insert('recent', 'synced', attemptedAt: yesterday);

        final removed = await coordinator.pruneSyncedOperations();

        expect(removed, 1);
        expect(await ids(), {'recent'});
      },
    );

    test('never touches unsent work, however old', () async {
      for (final status in [
        'pending',
        'error',
        'syncing',
        'failed',
        'conflict',
      ]) {
        await insert(status, status, attemptedAt: longAgo);
      }

      final removed = await coordinator.pruneSyncedOperations();

      expect(removed, 0);
      expect(await ids(), {
        'pending',
        'error',
        'syncing',
        'failed',
        'conflict',
      });
    });

    test(
      'a sent row with no attempt time is judged by when it was created',
      () async {
        await insert('old-no-attempt', 'synced', createdAt: longAgo);
        await insert('new-no-attempt', 'synced', createdAt: yesterday);

        await coordinator.pruneSyncedOperations();

        expect(await ids(), {'new-no-attempt'});
      },
    );

    test('the retention is adjustable', () async {
      await insert(
        'two-days',
        'synced',
        attemptedAt: DateTime.now().subtract(const Duration(days: 2)),
      );

      expect(
        await coordinator.pruneSyncedOperations(
          olderThan: const Duration(days: 3),
        ),
        0,
      );
      expect(
        await coordinator.pruneSyncedOperations(
          olderThan: const Duration(days: 1),
        ),
        1,
      );
    });

    test(
      'a normal sync pass tidies up, without touching what it just sent',
      () async {
        await insert('old', 'synced', attemptedAt: longAgo);
        fakeAdapter.responseStatus = 200;

        await coordinator.enqueueOperation(
          'order_depart',
          _departPayload('o1'),
        );
        await settle();

        final remaining = await db.select(db.syncOperations).get();
        expect(remaining.map((o) => o.id), isNot(contains('old')));
        expect(
          remaining.single.status,
          'synced',
          reason: 'just sent, kept a week',
        );
      },
    );

    test('starting the coordinator tidies up too', () async {
      await insert('old', 'synced', attemptedAt: longAgo);

      coordinator.start();
      await settle();

      expect(await ids(), isEmpty);
    });
  });

  group('pruning old failed operations', () {
    final longAgo = DateTime.now().subtract(const Duration(days: 90));
    final tenDaysAgo = DateTime.now().subtract(const Duration(days: 10));

    Future<void> insert(
      String id,
      String status, {
      DateTime? createdAt,
      DateTime? attemptedAt,
      String payload = '{}',
    }) => db
        .into(db.syncOperations)
        .insert(
          SyncOperationsCompanion.insert(
            id: id,
            type: 'order_deliver',
            payload: payload,
            idempotencyKey: 'key-$id',
            status: drift.Value(status),
            createdAt: drift.Value(createdAt ?? longAgo),
            lastAttemptAt: drift.Value(attemptedAt),
            ownerId: const drift.Value('driver-1'),
          ),
        );

    Future<Set<String>> ids() async => {
      for (final op in await db.select(db.syncOperations).get()) op.id,
    };

    test(
      'deletes failed operations untouched for a month, keeps newer',
      () async {
        await insert('old', 'failed', attemptedAt: longAgo);
        await insert('recent', 'failed', attemptedAt: tenDaysAgo);

        final removed = await coordinator.pruneFailedOperations();

        expect(removed, 1);
        expect(await ids(), {'recent'});
      },
    );

    test('leaves conflicts and every waiting or retrying row alone', () async {
      for (final status in [
        'conflict',
        'pending',
        'error',
        'syncing',
        'synced',
      ]) {
        await insert(status, status, attemptedAt: longAgo);
      }

      final removed = await coordinator.pruneFailedOperations();

      expect(removed, 0);
      expect(await ids(), {
        'conflict',
        'pending',
        'error',
        'syncing',
        'synced',
      });
    });

    test(
      'a failed row with no attempt time is judged by when it was created',
      () async {
        await insert('old-no-attempt', 'failed', createdAt: longAgo);
        await insert('new-no-attempt', 'failed', createdAt: tenDaysAgo);

        await coordinator.pruneFailedOperations();

        expect(await ids(), {'new-no-attempt'});
      },
    );

    test('the retention is adjustable', () async {
      await insert('ten-days', 'failed', attemptedAt: tenDaysAgo);

      expect(
        await coordinator.pruneFailedOperations(
          olderThan: const Duration(days: 20),
        ),
        0,
      );
      expect(
        await coordinator.pruneFailedOperations(
          olderThan: const Duration(days: 5),
        ),
        1,
      );
    });

    test(
      'its photo and signature are deleted with it, a newer one\'s are not',
      () async {
        final store = _FakeMediaStore()
          ..files['pod/old/signature.png'] = [1]
          ..files['pod/old/delivery.jpg'] = [2]
          ..files['pod/new/signature.png'] = [3];
        coordinator = SyncCoordinator(
          database: db,
          apiClient: apiClient,
          currentOwner: () => owner,
          mediaStore: store,
        );
        String payload(String id) => jsonEncode({
          'media': [
            {'key': 'pod/$id/signature.png'},
            if (id == 'old') {'key': 'pod/old/delivery.jpg'},
          ],
        });
        await insert(
          'old',
          'failed',
          attemptedAt: longAgo,
          payload: payload('old'),
        );
        await insert(
          'new',
          'failed',
          attemptedAt: tenDaysAgo,
          payload: payload('new'),
        );

        await coordinator.pruneFailedOperations();

        expect(store.files.keys, ['pod/new/signature.png']);
      },
    );

    test('starting the coordinator prunes them too', () async {
      await insert('old', 'failed', attemptedAt: longAgo);

      coordinator.start();
      await settle();

      expect(await ids(), isEmpty);
    });
  });

  group('pruning old conflicted operations', () {
    final longAgo = DateTime.now().subtract(const Duration(days: 90));
    final tenDaysAgo = DateTime.now().subtract(const Duration(days: 10));

    Future<void> insert(
      String id,
      String status, {
      DateTime? createdAt,
      DateTime? attemptedAt,
      String payload = '{}',
    }) => db
        .into(db.syncOperations)
        .insert(
          SyncOperationsCompanion.insert(
            id: id,
            type: 'order_deliver',
            payload: payload,
            idempotencyKey: 'key-$id',
            status: drift.Value(status),
            createdAt: drift.Value(createdAt ?? longAgo),
            lastAttemptAt: drift.Value(attemptedAt),
            ownerId: const drift.Value('driver-1'),
          ),
        );

    Future<Set<String>> ids() async => {
      for (final op in await db.select(db.syncOperations).get()) op.id,
    };

    test('deletes conflicts untouched for a month, keeps newer ones', () async {
      await insert('old', 'conflict', attemptedAt: longAgo);
      await insert('recent', 'conflict', attemptedAt: tenDaysAgo);

      final removed = await coordinator.pruneConflictedOperations();

      expect(removed, 1);
      expect(await ids(), {'recent'});
    });

    test('leaves failed, waiting and retrying rows alone', () async {
      for (final status in [
        'failed',
        'pending',
        'error',
        'syncing',
        'synced',
      ]) {
        await insert(status, status, attemptedAt: longAgo);
      }

      final removed = await coordinator.pruneConflictedOperations();

      expect(removed, 0);
      expect(await ids(), {'failed', 'pending', 'error', 'syncing', 'synced'});
    });

    test(
      'a conflict with no attempt time is judged by when it was created',
      () async {
        await insert('old-no-attempt', 'conflict', createdAt: longAgo);
        await insert('new-no-attempt', 'conflict', createdAt: tenDaysAgo);

        await coordinator.pruneConflictedOperations();

        expect(await ids(), {'new-no-attempt'});
      },
    );

    test('the retention is adjustable', () async {
      await insert('ten-days', 'conflict', attemptedAt: tenDaysAgo);

      expect(
        await coordinator.pruneConflictedOperations(
          olderThan: const Duration(days: 20),
        ),
        0,
      );
      expect(
        await coordinator.pruneConflictedOperations(
          olderThan: const Duration(days: 5),
        ),
        1,
      );
    });

    test(
      'its photo and signature are deleted with it, a newer one\'s are not',
      () async {
        final store = _FakeMediaStore()
          ..files['pod/old/signature.png'] = [1]
          ..files['pod/new/signature.png'] = [3];
        coordinator = SyncCoordinator(
          database: db,
          apiClient: apiClient,
          currentOwner: () => owner,
          mediaStore: store,
        );
        String payload(String id) => jsonEncode({
          'media': [
            {'key': 'pod/$id/signature.png'},
          ],
        });
        await insert(
          'old',
          'conflict',
          attemptedAt: longAgo,
          payload: payload('old'),
        );
        await insert(
          'new',
          'conflict',
          attemptedAt: tenDaysAgo,
          payload: payload('new'),
        );

        await coordinator.pruneConflictedOperations();

        expect(store.files.keys, ['pod/new/signature.png']);
      },
    );

    test(
      'a real 409 ends up as a conflict that a later prune removes',
      () async {
        fakeAdapter.responseStatus = 409;
        await coordinator.enqueueOperation(
          'order_depart',
          _departPayload('o1'),
        );
        await settle();
        expect((await onlyOp()).status, 'conflict');

        // Fresh conflict: kept. Move the cutoff past it (a negative window
        // stands in for time passing; times are stored to the whole second,
        // so "older than now" would be flaky): removed.
        expect(await coordinator.pruneConflictedOperations(), 0);
        expect(
          await coordinator.pruneConflictedOperations(
            olderThan: const Duration(seconds: -5),
          ),
          1,
        );
      },
    );

    test('starting the coordinator prunes them too', () async {
      await insert('old', 'conflict', attemptedAt: longAgo);

      coordinator.start();
      await settle();

      expect(await ids(), isEmpty);
    });
  });

  group('whose queue it is', () {
    Future<List<SyncOperation>> all() => db.select(db.syncOperations).get();

    test('an operation is stamped with the user who queued it', () async {
      fakeAdapter.responseStatus = 500;
      await coordinator.enqueueOperation('order_depart', _departPayload('o1'));
      await settle();

      expect((await onlyOp()).ownerId, 'driver-1');
    });

    test('another user\'s unsent operation is never sent under a different '
        'session, and is not lost', () async {
      fakeAdapter.responseStatus = 500; // driver-1 is offline; it stays queued
      await coordinator.enqueueOperation('order_depart', _departPayload('o1'));
      await settle();
      final sentBefore = fakeAdapter.requests.length;

      owner = 'driver-2'; // a different driver signs in on the same phone
      fakeAdapter.responseStatus = 200;
      await coordinator.syncNow(ignoreBackoff: true);

      expect(
        fakeAdapter.requests.length,
        sentBefore,
        reason: 'driver-2\'s session must not send driver-1\'s delivery',
      );
      final op = await onlyOp();
      expect(op.ownerId, 'driver-1');
      expect(op.status, isNot('synced'));
    });

    test('the owner\'s operation resumes when they sign in again', () async {
      fakeAdapter.responseStatus = 500;
      await coordinator.enqueueOperation('order_depart', _departPayload('o1'));
      await settle();

      owner = 'driver-2';
      await coordinator.syncNow(ignoreBackoff: true);
      owner = 'driver-1';
      fakeAdapter.responseStatus = 200;
      await coordinator.syncNow(ignoreBackoff: true);

      expect((await onlyOp()).status, 'synced');
    });

    test('nothing is sent while nobody is signed in', () async {
      fakeAdapter.responseStatus = 500;
      await coordinator.enqueueOperation('order_depart', _departPayload('o1'));
      await settle();
      final sentBefore = fakeAdapter.requests.length;

      owner = null;
      fakeAdapter.responseStatus = 200;
      await coordinator.syncNow(ignoreBackoff: true);

      expect(fakeAdapter.requests.length, sentBefore);
    });

    test('the count, the active list and the issues list show only the '
        'signed-in user\'s operations', () async {
      fakeAdapter.responseStatus = 500;
      await coordinator.enqueueOperation('order_depart', _departPayload('o1'));
      await settle();

      owner = 'driver-2';
      expect(await coordinator.watchPendingCount().first, 0);
      expect(await coordinator.watchActive().first, isEmpty);
      expect(await coordinator.watchIssues().first, isEmpty);

      owner = 'driver-1';
      expect(await coordinator.watchPendingCount().first, 1);
      expect(await coordinator.watchActive().first, hasLength(1));
    });

    test('operations queued before owners existed go to the first user to '
        'sign in', () async {
      await db
          .into(db.syncOperations)
          .insert(
            SyncOperationsCompanion.insert(
              id: 'legacy',
              type: 'order_depart',
              payload: _departPayload('o9'),
              idempotencyKey: 'legacy-key',
            ),
          );
      fakeAdapter.responseStatus = 200;

      await coordinator.syncNow(ignoreBackoff: true);

      final op = (await all()).single;
      expect(op.ownerId, 'driver-1');
      expect(op.status, 'synced');
    });
  });
}

class _FakeMediaStore implements MediaStore {
  final files = <String, List<int>>{};
  final modified = <String, DateTime>{};

  @override
  Future<void> write(String key, List<int> bytes) async {
    files[key] = bytes;
    modified[key] = DateTime.now();
  }

  @override
  Future<List<StoredMedia>> list() async => [
    for (final k in files.keys) StoredMedia(k, modified[k] ?? DateTime.now()),
  ];

  @override
  Future<Uint8List> read(String key) async => Uint8List.fromList(files[key]!);

  @override
  Future<void> delete(String key) async => files.remove(key);

  @override
  Future<bool> exists(String key) async => files.containsKey(key);
}

class _DeliverAdapter implements HttpClientAdapter {
  final calls = <String>[];
  Map<String, dynamic>? deliverBody;
  int uploadCount = 0;
  int? failUploadsAfter;

  @override
  Future<ResponseBody> fetch(RequestOptions options, _, _) async {
    if (options.path.endsWith('/pod-attachments')) {
      uploadCount++;
      if (failUploadsAfter != null && uploadCount > failUploadsAfter!) {
        throw DioException.connectionError(
          requestOptions: options,
          reason: 'drop',
        );
      }
      calls.add(options.path);
      return _body({'blob_ref': 'blob-$uploadCount'}, 201);
    }
    calls.add(options.path);
    deliverBody = options.data as Map<String, dynamic>;
    return _body({'order': <String, dynamic>{}}, 200);
  }

  ResponseBody _body(Object json, int status) => ResponseBody.fromString(
    jsonEncode(json),
    status,
    headers: {
      Headers.contentTypeHeader: [Headers.jsonContentType],
    },
  );

  @override
  void close({bool force = false}) {}
}
