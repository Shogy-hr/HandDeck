# Code signing policy

Status: HandDeck is applying to the [SignPath Foundation](https://signpath.org) programme for open-source projects.
Until it is accepted, releases are **not signed** (Windows may show "Windows protected your PC").
Once accepted, Windows release files will carry this note:

> Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org)

## What is signed

Only `HandDeck-Setup-<version>.exe`, built by GitHub Actions ([.github/workflows/setup.yml](.github/workflows/setup.yml))
from the tagged source of this public repository. The upstream programs it contains (Python from python.org,
packages from PyPI, each checked against a fixed SHA-256 in [installer/](installer)) are included as published by
their authors and are not signed by this project.

## Team roles

| Role | Member |
| --- | --- |
| Author (committer) | [Shogy-hr](https://github.com/Shogy-hr) |
| Reviewer | [Shogy-hr](https://github.com/Shogy-hr) |
| Approver (approves every signing request) | [Shogy-hr](https://github.com/Shogy-hr) |

Changes from anyone else come as pull requests and are reviewed before they are merged. All members use
multi-factor authentication on GitHub and SignPath.

## Privacy policy

HandDeck will not transfer any information to other networked systems unless specifically requested by the
user or the person installing or operating it, except for two small downloads described in
[installer/PRIVACY.txt](installer/PRIVACY.txt), which is shown during installation:

- the update check: `https://shogy-hr.com/handdeck/version.json`, at start, every 15 minutes and when SET is opened
  (it can be switched off in VR, SET › UPDATES = OFF, or in `config.ini`, `update_check = 0`);
- the mission table for BLUEPRINTS: `https://shogy-hr.com/handdeck/contracts.json`, at start.

Nothing is sent with them; like any download, the site sees the IP address and the program name with its version
(`HandDeck/<version>`). New versions are only downloaded and installed when the user chooses it.

## Uninstall

Windows Settings › Apps › HandDeck, or "Uninstall HandDeck" in the Start menu.
