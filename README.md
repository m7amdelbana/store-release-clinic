# Store release clinic

Find the App Store and Google Play rejections in your repository before a reviewer does.

Store release clinic is an agent skill for Claude Code, Cursor and GitHub Copilot. Run it in an iOS or
Android app's repository before you submit. It lists what App Review or Google Play review is likely
to reject, ranked by risk, with the rule behind each item, the file and line, and the fix. Then it
drafts what you have to type into App Store Connect and Play Console yourself, and gives you a
pre-submit checklist.

**iOS · Android · Flutter · React Native · Expo** · Python 3.9+, standard library only · no network,
nothing uploaded · rules checked on **12 December 2026**

[Quick start](#quick-start) · [What it checks](#what-it-checks) · [Reading the report](#reading-the-report) ·
[Install](#install) · [Usage](#usage) · [Example report](#example-report) · [FAQ](#faq) ·
[Updating the rules](#updating-the-rules)

## Why

A rejection costs days: you fix it, upload a new build and wait for review again. Many rejections
can be seen in the repository long before that: a permission with no explanation, a missing privacy
manifest, a target API level Play no longer accepts, a release build signed with the debug key, a
sign-in screen with no demo account for the reviewer. This skill looks for those in one pass, and it
tells you where each rule comes from so you can judge it yourself.

## Quick start

1. Copy this folder to `~/.claude/skills/store-release-clinic/` (other agents: see [Install](#install)).
2. Open your app's repository and ask: *"Check this app before I submit it to the App Store and Google Play."*
3. Go through the findings with the agent. It asks before changing anything, then writes the drafts
   and the checklist.

No agent? Run the script directly:

```
python3 scripts/clinic.py audit /path/to/app
```

## What it checks

57 rules. Each one links to the Apple or Google page it comes from, listed in
`reference/guidelines.md` with the date it was checked.

### iOS

| Area | What it looks for |
|---|---|
| Permissions | Purpose strings missing for an API the code uses, wording that doesn't say why, and strings not translated into the app's languages |
| Tracking | App Tracking Transparency when ad or attribution SDKs are present |
| Privacy manifest | `PrivacyInfo.xcprivacy` missing or incomplete for required-reason APIs; SDK versions that ship without one (CocoaPods, Swift Package Manager, Carthage) |
| Sign-in | Social login without a privacy-preserving alternative (guideline 4.8); account creation without in-app account deletion (5.1.1(v)) |
| Purchases | No Restore Purchases; payment links or SDKs outside in-app purchase (3.1.1) |
| Build | Minimum iOS version and pinned Xcode below Apple's requirement, no scene life cycle, UIWebView, export compliance flag |
| App shell | App icon size and format, launch screen, likely crashes on launch, App Transport Security turned off, background modes with no matching feature, template bundle IDs |

### Android

| Area | What it looks for |
|---|---|
| Target API | `targetSdkVersion` below Play's current requirement, read through Groovy, Kotlin DSL, version catalogs and Flutter settings |
| Sensitive permissions | SMS and call log, background location, all-files access, broad photo and video access, exact alarms, full-screen intents, package visibility, installing other apps, accessibility services, VPN and health, each with the declaration Play will ask for |
| Foreground services | Missing service types (a crash on Android 14) and the Play declaration |
| Release build | Debug signing, debuggable builds, missing 64-bit libraries, native libraries not aligned for 16 KB pages, code shrinking off, cleartext traffic, `android:exported` not set, template application IDs |
| Billing | Play Billing Library too old; payment outside Google Play Billing |
| Policy | Account deletion in the app and on the web; signs of an app for children (Families policy) |

### Both stores

| Area | What it looks for |
|---|---|
| Privacy | No privacy policy link in the app; data collected by SDKs that has to be declared; personal data sent to third-party AI services |
| Links and content | Placeholder or malformed links, development server addresses, lorem ipsum and test content |
| Store listing | Metadata length and wording, other platform names (Apple), screenshot sizes, when they're kept in fastlane folders |
| Review access | Sign-in that needs a demo account for the reviewer |

## Reading the report

Every finding has one of three risk levels:

- **High**: likely to be rejected, or to crash, as the code stands. Fix it before you submit.
- **Medium**: often rejected, or rejected depending on details the code can't show.
- **Low**: worth fixing, unlikely to stop a release on its own.

Findings are split in two. **Found in your code** is what the script can show from the files.
**Check these yourself** is what static reading can't settle: whether a product counts as digital
goods, whether a screen can be reached, whether a storefront exception applies to you. Those are
questions for you, never High. A rule that couldn't be confirmed on an official page is never High
either.

Every report starts with the date the rules were checked, and ends with the links to open by hand and
what wasn't checked.

## Your code stays on your machine

`clinic.py` reads only the repository you point it at. It opens no network connection, calls no
App Store Connect or Play Console API, and uploads nothing. `audit`, `drafts` and `checklist` never
write to your project, and `fix` writes only when you name the fixes to apply. The tests check all of
this.

## Install

The skill is the whole folder. Keep the folder name `store-release-clinic`.

### Claude Code

Copy the folder to `~/.claude/skills/store-release-clinic/` to use it in every project, or to
`.claude/skills/store-release-clinic/` inside one repository to share it with that project's
contributors. Claude Code picks it up when a request matches the description; you can also start it
with `/store-release-clinic`.

### Cursor

Copy the folder to `.cursor/skills/store-release-clinic/` (or `.agents/skills/`) in the project, or
to `~/.cursor/skills/store-release-clinic/` for all projects. Cursor also loads skills from
`.claude/skills/`, so a copy installed for Claude Code in the project works in Cursor too. Ask the
agent to check the app before release.

### GitHub Copilot

Copilot (the coding agent, Copilot CLI and agent mode in VS Code) reads project skills from
`.github/skills/`, `.claude/skills/` or `.agents/skills/`, and personal skills from
`~/.copilot/skills/` or `~/.agents/skills/`. Copy the folder into one of them.

## Usage

With an agent, ask something like *"check this app before I submit it to the App Store"*. It runs the
audit, reads the code behind each finding before showing it to you, adds what only judgment can catch,
asks before changing anything, and then writes the drafts and the checklist. It never submits
anything.

The script on its own:

```
python3 scripts/clinic.py audit [path]        # findings; exit code 1 if a High finding is in the code
python3 scripts/clinic.py fix [path]          # show the safe fixes as a diff; writes nothing
python3 scripts/clinic.py fix [path] --write --only '<id>'   # apply the fixes you name
python3 scripts/clinic.py drafts [path]       # review notes, declarations, Data safety, export compliance
python3 scripts/clinic.py checklist [path]    # pre-submit checklist
```

Options: `--json` for machine-readable output, `--platform ios|android`, `--target <Xcode target>`,
`--configuration <name>` (default Release), `--exclude <glob>`, and for `audit`,
`--fail-on high|medium|low|none`.

Exit codes: `0` nothing at the `--fail-on` level, `1` a finding at that level, `2` no app found or
`--write` without `--only`.

### In CI

Stop a release branch when a High finding appears:

```yaml
- name: Store release check
  run: python3 store-release-clinic/scripts/clinic.py audit . --fail-on high
```

### Safe fixes

`fix` only touches what it can change safely:

- missing purpose strings, added as DRAFT text that the audit keeps flagging until you rewrite it
- a missing privacy manifest
- `android:exported` on activities that need it
- missing foreground service permissions

It shows a diff first and writes nothing until you name the fixes. It never changes signing, bundle
or application IDs, versions or billing code. For example, on `examples/android-problems`:

```diff
--- a/app/src/main/AndroidManifest.xml
+++ b/app/src/main/AndroidManifest.xml
@@ -6,13 +6,14 @@
     <uses-permission android:name="android.permission.ACCESS_BACKGROUND_LOCATION" />
     <uses-permission android:name="android.permission.READ_SMS" />
     <uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
+    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_LOCATION" />
 
     <application
         android:icon="@mipmap/ic_launcher"
         android:label="@string/app_name"
         android:usesCleartextTraffic="true">
 
-        <activity android:name=".MainActivity">
+        <activity android:exported="true" android:name=".MainActivity">
```

### Drafts

`drafts` writes what you paste into the consoles: App Review notes with a demo-account placeholder,
the permission declarations Play asks for, Data safety and App Privacy answers built from the SDKs it
found, and the export compliance answer. Every part you need to fill in is in `[brackets]`. Part of the
Data safety table for `examples/ios-problems`:

| Data type (Play) | App Store equivalent | Collected by and why |
|---|---|---|
| Approximate location | Location > Coarse Location | Google Mobile Ads (AdMob): Advertising, Analytics, Fraud prevention (shared) |
| Crash logs | Diagnostics > Crash Data | Google Mobile Ads (AdMob): Analytics (shared) |
| Precise location | Location > Precise Location | your app (NSLocationWhenInUseUsageDescription), only if the data leaves the device |

## Example report

This is the start of the real output for `examples/android-problems`
(`python3 scripts/clinic.py audit examples/android-problems`), cut after the second finding:

```
# Store release clinic report

Rules as checked on 2026-12-12. App Store and Google Play rules change often; dates in this report are from that day.

## What was read

- **android-problems** (native)
  - Android app module app (targetSdk 34, gradle/libs.versions.toml:5)

## Summary

Found in your code: 8 high, 6 medium, 4 low. To check yourself: 3.

## Found in your code

### High

1. **16 KB page size support** `AND-16KB` · Android · app
   `app/src/main/jniLibs/arm64-v8a/libtrailmath.so`
   app/src/main/jniLibs/arm64-v8a/libtrailmath.so is aligned to 4096 bytes, not 16 KB. Apps targeting Android 15 or later must support 16 KB pages, and from 1 February 2027 Play blocks updates that don't.
   Fix: Rebuild the library with NDK r28 or later (or -Wl,-z,max-page-size=16384), or update the dependency that ships it.
   Rule: 16 KB page sizes (https://developer.android.com/guide/practices/page-sizes)
   Id: `AND-16KB:libtrailmath.so@app`

2. **64-bit libraries missing** `AND-64BIT` · Android · app
   `app/build.gradle.kts:18`
   abiFilters includes armeabi-v7a without its 64-bit version. Play requires 64-bit code for every 32-bit ABI you ship.
   Fix: Add arm64-v8a (and x86_64 if you ship x86).
   Rule: 64-bit requirement (https://developer.android.com/google/play/requirements/64-bit)
   Id: `AND-64BIT:abiFilters@app`
```

The report goes on with the rest of the findings, a "Check these yourself" section for questions the
code can't settle, links to open by hand, and what wasn't checked.

## Project setups it understands

- **Native iOS:** Swift and Objective-C, several targets and build configurations, Info.plist values
  generated from build settings, xcconfig files, synchronized folders, localized InfoPlist.strings,
  Podfile.lock and Package.resolved.
- **Native Android:** Kotlin and Java, Groovy and Kotlin DSL, version catalogs, convention plugins
  and multi-module projects.
- **Flutter:** `flutter.targetSdkVersion` and the iOS and Android folders it generates.
- **React Native:** bare projects, and Expo with or without `ios/` and `android/` folders.

The framework is detected on its own. Comments, tests, previews, build output, Pods and
`node_modules` are skipped so they don't raise false findings. A value it can't resolve is reported
as unresolved, not guessed.

## What it can't check

- Whether the app works. Crashes, dead ends and broken sign-in only show on a device, and they are
  the most common rejection reason.
- Compiled code: permissions merged from library manifests, APIs and purpose strings inside binary
  SDKs, and the final privacy report Xcode builds. Read the merged manifest in Android Studio and the
  emails App Store Connect sends after an upload.
- Anything you type into App Store Connect or Play Console: App Privacy, Data safety, ratings,
  target audience, and store listings kept outside fastlane folders.
- Links. Nothing is fetched, so every link it finds is listed for you to open.
- Content that needs judgment: user-generated content moderation, medical or financial claims,
  gambling, kids' apps, intellectual property. The skill asks the agent to raise these itself.
- Expo config written in JavaScript (`app.config.js`) is read as text, so values computed at build
  time may be missed.

## FAQ

<details>
<summary><b>Does a clean report mean my app will be approved?</b></summary>

No. Reviewers run the app, read your store listing and apply judgment, and the rules change several
times a year. A clean report means the problems that can be seen in the repository are dealt with.
Treat it as a list of things to look at before a reviewer does.
</details>

<details>
<summary><b>How current are the rules?</b></summary>

Every rule was checked on Apple's and Google's own pages on the date printed at the top of each
report, and `reference/guidelines.md` lists the source of each one. Known deadlines are built in,
for example Play's 16 KB page requirement for updates from 1 February 2027, and Xcode 27 with iOS 15
as the App Store minimum from April 2027.
</details>

<details>
<summary><b>Will it change my project?</b></summary>

Only when you ask. `audit`, `drafts` and `checklist` are read-only. `fix` shows a diff and writes
only the fixes you name with `--only`. With an agent, the skill tells it to ask before every change.
</details>

<details>
<summary><b>Some rules depend on where I sell. Does it know that?</b></summary>

It flags them as questions instead of failures. External payment links, for example, are allowed in
some storefronts (on the App Store in the US, the EU and Japan; on Play in the US, the EEA, India
and South Korea) under each store's programs. The report says which rule applies and asks you to
confirm.
</details>

<details>
<summary><b>Can I run it without an agent, or in CI?</b></summary>

Yes. `scripts/clinic.py` is one file with no dependencies beyond Python 3.9's standard library, so it
runs anywhere Python does, including macOS's own `/usr/bin/python3`. Use `--json` for tools and
`--fail-on` for CI.
</details>

## Updating the rules

The rules live in two places that must agree: the tables at the top of `scripts/clinic.py` and
`reference/guidelines.md`. The script carries its own copy because it has to run on its own. To
update them:

1. Re-read the sources listed in `reference/guidelines.md` and note what changed.
2. Change the rule text in the reference file, the `LIMITS`, `RULES` and data tables in
   `scripts/clinic.py`, and `REFERENCE_DATE` in both.
3. Run the tests (below). `tests/test_reference.py` fails if ids, limits, policies, links or the
   date differ between the two files.
4. Run `audit` on `examples/` and update the expected findings in `tests/test_audit.py` if a rule
   changed on purpose.

## Tests

From this folder:

```
python3 -m unittest
```

The tests check the expected findings (id, file and line) for every sample and fixture, that the
clean samples have no High finding, framework detection, that `audit`, `drafts`, `checklist` and a
plain `fix` leave the repository untouched, that `fix --write` changes only what it showed, that the
script and the reference file agree, that `clinic.py` runs when copied alone into an empty folder,
and that it imports only the standard library and nothing that talks to the network.

## What's in the folder

```
SKILL.md                  instructions the agent follows
scripts/clinic.py         the checks (one file, Python 3.9+, standard library only)
reference/guidelines.md   every rule, limit and source, with the date it was checked
examples/                 small iOS and Android apps, one with problems and one clean
tests/                    unit tests and Flutter, React Native and Expo fixtures
```

Version 1.0.0 · rules checked on 12 December 2026
