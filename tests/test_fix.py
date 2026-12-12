import json
import os
import plistlib
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def fix_plan(root, *ids):
    args = ["fix", root, "--json"]
    for i in ids:
        args += ["--only", i]
    result = support.run(*args)
    return json.loads(result.stdout), result


def changed(before, after):
    return {path for path in set(before) | set(after) if before.get(path) != after.get(path)}


class DryRun(unittest.TestCase):
    def test_fix_without_write_changes_nothing(self):
        for name in ("ios-problems", "android-problems", "flutter_app", "react_native_app",
                     "swiftui_generated_plist"):
            with self.subTest(sample=name):
                root = support.copy_sample(self, name)
                before = support.snapshot(root)
                plan, result = fix_plan(root)
                self.assertEqual(result.returncode, 0)
                self.assertTrue(plan["dry_run"])
                self.assertEqual(plan["written"], [])
                self.assertTrue(plan["diffs"])
                self.assertEqual(support.snapshot(root), before)

    def test_write_needs_named_fixes(self):
        root = support.copy_sample(self, "android-problems")
        before = support.snapshot(root)
        result = support.run("fix", root, "--write")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(support.snapshot(root), before)

    def test_signing_is_never_fixed(self):
        root = support.copy_sample(self, "android-problems")
        before = support.snapshot(root)
        result = support.run("fix", root, "--json", "--write", "--only", "AND-SIGNING:debug-key@app")
        plan = json.loads(result.stdout)
        self.assertEqual(plan["no_automatic_fix"], ["AND-SIGNING:debug-key@app"])
        self.assertEqual(plan["written"], [])
        self.assertEqual(support.snapshot(root), before)


class Write(unittest.TestCase):
    def test_android_manifest_fixes(self):
        root = support.copy_sample(self, "android-problems")
        ids = ["AND-EXPORTED:.MainActivity@app", "AND-FGS-TYPE:FOREGROUND_SERVICE_LOCATION@app"]
        plan, _ = fix_plan(root, *ids)
        before = support.snapshot(root)
        result = support.run("fix", root, "--write", *sum((["--only", i] for i in ids), []))
        self.assertEqual(result.returncode, 0)
        manifest = "app/src/main/AndroidManifest.xml"
        self.assertEqual(changed(before, support.snapshot(root)), {manifest})
        self.assertEqual(set(plan["diffs"]), {manifest})

        tree = ET.parse(os.path.join(root, manifest)).getroot()
        permissions = {p.get(ANDROID_NS + "name") for p in tree.iter("uses-permission")}
        self.assertIn("android.permission.FOREGROUND_SERVICE_LOCATION", permissions)
        main = next(a for a in tree.iter("activity") if a.get(ANDROID_NS + "name") == ".MainActivity")
        self.assertEqual(main.get(ANDROID_NS + "exported"), "true")

        data, _ = support.audit(root)
        ids_after = {f["id"] for f in data["findings"]}
        for i in ids:
            self.assertNotIn(i, ids_after)

    def test_only_lines_named_in_the_diff_change(self):
        root = support.copy_sample(self, "android-problems")
        manifest = os.path.join(root, "app/src/main/AndroidManifest.xml")
        with open(manifest) as fh:
            old_lines = fh.read().split("\n")
        plan, _ = fix_plan(root, "AND-EXPORTED:.MainActivity@app")
        support.run("fix", root, "--write", "--only", "AND-EXPORTED:.MainActivity@app")
        with open(manifest) as fh:
            new_lines = fh.read().split("\n")
        self.assertEqual(len(old_lines), len(new_lines))
        differing = [i for i, (a, b) in enumerate(zip(old_lines, new_lines)) if a != b]
        self.assertEqual(len(differing), 1)
        diff = plan["diffs"]["app/src/main/AndroidManifest.xml"]
        self.assertIn("+" + new_lines[differing[0]], diff)
        self.assertIn("-" + old_lines[differing[0]], diff)

    def test_ios_privacy_manifest_and_purpose_string(self):
        root = support.copy_sample(self, "ios-problems")
        ids = ["IOS-PRIVACY-MANIFEST:manifest@Trailmark", "IOS-USAGE-MISSING:NSCameraUsageDescription@Trailmark"]
        before = support.snapshot(root)
        result = support.run("fix", root, "--write", *sum((["--only", i] for i in ids), []))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(changed(before, support.snapshot(root)),
                         {"Trailmark/Info.plist", "Trailmark/PrivacyInfo.xcprivacy"})

        with open(os.path.join(root, "Trailmark/PrivacyInfo.xcprivacy"), "rb") as fh:
            manifest = plistlib.load(fh)
        categories = {a["NSPrivacyAccessedAPIType"]: a["NSPrivacyAccessedAPITypeReasons"]
                      for a in manifest["NSPrivacyAccessedAPITypes"]}
        self.assertEqual(categories, {"NSPrivacyAccessedAPICategoryUserDefaults": ["CA92.1"]})
        with open(os.path.join(root, "Trailmark/Info.plist"), "rb") as fh:
            info = plistlib.load(fh)
        self.assertIn("DRAFT", info["NSCameraUsageDescription"])

        # Draft text must keep failing the audit until someone rewrites it.
        data, code = support.audit(root)
        self.assertEqual(code, 1)
        self.assertIn(("IOS-USAGE-VAGUE:NSCameraUsageDescription@Trailmark", "high"),
                      {(f["id"], f["risk"]) for f in data["findings"]})

    def test_generated_info_plist_goes_into_build_settings(self):
        root = support.copy_sample(self, "swiftui_generated_plist")
        fix_id = "IOS-USAGE-MISSING:NSMicrophoneUsageDescription@VoiceMemo"
        before = support.snapshot(root)
        support.run("fix", root, "--write", "--only", fix_id)
        pbxproj = "VoiceMemo.xcodeproj/project.pbxproj"
        self.assertEqual(changed(before, support.snapshot(root)), {pbxproj})
        with open(os.path.join(root, pbxproj)) as fh:
            self.assertEqual(fh.read().count("INFOPLIST_KEY_NSMicrophoneUsageDescription"), 2)
        data, _ = support.audit(root)
        self.assertNotIn(fix_id, {f["id"] for f in data["findings"]})


if __name__ == "__main__":
    unittest.main()
