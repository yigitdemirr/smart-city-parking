import 'package:flutter/material.dart';

import '../api/api_client.dart';
import '../app_state.dart';
import '../config.dart';
import '../widgets/banners.dart';

/// F1 registration and F2 login. Both need a connection (blocked offline).
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.app});

  final AppState app;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _name = TextEditingController();
  bool _register = false;
  bool _busy = false;
  Object? _error;
  Map<String, String> _fieldErrors = const {};
  bool _registerTimedOut = false;   // a registration request got no answer
  String? _registeredEmail;          // registration confirmed, only login is left

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    _name.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = null;
      _fieldErrors = const {};
    });
    final api = widget.app.api;
    try {
      final email = _email.text.trim();
      if (_register && _registeredEmail != email) {
        try {
          await api.send('POST', '/auth/register', body: {
            'email': email,
            'password': _password.text,
            'displayName': _name.text.trim(),
          });
          _registeredEmail = email; // do not register again if the login below gets no answer
        } on ApiException catch (e) {
          // NS-02: an earlier attempt was committed but its answer was lost
          if (e.code == 'EMAIL_TAKEN' && _registerTimedOut) {
            setState(() => _register = false);
          }
          rethrow;
        } on NetworkException {
          _registerTimedOut = true;
          rethrow;
        }
      }
      final r = await api.send('POST', '/auth/login', body: {'email': _email.text.trim(), 'password': _password.text});
      _registerTimedOut = false;
      _registeredEmail = null;
      widget.app.signedInAs(r.body['accessToken'] as String, (r.body['user'] as Map).cast<String, dynamic>());
    } on ApiException catch (e) {
      setState(() {
        _error = e;
        _fieldErrors = e.fieldErrors;
      });
    } on NetworkException catch (e) {
      setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final err = _error;
    return Scaffold(
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            const SizedBox(height: 24),
            Text('Smart City Parking', style: Theme.of(context).textTheme.headlineMedium),
            const Text('Find, hold and pay for a parking space in Łódź'),
            const SizedBox(height: 24),
            SegmentedButton<bool>(
              segments: const [
                ButtonSegment(value: false, label: Text('Log in')),
                ButtonSegment(value: true, label: Text('Register')),
              ],
              selected: {_register},
              onSelectionChanged: _busy
                  ? null
                  : (s) => setState(() {
                        _register = s.first;
                        _registerTimedOut = false;
                        _error = null;
                      }),
            ),
            const SizedBox(height: 16),
            if (err is NetworkException)
              InfoBanner(
                kind: BannerKind.warning,
                title: 'Server not reachable',
                message: '${err.message}\nYou can try again when the connection is back.\nServer: $apiBaseUrl',
              ),
            if (err is ApiException)
              InfoBanner(
                kind: BannerKind.error,
                title: err.code == 'EMAIL_TAKEN' && !_register
                    ? 'Account already exists – log in'
                    : 'Not signed in',
                message: err.message,
              ),
            if (_register)
              TextField(
                controller: _name,
                decoration: InputDecoration(labelText: 'Display name', errorText: _fieldErrors['displayName']),
              ),
            TextField(
              controller: _email,
              keyboardType: TextInputType.emailAddress,
              autocorrect: false,
              decoration: InputDecoration(labelText: 'E-mail', errorText: _fieldErrors['email']),
            ),
            TextField(
              controller: _password,
              obscureText: true,
              decoration: InputDecoration(
                labelText: _register ? 'Password (8–72 characters)' : 'Password',
                errorText: _fieldErrors['password'],
              ),
            ),
            const SizedBox(height: 20),
            FilledButton(
              onPressed: _busy ? null : _submit,
              child: _busy
                  ? const SizedBox(height: 20, width: 20, child: CircularProgressIndicator(strokeWidth: 2))
                  : Text(_register ? 'Register and log in' : 'Log in'),
            ),
          ],
        ),
      ),
    );
  }
}
