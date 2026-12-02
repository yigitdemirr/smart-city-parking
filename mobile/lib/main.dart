import 'package:flutter/material.dart';

import 'app_state.dart';
import 'screens/admin_screen.dart';
import 'screens/history_screen.dart';
import 'screens/login_screen.dart';
import 'screens/search_screen.dart';
import 'widgets/banners.dart';

void main() => runApp(ParkingApp(app: AppState()));

class ParkingApp extends StatelessWidget {
  const ParkingApp({super.key, required this.app});

  final AppState app;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Smart City Parking',
      theme: ThemeData(colorSchemeSeed: const Color(0xFF0B5FFF), useMaterial3: true),
      home: AnimatedBuilder(
        animation: app,
        builder: (context, _) => app.signedIn ? HomeShell(app: app) : LoginScreen(app: app),
      ),
    );
  }
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.app});

  final AppState app;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    final app = widget.app;
    final pages = <Widget>[
      SearchScreen(app: app, active: _tab == 0),
      HistoryScreen(app: app),
      if (app.isAdmin) AdminScreen(app: app),
    ];
    if (_tab >= pages.length) _tab = 0;
    return Scaffold(
      appBar: AppBar(
        title: Text('Hi, ${app.user?['displayName'] ?? ''}'),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 4),
            child: Chip(
              avatar: Icon(app.online ? Icons.wifi : Icons.wifi_off, size: 16),
              label: Text(app.online ? 'Online' : 'Offline'),
            ),
          ),
          IconButton(onPressed: app.signOut, icon: const Icon(Icons.logout), tooltip: 'Log out'),
        ],
      ),
      body: Column(children: [
        if (!app.online)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: InfoBanner(
              kind: BannerKind.warning,
              title: 'You are offline',
              message: 'Saved data is shown with its time. Holding, paying and cancelling need a connection.',
              actions: [TextButton(onPressed: app.checkConnection, child: const Text('Retry connection'))],
            ),
          ),
        Expanded(child: IndexedStack(index: _tab, children: pages)),
      ]),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: [
          const NavigationDestination(icon: Icon(Icons.search), label: 'Find parking'),
          const NavigationDestination(icon: Icon(Icons.history), label: 'Reservations'),
          if (app.isAdmin) const NavigationDestination(icon: Icon(Icons.admin_panel_settings), label: 'Admin'),
        ],
      ),
    );
  }
}
