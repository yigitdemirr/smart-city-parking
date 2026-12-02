import 'package:flutter/foundation.dart';

import 'api/api_client.dart';
import 'location/location_service.dart';

/// Read-only data kept for offline display (F13), always with its generatedAt.
/// M2 keeps it in memory; the SQLite cache from M1 is planned for M3.
class CachedRead {
  CachedRead(this.data, this.generatedAt, this.savedAt);

  final Map<String, dynamic> data;
  final DateTime generatedAt;
  final DateTime savedAt;
}

class AppState extends ChangeNotifier {
  AppState({ApiClient? api}) : api = api ?? ApiClient() {
    this.api.onReachability = _setOnline;
  }

  final ApiClient api;
  final LocationService location = LocationService();
  final Map<String, CachedRead> cache = {};

  Map<String, dynamic>? user;
  bool online = true;

  bool get signedIn => user != null;
  bool get isAdmin => user?['role'] == 'ADMIN';

  void _setOnline(bool value) {
    if (online != value) {
      online = value;
      notifyListeners();
    }
  }

  void signedInAs(String token, Map<String, dynamic> u) {
    api.token = token;
    user = u;
    notifyListeners();
  }

  void signOut() {
    api.token = null;
    user = null;
    cache.clear();
    notifyListeners();
  }

  void remember(String key, Map<String, dynamic> data) {
    final value = data['generatedAt'];
    final generated = (value is String ? DateTime.tryParse(value) : null) ?? DateTime.now();
    cache[key] = CachedRead(data, generated, DateTime.now());
  }

  /// Ping /health to find out whether the server is reachable again.
  Future<bool> checkConnection() async {
    try {
      await api.getJson('/health', retry: false);
      return true;
    } on NetworkException {
      return false;
    } on ApiException {
      return true; // the server answered
    }
  }
}
