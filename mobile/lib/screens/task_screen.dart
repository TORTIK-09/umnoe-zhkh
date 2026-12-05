// Карточка заявки и все действия инспектора. Какое действие доступно, решает сервер: поля next_step и
// can_reschedule приходят готовыми; занятые дни — из /my/busy-days. Приложение ничего не считает само.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';

import '../api.dart';
import '../session.dart';
import '../widgets.dart';
import '../words.dart';

class TaskScreen extends ConsumerStatefulWidget {
  const TaskScreen({super.key, required this.taskId, this.embedded = false, this.onChanged});
  final int taskId;

  /// Карточка в правой половине планшета: без своей шапки, список слева остаётся на экране.
  final bool embedded;

  /// После действия (взяли в работу, отметили итог) список слева нужно обновить.
  final VoidCallback? onChanged;

  @override
  ConsumerState<TaskScreen> createState() => _TaskScreenState();
}

class _TaskScreenState extends ConsumerState<TaskScreen> {
  final _loader = GlobalKey<LoaderState<Map<String, dynamic>>>();
  bool _busy = false;

  Api get _api => ref.read(sessionProvider).api;

  Future<void> _run(Future<void> Function() action, String done) async {
    setState(() => _busy = true);
    try {
      await action();
      if (mounted) say(context, done);
      widget.onChanged?.call();
      await _loader.currentState?.reload();
    } on ApiError catch (e) {
      if (mounted) say(context, e.message); // слова сервера: «на этот день уже три выезда» и т. п.
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Выбор даты выезда: занятые дни сервер уже посчитал, в календаре они закрыты.
  Future<DateTime?> _pickDay(Map<String, dynamic> task) async {
    Map<String, dynamic> busy;
    try {
      busy = await _api.get('/real/tasks/my/busy-days', {'task_id': task['task_id']});
    } on ApiError catch (e) {
      if (mounted) say(context, e.message);
      return null;
    }
    if (!mounted) return null;
    final today = parseDay(busy['today']) ?? DateTime.now();
    final limit = (busy['limit'] as num?)?.toInt() ?? 3;
    final days = (busy['days'] as Map?)?.cast<String, dynamic>() ?? {};
    bool free(DateTime d) => ((days[isoDay(d)] as num?)?.toInt() ?? 0) < limit;
    var first = today;
    while (!free(first)) {
      first = first.add(const Duration(days: 1));
    }
    return showDatePicker(
      context: context,
      initialDate: first,
      firstDate: today,
      lastDate: today.add(const Duration(days: 120)),
      selectableDayPredicate: free,
      helpText: 'Дата выезда (в день — не больше $limit)',
    );
  }

  Future<void> _start(Map<String, dynamic> task) async {
    final day = await _pickDay(task);
    if (day == null) return;
    await _run(() => _api.post('/real/tasks/${task['task_id']}/start', {'visit_date': isoDay(day)}), 'Выезд назначен на ${dayWords(isoDay(day))}');
  }

  Future<void> _reschedule(Map<String, dynamic> task) async {
    final day = await _pickDay(task);
    if (day == null) return;
    await _run(() => _api.post('/real/tasks/${task['task_id']}/reschedule', {'visit_date': isoDay(day)}), 'Выезд перенесён на ${dayWords(isoDay(day))}');
  }

  Future<void> _cant(Map<String, dynamic> task) async {
    final text = await _askText('Не успеваю', 'Напишите причину — администратор увидит её и передаст заявку');
    if (text == null) return;
    await _run(() => _api.post('/real/tasks/${task['task_id']}/cant', {'comment': text}), 'Администратор увидит ваше сообщение');
  }

  Future<void> _noVisit(Map<String, dynamic> task) async {
    final text = await _askText('Выезда не было', 'Почему выезд не состоялся');
    if (text == null) return;
    final day = await _pickDay(task);
    if (day == null) return;
    await _run(() => _api.post('/real/tasks/${task['task_id']}/no-visit', {'reason': text, 'visit_date': isoDay(day)}), 'Назначена новая дата');
  }

  Future<void> _solved(Map<String, dynamic> task) async {
    final text = await _askText('Проблема решена', 'Что сделано (необязательно)', required: false);
    if (text == null) return;
    await _run(() => _api.post('/real/tasks/${task['task_id']}/resolve', {'solved': true, 'note': text}), 'Заявка закрыта');
  }

  /// «Не решена»: пояснение, фото с камеры и дата повторного выезда.
  Future<void> _notSolved(Map<String, dynamic> task) async {
    final text = await _askText('Не решена', 'Что обнаружено, что выдано (обязательно)');
    if (text == null) return;
    final fileIds = <int>[];
    final photo = await _askPhoto();
    if (photo != null) {
      try {
        final up = await _api.post('/real/files', {'task_id': task['task_id'], 'name': photo.name, 'content': base64Encode(await photo.readAsBytes())});
        fileIds.add((up['file_id'] as num).toInt());
      } on ApiError catch (e) {
        if (mounted) say(context, e.message);
        return;
      }
    }
    final day = await _pickDay(task);
    if (day == null) return;
    await _run(
      () => _api.post('/real/tasks/${task['task_id']}/resolve',
          {'solved': false, 'note': text, 'next_date': isoDay(day), if (fileIds.isNotEmpty) 'file_ids': fileIds}),
      'Повторный выезд — ${dayWords(isoDay(day))}',
    );
  }

  Future<XFile?> _askPhoto() async {
    final source = await showModalBottomSheet<ImageSource?>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(leading: const Icon(Icons.photo_camera_outlined), title: const Text('Снять фото'), onTap: () => Navigator.pop(c, ImageSource.camera)),
          ListTile(leading: const Icon(Icons.photo_library_outlined), title: const Text('Выбрать из галереи'), onTap: () => Navigator.pop(c, ImageSource.gallery)),
          ListTile(leading: const Icon(Icons.close), title: const Text('Без фото'), onTap: () => Navigator.pop(c)),
        ]),
      ),
    );
    if (source == null) return null;
    // сервер принимает файл до 10 МБ: снимок ужимаем на телефоне
    return ImagePicker().pickImage(source: source, maxWidth: 2000, imageQuality: 80);
  }

  Future<String?> _askText(String title, String label, {bool required = true}) {
    final controller = TextEditingController();
    return showDialog<String>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, setLocal) => AlertDialog(
          title: Text(title),
          content: TextField(
            controller: controller,
            autofocus: true,
            minLines: 2,
            maxLines: 5,
            decoration: InputDecoration(labelText: label),
            onChanged: (_) => setLocal(() {}),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('Отмена')),
            FilledButton(
              onPressed: required && controller.text.trim().length < 3 ? null : () => Navigator.pop(c, controller.text.trim()),
              child: const Text('Готово'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final inspector = ref.watch(sessionProvider).isInspector;
    final body = Loader<Map<String, dynamic>>(
        key: _loader,
        load: (api) => api.get('/real/tasks/${widget.taskId}'),
        builder: (context, t, reload) {
          // администратор в приложении только смотрит: действий с заявкой у него нет
          final step = inspector ? t['next_step'] : null;
          final unknown = t['status'] == 'unknown';
          final visits = (t['visits'] as List? ?? const []).cast<Map<String, dynamic>>();
          final history = (t['history'] as List? ?? const []).cast<Map<String, dynamic>>();
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: ListView(padding: const EdgeInsets.all(16), children: [
                Text('${t['address'] ?? 'Адрес не указан'}', style: Theme.of(context).textTheme.titleLarge),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  SeverityBadge(level: (t['severity'] as num).toInt(), name: '${t['severity_name']}'),
                  Text('${t['status_name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                  if (t['due_at'] != null) Text('Срок: до ${dayWords(t['due_at'])}'),
                  if (t['visit_planned'] != null) Text('Выезд: ${dayWords(t['visit_planned'], weekday: true)}'),
                ]),
                if (t['unknown_text'] != null) ...[const SizedBox(height: 8), Text('${t['unknown_text']}')],
                if (t['why'] != null) ...[const SizedBox(height: 8), Text('Почему здесь: ${t['why']}')],
                const SizedBox(height: 16),
                Text('Текст обращения', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 4),
                SelectableText('${t['excerpt'] ?? 'Текст обращения пуст.'}'),
                if (t['last_note'] != null) ...[const SizedBox(height: 8), Text('В прошлый раз: ${t['last_note']}')],
                const SizedBox(height: 16),
                // действия: какие показать, сказал сервер
                if (step == 'take') FilledButton(onPressed: _busy ? null : () => _start(t), child: const Text('Взять в работу')),
                if (step == 'resolve' && unknown) ...[
                  FilledButton(onPressed: _busy ? null : () => _solved(t), child: const Text('Проблема решена')),
                  const SizedBox(height: 8),
                  OutlinedButton(onPressed: _busy ? null : () => _notSolved(t), child: const Text('Не решена')),
                  const SizedBox(height: 8),
                  OutlinedButton(onPressed: _busy ? null : () => _noVisit(t), child: const Text('Выезда не было')),
                ],
                if (step == 'resolve' && !unknown) ...[
                  FilledButton(onPressed: _busy ? null : () => _solved(t), child: const Text('Проблема решена')),
                  const SizedBox(height: 8),
                  OutlinedButton(onPressed: _busy ? null : () => _notSolved(t), child: const Text('Не решена')),
                  const SizedBox(height: 8),
                  if (t['can_reschedule'] == true)
                    OutlinedButton(onPressed: _busy ? null : () => _reschedule(t), child: const Text('Перенести дату'))
                  else
                    const Text('Дату можно менять не позже чем за 2 дня до выезда.'),
                ],
                if (step != null) ...[
                  const SizedBox(height: 8),
                  TextButton(onPressed: _busy ? null : () => _cant(t), child: const Text('Не успеваю')),
                ],
                if (t['house_id'] != null) ...[
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    onPressed: () => context.push('/house/${t['house_id']}'),
                    icon: const Icon(Icons.home_work_outlined),
                    label: const Text('История заявок дома'),
                  ),
                ],
                if (visits.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Text('Выезды', style: Theme.of(context).textTheme.titleMedium),
                  for (final v in visits)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text('Выезд ${v['no']} — ${v['outcome_name'] ?? 'назначен на ${dayWords(v['planned_for'])}'}'),
                      subtitle: v['note'] == null ? null : Text('${v['note']}'),
                    ),
                ],
                if (history.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Text('История', style: Theme.of(context).textTheme.titleMedium),
                  for (final e in history)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      dense: true,
                      title: Text('${e['name']}'),
                      subtitle: Text('${dayWords(e['day'])} · ${e['who'] ?? ''}${e['reason'] == null ? '' : ' · ${e['reason']}'}'),
                    ),
                ],
              ]),
            ),
          );
        },
      );
    if (widget.embedded) return body;
    return Scaffold(appBar: AppBar(title: Text('Заявка № ${widget.taskId}')), body: body);
  }
}
