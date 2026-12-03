# Releasing Ultimate Downloader

The release title is **v7.4 - RapidSeedbox File Links & Independent Queue Highlighting**. Use the [v7.4 changelog section](CHANGELOG.md#v74) as the GitHub release body.

## Prepare and verify

Check that the README and `APP_VERSION` in `ultimate_downloader.py` agree. The app heading, About dialog, and saved-session metadata all read that version. The archive snapshot must match the downloader from the v7.3 commit (`e096194`). Use Python 3.10 or later and Node.js for the queue interaction checks.

```powershell
python -m pip install anywidget ipywidgets requests yt-dlp
python -m py_compile ultimate_downloader.py
python -X utf8 -m unittest test_startup test_tmdb_anime_classification test_tmdb_episode_orders test_queue_editing test_queue_additions_torbox test_queue_table test_progress_panel test_live_queue test_pikpak test_download_backoff test_chauthanh test_torbox_jit test_drive_cancellation test_drive_settings test_okru test_rapidseedbox
git diff --check -- . ':(exclude)archive/**'
git hash-object --no-filters archive/ultimate_downloader_v7.3.py
git rev-parse e0961940fcf21bbb146c82f1ba8213832650d555:ultimate_downloader.py
```

Compare the two hashes (or compare against `v7.3:ultimate_downloader.py` if tagged). The archive keeps the original released source, including its historical whitespace. Run the named test modules so local exploratory files stay outside the release checks.

## Colab smoke test

Use the candidate script in a fresh Colab notebook. The automated tests exercise local logic with mocked provider responses.

- Check the v7.4 heading and About dialog.
- In **Settings → RapidSeedbox Swift**, resolve both a Swift Web File Browser folder (`/files/…`) and an individual file link (`/view/…`), and confirm both resolve cleanly and deduplicate when pasted together. Transfer a selected file to Drive and verify completion.
- In a multi-file queue, highlight a single file and drag across multiple rows (plus `Ctrl/Cmd` + drag) to apply **Fix Match**, **Force Season**, or **Up/Down/Remove**. Confirm checkboxes are never toggled by highlighting or dragging, checkboxes never clear row highlights, and **Start Download** transfers only checked files.
- Run a small direct-link batch with Drive API uploads enabled, add a link during the batch, and use Stop, Resume and Retry Failed. Check final Drive files and settings after restarting the runtime.
- Apply an alternate TMDB episode order to highlighted absolute-numbered files and matching subtitles. Check the queue preview, explicit season markers, an omitted episode, and the saved order after Resume.
- Check a small PikPak share and a TorBox WebDL link with configured accounts, and try a short YouTube video with subtitles and a naming edit.

## Publish

Run these steps from the reviewed v7.4 candidate after confirming that it can fast-forward the remote main branch. Check that the remote tag query returns no v7.4 tag before pushing.

```powershell
git fetch origin --tags
git log --oneline --left-right release/v7.4...origin/main
git ls-remote --tags origin refs/tags/v7.4
git push origin release/v7.4:main
git tag -a v7.4 release/v7.4 -m "v7.4: RapidSeedbox file links and independent queue highlighting"
git push origin refs/tags/v7.4
```

Create the release from the tagged commit using the exact changelog text.

```powershell
$changelog = git show v7.4:CHANGELOG.md | Out-String
$notes = [regex]::Match($changelog, '(?ms)^## v7\.4\r?\n(.*?)^---[ \t]*\r?$').Groups[1].Value.Trim()
if (-not $notes) { throw 'v7.4 release notes were not found' }
$releaseBodyPath = Join-Path ([System.IO.Path]::GetTempPath()) 'ultimate-downloader-v7.4-release.md'
[System.IO.File]::WriteAllText($releaseBodyPath, $notes, [System.Text.UTF8Encoding]::new($false))
gh release create v7.4 --verify-tag --title "v7.4 - RapidSeedbox File Links & Independent Queue Highlighting" --notes-file $releaseBodyPath
```

Verify the [GitHub release](https://github.com/xersbtt/ultimate-downloader-colab/releases) and the downloader script at the tag. Replace `main` with `v7.4` in the README launcher to run the tagged script.
