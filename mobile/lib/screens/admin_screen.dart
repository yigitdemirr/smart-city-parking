import 'package:flutter/material.dart';

import '../app_state.dart';
import '../operations/operation_runner.dart';
import '../util/format.dart';
import '../widgets/banners.dart';
import '../widgets/operation_status_view.dart';

/// F11 – space administration (ADMIN role; enforced by the service).
/// Activate / deactivate a space and change its price with optimistic locking.
class AdminScreen extends StatefulWidget {
  const AdminScreen({super.key, required this.app});

  final AppState app;

  @override
  State<AdminScreen> createState() => _AdminScreenState();
}

class _AdminScreenState extends State<AdminScreen> {
  late final OperationRunner _op = OperationRunner(widget.app.api);
  List<Map<String, dynamic>>? _facilities;
  Object? _error;

  @override
  void initState() {
    super.initState();
    _op.addListener(_onOp);
    _load();
  }

  @override
  void dispose() {
    _op.removeListener(_onOp);
    _op.dispose();
    super.dispose();
  }

  void _onOp() {
    if (_op.phase == OpPhase.succeeded || _op.phase == OpPhase.rejected) _load(); // VERSION_CONFLICT -> reload
  }

  Future<void> _load() async {
    try {
      final data = await widget.app.api.getJson('/admin/facilities');
      _facilities = (data['facilities'] as List).cast<Map<String, dynamic>>();
      _error = null;
    } catch (e) {
      _error = e;
    }
    if (mounted) setState(() {});
  }

  void _update(Map<String, dynamic> space, {bool? active, num? price}) {
    _op.start('Update ${space['label']}', 'PATCH', '/admin/spaces/${space['spaceId']}', body: {
      if (active != null) 'isActive': active,
      if (price != null) 'pricePerHour': price,
      'version': space['version'],
    });
  }

  Future<void> _editPrice(Map<String, dynamic> space) async {
    final ctrl = TextEditingController(text: (space['pricePerHour'] as num).toStringAsFixed(2));
    final value = await showDialog<num>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Price of ${space['label']} (PLN/h)'),
        content: TextField(controller: ctrl, keyboardType: const TextInputType.numberWithOptions(decimal: true)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, num.tryParse(ctrl.text.replaceAll(',', '.'))), child: const Text('Save')),
        ],
      ),
    );
    ctrl.dispose();
    if (value != null) _update(space, price: value);
  }

  @override
  Widget build(BuildContext context) {
    final facilities = _facilities;
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          OperationStatusView(runner: _op),
          if (_error != null) InfoBanner(kind: BannerKind.error, title: 'Admin data unavailable', message: _error.toString()),
          if (facilities == null && _error == null) const Center(child: CircularProgressIndicator()),
          if (facilities != null)
            for (final f in facilities)
              Card(
                child: ExpansionTile(
                  title: Text(f['name'] as String),
                  subtitle: Text('${f['address']} · ${f['dataSource']}'),
                  children: [
                    for (final s in (f['spaces'] as List).cast<Map<String, dynamic>>())
                      ListTile(
                        title: Text('${s['label']} · ${s['spaceType']} · v${s['version']}'),
                        subtitle: Text('${money(s['pricePerHour'] as num)}/h'),
                        onTap: _op.unresolved ? null : () => _editPrice(s),
                        trailing: Switch(
                          value: s['isActive'] == true,
                          onChanged: _op.unresolved ? null : (v) => _update(s, active: v),
                        ),
                      ),
                  ],
                ),
              ),
        ],
      ),
    );
  }
}
