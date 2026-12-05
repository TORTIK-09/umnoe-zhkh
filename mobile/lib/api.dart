// Запросы к серверу «Домового». Приложение пользуется теми же маршрутами, что и сайт (/api/real/tasks/*),
// и показывает ошибки сервера его же словами (поле detail). Своих правил здесь нет.
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:dio/io.dart';

class ApiError implements Exception {
  ApiError(this.message, [this.status = 0]);
  final String message;
  final int status;
  @override
  String toString() => message;
}

class Api {
  Api({required this.baseUrl, this.token, this.trustOwnCertificate = false}) {
    _dio = Dio(BaseOptions(
      baseUrl: baseUrl,
      connectTimeout: const Duration(seconds: 8),
      receiveTimeout: const Duration(seconds: 20),
      headers: {
        'User-Agent': 'DomovoyMobile/0.1',
        if (token != null) 'Authorization': 'Bearer $token',
      },
      // ошибки разбираем сами, чтобы показать слова сервера
      validateStatus: (_) => true,
    ));
    if (trustOwnCertificate) {
      // Прототип: сервер в локальной сети отвечает по HTTPS со своим сертификатом (scripts/phone.py).
      // Доверяем только адресу, который человек сам ввёл на экране «Сервер».
      final host = Uri.parse(baseUrl).host;
      (_dio.httpClientAdapter as IOHttpClientAdapter).createHttpClient = () {
        final client = HttpClient();
        client.badCertificateCallback = (cert, h, port) => h == host;
        return client;
      };
    }
  }

  final String baseUrl;
  final String? token;
  final bool trustOwnCertificate;
  late final Dio _dio;

  Future<Map<String, dynamic>> get(String path, [Map<String, dynamic>? query]) => _send('GET', path, query: query);

  Future<Map<String, dynamic>> post(String path, [Map<String, dynamic>? body]) => _send('POST', path, body: body ?? {});

  Future<Map<String, dynamic>> delete(String path) => _send('DELETE', path);

  Future<Map<String, dynamic>> _send(String method, String path, {Map<String, dynamic>? query, Object? body}) async {
    Response<dynamic> res;
    try {
      res = await _dio.request<dynamic>('/api$path', data: body, queryParameters: query, options: Options(method: method));
    } on DioException {
      throw ApiError('Нет связи с сервером. Проверьте сеть и адрес сервера.');
    }
    final data = res.data is String && (res.data as String).isNotEmpty ? jsonDecode(res.data as String) : res.data;
    final code = res.statusCode ?? 0;
    if (code >= 200 && code < 300) {
      return data is Map<String, dynamic> ? data : <String, dynamic>{'value': data};
    }
    final detail = data is Map && data['detail'] is String ? data['detail'] as String : null;
    throw ApiError(detail ?? (code == 401 ? 'Нужно войти заново' : 'Сервер ответил ошибкой $code'), code);
  }

  /// Проверка связи для экрана «Сервер»: открытый маршрут, который есть у «Домового».
  Future<bool> ping() async {
    try {
      final res = await _dio.get<dynamic>('/api/integrations/schema');
      return res.statusCode == 200;
    } on DioException {
      return false;
    }
  }
}
