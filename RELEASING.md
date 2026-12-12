# Releasing Ultimate Downloader

The release title is **v7.5 - Seedhost.eu & RapidSeedbox HTTPS Downloads**. Use the [v7.5 changelog section](CHANGELOG.md#v75) as the GitHub release body.

## Prepare and verify

Check that the README and `APP_VERSION` in `ultimate_downloader.py` agree. The app heading, About dialog, and saved-session metadata all read that version. The archive snapshot must match the downloader from the v7.4 commit (`b088d9a`). Use Python 3.10 or later and Node.js for the queue interaction checks.

```powershell
python -m pip install anywidget ipywidgets requests yt-dlp
python -m py_compile ultimate_downloader.py
python -X utf8 -m unittest test_startup test_tmdb_anime_classification test_tmdb_episode_orders test_queue_editing test_queue_additions_torbox test_queue_table test_progress_panel test_live_queue test_pikpak test_download_backoff test_chauthanh test_torbox_jit test_drive_cancellation test_drive_settings test_okru test_rapidseedbox test_seedhost
git diff --check -- . ':(exclude)archive/**'
git hash-object --no-filters archive/ultimate_downloader_v7.4.py
git rev-parse b088d9a6b3341f9d0ffd60a21e1ef61024a6d951:ultimate_downloader.py
```

Compare the two hashes (or compare against `v7.4:ultimate_downloader.py` if tagged). The archive keeps the original released source, including its historical whitespace. Run the named test modules so local exploratory files stay outside the release checks.

## Colab smoke test

Use the candidate script in a fresh Colab notebook. The automated tests exercise local logic with mocked provider responses.

- Check the v7.5 heading and About dialog.
- In **Settings → Seedhost.eu**, verify **Test connection** with your HTTP credentials and Downloads URL, resolve a `/downloads/` folder and single file, confirm deduplication and `Extras` deselection, and transfer a selected file to Drive.
- In **Settings → RapidSeedbox Swift**, test **Transfer mode: HTTPS (aria2c)** with a Swift Web File Browser folder (`/files/…`) and file (`/view/…`) link, confirm transfer to Drive without SFTP fingerprint setup, and verify switching back to **SFTP** still works.
- Run a small direct-link batch with Drive API uploads enabled, add a link during the batch, and use Stop, Resume and Retry Failed. Check final Drive files and settings after restarting the runtime.

## Publish

Run these steps from the reviewed v7.5 candidate after confirming that it can fast-forward the remote main branch. Check that the remote tag query returns no v7.5 tag before pushing.

```powershell
git fetch origin --tags
git log --oneline --left-right release/v7.5...origin/main
git ls-remote --tags origin refs/tags/v7.5
git push origin release/v7.5:main
git tag -a v7.5 release/v7.5 -m "v7.5: Seedhost.eu and RapidSeedbox HTTPS downloads"
git push origin refs/tags/v7.5
```

Create the release from the tagged commit using the exact changelog text.

```powershell
$changelog = git show v7.5:CHANGELOG.md | Out-String
$notes = [regex]::Match($changelog, '(?ms)^## v7\.5\r?\n(.*?)^---[ \t]*\r?$').Groups[1].Value.Trim()
if (-not $notes) { throw 'v7.5 release notes were not found' }
$releaseBodyPath = Join-Path ([System.IO.Path]::GetTempPath()) 'ultimate-downloader-v7.5-release.md'
[System.IO.File]::WriteAllText($releaseBodyPath, $notes, [System.Text.UTF8Encoding]::new($false))
gh release create v7.5 --verify-tag --title "v7.5 - Seedhost.eu & RapidSeedbox HTTPS Downloads" --notes-file $releaseBodyPath
```

Verify the [GitHub release](https://github.com/xersbtt/ultimate-downloader-colab/releases) and the downloader script at the tag. Replace `main` with `v7.5` in the README launcher to run the tagged script.
