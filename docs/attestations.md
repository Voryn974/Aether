# Verify a release with GitHub

Starting with version 0.3.1, the release workflow requests a GitHub artifact attestation for each named download. It covers eight desktop packages, two edition-specific source ZIPs and the checksum file. The 1.0 candidate also includes the downloadable changelog. The two **Source code** links that GitHub creates automatically are outside this set. Older versions have checksums only.

## Verify one file

1. Confirm the owner and repository address using a source you trust. Open **Releases** in that repository and download the file you want.
2. Install a [current GitHub CLI](https://cli.github.com/). Check that `gh attestation verify --help` works. Sign in with `gh auth login` if GitHub asks for authentication. Aether does not need your GitHub credentials.
3. Open a terminal in the download folder. Replace both occurrences of `OWNER` with the **trusted repository owner** and use the exact file you downloaded. The example is for this candidate. For a stable release, use its filename and `--source-ref refs/heads/main`.

```sh
gh attestation verify Aether-Base-1.0.0-rc.1-Windows-x64-Setup.exe --repo OWNER/Aether --signer-workflow OWNER/Aether/.github/workflows/stage.yml --source-ref refs/heads/release/1.0 --deny-self-hosted-runners
```

4. Check for a successful result from the expected repository and workflow. For a specific release, include `--source-digest COMMIT` with the full 40-character commit ID shown on the trusted release tag. You can verify `Aether-1.0.0-rc.1-SHA256SUMS.txt` the same way, then [compare your file's checksum](install.md#verify-the-download).
5. Stop if verification fails, the source is unexpected or a digest differs. Recheck the version and filename. A connection problem, missing CLI feature or an older release without attestations can also prevent verification.

The command contacts GitHub and the signature verification infrastructure. You can calculate and compare a SHA-256 digest offline if you already have a trusted checksum list.

## What the signature confirms

The GitHub-hosted staging workflow checks all six build jobs against the same commit on `release/1.0` for this candidate or `main` for a stable build. It checks the contents and SHA-256 digest of each build archive, creates the named source downloads from that commit and uploads only missing files to a matching unpublished draft. It compares each uploaded digest to its local copy. Only then does the workflow ask GitHub to sign the list of subjects with its short-lived workflow identity. There is no signing key in Aether.

An attestation links those bytes to the staging workflow and source revision. The workflow verifies the desktop build jobs separately. A signature cannot establish the absence of bugs, certify a model download or guarantee compatibility with your device. Windows and macOS use their own publisher checks. Keep those protections enabled.

## For release maintainers

Check the **Stage verified installers** run and its attestation summary. Confirm the expected revision and all twelve file digests before publishing a candidate or stable 1.0 build. A failed run leaves the draft unpublished. To retry, use the same commit, build run IDs and draft ID. A conflicting file or tag requires investigation. The job cannot replace a conflicting file.
