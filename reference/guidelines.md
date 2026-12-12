# Store review reference

Reference date: 2026-12-12

Every rule below was read on the official page linked next to it on the reference date, unless the
"Verified" column says no. The script (`scripts/clinic.py`) carries its own copy of the rule ids, the
limits table and the date, because it has to run on its own. `tests/test_reference.py` fails when the two
disagree, so change both together.

## Limits

| Key | Value | Meaning | Source |
|---|---|---|---|
| `ios_min_deployment_target` | 13.0 | Lowest minimum iOS version App Store Connect accepts (since 9 September 2026) | [Upcoming requirements](https://developer.apple.com/support/upcoming-requirements/) |
| `ios_next_deployment_target` | 15.0 | Lowest minimum iOS version from April 2027 | [Submitting](https://developer.apple.com/app-store/submitting/) |
| `ios_min_xcode` | 26 | Oldest Xcode for uploads (since 28 April 2026, iOS 26 SDK) | [Upcoming requirements](https://developer.apple.com/support/upcoming-requirements/) |
| `ios_next_xcode` | 27 | Oldest Xcode for uploads from April 2027 (iOS 27 SDK) | [Submitting](https://developer.apple.com/app-store/submitting/) |
| `ios_next_requirements_from` | 2027-04 | When the two "next" values above take effect | [Submitting](https://developer.apple.com/app-store/submitting/) |
| `play_target_sdk` | 36 | Target API level for new apps and updates (phones, tablets) since 31 August 2026 | [Target API level](https://support.google.com/googleplay/android-developer/answer/11926878) |
| `play_target_sdk_wear` | 35 | Same, Wear OS | same |
| `play_target_sdk_automotive` | 35 | Same, Android Automotive OS | same |
| `play_target_sdk_tv` | 34 | Same, Android TV | same |
| `play_target_sdk_xr` | 34 | Same, Android XR | same |
| `play_existing_app_target_sdk` | 35 | Existing apps below this stop being offered to new users | same |
| `play_min_billing_library` | 8 | Oldest Play Billing Library major version for new apps and updates (the 1 November 2026 extension has ended) | [Billing Library deprecation](https://developer.android.com/google/play/billing/deprecation-faq) |
| `play_16kb_updates_from` | 2027-02-01 | From this day Play doesn't release updates that lack 16 KB page support | [16 KB page sizes](https://developer.android.com/guide/practices/page-sizes) |
| `play_contacts_location_from` | 2027-01-27 | Location button and contacts declarations for apps targeting API 37 | [Permissions policy](https://support.google.com/googleplay/android-developer/answer/16558241) |
| `play_dex_optimization_from` | 2027-02-15 | DEX optimisation and memory thresholds | [Program deadlines](https://support.google.com/googleplay/android-developer/table/12921780) |
| `play_16kb_min_agp` | 8.5.1 | Android Gradle Plugin version that aligns native libraries to 16 KB by default | [16 KB page sizes](https://developer.android.com/guide/practices/page-sizes) |
| `app_store_name_chars` | 30 | App name length | [Platform version information](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information) |
| `app_store_subtitle_chars` | 30 | Subtitle length | same |
| `app_store_keywords_bytes` | 100 | Keywords, in bytes | same |
| `app_store_promotional_chars` | 170 | Promotional text | same |
| `app_store_description_chars` | 4000 | Description | same |
| `play_title_chars` | 30 | Play app name | [Store listing](https://support.google.com/googleplay/android-developer/answer/9859152) |
| `play_short_description_chars` | 80 | Play short description | same |
| `play_full_description_chars` | 4000 | Play full description | same |
| `play_closed_test_testers` | 12 | Testers needed in a closed test for personal accounts created after 13 November 2023 | [Testing requirements](https://support.google.com/googleplay/android-developer/answer/14151465) |
| `play_closed_test_days` | 14 | Days those testers must stay opted in | same |

## Rules

Risk is the script's ranking: **High** means a likely rejection or a crash that the code shows directly.
A finding the code can't settle is always a question ("check this yourself") and never High. Rules marked
"no" under Verified rest on widely reported behaviour that no official page confirmed on the reference
date; the script never ranks them High.

| Id | What the script looks for | Policy | Source | Verified |
|---|---|---|---|---|
| `IOS-USAGE-MISSING` | An API or package that needs a purpose string, with no matching Info.plist key | App Review 5.1.1(ii), Protected resources | [Protected resources](https://developer.apple.com/documentation/bundleresources/protected-resources) | yes |
| `IOS-USAGE-VAGUE` | Purpose strings that are empty, draft text, or only restate the resource ("To use location.") | App Review 5.1.1(ii) | [Purpose strings](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings) | yes |
| `IOS-USAGE-LOCALIZED` | A localized app with no InfoPlist.strings or .xcstrings | App Review 5.1.1(ii) | [Purpose strings](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings) | yes |
| `IOS-ATT` | Ad or attribution SDKs and no App Tracking Transparency request | App Review 5.1.2(i) | [User privacy and data use](https://developer.apple.com/support/user-privacy-and-data-use/) | yes |
| `IOS-PRIVACY-MANIFEST` | Required-reason APIs in the app's own code with no PrivacyInfo.xcprivacy in the target | Required reason API | [Required reason API](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api) | yes |
| `IOS-PRIVACY-REASONS` | Manifest keys, categories or reason codes Apple doesn't define; categories used but not declared | Required reason API | [NSPrivacyAccessedAPIType](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitype) | yes |
| `IOS-SDK-MANIFEST` | Listed SDKs at a version released before the SDK shipped a manifest | Third-party SDK requirements | [Third-party SDK requirements](https://developer.apple.com/support/third-party-SDK-requirements/) | yes |
| `IOS-LOGIN-SERVICE` | Google, Facebook and similar sign-in with no Sign in with Apple | App Review 4.8 | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |
| `IOS-ACCOUNT-DELETION` | Account creation and no account deletion | App Review 5.1.1(v) | [Account deletion](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-account-deletion) | yes |
| `IOS-IAP-RESTORE` | In-app purchases and no restore call | App Review 3.1.1 | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |
| `IOS-EXTERNAL-PAYMENT` | Payment SDKs or checkout links | App Review 3.1.1, 3.1.1(a), 3.1.3 | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |
| `IOS-DEPLOYMENT-TARGET` | IPHONEOS_DEPLOYMENT_TARGET below the limits above | Upcoming requirements | [Upcoming requirements](https://developer.apple.com/support/upcoming-requirements/) | yes |
| `IOS-XCODE-VERSION` | CI pinned to an Xcode older than 26 | Upcoming requirements | [Upcoming requirements](https://developer.apple.com/support/upcoming-requirements/) | yes |
| `IOS-SCENE-LIFECYCLE` | No UIApplicationSceneManifest, scene delegate or SwiftUI App | App Review 2.1(a), TN3187 | [TN3187](https://developer.apple.com/documentation/technotes/tn3187-migrating-to-the-uikit-scene-based-life-cycle) | yes |
| `IOS-UIWEBVIEW` | UIWebView in the app's code | App Review 2.5.1 | [Replacing UIWebView](https://developer.apple.com/documentation/webkit/replacing-uiwebview-in-your-app) | no |
| `IOS-ICON` | No app icon, no 1024 x 1024 image, or the wrong size | App icon configuration | [Configuring your app icon](https://developer.apple.com/documentation/xcode/configuring-your-app-icon) | yes |
| `IOS-LAUNCH-SCREEN` | No UILaunchScreen or launch storyboard, or a storyboard that isn't there | Launch screen requirement | [Launch screen](https://developer.apple.com/documentation/xcode/specifying-your-apps-launch-screen) | yes |
| `IOS-LAUNCH-CRASH` | Google Mobile Ads without GADApplicationIdentifier; a main storyboard that isn't there | App Review 2.1(a) | [Guideline 2.1](https://developer.apple.com/app-store/review/guidelines/), [Mobile Ads quick start](https://developers.google.com/admob/ios/quick-start) | yes |
| `IOS-ENCRYPTION` | ITSAppUsesNonExemptEncryption missing, or YES without a compliance code | Export compliance | [Export regulations](https://developer.apple.com/documentation/security/complying-with-encryption-export-regulations) | yes |
| `IOS-ATS` | NSAllowsArbitraryLoads on without the keys that override it | App Transport Security | [NSAllowsArbitraryLoads](https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsallowsarbitraryloads) | yes |
| `IOS-BACKGROUND-MODES` | Background modes with no matching code (native apps only) | App Review 2.5.4 | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |
| `IOS-BUNDLE-ID` | com.example, org.reactjs.native.example and other template bundle IDs | App Review 2.1(a) | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | no |
| `AND-TARGET-SDK` | targetSdk below the limits above, resolved through catalogs, ext, gradle.properties, convention plugins, Flutter and Expo defaults | Target API level | [Target API level](https://support.google.com/googleplay/android-developer/answer/11926878) | yes |
| `AND-PERM-SMS-CALLLOG` | SMS and Call Log permissions | SMS and Call Log policy | [SMS and Call Log](https://support.google.com/googleplay/android-developer/answer/10208820) | yes |
| `AND-PERM-BACKGROUND-LOCATION` | ACCESS_BACKGROUND_LOCATION | Location permissions | [Background location](https://support.google.com/googleplay/android-developer/answer/9799150) | yes |
| `AND-PERM-ALL-FILES` | MANAGE_EXTERNAL_STORAGE | All files access | [All files access](https://support.google.com/googleplay/android-developer/answer/10467955) | yes |
| `AND-PERM-PHOTO-VIDEO` | READ_MEDIA_IMAGES, READ_MEDIA_VIDEO | Photo and video permissions | [Photo and video](https://support.google.com/googleplay/android-developer/answer/16935362) | yes |
| `AND-PERM-EXACT-ALARM` | USE_EXACT_ALARM; SCHEDULE_EXACT_ALARM used without canScheduleExactAlarms() | Exact alarm permission | [Permissions policy](https://support.google.com/googleplay/android-developer/answer/16558241) | yes |
| `AND-PERM-FULL-SCREEN` | USE_FULL_SCREEN_INTENT | Full-screen intent permission | [Foreground service and full-screen intent](https://support.google.com/googleplay/android-developer/answer/13392821) | yes |
| `AND-PERM-PACKAGES` | QUERY_ALL_PACKAGES | Package visibility | [QUERY_ALL_PACKAGES](https://support.google.com/googleplay/android-developer/answer/10158779) | yes |
| `AND-PERM-INSTALL` | REQUEST_INSTALL_PACKAGES | Request install packages | [Permissions policy](https://support.google.com/googleplay/android-developer/answer/16558241) | yes |
| `AND-PERM-ACCESSIBILITY` | An accessibility service | AccessibilityService API | [Accessibility](https://support.google.com/googleplay/android-developer/answer/10964491) | yes |
| `AND-PERM-SPECIAL` | Body sensors, Health Connect and VPN permissions | Permissions policy | [Permissions policy](https://support.google.com/googleplay/android-developer/answer/16558241) | yes |
| `AND-FGS-TYPE` | Foreground services without their type or its FOREGROUND_SERVICE_* permission | Foreground service types | [Types required](https://developer.android.com/about/versions/14/changes/fgs-types-required) | yes |
| `AND-FGS-DECLARATION` | Each foreground service type Play asks you to declare | Foreground services | [Foreground service and full-screen intent](https://support.google.com/googleplay/android-developer/answer/13392821) | yes |
| `AND-EXPORTED` | Components with intent filters and no android:exported | Android 12 behaviour changes | [Behaviour changes](https://developer.android.com/about/versions/12/behavior-changes-12#exported) | yes |
| `AND-LAUNCH-CRASH` | Google Mobile Ads without its APPLICATION_ID meta-data | Broken functionality | [Mobile Ads quick start](https://developers.google.com/admob/android/quick-start) | yes |
| `AND-DEBUGGABLE` | debuggable release builds | Release preparation | [android:debuggable](https://developer.android.com/privacy-and-security/risks/android-debuggable) | no |
| `AND-SIGNING` | Release build type signed with the debug key | App signing | [App signing](https://developer.android.com/studio/publish/app-signing) | yes |
| `AND-64BIT` | 32-bit ABIs without their 64-bit pair, in abiFilters or jniLibs | 64-bit requirement | [64-bit](https://developer.android.com/google/play/requirements/64-bit) | yes |
| `AND-16KB` | Prebuilt arm64 and x86_64 libraries with LOAD segments aligned below 16 KB | 16 KB page sizes | [Page sizes](https://developer.android.com/guide/practices/page-sizes) | yes |
| `AND-BILLING-LIBRARY` | Play Billing Library below version 8 | Billing Library deprecation | [Deprecation FAQ](https://developer.android.com/google/play/billing/deprecation-faq) | yes |
| `AND-EXTERNAL-PAYMENT` | Payment SDKs or checkout links in the Android app | Payments policy | [Payments](https://support.google.com/googleplay/android-developer/answer/9858738) | yes |
| `AND-ACCOUNT-DELETION` | Account creation and no account deletion | Account deletion | [Account deletion](https://support.google.com/googleplay/android-developer/answer/13327111) | yes |
| `AND-FAMILIES` | Ads configured for children | Families policy | [Families](https://support.google.com/googleplay/android-developer/answer/9893335) | yes |
| `AND-APPLICATION-ID` | com.example application IDs | Application ID | [Configure the app module](https://developer.android.com/build/configure-app-module) | no |
| `AND-CLEARTEXT` | usesCleartextTraffic="true" | Data safety, encryption in transit | [Data safety](https://support.google.com/googleplay/android-developer/answer/10787469) | yes |
| `AND-DEX` | Release builds without R8 (not Flutter, which shrinks by default) | Play developer program deadlines | [Deadlines](https://support.google.com/googleplay/android-developer/table/12921780) | yes |
| `COM-PRIVACY-POLICY` | No privacy policy link anywhere in the app | App Review 5.1.1(i), Play User Data policy | [Privacy policy](https://support.google.com/googleplay/android-developer/answer/10144311) | yes |
| `COM-LINK` | Malformed, placeholder, plain HTTP, or PDF privacy policy links | App Review 2.1(a) and 1.5, Play User Data policy | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |
| `COM-LOCAL-URL` | localhost and private network addresses outside debug-only code | App Review 2.1(a) | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |
| `COM-PLACEHOLDER` | Lorem ipsum; Google's sample AdMob IDs in shipped code | App Review 2.1(a) | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |
| `COM-METADATA` | fastlane metadata over the length limits, other platforms in App Store text, promotional Play titles | App Review 2.3, Play Metadata policy | [Metadata policy](https://support.google.com/googleplay/android-developer/answer/9898842) | yes |
| `COM-SCREENSHOT` | fastlane screenshots at sizes the stores don't take, or with transparency | App Store screenshot specifications, Play preview assets | [Screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/) | yes |
| `COM-REVIEW-ACCESS` | Sign-in: reviewers need a demo account | App Review 2.1(a), Play sign-in details | [Complete review information](https://developer.apple.com/help/app-review/before-submitting-for-review/complete-review) | yes |
| `COM-DATA-DISCLOSURE` | SDKs whose data must be declared | App privacy details, Play Data safety | [Data safety](https://support.google.com/googleplay/android-developer/answer/10787469) | yes |
| `COM-AI-SHARING` | Calls to third-party AI services | App Review 5.1.2(i), Play AI-Generated Content | [Guidelines](https://developer.apple.com/app-store/review/guidelines/) | yes |

## Apple: what the rules say

**Purpose strings (5.1.1(ii)).** Every protected resource needs its key, or the system stops the app when
it asks. Apple's purpose-string page gives "To use location." and "Your data will be used to provide a
better experience." as insufficient, and asks for the feature and a concrete example in one sentence.
Strings must be localized when the app is. A key requested by an SDK is still the app's responsibility.
The photo picker (PHPicker, PhotosPicker), contact picker and event edit controller need no key.

**Privacy manifest.** App Store Connect has refused apps that use required-reason APIs without a declared
reason since 1 May 2024, and refuses manifests with unexpected keys or values since 12 February 2025. The
manifest goes at the root of the app bundle. Categories and valid reasons on the reference date:

| Category | APIs | Reasons |
|---|---|---|
| FileTimestamp | creationDate, modificationDate, fileModificationDate, contentModificationDateKey, creationDateKey, getattrlist, getattrlistbulk, fgetattrlist, stat, fstat, fstatat, lstat, getattrlistat | DDA9.1, C617.1, 3B52.1, 0A2A.1 (SDKs only) |
| SystemBootTime | systemUptime, mach_absolute_time | 35F9.1, 8FFB.1, 3D61.1 |
| DiskSpace | volumeAvailableCapacity keys, volumeTotalCapacityKey, systemFreeSize, systemSize, statfs, statvfs, fstatfs, fstatvfs, getattrlist, fgetattrlist, getattrlistat | 85F4.1, E174.1, 7D9E.1, B728.1 |
| ActiveKeyboards | activeInputModes | 3EC4.1, 54BD.1 |
| UserDefaults | UserDefaults | CA92.1, 1C8F.1, C56D.1 (SDKs only), AC6B.1 |

**Third-party SDKs.** Apps that are new, or updates that add one of Apple's listed SDKs, must ship the SDK
with its own manifest and signature. The script knows the first release with a manifest for these, taken
from each project's git tags on the reference date: Alamofire 5.9.0; AppAuth 1.7.0; Charts 5.1.0;
DKImagePickerController 4.3.6; Facebook SDK 17.0.0; Firebase 10.22.0; FMDB 2.7.8; GoogleDataTransport
9.4.0; GoogleSignIn 7.1.0; GoogleUtilities 7.13.0; GTMAppAuth 4.1.0; GTMSessionFetcher 3.3.0;
IQKeyboardManager 6.5.13; Kingfisher 7.9.0; Lottie 4.4.0; MBProgressHUD 1.2.1; nanopb 2.30910.0;
OneSignal 3.12.8 and 5.0.5; Promises 2.4.0; Reachability 5.2.0; Realm 10.46.0; RxSwift 6.8.0;
SDWebImage 5.18.1; SnapKit 5.7.0; Starscream 4.0.7; SVProgressHUD 2.3.0; SwiftProtobuf 1.26.0;
SwiftyGif 5.4.5; SwiftyJSON 5.0.2; Toast-Swift 5.1.0. No AFNetworking release has one. Flutter plugins,
React Native pods and the remaining listed SDKs aren't in the table.

**Sign-in (4.8).** The guideline doesn't require Sign in with Apple as such. An app that uses a
third-party or social login must also offer an equivalent login that limits data to name and email, lets
people keep their email private, and doesn't collect interactions for advertising without consent. Sign in
with Apple is one way to meet it. Apps that only use the company's own accounts, marketplace apps,
education and enterprise apps with existing accounts, government or eID apps, and clients for a specific
third-party service are exempt.

**Account deletion (5.1.1(v)).** Apps that support account creation must let people start deletion in the
app. Deactivating isn't enough. The app may send people to a web page to finish, and must revoke Sign in
with Apple tokens.

**Payments (3.1).** Digital content and features use in-app purchase, with a restore mechanism for
restorable purchases (3.1.1). Physical goods and services must not (3.1.3(e)). Links to other ways of
paying are allowed on the United States storefront without an entitlement (3.1.1(a)), and elsewhere only
with Apple's entitlements: the StoreKit External Purchase Link entitlement in the listed regions, the EU
payment options (terms in effect since 1 October 2026), Japan (iOS 26.2 and later) and Netherlands dating
apps.

**Builds.** Xcode 26 and the iOS 26 SDK since 28 April 2026; minimum iOS 13 since 9 September 2026. From
April 2027 Xcode 27, the iOS 27 SDK and minimum iOS 15. TN3187: apps built with an SDK after iOS 26 don't
launch without the UIKit scene life cycle. Every app needs a launch screen and a 1024 x 1024 icon.

**Export compliance.** Without ITSAppUsesNonExemptEncryption App Store Connect asks for every build. The
encryption built into the OS (HTTPS, Keychain) is typically exempt. YES usually needs
ITSEncryptionExportComplianceCode. Distribution in France has its own rules.

**Other App Store Connect items.** Age rating questions changed (ratings 4+, 9+, 13+, 16+, 18+; answers due
since 31 January 2026). Trader status for the EU. The Digital Goods and Services questionnaire when shown.
A regulated medical device declaration for Health & Fitness or Medical apps in the EU/EEA, UK and US.
Screenshots: 1 to 10 per size, PNG or JPEG without alpha; the specification page lists one set for iPhone
and one for 13-inch iPad when the app runs on iPad (the page's list and table disagree on which iPhone size
is required, so the checklist names both). Screenshots must show the app in use (2.3.3), and metadata may
not name other mobile platforms (2.3.10).

## Google Play: what the rules say

**Target API.** Since 31 August 2026 new apps and updates target 36 (Wear OS and Automotive 35, TV and XR
34); the extension to 1 November 2026 has passed. Flutter's `flutter.targetSdkVersion` is 34 on Flutter
3.22 to 3.24, 35 on 3.27 to 3.32 and 36 on 3.35 to 3.50. Expo SDK 53 targets 35, SDK 54 to 58 target 36.

**Sensitive permissions.** Each needs a Play Console declaration and is allowed only for the uses Play
lists: SMS and Call Log (default handlers and listed exceptions), background location (declaration,
video, prominent disclosure), all files access, QUERY_ALL_PACKAGES, REQUEST_INSTALL_PACKAGES,
READ_MEDIA_IMAGES and READ_MEDIA_VIDEO (only when the photo picker can't work; enforced since 28 May 2025),
USE_EXACT_ALARM (alarm, timer, calendar apps), USE_FULL_SCREEN_INTENT, accessibility services. From 27
January 2027 apps targeting API 37 need declarations for precise location and contacts; the phone-number
verification use of READ_CALL_LOG ends that day.

**Foreground services.** Apps targeting API 34 must give each foreground service a type and hold its
FOREGROUND_SERVICE_* permission, or starting it throws. Play asks for a declaration of each type with a
description, the impact of deferring it, and a video.

**Payments.** Play Billing for digital goods, subscriptions and app features; never for physical goods.
Other billing or links only inside Play's programs (EEA, India, South Korea, United States, with
enrolment). Billing Library 8 or later is required for new apps and updates.

**Account deletion.** An in-app path (it may open a web page) and a web link entered in the Data safety
form. Freezing an account isn't deletion.

**Data safety and privacy policy.** The form is required even when nothing is collected. The privacy
policy must be an active, public web page (not a PDF), linked in Play Console and inside the app; it also
covers third-party AI services.

**Builds.** Android App Bundles for new apps; apps signed with a debug certificate aren't accepted; 64-bit
libraries for every 32-bit ABI; 16 KB page support for apps targeting 35 and later, and from 1 February
2027 updates without it aren't released. From 15 February 2027 apps with more than 10 MB of DEX code need
at least 25% optimisation coverage (R8).

**Accounts and testing.** Personal developer accounts created after 13 November 2023 need a closed test
with 12 testers opted in for 14 days. Developer verification and app registration happen in Play Console.

## SDK data for the drafts

`drafts` lists the data each SDK collects by default, from these vendor pages (read on the reference
date): Firebase ([Play disclosure](https://firebase.google.com/docs/android/play-data-disclosure)),
Google Analytics ([help](https://support.google.com/analytics/answer/11582702)), AdMob
([disclosure](https://developers.google.com/admob/android/privacy/play-data-disclosure)), Google Maps
([disclosure](https://developers.google.com/maps/documentation/android-sdk/play-data-disclosure)),
Sentry ([mobile privacy](https://docs.sentry.io/security-legal-pii/security/mobile-privacy/)),
RevenueCat, OneSignal and Adjust. The AppsFlyer, Branch, Mixpanel, Stripe, Facebook and Amplitude pages
couldn't be read on the reference date; for those the drafts point at the vendor instead of guessing.

## Not confirmed on an official page

- App Store Connect refusing uploads that contain UIWebView: Apple's old announcement no longer loads;
  only the migration article does (`IOS-UIWEBVIEW`).
- Play Console refusing `com.example` package names (`AND-APPLICATION-ID`) and debuggable release builds
  (`AND-DEBUGGABLE`): widely reported, not stated on the pages read.
- App Store Connect refusing icons with an alpha channel: not checked by the script for that reason.

## Updating this file

1. Re-read each source above and note what changed.
2. Change the rule text here, the `LIMITS`, `RULES` and data tables in `scripts/clinic.py`, and
   `REFERENCE_DATE` in both places.
3. Run `python3 -m unittest discover -s tests` from the skill folder. The reference test compares ids,
   limits and the date between the two files.
4. Run `audit` on the samples in `examples/` and update the expected findings in the tests if a rule
   changed on purpose.
