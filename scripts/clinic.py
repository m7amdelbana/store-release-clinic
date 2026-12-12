#!/usr/bin/env python3
"""Check a mobile app repository for likely App Store and Google Play rejections.

Everything except `fix --write` only reads files. No network access and no
third-party packages. The rule ids, limits and date below are repeated in
reference/guidelines.md. This script never opens that file, so it can be
copied and run on its own.
"""

import argparse
import bisect
import collections
import datetime
import difflib
import fnmatch
import json
import os
import plistlib
import posixpath
import re
import struct
import sys
from xml.parsers import expat

REFERENCE_DATE = "2026-12-12"

LIMITS = {
    "ios_min_deployment_target": "13.0",
    "ios_next_deployment_target": "15.0",
    "ios_min_xcode": "26",
    "ios_next_xcode": "27",
    "ios_next_requirements_from": "2027-04",
    "play_target_sdk": "36",
    "play_target_sdk_wear": "35",
    "play_target_sdk_automotive": "35",
    "play_target_sdk_tv": "34",
    "play_target_sdk_xr": "34",
    "play_existing_app_target_sdk": "35",
    "play_min_billing_library": "8",
    "play_16kb_updates_from": "2027-02-01",
    "play_contacts_location_from": "2027-01-27",
    "play_dex_optimization_from": "2027-02-15",
    "play_16kb_min_agp": "8.5.1",
    "app_store_name_chars": "30",
    "app_store_subtitle_chars": "30",
    "app_store_keywords_bytes": "100",
    "app_store_promotional_chars": "170",
    "app_store_description_chars": "4000",
    "play_title_chars": "30",
    "play_short_description_chars": "80",
    "play_full_description_chars": "4000",
    "play_closed_test_testers": "12",
    "play_closed_test_days": "14",
}

GUIDELINES = "https://developer.apple.com/app-store/review/guidelines/"
APPLE_DOCS = "https://developer.apple.com/documentation/"
PLAY_HELP = "https://support.google.com/googleplay/android-developer/answer/"
PLAY_PERMISSIONS = PLAY_HELP + "16558241"

Rule = collections.namedtuple("Rule", "title policy url verified")


def rule(title, policy, url, verified=True):
    return Rule(title, policy, url, verified)


RULES = {
    "IOS-USAGE-MISSING": rule(
        "Missing usage description", "App Review 5.1.1(ii), Protected resources",
        APPLE_DOCS + "bundleresources/protected-resources"),
    "IOS-USAGE-VAGUE": rule(
        "Usage description doesn't say why", "App Review 5.1.1(ii)",
        "https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings"),
    "IOS-USAGE-LOCALIZED": rule(
        "Usage descriptions aren't localized", "App Review 5.1.1(ii)",
        "https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings"),
    "IOS-ATT": rule(
        "App Tracking Transparency", "App Review 5.1.2(i)",
        "https://developer.apple.com/support/user-privacy-and-data-use/"),
    "IOS-PRIVACY-MANIFEST": rule(
        "Privacy manifest missing", "Required reason API",
        APPLE_DOCS + "bundleresources/describing-use-of-required-reason-api"),
    "IOS-PRIVACY-REASONS": rule(
        "Privacy manifest incomplete or invalid", "Required reason API",
        APPLE_DOCS + "bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitype"),
    "IOS-SDK-MANIFEST": rule(
        "SDK version without a privacy manifest", "Third-party SDK requirements",
        "https://developer.apple.com/support/third-party-SDK-requirements/"),
    "IOS-LOGIN-SERVICE": rule(
        "Social login without a privacy-preserving alternative", "App Review 4.8", GUIDELINES),
    "IOS-ACCOUNT-DELETION": rule(
        "Account deletion not found", "App Review 5.1.1(v)",
        "https://developer.apple.com/help/app-review/guideline-reference/5-1-1-account-deletion"),
    "IOS-IAP-RESTORE": rule("Restore purchases not found", "App Review 3.1.1", GUIDELINES),
    "IOS-EXTERNAL-PAYMENT": rule(
        "Payment outside in-app purchase", "App Review 3.1.1, 3.1.1(a), 3.1.3", GUIDELINES),
    "IOS-DEPLOYMENT-TARGET": rule(
        "Minimum iOS version too low", "Upcoming requirements",
        "https://developer.apple.com/support/upcoming-requirements/"),
    "IOS-XCODE-VERSION": rule(
        "Pinned Xcode is too old", "Upcoming requirements",
        "https://developer.apple.com/support/upcoming-requirements/"),
    "IOS-SCENE-LIFECYCLE": rule(
        "No scene life cycle: won't launch when built with Xcode 27", "App Review 2.1(a), TN3187",
        APPLE_DOCS + "technotes/tn3187-migrating-to-the-uikit-scene-based-life-cycle"),
    "IOS-UIWEBVIEW": rule(
        "UIWebView in use", "App Review 2.5.1",
        APPLE_DOCS + "webkit/replacing-uiwebview-in-your-app", False),
    "IOS-ICON": rule(
        "App icon problem", "App icon configuration", APPLE_DOCS + "xcode/configuring-your-app-icon"),
    "IOS-LAUNCH-SCREEN": rule(
        "No launch screen", "Launch screen requirement",
        APPLE_DOCS + "xcode/specifying-your-apps-launch-screen"),
    "IOS-LAUNCH-CRASH": rule("Likely crash on launch", "App Review 2.1(a)", GUIDELINES),
    "IOS-ENCRYPTION": rule(
        "Export compliance flag", "Export compliance",
        APPLE_DOCS + "security/complying-with-encryption-export-regulations"),
    "IOS-ATS": rule(
        "App Transport Security turned off", "App Transport Security",
        APPLE_DOCS + "bundleresources/information-property-list/nsapptransportsecurity/nsallowsarbitraryloads"),
    "IOS-BACKGROUND-MODES": rule(
        "Background mode with no matching feature found", "App Review 2.5.4", GUIDELINES),
    "IOS-BUNDLE-ID": rule("Template bundle identifier", "App Review 2.1(a)", GUIDELINES, False),
    "AND-TARGET-SDK": rule("Target API level too low", "Target API level", PLAY_HELP + "11926878"),
    "AND-PERM-SMS-CALLLOG": rule("SMS or Call Log permission", "SMS and Call Log policy", PLAY_HELP + "10208820"),
    "AND-PERM-BACKGROUND-LOCATION": rule("Background location", "Location permissions", PLAY_HELP + "9799150"),
    "AND-PERM-ALL-FILES": rule("All files access", "All files access", PLAY_HELP + "10467955"),
    "AND-PERM-PHOTO-VIDEO": rule("Broad photo or video access", "Photo and video permissions", PLAY_HELP + "16935362"),
    "AND-PERM-EXACT-ALARM": rule("Exact alarms", "Exact alarm permission", PLAY_PERMISSIONS),
    "AND-PERM-FULL-SCREEN": rule("Full-screen intent", "Full-screen intent permission", PLAY_HELP + "13392821"),
    "AND-PERM-PACKAGES": rule("Visibility of all installed apps", "Package visibility", PLAY_HELP + "10158779"),
    "AND-PERM-INSTALL": rule("Permission to install other apps", "Request install packages", PLAY_PERMISSIONS),
    "AND-PERM-ACCESSIBILITY": rule("Accessibility service", "AccessibilityService API", PLAY_HELP + "10964491"),
    "AND-PERM-SPECIAL": rule("VPN, health or body sensor access", "Permissions policy", PLAY_PERMISSIONS),
    "AND-FGS-TYPE": rule(
        "Foreground service will crash", "Foreground service types",
        "https://developer.android.com/about/versions/14/changes/fgs-types-required"),
    "AND-FGS-DECLARATION": rule("Foreground service declaration", "Foreground services", PLAY_HELP + "13392821"),
    "AND-EXPORTED": rule(
        "android:exported not set", "Android 12 behaviour changes",
        "https://developer.android.com/about/versions/12/behavior-changes-12#exported"),
    "AND-LAUNCH-CRASH": rule(
        "Likely crash on launch", "Broken functionality",
        "https://developers.google.com/admob/android/quick-start"),
    "AND-DEBUGGABLE": rule(
        "Release build is debuggable", "Release preparation",
        "https://developer.android.com/privacy-and-security/risks/android-debuggable", False),
    "AND-SIGNING": rule(
        "Release build signed with the debug key", "App signing",
        "https://developer.android.com/studio/publish/app-signing"),
    "AND-64BIT": rule(
        "64-bit libraries missing", "64-bit requirement",
        "https://developer.android.com/google/play/requirements/64-bit"),
    "AND-16KB": rule(
        "16 KB page size support", "16 KB page sizes", "https://developer.android.com/guide/practices/page-sizes"),
    "AND-BILLING-LIBRARY": rule(
        "Play Billing Library too old", "Billing Library deprecation",
        "https://developer.android.com/google/play/billing/deprecation-faq"),
    "AND-EXTERNAL-PAYMENT": rule("Payment outside Google Play Billing", "Payments policy", PLAY_HELP + "9858738"),
    "AND-ACCOUNT-DELETION": rule("Account deletion not found", "Account deletion", PLAY_HELP + "13327111"),
    "AND-FAMILIES": rule("Signs of an app for children", "Families policy", PLAY_HELP + "9893335"),
    "AND-APPLICATION-ID": rule(
        "Template application ID", "Application ID",
        "https://developer.android.com/build/configure-app-module", False),
    "AND-CLEARTEXT": rule("Cleartext traffic allowed", "Data safety, encryption in transit", PLAY_HELP + "10787469"),
    "AND-DEX": rule("Code shrinking is off", "Play developer program deadlines",
                    "https://support.google.com/googleplay/android-developer/table/12921780"),
    "COM-PRIVACY-POLICY": rule(
        "No privacy policy link found in the app", "App Review 5.1.1(i), Play User Data policy", PLAY_HELP + "10144311"),
    "COM-LINK": rule(
        "Broken or placeholder link", "App Review 2.1(a) and 1.5, Play User Data policy", GUIDELINES),
    "COM-LOCAL-URL": rule("Development server address in code", "App Review 2.1(a)", GUIDELINES),
    "COM-PLACEHOLDER": rule("Placeholder or test content", "App Review 2.1(a)", GUIDELINES),
    "COM-METADATA": rule("Store listing text", "App Review 2.3, Play Metadata policy", PLAY_HELP + "9898842"),
    "COM-SCREENSHOT": rule(
        "Store screenshots", "App Store screenshot specifications, Play preview assets",
        "https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/"),
    "COM-REVIEW-ACCESS": rule(
        "Reviewers need a way in", "App Review 2.1(a), Play sign-in details",
        "https://developer.apple.com/help/app-review/before-submitting-for-review/complete-review"),
    "COM-DATA-DISCLOSURE": rule(
        "Data collected by SDKs must be declared", "App privacy details, Play Data safety", PLAY_HELP + "10787469"),
    "COM-AI-SHARING": rule(
        "Personal data sent to third-party AI", "App Review 5.1.2(i), Play AI-Generated Content", GUIDELINES),
}

RISKS = ("high", "medium", "low")

REASON_CODES = {
    "NSPrivacyAccessedAPICategoryFileTimestamp": ("DDA9.1", "C617.1", "3B52.1", "0A2A.1"),
    "NSPrivacyAccessedAPICategorySystemBootTime": ("35F9.1", "8FFB.1", "3D61.1"),
    "NSPrivacyAccessedAPICategoryDiskSpace": ("85F4.1", "E174.1", "7D9E.1", "B728.1"),
    "NSPrivacyAccessedAPICategoryActiveKeyboards": ("3EC4.1", "54BD.1"),
    "NSPrivacyAccessedAPICategoryUserDefaults": ("CA92.1", "1C8F.1", "C56D.1", "AC6B.1"),
}
SDK_ONLY_REASONS = ("0A2A.1", "C56D.1")

# The reason most apps need, with what it claims. The developer still has to confirm it.
DRAFT_REASONS = {
    "NSPrivacyAccessedAPICategoryFileTimestamp": ("C617.1", "files inside the app, app group or CloudKit container"),
    "NSPrivacyAccessedAPICategorySystemBootTime": ("35F9.1", "measuring time between events inside the app"),
    "NSPrivacyAccessedAPICategoryDiskSpace": ("E174.1", "checking there is room before writing files"),
    "NSPrivacyAccessedAPICategoryActiveKeyboards": ("54BD.1", "adapting the app's text fields to the active keyboard"),
    "NSPrivacyAccessedAPICategoryUserDefaults": ("CA92.1", "values only this app reads and writes"),
}

REQUIRED_REASON_APIS = {
    "NSPrivacyAccessedAPICategoryUserDefaults": r"\b(?:NS)?UserDefaults\b",
    "NSPrivacyAccessedAPICategoryFileTimestamp":
        r"FileAttributeKey\.(?:creationDate|modificationDate)\b|\[\s*\.(?:creationDate|modificationDate)\s*\]"
        r"|\bNSFile(?:Creation|Modification)Date\b|\bNSURL(?:ContentModification|Creation)DateKey\b"
        r"|\.(?:contentModificationDateKey|creationDateKey)\b"
        r"|\bfileModificationDate\b|(?<![\w.])(?<!func )(?:f|l)?stat(?:at)?\s*\(\s*[^)]*&"
        r"|(?<![\w.])f?getattrlist(?:bulk|at)?\s*\(",
    "NSPrivacyAccessedAPICategorySystemBootTime": r"\.systemUptime\b|\bsystemUptime\]|\bmach_absolute_time\s*\(",
    "NSPrivacyAccessedAPICategoryDiskSpace":
        r"\bvolume(?:AvailableCapacity|TotalCapacity)\w*Key\b|\bNSURLVolume(?:AvailableCapacity|TotalCapacity)\w*Key\b"
        r"|\.systemFreeSize\b|FileAttributeKey\.systemSize\b|\[\s*\.systemSize\s*\]"
        r"|\bNSFileSystem(?:Free)?Size\b|(?<![\w.])f?statv?fs\s*\(",
    "NSPrivacyAccessedAPICategoryActiveKeyboards": r"\bactiveInputModes\b",
}

# key, risk when missing, words that only restate the resource, API pattern, other
# keys that also satisfy the API, and a pattern the same file must contain.
Usage = collections.namedtuple("Usage", "key risk resource api also near draft")
USAGE_KEYS = [
    Usage("NSCameraUsageDescription", "high", "camera",
          r"AVCaptureDevice\.requestAccess\(\s*for:\s*\.video|requestAccessForMediaType:\s*AVMediaTypeVideo"
          r"|\bAVCapture(?:VideoDataOutput|PhotoOutput|MetadataOutput|MovieFileOutput)\b|sourceType\s*[:=]\s*\.camera\b"
          r"|=\s*UIImagePickerControllerSourceTypeCamera|\bDataScannerViewController\s*\("
          r"|\bVNDocumentCameraViewController\s*\(|\bARWorldTrackingConfiguration\b|\bARFaceTrackingConfiguration\b",
          (), None, "uses the camera to [what people do with it, for example scan a ticket]."),
    Usage("NSMicrophoneUsageDescription", "high", "microphone mic",
          r"\brequestRecordPermission\b|\bAVAudioRecorder\s*\(|\[AVAudioRecorder alloc\]"
          r"|AVCaptureDevice\.requestAccess\(\s*for:\s*\.audio|requestAccessForMediaType:\s*AVMediaTypeAudio",
          (), None, "uses the microphone to [what is recorded and why]."),
    Usage("NSPhotoLibraryUsageDescription", "high", "photo photos library pictures media gallery",
          r"PHPhotoLibrary\.requestAuthorization\(\s*(?!for:\s*\.addOnly)|\[PHPhotoLibrary requestAuthorization:"
          r"|\bPHAsset\.fetchAssets\b|\[PHAsset fetchAssets|\bPHAssetCollection\.fetchAssetCollections\b",
          (), None, "reads your photo library to [what you do with the photos]."),
    Usage("NSPhotoLibraryAddUsageDescription", "high", "library gallery",
          r"\bUIImageWriteToSavedPhotosAlbum\s*\(|\bUISaveVideoAtPathToSavedPhotosAlbum\s*\("
          r"|requestAuthorization\(\s*for:\s*\.addOnly|\bPHAssetCreationRequest\b|\bcreationRequestForAsset",
          ("NSPhotoLibraryUsageDescription",), None, "saves [what is saved] to your photo library."),
    Usage("NSLocationWhenInUseUsageDescription", "high", "location gps position",
          r"\brequestWhenInUseAuthorization\b|\brequestAlwaysAuthorization\b|\bstartUpdatingLocation\s*\("
          r"|\bCLLocationUpdate\.liveUpdates\b",
          (), r"CLLocation", "uses your location to [what changes because of it]."),
    Usage("NSLocationAlwaysAndWhenInUseUsageDescription", "high", "location gps position background always",
          r"\brequestAlwaysAuthorization\b", (), r"CLLocation",
          "uses your location in the background to [why it is needed when the app is closed]."),
    Usage("NSContactsUsageDescription", "high", "contacts contact address book",
          r"\bCNContactStore\s*\(|\[CNContactStore (?:alloc|new)", (), None,
          "reads your contacts to [what you do with them]."),
    Usage("NSCalendarsFullAccessUsageDescription", "high", "calendar calendars events",
          r"\brequestFullAccessToEvents\b", (), None, "reads your calendar to [what you do with events]."),
    Usage("NSCalendarsWriteOnlyAccessUsageDescription", "high", "calendar calendars",
          r"\brequestWriteOnlyAccessToEvents\b", ("NSCalendarsFullAccessUsageDescription",), None,
          "adds [which events] to your calendar."),
    Usage("NSCalendarsUsageDescription", "high", "calendar calendars events",
          r"requestAccess\(\s*to:\s*\.event\b|requestAccessToEntityType:\s*EKEntityTypeEvent",
          ("NSCalendarsFullAccessUsageDescription",), None, "uses your calendar to [what you do with events]."),
    Usage("NSRemindersFullAccessUsageDescription", "high", "reminders reminder",
          r"\brequestFullAccessToReminders\b", (), None, "uses your reminders to [what you do with them]."),
    Usage("NSRemindersUsageDescription", "high", "reminders reminder",
          r"requestAccess\(\s*to:\s*\.reminder\b|requestAccessToEntityType:\s*EKEntityTypeReminder",
          ("NSRemindersFullAccessUsageDescription",), None, "uses your reminders to [what you do with them]."),
    Usage("NSFaceIDUsageDescription", "medium", "face id faceid biometrics biometric",
          r"\bevaluatePolicy\b", (), r"\bLAContext\b", "uses Face ID to [what it unlocks or confirms]."),
    Usage("NSSpeechRecognitionUsageDescription", "high", "speech recognition",
          r"\bSFSpeechRecognizer\b", (), None, "turns your speech into text to [what happens with the text]."),
    Usage("NSAppleMusicUsageDescription", "high", "music media library apple",
          r"\bMPMediaLibrary\.requestAuthorization\b|\bMPMediaQuery\b|\bMPMediaPickerController\s*\("
          r"|\bMusicAuthorization\.request\b", (), None, "uses your music library to [what it plays or shows]."),
    Usage("NSMotionUsageDescription", "high", "motion activity fitness sensor sensors",
          r"\bCM(?:MotionActivityManager|Pedometer|HeadphoneMotionManager)\b", (), None,
          "uses motion data to [what it measures]."),
    Usage("NSBluetoothAlwaysUsageDescription", "high", "bluetooth",
          r"\bCB(?:Central|Peripheral)Manager\s*\(|\[CB(?:Central|Peripheral)Manager alloc\]", (), None,
          "uses Bluetooth to [which device it connects to and why]."),
    Usage("NSHealthShareUsageDescription", "high", "health data",
          r"\brequestAuthorization\(\s*toShare:|requestAuthorizationToShareTypes:", (), r"\bHKHealthStore\b",
          "reads [which health data] to [what it shows you]."),
    Usage("NSHealthUpdateUsageDescription", "high", "health data",
          r"\brequestAuthorization\(\s*toShare:\s*(?!nil|\[\])|requestAuthorizationToShareTypes:\s*(?!nil)", (),
          r"\bHKHealthStore\b", "saves [which health data] to the Health app."),
    Usage("NSHomeKitUsageDescription", "high", "home homekit accessories",
          r"\bHMHomeManager\s*\(", (), None, "uses your home setup to [what it controls]."),
    Usage("NSSiriUsageDescription", "high", "siri",
          r"\brequestSiriAuthorization\b", (), None, "works with Siri to [which requests it handles]."),
    Usage("NFCReaderUsageDescription", "high", "nfc tags tag",
          r"\bNFC(?:NDEF|Tag)ReaderSession\s*\(|\[NFC(?:NDEF|Tag)ReaderSession alloc\]", (), None,
          "reads NFC tags to [what the tag does]."),
    Usage("NSUserTrackingUsageDescription", "high", "track tracking data activity",
          r"\brequestTrackingAuthorization\b", ("NSUserTrackingMarkdownUsageDescription",), None,
          "shares [which data] with [whom] to [what it is used for, for example showing ads relevant to you]."),
]
USAGE_BY_KEY = {u.key: u for u in USAGE_KEYS}

# Setup steps from each package's own documentation: package, import needed in app
# code, extra pattern needed in app code, keys.
FLUTTER_USAGE = [
    ("image_picker", None, ["NSPhotoLibraryUsageDescription"]),
    ("image_picker", r"ImageSource\.camera", ["NSCameraUsageDescription"]),
    ("camera", None, ["NSCameraUsageDescription"]),
    ("mobile_scanner", None, ["NSCameraUsageDescription"]),
    ("geolocator", None, ["NSLocationWhenInUseUsageDescription"]),
    ("local_auth", None, ["NSFaceIDUsageDescription"]),
    ("record", None, ["NSMicrophoneUsageDescription"]),
    ("speech_to_text", None, ["NSSpeechRecognitionUsageDescription", "NSMicrophoneUsageDescription"]),
    ("flutter_blue_plus", None, ["NSBluetoothAlwaysUsageDescription"]),
    ("app_tracking_transparency", r"requestTrackingAuthorization", ["NSUserTrackingUsageDescription"]),
    ("nfc_manager", None, ["NFCReaderUsageDescription"]),
    ("flutter_contacts", None, ["NSContactsUsageDescription"]),
    ("contacts_service", None, ["NSContactsUsageDescription"]),
    ("health", None, ["NSHealthShareUsageDescription", "NSHealthUpdateUsageDescription"]),
    ("permission_handler", r"Permission\.camera\b", ["NSCameraUsageDescription"]),
    ("permission_handler", r"Permission\.microphone\b", ["NSMicrophoneUsageDescription"]),
    ("permission_handler", r"Permission\.photos\b", ["NSPhotoLibraryUsageDescription"]),
    ("permission_handler", r"Permission\.contacts\b", ["NSContactsUsageDescription"]),
    ("permission_handler", r"Permission\.location(?:WhenInUse)?\b", ["NSLocationWhenInUseUsageDescription"]),
    ("permission_handler", r"Permission\.locationAlways\b", ["NSLocationAlwaysAndWhenInUseUsageDescription"]),
]
REACT_NATIVE_USAGE = [
    ("react-native-image-picker", r"\blaunchCamera\s*\(", ["NSCameraUsageDescription"]),
    ("react-native-vision-camera", None, ["NSCameraUsageDescription"]),
    ("@react-native-community/geolocation", None, ["NSLocationWhenInUseUsageDescription"]),
    ("react-native-geolocation-service", None, ["NSLocationWhenInUseUsageDescription"]),
    ("react-native-contacts", None, ["NSContactsUsageDescription"]),
    ("react-native-ble-plx", None, ["NSBluetoothAlwaysUsageDescription"]),
    ("react-native-nfc-manager", None, ["NFCReaderUsageDescription"]),
    ("react-native-tracking-transparency", None, ["NSUserTrackingUsageDescription"]),
]
# Expo config plugins write boilerplate text unless the option is set.
EXPO_USAGE = [
    ("expo-camera", "NSCameraUsageDescription", "cameraPermission"),
    ("expo-image-picker", "NSPhotoLibraryUsageDescription", "photosPermission"),
    ("expo-media-library", "NSPhotoLibraryUsageDescription", "photosPermission"),
    ("expo-location", "NSLocationWhenInUseUsageDescription", "locationWhenInUsePermission"),
    ("expo-contacts", "NSContactsUsageDescription", "contactsPermission"),
    ("expo-calendar", "NSCalendarsUsageDescription", "calendarPermission"),
    ("expo-audio", "NSMicrophoneUsageDescription", "microphonePermission"),
    ("expo-local-authentication", "NSFaceIDUsageDescription", "faceIDPermission"),
    ("expo-tracking-transparency", "NSUserTrackingUsageDescription", "userTrackingPermission"),
]
EXPO_TARGET_SDK = {53: 35, 54: 36, 55: 36, 56: 36, 57: 36, 58: 36}
# First Flutter release using each default, oldest first.
FLUTTER_TARGET_SDK = [((3, 22), 34), ((3, 27), 35), ((3, 35), 36)]
FLUTTER_NEWEST_CHECKED = (3, 50)

# First release of each major line whose repository contains a PrivacyInfo.xcprivacy
# outside tests and samples, read from the projects' git tags on REFERENCE_DATE.
SDK_MANIFESTS = {
    "alamofire": ("Alamofire", {5: "5.9.0"}),
    "afnetworking": ("AFNetworking", {}),
    "appauth": ("AppAuth", {1: "1.7.0", 2: "2.0.0"}),
    "charts": ("Charts", {5: "5.1.0"}),
    "dgcharts": ("Charts", {5: "5.1.0"}),
    "dkimagepickercontroller": ("DKImagePickerController", {4: "4.3.6"}),
    "fbsdkcorekit": ("Facebook SDK", {17: "17.0.0"}),
    "facebook-ios-sdk": ("Facebook SDK", {17: "17.0.0"}),
    "firebasecore": ("Firebase", {10: "10.22.0"}),
    "firebase-ios-sdk": ("Firebase", {10: "10.22.0"}),
    "fmdb": ("FMDB", {2: "2.7.8"}),
    "googledatatransport": ("GoogleDataTransport", {9: "9.4.0"}),
    "googlesignin": ("GoogleSignIn", {7: "7.1.0"}),
    "googlesignin-ios": ("GoogleSignIn", {7: "7.1.0"}),
    "googleutilities": ("GoogleUtilities", {7: "7.13.0"}),
    "gtmappauth": ("GTMAppAuth", {4: "4.1.0"}),
    "gtmsessionfetcher": ("GTMSessionFetcher", {3: "3.3.0"}),
    "gtm-session-fetcher": ("GTMSessionFetcher", {3: "3.3.0"}),
    "iqkeyboardmanager": ("IQKeyboardManager", {6: "6.5.13"}),
    "iqkeyboardmanagerswift": ("IQKeyboardManager", {6: "6.5.13"}),
    "kingfisher": ("Kingfisher", {7: "7.9.0"}),
    "lottie-ios": ("Lottie", {4: "4.4.0"}),
    "mbprogresshud": ("MBProgressHUD", {1: "1.2.1"}),
    "nanopb": ("nanopb", {2: "2.30910.0"}),
    "onesignal": ("OneSignal", {3: "3.12.8", 5: "5.0.5"}),
    "onesignalxcframework": ("OneSignal", {3: "3.12.8", 5: "5.0.5"}),
    "promisesobjc": ("Promises", {2: "2.4.0"}),
    "promises": ("Promises", {2: "2.4.0"}),
    "reachabilityswift": ("Reachability", {5: "5.2.0"}),
    "reachability.swift": ("Reachability", {5: "5.2.0"}),
    "realmswift": ("Realm", {10: "10.46.0"}),
    "realm-swift": ("Realm", {10: "10.46.0"}),
    "rxswift": ("RxSwift", {6: "6.8.0"}),
    "sdwebimage": ("SDWebImage", {5: "5.18.1"}),
    "snapkit": ("SnapKit", {5: "5.7.0"}),
    "starscream": ("Starscream", {4: "4.0.7"}),
    "svprogresshud": ("SVProgressHUD", {2: "2.3.0"}),
    "swift-protobuf": ("SwiftProtobuf", {1: "1.26.0"}),
    "swiftprotobuf": ("SwiftProtobuf", {1: "1.26.0"}),
    "swiftygif": ("SwiftyGif", {5: "5.4.5"}),
    "swiftyjson": ("SwiftyJSON", {5: "5.0.2"}),
    "toast-swift": ("Toast-Swift", {5: "5.1.0"}),
}

