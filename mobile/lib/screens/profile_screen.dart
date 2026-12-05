import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../session.dart';
import '../widgets.dart';

class ProfileScreen extends ConsumerWidget {
  const ProfileScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    final user = session.user ?? const <String, dynamic>{};
    final territories = '${user['district'] ?? ''}'.split(';').where((s) => s.trim().isNotEmpty).join(', ');
    return Scaffold(
      appBar: AppBar(title: const Text('Профиль')),
      bottomNavigationBar: const SectionsBar(index: 2),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Text('${user['full_name'] ?? ''}', style: Theme.of(context).textTheme.titleLarge),
        Text('${user['email'] ?? ''}'),
        const SizedBox(height: 12),
        ListTile(
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.map_outlined),
          title: const Text('Закреплённые территории'),
          subtitle: Text(territories.isEmpty ? 'Не закреплены — вся область' : territories),
        ),
        ListTile(
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.dns_outlined),
          title: const Text('Сервер'),
          subtitle: Text(session.serverUrl ?? ''),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => context.push('/server'),
        ),
        const SizedBox(height: 16),
        OutlinedButton(onPressed: () => session.signOut(), child: const Text('Выйти')),
        const SizedBox(height: 24),
        const Text('Приложение не хранит заявки на телефоне. Без связи с сервером оно показывает «Нет связи» и кнопку «Повторить».'),
      ]),
    );
  }
}
