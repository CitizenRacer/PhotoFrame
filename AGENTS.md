# Instructions for all agents working in this repository

**Never share or commit the Google Photos album URL.** Treat the link and its tokens as secret credentials, even in this private repository.

- Refer to the secret only by the name `GOOGLE_PHOTOS_ALBUM_URL`. Never print or repeat its value in chat, code, documentation, tests, logs, errors, issues, pull requests, or build artifacts.
- Only the home server may read the secret at runtime and use it directly with Google Photos. Never send it to the frame, other people, or third-party services.
- Use synthetic data for tests. Redact redirects and signed media URLs before logging. If you encounter an exposure, stop and alert the owner without quoting the secret.
