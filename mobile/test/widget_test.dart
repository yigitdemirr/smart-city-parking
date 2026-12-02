// Replaces the template file that `flutter create` would generate (it refers to
// a non-existent MyApp). Smoke test: the app starts on the login screen.
import 'package:flutter_test/flutter_test.dart';
import 'package:smart_city_parking/app_state.dart';
import 'package:smart_city_parking/main.dart';

void main() {
  testWidgets('app starts on the login screen', (tester) async {
    await tester.pumpWidget(ParkingApp(app: AppState()));
    expect(find.text('Smart City Parking'), findsOneWidget);
    expect(find.text('Log in'), findsWidgets);
  });
}
