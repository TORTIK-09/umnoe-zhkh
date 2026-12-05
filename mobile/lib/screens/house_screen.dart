// История заявок дома: что здесь уже было и чем закончилось (GET /api/real/houses/{id}/tasks).
import 'package:flutter/material.dart';

import '../widgets.dart';
import '../words.dart';

class HouseScreen extends StatelessWidget {
  const HouseScreen({super.key, required this.houseId});
  final int houseId;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('История дома')),
      body: Loader<Map<String, dynamic>>(
        load: (api) => api.get('/real/houses/$houseId/tasks'),
        builder: (context, data, reload) {
          final items = (data['items'] as List).cast<Map<String, dynamic>>();
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: ListView(padding: const EdgeInsets.all(16), children: [
                Text('${data['address']}', style: Theme.of(context).textTheme.titleLarge),
                const SizedBox(height: 4),
                Text('Заявок — ${data['total']}, незакрытых — ${data['open']}'),
                const SizedBox(height: 8),
                for (final t in items)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                          Text('№ ${t['task_id']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                          SeverityBadge(level: (t['severity'] as num).toInt(), name: '${t['severity_name']}'),
                          Text('${t['status_name']}'),
                        ]),
                        const SizedBox(height: 4),
                        Text('${dayWords(t['created_at'])} · ${t['group_name']}${t['assignee'] == null ? '' : ' · ${t['assignee']}'}'),
                        if ('${t['excerpt'] ?? ''}'.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text('«${t['excerpt']}»')),
                        for (final v in (t['visits'] as List? ?? const []).cast<Map<String, dynamic>>())
                          if (v['outcome_name'] != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 6),
                              child: Text('Выезд ${v['no']}: ${v['outcome_name']}${v['note'] == null ? '' : ' — ${v['note']}'}'),
                            ),
                        if ((t['visits'] as List? ?? const []).isEmpty && (t['result_text'] ?? t['close_reason']) != null)
                          Padding(padding: const EdgeInsets.only(top: 6), child: Text('Итог: ${t['result_text'] ?? t['close_reason']}')),
                      ]),
                    ),
                  ),
              ]),
            ),
          );
        },
      ),
    );
  }
}
