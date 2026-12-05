// Что приложение помнит между запусками: адрес сервера и ключ входа. Больше ничего — базы и копии заявок нет.
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'api.dart';

class Session extends ChangeNotifier {
  static const _storage = FlutterSecureStorage();

  String? serverUrl;
  String? token;
  bool trustOwnCertificate = false;
  Map<String, dynamic>? user;
  bool ready = false;

  bool get hasServer => (serverUrl ?? '').isNotEmpty;
  bool get signedIn => (token ?? '').isNotEmpty && user != null;
  bool get isInspector => user?['role'] == 'worker';

  /// Первый экран роли: инспектору — его заявки, администратору — «На рассмотрении».
  String get home => isInspector ? '/tasks' : '/admin';

  Api get api => Api(baseUrl: serverUrl ?? '', token: token, trustOwnCertificate: trustOwnCertificate);

  Future<void> load() async {
    serverUrl = await _storage.read(key: 'server');
    token = await _storage.read(key: 'token');
    trustOwnCertificate = (await _storage.read(key: 'trust')) == '1';
    if (hasServer && (token ?? '').isNotEmpty) {
      try {
        final profile = await api.get('/profile');
        user = (profile['user'] as Map?)?.cast<String, dynamic>() ?? profile;
      } on ApiError {
        token = null;
        await _storage.delete(key: 'token');
      }
    }
    ready = true;
    notifyListeners();
  }

  Future<void> setServer(String url, {required bool trust}) async {
    serverUrl = url.replaceAll(RegExp(r'/+$'), '');
    trustOwnCertificate = trust;
    await _storage.write(key: 'server', value: serverUrl);
    await _storage.write(key: 'trust', value: trust ? '1' : '0');
    notifyListeners();
  }

  Future<void> signIn(String email, String password) async {
    final res = await api.post('/auth/login', {'email': email, 'password': password, 'client': 'mobile'});
    final role = (res['user'] as Map?)?['role'];
    if (role != 'worker' && role != 'administrator' && role != 'admin') {
      throw ApiError('Приложение — для инспекторов и администраторов. Жителю — сайт.');
    }
    token = res['token'] as String?;
    user = (res['user'] as Map).cast<String, dynamic>();
    await _storage.write(key: 'token', value: token);
    notifyListeners();
  }

  Future<void> signOut() async {
    try {
      await api.post('/auth/logout');
    } on ApiError {
      // сервер недоступен — ключ всё равно забываем на телефоне
    }
    token = null;
    user = null;
    await _storage.delete(key: 'token');
    notifyListeners();
  }

  /// Сервер ответил 401 — ключ входа больше не действует.
  Future<void> expired() async {
    token = null;
    user = null;
    await _storage.delete(key: 'token');
    notifyListeners();
  }
}

final sessionProvider = ChangeNotifierProvider<Session>((ref) => Session());
