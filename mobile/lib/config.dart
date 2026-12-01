/// Address of the web service, set at build time:
///   flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1      (Android emulator)
///   flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000/api/v1  (phone on the same Wi-Fi)
const String apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://10.0.2.2:8000/api/v1',
);

/// Client timeouts from M1 (N1): reads 8 s, actions 10 s.
const Duration readTimeout = Duration(seconds: 8);
const Duration actionTimeout = Duration(seconds: 10);

/// Read retries (N5, NS-07): at most 2, after 1 s and 3 s.
const List<Duration> readRetryDelays = [Duration(seconds: 1), Duration(seconds: 3)];

/// Lists older than this are labelled "may be out of date" (M1 3.3).
const Duration staleAfter = Duration(minutes: 2);

/// Mixed INFORM rule (M1 3.3): new fix after 100 m OR 60 s.
const double informDistanceM = 100;
const Duration informMaxAge = Duration(seconds: 60);
const Duration freshFixTimeout = Duration(seconds: 5);
const double maxUsefulAccuracyM = 100;