# Play Data safety types each SDK collects by default, from the vendor's own page.
# `data` is None when the page couldn't be opened or gives no fixed list.
Sdk = collections.namedtuple("Sdk", "name pattern data url tracking")
SDKS = [
    Sdk("Google Analytics for Firebase",
        r"^(?:FirebaseAnalytics\w*|Firebase/Analytics|com\.google\.firebase:firebase-analytics(?:-ktx)?|firebase_analytics|@react-native-firebase/analytics)$",
        {"Device or other IDs": "Analytics", "Approximate location": "Analytics", "App interactions": "Analytics",
         "Purchase history": "Analytics"}, "https://support.google.com/analytics/answer/11582702", False),
    Sdk("Firebase Crashlytics",
        r"^(?:FirebaseCrashlytics|Firebase/Crashlytics|com\.google\.firebase:firebase-crashlytics(?:-ktx|-ndk)?|firebase_crashlytics|@react-native-firebase/crashlytics)$",
        {"Crash logs": "Analytics", "Diagnostics": "Analytics", "Device or other IDs": "Analytics"},
        "https://firebase.google.com/docs/android/play-data-disclosure", False),
    Sdk("Firebase Performance",
        r"^(?:FirebasePerformance|Firebase/Performance|com\.google\.firebase:firebase-perf(?:-ktx)?|firebase_performance|@react-native-firebase/perf)$",
        {"Diagnostics": "Analytics", "Device or other IDs": "Analytics", "Approximate location": "Analytics"},
        "https://firebase.google.com/docs/android/play-data-disclosure", False),
    Sdk("Firebase Authentication",
        r"^(?:FirebaseAuth|Firebase/Auth|com\.google\.firebase:firebase-auth(?:-ktx)?|firebase_auth|@react-native-firebase/auth)$",
        {"User IDs": "Account management", "Email address": "Account management (if you use email sign-in)",
         "Phone number": "Account management (if you use phone sign-in)"},
        "https://firebase.google.com/docs/android/play-data-disclosure", False),
    Sdk("Firebase Cloud Messaging",
        r"^(?:FirebaseMessaging|Firebase/Messaging|com\.google\.firebase:firebase-messaging(?:-ktx)?|firebase_messaging|@react-native-firebase/messaging)$",
        {"Device or other IDs": "Developer communications"},
        "https://firebase.google.com/docs/android/play-data-disclosure", False),
    Sdk("Google Mobile Ads (AdMob)",
        r"^(?:Google-Mobile-Ads-SDK|swift-package-manager-google-mobile-ads|com\.google\.android\.gms:play-services-ads(?:-lite|-api)?|com\.google\.android\.libraries\.ads\.mobile\.sdk:ads-mobile-sdk|google_mobile_ads|react-native-google-mobile-ads)$",
        {"Approximate location": "Advertising, Analytics, Fraud prevention (shared)",
         "App interactions": "Advertising, Analytics, Fraud prevention (shared)",
         "Crash logs": "Analytics (shared)", "Diagnostics": "Analytics (shared)",
         "Device or other IDs": "Advertising, Analytics, Fraud prevention (shared)"},
        "https://developers.google.com/admob/android/privacy/play-data-disclosure", True),
    Sdk("Google Maps",
        r"^(?:GoogleMaps|ios-maps-sdk|com\.google\.android\.gms:play-services-maps|google_maps_flutter|react-native-maps)$",
        {"Crash logs": "Analytics", "Diagnostics": "Analytics", "Device or other IDs": "Analytics"},
        "https://developers.google.com/maps/documentation/android-sdk/play-data-disclosure", False),
    Sdk("OneSignal",
        r"^(?:OneSignal\w*(?:/.*)?|onesignal-ios-sdk|onesignal-xcframework|com\.onesignal:OneSignal|onesignal_flutter|react-native-onesignal)$",
        {"App interactions": "Analytics, Developer communications", "Purchase history": "Analytics (if you sell in-app)"},
        "https://documentation.onesignal.com/docs/en/google-play-data-safety-requirements", False),
    Sdk("RevenueCat",
        r"^(?:RevenueCat(?:UI)?|purchases-ios(?:-spm)?|com\.revenuecat\.purchases:purchases(?:-ui)?|purchases_flutter|react-native-purchases(?:-ui)?)$",
        {"Purchase history": "App functionality, Analytics", "Approximate location": "App functionality (country from IP)"},
        "https://www.revenuecat.com/docs/platform-resources/google-platform-resources/google-plays-data-safety", False),
    Sdk("Adjust",
        r"^(?:Adjust(?:/.*)?|ios_sdk|com\.adjust\.sdk:adjust-android|adjust_sdk|react-native-adjust)$",
        {"App interactions": "Analytics, Advertising", "Device or other IDs": "Analytics, Advertising"},
        "https://help.adjust.com/en/article/google-play-data-safety", True),
    Sdk("Sentry",
        r"^(?:Sentry(?:/.*)?|sentry-cocoa|io\.sentry:sentry-android[\w-]*|sentry_flutter|@sentry/react-native)$",
        {"Crash logs": "Analytics", "Diagnostics": "Analytics"},
        "https://docs.sentry.io/security-legal-pii/security/mobile-privacy/", False),
    Sdk("Facebook SDK",
        r"^(?:FBSDK\w+|facebook-ios-sdk|com\.facebook\.android:facebook-(?:android-sdk|core|login|marketing|share)|flutter_facebook_auth|facebook_app_events|react-native-fbsdk-next)$",
        None, "https://developers.facebook.com/docs/", True),
    Sdk("AppsFlyer", r"^(?:AppsFlyerFramework(?:/.*)?|AppsFlyerFramework(?:-\w+)?|com\.appsflyer:af-android-sdk|appsflyer_sdk|react-native-appsflyer)$",
        None, "https://support.appsflyer.com/hc/en-us/articles/4405544254481", True),
    Sdk("Branch", r"^(?:BranchSDK|Branch|ios-branch-deep-linking-attribution|io\.branch\.sdk\.android:library|flutter_branch_sdk|react-native-branch)$",
        None, "https://help.branch.io/", True),
    Sdk("AppLovin", r"^(?:AppLovinSDK|AppLovin-MAX-\w+|com\.applovin:applovin-sdk|applovin_max|react-native-applovin-max)$",
        None, "https://developers.applovin.com/", True),
    Sdk("Unity Ads", r"^(?:UnityAds|com\.unity3d\.ads:unity-ads|unity_ads_plugin)$", None, "https://docs.unity.com/ads/", True),
    Sdk("Mixpanel", r"^(?:Mixpanel(?:-swift)?|com\.mixpanel\.android:mixpanel-android|mixpanel_flutter|mixpanel-react-native)$",
        None, "https://docs.mixpanel.com/", False),
    Sdk("Amplitude", r"^(?:Amplitude(?:Swift)?|amplitude-(?:ios|swift)|com\.amplitude:(?:android-sdk|analytics-android)|amplitude_flutter|@amplitude/analytics-react-native)$",
        None, "https://amplitude.com/docs", False),
    Sdk("PostHog", r"^(?:PostHog|posthog-ios|com\.posthog:posthog-android|posthog_flutter|posthog-react-native)$",
        None, "https://posthog.com/docs", False),
    Sdk("Segment", r"^(?:Segment|Analytics|analytics-swift|com\.segment\.analytics\.(?:android|kotlin):\w+|@segment/analytics-react-native)$",
        None, "https://segment.com/docs/", False),
    Sdk("Bugsnag", r"^(?:Bugsnag|bugsnag-cocoa|com\.bugsnag:bugsnag-android|bugsnag_flutter|@bugsnag/react-native)$",
        None, "https://docs.bugsnag.com/", False),
    Sdk("Datadog", r"^(?:Datadog\w*|dd-sdk-ios|com\.datadoghq:dd-sdk-android[\w-]*|datadog_flutter_plugin|@datadog/mobile-react-native)$",
        None, "https://docs.datadoghq.com/real_user_monitoring/", False),
    Sdk("Intercom", r"^(?:Intercom|intercom-ios(?:-sp)?|io\.intercom\.android:intercom-sdk[\w-]*|intercom_flutter|@intercom/intercom-react-native)$",
        None, "https://developers.intercom.com/", False),
    Sdk("Stripe", r"^(?:Stripe\w*|stripe-ios(?:-spm)?|com\.stripe:(?:stripe-android|paymentsheet|financial-connections)|flutter_stripe|@stripe/stripe-react-native)$",
        None, "https://support.stripe.com/", False),
]

PAYMENT_SDKS = re.compile(
    r"^(?:Stripe(?:PaymentSheet|PaymentsUI|Payments|ApplePay)?|stripe-ios(?:-spm)?|com\.stripe:(?:stripe-android|paymentsheet)"
    r"|flutter_stripe|@stripe/stripe-react-native|Braintree(?:/.*)?|braintree_ios|com\.braintreepayments\.api:[\w-]+"
    r"|PayPal(?:Checkout)?|com\.paypal\.(?:checkout|android):[\w-]+|razorpay-pod|com\.razorpay:checkout|razorpay_flutter"
    r"|react-native-razorpay|Adyen(?:/.*)?|com\.adyen\.checkout:[\w-]+|SquareInAppPaymentsSDK(?:/.*)?)$")
PAYMENT_HOSTS = re.compile(
    r"https?://(?:[\w-]+\.)*(?:buy\.stripe\.com|checkout\.stripe\.com|paypal\.me|paypal\.com/(?:donate|checkoutnow|paypalme)"
    r"|buymeacoffee\.com|ko-fi\.com|patreon\.com|gumroad\.com|opencollective\.com|liberapay\.com|paddle\.com/checkout)", re.I)
AI_HOSTS = re.compile(
    r"\b(?:api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com|api\.mistral\.ai|openrouter\.ai/api"
    r"|api\.deepseek\.com|api\.x\.ai|api\.groq\.com|api\.perplexity\.ai|api\.cohere\.(?:ai|com))\b")
AI_SDKS = re.compile(
    r"^(?:OpenAI|openai|SwiftOpenAI|openai-swift|com\.aallam\.openai:openai-client\S*|com\.openai:openai-java|dart_openai"
    r"|@anthropic-ai/sdk|SwiftAnthropic|anthropic_sdk_dart|@google/gen(?:erative-)?ai|google_generative_ai|generative-ai-swift"
    r"|com\.google\.firebase:firebase-(?:ai|vertexai)|firebase_(?:ai|vertexai)|FirebaseAI\w*|FirebaseVertexAI\w*)$")


class Finding:
    def __init__(self, rule, risk, message, certainty="found", file=None, line=None, fix=None,
                 subject=None, target=None, platform=None, edit=None, evidence=None):
        if certainty == "check" and risk == "high":
            risk = "medium"
        if not RULES[rule].verified and risk == "high":
            risk = "medium"
        self.rule = rule
        self.risk = risk
        self.message = message
        self.certainty = certainty
        self.file = file
        self.line = line
        self.fix = fix
        self.subject = subject
        self.targets = [target] if target else []
        self.platform = platform
        self.edit = edit
        self.evidence = evidence or []

    @property
    def id(self):
        out = self.rule
        if self.subject:
            out += ":" + self.subject
        if self.targets:
            out += "@" + self.targets[0]
        return out

    def location(self):
        if not self.file:
            return ""
        return "%s:%d" % (self.file, self.line) if self.line else self.file

    def to_dict(self):
        r = RULES[self.rule]
        return {
            "id": self.id, "rule": self.rule, "title": r.title, "risk": self.risk,
            "certainty": self.certainty, "platform": self.platform, "targets": self.targets,
            "message": self.message, "file": self.file, "line": self.line, "fix": self.fix,
            "policy": r.policy, "source": r.url, "verified": r.verified,
            "evidence": self.evidence, "auto_fix": bool(self.edit),
        }


class Audit:
    def __init__(self, root, only_platform=None, only_target=None, excludes=()):
        self.root = root
        self.only_platform = only_platform
        self.only_target = only_target
        self.files = FileIndex(root, excludes)
        self.findings = []
        self.unresolved = []
        self.links = {}
        self.not_checked = []
        self.apps = []
        self.facts = collections.defaultdict(set)
        self.sdks = {}

    def add(self, finding):
        for f in self.findings:
            if (f.rule, f.subject, f.file, f.line) == (finding.rule, finding.subject, finding.file, finding.line):
                for t in finding.targets:
                    if t not in f.targets:
                        f.targets.append(t)
                return f
        self.findings.append(finding)
        return finding

    def unresolve(self, what, why, file=None, line=None):
        entry = (what, why, file, line)
        if entry not in self.unresolved:
            self.unresolved.append(entry)

    def skip(self, text):
        if text not in self.not_checked:
            self.not_checked.append(text)

    def sorted_findings(self):
        order = {r: i for i, r in enumerate(RISKS)}
        return sorted(self.findings, key=lambda f: (
            f.certainty != "found", order[f.risk], f.rule, f.file or "", f.line or 0, f.subject or ""))


# Directories that never hold shipped app code, or hold it for another platform.
SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "Pods", "Carthage", "build", "Build", "DerivedData",
    ".gradle", ".dart_tool", ".build", ".swiftpm", "vendor", ".symlinks", "ephemeral", ".expo",
    ".idea", ".vscode", "xcuserdata", ".next", "coverage", "__pycache__", ".fvm", ".pub-cache",
    ".cxx", ".kotlin", "web-build", ".venv", "venv", ".bundle", "SourcePackages", ".cache",
}
TEST_DIRS = {
    "test", "tests", "__tests__", "androidTest", "testFixtures", "integration_test", "test_driver",
    "e2e", "__mocks__", "__fixtures__", "Preview Content", "screenshotTest", "testDebug",
    "testRelease", "fixtures", "mocks", "benchmark", "benchmarks",
    "macrobenchmark", "baselineprofile", "baseline-profile", "storybook", ".storybook", "Storybook",
    "__e2e__", "stories", "detox", "testing",
}
# Folders in a monorepo whose code is not part of the mobile app.
NON_APP_DIRS = {
    "docs", "doc", "website", "server", "backend", "desktop", "scripts", "tools", "fastlane",
    "patches", ".github", ".circleci", "infra", "deploy", "terraform", "web", "dev-env",
}
AUX_FILE = re.compile(r"(?:Mock|Fake|Stub|Dummy|Fixture|Debug)|(?:Tests?|Spec|_test|\.test|\.spec|\.stories|\.e2e)\.\w+$|^(?:mock|fake|stub|dummy|debug)[_.A-Z-]|^(?:test|spec)\.\w+$")
MAX_TEXT = 2 * 1024 * 1024


def is_test_dir(name):
    return name in TEST_DIRS or name.endswith("Tests") or name.endswith("UITests") or name.endswith("Test")


class FileIndex:
    def __init__(self, root, excludes=()):
        self.root = root
        self.paths = []
        self._text = {}
        for dirpath, dirnames, filenames in os.walk(root):
            rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
            if rel_dir == ".":
                rel_dir = ""
            keep = []
            for d in dirnames:
                rel = posixpath.join(rel_dir, d) if rel_dir else d
                if d in SKIP_DIRS:
                    continue
                if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(d, pat) for pat in excludes):
                    continue
                if os.path.islink(os.path.join(dirpath, d)):
                    continue
                keep.append(d)
            dirnames[:] = sorted(keep)
            for name in sorted(filenames):
                rel = posixpath.join(rel_dir, name) if rel_dir else name
                if any(fnmatch.fnmatch(rel, pat) for pat in excludes):
                    continue
                self.paths.append(rel)
        self.by_name = collections.defaultdict(list)
        for rel in self.paths:
            self.by_name[posixpath.basename(rel)].append(rel)
        self.dirs = set()
        for rel in self.paths:
            d = posixpath.dirname(rel)
            while d and d not in self.dirs:
                self.dirs.add(d)
                d = posixpath.dirname(d)

    def abs(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def exists(self, rel):
        return os.path.exists(self.abs(rel))

    def is_dir(self, rel):
        return rel == "" or rel in self.dirs

    def under(self, folder, exts=None, skip_tests=True, skip_non_app=False):
        prefix = folder + "/" if folder else ""
        for rel in self.paths:
            if not rel.startswith(prefix):
                continue
            if exts and not rel.endswith(exts):
                continue
            parts = rel[len(prefix):].split("/")[:-1]
            if skip_tests and any(is_test_dir(p) for p in parts):
                continue
            if skip_non_app and any(p in NON_APP_DIRS for p in parts):
                continue
            yield rel

    def text(self, rel):
        if rel not in self._text:
            try:
                path = self.abs(rel)
                if os.path.getsize(path) > MAX_TEXT:
                    self._text[rel] = None
                else:
                    with open(path, "rb") as fh:
                        self._text[rel] = fh.read().decode("utf-8", "replace")
            except OSError:
                self._text[rel] = None
        return self._text[rel]

    def read_bytes(self, rel, limit=None):
        try:
            with open(self.abs(rel), "rb") as fh:
                return fh.read(limit) if limit else fh.read()
        except OSError:
            return None


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


class LineMap:
    def __init__(self, text):
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]

    def line(self, pos):
        return bisect.bisect_right(self.starts, pos)


LANG_BY_EXT = {
    ".swift": "swift", ".m": "c", ".mm": "c", ".h": "c", ".c": "c", ".cpp": "c",
    ".kt": "kotlin", ".kts": "kotlin", ".java": "java", ".gradle": "groovy",
    ".dart": "dart", ".js": "js", ".jsx": "js", ".ts": "js", ".tsx": "js", ".mjs": "js", ".cjs": "js",
}
NESTED_COMMENTS = {"swift", "kotlin", "dart"}
SINGLE_QUOTE_STRINGS = {"groovy", "dart", "js"}
CODE_TOKEN = re.compile(r"//|/\*|\"\"\"|'''|\"|'|`")


def _blank(segment):
    return re.sub(r"[^\n]", " ", segment)


def _string_end(text, start, quote):
    i = start + len(quote)
    n = len(text)
    if len(quote) == 3:
        j = text.find(quote, i)
        return n if j < 0 else j + 3
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == quote:
            return i + 1
        if c == "\n" and quote != "`":
            return i
        i += 1
    return n


def strip_code(text, lang):
    """Return (code, bare): comments blanked, and comments plus string contents blanked.

    Both keep every newline so line numbers still match the file.
    """
    code, bare = [], []
    i, n = 0, len(text)
    while i < n:
        m = CODE_TOKEN.search(text, i)
        if not m:
            code.append(text[i:])
            bare.append(text[i:])
            break
        code.append(text[i:m.start()])
        bare.append(text[i:m.start()])
        tok, start = m.group(), m.start()
        if tok == "//":
            end = text.find("\n", start)
            end = n if end < 0 else end
            if lang == "js" and start > 0 and text[start - 1] == ":":
                code.append(tok)
                bare.append(tok)
                i = start + 2
                continue
            seg = _blank(text[start:end])
            code.append(seg)
            bare.append(seg)
            i = end
        elif tok == "/*":
            depth, j = 1, start + 2
            while depth and j < n:
                if lang in NESTED_COMMENTS and text.startswith("/*", j):
                    depth += 1
                    j += 2
                elif text.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            seg = _blank(text[start:j])
            code.append(seg)
            bare.append(seg)
            i = j
        elif tok in ("'''", "'") and lang not in SINGLE_QUOTE_STRINGS and not (tok == "'" and lang in ("kotlin", "java", "c")):
            code.append(tok)
            bare.append(tok)
            i = start + len(tok)
        elif tok == "`" and lang != "js":
            code.append(tok)
            bare.append(tok)
            i = start + 1
        else:
            end = _string_end(text, start, tok)
            q = len(tok)
            code.append(text[start:end])
            inner = text[start + q:max(start + q, end - q)]
            closing = text[max(start + q, end - q):end]
            bare.append(tok + _blank(inner) + closing)
            i = end
    return "".join(code), "".join(bare)


DEBUG_BLOCK = {
    "swift": re.compile(r"^[ \t]*#if\s+(!?)\s*(DEBUG\b|targetEnvironment\(simulator\)|os\(macOS\)|os\(watchOS\)|os\(tvOS\)).*$", re.M),
    "c": re.compile(r"^[ \t]*#if(?:def)?\s+(!?)\s*(DEBUG|TARGET_OS_SIMULATOR|TARGET_IPHONE_SIMULATOR)\b.*$", re.M),
}
DEBUG_IF = {
    "kotlin": re.compile(r"\bif\s*\(\s*BuildConfig\.DEBUG\s*\)\s*\{"),
    "java": re.compile(r"\bif\s*\(\s*BuildConfig\.DEBUG\s*\)\s*\{"),
    "dart": re.compile(r"\bif\s*\(\s*(?:kDebugMode|kProfileMode|!kReleaseMode)\s*\)\s*\{"),
    "js": re.compile(r"\bif\s*\(\s*__DEV__\s*\)\s*\{"),
}


def _matching_brace(text, open_pos):
    depth = 0
    for j in range(open_pos, len(text)):
        c = text[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
    return len(text) - 1


def blank_debug(text, lang):
    """Blank code that only runs in debug or simulator builds."""
    if lang in DEBUG_BLOCK:
        lines = text.split("\n")
        out = []
        stack = []
        pattern = DEBUG_BLOCK[lang]
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("#if"):
                m = pattern.match(line)
                if m:
                    stack.append("debug" if not m.group(1) else "release")
                else:
                    stack.append("other")
                out.append("")
                continue
            if stripped.startswith(("#else", "#elseif", "#elif")) and stack:
                top = stack[-1]
                stack[-1] = {"debug": "release", "release": "debug"}.get(top, top)
                if stripped.startswith(("#elseif", "#elif")) and top == "release":
                    stack[-1] = "debug"
                out.append("")
                continue
            if stripped.startswith("#endif") and stack:
                stack.pop()
                out.append("")
                continue
            out.append(" " * len(line) if "debug" in stack else line)
        return "\n".join(out)
    pattern = DEBUG_IF.get(lang)
    if not pattern:
        return text
    pieces, last = [], 0
    for m in pattern.finditer(text):
        if m.start() < last:
            continue
        end = _matching_brace(text, m.end() - 1)
        pieces.append(text[last:m.start()])
        pieces.append(_blank(text[m.start():end + 1]))
        last = end + 1
    pieces.append(text[last:])
    return "".join(pieces)


PREVIEW_START = {
    "kotlin": re.compile(r"@\w*Preview\w*(?:\([^)]*\))?\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:private\s+|internal\s+)?fun\b[^{=]*\{"),
    "swift": re.compile(r"#Preview\b[^{\n]*\{|\bstruct\s+\w+\s*:\s*PreviewProvider\s*\{"),
}


def preview_ranges(bare, lang):
    """Compose and SwiftUI preview code, which never ships to users."""
    pattern = PREVIEW_START.get(lang)
    if not pattern:
        return []
    ranges = []
    for m in pattern.finditer(bare):
        if ranges and m.start() < ranges[-1][1]:
            continue
        ranges.append((m.start(), _matching_brace(bare, m.end() - 1) + 1))
    return ranges


class Source:
    """One code file, read once, with comments, debug-only and preview code removed."""

    def __init__(self, rel, text):
        self.rel = rel
        ext = os.path.splitext(rel)[1]
        self.lang = LANG_BY_EXT.get(ext, "other")
        if self.lang == "other":
            self.code = self.bare = text
        else:
            code, bare = strip_code(text, self.lang)
            code, bare = blank_debug(code, self.lang), blank_debug(bare, self.lang)
            for start, end in reversed(preview_ranges(bare, self.lang)):
                code = code[:start] + _blank(code[start:end]) + code[end:]
                bare = bare[:start] + _blank(bare[start:end]) + bare[end:]
            self.code, self.bare = code, bare
        self._lines = None

    def line(self, pos):
        if self._lines is None:
            self._lines = LineMap(self.code)
        return self._lines.line(pos)

    def search(self, pattern, strings=False):
        m = re.search(pattern, self.code if strings else self.bare)
        return (self.line(m.start()), m) if m else None


class CodeSet:
    """The source files that make up one app on one platform."""

    def __init__(self, files, rels):
        self.files = files
        self.sources = []
        seen = set()
        for rel in rels:
            if rel in seen or AUX_FILE.search(posixpath.basename(rel)):
                continue
            seen.add(rel)
            text = files.text(rel)
            if text is not None:
                self.sources.append(Source(rel, text))

    def find(self, pattern, strings=False, near=None):
        rx = re.compile(pattern)
        near_rx = re.compile(near) if near else None
        for src in self.sources:
            hay = src.code if strings else src.bare
            m = rx.search(hay)
            if not m:
                continue
            if near_rx and not near_rx.search(src.bare):
                continue
            return src.rel, src.line(m.start()), m
        return None

    def find_all(self, pattern, strings=False):
        rx = re.compile(pattern)
        for src in self.sources:
            hay = src.code if strings else src.bare
            for m in rx.finditer(hay):
                yield src.rel, src.line(m.start()), m

    def merged(self, other):
        out = CodeSet(self.files, [])
        seen = set()
        for src in self.sources + other.sources:
            if src.rel not in seen:
                seen.add(src.rel)
                out.sources.append(src)
        return out


def version_tuple(text):
    parts = re.findall(r"\d+", text or "")
    return tuple(int(p) for p in parts[:4]) if parts else None


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


class PDict(dict):
    """A dictionary from an old-style plist that remembers where each key sits."""

    def __init__(self):
        super().__init__()
        self.lines = {}
        self.start = 0
        self.end = 0


class OpenStepError(ValueError):
    pass


class OpenStepParser:
    UNQUOTED = re.compile(r"[^\s;,=(){}\"]+")

    def __init__(self, text):
        self.text = text
        self.pos = 0
        self.lines = LineMap(text)

    def parse(self):
        self.skip()
        value = self.value()
        return value

    def skip(self):
        text, n = self.text, len(self.text)
        while self.pos < n:
            c = text[self.pos]
            if c.isspace():
                self.pos += 1
            elif text.startswith("//", self.pos):
                j = text.find("\n", self.pos)
                self.pos = n if j < 0 else j
            elif text.startswith("/*", self.pos):
                j = text.find("*/", self.pos + 2)
                self.pos = n if j < 0 else j + 2
            else:
                break

    def expect(self, ch):
        self.skip()
        if self.pos >= len(self.text) or self.text[self.pos] != ch:
            raise OpenStepError("expected %r at line %d" % (ch, self.lines.line(self.pos)))
        self.pos += 1

    def value(self):
        self.skip()
        if self.pos >= len(self.text):
            raise OpenStepError("unexpected end of file")
        c = self.text[self.pos]
        if c == "{":
            return self.dictionary()
        if c == "(":
            return self.array()
        if c == '"':
            return self.quoted()
        m = self.UNQUOTED.match(self.text, self.pos)
        if not m:
            raise OpenStepError("unexpected %r at line %d" % (c, self.lines.line(self.pos)))
        self.pos = m.end()
        return m.group()

    def quoted(self):
        self.pos += 1
        out = []
        text, n = self.text, len(self.text)
        while self.pos < n:
            c = text[self.pos]
            if c == "\\" and self.pos + 1 < n:
                nxt = text[self.pos + 1]
                out.append({"n": "\n", "t": "\t", "r": "\r"}.get(nxt, nxt))
                self.pos += 2
                continue
            if c == '"':
                self.pos += 1
                return "".join(out)
            out.append(c)
            self.pos += 1
        raise OpenStepError("unterminated string")

    def dictionary(self):
        result = PDict()
        result.start = self.lines.line(self.pos)
        self.pos += 1
        while True:
            self.skip()
            if self.pos >= len(self.text):
                raise OpenStepError("unterminated dictionary")
            if self.text[self.pos] == "}":
                result.end = self.lines.line(self.pos)
                self.pos += 1
                return result
            line = self.lines.line(self.pos)
            key = self.value()
            self.expect("=")
            result[key] = self.value()
            result.lines[key] = line
            self.expect(";")

    def array(self):
        self.pos += 1
        items = []
        while True:
            self.skip()
            if self.pos < len(self.text) and self.text[self.pos] == ")":
                self.pos += 1
                return items
            items.append(self.value())
            self.skip()
            if self.pos < len(self.text) and self.text[self.pos] == ",":
                self.pos += 1


class Value:
    """A build setting or config value with where it came from."""

    def __init__(self, text, file=None, line=None, unresolved=None, note=None):
        self.text = text
        self.file = file
        self.line = line
        self.unresolved = unresolved
        self.note = note

    def __bool__(self):
        return self.text is not None and not self.unresolved

    def where(self):
        if not self.file:
            return ""
        return "%s:%d" % (self.file, self.line) if self.line else self.file


XCCONFIG_LINE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(\[[^\]]*\])?\s*=\s*(.*?)\s*;?\s*$")
VARIABLE = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_]*)(?::[^)]*)?\)|\$\{([A-Za-z_][A-Za-z0-9_]*)(?::[^}]*)?\}")


