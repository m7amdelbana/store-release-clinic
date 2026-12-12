import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

# Every finding each sample should produce: (id, risk, file, line). A new finding on a sample
# fails the test as much as a missing one, so false alarms show up here first.
EXPECTED = {
    "ios-problems": {
        "framework": "native",
        "platforms": ["ios"],
        "findings": {
            ("IOS-DEPLOYMENT-TARGET:minimum@Trailmark", "high", "Trailmark.xcodeproj/project.pbxproj", 151),
            ("IOS-ICON:icon@Trailmark", "high", "Trailmark/Assets.xcassets/AppIcon.appiconset/icon.png", None),
            ("IOS-LAUNCH-CRASH:GADApplicationIdentifier@Trailmark", "high", "Podfile.lock", 6),
            ("IOS-LAUNCH-SCREEN:launch@Trailmark", "high", "Trailmark/Info.plist", None),
            ("IOS-PRIVACY-MANIFEST:manifest@Trailmark", "high", "Trailmark/TrailListViewController.swift", 9),
            ("IOS-USAGE-MISSING:NSCameraUsageDescription@Trailmark", "high", "Trailmark/ScanViewController.swift", 10),
            ("COM-LINK:https://example.com/privacy", "medium", "Trailmark/SettingsViewController.swift", 4),
            ("COM-METADATA:fastlane/metadata/en-US/name.txt", "medium", "fastlane/metadata/en-US/name.txt", None),
            ("COM-METADATA:fastlane/metadata/en-US/name.txt-platform", "medium", "fastlane/metadata/en-US/name.txt", 1),
            ("COM-PLACEHOLDER:admob-test-id", "medium", "Trailmark/AdUnits.swift", 4),
            ("IOS-ATS:NSAllowsArbitraryLoads@Trailmark", "medium", "Trailmark/Info.plist", 17),
            ("IOS-BUNDLE-ID:bundle-id@Trailmark", "medium", "Trailmark.xcodeproj/project.pbxproj", 177),
            ("IOS-IAP-RESTORE:restore", "medium", "Trailmark/Store.swift", 6),
            ("IOS-SCENE-LIFECYCLE:scenes@Trailmark", "medium", "Trailmark/Info.plist", None),
            ("IOS-SDK-MANIFEST:Alamofire", "medium", "Podfile.lock", 2),
            ("IOS-SDK-MANIFEST:GoogleSignIn", "medium", "Podfile.lock", 8),
            ("IOS-USAGE-VAGUE:NSLocationWhenInUseUsageDescription@Trailmark", "medium", "Trailmark/Info.plist", 22),
            ("IOS-XCODE-VERSION:ci-.github/workflows/ios.yml", "medium", ".github/workflows/ios.yml", 10),
            ("COM-DATA-DISCLOSURE:sdks", "low", "Podfile.lock", 6),
            ("COM-LINK:http://trailmark-notes.app/support", "low", "Trailmark/SettingsViewController.swift", 5),
            ("IOS-ENCRYPTION:flag@Trailmark", "low", "Trailmark/Info.plist", None),
            ("COM-REVIEW-ACCESS:login", "medium", "Trailmark/LoginViewController.swift", 13),
            ("IOS-ACCOUNT-DELETION:account", "medium", "Trailmark/LoginViewController.swift", 13),
            ("IOS-ATT:prompt", "medium", "Podfile.lock", 6),
            ("IOS-LOGIN-SERVICE:social-login", "medium", "Trailmark/LoginViewController.swift", 7),
        },
    },
    "ios-clean": {
        "framework": "native",
        "platforms": ["ios"],
        "findings": {
            ("COM-DATA-DISCLOSURE:sdks", "low", "Podfile.lock", 6),
            ("COM-REVIEW-ACCESS:login", "medium", "Trailmark/AccountService.swift", 9),
        },
    },
    "android-problems": {
        "framework": "native",
        "platforms": ["android"],
        "findings": {
            ("AND-16KB:libtrailmath.so@app", "high", "app/src/main/jniLibs/arm64-v8a/libtrailmath.so", None),
            ("AND-64BIT:abiFilters@app", "high", "app/build.gradle.kts", 18),
            ("AND-BILLING-LIBRARY:billing@app", "high", "app/build.gradle.kts", 34),
            ("AND-EXPORTED:.MainActivity@app", "high", "app/src/main/AndroidManifest.xml", 15),
            ("AND-FGS-TYPE:FOREGROUND_SERVICE_LOCATION@app", "high", "app/src/main/AndroidManifest.xml", 22),
            ("AND-LAUNCH-CRASH:admob@app", "high", "app/build.gradle.kts", 35),
            ("AND-SIGNING:debug-key@app", "high", "app/build.gradle.kts", 26),
            ("AND-TARGET-SDK:target@app", "high", "gradle/libs.versions.toml", 5),
            ("AND-APPLICATION-ID:package@app", "medium", "app/build.gradle.kts", 11),
            ("AND-PERM-BACKGROUND-LOCATION:ACCESS_BACKGROUND_LOCATION@app", "medium", "app/src/main/AndroidManifest.xml", 6),
            ("AND-PERM-PACKAGES:QUERY_ALL_PACKAGES@app", "medium", "core/src/main/AndroidManifest.xml", 4),
            ("AND-PERM-SMS-CALLLOG:READ_SMS@app", "medium", "app/src/main/AndroidManifest.xml", 7),
            ("COM-LINK:http://trailmark-notes.app/privacy.pdf#pdf", "medium", "app/src/main/res/values/strings.xml", 4),
            ("COM-PLACEHOLDER:lorem-app/src/main/res/values/strings.xml", "medium", "app/src/main/res/values/strings.xml", 5),
            ("AND-CLEARTEXT:cleartext@app", "low", "app/src/main/AndroidManifest.xml", 10),
            ("AND-FGS-DECLARATION:location@app", "low", "app/src/main/AndroidManifest.xml", 22),
            ("COM-LINK:http://trailmark-notes.app/privacy.pdf", "low", "app/src/main/res/values/strings.xml", 4),
            ("AND-ACCOUNT-DELETION:account", "medium", "app/src/main/java/com/example/trailmark/AccountRepository.kt", 9),
            ("COM-REVIEW-ACCESS:login", "medium", "app/src/main/java/com/example/trailmark/AccountRepository.kt", 9),
            ("AND-DEX:minify@app", "low", "app/build.gradle.kts", 24),
            ("COM-DATA-DISCLOSURE:sdks", "low", "app/build.gradle.kts", 35),
        },
    },
    "android-clean": {
        "framework": "native",
        "platforms": ["android"],
        "findings": {
            ("AND-FGS-DECLARATION:location@app", "low", "app/src/main/AndroidManifest.xml", 27),
            ("COM-REVIEW-ACCESS:login", "medium", "app/src/main/java/app/trailmark/android/AccountRepository.kt", 9),
            ("COM-DATA-DISCLOSURE:sdks", "low", "app/build.gradle", 42),
        },
    },
    "flutter_app": {
        "framework": "flutter",
        "platforms": ["ios", "android"],
        "findings": {
            ("AND-SIGNING:debug-key@android/app", "high", "android/app/build.gradle.kts", 22),
            ("AND-TARGET-SDK:target@android/app", "high", "android/app/build.gradle.kts", 14),
            ("IOS-USAGE-MISSING:NSCameraUsageDescription@Runner", "high", "lib/main.dart", 21),
            ("IOS-USAGE-MISSING:NSLocationWhenInUseUsageDescription@Runner", "high", "pubspec.yaml", 14),
            ("AND-APPLICATION-ID:package@android/app", "medium", "android/app/build.gradle.kts", 12),
            ("IOS-SCENE-LIFECYCLE:scenes@Runner", "medium", "ios/Runner/Info.plist", None),
            ("IOS-DEPLOYMENT-TARGET:minimum@Runner", "low", "ios/Runner.xcodeproj/project.pbxproj", 126),
            ("IOS-ENCRYPTION:flag@Runner", "low", "ios/Runner/Info.plist", None),
            ("COM-REVIEW-ACCESS:login", "medium", "ios/Podfile.lock", 5),
            ("IOS-LOGIN-SERVICE:social-login", "medium", "ios/Podfile.lock", 5),
        },
    },
    "react_native_app": {
        "framework": "react-native",
        "platforms": ["ios", "android"],
        "findings": {
            ("AND-FGS-TYPE:RideService@android/app", "high", "android/app/src/main/AndroidManifest.xml", 11),
            ("AND-SIGNING:debug-key@android/app", "high", "android/app/build.gradle", 33),
            ("AND-TARGET-SDK:target@android/app", "high", "android/build.gradle", 6),
            ("IOS-ICON:icon@BikeShare", "high", "ios/BikeShare/Images.xcassets/AppIcon.appiconset/Contents.json", None),
            ("IOS-USAGE-MISSING:NSCameraUsageDescription@BikeShare", "high", "src/App.tsx", 9),
            ("IOS-USAGE-VAGUE:NSPhotoLibraryUsageDescription@BikeShare", "high", "ios/BikeShare/Info.plist", 7),
            ("IOS-BUNDLE-ID:bundle-id@BikeShare", "medium", "ios/BikeShare.xcodeproj/project.pbxproj", 142),
            ("IOS-IAP-RESTORE:restore", "medium", "src/App.tsx", 10),
            ("IOS-SCENE-LIFECYCLE:scenes@BikeShare", "medium", "ios/BikeShare/Info.plist", None),
            ("AND-DEX:minify@android/app", "low", "android/app/build.gradle", 34),
        },
    },
    "expo_managed_app": {
        "framework": "expo",
        "platforms": ["ios", "android"],
        "findings": {
            ("AND-TARGET-SDK:target", "high", "app.json", None),
            ("AND-PERM-BACKGROUND-LOCATION:ACCESS_BACKGROUND_LOCATION", "medium", "app.json", 13),
            ("IOS-USAGE-VAGUE:NSLocationWhenInUseUsageDescription", "medium", "app.json", 20),
            ("IOS-USAGE-VAGUE:NSCameraUsageDescription", "medium", "package.json", 7),
            ("IOS-ENCRYPTION:flag", "low", "app.json", None),
            ("COM-AI-SHARING:ai", "medium", "app/index.tsx", 4),
            ("COM-PRIVACY-POLICY:in-app", "medium", None, None),
        },
    },
    "swiftui_generated_plist": {
        "framework": "native",
        "platforms": ["ios"],
        "findings": {
            ("IOS-USAGE-MISSING:NSMicrophoneUsageDescription@VoiceMemo", "high", "VoiceMemo/RecorderView.swift", 13),
            ("COM-PRIVACY-POLICY:in-app", "medium", None, None),
        },
    },
}

