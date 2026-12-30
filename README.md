# HandDeck

![HandDeck: your touch deck in VR for Star Citizen](docs/social-preview.jpg)

**A Star Citizen button panel in VR that you press with your finger.**
Landing gear, lights, power, quantum, doors and more, right in your cockpit: no hunting for keys with the
headset on. Made for the Steam Frame (bare-hand tracking or the controllers' finger tracking); a Meta Quest
through Virtual Desktop works too (hand tracking or its controllers). Without VR the same panel is on your screen,
over the game (**HandDeck Overlay**), and on your phone or tablet (**HandDeck Mobile**).

> **HandDeck 1.0.** Tested with the Steam Frame and a Meta Quest through Virtual Desktop. Other SteamVR headsets
> should work through SteamVR, but they haven't been tested yet.
> Please report problems under [Issues](https://github.com/Shogy-hr/HandDeck/issues) or on the
> [feedback page](https://shogy-hr.com/handdeck/feedback/).

**Download and setup:** <https://shogy-hr.com/handdeck/>

HandDeck is a free, non-commercial, **unofficial** fan tool. It is not made, endorsed or supported by
Cloud Imperium Games, Roberts Space Industries or Valve.

## What it does

- A 4 × 4 button panel floats in front of you in SteamVR. Touch a button with your index finger and HandDeck
  sends that action to Star Citizen.
- Pages like CIG's StarDeck: **PILOT**, **SHIP**, **WORK** (mining, salvage, scanning), **FOOT** and **SOCIAL**
  (34 emotes). They switch by themselves with your seat and job.
- In front of you, or on your **forearm** (raise the arm, press with the other hand).
- **HandDeck Overlay (no VR)**: the same panel on your screen, over the game (MOUSE 4 or a key of your own shows it
  while the game is in front; the game runs in Borderless or Windowed mode) or in a window of its own for a second
  screen or a touch screen. Clicking it never takes the focus from the game; **HAT NAVIGATION** moves through the
  keys with a stick's hat. HandDeck never starts SteamVR by itself: without SteamVR it runs on the desktop, switches
  to VR when SteamVR is ready and goes back to the desktop when SteamVR closes. **START WITH WINDOWS** (off at first)
  starts it quietly in the tray.
- **HandDeck Mobile**: the panel live on a phone or tablet in your home network: tap the phone key and scan the QR
  code (nothing to type), with FULL SCREEN and TURN; the phone's screen stays on. Off until you switch it on;
  nothing goes through the internet.
- **Settings in a window**: right-click the tray icon › Customize HandDeck … › **SETTINGS** has every SET setting
  in pages, each with a line on what it does, plus **SOUND OUTPUT** (HandDeck's sounds on the output you choose,
  even when Windows changes its default) and **VOLUME**.
- **INFO page**: health, oxygen, shields, hull, fuel, HIT / PROX / MISL lights, quantum ETA, location and mission.
- **Blueprints**: the MISSION panel shows which blueprints your tracked mission can give (NOT YET / OWNED), a
  NEW BLUEPRINT message with a chime when you receive one, and HandDeck's own list (read from your game logs,
  per branch) that the Fabrication Kiosk on shogy-hr.com can import.
- **Alerts on the watch**: ALTITUDE and PULL UP called out by a cockpit-radio voice (gear up, also when the ground
  rises under you), landing beeps (gear down), GEAR GOING DOWN / UP, MISSILE, HULL CRITICAL / EJECT, shield hits
  that glow on their side of your view, HEALTH / OXYGEN, BINGO FUEL, OVERHEAT, QUANTUM READY and more. Female or male
  voice (Windows' own, made on your PC) or your own recordings; sounds can play together.
- **Controllers without hand tracking**: SteamVR's laser on the panel and SteamVR's own controllers while you use
  them, gone about 3 s after you put them down; the watch on the controller in your hand; a **virtual belt** at your
  waist for the panel when there is nothing to hang it on; alerts in the panel header when there's no watch.
- **Meta Quest through Virtual Desktop**: your hands work as bare hands (touch, two-finger laser, watch, no
  controllers drawn over the game), the controllers as controllers once you pick them up (QUEST HANDS in SET);
  the panel says QUEST: HANDS or QUEST: CONTROLLER. **SHOW HANDS** draws your hands in the game as an outline
  (faint glass inside, fading at the wrist), and **FINGER DOT ALWAYS** keeps a dot on your fingertips.
- **Side pages and size like a window**: pinch the panel's left or right edge and pull, and up to two more pages
  stand beside it (each with its own tabs); pinch a corner to make it bigger or smaller.
- **Pages and < > arrows**: the tab row shows a group of pages, the arrows page through them (flying, on foot and
  BLUEPRINTS first), the same in every layout; your own order in config.ini.
- **Your own keys**: the [key editor](https://shogy-hr.com/handdeck/editor/) is a virtual HandDeck in the browser
  (PC or phone): drag cards with any of the game's 190+ telemetry actions onto the keys, swap and move keys between
  pages, share your layout as a link or suggest it in an issue, and download `layout.json` for the HandDeck folder
  (plus an empty **MY** page to fill). On your PC: right-click the tray icon › **Customize HandDeck …** opens the
  same editor in a window and **Save to HandDeck** changes the panel in VR at once; profiles, and pictures of your
  own on the keys.
- **Like your Stream Deck**: SET › LAYOUT › STREAM DECK gives HandDeck the shape and pages of a Stream Deck (+ with
  its touch strip and dial panels, XL, MK.2, Mini, Neo, + XL, Galleon). It reads your own Stream Deck profile from
  the Stream Deck app and follows your changes live, or uses StarDeck's standard pages, or a `deck.json` from the
  editor (where you can also open an exported `.streamDeckProfile`), or a profile file imported at the tray icon
  (right-click › Import Stream Deck profile …). Gauges, warning lights and dial panels are display only.
- **11 themes**: HandDeck, Military, Navy, Pirate, Alien, Argo, ArcCorp, Crusader, Hurston, microTech, Greycat.
- **Self-check and black box**: at the start HandDeck checks every way it hands pictures to SteamVR and logs it; the
  last 2 minutes of tracking are kept in memory and saved to a file when something odd happens or you ask (tray
  icon), so a problem from a game can be played through HandDeck's code again. Nothing is sent anywhere.
- **REC** button in the SteamVR dashboard bar: start / stop OBS recording (reads OBS's WebSocket settings itself).
- RESTART / QUIT from VR: never restart SteamVR (or the game).
- Switches show the real state of your ship (gear up/down, lights on/off), read from the game.
- Hold-to-confirm for buttons that must not fire by accident (EJECT, EXIT SEAT, RECENTER).
- Main hand: the right hand presses when it is at the panel; the left one when the right is away
  (changeable).
- **SET** page and a tab in the SteamVR dashboard: opacity, size, tilt, height, distance, reset position,
  hold time, main hand, click sound,
  lock position, start with SteamVR.
- One window: the panel works with your finger or the controller laser and steps aside while the SteamVR
  dashboard is open (its HandDeck tab has show/hide, recenter and settings for when hands aren't tracked).
- Laser-only option: the panel as HandDeck's SteamVR dashboard tab, pinned with SteamVR's *Float in World*.
- Move the panel by its handle: pinch it, hold it with a fingertip, or hold it with the laser.
- *Controllers off after*: sets SteamVR's controller timeout, so a controller you put down switches off and
  only your hands are tracked.

## How it talks to the game

Only through Star Citizen's official **Game Telemetry** interface on your own PC (127.0.0.1), the same one
CIG's StarDeck uses (in the game: Options › Comms, FOIP, VR & Head Tracking › Game Telemetry and
Game Telemetry Actions = Yes). An action is sent **only when you press a button**; nothing happens by itself.
Combat actions are not available through the interface.

## Install

Download `HandDeck-Setup-<version>.exe` from [Releases](https://github.com/Shogy-hr/HandDeck/releases) or
[shogy-hr.com/handdeck](https://shogy-hr.com/handdeck). It installs for the current Windows user (no administrator
rights), with Python and all packages inside, and has an uninstaller (Windows Settings › Apps). HandDeck runs with
`HandDeck.exe`, a few lines of C that do what Python's own pythonw.exe does ([installer/launcher](installer/launcher)),
so Windows names it HandDeck, not Python. The setup is built
from this repository by GitHub Actions ([setup.yml](.github/workflows/setup.yml), [installer/](installer)); the
SHA-256 of each setup is published with it. Updates: SET › CHECK FOR UPDATES in VR (tap twice to install), or right-click the HandDeck icon next to the clock.

Code signing policy: see [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md).

## Support HandDeck - Buy Me a Coffee

HandDeck is free, with every feature for everyone. If you'd like to support its development:
[buymeacoffee.com/shogy_hr](https://buymeacoffee.com/shogy_hr) (also in the Start menu after installing).
Donations are voluntary and go to ShoGy-HR, the maker of HandDeck. Roberts Space Industries / Cloud Imperium
neither collect nor endorse them. Donors get nothing extra: no early access, no priority support.

## Data and privacy

Telemetry stays on your PC. HandDeck Mobile (off until you switch it on) serves the panel to your home network
only, to a phone that typed the code. Internet use: the update check (at start, every 15 minutes and when you open SET HandDeck downloads
`https://shogy-hr.com/handdeck/version.json`; SET › UPDATES = OFF turns it off) and, for blueprints, the mission
table `https://shogy-hr.com/handdeck/contracts.json`. Nothing is sent (the site sees the IP address and the
HandDeck version). For blueprints HandDeck reads only the "Received Blueprint" lines and mission ids from the
game's own logs on your PC. Details: [installer/PRIVACY.txt](installer/PRIVACY.txt).
HandDeck keeps a log, `HandDeck_log.txt`, in its folder.

## Hand tracking

Valve's Steam Frame has no bare-hand tracking of its own yet. `SC-HANDDECK-SETUP.bat` installs
[UmeFrame](https://github.com/Minty245/UmeFrame) (MIT, by Minty and Lumince) with UmeFrame's own installer;
it builds Meta's public UmeTrack model on your PC (CC BY-NC 4.0, non-commercial). Without it, HandDeck works
with the Frame controllers' finger tracking. Recommended for bare hands: the **Arcturus Vision Camera** on the
Frame's front port (an add-on made by Arcturus Vision, not by HandDeck or Valve); in our tests hand tracking worked
better with it on. HandDeck works without it too.

## Running from source

Windows 10/11, SteamVR. Put the wheels listed in `HandDeck/wheels/README.txt` in that folder and start
`SC-HANDDECK.bat` (first start downloads the Python 3.12 embeddable package from python.org).
`SC-HANDDECK-DEMO.bat` runs with a pretend game.

## Licence

HandDeck's code: [GPL-3.0](LICENSE). The telemetry protocol definitions are Cloud Imperium Games' and are
used under the Star Citizen Developer Terms and Licence (`HandDeck/LICENSE-CIG-Developer-Terms.txt`); those
terms also apply to anyone using the game's telemetry, including forks (free, non-commercial, unofficial).
Third-party packages: `HandDeck/THIRD-PARTY.txt`.

Star Citizen®, Squadron 42®, Roberts Space Industries® and Cloud Imperium® are trademarks of Cloud Imperium
Rights LLC.

Made by [ShoGy-HR](https://shogy-hr.com).