def condition_applies(cond, configuration):
    if not cond:
        return True
    for part in cond.strip("[]").split(","):
        key, _, val = part.partition("=")
        key, val = key.strip(), val.strip()
        if key == "sdk" and not fnmatch.fnmatch("iphoneos", val):
            return False
        if key == "config" and not fnmatch.fnmatch(configuration, val):
            return False
        if key == "arch" and not fnmatch.fnmatch("arm64", val):
            return False
    return True


def read_xcconfig(files, rel, configuration, seen=None):
    seen = seen or set()
    if rel in seen:
        return {}
    seen.add(rel)
    text = files.text(rel)
    out = {}
    if text is None:
        return out
    base = posixpath.dirname(rel)
    for n, raw in enumerate(text.split("\n"), 1):
        line = re.sub(r"\s//.*$|^//.*$", "", raw)
        inc = re.match(r'\s*#include\??\s+"([^"]+)"', line)
        if inc:
            target = posixpath.normpath(posixpath.join(base, inc.group(1)))
            out.update(read_xcconfig(files, target, configuration, seen))
            continue
        m = XCCONFIG_LINE.match(line)
        if m and condition_applies(m.group(2), configuration):
            out[m.group(1)] = (m.group(3), rel, n)
    return out


class Settings:
    def __init__(self, layers, builtins):
        self.layers = [layer for layer in layers if layer]
        self.builtins = builtins

    def raw(self, key, below=None):
        top = len(self.layers) if below is None else below
        for i in range(top - 1, -1, -1):
            if key in self.layers[i]:
                return i, self.layers[i][key]
        return None, None

    def get(self, key, below=None, depth=0):
        index, entry = self.raw(key, below)
        if entry is None:
            if key in self.builtins:
                return Value(self.builtins[key])
            return Value(None)
        text, file, line = entry
        if not isinstance(text, str):
            text = " ".join(text)
        missing = []

        def sub(m):
            name = m.group(1) or m.group(2)
            if name == "inherited":
                inner = self.get(key, index, depth + 1)
                return inner.text or ""
            if depth > 12:
                missing.append(name)
                return m.group()
            inner = self.get(name, None, depth + 1)
            if inner.text is None:
                missing.append(name)
                return m.group()
            if inner.unresolved:
                missing.append(inner.unresolved)
            return inner.text

        text = VARIABLE.sub(sub, text).strip()
        if text.startswith('"') and text.endswith('"') and len(text) > 1:
            text = text[1:-1]
        return Value(text, file, line, ", ".join(missing) if missing else None)


def pbx_settings(build_settings, pbx_rel, configuration):
    out = {}
    if not isinstance(build_settings, dict):
        return out
    for key, value in build_settings.items():
        name, _, cond = key.partition("[")
        if cond and not condition_applies("[" + cond, configuration):
            continue
        if cond and name in out:
            continue
        line = build_settings.lines.get(key) if isinstance(build_settings, PDict) else None
        out[name] = (value, pbx_rel, line)
    return out


def plist_key_lines(text):
    lines = {}
    if not text:
        return lines
    depth = 0
    for n, line in enumerate(text.split("\n"), 1):
        for m in re.finditer(r"<(/?)(dict|array)\s*(/?)>|<key>([^<]*)</key>", line):
            if m.group(4) is not None:
                if depth == 1 and m.group(4) not in lines:
                    lines[m.group(4)] = n
            elif m.group(3):
                continue
            elif m.group(1):
                depth -= 1
            else:
                depth += 1
    return lines


def load_plist(files, rel):
    data = files.read_bytes(rel)
    if data is None:
        return None, {}, "can't read the file"
    try:
        value = plistlib.loads(data)
    except Exception as exc:  # plistlib raises several unrelated types
        return None, {}, "not a valid property list (%s)" % exc.__class__.__name__
    text = data.decode("utf-8", "replace") if data.lstrip().startswith(b"<") else ""
    return value, plist_key_lines(text), None


class IosTarget:
    def __init__(self):
        self.name = None
        self.project = None
        self.project_dir = ""
        self.framework = "native"
        self.app_root = ""
        self.configuration = None
        self.settings = None
        self.plist = {}
        self.plist_file = None
        self.generated_keys = set()
        self.sources = []
        self.resources = []
        self.synchronized = []
        self.uses_sync = False
        self.manifests = []
        self.packages = []
        self.target_obj = None


def pbx_parse(files, rel):
    text = files.text(rel)
    if text is None:
        return None, "can't read the file"
    try:
        root = OpenStepParser(text).parse()
    except OpenStepError as exc:
        return None, str(exc)
    if not isinstance(root, dict) or "objects" not in root:
        return None, "no objects section"
    return root, None


def choose_configuration(names, wanted=None):
    if wanted and wanted in names:
        return wanted
    if "Release" in names:
        return "Release"
    for n in names:
        if "release" in n.lower() or "prod" in n.lower():
            return n
    return names[-1] if names else None


def file_ref_paths(objects, project_dir):
    parent = {}
    for oid, obj in objects.items():
        if isinstance(obj, dict) and obj.get("isa") in ("PBXGroup", "PBXVariantGroup", "XCVersionGroup"):
            for child in obj.get("children", []):
                parent[child] = oid
    cache = {}

    def path_of(oid, depth=0):
        if oid in cache:
            return cache[oid]
        obj = objects.get(oid)
        if not isinstance(obj, dict) or depth > 50:
            return None
        tree = obj.get("sourceTree", "<group>")
        own = obj.get("path", "")
        if tree == "<group>":
            base = path_of(parent[oid], depth + 1) if oid in parent else project_dir
            result = None if base is None else posixpath.normpath(posixpath.join(base, own)) if own else base
        elif tree == "SOURCE_ROOT":
            result = posixpath.normpath(posixpath.join(project_dir, own))
        else:
            result = None
        if result is not None and (result.startswith("../") or result == ".."):
            result = None
        if result == ".":
            result = ""
        cache[oid] = result
        return result

    return path_of


def read_ios_project(audit, pbx_rel, wanted_config=None):
    files = audit.files
    root, error = pbx_parse(files, pbx_rel)
    xcodeproj = posixpath.dirname(pbx_rel)
    if error:
        audit.unresolve("Xcode project %s" % xcodeproj, "couldn't parse project.pbxproj: %s" % error, pbx_rel)
        return []
    objects = root["objects"]
    project = objects.get(root.get("rootObject"), {})
    project_dir = posixpath.dirname(xcodeproj)
    if project.get("projectDirPath"):
        project_dir = posixpath.normpath(posixpath.join(project_dir, project["projectDirPath"]))
        project_dir = "" if project_dir == "." else project_dir
    path_of = file_ref_paths(objects, project_dir)

    def config_list(oid):
        lst = objects.get(oid, {})
        return [objects.get(c, {}) for c in lst.get("buildConfigurations", [])]

    project_configs = config_list(project.get("buildConfigurationList"))
    names = [c.get("name") for c in project_configs if c.get("name")]
    configuration = choose_configuration(names, wanted_config)

    def layers_for(configs):
        for c in configs:
            if c.get("name") == configuration:
                base = c.get("baseConfigurationReference")
                xc = path_of(base) if base else None
                return [read_xcconfig(files, xc, configuration) if xc else {},
                        pbx_settings(c.get("buildSettings", {}), pbx_rel, configuration)]
        return [{}, {}]

    project_layers = layers_for(project_configs)
    targets_by_id = {oid: obj for oid, obj in objects.items()
                     if isinstance(obj, dict) and obj.get("isa") == "PBXNativeTarget"}

    def phase_files(target, isa):
        out = []
        for ph in target.get("buildPhases", []):
            phase = objects.get(ph, {})
            if phase.get("isa") != isa:
                continue
            for bf in phase.get("files", []):
                ref = objects.get(bf, {}).get("fileRef")
                if not ref:
                    continue
                obj = objects.get(ref, {})
                if obj.get("isa") == "PBXVariantGroup":
                    for child in obj.get("children", []):
                        p = path_of(child)
                        if p is not None:
                            out.append(p)
                else:
                    p = path_of(ref)
                    if p is not None:
                        out.append(p)
        return out

    def synchronized_files(target_id, target):
        out = []
        for gid in target.get("fileSystemSynchronizedGroups", []):
            group = objects.get(gid, {})
            folder = path_of(gid)
            if folder is None:
                continue
            excluded = set()
            for ex in group.get("exceptions", []):
                exc = objects.get(ex, {})
                if exc.get("target") == target_id:
                    for m in exc.get("membershipExceptions", []):
                        excluded.add(posixpath.normpath(posixpath.join(folder, m)))
            for rel in files.under(folder, skip_tests=False):
                if rel in excluded or any(rel.startswith(e + "/") for e in excluded):
                    continue
                out.append(rel)
        return out

    local_packages = {}
    for oid, obj in objects.items():
        if isinstance(obj, dict) and obj.get("isa") == "XCLocalSwiftPackageReference":
            p = posixpath.normpath(posixpath.join(project_dir, obj.get("relativePath", obj.get("path", ""))))
            if not p.startswith(".."):
                local_packages[oid] = "" if p == "." else p

    def package_sources(target):
        out = []
        names = []
        for pid in target.get("packageProductDependencies", []):
            dep = objects.get(pid, {})
            names.append(dep.get("productName", ""))
            pkg = dep.get("package")
            folders = [local_packages[pkg]] if pkg in local_packages else (
                list(local_packages.values()) if not pkg else [])
            for folder in folders:
                src = posixpath.join(folder, "Sources") if folder else "Sources"
                specific = posixpath.join(src, dep.get("productName", ""))
                pick = specific if files.is_dir(specific) else src
                out.extend(files.under(pick, (".swift", ".m", ".mm", ".h")))
        return out, names

    results = []
    skipped = []
    for oid, target in targets_by_id.items():
        product = target.get("productType", "")
        name = target.get("name", "?")
        if product != "com.apple.product-type.application":
            continue
        t = IosTarget()
        t.name = name
        t.project = xcodeproj
        t.project_dir = project_dir
        t.configuration = configuration
        target_layers = layers_for(config_list(target.get("buildConfigurationList")))
        builtins = {
            "SRCROOT": ".", "PROJECT_DIR": ".", "SOURCE_ROOT": ".",
            "TARGET_NAME": name, "PROJECT_NAME": posixpath.basename(xcodeproj)[:-10],
            "CONFIGURATION": configuration or "Release", "PLATFORM_NAME": "iphoneos",
            "EFFECTIVE_PLATFORM_NAME": "-iphoneos", "PRODUCT_NAME": name, "DEVELOPMENT_LANGUAGE": "en",
            "PRODUCT_MODULE_NAME": re.sub(r"\W", "_", name),
        }
        t.settings = Settings(project_layers + target_layers, builtins)
        sdk = (t.settings.get("SDKROOT").text or "").lower()
        platforms = (t.settings.get("SUPPORTED_PLATFORMS").text or "").lower()
        if sdk in ("macosx", "watchos", "appletvos", "xros") or (
                sdk == "auto" and platforms and "iphoneos" not in platforms):
            skipped.append("%s (%s)" % (name, sdk if sdk != "auto" else platforms))
            continue
        t.target_obj = target
        t.uses_sync = bool(target.get("fileSystemSynchronizedGroups"))
        members = phase_files(target, "PBXSourcesBuildPhase") + phase_files(target, "PBXResourcesBuildPhase")
        synced = synchronized_files(oid, target)
        seen_deps = set()
        stack = [target]
        packages = []
        while stack:
            current = stack.pop()
            pkg_src, pkg_names = package_sources(current)
            members.extend(pkg_src)
            packages.extend(pkg_names)
            for dep_id in current.get("dependencies", []):
                dep_target_id = objects.get(dep_id, {}).get("target")
                dep_target = targets_by_id.get(dep_target_id)
                if not dep_target or dep_target_id in seen_deps:
                    continue
                seen_deps.add(dep_target_id)
                kind = dep_target.get("productType", "")
                if "framework" in kind or "library" in kind:
                    members.extend(phase_files(dep_target, "PBXSourcesBuildPhase"))
                    members.extend(synchronized_files(dep_target_id, dep_target))
                    stack.append(dep_target)
        all_members = members + synced
        t.sources = [p for p in all_members if p.endswith((".swift", ".m", ".mm", ".h", ".c", ".cpp"))]
        t.resources = [p for p in all_members if not p.endswith((".swift", ".m", ".mm", ".h", ".c", ".cpp"))]
        t.manifests = sorted({p for p in all_members if p.endswith("PrivacyInfo.xcprivacy")})
        t.synchronized = [path_of(g) for g in target.get("fileSystemSynchronizedGroups", []) if path_of(g) is not None]
        t.packages = packages
        load_target_plist(audit, t)
        results.append(t)
    for s in skipped:
        audit.skip("Non-iOS app target %s in %s: only iOS and iPadOS apps are audited." % (s, xcodeproj))
    return results


def load_target_plist(audit, t):
    files = audit.files
    plist_path = t.settings.get("INFOPLIST_FILE")
    merged = {}
    if plist_path.text:
        if plist_path.unresolved:
            audit.unresolve("Info.plist of %s" % t.name, "INFOPLIST_FILE uses %s" % plist_path.unresolved,
                            plist_path.file, plist_path.line)
        else:
            rel = posixpath.normpath(posixpath.join(t.project_dir, plist_path.text))
            if files.exists(rel) and not plist_path.text.startswith("/"):
                value, lines, error = load_plist(files, rel)
                if error:
                    audit.unresolve("Info.plist of %s" % t.name, error, rel)
                elif isinstance(value, dict):
                    t.plist_file = rel
                    for k, v in value.items():
                        merged[k] = Value(v, rel, lines.get(k))
            else:
                audit.unresolve("Info.plist of %s" % t.name, "INFOPLIST_FILE points to %s, which isn't in the repo" % rel,
                                plist_path.file, plist_path.line)
    if (t.settings.get("GENERATE_INFOPLIST_FILE").text or "").upper() == "YES" or not plist_path.text:
        for layer in t.settings.layers:
            for key in layer:
                if key.startswith("INFOPLIST_KEY_"):
                    plist_key = key[len("INFOPLIST_KEY_"):]
                    v = t.settings.get(key)
                    if plist_key not in merged:
                        merged[plist_key] = Value(v.text, v.file, v.line, v.unresolved)
                        t.generated_keys.add(plist_key)
    t.plist = merged


def plist_value(t, key):
    v = t.plist.get(key)
    if v is None:
        return None
    if isinstance(v.text, str):
        resolved = VARIABLE.sub(lambda m: t.settings.get(m.group(1) or m.group(2)).text or m.group(), v.text)
        return Value(resolved, v.file, v.line, v.unresolved)
    return v


def norm_key(name):
    return re.sub(r"[-_.]", "", name).lower()


class Catalog:
    """The parts of a Gradle version catalog this script needs."""

    def __init__(self, files, rel):
        self.rel = rel
        self.versions = {}
        self.libraries = {}
        self.plugins = {}
        self.bundles = {}
        text = files.text(rel) if rel else None
        if not text:
            return
        section = None
        for n, raw in enumerate(text.split("\n"), 1):
            line = re.sub(r"(?:^|\s)#.*$", "", raw).strip()
            sec = re.match(r"^\[([\w-]+)\]", line)
            if sec:
                section = sec.group(1)
                continue
            m = re.match(r'^([\w.-]+)\s*=\s*(.+)$', line)
            if not m:
                continue
            key, value = norm_key(m.group(1)), m.group(2).strip()
            if section == "versions":
                q = re.search(r'"([^"]*)"', value)
                if q:
                    self.versions[key] = (q.group(1), rel, n)
            elif section in ("libraries", "plugins"):
                entry = self._entry(value, section)
                if entry:
                    (self.libraries if section == "libraries" else self.plugins)[key] = entry + (rel, n)
            elif section == "bundles":
                self.bundles[key] = [norm_key(x) for x in re.findall(r'"([^"]+)"', value)]

    def _entry(self, value, section):
        if value.startswith('"'):
            parts = value.strip('"').split(":")
            if section == "plugins":
                return parts[0], parts[1] if len(parts) > 1 else None
            if len(parts) >= 2:
                return ":".join(parts[:2]), parts[2] if len(parts) > 2 else None
            return None
        fields = dict(re.findall(r'([\w.]+)\s*=\s*"([^"]*)"', value))
        version = fields.get("version") or fields.get("version.strictly") or fields.get("version.prefer") \
            or fields.get("version.require")
        ref = fields.get("version.ref")
        if ref:
            version = self.versions.get(norm_key(ref), (None,))[0]
        if section == "plugins":
            return fields.get("id"), version
        module = fields.get("module") or (
            "%s:%s" % (fields["group"], fields["name"]) if "group" in fields and "name" in fields else None)
        return (module, version) if module else None


GRADLE_DEP = re.compile(
    r"\b(implementation|api|compileOnly|runtimeOnly|releaseImplementation|releaseApi|"
    r"[a-z]\w*(?:Release)?Implementation|kapt|ksp|coreLibraryDesugaring)\b\s*\(?\s*"
    r"(?:platform\(\s*)?(?:(['\"])([^'\"\n]+)\2|(libs\.[\w.]+))")
NON_SHIPPING_CONFIG = re.compile(r"^(?:test|androidTest|debug|testFixtures|lint|detekt|ktlint|kapt|ksp|screenshotTest)", re.I)


class Gradle:
    """One Android build: the root folder, its catalog, properties and modules."""

    def __init__(self, audit, root):
        self.audit = audit
        self.files = audit.files
        self.root = root
        cat = posixpath.join(root, "gradle/libs.versions.toml")
        self.catalog = Catalog(self.files, cat if self.files.exists(cat) else None)
        self.props = {}
        for name in ("gradle.properties",):
            rel = posixpath.join(root, name)
            text = self.files.text(rel) if self.files.exists(rel) else None
            for n, line in enumerate((text or "").split("\n"), 1):
                m = re.match(r"^\s*([\w.\-]+)\s*[=:]\s*(.*?)\s*$", line)
                if m and not line.lstrip().startswith(("#", "!")):
                    self.props[m.group(1)] = (m.group(2), rel, n)
        self.root_build = None
        for name in ("build.gradle.kts", "build.gradle"):
            rel = posixpath.join(root, name)
            if self.files.exists(rel):
                self.root_build = rel
                break
        folders = {"buildSrc", "build-logic", "gradle/build-logic", "build-conventions"}
        for name in ("settings.gradle", "settings.gradle.kts"):
            rel = posixpath.join(root, name) if root else name
            text = self.files.text(rel) if self.files.exists(rel) else None
            for m in re.finditer(r"""includeBuild\s*\(?\s*["']([^"'$]+)["']""", text or ""):
                folders.add(posixpath.normpath(m.group(1)))
        self.logic = [rel for folder in sorted(folders) if not folder.startswith("..")
                      for rel in self.files.under(posixpath.join(root, folder) if root else folder,
                                                  (".kt", ".kts", ".gradle", ".groovy", ".java"))]

    def code(self, rel):
        text = self.files.text(rel) or ""
        lang = "kotlin" if rel.endswith((".kts", ".kt")) else "groovy"
        return strip_code(text, lang)[0]

    def lookup_name(self, name):
        """Find an ext/extra property, gradle.properties entry or constant called `name`."""
        if name in self.props:
            v, f, n = self.props[name]
            return Value(v, f, n)
        candidates = ([self.root_build] if self.root_build else []) + self.logic
        pattern = re.compile(
            r"(?:\b%s\b\s*(?:=|:)\s*|extra\[\s*\"%s\"\s*\]\s*=\s*|set\(\s*\"%s\"\s*,\s*|val\s+%s\s+by\s+extra\(\s*)"
            r"(['\"]?)([\w.\-]+)\1" % ((re.escape(name),) * 4))
        found = []
        for rel in candidates:
            code = self.code(rel)
            for m in pattern.finditer(code):
                found.append(Value(m.group(2), rel, line_of(code, m.start())))
        values = {v.text for v in found}
        if len(values) == 1:
            return found[0]
        if len(values) > 1:
            return Value(None, found[0].file, found[0].line, "%s has %d different values" % (name, len(values)))
        return Value(None, unresolved="%s isn't defined in the repo" % name)

    def evaluate(self, expr, file, line, framework_hint=None):
        expr = expr.strip().rstrip(";").strip()
        expr = re.sub(r"\.(?:get|toInt|toInteger|toString|orNull)\(\)|\.get\(\)|\s+as\s+\w+$", "", expr)
        expr = re.sub(r"^(?:Integer\.parseInt|Integer\.valueOf|\w+\.toInteger)\((.*)\)$", r"\1", expr).strip()
        expr = re.sub(r"\.toInt\(\)$", "", expr)
        lit = re.match(r"^['\"]?(\d+)['\"]?$", expr)
        if lit:
            return Value(lit.group(1), file, line)
        rel = re.match(r"^release\(\s*(\d+)\s*\)", expr)
        if rel:
            return Value(rel.group(1), file, line)
        cat = re.match(r"^libs\.versions\.([\w.]+)$", expr)
        if cat:
            hit = self.catalog.versions.get(norm_key(cat.group(1)))
            if hit:
                return Value(hit[0], hit[1], hit[2])
            return Value(None, file, line, "%s isn't in the version catalog" % expr)
        if expr.startswith("flutter."):
            return Value(None, file, line, "flutter:" + expr.split(".", 1)[1])
        prop = re.match(r"""^(?:providers\.gradleProperty|findProperty|project\.findProperty|property|project\.property)\(\s*["']([\w.\-]+)["']\s*\)""", expr)
        if prop:
            return self.lookup_name(prop.group(1))
        name = re.match(r"^(?:rootProject\.extra\[\"|(?:[A-Za-z_]\w*\.)*)([A-Za-z_]\w*)\"?\]?$", expr)
        if name:
            found = self.lookup_name(name.group(1))
            if found.text is not None and not re.match(r"^\d+$", found.text):
                return self.evaluate(found.text, found.file, found.line)
            return found
        return Value(None, file, line, "can't evaluate `%s`" % expr)


def block(code, opener, start=0, end=None):
    """Return (body_start, body_end) of the first `opener {` block, or None."""
    end = len(code) if end is None else end
    rx = re.compile(opener + r"\s*\{")
    m = rx.search(code, start, end)
    if not m:
        return None
    close = _matching_brace(code, m.end() - 1)
    return m.end(), close


def release_block(code):
    types = block(code, r"\bbuildTypes")
    if not types:
        return None
    return block(code, r"(?:\brelease\b|getByName\(\s*[\"']release[\"']\s*\)|named\(\s*[\"']release[\"']\s*\))",
                 types[0], types[1])


class AndroidModule:
    def __init__(self):
        self.dir = None
        self.build_file = None
        self.gradle = None
        self.framework = "native"
        self.app_root = ""
        self.closure = []
        self.manifests = []
        self.target_sdk = Value(None)
        self.application_id = Value(None)
        self.deps = []
        self.form_factor = "phone"


ANDROID_APP_PLUGIN = re.compile(
    r"""com\.android\.application|\bid\s*\(?\s*["'][\w.]*(?:android[.-]?application|application[.-]?android)[\w.]*["']"""
    r"""|alias\(\s*libs\.plugins\.([\w.]+)\s*\)|\bapplicationId\b""")


def is_android_app(gradle, code):
    code = "\n".join(line for line in code.split("\n") if not re.search(r"\bapply\s*\(?\s*false", line))
    for m in ANDROID_APP_PLUGIN.finditer(code):
        if m.group(1):
            plugin = gradle.catalog.plugins.get(norm_key(m.group(1)))
            plugin_id = plugin[0] if plugin else m.group(1)
            if plugin_id and (plugin_id == "com.android.application" or
                              re.search(r"android[.-]?application", plugin_id, re.I)):
                return True
            continue
        return True
    return False


def module_dependencies(gradle, code, module_dir, all_modules):
    deps = set()
    for m in re.finditer(r"""project\(\s*(?:path\s*[:=]\s*)?["'](:[\w\-:.]+)["']""", code):
        deps.add(posixpath.join(gradle.root, m.group(1).strip(":").replace(":", "/")) if gradle.root
                 else m.group(1).strip(":").replace(":", "/"))
    by_accessor = {}
    for mod in all_modules:
        rel = mod[len(gradle.root) + 1:] if gradle.root else mod
        by_accessor[norm_key(rel.replace("/", "."))] = mod
    for m in re.finditer(r"\bprojects\.([\w.]+)", code):
        hit = by_accessor.get(norm_key(m.group(1)))
        if hit:
            deps.add(hit)
    return deps


def gradle_dependencies(gradle, code, build_rel):
    out = []
    for m in GRADLE_DEP.finditer(code):
        config = m.group(1)
        if NON_SHIPPING_CONFIG.match(config):
            continue
        line = line_of(code, m.start())
        if m.group(3):
            parts = m.group(3).split(":")
            if len(parts) >= 2:
                version = parts[2] if len(parts) > 2 else None
                if version and version.startswith("$"):
                    resolved = gradle.lookup_name(version.strip("${}").split(".")[-1])
                    version = resolved.text
                out.append((":".join(parts[:2]), version, build_rel, line))
        elif m.group(4):
            accessor = m.group(4)[5:]
            if accessor.startswith("bundles."):
                for lib in gradle.catalog.bundles.get(norm_key(accessor[8:]), []):
                    entry = gradle.catalog.libraries.get(lib)
                    if entry:
                        out.append((entry[0], entry[1], build_rel, line))
            else:
                entry = gradle.catalog.libraries.get(norm_key(accessor))
                if entry:
                    out.append((entry[0], entry[1], build_rel, line))
    return out


