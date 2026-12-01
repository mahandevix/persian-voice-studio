# Security

Persian Voice Studio is a single-user local application. Run it under your regular account. Its server listens on IPv4 loopback, checks Host and Origin, and requires a per-process token for write requests. Do not bind it to a public address, forward its port, or use it as a multi-user service. Other programs running as your user can access your local files and server.

The downloader pins its upstream revisions and checks SHA-256 for all six required artifacts, including the upstream executable engine script. An existing model is checked again on startup. A manually selected directory is used only to import recognized, hash-verified model assets.

Voice references, generated audio, preferences and text history remain in the local data folder. Anyone with access to that folder can read them. Retain the data directory when replacing the application folder. Keep your own backups of recordings and history.

The release workflow audits the web dependencies and the frontend. The ML runtime is installed in its own Python environment. A public release also needs an audit of the resolved engine dependencies.

## Report a security issue

Use GitHub's private vulnerability reporting feature after it is enabled in the project repository. Include the studio version, affected operating system and a description. Keep recordings, tokens and personal data out of public issues.
