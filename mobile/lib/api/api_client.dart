import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import '../config.dart';

/// The service ANSWERED with an error (validation, auth, conflict...).
/// For a data-changing request this means: NOT executed (or a stored rejection).
class ApiException implements Exception {
  ApiException(this.status, this.code, this.message, [Map<String, dynamic>? details])
      : details = details ?? const {};

  factory ApiException.fromBody(int status, Map<String, dynamic> body) {
    final err = body['error'];
    if (err is Map<String, dynamic>) {
      return ApiException(
        status,
        (err['code'] ?? 'HTTP_$status').toString(),
        (err['message'] ?? 'Server error ($status).').toString(),
        err['details'] is Map<String, dynamic> ? err['details'] as Map<String, dynamic> : null,
      );
    }
    return ApiException(status, 'HTTP_$status', 'Server error ($status).');
  }

  final int status;
  final String code;
  final String message;
  final Map<String, dynamic> details;

  /// Field messages from 422 VALIDATION_ERROR / 409 EMAIL_TAKEN.
  Map<String, String> get fieldErrors {
    final fields = details['fields'];
    if (fields is Map) {
      return fields.map((k, v) => MapEntry(k.toString(), v.toString()));
    }
    return const {};
  }

  @override
  String toString() => message;
}

/// NO answer from the service (offline, server down, timeout).
/// For a data-changing request the outcome is UNKNOWN (M1 6.4).
class NetworkException implements Exception {
  NetworkException({this.timedOut = false});

  final bool timedOut;

  String get message => timedOut
      ? 'The server did not answer in time.'
      : 'No connection to the server. Check your network.';

  @override
  String toString() => message;
}

class ApiResult {
  ApiResult(this.status, this.body, {this.replayed = false});

  final int status;
  final Map<String, dynamic> body;

  /// true if the server answered from its stored operation (Idempotent-Replay).
  final bool replayed;
}

class ApiClient {
  ApiClient({String? baseUrl, http.Client? client})
      : baseUrl = (baseUrl ?? apiBaseUrl).replaceAll(RegExp(r'/+$'), ''),
        _http = client ?? http.Client();

  final String baseUrl;
  final http.Client _http;

  /// JWT from /auth/login (kept in memory only).
  String? token;

  /// Called after every request: true = the server answered, false = no answer.
  void Function(bool online)? onReachability;

  /// Safe reads (search, spaces, history, operation status): retried at most
  /// twice after 1 s and 3 s (N5, NS-07).
  Future<Map<String, dynamic>> getJson(String path, {Map<String, String>? query, bool retry = true}) async {
    var attempt = 0;
    while (true) {
      try {
        final r = await _send('GET', path, query: query, timeout: readTimeout);
        return r.body;
      } on NetworkException {
        if (!retry || attempt >= readRetryDelays.length) rethrow;
        await Future<void>.delayed(readRetryDelays[attempt]);
        attempt++;
      }
    }
  }

  /// Actions requiring server confirmation: never retried automatically here;
  /// recovery goes through OperationRunner (same operationId).
  Future<ApiResult> send(String method, String path, {Object? body, String? operationId}) {
    return _send(method, path, body: body, operationId: operationId, timeout: actionTimeout);
  }

  Future<ApiResult> _send(
    String method,
    String path, {
    Map<String, String>? query,
    Object? body,
    String? operationId,
    required Duration timeout,
  }) async {
    var uri = Uri.parse('$baseUrl$path');
    if (query != null && query.isNotEmpty) {
      uri = uri.replace(queryParameters: query);
    }
    final headers = <String, String>{'Accept': 'application/json'};
    if (body != null) headers['Content-Type'] = 'application/json';
    if (token != null) headers['Authorization'] = 'Bearer $token';
    if (operationId != null) headers['Idempotency-Key'] = operationId;
    final encoded = body == null ? null : jsonEncode(body);

    http.Response resp;
    try {
      final Future<http.Response> future;
      switch (method) {
        case 'GET':
          future = _http.get(uri, headers: headers);
          break;
        case 'POST':
          future = _http.post(uri, headers: headers, body: encoded);
          break;
        case 'PATCH':
          future = _http.patch(uri, headers: headers, body: encoded);
          break;
        default:
          throw ArgumentError('Unsupported method $method');
      }
      resp = await future.timeout(timeout);
    } on TimeoutException {
      onReachability?.call(false);
      throw NetworkException(timedOut: true);
    } on IOException {
      onReachability?.call(false);
      throw NetworkException();
    } on http.ClientException {
      onReachability?.call(false);
      throw NetworkException();
    }
    onReachability?.call(true);

    Map<String, dynamic> data = const {};
    if (resp.bodyBytes.isNotEmpty) {
      try {
        final decoded = jsonDecode(utf8.decode(resp.bodyBytes));
        if (decoded is Map<String, dynamic>) data = decoded;
      } on FormatException {
        data = const {};
      }
    }
    if (resp.statusCode >= 200 && resp.statusCode < 300) {
      return ApiResult(resp.statusCode, data, replayed: resp.headers['idempotent-replay'] == 'true');
    }
    throw ApiException.fromBody(resp.statusCode, data);
  }
}