ANDROID_NS = "http://schemas.android.com/apk/res/android"
TOOLS_NS = "http://schemas.android.com/tools"


class ManifestNode:
    def __init__(self, tag, attrs, line, col, parent):
        self.tag = tag
        self.attrs = attrs
        self.line = line
        self.col = col
        self.parent = parent
        self.children = []

    def get(self, name):
        return self.attrs.get("{%s}%s" % (ANDROID_NS, name))

    def tool(self, name):
        return self.attrs.get("{%s}%s" % (TOOLS_NS, name))

    def iter(self, tag=None):
        for child in self.children:
            if tag is None or child.tag == tag:
                yield child
            for sub in child.iter(tag):
                yield sub


def parse_manifest(text):
    parser = expat.ParserCreate(namespace_separator="}")
    root = ManifestNode("#root", {}, 0, 0, None)
    stack = [root]

    def start(name, attrs):
        tag = name.split("}")[-1]
        fixed = {}
        for k, v in attrs.items():
            fixed["{" + k if "}" in k else k] = v
        node = ManifestNode(tag, fixed, parser.CurrentLineNumber, parser.CurrentColumnNumber, stack[-1])
        stack[-1].children.append(node)
        stack.append(node)

    def end(name):
        stack.pop()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(text.encode("utf-8"), True)
    return root


class Manifest:
    def __init__(self, rel, root):
        self.rel = rel
        self.root = root


def load_manifest(audit, rel):
    text = audit.files.text(rel)
    if text is None:
        return None
    try:
        return Manifest(rel, parse_manifest(text))
    except expat.ExpatError as exc:
        audit.unresolve("Manifest %s" % rel, "not valid XML (%s)" % exc, rel)
        return None


class App:
    def __init__(self, root, framework):
        self.root = root
        self.framework = framework
        self.name = posixpath.basename(root) or "."
        self.ios = []
        self.ios_expo = False
        self.android = []
        self.android_expo = False
        self.deps = {"ios": [], "android": [], "shared": []}
        self.shared_files = []
        self.config = None
        self.config_file = None
        self.config_text = None
        self.package_versions = {}

    def label(self):
        return {"native": "native", "flutter": "Flutter", "react-native": "React Native",
                "expo": "Expo"}[self.framework]

    def platforms(self):
        out = []
        if self.ios or self.ios_expo:
            out.append("ios")
        if self.android or self.android_expo:
            out.append("android")
        return out


SAMPLE_DIR = re.compile(r"(?:^|/)(?:[\w-]*[-_])?(?:[Ee]xamples?|[Dd]emos?|[Ss]amples?|[Ss]andbox|[Pp]layground|[Cc]atalog|"
                        r"[Ss]howcase)(?:[-_][\w-]*)?(?:/|$)")


def in_test_dir(rel):
    return any(is_test_dir(p) for p in rel.split("/")[:-1])


def in_test_or_sample(rel):
    return in_test_dir(rel) or bool(SAMPLE_DIR.search(posixpath.dirname(rel)))


def yaml_section(text, name):
    """Return the lines of a top-level YAML block such as `dependencies:`."""
    m = re.search(r"^%s:\s*$" % re.escape(name), text, re.M)
    if not m:
        return []
    out = []
    start_line = line_of(text, m.start())
    for n, line in enumerate(text[m.end():].split("\n")[1:], start_line + 1):
        if line and not line[0].isspace() and not line.startswith("#"):
            break
        out.append((n, line))
    return out


def pubspec_packages(text):
    deps = {}
    for n, line in yaml_section(text, "dependencies"):
        m = re.match(r"^  ([a-z0-9_]+):", line)
        if m:
            deps[m.group(1)] = n
    return deps


def is_flutter_app(text):
    if not re.search(r"^\s+flutter:\s*\n\s+sdk:\s*flutter", text, re.M):
        return False
    flutter_block = "\n".join(line for _, line in yaml_section(text, "flutter"))
    return not re.search(r"^\s+plugin:", flutter_block, re.M)


def load_json(files, rel):
    text = files.text(rel)
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def json_key_line(text, key):
    m = re.search(r'"%s"\s*:' % re.escape(key), text or "")
    return line_of(text, m.start()) if m else None


EXPO_CONFIGS = ("app.json", "app.config.js", "app.config.ts", "app.config.mjs", "app.config.cjs")


def discover(audit, wanted_config=None):
    files = audit.files
    apps = {}
    flutter_roots, rn_roots = [], []
    for rel in files.by_name.get("pubspec.yaml", []):
        if in_test_or_sample(rel):
            continue
        text = files.text(rel) or ""
        if is_flutter_app(text):
            root = posixpath.dirname(rel)
            if files.is_dir(posixpath.join(root, "ios") if root else "ios") or \
                    files.is_dir(posixpath.join(root, "android") if root else "android"):
                flutter_roots.append(root)
                app = apps[root] = App(root, "flutter")
                app.deps["shared"] = [(name, None, rel, n) for name, n in pubspec_packages(text).items()]
                lock = posixpath.join(root, "pubspec.lock") if root else "pubspec.lock"
                lock_text = files.text(lock) if files.exists(lock) else ""
                for m in re.finditer(r'^  ([a-z0-9_]+):\n(?:    .*\n)*?    version: "([^"]+)"', lock_text or "", re.M):
                    app.package_versions[m.group(1)] = m.group(2)
                app.shared_files = list(files.under(posixpath.join(root, "lib") if root else "lib", (".dart",)))
    for rel in files.by_name.get("package.json", []):
        if in_test_or_sample(rel):
            continue
        data = load_json(files, rel)
        if not isinstance(data, dict):
            continue
        deps = data.get("dependencies") or {}
        if "react-native" not in deps and "expo" not in deps:
            continue
        root = posixpath.dirname(rel)
        join = (lambda *p: posixpath.join(root, *p)) if root else posixpath.join
        has_ios = files.is_dir(join("ios"))
        has_android = files.is_dir(join("android"))
        config = next((join(c) for c in EXPO_CONFIGS if files.exists(join(c))), None)
        if not (has_ios or has_android or config):
            continue
        framework = "expo" if "expo" in deps else "react-native"
        rn_roots.append(root)
        app = apps[root] = App(root, framework)
        text = files.text(rel) or ""
        app.deps["shared"] = [(name, str(ver), rel, json_key_line(text, name)) for name, ver in deps.items()]
        app.package_versions = {name: str(ver) for name, ver in deps.items()}
        if config:
            app.config_file = config
            app.config_text = files.text(config) or ""
            if config.endswith(".json"):
                parsed = load_json(files, config)
                app.config = parsed.get("expo", parsed) if isinstance(parsed, dict) else None
        if framework == "expo" and config:
            app.ios_expo = not has_ios
            app.android_expo = not has_android
        for code in files.under(root, (".js", ".jsx", ".ts", ".tsx"), skip_non_app=True):
            inner = code[len(root) + 1:] if root else code
            if inner.split("/")[0] in ("ios", "android"):
                continue
            if re.search(r"(?:\.config|\.d|metro|babel|jest|eslint|webpack|rollup|prettier)\.\w+$", code):
                continue
            app.shared_files.append(code)

    def owner(rel, sub):
        for root in sorted(flutter_roots + rn_roots, key=len, reverse=True):
            prefix = (root + "/" if root else "") + sub + "/"
            if rel.startswith(prefix):
                return apps[root]
        return None

    samples = set()
    for rel in files.paths:
        if not rel.endswith(".xcodeproj/project.pbxproj") or in_test_dir(rel):
            continue
        if in_test_or_sample(rel):
            samples.add(posixpath.dirname(rel))
            continue
        if "/Pods/" in "/" + rel or rel.count(".xcodeproj/") > 1:
            continue
        app = owner(rel, "ios")
        if app is None:
            root = posixpath.dirname(posixpath.dirname(rel))
            key = "ios:" + rel
            app = apps.setdefault(key, App(root, "native"))
        for t in read_ios_project(audit, rel, wanted_config):
            t.framework = app.framework
            t.app_root = app.root
            if audit.only_target and t.name != audit.only_target:
                continue
            app.ios.append(t)
            add_ios_deps(audit, app, t)

    gradle_roots = {}
    for rel in files.paths:
        if not rel.endswith(("/build.gradle", "/build.gradle.kts")) and rel not in ("build.gradle", "build.gradle.kts"):
            continue
        if in_test_dir(rel) or re.search(r"(?:^|/)(?:buildSrc|build-logic)/", rel):
            continue
        module_dir = posixpath.dirname(rel)
        sample = in_test_or_sample(rel)
        root = module_dir
        while True:
            if any(files.exists(posixpath.join(root, s) if root else s) for s in ("settings.gradle", "settings.gradle.kts")):
                break
            if not root:
                root = posixpath.dirname(module_dir)
                break
            root = posixpath.dirname(root)
        if root not in gradle_roots:
            gradle_roots[root] = Gradle(audit, root)
        gradle = gradle_roots[root]
        code = gradle.code(rel)
        if not is_android_app(gradle, code) or re.search(r"com\.android\.(?:library|test|dynamic-feature)", code):
            continue
        if sample:
            samples.add(module_dir)
            continue
        app = owner(rel, "android")
        if app is None:
            app = apps.setdefault("android:" + root, App(root, "native"))
        module = read_android_module(audit, gradle, rel, code, app)
        app.android.append(module)
    if samples:
        audit.skip("Sample, demo and catalog apps: %s." % ", ".join(sorted(samples)[:8]))
    audit.apps = [a for a in apps.values() if a.ios or a.android or a.ios_expo or a.android_expo]
    for app in audit.apps:
        if not app.root:
            app.name = os.path.basename(os.path.abspath(audit.root))
    return audit.apps


def add_ios_deps(audit, app, t):
    files = audit.files
    base = t.project_dir
    join = (lambda *p: posixpath.join(base, *p)) if base else posixpath.join
    lock = join("Podfile.lock")
    if files.exists(lock):
        text = files.text(lock) or ""
        pods = text.split("\n\n")[0] if "PODS:" in text else ""
        for m in re.finditer(r"^  - \"?([^\s\"(]+) \(([^)]+)\)", pods, re.M):
            app.deps["ios"].append((m.group(1), m.group(2), lock, line_of(text, m.start())))
    resolved = [r for r in files.paths if r.endswith("swiftpm/Package.resolved") and
                (r.startswith(join(posixpath.basename(t.project))) or
                 (r.startswith(base + "/" if base else "") and ".xcworkspace/" in r))]
    for rel in resolved:
        data = load_json(files, rel) or {}
        text = files.text(rel) or ""
        pins = data.get("pins") or (data.get("object") or {}).get("pins") or []
        for pin in pins:
            ident = pin.get("identity") or pin.get("package") or ""
            location = pin.get("location") or pin.get("repositoryURL") or ""
            if not ident and location:
                ident = location.rstrip("/").split("/")[-1].replace(".git", "")
            version = (pin.get("state") or {}).get("version")
            pos = text.find('"%s"' % ident)
            app.deps["ios"].append((ident, version, rel, line_of(text, pos) if pos >= 0 else None))
    cart = join("Cartfile.resolved")
    if files.exists(cart):
        text = files.text(cart) or ""
        for m in re.finditer(r'^\w+ "([^"]+)" "v?([^"]+)"', text, re.M):
            app.deps["ios"].append((m.group(1).split("/")[-1].replace(".git", ""), m.group(2), cart,
                                    line_of(text, m.start())))
    for name in t.packages:
        if name:
            app.deps["ios"].append((name, None, t.project + "/project.pbxproj", None))


def read_android_module(audit, gradle, rel, code, app):
    files = audit.files
    m = AndroidModule()
    m.dir = posixpath.dirname(rel)
    m.build_file = rel
    m.gradle = gradle
    m.framework = app.framework
    m.app_root = app.root
    all_modules = sorted({posixpath.dirname(p) for p in files.paths
                          if p.endswith(("/build.gradle", "/build.gradle.kts")) and p.startswith(gradle.root)})
    closure, stack = [m.dir], [m.dir]
    while stack:
        current = stack.pop()
        build = next((posixpath.join(current, n) for n in ("build.gradle.kts", "build.gradle")
                      if files.exists(posixpath.join(current, n))), None)
        if not build:
            continue
        for dep in module_dependencies(gradle, gradle.code(build), current, all_modules):
            if dep not in closure and files.is_dir(dep):
                closure.append(dep)
                stack.append(dep)
        m.deps.extend(gradle_dependencies(gradle, gradle.code(build), build))
    m.closure = closure
    known = set(d[0] for d in app.deps["android"])
    app.deps["android"].extend(d for d in m.deps if d[0] not in known)
    for module_dir in closure:
        src = posixpath.join(module_dir, "src")
        for path in files.under(src, ("AndroidManifest.xml",), skip_tests=False):
            source_set = path[len(src) + 1:].split("/")[0]
            if NON_SHIPPING_CONFIG.match(source_set) or source_set.lower().endswith("debug") or \
                    source_set.lower().startswith("test"):
                continue
            manifest = load_manifest(audit, path)
            if manifest:
                m.manifests.append(manifest)
    m.target_sdk = android_target_sdk(audit, gradle, m, code, app)
    app_id = re.search(r"\bapplicationId\s*(?:=\s*)?[\"']([\w.]+)[\"']", code)
    if app_id:
        m.application_id = Value(app_id.group(1), rel, line_of(code, app_id.start()))
    for manifest in m.manifests:
        for feature in manifest.root.iter("uses-feature"):
            name = feature.get("name") or ""
            required = feature.get("required") != "false"
            if not required:
                continue
            if name == "android.hardware.type.watch":
                m.form_factor = "wear"
            elif name in ("android.hardware.type.automotive",):
                m.form_factor = "automotive"
            elif name == "android.software.leanback":
                m.form_factor = "tv"
            elif name.startswith("android.software.xr"):
                m.form_factor = "xr"
    return m


def flutter_version(audit, app):
    files = audit.files
    join = (lambda *p: posixpath.join(app.root, *p)) if app.root else posixpath.join
    fvmrc = load_json(files, join(".fvmrc")) if files.exists(join(".fvmrc")) else None
    if isinstance(fvmrc, dict) and fvmrc.get("flutter"):
        return fvmrc["flutter"], join(".fvmrc")
    fvm = load_json(files, join(".fvm/fvm_config.json")) if files.exists(join(".fvm/fvm_config.json")) else None
    if isinstance(fvm, dict) and fvm.get("flutterSdkVersion"):
        return fvm["flutterSdkVersion"], join(".fvm/fvm_config.json")
    for rel in (join(".tool-versions"), ".tool-versions"):
        text = files.text(rel) if files.exists(rel) else None
        m = re.search(r"^flutter\s+([\d.]+)", text or "", re.M)
        if m:
            return m.group(1), rel
    versions = set()
    where = None
    for rel in (join("mise.toml"), join(".mise.toml"), "mise.toml", ".mise.toml"):
        text = files.text(rel) if files.exists(rel) else None
        m = re.search(r"^flutter\s*=\s*[\"']([\d.]+)|^\[tools\.[\"'][^\"']*flutter[\"']\]\s*\n(?:[^\[\n]*\n)*?"
                      r"version\s*=\s*[\"']([\d.]+)", text or "", re.M)
        if m:
            return m.group(1) or m.group(2), rel
    for rel in files.under(".github/workflows", (".yml", ".yaml"), skip_tests=False):
        text = re.sub(r"(?m)^\s*#.*$", "", files.text(rel) or "")
        for m in re.finditer(r"flutter[-_]version:\s*['\"]?(\d+\.\d+(?:\.\d+)?)", text):
            versions.add(m.group(1))
            where = rel
    if len(versions) == 1:
        return versions.pop(), where
    return None, None


def flutter_default_target(version):
    v = version_tuple(version)
    if not v:
        return None
    if v[:2] > FLUTTER_NEWEST_CHECKED:
        return None
    result = None
    for since, sdk in FLUTTER_TARGET_SDK:
        if v[:2] >= since:
            result = sdk
    return result


TARGET_SDK = r"\btargetSdk(?:Version)?\b\s*(?:=|\(|[ \t])\s*([^\n]+)"


def balanced(expr):
    """Cut an expression at the first closing bracket that has no opening one."""
    depth = 0
    for i, c in enumerate(expr):
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth < 0:
                return expr[:i]
    return expr


def applied_scripts(gradle, module_dir, code):
    out = []
    for m in re.finditer(r"""apply\s*\(?\s*from\s*[:=]\s*(?:file\()?\s*["']([^"']+)["']""", code):
        path = m.group(1).replace("$rootDir", gradle.root or ".").replace("${rootDir}", gradle.root or ".")
        if path.startswith(("http:", "https:")):
            continue
        rel = posixpath.normpath(posixpath.join(module_dir, path)) if not path.startswith(gradle.root or "\0") \
            else posixpath.normpath(path)
        if gradle.files.exists(rel):
            out.append(rel)
    return out


def android_target_sdk(audit, gradle, m, code, app):
    rel = m.build_file
    value = None
    default = block(code, r"\bdefaultConfig")
    regions = [default] if default else []
    android = block(code, r"\bandroid")
    if android:
        regions.append(android)
    regions.append((0, len(code)))
    for start, end in regions:
        for hit in re.finditer(TARGET_SDK, code[start:end]):
            pos = start + hit.start()
            inside = code[:pos]
            if re.search(r"\b(?:lint|testOptions|lintOptions)\s*\{[^{}]*$", inside[-400:]):
                continue
            value = gradle.evaluate(balanced(hit.group(1)), rel, line_of(code, pos))
            break
        if value is not None:
            break
    if value is None:
        for script in applied_scripts(gradle, m.dir, code):
            scode = gradle.code(script)
            hit = re.search(TARGET_SDK, scode)
            if hit:
                value = gradle.evaluate(balanced(hit.group(1)), script, line_of(scode, hit.start()))
                break
    if value is None:
        hits = []
        for logic in gradle.logic:
            lcode = gradle.code(logic)
            for hit in re.finditer(TARGET_SDK, lcode):
                before = lcode[:hit.start()]
                if re.search(r"\b(?:lint|testOptions|lintOptions)\s*\{[^{}]*$", before[-400:]):
                    continue
                hits.append((logic, gradle.evaluate(balanced(hit.group(1)), logic, line_of(lcode, hit.start()))))
        resolved = {v.text for _, v in hits if v}
        if len(resolved) == 1:
            value = next(v for _, v in hits if v)
        elif len(resolved) > 1:
            app_hits = [v for logic, v in hits if v and "pplication" in logic]
            value = app_hits[0] if app_hits else Value(None, rel, None, "build logic sets several targetSdk values")
        else:
            value = Value(None, rel, None, "targetSdk isn't set in %s or the build logic" % rel)
    if value.unresolved and value.unresolved.startswith("flutter:"):
        version, where = flutter_version(audit, app)
        sdk = flutter_default_target(version) if version else None
        if sdk:
            return Value(str(sdk), value.file, value.line,
                         note="flutter.targetSdkVersion with Flutter %s from %s" % (version, where))
        hint = "flutter.targetSdkVersion depends on your Flutter version"
        hint += " (%s from %s isn't in the table)" % (version, where) if version else \
            " (pin it with .fvmrc, or check `flutter --version`: 3.35 and later default to 36)"
        return Value(None, value.file, value.line, hint)
    return value


def sdk_hits(app, platform):
    hits = []
    seen = set()
    for name, version, file, line in app.deps.get(platform, []) + app.deps["shared"]:
        for sdk in SDKS:
            if sdk.name not in seen and re.match(sdk.pattern, name):
                seen.add(sdk.name)
                hits.append((sdk, name, file, line))
    return hits


def dep_named(app, platform, pattern):
    rx = re.compile(pattern)
    for dep in app.deps.get(platform, []) + app.deps["shared"]:
        if rx.match(dep[0]):
            return dep
    return None


GOOD_WORDS = set("""
allow allows app application apps access accessing accesses use uses using used usage need needs needed require
requires required requesting request requests permission permissions to your you the a an this that our we us would
like for in on of and or is are be will can could may might please grant enable enables enabled data information info
feature features functionality functionalities better best experience experiences provide provides providing improve
improves improving service services it its it's you're my me device devices phone iphone ipad so some certain all
purpose purposes work works working properly correctly app's with when while also more full fully function
functions functioning user users product_name $(product_name) $(executable_name) ${product_name} you'll we'll
order in-app within inside from by at as able want wants wanted personal private content contents
""".split())
PLACEHOLDER_TEXT = re.compile(r"(?i)\bDRAFT\b|\bTODO\b|\bFIXME\b|lorem ipsum|\bplaceholder\b|\bxxx+\b|^\s*\W*\s*$|^(?:test|description|usage description|string)$")


def purpose_problem(text, resource_words):
    """Return 'empty', 'vague' or None for a purpose string."""
    if not isinstance(text, str) or PLACEHOLDER_TEXT.search(text.strip()):
        return "empty"
    letters = re.findall(r"[^\W\d_]", text)
    if not letters or sum(1 for c in letters if c.isascii()) < 0.8 * len(letters):
        return None
    words = re.findall(r"[\w$(){}'.-]+", text.lower())
    words = [w.strip(".'") for w in words]
    resource = set(resource_words.split())
    content = [w for w in words if w and w not in GOOD_WORDS and w not in resource and not w.isdigit()]
    return None if content else "vague"


USAGE_SUFFIX = re.compile(r"^(?:NS\w+UsageDescription|NFCReaderUsageDescription|NSUserTrackingUsageDescription)$")


def resource_words_for(key):
    usage = USAGE_BY_KEY.get(key)
    if usage:
        return usage.resource
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", key[2:].replace("UsageDescription", "")).lower()
    return words


SOCIAL_LOGIN = {
    "ios": r"\bGIDSignIn\b|\bLoginManager\s*\(\s*\)\s*\.\s*logIn|\bFBSDKLoginManager\b|\bTWTRTwitter\b|\bLineSDKLogin\b|\bKakaoSDKAuth\b",
    "deps": r"^(?:GoogleSignIn(?:Swift)?|GoogleSignIn-iOS|googlesignin-ios|FBSDKLoginKit|facebook-ios-sdk|google_sign_in|flutter_facebook_auth|"
            r"@react-native-google-signin/google-signin|react-native-fbsdk-next|@react-native-community/google-signin)$",
}
APPLE_LOGIN = r"\bASAuthorizationAppleIDProvider\b|\bSignInWithAppleButton\b|\bSignInWithApple\w*|\bappleAuth\b|AppleAuthentication|\bsign_in_with_apple\b|AppleAuthProvider|OAuthProvider\(\s*['\"]apple\.com"
APPLE_LOGIN_DEPS = r"^(?:sign_in_with_apple|the_apple_sign_in|@invertase/react-native-apple-authentication|expo-apple-authentication)$"
ACCOUNT_CREATE = (
    r"\bcreateUser(?:WithEmail(?:AndPassword)?)?\s*\(|\bcreateUserWithEmailAndPassword\b|\bsignUp(?:WithEmail|WithPassword|User)?\s*\("
    r"|\bregister(?:User|Account|WithEmail)\s*\(|\bcreateAccount\s*\(|/(?:sign-?up|register|create-account)[\"'/?]"
    r"|(?i:[\"'>](?:create (?:an |your |a new )?account|sign up|register)[\"'<.!])")
ACCOUNT_DELETE = (
    r"(?i)delete[_ -]?(?:my[_ -]?|your[_ -]?|the[_ -]?|user[_ -]?)?account|account[_ -]?delet|remove[_ -]?(?:my[_ -]?)?account"
    r"|close[_ -]?(?:my[_ -]?)?account|\bdeleteUser\s*\(|currentUser\??!?\.delete\s*\(|\buser\??!?\.delete\s*\(|revokeToken|data[_ -]?deletion")
SIGN_IN = (r"\bsignIn\w*\s*\(|\blogIn\w*\s*\(|\blogin\s*\(|(?i:[\"'>](?:sign in|log in|login)[\"'<.!])"
           r"|\bsignInWith(?:Email|Credential|Password)")
TRACKING_REQUEST = r"\brequestTrackingAuthorization\b|\brequestTrackingPermissionsAsync\b|\brequestTrackingPermission\b|AppTrackingTransparency\.request"
PURCHASE = (r"\bProduct\.products\s*\(|\.purchase\s*\(\s*(?:options|\))|\bSKPaymentQueue\b|\bSKProductsRequest\b|\bPurchases\.shared\.purchase"
            r"|\bbuyNonConsumable\s*\(|\bpurchasePackage\s*\(|\bpurchaseStoreProduct\s*\(|\brequestPurchase\s*\("
            r"|\brequestSubscription\s*\(|\bPurchases\.purchase\w*\(|\bSubscriptionStoreView\b|\bStoreView\b")
RESTORE = (r"\bAppStore\.sync\s*\(|\brestoreCompletedTransactions\b|\brestorePurchases?\b|\brestoreTransactions\b|\.restorePurchases\b"
           r"|\bSubscriptionStoreView\b|\bstoreButton\(\s*\.visible\s*,\s*for:[^)]*restorePurchases|\bgetAvailablePurchases\b|\brestore\s*\(\s*\)")
PURCHASE_DEPS = r"^(?:in_app_purchase|purchases_flutter|react-native-iap|react-native-purchases|expo-iap|RevenueCat|purchases-ios(?:-spm)?|com\.android\.billingclient:billing(?:-ktx)?|com\.revenuecat\.purchases:purchases)$"
UGC_HINTS = r"(?i)\b(?:report (?:post|user|content|abuse)|block user|blockUser|reportUser|reportPost|chat|comment|post a|upload)\b"


def strings_files(audit, app):
    files = audit.files
    out = []
    for rel in files.under(app.root, skip_non_app=True):
        name = posixpath.basename(rel)
        if name in ("Localizable.strings", "InfoPlist.strings", "strings.xml") or name.endswith((".xcstrings", ".arb")):
            if name == "strings.xml" and "/res/values" not in rel:
                continue
            out.append(rel)
    return out


def ios_code(audit, app, t):
    shared = [f for f in app.shared_files if not re.search(r"\.(?:android|web|windows|macos)\.\w+$", f)]
    return CodeSet(audit.files, list(t.sources) + shared)


