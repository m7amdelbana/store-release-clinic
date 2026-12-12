---
name: store-release-clinic
description: Use when a developer is about to submit an iOS or Android app (native, Flutter, React Native or Expo) to the App Store or Google Play and wants to find likely review rejections, prepare review notes and privacy answers, or get a pre-submit checklist.
version: 1.0.0
---

# Store release clinic

The checks live in `scripts/clinic.py`, next to this file. It needs Python 3.9 or later, reads the
repository and opens no network connection. `reference/guidelines.md` lists every rule it applies,
with sources and the date they were checked.

Run it from the repository root, or pass the path:

```
python3 <skill folder>/scripts/clinic.py audit [path]
```

## Steps

1. **Detect.** Run `audit`. The "What was read" section names each app, its framework, Xcode target,
   Android module and target SDK. If it picked the wrong target or configuration, rerun with
   `--target`, `--configuration`, `--platform` or `--exclude`. If something under "Could not
   resolve" matters, ask the developer for the value.

2. **Read the code behind each finding before you repeat it.** Open the file and line it names.
   Drop a finding the code clearly contradicts (dead code, a debug-only path, a value set somewhere
   the script didn't look) and say why. Never present a finding as certain when the report lists it
   under "Check these yourself".

3. **Add your own judgment items.** The script can't judge content: user-generated content without
   reporting and blocking, medical or financial claims, kids' features, copied brands, a thin app
   that is a wrapped website, features that need hardware or a region. Look at the app's main
   screens and raise what applies, marked as your judgment, not as a script finding.

4. **Go through the findings with the developer,** highest risk first. For each: what the rule
   says, where it is in their code, and the fix. Ask about anything you can't settle from the code
   (a demo account, why a permission is needed, whether a link is live).

5. **Fix only with confirmation.** Show the planned change with
   `python3 <skill folder>/scripts/clinic.py fix [path]` (it writes nothing). After the developer
   agrees to specific ids, apply exactly those:
   `fix [path] --write --only '<id>' --only '<id>'`. Other changes you make by hand need the same
   yes first. Never change signing, bundle or application IDs, versions or billing code without an
   explicit request, and never edit generated folders (Pods, build, node_modules).

6. **Draft.** Run `drafts` for the App Review notes (with a demo-account placeholder), permission
   and foreground service declarations, Data safety and App Privacy starting points and the export
   compliance answer. Fill in what you learned in step 4 and leave the rest as brackets for the
   developer. Point out that export compliance is their legal declaration.

7. **Checklist.** Run `checklist` and hand it over with the open items from the audit.

Never upload a build, submit for review, or call App Store Connect or Play Console APIs. Say
plainly that passing these checks doesn't guarantee approval: reviewers also test the running app.

## Commands

| Command | Does |
|---|---|
| `audit [path]` | Report findings by risk. Exit code 1 when a High finding is in the code (`--fail-on` changes that), 2 when no app was found. |
| `fix [path]` | Show the safe automatic fixes as a diff. Writes only with `--write` and one `--only <id>` per fix. |
| `drafts [path]` | Review notes, declarations, Data safety and export compliance drafts. |
| `checklist [path]` | Pre-submit checklist for the platforms found. |

Add `--json` to any command for machine-readable output.
