# Mobile client (Flutter, Android target)

Screens: Login/Register · Find parking (position + period + radius) · Facility spaces (Hold) ·
Reservation (hold countdown, SIMULATED payment, cancel) · Reservations history · Admin (ADMIN only).

## Run

```bash
cd mobile
flutter create . --platforms=android --project-name smart_city_parking --org pl.lodz.parking   # once: generates android/
git checkout -- android/app/src/main/AndroidManifest.xml test/widget_test.dart   # keep our manifest and test if they were replaced
flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1          # Android emulator
# phone on the same Wi-Fi: --dart-define=API_BASE_URL=http://<laptop-LAN-IP>:8000/api/v1
flutter test
```

## Network behaviour implemented in M2

| Topic | Where |
|---|---|
| Reads retried max 2× (1 s, 3 s); timeouts 8 s reads / 10 s actions | `lib/api/api_client.dart` |
| `ApiException` (server answered) vs `NetworkException` (no answer → outcome unknown) | `lib/api/api_client.dart` |
| operationId created once per intent; unknown outcome → `GET /operations/{id}` with back-off 2,4,8…60 s; 404 → resend with the same id | `lib/operations/operation_runner.dart` |
| Mixed INFORM rule (100 m or 60 s), fresh fix ≤ 5 s, last-known fallback | `lib/location/location_service.dart` |
| Migration of responses: result discarded if the user moved > 100 m | `lib/screens/search_screen.dart`, `geo_fix.dart` |
| Location failure shown + **demo positions** (documented test substitute for GPS) | search screen |
| Offline: banner, actions disabled, last read data shown with its time | `main.dart`, screens |
| "SIMULATED – no real money", hold countdown from server `holdExpiresAt` | `reservation_screen.dart` |

Planned for M3: SQLite cache and persistent pending-operations store (NS-26), fault injection.
