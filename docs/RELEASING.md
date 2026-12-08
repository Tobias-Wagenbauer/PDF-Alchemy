# Releasing: building a new Windows installer

How to turn the current code into a new `PDFAlchemy-Setup-<version>.exe`.
Do this every time you want a new installable/updated version of the app.
For an explanation of *what each step does and why*, see
[HOW_PACKAGING_WORKS.md](HOW_PACKAGING_WORKS.md).

## One-time setup (already done)

- Conda env `pdf_alchemy` with the project dependencies and `pyinstaller`
- [Inno Setup 6](https://jrsoftware.org/isdl.php) (`winget install JRSoftware.InnoSetup`)

## Branches: where a release comes from

- Day-to-day work happens on **`dev`** (or feature branches merged into it).
- **`main`** only receives finished, released states. Every release is a
  fast-forward of `main` to the tested `dev` commit, and the `v<version>` tag
  sits on that commit on `main`.

So the published installer, the `main` branch and the tag all contain exactly
the same code.

## Release checklist

Run everything from the repo root, in a **Command Prompt** (`cmd`) with the env
activated (`conda activate pdf_alchemy`), on the **`dev`** branch with no
uncommitted changes (`git status` shows "nothing to commit").

> **OneDrive warning:** this repo lives in a OneDrive folder. While OneDrive
> syncs, it can lock files in `dist\`, `build\` and `installer\Output\`, which
> causes `PermissionError` / "file in use" errors when building a new version.
> Pause OneDrive sync (tray icon → *Pause syncing*) before steps 3-4, or move
> the repo outside OneDrive. Resume syncing afterwards.

1. **Test the code**
   ```bat
   python -m pytest -q
   python -m pdfalchemy
   ```
2. **Bump the version and update the changelog** (use the same number in both
   places, e.g. `1.1.0`; see [Version numbers](#version-numbers)):
   - `__version__` in [`src/pdfalchemy/__init__.py`](../src/pdfalchemy/__init__.py)
     (`pyproject.toml` and the About dialog read it from there)
   - `#define MyAppVersion` in [`installer/pdfalchemy.iss`](../installer/pdfalchemy.iss)
   - In [`CHANGELOG.md`](CHANGELOG.md), move the entries under `[Unreleased]`
     to a new `## [<version>] - <YYYY-MM-DD>` heading below it and leave
     `[Unreleased]` empty.
3. **Build the app folder** (creates `dist\PDFAlchemy\`):
   ```bat
   if exist dist\PDFAlchemy rmdir /s /q dist\PDFAlchemy
   pyinstaller pdfalchemy.spec --noconfirm
   ```
   (The first line clears the old build; PyInstaller can fail to do it itself
   when OneDrive or another process locks files in `dist`.)
   Quick check that the build works:
   ```bat
   dist\PDFAlchemy\PDFAlchemy.exe "path\to\sample.pdf"
   ```
4. **Build the installer** (creates `installer\Output\PDFAlchemy-Setup-<version>.exe`):
   ```bat
   if exist installer\Output rmdir /s /q installer\Output
   "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer\pdfalchemy.iss
   ```
   (The first line deletes the old installers so only the new one remains.)
5. **Install and try it:** double-click the new setup exe (over the existing
   install), then open a PDF (double-click / right-click → *Open with*) and
   check *Help → About* shows the new version.
6. **Commit, merge into `main` and push** (replace `1.1.0` with the version):
   ```bat
   git add -A
   git commit -m "Release 1.1.0"
   git push origin dev
   git checkout main
   git pull origin main
   git merge --ff-only dev
   git push origin main
   git checkout dev
   ```
   `--ff-only` makes `main` point at exactly the commit you built and tested.
   If it fails, `main` has commits that `dev` doesn't (e.g. a hotfix made on
   `main`): run `git merge main` on `dev`, push, and repeat steps 1-5.

   Push **before** publishing the release: GitHub creates the tag from the
   current state of the branch you pick. `v0.2.0` was tagged before the
   version bump was pushed, so its source code still says 0.1.0.
7. **Publish on GitHub** (see [Publishing a GitHub release](#publishing-a-github-release)).
8. **Check the release** (see [After publishing](#after-publishing)).

## Version numbers

`MAJOR.MINOR.PATCH` ([semantic versioning](https://semver.org)):

- **Patch** (`1.0.0 → 1.0.1`): bug fixes only.
- **Minor** (`1.0.1 → 1.1.0`): new features; existing behaviour keeps working.
- **Major** (`1.x → 2.0.0`): breaking changes, e.g. a removed feature or a
  changed file format/settings layout that old data no longer works with.

Before 1.0.0 the releases were previews (`0.1.0`, `0.2.0`, marked as
pre-releases on GitHub). From `1.0.0` on, releases are regular (non-pre-release)
releases; use a pre-release only to share a test build, e.g. `v1.1.0-beta.1`.

## Publishing a GitHub release

The installer is not committed to the repo (`installer/Output/` is
gitignored). Instead, attach it to a GitHub Release so users can download it.

1. Make sure step 6 is done: `main` on GitHub shows your release commit
   (the commit message and the new version in `src/pdfalchemy/__init__.py`).
2. On GitHub: **Releases → Draft a new release**.
3. **Choose a tag:** type `v<version>` (e.g. `v1.1.0`), select
   *Create new tag: v1.1.0 on publish*, and set **Target** to **`main`**.
4. **Previous tag:** pick the last release (e.g. `v1.0.0`), then click
   **Generate release notes** to get the "Full changelog" link and commit
   list.
5. Fill in the title and replace the generated text with the description from
   the template below (keep the "Full Changelog" line at the end).
6. Drag `installer\Output\PDFAlchemy-Setup-<version>.exe` into the assets box
   and wait until the upload finishes.
7. Leave **Set as a pre-release** unticked and keep **Set as the latest
   release** ticked (only tick pre-release for test builds).
8. Click **Publish release**.

Alternatively, with the [GitHub CLI](https://cli.github.com/)
(`winget install GitHub.cli`, then `gh auth login` once):
```bat
gh release create v1.1.0 installer\Output\PDFAlchemy-Setup-1.1.0.exe --target main --title "PDF Alchemy 1.1.0" --notes-file release-notes.md
```

### After publishing

- On the release page, the tag (e.g. `v1.1.0`) should show the release
  commit. Locally, `git fetch --tags` and then
  `git show v1.1.0:src/pdfalchemy/__init__.py` must print the new version.
- Download the installer from the release page and run it once, so you know
  the uploaded file works.
- The repo's front page shows the release as *Latest* in the right column.

If the tag points at the wrong commit, delete the release **and** the tag on
GitHub (Releases → the release → Delete; Tags → the tag → Delete), fix the
branch, and publish again. Only do this right after publishing, before others
have downloaded it.

### Template for release notes

Keep it short and user-facing: what's new, what was fixed, how to install.
Take the content from the version's section in [`CHANGELOG.md`](CHANGELOG.md)
and rewrite it in plain language (no class or file names).

**Tag:** `v1.1.0`

**Title:** `PDF Alchemy 1.1.0`. Add a short headline if you like, e.g.
`PDF Alchemy 1.1.0: Rotate and remove pages`.

**Description:**

```markdown
Adds page rotation and removing pages, and fixes a few viewer bugs.

## What's new
- Rotate one or more pages by 90°/180°/270°
- Remove pages from a document
- Page thumbnails in the sidebar

## Improvements
- Search is faster on large documents

## Fixes
- Closing a PDF no longer leaves the last page on screen
- The page number field now stays correct when zoomed far out

## Installation
1. Download **PDFAlchemy-Setup-1.1.0.exe** below.
2. Run it over your existing install; there's no need to uninstall first.
   Your file associations are kept.
3. New to PDF Alchemy? Windows SmartScreen may show "Windows protected your PC"
   because the installer isn't code-signed yet. Click **More info → Run anyway**.

Requires 64-bit Windows 10 or later.

## Known limitations
Splitting, signing and export are still planned. See docs/FEATURES.md.

**Full Changelog:** https://github.com/Tobias-Wagenbauer/PDF-Alchemy/compare/v1.0.0...v1.1.0
```

Notes:
- The "Full Changelog" compare link shows every commit between the two tags;
  **Generate release notes** creates it for you.
- Drop sections that are empty (e.g. no "Improvements" this time).
- `v0.1.0` and `v0.2.0` used the same structure with "(Preview)" in the
  title and an intro explaining that the app is an early preview. `v1.0.0`,
  the first stable release, summarised everything since `v0.2.0`.

## Does installing a new setup update the old install?

Yes. You do not need to uninstall first. Just run the new setup exe:

- The installer's `AppId` in `pdfalchemy.iss` identifies the app. Windows and
  Inno Setup see the same `AppId` and install **over** the existing
  installation in the same folder, and the entry in *Apps & features* is
  updated to the new version.
- Stale libraries from the old version are removed (`[InstallDelete]` in the
  `.iss`), so the folder doesn't collect leftovers.
- If PDF Alchemy is running, the installer offers to close it.
- Settings (window size/position, last used folder) are stored with
  `QSettings` in the registry under `HKEY_CURRENT_USER\Software\PDFAlchemy`,
  outside the install folder, so updates and uninstalling keep them. Store
  future settings and data the same way (or in `%APPDATA%`), never in the
  install folder.

**Never change the `AppId`.** Changing it makes Windows treat the new version
as a different app, and you'd get two installs side by side.

If you forget to bump the version, the installer still works and overwrites
the files; the version shown in *Apps & features* is just wrong. Always bump it.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Fatal error in launcher ... \python.exe` | The env was renamed or moved and its launchers are stale. Run `python -m pip install --force-reinstall --no-deps pyinstaller pip` once to regenerate them |
| `PermissionError: [WinError 5]` while PyInstaller removes `dist\PDFAlchemy` | Something is locking the old build (a running `PDFAlchemy.exe`, an Explorer window inside `dist`, OneDrive sync, or antivirus). Close the app/Explorer window, then Run `rmdir /s /q dist\PDFAlchemy` before building again. If it keeps happening, pause OneDrive sync or move the repo out of OneDrive |
| `ISCC.exe` not found | Check Inno Setup is installed; adjust the path to `ISCC.exe` |
| Inno Setup can't write `installer\Output\...` / "file in use" while building | OneDrive or antivirus is locking the old output. Pause OneDrive sync, run `rmdir /s /q installer\Output`, and build again |
| Installer says files are in use | Close PDF Alchemy (also from the tray/Task Manager) and retry |
| Windows SmartScreen warning on the setup exe | Expected for unsigned installers: *More info → Run anyway* |
| "Open with" list doesn't show the app | Restart Explorer or sign out/in; make sure the PDF registration task was ticked |
| Old/changed code in the installed app | Rebuild with PyInstaller (step 3) *before* building the installer (step 4) |
| `git merge --ff-only dev` fails ("Not possible to fast-forward") | `main` has commits that `dev` lacks. On `dev`: `git merge main`, push, re-test and rebuild, then try again |
| Release's source code / tag shows the old version | The tag was created before the release commit was pushed to `main`. See [After publishing](#after-publishing) |