def check_ios_target(audit, app, t):
    files = audit.files
    code = ios_code(audit, app, t)
    native = CodeSet(files, t.sources)
    plist_where = t.plist_file or (t.project + "/project.pbxproj")
    project_rel = t.project + "/project.pbxproj"

    def key_present(key):
        return key in t.plist

    def add(rule, risk, message, **kw):
        kw.setdefault("target", t.name)
        kw.setdefault("platform", "ios")
        return audit.add(Finding(rule, risk, message, **kw))

    def usage_edit(key):
        usage = USAGE_BY_KEY.get(key)
        text = "DRAFT: %s %s" % ("This app", usage.draft if usage else "uses this to [say why].")
        if t.plist_file and key not in t.generated_keys:
            return ("plist_key", t.plist_file, key, text)
        return ("pbx_key", project_rel, t.name, key, text)

    missing = {}
    for usage in USAGE_KEYS:
        hit = native.find(usage.api, near=usage.near)
        if hit and not any(key_present(k) for k in (usage.key,) + usage.also):
            missing.setdefault(usage.key, hit[:2] + ("calls %s" % re.sub(r"\s+", " ", hit[2].group()).strip(),))
    plugin_maps = []
    if app.framework == "flutter":
        plugin_maps = FLUTTER_USAGE
    elif app.framework in ("react-native", "expo"):
        plugin_maps = REACT_NATIVE_USAGE
    shared_code = CodeSet(files, [f for f in app.shared_files if not re.search(r"\.android\.\w+$", f)])
    for package, pattern, keys in plugin_maps:
        dep = next((d for d in app.deps["shared"] if d[0] == package), None)
        if not dep:
            continue
        where = (dep[2], dep[3], "uses the %s package" % package)
        if pattern:
            hit = shared_code.find(pattern)
            if not hit:
                continue
            where = (hit[0], hit[1], "uses %s from the %s package" % (hit[2].group().rstrip("( \t"), package))
        for key in keys:
            if not key_present(key):
                missing.setdefault(key, where)
    for key, (file, line, why) in sorted(missing.items()):
        usage = USAGE_BY_KEY[key]
        add("IOS-USAGE-MISSING", usage.risk,
            "The app %s but its Info.plist has no %s. The system stops the app when it asks for this permission "
            "without one, and App Review rejects missing purpose strings." % (why, key),
            file=file, line=line, subject=key,
            fix="Add %s to %s with a sentence that names the feature, for example: \"%s %s\"" % (
                key, plist_where, app_display_name(t), usage.draft),
            edit=usage_edit(key))

    localized = set()
    for rel in t.resources + list(files.under(t.project_dir or "", ("InfoPlist.strings", "InfoPlist.xcstrings"))):
        if rel.endswith(("InfoPlist.strings", "InfoPlist.xcstrings")):
            localized.add(rel)
    usage_keys_present = [k for k in t.plist if USAGE_SUFFIX.match(k)]
    for key in sorted(usage_keys_present):
        value = plist_value(t, key)
        problem = purpose_problem(value.text, resource_words_for(key))
        if not problem:
            continue
        if problem == "empty":
            add("IOS-USAGE-VAGUE", "high",
                "%s is %s. App Review rejects purpose strings that are empty or still draft text." % (
                    key, "empty" if not (value.text or "").strip() else "placeholder text (\"%s\")" % value.text.strip()[:80]),
                file=value.file, line=value.line, subject=key,
                fix="Write one sentence that names the feature and gives an example of how the data is used.")
        else:
            add("IOS-USAGE-VAGUE", "medium",
                "%s says \"%s\", which doesn't say what the app does with it. Apple lists text like this as "
                "insufficient." % (key, value.text.strip()[:120]),
                file=value.file, line=value.line, subject=key,
                fix="Name the feature and give a concrete example, e.g. \"%s %s\"" % (
                    app_display_name(t), USAGE_BY_KEY[key].draft if key in USAGE_BY_KEY else "uses this to [say why]."))

    languages = set()
    for rel in t.resources:
        m = re.search(r"(?:^|/)([\w-]+)\.lproj/", rel)
        if m and m.group(1) not in ("Base",):
            languages.add(m.group(1))
        if rel.endswith(".xcstrings") and "InfoPlist" not in rel:
            data = load_json(files, rel) or {}
            for entry in list((data.get("strings") or {}).values())[:50]:
                languages.update((entry.get("localizations") or {}).keys())
    if len(languages) >= 2 and usage_keys_present and not localized:
        add("IOS-USAGE-LOCALIZED", "low",
            "The app is localized (%s) but has no InfoPlist.strings or InfoPlist.xcstrings, so the permission prompts "
            "show in one language only. Apple asks for purpose strings in every language the app supports." %
            ", ".join(sorted(languages)[:6]),
            certainty="check", subject="InfoPlist",
            fix="Add InfoPlist.xcstrings (or InfoPlist.strings per language) with each usage description translated.")

    check_privacy_manifest(audit, app, t, native)
    check_deployment_target(audit, t)
    check_launch(audit, app, t, code, add)
    check_icon(audit, t, add)

    enc = plist_value(t, "ITSAppUsesNonExemptEncryption")
    if enc is None:
        add("IOS-ENCRYPTION", "low",
            "ITSAppUsesNonExemptEncryption isn't set, so App Store Connect asks the export compliance questions "
            "for every build you upload.", subject="flag", file=plist_where,
            fix="Answer once in the Info.plist. `drafts` writes the answer to check against what the app uses.")
    elif str(enc.text).lower() in ("true", "yes", "1") and not t.plist.get("ITSEncryptionExportComplianceCode"):
        add("IOS-ENCRYPTION", "medium",
            "ITSAppUsesNonExemptEncryption is YES without ITSEncryptionExportComplianceCode. Apple will ask for "
            "export compliance documentation before the build can be tested or released.",
            certainty="check", subject="flag", file=enc.file, line=enc.line,
            fix="If the app only uses the encryption built into iOS (HTTPS, Keychain), the answer is usually NO; "
                "otherwise upload the documentation in App Store Connect and add the code it gives you.")

    ats = t.plist.get("NSAppTransportSecurity")
    if ats is not None and isinstance(ats.text, dict):
        d = ats.text
        overridden = any(k in d for k in ("NSAllowsArbitraryLoadsForMedia", "NSAllowsArbitraryLoadsInWebContent",
                                           "NSAllowsLocalNetworking"))
        if d.get("NSAllowsArbitraryLoads") is True and not overridden:
            add("IOS-ATS", "medium",
                "NSAllowsArbitraryLoads is on, which turns off App Transport Security for every connection. "
                "App Review asks for a justification.", file=ats.file, line=ats.line, subject="NSAllowsArbitraryLoads",
                fix="Allow only the hosts that need plain HTTP with NSExceptionDomains, or explain the need in the "
                    "App Review notes.")

    if app.framework == "native":
        check_background_modes(audit, t, code, add)

    uiweb = native.find(r"\bUIWebView\b")
    if uiweb:
        add("IOS-UIWEBVIEW", "medium",
            "UIWebView is deprecated; Apple asks apps to move to WKWebView.", file=uiweb[0], line=uiweb[1],
            subject="UIWebView", fix="Replace UIWebView with WKWebView.")

    bundle = t.settings.get("PRODUCT_BUNDLE_IDENTIFIER")
    if bundle.text and re.match(r"(?i)^(?:com\.example|org\.reactjs\.native\.example|com\.yourcompany|com\.mycompany|com\.company)\b",
                                bundle.text):
        add("IOS-BUNDLE-ID", "medium",
            "The bundle identifier is %s, a template value. It can't be changed once the app is on the App Store."
            % bundle.text, file=bundle.file, line=bundle.line, subject="bundle-id",
            fix="Choose a bundle identifier under your own domain before the first upload. This script never changes it.")
    return code


def app_display_name(t):
    for key in ("CFBundleDisplayName", "CFBundleName"):
        v = plist_value(t, key)
        if v and isinstance(v.text, str) and "$(" not in v.text:
            return v.text
    return t.name


def check_deployment_target(audit, t):
    value = t.settings.get("IPHONEOS_DEPLOYMENT_TARGET")
    if not value.text or value.unresolved:
        audit.unresolve("Minimum iOS version of %s" % t.name,
                        value.unresolved or "IPHONEOS_DEPLOYMENT_TARGET isn't set in the project or its xcconfig files",
                        value.file, value.line)
        return
    version = version_tuple(value.text)
    if not version:
        return
    if version < version_tuple(LIMITS["ios_min_deployment_target"]):
        audit.add(Finding("IOS-DEPLOYMENT-TARGET", "high",
                          "The app targets iOS %s. App Store Connect has required iOS %s or later since "
                          "9 September 2026." % (value.text, LIMITS["ios_min_deployment_target"]),
                          file=value.file, line=value.line, subject="minimum", target=t.name, platform="ios",
                          fix="Raise IPHONEOS_DEPLOYMENT_TARGET to %s or later (this script won't change it)." %
                              LIMITS["ios_min_deployment_target"]))
    elif version < version_tuple(LIMITS["ios_next_deployment_target"]):
        audit.add(Finding("IOS-DEPLOYMENT-TARGET", "low",
                          "The app targets iOS %s. From April 2027 apps must be built with the iOS 27 SDK and target "
                          "iOS %s or later." % (value.text, LIMITS["ios_next_deployment_target"]),
                          file=value.file, line=value.line, subject="minimum", target=t.name, platform="ios",
                          fix="Plan the move to iOS %s before April 2027." % LIMITS["ios_next_deployment_target"]))


def check_launch(audit, app, t, code, add):
    files = audit.files
    has_launch = any(k in t.plist for k in ("UILaunchScreen", "UILaunchScreen_Generation", "UILaunchScreens",
                                             "UILaunchStoryboardName"))
    storyboard = plist_value(t, "UILaunchStoryboardName")
    if storyboard and isinstance(storyboard.text, str) and storyboard.text:
        name = storyboard.text
        if not any(files.by_name.get(name + ext) for ext in (".storyboard", ".xib")):
            add("IOS-LAUNCH-SCREEN", "high",
                "UILaunchStoryboardName is %s but there's no %s.storyboard in the repo." % (name, name),
                file=storyboard.file, line=storyboard.line, subject="launch",
                fix="Add the storyboard to the target, or use a UILaunchScreen dictionary instead.")
    elif not has_launch:
        add("IOS-LAUNCH-SCREEN", "high",
            "No launch screen is set (neither UILaunchScreen nor UILaunchStoryboardName). Every iOS app must "
            "provide one.", file=t.plist_file or (t.project + "/project.pbxproj"), subject="launch",
            fix="Add a launch storyboard or a UILaunchScreen entry to the Info.plist.")
    main = plist_value(t, "UIMainStoryboardFile")
    if main and isinstance(main.text, str) and main.text and not files.by_name.get(main.text + ".storyboard"):
        add("IOS-LAUNCH-CRASH", "high",
            "UIMainStoryboardFile is %s but there's no %s.storyboard in the repo, so the app can't start." % (
                main.text, main.text), file=main.file, line=main.line, subject="UIMainStoryboardFile",
            fix="Fix the storyboard name or remove the key.")
    admob = dep_named(app, "ios", r"^(?:Google-Mobile-Ads-SDK|swift-package-manager-google-mobile-ads|GoogleMobileAds|google_mobile_ads|react-native-google-mobile-ads)$")
    if admob and "GADApplicationIdentifier" not in t.plist:
        configured = app.config_text and re.search(r"ios_app_id|iosAppId", app.config_text)
        if not configured:
            add("IOS-LAUNCH-CRASH", "high",
                "Google Mobile Ads is a dependency (%s) but the Info.plist has no GADApplicationIdentifier. "
                "The SDK stops the app at start without it." % admob[0],
                file=admob[2], line=admob[3], subject="GADApplicationIdentifier",
                fix="Add GADApplicationIdentifier with your AdMob app ID to the Info.plist.")
    scene = any(k in t.plist for k in ("UIApplicationSceneManifest", "UIApplicationSceneManifest_Generation"))
    swiftui = code.find(r"@main\s+struct\s+\w+\s*:\s*App\b|@main[\s\S]{0,80}?:\s*App\s*\{")
    delegate_scene = code.find(r"configurationForConnecting")
    if not scene and not swiftui and not delegate_scene:
        add("IOS-SCENE-LIFECYCLE", "medium",
            "The app doesn't adopt the UIKit scene life cycle (no UIApplicationSceneManifest). Apple says apps built "
            "with the SDK after iOS 26 won't launch without it, and from April 2027 uploads need Xcode %s." %
            LIMITS["ios_next_xcode"], file=t.plist_file or (t.project + "/project.pbxproj"), subject="scenes",
            fix=("Move to scenes (TN3187) before building with Xcode %s. " % LIMITS["ios_next_xcode"] +
                 {"flutter": "Recent Flutter versions describe the migration in their release notes.",
                  "react-native": "Check your React Native version's upgrade notes.",
                  "expo": "Expo SDK releases built for Xcode 27 handle this; upgrade Expo."}.get(app.framework, "")).strip())


def png_info(data):
    if not data or data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 26:
        return None
    width, height = struct.unpack(">II", data[16:24])
    color_type = data[25]
    alpha = color_type in (4, 6) or b"tRNS" in data[:4096]
    return width, height, alpha


def jpeg_size(data):
    if not data or data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        i += 2 + length
    return None


def check_icon(audit, t, add):
    files = audit.files
    name_value = t.settings.get("ASSETCATALOG_COMPILER_APPICON_NAME")
    name = name_value.text or "AppIcon"
    if name_value.unresolved:
        audit.unresolve("App icon of %s" % t.name, name_value.unresolved, name_value.file, name_value.line)
        return
    base = t.project_dir
    if [r for r in files.under(base, skip_tests=False) if "/%s.icon/" % name in "/" + r]:
        return
    sets = [r for r in files.under(base, ("/Contents.json",)) if r.endswith("/%s.appiconset/Contents.json" % name)]
    preferred = [r for r in sets if any(r.startswith(res + "/") for res in t.resources if res.endswith(".xcassets"))]
    sets = preferred or sets
    if not sets:
        add("IOS-ICON", "high",
            "No %s.appiconset or %s.icon found for the app icon." % (name, name),
            file=name_value.where() or None, subject="icon",
            fix="Add an app icon with a 1024 x 1024 image to the asset catalog.")
        return
    rel = sets[0]
    data = load_json(files, rel) or {}
    large = [img for img in data.get("images", []) if img.get("size") == "1024x1024" and
             img.get("idiom") in ("universal", "ios-marketing") and img.get("appearances") is None]
    with_file = [img for img in large if img.get("filename")]
    if not with_file:
        add("IOS-ICON", "high", "%s has no 1024 x 1024 image, which App Store Connect requires." % rel,
            file=rel, subject="icon", fix="Add a 1024 x 1024 PNG to the icon set.")
        return
    image = posixpath.join(posixpath.dirname(rel), with_file[0]["filename"])
    info = png_info(files.read_bytes(image, 4096))
    if info is None and files.exists(image) and not image.lower().endswith(".png"):
        return
    if not files.exists(image):
        add("IOS-ICON", "high", "%s lists %s, which isn't in the folder." % (rel, with_file[0]["filename"]),
            file=rel, subject="icon", fix="Add the missing image.")
    elif info and (info[0], info[1]) != (1024, 1024):
        add("IOS-ICON", "high", "The 1024 icon %s is %d x %d." % (image, info[0], info[1]),
            file=image, subject="icon", fix="Export the icon at exactly 1024 x 1024.")


BACKGROUND_MODES = {
    "audio": r"\bAVAudioSession\b|\bAVPlayer\b|\bAVAudioPlayer\b|\bAVAudioEngine\b|\bAVQueuePlayer\b",
    "location": r"allowsBackgroundLocationUpdates|startMonitoringSignificantLocationChanges|CLBackgroundActivitySession|startMonitoringVisits|startMonitoring\(for:",
    "voip": r"\bPKPushRegistry\b|\bCXProvider\b",
    "fetch": r"BGAppRefreshTask|setMinimumBackgroundFetchInterval|performFetchWithCompletionHandler",
    "processing": r"BGProcessingTask",
    "bluetooth-central": r"\bCBCentralManager\b",
    "bluetooth-peripheral": r"\bCBPeripheralManager\b",
    "external-accessory": r"\bEAAccessory\w*\b|\bEASession\b",
    "nearby-interaction": r"\bNISession\b",
    "push-to-talk": r"\bPTChannelManager\b",
}


def check_background_modes(audit, t, code, add):
    modes = plist_value(t, "UIBackgroundModes")
    if not modes or not isinstance(modes.text, list):
        return
    for mode in modes.text:
        pattern = BACKGROUND_MODES.get(mode)
        if pattern and not code.find(pattern):
            add("IOS-BACKGROUND-MODES", "low",
                "UIBackgroundModes includes `%s` but no code for it was found in the app target. App Review "
                "rejects background modes the app doesn't use." % mode,
                certainty="check", file=modes.file, line=modes.line, subject=mode,
                fix="Remove the mode if the app doesn't need it, or check that a dependency uses it.")


MANIFEST_KEYS = {"NSPrivacyAccessedAPITypes", "NSPrivacyCollectedDataTypes", "NSPrivacyTracking",
                 "NSPrivacyTrackingDomains"}


def used_reason_apis(code):
    used = {}
    for category, pattern in REQUIRED_REASON_APIS.items():
        hit = code.find(pattern)
        if hit:
            used[category] = hit
    return used


def check_privacy_manifest(audit, app, t, native):
    files = audit.files
    used = used_reason_apis(native)
    manifests = [m for m in t.manifests if files.exists(m)]
    if not manifests:
        if not used:
            return
        loose = [r for r in files.under(t.project_dir, ("PrivacyInfo.xcprivacy",)) if files.exists(r)]
        first = sorted(used.items(), key=lambda kv: kv[1][0])[0][1]
        names = ", ".join(c.replace("NSPrivacyAccessedAPICategory", "") for c in sorted(used))
        if loose:
            audit.add(Finding(
                "IOS-PRIVACY-MANIFEST", "medium",
                "The app uses required-reason APIs (%s) and %s exists, but it isn't in the %s target's resources, "
                "so it won't be in the app bundle." % (names, loose[0], t.name),
                certainty="check", file=loose[0], subject="manifest", target=t.name, platform="ios",
                fix="In Xcode, select the file and tick the %s target under Target Membership." % t.name))
            return
        folder = posixpath.dirname(t.plist_file) if t.plist_file else (t.synchronized[0] if t.synchronized else t.project_dir)
        path = posixpath.join(folder, "PrivacyInfo.xcprivacy") if folder else "PrivacyInfo.xcprivacy"
        synced = any(path.startswith(s + "/") for s in t.synchronized)
        audit.add(Finding(
            "IOS-PRIVACY-MANIFEST", "high",
            "The app uses required-reason APIs (%s, first at %s:%d) and has no privacy manifest. App Store Connect "
            "doesn't accept apps that use these APIs without declaring a reason." % (names, first[0], first[1]),
            file=first[0], line=first[1], subject="manifest", target=t.name, platform="ios",
            fix="Add PrivacyInfo.xcprivacy to the app target with a reason for each API category.%s" % (
                "" if synced else " After creating it, add it to the %s target in Xcode." % t.name),
            edit=("manifest_create", path, sorted(used), synced, t.name)))
        return
    for rel in manifests:
        value, lines, error = load_plist(files, rel)
        if error or not isinstance(value, dict):
            audit.add(Finding("IOS-PRIVACY-REASONS", "high", "%s is %s." % (rel, error or "not a dictionary"),
                              file=rel, subject="invalid", target=t.name, platform="ios",
                              fix="Recreate the file from Xcode's App Privacy template."))
            continue
        text = files.text(rel) or ""
        unknown = sorted(set(value) - MANIFEST_KEYS)
        for key in unknown:
            audit.add(Finding("IOS-PRIVACY-REASONS", "high",
                              "%s has the key %s, which isn't part of the privacy manifest format. App Store Connect "
                              "rejects manifests with unexpected keys." % (rel, key),
                              file=rel, line=lines.get(key), subject="key-" + key, target=t.name, platform="ios",
                              fix="Remove the key or correct its spelling."))
        declared = {}
        for entry in value.get("NSPrivacyAccessedAPITypes") or []:
            if not isinstance(entry, dict):
                continue
            category = entry.get("NSPrivacyAccessedAPIType")
            reasons = entry.get("NSPrivacyAccessedAPITypeReasons") or []
            declared[category] = reasons
            line = line_of(text, text.find(str(category))) if category and str(category) in text else None
            if category not in REASON_CODES:
                audit.add(Finding("IOS-PRIVACY-REASONS", "high",
                                  "%s declares an unknown API category %r." % (rel, category),
                                  file=rel, line=line, subject="category-%s" % category, target=t.name, platform="ios",
                                  fix="Use one of the category names from Apple's list."))
                continue
            bad = [r for r in reasons if r not in REASON_CODES[category]]
            if not reasons or bad:
                audit.add(Finding("IOS-PRIVACY-REASONS", "high",
                                  "%s: %s %s." % (rel, category, "has no reason" if not reasons else
                                                  "has reasons Apple doesn't define for it: " + ", ".join(map(str, bad))),
                                  file=rel, line=line, subject="reasons-%s" % category, target=t.name, platform="ios",
                                  fix="Valid reasons for this category: %s." % ", ".join(REASON_CODES[category])))
            sdk_only = [r for r in reasons if r in SDK_ONLY_REASONS]
            # Flutter and React Native compile their plugins into the app, so these reasons can belong there.
            if sdk_only and app.framework == "native":
                audit.add(Finding("IOS-PRIVACY-REASONS", "low",
                                  "%s uses %s, which is meant for third-party SDKs, in the app's own manifest." % (
                                      rel, ", ".join(sdk_only)),
                                  file=rel, line=line, subject="sdk-reason-%s" % category, target=t.name,
                                  platform="ios", certainty="check",
                                  fix="Pick the reason that describes how the app itself uses the API."))
        missing = sorted(c for c in used if c not in declared)
        for category in missing:
            file, line, _ = used[category]
            audit.add(Finding("IOS-PRIVACY-REASONS", "high",
                              "The app uses a %s API at %s:%d but %s declares no reason for that category." % (
                                  category.replace("NSPrivacyAccessedAPICategory", ""), file, line, rel),
                              file=file, line=line, subject=category, target=t.name, platform="ios",
                              fix="Add %s with the reason that fits (%s)." % (category, ", ".join(REASON_CODES[category])),
                              edit=("manifest_add", rel, [category], t.name)))
        if "DRAFT" in text:
            audit.add(Finding("IOS-PRIVACY-REASONS", "low",
                              "%s still has draft comments from this script. Confirm each reason code matches how "
                              "the app uses the API, then delete the comments." % rel,
                              certainty="check", file=rel, line=line_of(text, text.find("DRAFT")),
                              subject="draft", target=t.name, platform="ios",
                              fix="Read the reason descriptions in Apple's documentation and keep the right codes."))


def check_sdk_manifests(audit, app):
    seen = set()
    for name, version, file, line in app.deps["ios"]:
        key = name.lower().split("/")[0]
        if key not in SDK_MANIFESTS or not version:
            continue
        label, thresholds = SDK_MANIFESTS[key]
        if label in seen:
            continue
        seen.add(label)
        v = version_tuple(version)
        if not v:
            continue
        major = v[0]
        first = thresholds.get(major)
        too_old = False
        if not thresholds:
            too_old = True
        elif first:
            too_old = v < version_tuple(first)
        elif major < min(thresholds):
            too_old = True
        if too_old:
            audit.add(Finding(
                "IOS-SDK-MANIFEST", "medium",
                "%s %s is on Apple's list of SDKs that need a privacy manifest and signature, and %s. "
                "App Store Connect refuses new apps, and updates that add the SDK, when it ships without one." % (
                    label, version, "no release has one" if not thresholds else "this version predates its manifest"),
                file=file, line=line, subject=label, platform="ios",
                fix="Update %s to %s or later." % (label, first or max(thresholds.values())) if thresholds
                else "Replace %s with a maintained library." % label))


def check_ios_app(audit, app, code):
    """Checks that look at the whole iOS app rather than one target."""
    files = audit.files

    def add(rule, risk, message, **kw):
        kw.setdefault("platform", "ios")
        return audit.add(Finding(rule, risk, message, **kw))

    check_sdk_manifests(audit, app)
    social_dep = dep_named(app, "ios", SOCIAL_LOGIN["deps"])
    social_code = code.find(SOCIAL_LOGIN["ios"])
    apple = code.find(APPLE_LOGIN) or dep_named(app, "ios", APPLE_LOGIN_DEPS)
    if (social_dep or social_code) and not apple:
        where = social_code[:2] if social_code else social_dep[2:4]
        add("IOS-LOGIN-SERVICE", "medium",
            "The app offers sign-in with %s and no Sign in with Apple was found. Guideline 4.8 asks apps that use "
            "a third-party login to also offer an equivalent login that limits data to name and email, lets people "
            "hide their email, and doesn't track them without consent." % (
                social_dep[0] if social_dep else social_code[2].group()),
            certainty="check", file=where[0], line=where[1], subject="social-login",
            fix="Add Sign in with Apple (or another login with those properties), unless one of 4.8's exemptions "
                "applies, such as an app that only signs in to your own company's accounts.")

    trackers = [h for h in sdk_hits(app, "ios") if h[0].tracking]
    if trackers and not code.find(TRACKING_REQUEST):
        names = ", ".join(h[0].name for h in trackers)
        add("IOS-ATT", "medium",
            "%s can track people across apps, and the app never shows the App Tracking Transparency prompt. "
            "Tracking without permission breaks guideline 5.1.2." % names,
            certainty="check", file=trackers[0][2], line=trackers[0][3], subject="prompt",
            fix="Ask with ATTrackingManager.requestTrackingAuthorization before any tracking, or configure the SDKs "
                "not to track (no IDFA, no data shared with data brokers) and answer the App Privacy questions to match.")

    purchase = code.find(PURCHASE)
    purchase_dep = dep_named(app, "ios", PURCHASE_DEPS)
    if purchase or purchase_dep:
        where = purchase[:2] if purchase else purchase_dep[2:4]
        restore = code.find(RESTORE)
        if not restore:
            add("IOS-IAP-RESTORE", "medium",
                "The app sells in-app purchases and no way to restore them was found. Guideline 3.1.1 asks for a "
                "restore mechanism for non-consumables and subscriptions.",
                file=where[0], line=where[1], subject="restore",
                fix="Add a Restore Purchases button (StoreKit 2: AppStore.sync()). Apps that sell only consumables "
                    "don't need one.")

    payment_dep = dep_named(app, "ios", PAYMENT_SDKS.pattern)
    payment_link = code.find(PAYMENT_HOSTS.pattern, strings=True)
    if payment_dep or payment_link:
        where = payment_link[:2] if payment_link else payment_dep[2:4]
        what = payment_link[2].group() if payment_link else payment_dep[0]
        add("IOS-EXTERNAL-PAYMENT", "medium",
            "The app takes payment outside in-app purchase (%s). That is fine for physical goods and services "
            "(3.1.3(e)) but not for digital content or features, except where Apple allows it: the US storefront "
            "(3.1.1(a)), and the EU, Japan and other regions with Apple's entitlements." % what,
            certainty="check", file=where[0], line=where[1], subject="payment",
            fix="Use in-app purchase for digital goods, or limit the link to the storefronts and entitlements "
                "where it is allowed.")

    pins = check_xcode_pins(audit)
    for version, rel, line in pins:
        if version_tuple(version) and version_tuple(version)[0] < int(LIMITS["ios_min_xcode"]):
            add("IOS-XCODE-VERSION", "medium",
                "CI is pinned to Xcode %s. Since 28 April 2026 App Store Connect accepts only builds made with "
                "Xcode %s or later." % (version, LIMITS["ios_min_xcode"]),
                file=rel, line=line, subject="ci-%s" % rel,
                fix="Build release uploads with Xcode %s or later." % LIMITS["ios_min_xcode"])


def check_xcode_pins(audit):
    files = audit.files
    pins = []
    for rel in files.by_name.get(".xcode-version", []):
        text = (files.text(rel) or "").strip()
        if re.match(r"^\d+(?:\.\d+)*$", text):
            pins.append((text, rel, 1))
    patterns = [
        r"xcode[-_]version:\s*['\"]?(\d+(?:\.\d+)*)",
        r"/Applications/Xcode[_-](\d+(?:\.\d+)*)\.app",
        r"^\s*xcode:\s*['\"]?(\d+(?:\.\d+)*)",
        r"stack:\s*['\"]?osx-xcode-(\d+(?:\.\d+)*)",
        r"\"image\":\s*\"[^\"]*xcode-(\d+(?:\.\d+)*)",
    ]
    candidates = list(files.under(".github/workflows", (".yml", ".yaml"), skip_tests=False))
    candidates += [r for r in files.paths if posixpath.basename(r) in ("codemagic.yaml", "bitrise.yml", "eas.json",
                                                                       ".gitlab-ci.yml", "Fastfile", "config.yml")]
    for rel in candidates:
        text = files.text(rel) or ""
        for pattern in patterns:
            for m in re.finditer(pattern, text, re.M):
                pins.append((m.group(1), rel, line_of(text, m.start())))
    return pins


