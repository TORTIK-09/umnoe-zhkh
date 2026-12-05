// Адрес сервера: у прототипа нет постоянного адреса, поэтому он задаётся при первом запуске и меняется в профиле.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../api.dart';
import '../session.dart';

class ServerScreen extends ConsumerStatefulWidget {
  const ServerScreen({super.key});

  @override
  ConsumerState<ServerScreen> createState() => _ServerScreenState();
}

class _ServerScreenState extends ConsumerState<ServerScreen> {
  late final TextEditingController _url;
  bool _trust = true;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    final session = ref.read(sessionProvider);
    _url = TextEditingController(text: session.serverUrl ?? 'https://192.168.0.10:8443');
    _trust = session.hasServer ? session.trustOwnCertificate : true;
  }

  @override
  void dispose() {
    _url.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final url = _url.text.trim().replaceAll(RegExp(r'/+$'), '');
    final uri = Uri.tryParse(url);
    if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
      setState(() => _error = 'Адрес должен выглядеть так: https://192.168.0.10:8443');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final ok = await Api(baseUrl: url, trustOwnCertificate: _trust).ping();
    if (!mounted) return;
    if (!ok) {
      setState(() {
        _busy = false;
        _error = 'Сервер по этому адресу не ответил. Проверьте, что телефон в той же сети и сервер запущен (scripts/phone.py).';
      });
      return;
    }
    await ref.read(sessionProvider).setServer(url, trust: _trust);
    if (mounted) context.go('/login');
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Сервер «Домового»')),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        const Text('Приложение не хранит заявки на телефоне: всё приходит с сервера. Укажите его адрес — его печатает сервер при запуске.'),
        const SizedBox(height: 16),
        TextField(
          controller: _url,
          keyboardType: TextInputType.url,
          autocorrect: false,
          decoration: InputDecoration(labelText: 'Адрес сервера', errorText: _error, errorMaxLines: 4),
        ),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          value: _trust,
          onChanged: (v) => setState(() => _trust = v),
          title: const Text('Сервер со своим сертификатом'),
          subtitle: const Text('Включите для показа в локальной сети. Приложение будет доверять только этому адресу.'),
        ),
        const SizedBox(height: 16),
        FilledButton(onPressed: _busy ? null : _save, child: Text(_busy ? 'Проверяю связь…' : 'Проверить и сохранить')),
      ]),
    );
  }
}
