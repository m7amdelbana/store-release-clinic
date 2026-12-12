# Store release clinic

An agent skill that reads an iOS or Android app repository before you submit it and tells you what
App Review or Google Play review is likely to reject. Each finding comes with a risk (High, Medium,
Low), the rule behind it, the file and line, and a fix. It can also apply a few safe fixes after you
confirm them, draft the App Review notes, permission declarations, Data safety answers and export
compliance answer, and print a pre-submit checklist.

It works with:

- native iOS (Swift, Objective-C; Xcode projects including synchronized folders and xcconfig files)
- native Android (Kotlin, Java; Groovy and Kotlin DSL, version catalogs, convention plugins)
- Flutter
- React Native, bare or Expo (with or without `ios/` and `android/` folders)

The framework is detected on its own. The rules were checked against Apple's and Google's pages on
**12 December 2026**; that date is printed at the top of every report.

It can't guarantee approval. Reviewers run the app, read your store listing and apply judgment, and
the rules change several times a year. Treat the report as a list of things to look at before a
reviewer does.

## What's in the folder

```
SKILL.md                  instructions the agent follows
scripts/clinic.py         the checks (one file, Python 3.9+, standard library only)
reference/guidelines.md   every rule, limit and source, with the date it was checked
examples/                 small iOS and Android apps, one with problems and one clean
tests/                    unit tests and Flutter, React Native and Expo fixtures
```

`clinic.py` reads nothing outside the repository you point it at and opens no network connection.
It runs on its own if you copy just that file somewhere else.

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

### Without an agent

```
python3 scripts/clinic.py audit /path/to/app
```

## Usage

Ask the agent something like "check this app before I submit it to the App Store". It will run the
audit, read the code behind each finding, go through them with you, ask before changing anything,
and then write the drafts and the checklist.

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
`--fail-on high|medium|low|none` to use it in CI.

`fix` only touches a few things it can do safely: missing purpose strings (added as DRAFT text the
audit keeps flagging until you rewrite it), a missing privacy manifest, `android:exported` and missing
foreground service permissions. It never changes signing, bundle or application IDs, versions or
billing code.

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

## Updating the rules

The rules live in two places that must agree: the tables at the top of `scripts/clinic.py` and
`reference/guidelines.md`. To update them:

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