def config_string(app, key):
    """Find `key: "value"` in an Expo app config, JSON or JS. Returns (value, line) or (None, None)."""
    text = app.config_text or ""
    m = re.search(r"""["']?%s["']?\s*:\s*(["'`])((?:\\.|(?!\1).)*)\1""" % re.escape(key), text)
    if m:
        return m.group(2), line_of(text, m.start())
    return None, None


def config_has(app, pattern):
    text = app.config_text or ""
    m = re.search(pattern, text)
    return line_of(text, m.start()) if m else None


def check_expo_ios(audit, app):
    file = app.config_file

    def add(rule, risk, message, **kw):
        kw.setdefault("platform", "ios")
        kw.setdefault("file", file)
        return audit.add(Finding(rule, risk, message, **kw))

    deps = {d[0]: d for d in app.deps["shared"]}
    for package, key, option in EXPO_USAGE:
        if package not in deps:
            continue
        value, line = config_string(app, key)
        if value is None:
            value, line = config_string(app, option)
        if value is None:
            add("IOS-USAGE-VAGUE", "medium",
                "%s is installed and the app config sets neither %s nor the plugin's %s option, so the build uses "
                "Expo's generic text (\"Allow $(PRODUCT_NAME) to access ...\"), which doesn't say why." % (
                    package, key, option),
                file=deps[package][2], line=deps[package][3], subject=key,
                fix="Set ios.infoPlist.%s (or the %s option of the %s plugin) to a sentence that names the feature." % (
                    key, option, package))
            continue
        problem = purpose_problem(value, resource_words_for(key))
        if problem:
            add("IOS-USAGE-VAGUE", "high" if problem == "empty" else "medium",
                "%s in the app config is \"%s\", which %s." % (key, value[:100], "is empty or a placeholder"
                                                               if problem == "empty" else "doesn't say why"),
                line=line, subject=key, fix="Write one sentence that names the feature and how the data is used.")
    for package, pattern, keys in REACT_NATIVE_USAGE:
        if package in deps:
            for key in keys:
                if config_string(app, key)[0] is None:
                    add("IOS-USAGE-MISSING", "high",
                        "%s is installed but the app config has no ios.infoPlist.%s." % (package, key),
                        subject=key, fix="Add ios.infoPlist.%s with a sentence that says why." % key)
    if config_has(app, r"usesNonExemptEncryption") is None and \
            config_string(app, "ITSAppUsesNonExemptEncryption")[0] is None and \
            config_has(app, r"ITSAppUsesNonExemptEncryption") is None:
        add("IOS-ENCRYPTION", "low",
            "ios.config.usesNonExemptEncryption isn't set, so App Store Connect asks the export compliance "
            "questions for every build.", subject="flag",
            fix="Set ios.config.usesNonExemptEncryption; `drafts` explains the usual answer.")
    bundle, line = config_string(app, "bundleIdentifier")
    if bundle and re.match(r"(?i)^(?:com\.example|com\.yourcompany|com\.mycompany)\b", bundle):
        add("IOS-BUNDLE-ID", "medium", "ios.bundleIdentifier is %s, a template value." % bundle, line=line,
            subject="bundle-id", fix="Choose a bundle identifier under your own domain before the first upload.")
    if "react-native-google-mobile-ads" in deps and not re.search(r"ios_app_id|iosAppId", app.config_text or ""):
        add("IOS-LAUNCH-CRASH", "high",
            "react-native-google-mobile-ads is installed but no iOS app ID is configured, so the SDK stops the app "
            "at start.", subject="GADApplicationIdentifier",
            fix="Set the plugin's iosAppId (or ios_app_id) in the app config.")
    if not bundle and config_has(app, r"\bbundleIdentifier\b") is None:
        audit.unresolve("iOS bundle identifier", "the app config doesn't set ios.bundleIdentifier", file)
    audit.skip("Expo without an ios folder: Info.plist, privacy manifest, icon and launch screen are generated at "
               "build time and were only read from the app config.")


# permission: (rule, risk, what Play asks for)
SENSITIVE_PERMISSIONS = {
    "android.permission.READ_SMS": ("AND-PERM-SMS-CALLLOG", "SMS"),
    "android.permission.SEND_SMS": ("AND-PERM-SMS-CALLLOG", "SMS"),
    "android.permission.RECEIVE_SMS": ("AND-PERM-SMS-CALLLOG", "SMS"),
    "android.permission.RECEIVE_MMS": ("AND-PERM-SMS-CALLLOG", "SMS"),
    "android.permission.RECEIVE_WAP_PUSH": ("AND-PERM-SMS-CALLLOG", "SMS"),
    "android.permission.WRITE_SMS": ("AND-PERM-SMS-CALLLOG", "SMS"),
    "android.permission.READ_CALL_LOG": ("AND-PERM-SMS-CALLLOG", "Call Log"),
    "android.permission.WRITE_CALL_LOG": ("AND-PERM-SMS-CALLLOG", "Call Log"),
    "android.permission.PROCESS_OUTGOING_CALLS": ("AND-PERM-SMS-CALLLOG", "Call Log"),
    "android.permission.ACCESS_BACKGROUND_LOCATION": ("AND-PERM-BACKGROUND-LOCATION", "background location"),
    "android.permission.MANAGE_EXTERNAL_STORAGE": ("AND-PERM-ALL-FILES", "all files access"),
    "android.permission.QUERY_ALL_PACKAGES": ("AND-PERM-PACKAGES", "QUERY_ALL_PACKAGES"),
    "android.permission.REQUEST_INSTALL_PACKAGES": ("AND-PERM-INSTALL", "REQUEST_INSTALL_PACKAGES"),
    "android.permission.READ_MEDIA_IMAGES": ("AND-PERM-PHOTO-VIDEO", "photo and video permissions"),
    "android.permission.READ_MEDIA_VIDEO": ("AND-PERM-PHOTO-VIDEO", "photo and video permissions"),
    "android.permission.USE_EXACT_ALARM": ("AND-PERM-EXACT-ALARM", "USE_EXACT_ALARM"),
    "android.permission.USE_FULL_SCREEN_INTENT": ("AND-PERM-FULL-SCREEN", "USE_FULL_SCREEN_INTENT"),
}
SENSITIVE_TEXT = {
    "AND-PERM-SMS-CALLLOG": "Only apps that can be the default SMS, Phone or Assistant handler, or fit one of Play's "
                            "listed exceptions, may use SMS and Call Log permissions, and the Permissions Declaration "
                            "Form must be approved first.",
    "AND-PERM-BACKGROUND-LOCATION": "Play asks for a declaration, a short video of the feature, and an in-app "
                                    "disclosure before the permission request. Updates can be blocked until it is approved.",
    "AND-PERM-ALL-FILES": "Only file managers, backup, antivirus and similar apps whose core purpose needs every file "
                          "may use it, after a declaration.",
    "AND-PERM-PACKAGES": "Allowed only for apps whose core purpose needs to see every installed app (device search, "
                         "antivirus, file managers, browsers), after a declaration. Most apps can use <queries> instead.",
    "AND-PERM-INSTALL": "Allowed only when installing packages is the app's core purpose.",
    "AND-PERM-PHOTO-VIDEO": "Play allows these only when the app needs broad, repeated access to photos or videos; "
                            "apps that pick a few files must use the system photo picker. A declaration is required.",
    "AND-PERM-EXACT-ALARM": "USE_EXACT_ALARM is only for alarm clock, timer and calendar apps, and needs a declaration.",
    "AND-PERM-FULL-SCREEN": "On Android 14 and later it is granted automatically only to calling and alarm apps; "
                            "others must ask, and Play asks you to declare the use.",
}
SPECIAL_ACCESS = r"^android\.permission\.(?:BODY_SENSORS\w*|BIND_VPN_SERVICE)$|^android\.permission\.health\."


def manifest_permissions(module):
    perms = {}
    removed = set()
    for manifest in module.manifests:
        for node in manifest.root.iter():
            if node.tag not in ("uses-permission", "uses-permission-sdk-23"):
                continue
            name = node.get("name")
            if not name:
                continue
            if node.tool("node") == "remove":
                removed.add(name)
                continue
            perms.setdefault(name, (manifest.rel, node.line, node.get("maxSdkVersion")))
    for name in removed:
        perms.pop(name, None)
    return perms


def app_components(module):
    for manifest in module.manifests:
        for node in manifest.root.iter():
            if node.tag in ("activity", "activity-alias", "service", "receiver", "provider"):
                yield manifest, node


def android_code(audit, app, module):
    files = audit.files
    rels = []
    for module_dir in module.closure:
        src = posixpath.join(module_dir, "src")
        for rel in files.under(src, (".kt", ".java")):
            source_set = rel[len(src) + 1:].split("/")[0]
            if NON_SHIPPING_CONFIG.match(source_set) or source_set.lower().endswith("debug"):
                continue
            rels.append(rel)
    shared = [f for f in app.shared_files if not re.search(r"\.(?:ios|web|windows|macos)\.\w+$", f)]
    return CodeSet(files, rels), CodeSet(files, rels + shared)


def check_android_module(audit, app, module):
    files = audit.files
    native, code = android_code(audit, app, module)
    build = module.build_file
    build_code = module.gradle.code(build)
    target = module.dir or "app"

    def add(rule, risk, message, **kw):
        kw.setdefault("platform", "android")
        kw.setdefault("target", target)
        return audit.add(Finding(rule, risk, message, **kw))

    required = int(LIMITS["play_target_sdk_" + module.form_factor] if module.form_factor != "phone"
                   else LIMITS["play_target_sdk"])
    sdk = module.target_sdk
    if sdk.text and sdk.text.isdigit():
        level = int(sdk.text)
        if level < required:
            add("AND-TARGET-SDK", "high",
                "targetSdk is %d%s. Since 31 August 2026 new apps and updates%s must target API %d or higher." % (
                    level, " (%s)" % sdk.note if sdk.note else "",
                    "" if module.form_factor == "phone" else " for %s" % module.form_factor, required),
                file=sdk.file, line=sdk.line, subject="target",
                fix="Raise targetSdk to %d and test the behaviour changes of each API level you skip (this script "
                    "won't change it)." % required)
    else:
        audit.unresolve("targetSdk of %s" % target, sdk.unresolved or "not found", sdk.file, sdk.line)
        level = None

    perms = manifest_permissions(module)
    for name, (rel, line, max_sdk) in sorted(perms.items()):
        if name in SENSITIVE_PERMISSIONS:
            rule, label = SENSITIVE_PERMISSIONS[name]
            if max_sdk and max_sdk.isdigit() and int(max_sdk) < 29 and rule != "AND-PERM-SMS-CALLLOG":
                continue
            risk = "low" if rule == "AND-PERM-FULL-SCREEN" else "medium"
            short = name.rsplit(".", 1)[-1]
            add(rule, risk, "%s is declared. %s" % (short, SENSITIVE_TEXT[rule]),
                file=rel, line=line, subject=short,
                fix="Remove it if the feature can work without it; otherwise fill in the Play Console declaration "
                    "(`drafts` writes a starting point).")
        elif re.match(SPECIAL_ACCESS, name):
            add("AND-PERM-SPECIAL", "low",
                "%s is declared. Play reviews apps that use it more closely and may ask what it is for." % name,
                certainty="check", file=rel, line=line, subject=name.rsplit(".", 1)[-1],
                fix="Make sure the store listing and privacy policy describe the feature that needs it.")
    exact = perms.get("android.permission.SCHEDULE_EXACT_ALARM")
    if exact:
        uses = native.find(r"\bsetExact(?:AndAllowWhileIdle)?\s*\(|\bsetAlarmClock\s*\(")
        guarded = native.find(r"\bcanScheduleExactAlarms\s*\(")
        if uses and not guarded:
            add("AND-PERM-EXACT-ALARM", "medium",
                "The app schedules exact alarms but never calls canScheduleExactAlarms(). On Android 14 and later "
                "SCHEDULE_EXACT_ALARM is denied by default for most new installs, and the call throws.",
                file=uses[0], line=uses[1], subject="SCHEDULE_EXACT_ALARM",
                fix="Check canScheduleExactAlarms() first and fall back to an inexact alarm.")

    for manifest, node in app_components(module):
        if node.tag == "service" and node.get("permission") == "android.permission.BIND_ACCESSIBILITY_SERVICE":
            add("AND-PERM-ACCESSIBILITY", "medium",
                "The app declares an accessibility service (%s). Play requires a declaration and a prominent "
                "disclosure unless the app is an accessibility tool (isAccessibilityTool)." % node.get("name"),
                file=manifest.rel, line=node.line, subject="service",
                fix="Fill in the AccessibilityService declaration in Play Console.")

    check_android_components(audit, module, perms, native, level, add)
    check_android_build(audit, app, module, build_code, add)
    check_native_libraries(audit, module, add)
    return code


def check_android_components(audit, module, perms, native, level, add):
    files = audit.files
    targets_31 = level is None or level >= 31
    for manifest, node in app_components(module):
        filters = [c for c in node.children if c.tag == "intent-filter"]
        if filters and node.get("exported") is None and targets_31 and node.tool("node") != "remove":
            launcher = any(c.tag == "category" and c.get("name") in ("android.intent.category.LAUNCHER",
                                                                      "android.intent.category.LEANBACK_LAUNCHER")
                           for f in filters for c in f.children)
            add("AND-EXPORTED", "high",
                "<%s %s> has an intent filter but no android:exported. Apps targeting Android 12 or later must "
                "set it, or the app can't be installed." % (node.tag, node.get("name")),
                file=manifest.rel, line=node.line, subject=node.get("name") or node.tag,
                fix='Add android:exported="%s".' % ("true" if launcher else "true or false (false unless other apps "
                                                                              "must start it)"),
                edit=("exported", manifest.rel, node.line, node.tag) if launcher else None)
    targets_34 = level is None or level >= 34
    if not targets_34:
        return
    services = [(m, n) for m, n in app_components(module) if n.tag == "service"]
    own_classes = {posixpath.basename(src.rel).split(".")[0] for src in native.sources}
    for manifest, node in services:
        types = [t for t in (node.get("foregroundServiceType") or "").split("|") if t]
        if node.tool("node") == "remove":
            continue
        # A library's own service brings its permissions in the library manifest, which isn't read here.
        own = (node.get("name") or "").split(".")[-1] in own_classes
        for fgs in types:
            if fgs == "shortService":
                continue
            needed = "android.permission.FOREGROUND_SERVICE_" + re.sub(r"([a-z])([A-Z])", r"\1_\2", fgs).upper()
            if needed not in perms and own:
                add("AND-FGS-TYPE", "high",
                    "Service %s has foregroundServiceType=\"%s\" but %s isn't declared. Starting it throws a "
                    "SecurityException on Android 14 and later." % (node.get("name"), fgs, needed.rsplit(".", 1)[-1]),
                    file=manifest.rel, line=node.line, subject=needed.rsplit(".", 1)[-1],
                    fix="Declare <uses-permission android:name=\"%s\" />." % needed,
                    edit=("fgs_permission", manifest.rel, needed))
            add("AND-FGS-DECLARATION", "low",
                "Service %s runs as a %s foreground service. Play Console asks you to declare each foreground "
                "service type with a description and a video." % (node.get("name"), fgs),
                file=manifest.rel, line=node.line, subject=fgs,
                fix="Fill in the foreground service declaration (`drafts` writes a starting point).")
        if types and own and "android.permission.FOREGROUND_SERVICE" not in perms:
            add("AND-FGS-TYPE", "high",
                "Service %s is a foreground service but FOREGROUND_SERVICE isn't declared." % node.get("name"),
                file=manifest.rel, line=node.line, subject="FOREGROUND_SERVICE",
                fix='Declare <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />.',
                edit=("fgs_permission", manifest.rel, "android.permission.FOREGROUND_SERVICE"))
        if not types:
            cls = (node.get("name") or "").split(".")[-1]
            if not cls:
                continue
            for src in native.sources:
                if posixpath.basename(src.rel).split(".")[0] == cls and re.search(r"\bstartForeground\s*\(", src.bare):
                    hit = re.search(r"\bstartForeground\s*\(", src.bare)
                    add("AND-FGS-TYPE", "high",
                        "Service %s calls startForeground() but its manifest entry has no foregroundServiceType. "
                        "That throws MissingForegroundServiceTypeException on Android 14 and later." % node.get("name"),
                        file=manifest.rel, line=node.line, subject=cls,
                        fix="Add android:foregroundServiceType with the type that matches the work, and its "
                            "FOREGROUND_SERVICE_* permission.", evidence=["%s:%d" % (src.rel, src.line(hit.start()))])
                    break


def check_android_build(audit, app, module, build_code, add):
    build = module.build_file
    release = release_block(build_code)
    if release:
        body = build_code[release[0]:release[1]]
        sign = re.search(r"signingConfig\s*(?:=\s*)?signingConfigs\.(?:debug\b|getByName\(\s*[\"']debug[\"']\s*\))", body)
        other = re.search(r"signingConfig\s*(?:=\s*)?signingConfigs\.(?!debug\b|getByName\(\s*[\"']debug)\w+", body)
        if sign and other:
            add("AND-SIGNING", "medium",
                "The release build type falls back to the debug key when its release signing config isn't set up. "
                "Make sure the build you upload is signed with the upload key.",
                file=build, line=line_of(build_code, release[0] + sign.start()), subject="debug-key",
                certainty="check", fix="Build the release bundle where the signing properties are present, or fail "
                                       "the build when they're missing instead of falling back.")
        elif sign:
            add("AND-SIGNING", "high",
                "The release build type is signed with the debug key. Google Play doesn't accept apps signed with "
                "a debug certificate.", file=build, line=line_of(build_code, release[0] + sign.start()),
                subject="debug-key",
                fix="Create an upload key and a release signing config (this script never changes signing).")
        debuggable = re.search(r"\b(?:isDebuggable\s*=\s*true|debuggable\s*(?:=\s*)?true)\b", body)
        if debuggable:
            add("AND-DEBUGGABLE", "high",
                "The release build type is debuggable.", file=build,
                line=line_of(build_code, release[0] + debuggable.start()), subject="release",
                fix="Remove debuggable from the release build type.")
        minify = re.search(r"\b(?:isMinifyEnabled|minifyEnabled)\s*(?:=\s*)?([\w.]+)[ \t]*(\S?)", body)
        minify_value = "false" if not minify else minify.group(1)
        if minify and re.match(r"^[A-Za-z_]\w*$", minify_value) and minify_value not in ("true", "false") \
                and minify.group(2) in ("", "\n", "}"):
            found = re.search(r"\b%s\s*=\s*(true|false)\b" % re.escape(minify_value), build_code)
            minify_value = found.group(1) if found else module.gradle.lookup_name(minify_value).text
        if app.framework != "flutter" and minify_value == "false":
            add("AND-DEX", "low",
                "Code shrinking (R8) is off for release builds. From 15 February 2027 Play asks apps with more than "
                "10 MB of DEX code to optimise it.", certainty="check", file=build,
                line=line_of(build_code, release[0] + minify.start()) if minify else line_of(build_code, release[0]),
                subject="minify", fix="Turn on minifyEnabled with keep rules, and test the release build.")
    for manifest in module.manifests:
        app_node = next(manifest.root.iter("application"), None)
        if app_node is None:
            continue
        if app_node.get("debuggable") == "true":
            add("AND-DEBUGGABLE", "high", "The manifest sets android:debuggable=\"true\".",
                file=manifest.rel, line=app_node.line, subject="manifest",
                fix="Remove android:debuggable; the build type decides it.")
        if app_node.get("usesCleartextTraffic") == "true":
            add("AND-CLEARTEXT", "low",
                "usesCleartextTraffic is true, so the app may send data over plain HTTP. Data safety asks whether "
                "data is encrypted in transit.", file=manifest.rel, line=app_node.line, subject="cleartext",
                fix="Limit plain HTTP to the hosts that need it with a network security config.")
    app_id = module.application_id
    if app_id.text and re.match(r"(?i)^com\.example\b", app_id.text):
        add("AND-APPLICATION-ID", "high",
            "applicationId is %s. Play Console is widely reported to refuse com.example package names, and the "
            "ID can't change after the first upload." % app_id.text, file=app_id.file, line=app_id.line, subject="package",
            fix="Choose an application ID under your own domain (this script won't change it).")
    for abi_hit in re.finditer(r"abiFilters\s*(?:\+=|=|\.addAll\()?\s*(?:listOf\(|setOf\()?([^\n)]*)", build_code):
        abis = re.findall(r"['\"]([\w-]+)['\"]", abi_hit.group(1))
        problem = [a for a, b in (("armeabi-v7a", "arm64-v8a"), ("x86", "x86_64")) if a in abis and b not in abis]
        if problem:
            add("AND-64BIT", "high",
                "abiFilters includes %s without its 64-bit version. Play requires 64-bit code for every 32-bit ABI "
                "you ship." % ", ".join(problem), file=build, line=line_of(build_code, abi_hit.start()),
                subject="abiFilters", fix="Add arm64-v8a (and x86_64 if you ship x86).")
    billing = [d for d in module.deps if re.match(r"^com\.android\.billingclient:billing(?:-ktx)?$", d[0])]
    for name, version, rel, line in billing[:1]:
        v = version_tuple(version)
        if v and v[0] < int(LIMITS["play_min_billing_library"]):
            add("AND-BILLING-LIBRARY", "high",
                "Play Billing Library %s is too old: new apps and updates need version %s or later since the "
                "1 November 2026 extension ended." % (version, LIMITS["play_min_billing_library"]),
                file=rel, line=line, subject="billing",
                fix="Upgrade to Billing Library %s and follow Google's migration guide. This changes billing code, "
                    "so review it by hand." % LIMITS["play_min_billing_library"])
        elif not v:
            audit.unresolve("Play Billing Library version", "couldn't resolve %r" % version, rel, line)
    admob = [d for d in module.deps if re.match(r"^com\.google\.android\.gms:play-services-ads(?:-lite)?$", d[0])]
    if app.framework == "flutter":
        admob = admob or [d for d in app.deps["shared"] if d[0] == "google_mobile_ads"]
    if app.framework in ("react-native", "expo"):
        admob = admob or [d for d in app.deps["shared"] if d[0] == "react-native-google-mobile-ads"]
    if admob:
        has_id = any(node.get("name") == "com.google.android.gms.ads.APPLICATION_ID"
                     for manifest in module.manifests for node in manifest.root.iter("meta-data"))
        configured = app.config_text and re.search(r"android_app_id|androidAppId", app.config_text)
        if not has_id and not configured:
            add("AND-LAUNCH-CRASH", "high",
                "Google Mobile Ads is a dependency but the manifest has no com.google.android.gms.ads.APPLICATION_ID. "
                "The SDK stops the app at start without it.", file=admob[0][2], line=admob[0][3], subject="admob",
                fix="Add the <meta-data> entry with your AdMob app ID inside <application>.")


def check_android_payments(audit, app, code):
    dep = dep_named(app, "android", PAYMENT_SDKS.pattern)
    link = code.find(PAYMENT_HOSTS.pattern, strings=True)
    if not (dep or link):
        return
    where = link[:2] if link else dep[2:4]
    audit.add(Finding(
        "AND-EXTERNAL-PAYMENT", "medium",
        "The app takes payment outside Google Play Billing (%s). That is fine for physical goods and services, "
        "but digital goods, subscriptions and app features must use Play Billing unless the app is enrolled in "
        "one of Play's alternative billing or external offers programs (EEA, India, South Korea, United States)."
        % (link[2].group() if link else dep[0]),
        certainty="check", file=where[0], line=where[1], subject="payment", platform="android",
        fix="Use Play Billing for digital goods, or enrol in the program for the countries where you link out."))


def elf_info(data):
    """Return (machine, 64-bit, smallest LOAD alignment) for a shared library."""
    if not data or data[:4] != b"\x7fELF":
        return None
    is64 = data[4] == 2
    endian = "<" if data[5] == 1 else ">"
    try:
        machine = struct.unpack(endian + "H", data[18:20])[0]
        if is64:
            phoff = struct.unpack(endian + "Q", data[32:40])[0]
            phentsize, phnum = struct.unpack(endian + "HH", data[54:58])
        else:
            phoff = struct.unpack(endian + "I", data[28:32])[0]
            phentsize, phnum = struct.unpack(endian + "HH", data[42:46])
        aligns = []
        for i in range(phnum):
            off = phoff + i * phentsize
            p_type = struct.unpack(endian + "I", data[off:off + 4])[0]
            if p_type != 1:
                continue
            if is64:
                aligns.append(struct.unpack(endian + "Q", data[off + 48:off + 56])[0])
            else:
                aligns.append(struct.unpack(endian + "I", data[off + 28:off + 32])[0])
    except struct.error:
        return None
    return machine, is64, min(aligns) if aligns else None


def check_native_libraries(audit, module, add):
    files = audit.files
    by_abi = collections.defaultdict(list)
    for module_dir in module.closure:
        for rel in files.under(module_dir, (".so",)):
            m = re.search(r"/(armeabi-v7a|arm64-v8a|x86|x86_64|armeabi)/[^/]+\.so$", rel)
            if m:
                by_abi[m.group(1)].append(rel)
    for small, big in (("armeabi-v7a", "arm64-v8a"), ("x86", "x86_64"), ("armeabi", "arm64-v8a")):
        if by_abi.get(small) and not by_abi.get(big):
            add("AND-64BIT", "high",
                "The repo ships %s native libraries for %s but none for %s." % (
                    len(by_abi[small]), small, big), file=by_abi[small][0], subject=small,
                fix="Add the %s builds of these libraries." % big)
    for abi in ("arm64-v8a", "x86_64"):
        for rel in by_abi.get(abi, []):
            info = elf_info(files.read_bytes(rel, 65536))
            if info and info[2] is not None and info[2] < 0x4000:
                add("AND-16KB", "high",
                    "%s is aligned to %d bytes, not 16 KB. Apps targeting Android 15 or later must support 16 KB "
                    "pages, and from 1 February 2027 Play blocks updates that don't." % (rel, info[2]),
                    file=rel, subject=posixpath.basename(rel),
                    fix="Rebuild the library with NDK r28 or later (or -Wl,-z,max-page-size=16384), or update the "
                        "dependency that ships it.")