CLEAN = ("ios-clean", "android-clean")


class SampleFindings(unittest.TestCase):
    def test_findings_match(self):
        for name, want in EXPECTED.items():
            with self.subTest(sample=name):
                data, _ = support.audit(support.sample(name))
                got = {(f["id"], f["risk"], f["file"], f["line"]) for f in data["findings"]}
                self.assertEqual(got, want["findings"])

    def test_framework_detection(self):
        for name, want in EXPECTED.items():
            with self.subTest(sample=name):
                data, _ = support.audit(support.sample(name))
                self.assertEqual(len(data["apps"]), 1)
                app = data["apps"][0]
                self.assertEqual(app["framework"], want["framework"])
                self.assertEqual(app["platforms"], want["platforms"])

    def test_clean_samples_have_no_high_findings(self):
        for name in CLEAN:
            with self.subTest(sample=name):
                data, code = support.audit(support.sample(name))
                self.assertEqual([f["id"] for f in data["findings"] if f["risk"] == "high"], [])
                self.assertEqual(code, 0)

    def test_problem_samples_fail_the_audit(self):
        for name in ("ios-problems", "android-problems"):
            with self.subTest(sample=name):
                self.assertEqual(support.audit(support.sample(name))[1], 1)

    def test_report_prints_reference_date(self):
        result = support.run("audit", support.sample("ios-problems"))
        self.assertIn(support.clinic().REFERENCE_DATE, result.stdout)
        self.assertIn("IOS-USAGE-MISSING", result.stdout)

    def test_platform_filter(self):
        data, _ = support.audit(support.sample("flutter_app"), "--platform", "android")
        self.assertTrue(data["findings"])
        self.assertTrue(all(f["platform"] != "ios" for f in data["findings"]))

    def test_folder_without_an_app(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        with open(os.path.join(folder, "notes.txt"), "w") as fh:
            fh.write("nothing to see\n")
        self.assertEqual(support.run("audit", folder).returncode, 2)


class Readme(unittest.TestCase):
    def test_example_report_is_real_output(self):
        with open(os.path.join(support.PACKAGE, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        example = readme.split("cut after the second finding:\n\n```\n", 1)[1].split("\n```", 1)[0]
        report = support.run("audit", support.sample("android-problems")).stdout
        self.assertTrue(report.startswith(example + "\n"))


class ReadOnly(unittest.TestCase):
    def test_audit_drafts_checklist_change_nothing(self):
        for name in EXPECTED:
            with self.subTest(sample=name):
                root = support.sample(name)
                before = support.snapshot(root)
                for command in ("audit", "drafts", "checklist", "fix"):
                    self.assertIn(support.run(command, root).returncode, (0, 1))
                self.assertEqual(support.snapshot(root), before)


if __name__ == "__main__":
    unittest.main()
