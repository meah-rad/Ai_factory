---
name: aifactory-deploy
description: List the current user's teams and projects, or create, publish and update a local web app on an AI Software Factory hosted runtime.
---

# Publish a local project to AI Software Factory

Use this Skill for hosting an app on the user's own AI Factory platform. The web console is for statistics and instance management, not for creating teams or uploading source.

## Before publishing

- Use Python 3.10+ and the bundled `scripts/deploy.py`. Use an absolute script path when the working directory is the user's app, not the Skill directory.
- Require `AIFACTORY_URL` (platform origin without `/api/v1`) and `AIFACTORY_TOKEN` (the `tokens.access_token` from `POST /api/v1/auth/login`). Have the user configure these locally. Never request credentials in chat, print tokens, or commit them. Use HTTPS outside local testing. The default access token lifetime is 15 minutes; if it expires, ask the user to refresh it locally and check the existing project before retrying.
- Confirm the source root, destination and requested operation. Use `--list` for discovery. It prints the current user UUID, team IDs/roles and visible project IDs, not tokens. Deployment requires team owner/admin. Do not create new resources if the user asked to update an existing project.
- Verify the app will listen on `0.0.0.0:8080` inside its container. Check that only shareable files are present: `.env*`, `.secrets`, common dependency/build directories and symlinks are excluded, but this is not a general secrets scanner. Non-UTF-8 files and files over 3,800,000 bytes stop the upload. Extract archives first.

## Commands

Run from the app root, replacing `SKILL_DIR` with the directory containing this file. Choose **one** publishing command after discovery:

```bash
python SKILL_DIR/scripts/deploy.py --list
# New team and project
python SKILL_DIR/scripts/deploy.py . --new-team "Tools" --new-project "Converter"
# New project in an existing team
python SKILL_DIR/scripts/deploy.py . --team-id TEAM_UUID --new-project "Converter"
# Update an existing project or restore its deleted runtime
python SKILL_DIR/scripts/deploy.py . --team-id TEAM_UUID --project-id PROJECT_UUID
```

`AIFACTORY_TEAM_ID` and `AIFACTORY_PROJECT_ID` can replace the ID flags. Unset the corresponding variable when using `--new-team` or `--new-project`. A new team requires a new project. In port mode only, use `--host tool.apps.example.com` for a requested domain override. HTTPS mode assigns a stable subdomain automatically; use the returned URL, not the host port. Updates reuse the existing target by default. Only with explicit authorization to migrate a project to the current automatic domain, add `--auto-host` to the update command. This replaces its old hostname and may make the application public. With Cloudflare Tunnel, use the console HTTPS origin as `AIFACTORY_URL`; this script does not supply Cloudflare Access service credentials.

## Results

The script uploads UTF-8 files, commits changed files in the platform workspace, builds an image and deploys it. Matching paths are overwritten; remote-only files are **not** deleted. New IDs are printed before upload; reuse them on retry. Do not repeat creation if a later step fails.

Report the deployed URL only after the platform reports success. On error, report the failing stage and a redacted summary, not raw credentials or private logs. The current publisher can use the console to view statistics, stop, start or remove the instance. Removal preserves source, history and the assigned port; republish to restore it. Direct port traffic is not included in Traefik visit counts.