def check_expo_android(audit, app):
    file = app.config_file

    def add(rule, risk, message, **kw):
        kw.setdefault("platform", "android")
        kw.setdefault("file", file)
        return audit.add(Finding(rule, risk, message, **kw))

    value, line = None, None
    m = re.search(r"""["']?targetSdkVersion["']?\s*:\s*(\d+)""", app.config_text or "")
    if m:
        value, line = int(m.group(1)), line_of(app.config_text, m.start())
        where = "expo-build-properties in %s" % file
    else:
        expo = version_tuple(app.package_versions.get("expo", ""))
        if expo and expo[0] in EXPO_TARGET_SDK:
            value, where = EXPO_TARGET_SDK[expo[0]], "the default of Expo SDK %d" % expo[0]
        else:
            audit.unresolve("targetSdk of the Expo app", "Expo SDK %s isn't in the table; check the SDK's release "
                            "notes" % app.package_versions.get("expo", "?"), file)
    if value is not None and value < int(LIMITS["play_target_sdk"]):
        add("AND-TARGET-SDK", "high",
            "targetSdk is %d (%s). New apps and updates must target API %s or higher." % (
                value, where, LIMITS["play_target_sdk"]), line=line, subject="target",
            fix="Upgrade Expo, or set android.targetSdkVersion with expo-build-properties.")
    perms = re.search(r"""["']?permissions["']?\s*:\s*\[([^\]]*)\]""", app.config_text or "")
    if perms:
        start = perms.start(1)
        for pm in re.finditer(r"""["']((?:android\.permission\.)?[A-Z_]+)["']""", perms.group(1)):
            name = pm.group(1)
            full = name if name.startswith("android.") else "android.permission." + name
            if full in SENSITIVE_PERMISSIONS:
                rule, _ = SENSITIVE_PERMISSIONS[full]
                add(rule, "low" if rule == "AND-PERM-FULL-SCREEN" else "medium",
                    "%s is in android.permissions. %s" % (full.rsplit(".", 1)[-1], SENSITIVE_TEXT[rule]),
                    line=line_of(app.config_text, start + pm.start()), subject=full.rsplit(".", 1)[-1],
                    fix="Remove it if the feature can work without it, or fill in the Play Console declaration.")
    if re.search(r"isAndroidBackgroundLocationEnabled[\"']?\s*:\s*true", app.config_text or ""):
        add("AND-PERM-BACKGROUND-LOCATION", "medium",
            "expo-location is set to add background location. %s" % SENSITIVE_TEXT["AND-PERM-BACKGROUND-LOCATION"],
            line=config_has(app, r"isAndroidBackgroundLocationEnabled"), subject="ACCESS_BACKGROUND_LOCATION",
            fix="Turn it off unless a core feature needs location while the app is closed.")
    package, pline = config_string(app, "package")
    if package and re.match(r"(?i)^com\.example\b", package):
        add("AND-APPLICATION-ID", "high", "android.package is %s, a template value." % package, line=pline,
            subject="package", fix="Choose a package name under your own domain before the first upload.")
    audit.skip("Expo without an android folder: the manifest and Gradle files are generated at build time; "
               "permissions added by Expo modules weren't checked.")


LOCAL_HOST = re.compile(r"^(?:localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|10\.0\.2\.2|10\.0\.3\.2|192\.168\.\d+\.\d+|"
                        r"10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+|[\w-]+\.local|[\w-]+\.test)$", re.I)
PLACEHOLDER_HOST = re.compile(r"(?i)(?:^|\.)(?:example\.(?:com|org|net)|yourdomain\.\w+|your-?domain\.\w+|yourcompany\.\w+|"
                              r"your-?website\.\w+|mywebsite\.\w+|mycompany\.\w+|domain\.com|website\.com|test\.com|"
                              r"foo\.(?:com|bar)|placeholder\.\w+|todo\.\w+)$")
RELEVANT_LINK = re.compile(r"(?i)privacy|terms|\btos\b|legal|support|help|contact|eula|policy|gdpr|delet|imprint|impressum")
URL = re.compile(r"""https?://[^\s"'<>`\\)\]},]+|https?:/[^/\s"'<>`]+""")
API_ASSIGN = re.compile(r"""(?i)(?:base|api|server|backend|endpoint|host)\w*["']?\s*[:=]\s*\(?["']?$""")
DEV_ONLY_LINE = re.compile(r"__DEV__|kDebugMode|kReleaseMode|BuildConfig\.DEBUG|\bDEBUG\b|isDebug|loadDataWithBaseURL|baseURL:"
                           r"|(?i:emulator|simulator|development|referr?er|origin)|(?i:(?<![a-z])dev(?![a-z]))|Test[A-Z0-9_]|\btest[A-Z_]|\bIS_E2E\b"
                           r"|window\.location|\bIS_WEB\b|\bisWeb\b|defaultLaunchURL|dev-client")
AD_TEST_ID = re.compile(r"ca-app-pub-3940256099942544")
LOREM = re.compile(r"(?i)\blorem ipsum\b")


def platform_label(platforms):
    return "both" if len(platforms) > 1 else (platforms[0] if platforms else None)


def check_common(audit, app, code, platforms):
    """Checks that apply to the app on every platform it ships on."""
    files = audit.files
    plat = platform_label(platforms)
    resources = strings_files(audit, app)
    res_text = {rel: files.text(rel) or "" for rel in resources}
    configs = [t.plist_file for t in app.ios if t.plist_file] + \
              [m.rel for module in app.android for m in module.manifests] + \
              ([app.config_file] if app.config_file else [])

    def add(rule, risk, message, **kw):
        kw.setdefault("platform", plat)
        return audit.add(Finding(rule, risk, message, **kw))

    def search_everywhere(pattern):
        hit = code.find(pattern, strings=True)
        if hit:
            return hit[:2]
        rx = re.compile(pattern)
        for rel in resources + configs:
            text = res_text.get(rel) if rel in res_text else files.text(rel) or ""
            m = rx.search(text)
            if m:
                return rel, line_of(text, m.start())
        return None

    urls = []
    for src in code.sources:
        for m in URL.finditer(src.code):
            urls.append((m.group(), src.rel, src.line(m.start()), src.code[max(0, m.start() - 80):m.start()]))
    for rel in resources + configs:
        text = res_text.get(rel) if rel in res_text else files.text(rel) or ""
        for m in URL.finditer(text):
            urls.append((m.group(), rel, line_of(text, m.start()), text[max(0, m.start() - 80):m.start()]))
    local_hosts = {}
    for url, rel, line, before in urls:
        url = url.rstrip(".;:")
        if re.search(r"[$%{]", url) or url.startswith(("http://schemas.", "http://www.w3.org", "http://ns.adobe")):
            continue
        host = re.sub(r"^https?:/+", "", url).split("/")[0].split(":")[0].split("?")[0].lower()
        relevant = bool(RELEVANT_LINK.search(url)) or bool(RELEVANT_LINK.search(before[-40:]))
        if not host or "." not in host and host != "localhost" or re.match(r"^https?:/[^/]", url):
            if relevant:
                add("COM-LINK", "medium", "The link %r is malformed." % url, file=rel, line=line, subject=url,
                    fix="Fix the address.")
            continue
        if LOCAL_HOST.match(host):
            text = files.text(rel) or ""
            # A bare host without a port is usually a referrer, origin or web view base, not a server.
            if not re.search(r"^https?://[^/]+:\d+|^https?://[^/]+/.", url):
                continue
            source_line = "\n".join(text.split("\n")[max(0, line - 5):line])
            if not DEV_ONLY_LINE.search(source_line):
                local_hosts.setdefault(host, (rel, line, url))
            continue
        is_api = bool(API_ASSIGN.search(before))
        if PLACEHOLDER_HOST.search(host) and (relevant or is_api):
            add("COM-LINK", "medium",
                "%s points to a placeholder domain (%s)." % (url, host), file=rel, line=line, subject=url,
                fix="Replace it with the real address before submitting.")
            continue
        if not relevant:
            continue
        if url.startswith("http://"):
            add("COM-LINK", "low", "%s uses plain HTTP." % url, file=rel, line=line, subject=url,
                fix="Serve it over HTTPS; in-app web views block plain HTTP by default on iOS.")
        if "android" in platforms and re.search(r"(?i)privacy", url) and re.search(r"(?i)\.pdf(?:$|\?)", url):
            add("COM-LINK", "medium", "The privacy policy link %s is a PDF. Google Play requires an active web "
                "page, not a PDF." % url, file=rel, line=line, subject=url + "#pdf",
                fix="Publish the policy as an HTML page.", platform="android")
        audit.links.setdefault(url, "%s:%d" % (rel, line))
    for host, (rel, line, url) in sorted(local_hosts.items()):
        add("COM-LOCAL-URL", "medium",
            "The app code contains %s. If a release build uses it, reviewers get a broken app." % url,
            certainty="check", file=rel, line=line, subject=host,
            fix="Make sure release builds point at the production server.")

    if not search_everywhere(r"(?i)privacy"):
        add("COM-PRIVACY-POLICY", "medium",
            "No privacy policy link was found in the app. Both stores want the policy linked in the store listing "
            "and reachable inside the app.", certainty="check", subject="in-app",
            fix="Add a Privacy Policy link to the settings or about screen (it may also come from your server).")

    for src in code.sources:
        for m in AD_TEST_ID.finditer(src.code):
            line_text = src.code.split("\n")[src.line(m.start()) - 1]
            if re.search(r"(?i)debug|test|__DEV__|kReleaseMode|isDev|sandbox|\?.*:", line_text):
                continue
            add("COM-PLACEHOLDER", "medium",
                "Google's sample AdMob ID (ca-app-pub-3940256099942544) is in shipped code, so release builds would "
                "show test ads.", file=src.rel, line=src.line(m.start()), subject="admob-test-id",
                fix="Use your own ad unit IDs in release builds.")
            break
    for rel, text in list(res_text.items()) + [(src.rel, src.code) for src in code.sources]:
        m = LOREM.search(text)
        if m:
            add("COM-PLACEHOLDER", "medium", "Placeholder text (lorem ipsum) in %s." % rel, file=rel,
                line=line_of(text, m.start()), subject="lorem-%s" % rel,
                fix="Replace it with real text; App Review rejects placeholder content.")

    creates = search_everywhere(ACCOUNT_CREATE)
    social = dep_named(app, "ios", SOCIAL_LOGIN["deps"]) or dep_named(app, "android", SOCIAL_LOGIN["deps"])
    deletes = search_everywhere(ACCOUNT_DELETE)
    signs_in = search_everywhere(SIGN_IN)
    audit.facts["accounts"].add(bool(creates or social))
    if creates and not deletes:
        if "ios" in platforms:
            add("IOS-ACCOUNT-DELETION", "medium",
                "The app seems to let people create accounts (%s:%d) and no account deletion was found. Apps that "
                "allow account creation must let people start deleting it inside the app; deactivating isn't enough." %
                creates, certainty="check", file=creates[0], line=creates[1], subject="account", platform="ios",
                fix="Add Delete account to the account settings. It may open a web page to finish, and Sign in with "
                    "Apple tokens must be revoked.")
        if "android" in platforms:
            add("AND-ACCOUNT-DELETION", "medium",
                "The app seems to let people create accounts (%s:%d) and no account deletion was found. Play asks "
                "for a way to delete the account in the app and a web link in the Data safety form." % creates,
                certainty="check", file=creates[0], line=creates[1], subject="account", platform="android",
                fix="Add Delete account in the app and publish a web page where people can request deletion.")
    if creates or signs_in or social:
        where = creates or signs_in or (social[2], social[3])
        audit.facts["login"].add(True)
        add("COM-REVIEW-ACCESS", "medium",
            "The app has sign-in. Reviewers need a working demo account (or a demo mode) and any steps to reach "
            "every feature, or the review stops.", certainty="check", file=where[0], line=where[1], subject="login",
            fix="Enter a demo account that doesn't expire in App Review Information and in Play Console > App access. "
                "`drafts` writes the notes.")

    ai_dep = next((d for d in app.deps["shared"] + app.deps["ios"] + app.deps["android"] if AI_SDKS.match(d[0])), None)
    ai_host = code.find(AI_HOSTS.pattern, strings=True)
    if ai_dep or ai_host:
        where = ai_host[:2] if ai_host else (ai_dep[2], ai_dep[3])
        audit.facts["ai"].add(ai_host[2].group() if ai_host else ai_dep[0])
        add("COM-AI-SHARING", "medium",
            "The app sends data to a third-party AI service (%s). Guideline 5.1.2(i) asks apps to say so and get "
            "permission before sharing personal data with third-party AI, and Play's AI policy asks for a way to "
            "report offensive generated content." % (ai_host[2].group() if ai_host else ai_dep[0]),
            certainty="check", file=where[0], line=where[1], subject="ai",
            fix="Tell people which provider receives their data and ask before the first request; add a report "
                "button on generated content; mention the service in the review notes and privacy policy.")

    sdks = {}
    for platform in platforms:
        for sdk, name, rel, line in sdk_hits(app, platform):
            sdks.setdefault(sdk.name, (sdk, rel, line))
    if sdks:
        audit.sdks.update(sdks)
        first = sorted(sdks.values(), key=lambda v: v[1])[0]
        add("COM-DATA-DISCLOSURE", "low",
            "These SDKs collect data you must declare in App Privacy and Data safety: %s." % ", ".join(sorted(sdks)),
            file=first[1], line=first[2], subject="sdks",
            fix="Use `drafts` for a starting point and check each vendor's own disclosure page.")
    families = search_everywhere(r"tagForChildDirectedTreatment\s*[:=(]\s*(?:true|1|TAG_FOR_CHILD_DIRECTED_TREATMENT_TRUE)"
                                 r"|TAG_FOR_CHILD_DIRECTED_TREATMENT_TRUE|tagForUnderAgeOfConsent\s*[:=(]\s*true"
                                 r"|maxAdContentRating\s*[:=(]\s*\S*\bG\b")
    if families and "android" in platforms:
        add("AND-FAMILIES", "medium",
            "Ads are configured for children (%s:%d). If children are in the app's target audience, the Families "
            "policy applies: only Families self-certified ad SDKs, no advertising ID, no location permissions." %
            families, certainty="check", file=families[0], line=families[1], subject="children", platform="android",
            fix="Check the target audience you'll select in Play Console against the Families requirements.")

    check_store_listing(audit, app)


def check_store_listing(audit, app):
    files = audit.files
    root = app.root
    meta_dirs = sorted({posixpath.dirname(r) for r in files.under(root, ("name.txt", "title.txt"), skip_tests=False)
                        if "/metadata/" in "/" + r})

    def add(rule, risk, message, **kw):
        return audit.add(Finding(rule, risk, message, **kw))

    limits = {
        "name.txt": ("ios", int(LIMITS["app_store_name_chars"]), "chars"),
        "subtitle.txt": ("ios", int(LIMITS["app_store_subtitle_chars"]), "chars"),
        "keywords.txt": ("ios", int(LIMITS["app_store_keywords_bytes"]), "bytes"),
        "promotional_text.txt": ("ios", int(LIMITS["app_store_promotional_chars"]), "chars"),
        "description.txt": ("ios", int(LIMITS["app_store_description_chars"]), "chars"),
        "title.txt": ("android", int(LIMITS["play_title_chars"]), "chars"),
        "short_description.txt": ("android", int(LIMITS["play_short_description_chars"]), "chars"),
        "full_description.txt": ("android", int(LIMITS["play_full_description_chars"]), "chars"),
    }
    for folder in meta_dirs:
        for name, (platform, limit, unit) in limits.items():
            rel = posixpath.join(folder, name)
            if not files.exists(rel):
                continue
            text = (files.text(rel) or "").strip()
            size = len(text.encode("utf-8")) if unit == "bytes" else len(text)
            if size > limit:
                add("COM-METADATA", "medium", "%s is %d %s; the limit is %d." % (rel, size, unit, limit),
                    file=rel, subject=rel, platform=platform, fix="Shorten it.")
            if platform == "ios" and re.search(r"(?i)\bandroid\b|google play|play store", text):
                add("COM-METADATA", "medium",
                    "%s mentions another mobile platform. Guideline 2.3.10 doesn't allow other platforms' names in "
                    "App Store metadata." % rel, file=rel, line=line_of(text, re.search(
                        r"(?i)\bandroid\b|google play|play store", text).start()), subject=rel + "-platform",
                    platform="ios", fix="Remove the reference.")
            if name == "title.txt" and (re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", text) or
                                        re.search(r"(?i)\b(?:free|best|#1|top|no\.? ?1|new|sale|discount)\b", text) or
                                        (text.isupper() and len(text) > 3)):
                add("COM-METADATA", "medium",
                    "The Play title \"%s\" uses emoji, all caps or a promotional word, which Play's metadata policy "
                    "doesn't allow in titles." % text, file=rel, subject=rel + "-title", platform="android",
                    fix="Use the plain app name.")
    shots = [r for r in files.under(root, (".png", ".jpg", ".jpeg"), skip_tests=False)
             if re.search(r"(?:^|/)fastlane/(?:screenshots|metadata/android/[^/]+/images/\w*[Ss]creenshots)/", r)]
    apple_sizes = APPLE_SCREENSHOT_SIZES
    play_count = collections.Counter()
    alpha = collections.defaultdict(list)
    for rel in shots:
        head = files.read_bytes(rel, 65536)
        info = png_info(head)
        size = (info[0], info[1]) if info else jpeg_size(head)
        if not size:
            continue
        android = "/metadata/android/" in rel
        if android:
            play_count[posixpath.dirname(rel)] += 1
            if not (320 <= min(size) and max(size) <= 3840):
                add("COM-SCREENSHOT", "medium", "%s is %d x %d; Play needs each side between 320 and 3840 px." % (
                    rel, size[0], size[1]), file=rel, subject=rel, platform="android", fix="Export at a supported size.")
        else:
            if size not in apple_sizes and (size[1], size[0]) not in apple_sizes:
                add("COM-SCREENSHOT", "medium", "%s is %d x %d, which isn't an App Store screenshot size." % (
                    rel, size[0], size[1]), file=rel, subject=rel, platform="ios",
                    fix="Export at one of the sizes in Apple's screenshot specifications.")
        if info and info[2]:
            alpha[posixpath.dirname(rel)].append(rel)
    for folder, names in sorted(alpha.items()):
        android = "/metadata/android/" in folder
        add("COM-SCREENSHOT", "low", "%d screenshot%s in %s %s an alpha channel; both stores ask for screenshots "
            "without one." % (len(names), "" if len(names) == 1 else "s", folder, "has" if len(names) == 1 else "have"),
            file=names[0], subject=folder + "-alpha", platform="android" if android else "ios",
            evidence=names[1:6], fix="Export without transparency.")
    for folder, count in play_count.items():
        if "phoneScreenshots" in folder and count < 2:
            add("COM-SCREENSHOT", "medium", "%s has %d phone screenshot; Play needs at least 2." % (folder, count),
                file=folder, subject=folder, platform="android", fix="Add more screenshots.")


APPLE_SCREENSHOT_SIZES = {
    (1260, 2736), (1290, 2796), (1320, 2868), (1284, 2778), (1242, 2688), (1179, 2556), (1206, 2622),
    (1170, 2532), (1125, 2436), (1080, 2340), (1242, 2208), (750, 1334), (640, 1096), (640, 1136), (600, 1136),
    (640, 920), (640, 960), (600, 960), (1398, 2034), (2007, 2853), (2064, 2752), (2048, 2732), (1488, 2266),
    (1512, 2316), (1668, 2420), (1668, 2388), (1640, 2360), (1668, 2224), (1536, 2008), (1536, 2048),
    (1496, 2048), (768, 1004), (768, 1024), (748, 1024),
}


NOT_CHECKED = [
    "Whether the app works: crashes, dead ends and broken sign-in only show when it runs on a device.",
    "Compiled libraries: permissions merged in from library manifests, and APIs or purpose strings inside "
    "binary SDKs. Open the merged manifest in Android Studio and read App Store Connect's upload emails.",
    "Links: this script has no network access, so no link was opened.",
    "Answers typed into App Store Connect and Play Console (App Privacy, Data safety, age and content ratings, "
    "target audience), and screenshots or metadata outside fastlane folders.",
    "Content policies that need judgment: user-generated content moderation, medical or financial claims, "
    "gambling, kids' apps, intellectual property.",
]


def run_audit(root, platform=None, target=None, configuration=None, excludes=()):
    audit = Audit(root, platform, target, excludes)
    discover(audit, configuration)
    files = audit.files
    for app in audit.apps:
        platforms = [p for p in app.platforms() if not platform or p == platform]
        if not platforms:
            continue
        combined = CodeSet(files, [])
        if "ios" in platforms:
            ios_all = CodeSet(files, [])
            for t in app.ios:
                ios_all = ios_all.merged(check_ios_target(audit, app, t))
            if app.ios_expo:
                check_expo_ios(audit, app)
                ios_all = ios_all.merged(CodeSet(files, [f for f in app.shared_files
                                                         if not re.search(r"\.android\.\w+$", f)]))
            check_ios_app(audit, app, ios_all)
            combined = combined.merged(ios_all)
        if "android" in platforms:
            for module in app.android:
                combined = combined.merged(check_android_module(audit, app, module))
            if app.android_expo:
                check_expo_android(audit, app)
                combined = combined.merged(CodeSet(files, [f for f in app.shared_files
                                                           if not re.search(r"\.ios\.\w+$", f)]))
            check_android_payments(audit, app, combined)
        check_common(audit, app, combined, platforms)
    for text in NOT_CHECKED:
        audit.skip(text)
    return audit


def describe_app(app):
    lines = []
    for t in app.ios:
        dt = t.settings.get("IPHONEOS_DEPLOYMENT_TARGET")
        lines.append("iOS app target %s in %s (%s configuration%s)" % (
            t.name, t.project, t.configuration or "default", ", iOS %s+" % dt.text if dt else ""))
    if app.ios_expo:
        lines.append("iOS app from the Expo config %s (no ios folder)" % app.config_file)
    for m in app.android:
        sdk = m.target_sdk
        lines.append("Android app module %s (targetSdk %s%s)" % (
            m.dir or ".", sdk.text if sdk else "unresolved",
            ", %s" % sdk.where() if sdk and sdk.where() else ""))
    if app.android_expo:
        lines.append("Android app from the Expo config %s (no android folder)" % app.config_file)
    return lines


def reference_age_days(today=None):
    today = today or datetime.date.today()
    return (today - datetime.date(*map(int, REFERENCE_DATE.split("-")))).days


def format_finding(n, f):
    r = RULES[f.rule]
    head = "%d. **%s** `%s`" % (n, r.title, f.rule)
    tags = [f.platform] if f.platform and f.platform != "both" else ["iOS and Android"] if f.platform == "both" else []
    tags = [{"ios": "iOS", "android": "Android"}.get(t, t) for t in tags]
    if f.targets:
        tags.append(", ".join(f.targets))
    if tags:
        head += " · " + " · ".join(tags)
    out = [head]
    if f.location():
        out.append("   `%s`" % f.location())
    out.append("   %s" % f.message)
    for ev in f.evidence:
        out.append("   Also: `%s`" % ev)
    if f.fix:
        out.append("   Fix: %s" % f.fix)
    rule_line = "   Rule: %s (%s)" % (r.policy, r.url)
    if not r.verified:
        rule_line += ". Not confirmed on an official page, so it is never ranked High"
    out.append(rule_line)
    out.append("   Id: `%s`%s" % (f.id, " · automatic fix available" if f.edit else ""))
    return "\n".join(out)


def render_markdown(audit):
    out = ["# Store release clinic report", ""]
    out.append("Rules as checked on %s. App Store and Google Play rules change often; dates in this report are "
               "from that day." % REFERENCE_DATE)
    age = reference_age_days()
    if age > 120:
        out.append("")
        out.append("**The rule reference is %d days old.** Check the sources in reference/guidelines.md before "
                   "relying on this report." % age)
    out += ["", "## What was read", ""]
    for app in audit.apps:
        out.append("- **%s** (%s)" % (app.name, app.label()))
        for line in describe_app(app):
            out.append("  - %s" % line)
    findings = audit.sorted_findings()
    found = [f for f in findings if f.certainty == "found"]
    check = [f for f in findings if f.certainty == "check"]
    counts = collections.Counter(f.risk for f in found)
    out += ["", "## Summary", ""]
    out.append("Found in your code: %d high, %d medium, %d low. To check yourself: %d." % (
        counts["high"], counts["medium"], counts["low"], len(check)))
    if not counts["high"]:
        out.append("No high-risk problem was found. That is not a guarantee of approval.")
    n = 0
    out += ["", "## Found in your code"]
    if not found:
        out += ["", "Nothing."]
    for risk in RISKS:
        group = [f for f in found if f.risk == risk]
        if group:
            out += ["", "### %s" % risk.capitalize(), ""]
            for f in group:
                n += 1
                out += [format_finding(n, f), ""]
    out += ["", "## Check these yourself", "",
            "Static reading can't decide these. Each one is a question for you, not a verdict."]
    if not check:
        out += ["", "Nothing."]
    for risk in RISKS:
        group = [f for f in check if f.risk == risk]
        if group:
            out += ["", "### %s" % risk.capitalize(), ""]
            for f in group:
                n += 1
                out += [format_finding(n, f), ""]
    if audit.unresolved:
        out += ["", "## Could not resolve", ""]
        for what, why, file, line in audit.unresolved:
            where = " (`%s`)" % ("%s:%d" % (file, line) if line else file) if file else ""
            out.append("- %s: %s%s" % (what, why, where))
    if audit.links:
        out += ["", "## Links to open by hand", "",
                "These were found in the app. None was opened; check each one loads the right page."]
        out.append("")
        for url, where in sorted(audit.links.items())[:40]:
            out.append("- %s (`%s`)" % (url, where))
    out += ["", "## Not checked", ""]
    for text in audit.not_checked:
        out.append("- %s" % text)
    out.append("")
    return "\n".join(out)


def render_json(audit, extra=None):
    data = {
        "reference_date": REFERENCE_DATE,
        "apps": [{"name": a.name, "root": a.root, "framework": a.framework, "platforms": a.platforms(),
                  "read": describe_app(a)} for a in audit.apps],
        "findings": [f.to_dict() for f in audit.sorted_findings()],
        "unresolved": [{"what": w, "why": y, "file": f, "line": l} for w, y, f, l in audit.unresolved],
        "links_to_check": [{"url": u, "where": w} for u, w in sorted(audit.links.items())],
        "not_checked": audit.not_checked,
    }
    if extra:
        data.update(extra)
    return json.dumps(data, indent=2, ensure_ascii=False)


def xml_escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def edit_plist_key(text, key, value):
    if "<key>%s</key>" % key in text:
        return text
    end = text.rfind("</dict>", 0, text.rfind("</plist>"))
    if end < 0:
        raise ValueError("no top-level dictionary")
    line_start = text.rfind("\n", 0, end) + 1
    indent = re.search(r"^([ \t]*)<key>", text, re.M)
    indent = indent.group(1) if indent else "\t"
    if text[line_start:end].strip():
        line_start = end
        insert = "\n%s<key>%s</key>\n%s<string>%s</string>\n" % (indent, key, indent, xml_escape(value))
    else:
        insert = "%s<key>%s</key>\n%s<string>%s</string>\n" % (indent, key, indent, xml_escape(value))
    return text[:line_start] + insert + text[line_start:]


def pbx_quote(value):
    return '"%s"' % value.replace("\\", "\\\\").replace('"', '\\"')


def edit_pbx_key(text, target_name, key, value):
    root = OpenStepParser(text).parse()
    objects = root["objects"]
    target = next((o for o in objects.values() if isinstance(o, dict) and o.get("isa") == "PBXNativeTarget"
                   and o.get("name") == target_name), None)
    if not target:
        raise ValueError("target %s not found" % target_name)
    configs = objects.get(target.get("buildConfigurationList"), {}).get("buildConfigurations", [])
    setting = "INFOPLIST_KEY_" + key
    lines = text.split("\n")
    inserts = []
    for cid in configs:
        bs = objects.get(cid, {}).get("buildSettings")
        if not isinstance(bs, PDict) or setting in bs:
            continue
        after = sorted(k for k in bs if k > setting)
        if after:
            at = bs.lines[after[0]] - 1
            indent = re.match(r"^\s*", lines[at]).group()
        else:
            at = bs.end - 1
            indent = re.match(r"^\s*", lines[at]).group() + "\t"
        inserts.append((at, "%s%s = %s;" % (indent, setting, pbx_quote(value))))
    for at, line in sorted(inserts, reverse=True):
        lines.insert(at, line)
    return "\n".join(lines)


