import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:uuid/uuid.dart';

import '../api/api_client.dart';

enum OpPhase { idle, sending, succeeded, rejected, unknown, checking }

/// One data-changing user intent (hold, pay, cancel, admin change).
class PendingOperation {
  PendingOperation({required this.label, required this.method, required this.path, this.body})
      : operationId = const Uuid().v4(),
        createdAt = DateTime.now();

  final String operationId;
  final String label;
  final String method;
  final String path;
  final Map<String, dynamic>? body;
  final DateTime createdAt;
}

/// Executes one intent with a stable operationId and recovers after a lost
/// response (M1 6.4, UC9):
///   * the operationId is created ONCE, before sending, and reused for retries;
///   * no answer -> outcome UNKNOWN (not "failed"): ask GET /operations/{id}
///     with back-off 2, 4, 8 ... 60 s;
///       200 -> use the stored response as if the original answer had arrived,
///       404 -> never executed -> resend with the SAME operationId.
/// While unresolved, the form is locked so a retry cannot change the request.
///
/// M2 keeps the pending operation in memory; persisting it across app restarts
/// (NS-26) is planned for M3.
class OperationRunner extends ChangeNotifier {
  OperationRunner(this.api);

  final ApiClient api;

  OpPhase phase = OpPhase.idle;
  PendingOperation? pending;
  ApiResult? result;
  ApiException? error;
  NetworkException? networkError;
  int _attempt = 0;
  Timer? _timer;
  DateTime? nextCheckAt;
  bool _disposed = false;

  bool get busy => phase == OpPhase.sending || phase == OpPhase.checking;
  bool get unresolved => phase == OpPhase.unknown || phase == OpPhase.checking || phase == OpPhase.sending;

  Future<void> start(String label, String method, String path, {Map<String, dynamic>? body}) async {
    if (unresolved) return; // double tap protection (NS-12)
    pending = PendingOperation(label: label, method: method, path: path, body: body);
    result = null;
    error = null;
    networkError = null;
    _attempt = 0;
    await _send();
  }

  Future<void> _send() async {
    final p = pending;
    if (p == null) return;
    _set(OpPhase.sending);
    try {
      result = await api.send(p.method, p.path, body: p.body, operationId: p.operationId);
      _set(OpPhase.succeeded);
    } on ApiException catch (e) {
      error = e;
      _set(OpPhase.rejected);
    } on NetworkException catch (e) {
      networkError = e;
      _set(OpPhase.unknown);
      _scheduleCheck();
    }
  }

  void _scheduleCheck() {
    _timer?.cancel();
    final seconds = math.min(60, 2 * math.pow(2, _attempt).toInt());
    _attempt++;
    nextCheckAt = DateTime.now().add(Duration(seconds: seconds));
    _timer = Timer(Duration(seconds: seconds), checkNow);
    _notify();
  }

  /// Ask the server whether the pending operation was executed.
  Future<void> checkNow() async {
    final p = pending;
    if (p == null || phase == OpPhase.checking || phase == OpPhase.sending) return;
    _timer?.cancel();
    _set(OpPhase.checking);
    try {
      final op = await api.getJson('/operations/${p.operationId}', retry: false);
      final status = (op['httpStatus'] as num).toInt();
      final response = (op['response'] as Map).cast<String, dynamic>();
      if (status >= 200 && status < 300) {
        result = ApiResult(status, response, replayed: true);
        _set(OpPhase.succeeded);
      } else {
        error = ApiException.fromBody(status, response);
        _set(OpPhase.rejected);
      }
    } on ApiException catch (e) {
      if (e.status == 404) {
        // never executed -> safe to resend with the same operationId
        await _send();
      } else {
        // The server answered, but not about the operation (e.g. 401 after the
        // token expired). Still unknown; stop automatic checks - the user can
        // fix the cause (log in again) and tap "Check now". 5xx: keep checking.
        error = e;
        networkError = null;
        _set(OpPhase.unknown);
        if (e.status >= 500) _scheduleCheck();
      }
    } on NetworkException catch (e) {
      networkError = e;
      _set(OpPhase.unknown);
      _scheduleCheck();
    }
  }

  void reset() {
    _timer?.cancel();
    pending = null;
    result = null;
    error = null;
    networkError = null;
    nextCheckAt = null;
    _set(OpPhase.idle);
  }

  void _set(OpPhase value) {
    phase = value;
    if (value != OpPhase.unknown) nextCheckAt = null;
    _notify();
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}
