import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:url_launcher/url_launcher.dart';

void main() => runApp(const PantryApp());

class PantryApp extends StatelessWidget {
  const PantryApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const MaterialApp(home: PantryHome());
  }
}

class PantryHome extends StatelessWidget {
  const PantryHome({super.key});

  Future<void> scanReceipt() async {
    final picker = ImagePicker();
    await picker.pickImage(source: ImageSource.camera);
  }

  Future<void> openPrivacyPolicy() async {
    await launchUrl(Uri.parse('https://pantrypal.app/privacy'));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Pantry')),
      body: Center(child: TextButton(onPressed: scanReceipt, child: const Text('Scan a receipt'))),
    );
  }
}