def manifest_entry(category, indent):
    code, meaning = DRAFT_REASONS[category]
    i2, i3 = indent + "\t", indent + "\t\t"
    return ("%s<dict>\n%s<!-- DRAFT: %s chosen for %s. Check the reason list in Apple's documentation, then "
            "delete this comment. -->\n%s<key>NSPrivacyAccessedAPIType</key>\n%s<string>%s</string>\n"
            "%s<key>NSPrivacyAccessedAPITypeReasons</key>\n%s<array>\n%s<string>%s</string>\n%s</array>\n%s</dict>\n") % (
        indent, i2, code, meaning, i2, i2, category, i2, i2, i3, code, i2, indent)


def new_privacy_manifest(categories):
    body = "".join(manifest_entry(c, "\t\t") for c in categories)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n<dict>\n'
            '\t<!-- DRAFT: list the data the app collects in NSPrivacyCollectedDataTypes, and set NSPrivacyTracking '
            'to match your App Privacy answers. -->\n'
            "\t<key>NSPrivacyAccessedAPITypes</key>\n\t<array>\n%s\t</array>\n"
            "\t<key>NSPrivacyCollectedDataTypes</key>\n\t<array/>\n"
            "\t<key>NSPrivacyTracking</key>\n\t<false/>\n"
            "\t<key>NSPrivacyTrackingDomains</key>\n\t<array/>\n"
            "</dict>\n</plist>\n") % body


def edit_manifest_add(text, categories):
    m = re.search(r"<key>NSPrivacyAccessedAPITypes</key>\s*(<array\s*/>|<array>)", text)
    if not m:
        entries = "".join(manifest_entry(c, "\t\t") for c in categories)
        return edit_plist_raw(text, "\t<key>NSPrivacyAccessedAPITypes</key>\n\t<array>\n%s\t</array>\n" % entries)
    key_line = text.rfind("\n", 0, m.start()) + 1
    indent = re.match(r"[ \t]*", text[key_line:]).group()
    entries = "".join(manifest_entry(c, indent + "\t") for c in categories)
    if m.group(1).startswith("<array") and m.group(1).endswith("/>"):
        return text[:m.start(1)] + "<array>\n" + entries + indent + "</array>" + text[m.end(1):]
    depth, pos = 1, m.end(1)
    for tag in re.finditer(r"<(/?)array\s*(/?)>", text[pos:]):
        if tag.group(2):
            continue
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            close = pos + tag.start()
            line_start = text.rfind("\n", 0, close) + 1
            return text[:line_start] + entries + text[line_start:]
    raise ValueError("unbalanced array")


def edit_plist_raw(text, insert):
    end = text.rfind("</dict>", 0, text.rfind("</plist>"))
    line_start = text.rfind("\n", 0, end) + 1
    return text[:line_start] + insert + text[line_start:]


def edit_exported(text, line, tag):
    lines = text.split("\n")
    for i in range(line - 1, min(len(lines), line + 5)):
        pos = lines[i].find("<" + tag)
        if pos >= 0:
            cut = pos + len(tag) + 1
            lines[i] = lines[i][:cut] + ' android:exported="true"' + lines[i][cut:]
            return "\n".join(lines)
    raise ValueError("<%s> not found near line %d" % (tag, line))


def edit_permission(text, permission):
    if 'android:name="%s"' % permission in text:
        return text
    matches = list(re.finditer(r"<uses-permission\b[^>]*>", text))
    if matches:
        last = matches[-1]
        line_start = text.rfind("\n", 0, last.start()) + 1
        indent = text[line_start:last.start()]
        if indent.strip():
            indent = "    "
        line_end = text.find("\n", last.end())
        line_end = len(text) if line_end < 0 else line_end
        return text[:line_end] + '\n%s<uses-permission android:name="%s" />' % (indent, permission) + text[line_end:]
    app = re.search(r"^([ \t]*)<application\b", text, re.M)
    if not app:
        raise ValueError("no <application> element")
    return text[:app.start()] + '%s<uses-permission android:name="%s" />\n\n' % (app.group(1), permission) + \
        text[app.start():]


def plan_fixes(audit, only=None):
    """Return {path: (old_text or None, new_text)} and the findings each change comes from."""
    changes, used, problems = {}, [], []
    files = audit.files
    for f in audit.sorted_findings():
        if not f.edit or (only is not None and f.id not in only):
            continue
        kind, args = f.edit[0], f.edit[1:]
        path = args[0]
        old = changes[path][1] if path in changes else (files.text(path) if files.exists(path) else None)
        original = changes[path][0] if path in changes else old
        try:
            if kind == "plist_key":
                new = edit_plist_key(old, args[1], args[2])
            elif kind == "pbx_key":
                new = edit_pbx_key(old, args[1], args[2], args[3])
            elif kind == "manifest_create":
                new = new_privacy_manifest(args[1]) if old is None else edit_manifest_add(old, args[1])
            elif kind == "manifest_add":
                new = edit_manifest_add(old, args[1])
            elif kind == "exported":
                new = edit_exported(old, args[1], args[2])
            elif kind == "fgs_permission":
                new = edit_permission(old, args[1])
            else:
                continue
        except (ValueError, KeyError, OpenStepError, TypeError) as exc:
            problems.append((f.id, str(exc)))
            continue
        if new != old:
            changes[path] = (original, new)
            used.append(f)
    return changes, used, problems


def diff_text(path, old, new):
    return "".join(difflib.unified_diff(
        (old or "").splitlines(True), new.splitlines(True),
        fromfile="/dev/null" if old is None else "a/" + path, tofile="b/" + path))


def run_fix(audit, only, write, as_json):
    available = [f for f in audit.sorted_findings() if f.edit]
    if only:
        unknown = [i for i in only if i not in {f.id for f in audit.findings}]
        no_fix = [i for i in only if i in {f.id for f in audit.findings} - {f.id for f in available}]
    else:
        unknown, no_fix = [], []
    changes, used, problems = plan_fixes(audit, set(only) if only else None)
    written = []
    if write:
        for path, (old, new) in changes.items():
            full = audit.files.abs(path)
            if old is None and os.path.exists(full):
                problems.append((path, "file appeared since the audit; not overwritten"))
                continue
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)
            written.append(path)
    if as_json:
        return json.dumps({
            "reference_date": REFERENCE_DATE, "written": written, "dry_run": not write,
            "fixes": [{"id": f.id, "rule": f.rule, "file": f.edit[1]} for f in used],
            "diffs": {p: diff_text(p, o, n) for p, (o, n) in changes.items()},
            "unknown_ids": unknown, "no_automatic_fix": no_fix,
            "problems": [{"id": i, "error": e} for i, e in problems],
        }, indent=2, ensure_ascii=False)
    out = ["# Store release clinic fixes", ""]
    if not available:
        out.append("No finding in this repository has an automatic fix.")
    for i in unknown:
        out.append("- `%s` isn't a finding in this repository." % i)
    for i in no_fix:
        out.append("- `%s` has no automatic fix; see the report for what to do." % i)
    if used:
        out.append("Changes for:")
        for f in used:
            out.append("- `%s`: %s" % (f.id, RULES[f.rule].title))
        out.append("")
        for path, (old, new) in changes.items():
            out.append("```diff")
            out.append(diff_text(path, old, new).rstrip("\n"))
            out.append("```")
            out.append("")
        created = [f for f in used if f.edit[0] == "manifest_create" and not f.edit[3]]
        for f in created:
            out.append("After it is created, add %s to the %s target in Xcode (File inspector > Target Membership). "
                       "This script doesn't edit the project file for that." % (f.edit[1], f.edit[4]))
        if any(f.edit[0] in ("plist_key", "pbx_key", "manifest_create", "manifest_add") for f in used):
            out.append("Text marked DRAFT must be rewritten before you submit; the audit keeps flagging it until then.")
    for i, e in problems:
        out.append("- Couldn't prepare `%s`: %s" % (i, e))
    out.append("")
    if write:
        out.append("Written: %s." % (", ".join(written) if written else "nothing"))
    elif used:
        ids = " ".join("--only '%s'" % f.id for f in used)
        out.append("Nothing was written. To apply, run: `clinic.py fix <path> --write %s`" % ids)
    out.append("Signing, bundle and application IDs, versions and billing code are never changed by this script.")
    return "\n".join(out) + "\n"


# Play Data safety type -> App Store App Privacy type, for the same disclosure.
APPLE_DATA_TYPE = {
    "Device or other IDs": "Identifiers > Device ID", "User IDs": "Identifiers > User ID",
    "Approximate location": "Location > Coarse Location", "Precise location": "Location > Precise Location",
    "App interactions": "Usage Data > Product Interaction", "Crash logs": "Diagnostics > Crash Data",
    "Diagnostics": "Diagnostics > Performance Data", "Purchase history": "Purchases > Purchase History",
    "Email address": "Contact Info > Email Address", "Phone number": "Contact Info > Phone Number",
    "Contacts": "Contacts > Contacts", "Photos": "User Content > Photos or Videos",
    "Voice or sound recordings": "User Content > Audio Data", "Calendar events": "User Content > Other User Content",
}
PERMISSION_DATA = {
    "android.permission.ACCESS_FINE_LOCATION": "Precise location",
    "android.permission.ACCESS_COARSE_LOCATION": "Approximate location",
    "android.permission.READ_CONTACTS": "Contacts",
    "android.permission.CAMERA": "Photos",
    "android.permission.RECORD_AUDIO": "Voice or sound recordings",
    "android.permission.READ_CALENDAR": "Calendar events",
    "NSLocationWhenInUseUsageDescription": "Precise location",
    "NSContactsUsageDescription": "Contacts",
    "NSCameraUsageDescription": "Photos",
    "NSPhotoLibraryUsageDescription": "Photos",
    "NSMicrophoneUsageDescription": "Voice or sound recordings",
    "NSCalendarsFullAccessUsageDescription": "Calendar events",
}
DECLARATION_QUESTIONS = {
    "AND-PERM-SMS-CALLLOG": "Which core feature needs it, and is the app able to be the default SMS or Phone handler, "
                            "or which listed exception applies?",
    "AND-PERM-BACKGROUND-LOCATION": "Which feature needs location while the app isn't in use, why foreground "
                                    "location isn't enough, and a link to a short video showing the disclosure, "
                                    "the permission prompt and the feature.",
    "AND-PERM-ALL-FILES": "Why the app's core purpose needs every file on the device and why the Storage Access "
                          "Framework or MediaStore isn't enough.",
    "AND-PERM-PACKAGES": "Which core feature needs to see every installed app, and why <queries> isn't enough.",
    "AND-PERM-INSTALL": "Why installing other packages is the app's core purpose.",
    "AND-PERM-PHOTO-VIDEO": "Why the app needs persistent, broad access to photos or videos rather than the "
                            "system photo picker.",
    "AND-PERM-EXACT-ALARM": "Show that the app is an alarm clock, timer or calendar app.",
    "AND-PERM-FULL-SCREEN": "Which alarm or incoming call feature shows a full-screen notification.",
    "AND-PERM-ACCESSIBILITY": "What the service does for people with disabilities, whether isAccessibilityTool is "
                              "set, and the text of the in-app disclosure.",
}
CRYPTO = r"\bimport\s+CryptoKit\b|\bCC(?:Crypt|Hmac|KeyDerivation)\w*\b|\bSecKeyCreate\w*\b|\bimport\s+(?:Sodium|CryptoSwift|OpenSSL)\b|\bpackage:(?:cryptography|encrypt|pointycastle)/|\bjavax\.crypto\b|\bCipher\.getInstance\b"


def build_drafts(audit):
    findings = audit.sorted_findings()
    platforms = {p for app in audit.apps for p in app.platforms()}
    out = ["# Store release clinic drafts", "",
           "Drafts to paste into App Store Connect and Play Console. Replace every [bracketed] part, and remove "
           "anything that isn't true for your app. Rules as checked on %s." % REFERENCE_DATE, ""]
    login = bool(audit.facts["login"])
    ai = sorted(audit.facts["ai"])
    usage_texts = []
    for app in audit.apps:
        for t in app.ios:
            for key in sorted(k for k in t.plist if USAGE_SUFFIX.match(k)):
                v = plist_value(t, key)
                if isinstance(v.text, str):
                    usage_texts.append((key, v.text))
    purchases = any(f.rule == "IOS-IAP-RESTORE" for f in findings) or any(
        dep_named(app, p, PURCHASE_DEPS) for app in audit.apps for p in ("ios", "android"))

    if "ios" in platforms:
        out += ["## App Review notes (App Store Connect > App Review Information > Notes)", "", "```"]
        out.append("[App name] lets [who] [do what]. [One more sentence on the main flow a reviewer should try.]")
        out.append("")
        if login:
            out += ["Sign-in: use this demo account. It doesn't expire and has sample data, so every feature can be "
                    "reached.", "  User name: [demo user]", "  Password: [password]",
                    "  [If sign-in sends a one-time code, say how the reviewer gets it, for example a fixed code for "
                    "this account.]", "  [Other account types (admin, staff, expired subscription) and their logins.]", ""]
        if usage_texts:
            out.append("Permissions the app asks for, and where:")
            for key, text in usage_texts:
                out.append("  - %s: [screen where it is asked]. \"%s\"" % (key, text))
            out.append("")
        if purchases:
            out += ["In-app purchases: [product names]. To reach them: [steps]. Restore Purchases is in "
                    "[screen].", ""]
        if ai:
            out += ["Third-party AI: when people use [feature], the app sends [what data] to %s. People are told "
                    "and asked before the first request in [screen]." % ", ".join(ai), ""]
        out += ["Tested on: [devices and iOS versions].",
                "[Hardware, region or account-specific behaviour the reviewer needs to know.]", "```", ""]
    if "android" in platforms:
        out += ["## App access (Play Console > App content > App access)", "", "```"]
        if login:
            out += ["All or some functionality is restricted.", "Instructions: open the app and sign in with",
                    "  User name: [demo user]", "  Password: [password]",
                    "  [Any code, location or other step needed to reach every feature.]"]
        else:
            out.append("All functionality is available without special access. [Confirm this is true.]")
        out += ["```", ""]

    declared = [f for f in findings if f.rule in DECLARATION_QUESTIONS]
    if declared:
        out += ["## Permission declarations (Play Console > App content > Sensitive permissions)", ""]
        for f in declared:
            out += ["### %s" % (f.subject or f.rule), "",
                    "Asked: %s" % DECLARATION_QUESTIONS[f.rule], "",
                    "```", "[Feature name] needs %s because [what the person does and what they get]. "
                    "[Why a less invasive option doesn't work.] Video: [link]" % (f.subject or "this permission"),
                    "```", ""]
    fgs = [f for f in findings if f.rule == "AND-FGS-DECLARATION"]
    if fgs:
        out += ["## Foreground service declarations (Play Console > App content > Foreground service permissions)", ""]
        for f in fgs:
            out += ["### %s" % f.subject, "", "```",
                    "Feature: [what the person starts and sees in the notification].",
                    "Why it must run now: [what breaks for the person if the system defers or stops it].",
                    "Video: [link showing the feature and its notification].", "```", ""]

    sdks = audit.sdks
    perms = set()
    for app in audit.apps:
        for module in app.android:
            perms.update(manifest_permissions(module))
        for t in app.ios:
            perms.update(k for k in t.plist if k in PERMISSION_DATA)
    rows = collections.OrderedDict()
    for name, (sdk, rel, line) in sorted(sdks.items()):
        if sdk.data:
            for dtype, purpose in sdk.data.items():
                rows.setdefault(dtype, []).append("%s: %s" % (sdk.name, purpose))
    for perm in sorted(perms):
        if perm in PERMISSION_DATA:
            rows.setdefault(PERMISSION_DATA[perm], []).append(
                "your app (%s), only if the data leaves the device" % perm.rsplit(".", 1)[-1])
    out += ["## Data safety (Play) and App Privacy (App Store)", "",
            "Built from the SDKs and permissions found. Each vendor's defaults depend on how you configure it, and "
            "data your own servers collect isn't visible here.", ""]
    if rows:
        out += ["| Data type (Play) | App Store equivalent | Collected by and why |", "|---|---|---|"]
        for dtype, who in rows.items():
            out.append("| %s | %s | %s |" % (dtype, APPLE_DATA_TYPE.get(dtype, "pick the closest type"), "; ".join(who)))
        out.append("")
    unknown = sorted(s.name for s, _, _ in sdks.values() if not s.data)
    if unknown:
        out += ["No fixed list for: %s. Read each vendor's disclosure page:" % ", ".join(unknown), ""]
        for name, (sdk, _, _) in sorted(sdks.items()):
            if not sdk.data:
                out.append("- %s: %s" % (sdk.name, sdk.url))
        out.append("")
    shared = sorted(n for n, (s, _, _) in sdks.items() if s.tracking)
    out += ["Other answers:", "",
            "- Is all user data encrypted in transit? %s" % (
                "Check: cleartext traffic is allowed in the manifest." if any(f.rule == "AND-CLEARTEXT" for f in findings)
                else "Yes, if every request uses HTTPS. [Confirm.]"),
            "- Can people request deletion of their data? %s" % (
                "Yes: [in-app path] and [web link for the Data safety form]." if audit.facts["accounts"] == {True}
                else "[Yes/No]"),
            "- Data shared with third parties: %s" % (", ".join(shared) + " share data for advertising or "
                                                       "attribution by default." if shared else "[none found in SDKs]"),
            "- App Store tracking: %s" % ("these SDKs may track; answer Tracking = Yes for the data they use unless "
                                          "you turned that off, and show the ATT prompt." if shared else
                                          "No tracking SDK found."), ""]

    if "ios" in platforms:
        crypto = None
        for app in audit.apps:
            for t in app.ios:
                hit = ios_code(audit, app, t).find(CRYPTO)
                if hit:
                    crypto = hit
        out += ["## Export compliance (Info.plist ITSAppUsesNonExemptEncryption)", ""]
        if crypto:
            out += ["The app uses encryption code of its own (`%s:%d`). Read Apple's export compliance guidance: "
                    "encryption used only for authentication, or the encryption built into iOS, is often exempt, "
                    "but proprietary or non-standard encryption needs documentation." % crypto[:2], ""]
        else:
            out += ["No encryption code of the app's own was found. If the app only uses encryption built into iOS "
                    "(HTTPS through URLSession, Keychain, Data Protection), the usual answer is:", ""]
        out += ["```xml", "<key>ITSAppUsesNonExemptEncryption</key>", "<false/>", "```", "",
                "This is a legal declaration made by you, not by this script. If the app is distributed in France, "
                "or uses non-exempt encryption, follow Apple's guidance instead.", ""]

    hints = []
    all_code = None
    for app in audit.apps:
        files = [f for f in app.shared_files]
        for t in app.ios:
            files += t.sources
        cs = CodeSet(audit.files, files)
        all_code = cs if all_code is None else all_code.merged(cs)
    if all_code:
        if all_code.find(UGC_HINTS, strings=True):
            hints.append("People can post or send content: answer the user-generated content questions, and Apple "
                         "expects filtering, reporting, blocking and a contact method (1.2).")
        if all_code.find(r"\bWKWebView\b|\bWebView\s*\(|webview_flutter|react-native-webview", strings=True):
            hints.append("The app shows web pages: if people can open any site, answer the unrestricted web access "
                         "question.")
        if all_code.find(r"(?i)\b(?:casino|betting|bet slip|poker|lottery|slot machine)\b", strings=True):
            hints.append("Gambling words appear in the app: real-money gambling has its own rules and licences on "
                         "both stores.")
    if ai:
        hints.append("AI-generated content: Play's AI-Generated Content policy applies; describe it in the rating "
                     "questionnaire where asked.")
    if sdks and any(s.tracking for s, _, _ in sdks.values()):
        hints.append("Ads: declare that the app contains ads (Play) and answer the advertising questions.")
    if purchases:
        hints.append("In-app purchases: both questionnaires ask about them.")
    out += ["## Age and content rating hints", ""]
    out += ["- %s" % h for h in hints] or ["- Nothing in the code points to a sensitive rating answer. Answer the "
                                           "questionnaires for what the app shows."]
    out.append("")

    missing = [f for f in findings if f.rule == "IOS-USAGE-MISSING"]
    if missing:
        out += ["## Purpose strings to add", ""]
        for f in missing:
            usage = USAGE_BY_KEY.get(f.subject)
            out.append("- %s: \"[App name] %s\"" % (f.subject, usage.draft if usage else "uses this to [say why]."))
        out.append("")
    return "\n".join(out)


def build_checklist(audit):
    platforms = {p for app in audit.apps for p in app.platforms()}
    findings = audit.sorted_findings()
    high = [f for f in findings if f.risk == "high" and f.certainty == "found"]
    items = []
    items.append(("Fix the %s high-risk item%s from `audit` and run it again." % (len(high), "" if len(high) == 1 else "s"))
                 if high else "Run `audit` again after your last change: no high-risk item now.")
    items += [
        "Go through every item under \"Check these yourself\" in the report.",
        "Privacy policy: a public HTTPS page (not a PDF) that names the app, lists the data the app and its SDKs "
        "collect, and is linked in the app and in both consoles.",
        "Open every link under \"Links to open by hand\" in the report.",
    ]
    if audit.facts["login"]:
        items.append("Demo account that doesn't expire, entered for reviewers in both consoles, with any one-time "
                     "code explained.")
    items.append("Screenshots show the app in use and match the current version; no claims you can't back up.")
    if "ios" in platforms:
        items += [
            "Build with Xcode %s or later; minimum iOS %s or later (from April 2027: Xcode %s and iOS %s)." % (
                LIMITS["ios_min_xcode"], LIMITS["ios_min_deployment_target"], LIMITS["ios_next_xcode"],
                LIMITS["ios_next_deployment_target"]),
            "App Store Connect: App Privacy answers match the drafts and your own server's data use.",
            "App Store Connect: age rating questionnaire answered (the questions changed in 2026).",
            "App Store Connect: support URL leads to a page with real contact information.",
            "App Store Connect: export compliance answered, or ITSAppUsesNonExemptEncryption set.",
            "App Store Connect: trader status set if you distribute in the EU (Digital Services Act).",
            "App Store Connect: Digital Goods and Services questionnaire, if it is shown for your app.",
            "App Store Connect: regulated medical device declaration if the category is Health & Fitness or Medical.",
            "App Store screenshots: iPhone set (6.9-inch, or 6.5-inch) and 13-inch iPad set if it runs on iPad; "
            "1 to 10 per size; PNG or JPEG without transparency.",
            "App Store metadata: name up to 30 characters, no prices, other apps or other platforms' names.",
        ]
        if any(f.rule == "IOS-IAP-RESTORE" for f in findings) or any(
                dep_named(app, "ios", PURCHASE_DEPS) for app in audit.apps):
            items.append("In-app purchases submitted with this version, and Restore Purchases tested.")
    if "android" in platforms:
        items += [
            "Upload an Android App Bundle (.aab) signed with your upload key, with Play App Signing on.",
            "targetSdk %s or later (%s for Wear OS and Android Automotive, %s for TV)." % (
                LIMITS["play_target_sdk"], LIMITS["play_target_sdk_wear"], LIMITS["play_target_sdk_tv"]),
            "Play Console > App content: privacy policy, ads, app access, content rating, target audience, "
            "data safety (needed even when nothing is collected), and any permission declarations.",
            "Play store listing: title up to 30, short description up to 80, full description up to 4,000 "
            "characters; 512 x 512 icon; 1024 x 500 feature graphic; 2 to 8 phone screenshots.",
            "Personal developer account created after 13 November 2023: a closed test with %s testers for %s days "
            "before production." % (LIMITS["play_closed_test_testers"], LIMITS["play_closed_test_days"]),
            "Developer verification and app registration done in Play Console.",
            "Native code supports 16 KB pages (Play blocks updates that don't from 1 February 2027).",
        ]
        if audit.facts["accounts"] == {True}:
            items.append("Account deletion web link entered in the Data safety form.")
    upcoming = [
        ("android", "27 January 2027: apps targeting API 37 need a declaration for precise location and contacts "
                    "access, and the phone-number verification use of READ_CALL_LOG ends."),
        ("android", "15 February 2027: Play's DEX optimisation and memory thresholds take effect."),
        ("ios", "April 2027: uploads need Xcode 27 with the iOS 27 SDK and a minimum of iOS 15; scene life cycle "
                "required to launch."),
    ]
    out = ["# Pre-submit checklist", "", "Rules as checked on %s." % REFERENCE_DATE, ""]
    out += ["- [ ] %s" % i for i in items]
    coming = [text for p, text in upcoming if p in platforms]
    if coming:
        out += ["", "Coming up:", ""] + ["- %s" % t for t in coming]
    if audit.links:
        out += ["", "Links to open:", ""] + ["- [ ] %s" % u for u in sorted(audit.links)[:40]]
    out.append("")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="clinic.py",
        description="Read an iOS or Android app repository and report likely App Store and Google Play rejections. "
                    "Rules as checked on %s." % REFERENCE_DATE)
    sub = parser.add_subparsers(dest="command")
    for name, help_text in (("audit", "list likely rejection reasons (reads only)"),
                            ("fix", "show safe fixes as a diff; --write applies the ones named with --only"),
                            ("drafts", "write review notes, declarations and Data safety drafts (reads only)"),
                            ("checklist", "print a pre-submit checklist (reads only)")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("path", nargs="?", default=".")
        p.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
        p.add_argument("--platform", choices=("ios", "android"))
        p.add_argument("--target", help="only this Xcode app target")
        p.add_argument("--configuration", help="Xcode build configuration to read (default: Release)")
        p.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="skip matching paths")
        if name == "audit":
            p.add_argument("--fail-on", choices=("high", "medium", "low", "none"), default="high",
                           help="exit with 1 when a finding at this risk or above is found in the code (default high)")
        if name == "fix":
            p.add_argument("--only", action="append", metavar="ID", help="finding id to fix (repeat for several)")
            p.add_argument("--write", action="store_true", help="write the changes; needs --only")
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        sys.stderr.write("No such folder: %s\n" % args.path)
        return 2
    if args.command == "fix" and args.write and not args.only:
        sys.stderr.write("Name each fix to apply with --only <id>; run without --write first to see them.\n")
        return 2
    audit = run_audit(root, args.platform, args.target, args.configuration, args.exclude)
    if not audit.apps:
        sys.stderr.write("No iOS or Android app found in %s. Looked for Xcode projects, Android application "
                         "modules, Flutter apps and React Native or Expo apps.\n" % args.path)
        return 2
    if args.command == "audit":
        print(render_json(audit) if args.json else render_markdown(audit))
        threshold = {"high": 1, "medium": 2, "low": 3, "none": 0}[args.fail_on]
        failing = [f for f in audit.findings if f.certainty == "found" and RISKS.index(f.risk) < threshold]
        return 1 if failing else 0
    if args.command == "fix":
        print(run_fix(audit, args.only, args.write, args.json))
        return 0
    if args.command == "drafts":
        text = build_drafts(audit)
        print(json.dumps({"reference_date": REFERENCE_DATE, "markdown": text}, indent=2) if args.json else text)
        return 0
    text = build_checklist(audit)
    print(json.dumps({"reference_date": REFERENCE_DATE, "markdown": text}, indent=2) if args.json else text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
