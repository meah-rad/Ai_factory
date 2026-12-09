---
name: aifactory-deploy
description: Publish the current local web project to an AI Software Factory hosted runtime.
---

# Publish a local project to AI Software Factory

Use this Skill when the user asks to deploy, publish, host, or update the current local web project on an AI Software Factory platform.

## Requirements

- Python 3.10 or newer on the developer machine.
- A project already created in the platform, with its project UUID and team UUID.
- A platform access token. Never ask the user to paste it into chat or print it in terminal output.
- The platform must be reachable from this machine.

## Configuration

Read these environment variables from the user's existing local configuration. If any are missing, ask the user to set them in their shell or secret manager, then continue:

- `AIFACTORY_URL`: platform base URL, such as `https://factory.example.com`.
- `AIFACTORY_TEAM_ID`: active team UUID.
- `AIFACTORY_PROJECT_ID`: destination project UUID.
- `AIFACTORY_TOKEN`: bearer access token.

An optional custom host can be passed with `--host`. Do not expose tokens in command-line arguments if the user's environment supports environment variables.

## Workflow

1. Inspect the current project and confirm its startup/build files and the expected app port. The platform expects the built image to serve HTTP on container port `8080`. The platform assigns a stable host port in `14100-16100`; tell the user to access the deployed service at the returned URL. For LAN access, `DEPLOY_PUBLIC_HOST` must be set to the host machine’s LAN IP or DNS name and the host firewall must allow that port range.
2. Do not upload credentials or local-only files. The publisher ignores all `.env*` files, `.git`, dependency folders, build outputs, and symlinks. Check that the project's runtime configuration is supplied through the platform's deployment target environment settings.
3. Run this Skill's bundled `scripts/deploy.py` from the local project root. The script syncs UTF-8 source files, commits them to the platform workspace, builds an image, and deploys it.
4. Report the final application URL and any build/deploy failure logs. Never claim success until the script reports the deployed URL.

Example:

```powershell
python <path-to-this-skill>/scripts/deploy.py .
```

Optional host:

```powershell
python <path-to-this-skill>/scripts/deploy.py . --host tool.apps.example.com
```

## Current limits

The current workspace file API accepts text files only, so this publisher stops safely if it encounters a non-UTF-8 file or a file above 3.8 MB. The platform's current deployment runtime also allocates a host port per project; capacity expansion and a first-class platform-wide operations console are tracked separately in this repository's hosting roadmap.


