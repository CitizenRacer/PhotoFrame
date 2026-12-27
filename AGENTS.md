# Instructions for all agents working in this repository

Use `main` as the authoritative branch. Start new work from its current tip and use it for releases. The standalone ESPHome firmware is the primary implementation.

**Never share or commit the Google Photos album URL.** Treat the link and its tokens as secret credentials, even in private development copies.

- Refer to the secret only by the name `GOOGLE_PHOTOS_ALBUM_URL`. Never print or repeat its value in chat, code, documentation, tests, logs, errors, issues, pull requests, or build artifacts.
- Only the home server may read the secret at runtime and use it directly with Google Photos. Never send it to the frame, other people, or third-party services.
- Use synthetic data for tests. Redact redirects and signed media URLs before logging. If you encounter an exposure, stop and alert the owner without quoting the secret.

## Requirements for every commit

- **Keep README.md current.** Before every commit, compare the README with the proposed changes. Update affected setup steps, configuration, examples, behavior, and project status in the same commit. If the README is already accurate, no edit is needed.
- **Comment all code for human readers.** Explain what each component does and why it works that way. Document assumptions, units, hardware constraints, and failure handling where they matter. Keep comments accurate as code changes and avoid restating obvious syntax.

## Home Assistant releases

Keep the app manifest, running version label and changelog in sync. For authorized deployments, refresh the Home Assistant update list, install through the PhotoFrame update entity, then verify Supervisor, the running web page and the entity all report the same installed version. If a stale notification remains, refresh the update list and recheck before retrying any install.

## Post-deployment log review

After every deployment, including restarts, upgrades and rollbacks, inspect the affected app or device logs from the deployment onward. For Home Assistant, also check relevant Supervisor and Core errors. Verify that startup completes and the affected functions recover. Distinguish transient startup messages from recurring warnings and errors. Assess whether each finding needs a fix and explain any unresolved impact.

Fix issues within the authorized scope, then repeat the health checks and log review after redeployment. Report what was verified, what still needs attention and any logs that were unavailable. Never include secrets or private media in diagnostics or reports.
