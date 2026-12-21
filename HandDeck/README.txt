HandDeck - Star Citizen finger panel for SteamVR (ShoGy-HR)
=========================================================

Unofficial fan project. Not made, endorsed or supported by Cloud Imperium Games or Roberts Space Industries.
Free and non-commercial. Version 0.1 (beta).

WHAT IT DOES
A panel of buttons floats in your cockpit in VR. Touch a button with your index finger (Steam Frame hand
tracking, or finger tracking on the controllers) and HandDeck sends that action to Star Citizen: landing gear,
lights, VTOL, decoupled, cruise, power, quantum drive, NAV/SCM, doors, ATC, ping, hail and more.
Switches show the real state of the ship (gear up/down, lights on/off ...). The page changes by itself:
PILOT when you sit in the pilot seat, SHIP in a crew/gunner seat, FOOT when you walk. Red-edged buttons
(eject, exit seat) and RECENTER must be held for 1.5 s.

HOW IT TALKS TO THE GAME
Only through the game's official telemetry interface on your own PC (127.0.0.1:2942), the same one CIG's
StarDeck uses. In the game: Options > Comms, FOIP, VR & Head Tracking > Game Telemetry = Yes and
Game Telemetry Actions = Yes. HandDeck reads the telemetry passphrase from your game profile (or from
config.ini). It never presses anything by itself: an action is sent only when you touch a button.
Combat actions are not available through the interface; fly and fight with your HOTAS as usual.

DATA
Telemetry stays on your PC. HandDeck sends nothing to the internet (the first start downloads Python from
python.org). It writes a log, HandDeck_log.txt, in this folder.

HAND TRACKING (bare hands)
Valve's Steam Frame has no bare-hand tracking of its own. SC-HANDDECK-SETUP.bat installs UmeFrame
(free, MIT, github.com/Minty245/UmeFrame - an independent community project by Minty and Lumince) on the Frame
and this PC with UmeFrame's own installer. Before it: on the Frame, Settings > System > Enable Developer Mode,
and Settings > Developer > Set User Password. Without it, HandDeck works with the Frame controllers'
finger tracking (point your index finger off the controller).
A hand seen by hand tracking always wins over a controller lying on the desk.

MAIN HAND
The right hand is the main hand: when it is at the panel, only it presses (gold fingertip dot). The left hand
presses when the right one is away from the panel (fainter blue dot). Change it in config.ini, [hands]
primary_hand = right / left / both.

START
Start SteamVR, then double-click SC-HANDDECK.bat (SC-HANDDECK-DEMO.bat works without the game).

ONE WINDOW
The HandDeck panel is the only window: press its buttons with your finger, or with the controller laser (or
the Frame's side button). While the SteamVR dashboard is open the panel steps aside; HandDeck's tab in the
dashboard has SHOW/HIDE, RECENTER, RESET POSITION and all settings, for when your hands aren't tracked.

Option for laser only (no hands): WINDOW = STEAMVR TAB in SET (window = steamvr in config.ini), restart
HandDeck. The panel is then HandDeck's tab in the SteamVR dashboard: pin it with SteamVR's "Float in World",
move and size it like any SteamVR window, and press it with the laser.

CONTROLLERS OFF AFTER (SET)
Changes SteamVR's own "Turn off controllers after" time: put a controller down and it switches off, so only
your hands are tracked; pick it up and switch it on when you need it. Whether a controller really switches
off is up to its driver.

PAGES
PILOT, SHIP, WORK (MINE / SALVAGE / SCAN), FOOT, SOCIAL (34 emotes), INFO and MY (your own). They switch by themselves with your seat
and job (pilot, crew, mining, salvage, scanning, on foot), like CIG's StarDeck. The headset key next to SET is
RECENTER (hold it).

INFO PAGE
Gauges and lights like StarDeck on a Stream Deck +: health, oxygen, breath, radiation, HIT / PROX / MISL,
hydrogen fuel, boost, shields, hull, quantum (ETA and distance), your name and CrimeStat, location and mission.
Display only: nothing on it sends anything to the game.

YOUR OWN KEYS
https://shogy-hr.com/handdeck/editor/ - put any of the game's telemetry actions on any key (label, icon,
hold to confirm), or fill the empty MY page. Download layout.json, put it in this HandDeck folder (next to
config.ini) and RESTART HANDDECK.

PANEL ON YOUR ARM (like a smartwatch)
SET > PANEL ON: LEFT ARM or RIGHT ARM. Raise that hand in front of you and turn it as if you look at a watch:
the panel shows above the wrist, between your eyes and the hand, and the other hand presses it. Lower the
hand or turn it away and the panel hides. Grab its handle and move it: it comes off the arm and stays where you
put it. RECENTER (the headset key) puts it back on the arm.

THEMES
SET > THEME: HandDeck, Military, Navy, Pirate, Alien, Argo, ArcCorp, Crusader, Hurston, microTech, Greycat
(colours only; the company ones follow the Strata armour editions).

REC (OBS RECORDING)
A REC button (red dot) in the SteamVR dashboard bar opens HandDeck's REC page: one big button starts OBS
recording, the same button stops it (with a timer). HandDeck reads OBS's WebSocket settings itself; if they are
off, turn on OBS > Tools > WebSocket Server Settings > Enable WebSocket server. OBS must be running.

FINGER REACH (SET)
If the yellow dot sits short of your real fingertip (hand tracking often does), raise FINGER REACH until the dot
is on your fingertip.

RESTART / QUIT
On the last SET page and in the dashboard tab (tap twice). HandDeck never needs SteamVR (or the game) restarted.
SC-HANDDECK.bat first closes any older HandDeck that is still running (also one stuck in the background), and
SC-HANDDECK-STOP.bat closes every HandDeck; SteamVR and the game keep running.

SETTINGS IN VR
SET tab on the panel: opacity, size, tilt, height, distance, reset position, hold time, main hand, click
sound, lock position, start with SteamVR.
The same settings are in HandDeck's tab of the SteamVR dashboard (laser pointer), with SHOW/HIDE PANEL and
RECENTER PANEL and RESET POSITION (back to the start place). Every change is saved in config.ini straight away.

MOVING THE PANEL
Grab the dotted handle at the top of the panel: pinch it (thumb and index together) and move your hand, then
open your fingers to put it down. Or hold the handle with a fingertip until the bar fills, move, and keep your
finger still for a second to put it down. With the laser: hold the trigger on the handle until the bar fills,
move the controller, let go. The new place is saved: RECENTER brings the panel back to that place in front of you, RESET POSITION to
the start place. HEIGHT and DISTANCE in SET or the dashboard move it without your hands.

START WITH STEAMVR
Turn it on in SET or in the dashboard tab: SteamVR then starts HandDeck by itself (no window; the log is
still HandDeck_log.txt) and the panel shows only while Star Citizen is running.
Settings (panel position, size, press depth, main hand): HandDeck\config.ini, created on the first start.
Clicking into the black HandDeck window no longer pauses it.

LIMITS (preview)
Hand tracking quality depends on the headset and the light. The panel is drawn on top of the game.
Pages: pilot, ship, on foot. Copilot/turret/FPS/mining pages come later.

Support and privacy questions: https://github.com/Shogy-hr/HandDeck/issues (ShoGy-HR, https://shogy-hr.com/handdeck/)
Uses CIG's telemetry protocol definitions under the Star Citizen Developer Terms and Licence.
