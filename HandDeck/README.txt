HandDeck - Star Citizen finger panel for SteamVR, the desktop and your phone (ShoGy-HR)
=====================================================================================

Unofficial fan project. Not made, endorsed or supported by Cloud Imperium Games or Roberts Space Industries.
Free and non-commercial. HandDeck 1.0. Tested with the Steam Frame and a Meta Quest through Virtual Desktop; other
SteamVR headsets should work through SteamVR, but they haven't been tested yet.

WHAT IT DOES
A panel of buttons floats in your cockpit in VR. Touch a button with your index finger (Steam Frame hand
tracking, or finger tracking on the controllers) and HandDeck sends that action to Star Citizen: landing gear,
lights, VTOL, decoupled, cruise, power, quantum drive, NAV/SCM, doors, ATC, ping, hail and more.
Switches show the real state of the ship (gear up/down, lights on/off ...). The page changes by itself:
PILOT when you sit in the pilot seat, SHIP in a crew/gunner seat, FOOT when you walk. Red-edged buttons
(eject, exit seat) and RECENTER must be held for 1.5 s.
Without VR the same panel is on your screen, over the game or in a window, and on a phone or tablet (see WITHOUT
VR: THE PANEL ON THE DESKTOP and PHONE OR TABLET).

PAGES AND THE < > ARROWS
The tab row shows a group of pages at a time, between an orange < and > (with 1/2, 2/2 ... under them). The arrows
only change which tabs the row shows; the page changes when you tap a tab, or when the game switches it (then the
row goes to the group with that page by itself). It works the same in the HandDeck layout and every Stream Deck
layout. Standard order: flying (PILOT), on foot (FOOT / SELF) and BLUEPRINTS first, then the rest, MEMORY last (once
it shows, see MEMORY).
Your own order and groups: config.ini [pages], hd_order (HandDeck layout) and sd_order (Stream Deck layouts), for
example hd_order = PILOT, FOOT, BLUEPRINTS | SHIP, WORK, SOCIAL | INFO, MY, MEMORY ("|" starts the next group; a page
you leave out is hidden). Later the web editor will do this too.

HOW IT TALKS TO THE GAME
Only through the game's official telemetry interface on your own PC (127.0.0.1:2942), the same one CIG's
StarDeck uses. In the game: Options > Comms, FOIP, VR & Head Tracking > Game Telemetry = Yes and
Game Telemetry Actions = Yes. HandDeck reads the telemetry passphrase from your game profile (or from
config.ini). It never presses anything by itself: an action is sent only when you touch a button.
Combat actions are not available through the interface; fly and fight with your HOTAS as usual.

SUPPORT HANDDECK - BUY ME A COFFEE
HandDeck is free, with every feature for everyone. If you'd like to support its development:
https://buymeacoffee.com/shogy_hr (with the setup also in the Start menu). Donations are voluntary and go to
ShoGy-HR, the maker of HandDeck. Roberts Space Industries / Cloud Imperium neither collect nor endorse them.
Donors get nothing extra: no early access, no priority support.

DATA AND PRIVACY
Telemetry stays on your PC. The only thing HandDeck does on the internet is the update check: at start, every
15 minutes and when you open SET it downloads one small file, shogy-hr.com/handdeck/version.json (the site sees your IP address and the
HandDeck version, nothing else is sent). SET > UPDATES = OFF turns it off. For BLUEPRINTS it also downloads the
mission table once (shogy-hr.com/handdeck/contracts.json) and reads the game's own log files on your PC (Game.log
and logbackups): only the "Received Blueprint" lines and the id of the mission you take. Nothing from them leaves
your PC. CUSTOMIZE HANDDECK's window is served by HandDeck to this PC only (127.0.0.1). It writes a log,
HandDeck_log.txt, in this folder, and BLACK BOX files (the last 2 minutes of tracking, see BLACK BOX) in its blackbox
folder: they stay on your PC unless you send one.
OVERLAY KEY and HAT NAVIGATION: HandDeck only reads the keys, mouse buttons and stick buttons you set (all of them
only for the few seconds while you set one); it never sends a key or a click to the game or anywhere else.
PHONE / TABLET (off by default): HandDeck then serves the panel picture in your home network only (private addresses,
nothing from the internet), and only to a phone that has the secret code from the QR code. It sends the picture and
takes where you touch, nothing else.
STREAM DECK PLUGINS you add are their makers' programs: what they do on the internet is theirs (an OBS plugin talks
to OBS, a weather plugin to its weather service). HandDeck gives them no game data: they get only their own keys'
presses and settings. HandDeck talks to them on this PC only (127.0.0.1). For a JavaScript plugin HandDeck downloads
Node.js once from nodejs.org. Full note: PRIVACY.txt (in the setup) or github.com/Shogy-hr/HandDeck.

HAND TRACKING (bare hands)
Valve's Steam Frame has no bare-hand tracking of its own. SC-HANDDECK-SETUP.bat installs UmeFrame
(free, MIT, github.com/Minty245/UmeFrame - an independent community project by Minty and Lumince) on the Frame
and this PC with UmeFrame's own installer. Before it: on the Frame, Settings > System > Enable Developer Mode,
and Settings > Developer > Set User Password. Without it, HandDeck works with the Frame controllers'
finger tracking (point your index finger off the controller).
A hand seen by hand tracking always wins over a controller lying on the desk.
Recommended for bare hands: the Arcturus Vision Camera on the Frame's front port (an add-on made by Arcturus Vision,
not by HandDeck or Valve); in our tests hand tracking worked better with it on. HandDeck works without it too.

MAIN HAND
The right hand is the main hand: when it is at the panel, only it presses (gold fingertip dot). The left hand
presses when the right one is away from the panel (fainter blue dot). Change it in config.ini, [hands]
primary_hand = right / left / both.

INSTALL AND START
Setup: run HandDeck-Setup.exe. It installs for your Windows user only (no administrator rights), with Python and
everything else inside, so nothing is downloaded at the first start. Start menu: HandDeck, HandDeck demo (no game
needed), Stop HandDeck, the HandDeck folder (settings and log), Support HandDeck - Buy Me a Coffee and Uninstall.
Start SteamVR, then HandDeck: it runs without a window. Started without SteamVR, it runs on the desktop (see
WITHOUT VR) and switches to VR by itself when SteamVR starts. Its icon sits next to the clock: hover for what it is
doing; right-click for Restart HandDeck, Stop HandDeck, Open HandDeck folder, Customize HandDeck ..., Import Stream
Deck profile ..., Show the panel on the desktop, Connect a phone or tablet ..., Save the last 2 minutes for a bug
report (BLACK BOX), Check for updates (or Install x.y.z) and Support HandDeck - Buy Me a Coffee.
Windows may show "Windows protected your PC" for a new program from a small project: More info > Run anyway.
Zip instead of the setup: double-click SC-HANDDECK.bat (SC-HANDDECK-DEMO.bat works without the game). Its window
closes after the start; HandDeck then runs without a window too, with the icon next to the clock. Its desktop
shortcut is called "SC HandDeck (zip)", so it never takes the place of the setup's "SC HandDeck".

UPDATES (SET page 17)
The panel's header shows the version you run ("current version 0.9.11" under LINKED). When a new one is out, an
orange NEW x.y.z / UPDATE badge sits left of LINKED: tap it and SET opens on CHECK FOR UPDATES.
CHECK FOR UPDATES: tap to check now. It shows UP TO DATE, or INSTALL x.y.z when a new HandDeck is out (a message
on the panel and at the tray icon tells you once).
Tap it twice: HandDeck downloads the new setup, checks it (SHA-256), installs it and starts again by itself.
SteamVR and the game keep running. Nothing is ever installed without your taps. A HandDeck from the zip offers
INSTALL x.y.z (SETUP): it downloads and checks the setup the same way and opens it with its pages, so you move
from the zip to the installed HandDeck (the tray menu has "Install HandDeck x (setup)" too). UPDATES = OFF: no
checking at all.

WITHOUT VR: THE PANEL ON THE DESKTOP
Start HandDeck without SteamVR (Start menu or the SC HandDeck shortcut) and it runs on the desktop: the same panel,
pages, themes, Stream Deck layouts, alerts with their voices, updates and CUSTOMIZE HANDDECK, only without the VR
parts (SET leaves those out and shows the desktop settings first). HandDeck never starts SteamVR by itself; when
you start SteamVR, HandDeck switches to VR by itself (SteamVR and the game keep running). When SteamVR closes,
HandDeck goes back to the desktop (one that SteamVR started, with START WITH STEAMVR, closes with it).
DESKTOP PANEL (SET, config.ini [desktop] panel):
  OVER THE GAME  the panel over the game, shown and hidden with the OVERLAY KEY (it shows once at the start, so you
                 see where it is)
  WINDOW         always there: on a second screen, or a touch screen (touch it like the panel in VR)
  OFF
Either way the panel never takes the focus from the game: clicking or touching it doesn't stop your flight input.
Star Citizen must run in Borderless or Windowed mode (Graphics > Window Mode): nothing can be shown over a game in
exclusive Fullscreen. Click a key to press it; hold the red-edged keys as in VR. Drag the top bar to move the
panel; the mouse wheel over it makes it bigger or smaller (or SET > DESKTOP SIZE). RESET POSITION puts it back.
Over the game: hold F (Star Citizen's interaction key, so the game shows the mouse pointer) and use the mouse on the
panel: click keys, turn the wheel to make it bigger or smaller. MOUSE 4 (the OVERLAY KEY) hides it again.
While you fly, Star Citizen keeps the mouse for itself, so a click may only reach the panel while the game shows a
mouse pointer (interaction mode, mobiGlas, menus). Then use HAT NAVIGATION, a touch screen or a phone.

OVERLAY KEY (SET)
What shows and hides the panel over the game. MOUSE 4 at first. Set your own: SET > OVERLAY KEY >, then press it: a
key, a mouse button, a button or a hat direction of a joystick, HOTAS, HOSAS or gamepad, or up to four of them held
together (Ctrl + Shift + Alt + right click, a modifier button + a stick button ...). ESC cancels; < puts MOUSE 4
back. The left mouse button alone can't be used (every click would open the panel). OVERLAY KEY MODE: PRESS (once to
open, once to close) or HOLD TO SHOW. If the same input is in your own Star Citizen binds (actionmaps.xml, only read),
HandDeck says so: the game also gets that key, so pick one the game doesn't use.
The overlay key works while Star Citizen is in front (in a browser MOUSE 4 is BACK, so it doesn't open the panel
there). The panel over the game goes away when you switch to another program and comes back when you switch back to
the game. The tray icon's "Show the panel on the desktop" shows it anywhere.

HAT NAVIGATION (SET)
Keys pressed without the mouse, hands on the sticks: a hat moves a gold frame over the keys, a button presses the
key it is on (hold it for red-edged keys). On the desktop panel while it is shown, and on the VR panel too. Set it:
SET > HAT NAVIGATION >, push the hat up once (its four directions are taken together; or four buttons in turn),
then press the button that presses keys. < turns it off. The game still sees that hat and button too: use ones it
doesn't use.

PHONE OR TABLET
Tap the phone key at the right end of the tab row (next to the gear), or SET > PHONE / TABLET: ON, or right-click
HandDeck's icon > Connect a phone or tablet ...: HandDeck shows a QR code. Scan it with the phone's camera (on the
same Wi-Fi as the PC) and the panel opens in the phone's browser, no app needed and nothing to type (the code is in
the QR code); the QR code closes by itself when the phone is connected. The same picture as on the panel, live, touch
a key to press it, hold the red-edged ones. The phone's screen stays on while the panel is open. The two round
buttons beside the panel: FULL SCREEN (on an iPhone: add the page to the home screen instead), and TURN, a quarter
turn each tap, so the panel can lie sideways (bigger) while the phone stays upright; the phone remembers it. Add the
page to the phone's home screen to open it straight away next time. Windows asks once whether HandDeck may use the
network (in the portable copy it says Python): allow it on private networks. SET > SHOW PHONE CODE shows the code again; NEW PHONE CODE (hold) makes a new
one and every phone must scan again. The phone gets in only with that code, and only in your home network.

ONE WINDOW
The HandDeck panel is the only window: press its buttons with your finger, or with the controller laser (or
the Frame's side button). While the SteamVR dashboard is open the panel steps aside; HandDeck's tab in the
dashboard has SHOW/HIDE, RECENTER, RESET POSITION and all settings, for when your hands aren't tracked.

Option for laser only (no hands): WINDOW = STEAMVR TAB in SET (window = steamvr in config.ini), restart
HandDeck. The panel is then HandDeck's tab in the SteamVR dashboard: pin it with SteamVR's "Float in World",
move and size it like any SteamVR window, and press it with the laser.
The < > keys of WINDOW and START WITH STEAMVR have a red edge and say HOLD: hold them (like EXIT SEAT), so a stray tap can't switch it. To get the
panel back, open HandDeck's tab in the SteamVR dashboard, set WINDOW back and RESTART HANDDECK.

CONTROLLERS OFF AFTER (SET)
Changes SteamVR's own "Turn off controllers after" time: put a controller down and it switches off, so only
your hands are tracked; pick it up and switch it on when you need it. Whether a controller really switches
off is up to its driver.

PAGES
PILOT, SHIP, WORK (MINE / SALVAGE / SCAN), FOOT, SOCIAL (34 emotes), INFO and MY (your own). They switch by themselves with your seat
and job (pilot, crew, mining, salvage, scanning, on foot), like CIG's StarDeck. RECENTER is the key with
the headset next to the gear (hold it); the gear at the end of the row is SET.

INFO PAGE
Gauges and lights like StarDeck on a Stream Deck +: health, oxygen, breath, radiation, HIT / PROX / MISL,
hydrogen fuel, boost, shields, hull, quantum (ETA and distance), and dial panels for you (name, CrimeStat),
where you are, your mission and the flight instruments (tap a panel for its next view). Display only: nothing on
it sends anything to the game. Change it in the editor like any other page.

YOUR OWN KEYS
https://shogy-hr.com/handdeck/editor/ - a virtual HandDeck: drag cards with any of the game's telemetry actions,
gauges, warning lights and dial panels onto the keys (also on INFO and the empty MY page). Download layout.json,
put it in this HandDeck folder (next to config.ini) and RESTART HANDDECK. Easier on this PC: CUSTOMIZE HANDDECK.

CUSTOMIZE HANDDECK (tray icon)
Right-click the HandDeck icon next to the clock > Customize HandDeck ...: the same key editor opens in a window of
its own (Microsoft Edge without its bar, else your browser), served by HandDeck to this PC only (127.0.0.1 with a
random key in the window's address; nothing goes on the internet). HandDeck's 4 x 4 pages or the shape of any
Stream Deck (Deck at the top), drag cards onto keys, rename keys, open your own Stream Deck profile. Then:
  SAVE TO HANDDECK      the panel in VR changes to it at once (no restart): your HandDeck pages become layout.json,
                        a Stream Deck shape deck.json (SET: LAYOUT and STREAM DECK follow).
  SAVE AS NEW PROFILE   the same, as a profile of its own. Your profiles (HandDeck\profiles) are listed there: OPEN
                        one to change it, USE it, or delete it (what the panel shows stays).
  YOUR PICTURE          tap a key, then + YOUR PICTURE under Icon: a PNG or JPG of your own (1 MB at most) becomes
                        the key's picture, in its own colours (HandDeck\icons, made 144 px at most). Use pictures
                        you may use; HandDeck draws them only on your panel.
  ICON PACKS            under Icon, pick an icon pack: the Stream Deck app's packs on this PC (free or bought on
                        Elgato Marketplace) show up by themselves, and PLUGINS & ICONS adds a .streamDeckIconPack
                        file. PNG, JPG, SVG and animated GIF / WEBP icons (they move on the panel). HandDeck only
                        reads the packs on this PC; each pack's licence (LICENCE there) says how you may use it.
  + NEW PAGE            a page of your own (up to 12 in HandDeck's 4 x 4 pages): PAGE NAME gives its tab a name
                        (up to 10 letters), < > move its tab, DELETE PAGE removes it (Undo brings it back). Your
                        pages come after MY on the tab bar (the arrows at its ends page through the tabs); a PAGES
                        card opens one from a key. In a Stream Deck shape it adds a page to that deck (40 at most).
The window opens with what HandDeck shows now. Undo / Redo, Default page and Empty page work as on the website.
SETTINGS (the second tab at the top): the same settings as SET on the panel, in pages (Panel, Place in VR, Hands &
touch, Alerts, Voice & sound, Desktop & phone, App), each with a line on what it does. A change works at once, as on
the panel, and is saved in config.ini. Settings marked VR can be changed without VR too: they are used when SteamVR
starts. START WITH STEAMVR and CONTROLLERS OFF AFTER change only while SteamVR runs; OVERLAY KEY and HAT NAVIGATION
are learned on the panel (SET), the window shows them. RESTART, QUIT and CHECK FOR UPDATES stay on the panel and the
icon.

STREAM DECK PLUGINS (CUSTOMIZE HANDDECK > PLUGINS & ICONS)
HandDeck runs Stream Deck plugins the way the Stream Deck app does, so their keys work on the panel, the desktop
panel and the phone: OBS and streaming plugins, a counter, a timer, whatever the plugin does. Add one:
  USE IN HANDDECK   a plugin your Stream Deck app has (HandDeck copies it; the app's own copy stays as it is)
  ADD A PLUGIN FILE a .streamDeckPlugin file (the plugin's download)
First tick "I understand" there: plugins are other people's programs. HandDeck runs a plugin on this PC, passes
your own presses to it and shows what it sends back (pictures, titles, the OK and alert marks). HandDeck never
presses a plugin's key by itself, and nothing a plugin shows makes HandDeck do anything. What a plugin does is up
to its maker and to you: a plugin that presses keys or runs macros in Star Citizen for you may be against the
game's rules (HandDeck marks plugins that look like it). Add only plugins you trust.
Then on KEYS: Cards > PLUGINS, drag one onto a key, set it up in the plugin's own settings below the key (its
settings page, as in the Stream Deck app), give it a title or an icon if you like, and SAVE TO HANDDECK. A Stream
Deck profile you open (or MY STREAM DECK) brings its plugin keys along, with their settings, when HandDeck has
those plugins; without them they show greyed out, with their picture, and keep their settings: they work as soon
as you add the plugin. When your Stream Deck app has the plugins of such grey keys, KEYS says so above the keys:
tick the ones you want (plugins that look like they press keys start unticked) and USE THESE PLUGINS IN HANDDECK
adds them in one go.
Plugins in JavaScript (most of today's) run on Node.js: HandDeck fetches Node.js 24 once from nodejs.org (about
34 MB, HandDeck\runtime), checks it by its SHA-256 and only then uses it. Plugins that are a Windows program run
as they are; older web-page plugins run in Microsoft Edge with no window (from HandDeck, on this PC only). Dials
(Stream Deck +) and Mac-only plugins don't run in HandDeck: the list says so.
A plugin starts when one of your keys uses it and stops with HandDeck. Its keys say STARTING, PLUGIN STOPPED or
PLUGIN NOT ADDED when they can't work; RESTART on the list starts it again. Each plugin's output:
HandDeck\plugins\logs. Your plugins: HandDeck\plugins; each key's settings: plugins\settings.json, kept apart from
your layouts (a layout you share as a link or download from the editor never carries a plugin's settings).

STREAM DECK LAYOUT (SET > LAYOUT: STREAM DECK)
HandDeck takes the shape and pages of a Stream Deck: + (8 keys and the touch strip with 4 dial panels), XL,
MK.2, Mini, Neo, + XL, Galleon or Mobile. Gauges, lights and dial panels look like StarDeck's; tap a dial panel
for its next view (PILOT / LAW / SEAT, LOC / QT, MSN / OBJ, the flight instruments, GAME). Display keys never
send anything to the game. SET > STREAM DECK says where the pages come from:
  MY STREAM DECK  your own Stream Deck on this PC: HandDeck reads the Stream Deck app's profile (the one with
                  StarDeck keys, or [streamdeck] profile = its name) and follows every change you make there.
                  StarDeck's keys work; keys of other plugins work when HandDeck has that plugin (STREAM
                  DECK PLUGINS), else they show greyed out.
  DECK.JSON       a deck.json in this folder, made in the editor (pick Deck at the top, or open your own
                  exported .streamDeckProfile there and change it as you like), or imported at the tray icon:
                  right-click > Import Stream Deck profile ... and pick a .streamDeckProfile (in the Stream Deck
                  app: the profile's menu > Export) or a deck.json. HandDeck reads only that file, saves it as
                  deck.json and shows it at once (LAYOUT: STREAM DECK, STREAM DECK: DECK.JSON). StarDeck's keys
                  work, and keys of plugins HandDeck has; keyboard shortcuts and keys of other plugins show
                  greyed out.
  STANDARD ...    StarDeck's own pages for that Stream Deck model
The Stream Deck app's own keys that work in HandDeck too:
  OPEN            opens a program, a file, a folder or a shortcut on this PC (the same command, its arguments
                  too). The first time a key opens something HandDeck asks: hold the key (the panel says which file
                  runs). After that it opens at once; the ones you confirmed are in HandDeck\opened.json.
  WEBSITE         opens the page in your browser (or, "access in background", sends the request without one:
                  that needs a hold the first time too).
  MULTI ACTION    its steps one after another, as the Stream Deck app runs them: plugin actions (when HandDeck
                  has their plugins) and waits. A MULTI ACTION SWITCH runs one list, the next press the other,
                  and shows the picture of the one it runs next. A Multi Action with a key press (Hotkey, Text)
                  or a game action stays greyed out: HandDeck never presses keys, and never sends game actions as
                  a macro (CIG's rules).
Keyboard shortcuts (Hotkey, Text), Switch Profile and the plugins' dials (Stream Deck +) stay greyed out.
The pictures you put on your Stream Deck's keys come along with MY STREAM DECK, an imported profile or one opened
in CUSTOMIZE HANDDECK: HandDeck keeps them in its own icon pack "My Stream Deck keys" (HandDeck\iconpacks), so the
same key shows the same picture on HandDeck. They stay on your PC.

PANEL ON YOUR ARM
SET > PANEL ON (page 2): the left key puts the panel on your LEFT ARM, the right key on your RIGHT ARM (the
chosen one is lit); the middle shows where the panel is now: IN FRONT, LEFT ARM or RIGHT ARM.
SEAT / ON FOOT (page 2): AUTO (the default) puts the panel in front of you when you sit down in a seat and onto
the arm with the watch when you get up (the game says which; only on a change, so what you choose in PANEL ON in
between stays until the next one). MANUAL leaves it where PANEL ON puts it. On an arm: raise that hand in front of you and turn it as if you look at a watch:
the panel shows centred over the watch on your wrist (its lower edge at least arm_gap_cm = 5 cm above it, higher
if needed so the hand stays below it), as far from your eyes as the hand. Once it shows it stays while you look
its way or work on it, and hides when you lower the arm or look away, so it doesn't pop up when you reach for a
glass. The other hand presses it. On the arm the panel is smaller than in front of you (SIZE still changes it).
ARM PANEL below it only shows what PANEL ON means: ON HAND (the hologram on your wrist) or OPENS IN FRONT.
Close your other hand into a fist on the panel to grab it and take it off the arm: from that moment it is IN FRONT
(PANEL ON shows it, and the panel quickly grows to its in-front size); it follows your hand and stays where you
open the hand. The watch stays on that arm. To put it back on
the arm: carry it to the watch (the watch lights up and says ATTACH) and open your hand there, or tap the watch,
or press LEFT ARM / RIGHT ARM. A panel that is in front of you also goes onto the arm with the watch this way.

THE WATCH (SET > ON THE WRIST)
You always wear a HandDeck watch in your theme's colour: on the arm that carries the panel, or with PANEL ON =
IN FRONT on the arm the panel came off, else on your left wrist (on the right one if MAIN HAND is LEFT); with
ON THE WRIST: BAND it is the band instead. It shows the time, and LINKED while the panel
sits on the arm or DECK OUT while it is somewhere else. Tap the watch with your other hand (a fingertip, or any
finger or knuckle of it, on the watch face) to bring the panel back: onto the arm it came off, or in front of you. ON THE WRIST: BAND swaps the watch for a slim glowing band (no text; it
glows less while the panel is away). BEAM: the light from the watch up to the panel's lower corners, OFF / 25 / 50 / 75 / 100 %.
The watch needs finger tracking on that hand. If it shows on the palm side, set watch_flip = 1 in config.ini.

SET PAGES
RESTART HANDDECK and QUIT HANDDECK (with WINDOW) are always on the last SET page: from the first page, < BACK
takes you straight there.

THEMES
SET > THEME: HandDeck, Military, Navy, Pirate, Alien, Argo, ArcCorp, Crusader, Hurston, microTech, Greycat
(colours only; the company ones follow the Strata armour editions).

REC (OBS RECORDING)
A REC button (red dot) in the SteamVR dashboard bar opens HandDeck's REC page: one big button starts OBS
recording, the same button stops it (with a timer). HandDeck reads OBS's WebSocket settings itself; if they are
off, turn on OBS > Tools > WebSocket Server Settings > Enable WebSocket server. OBS must be running.

TWO-FINGER LASER (SET)
Point your index and middle finger together, ring and little finger in, like a finger gun: a laser comes out of
the two fingertips. The thumb is the hammer: lift it UP to cock (the laser gets brighter), aim, then bring it
down onto the side of your index finger to click; keep it down on a red-edged key to hold it. The aim is held
while the thumb comes down, so the click lands where you aimed. Lift the thumb again for the next click.
Fine-tune in config.ini [hands]: thumb_up_cm, thumb_down_cm, thumb_release_cm. While you only use bare hands, SteamVR's own laser stays off the panel, so no laser
hangs from your hand all the time; pick up a controller and its laser works again. Needs finger data (UMEFRAME
FINGERS).

UMEFRAME FINGERS (SET)
While a game has the focus, SteamVR gives HandDeck almost no finger data, so the dot follows your hand, not your
finger. With this on (the default) HandDeck takes the finger data straight from UmeFrame's driver on this PC: it sets
debug_skeleton = 1 in %LOCALAPPDATA%\FrameHandTracking\driver.txt (UmeFrame reads it live, no SteamVR restart) and
listens on 127.0.0.1:27873. Turning it off sets it back to 0, if HandDeck was the one that turned it on.
Calibrate the finger again after turning it on. Its < > keys must be held (like EXIT SEAT), so a stray tap can't
switch it; turning it off shows FINGER DATA OFF on the panel.

SHOW HANDS (SET page 7)
Star Citizen draws no hands in VR. With this on, HandDeck draws your bare hands in the game as an outline: a thin
bright line round each hand, faint glass inside, a fine line where one finger lies over another, fading out at the
wrist (in the spirit of a Quest's own hands, but HandDeck's own look). Each hand is one picture drawn from its bones
as your eyes see them, many times a second, standing where the hand is, so it looks solid. Good with a Meta Quest's
hand tracking, and for streaming or recording from the PC with OBS (OBS only sees what the PC draws). Only while
finger data comes in (while SteamVR's laser is on the panel there is none: then FINGER DOT ALWAYS still shows your
fingertip). No hand is drawn over a controller in your hand. The pictures go to SteamVR as DirectX textures; if that
can't be done on a PC (the log says so at the start, see SELF-CHECK), through files a few times a second. Off by
default: on the Steam Frame its own recorder (for example SFRecorder) already shows the Frame's hands.

CONTROLLERS WITHOUT HAND TRACKING
While you hold and move a controller, SteamVR's laser works on the panel (pull the trigger to press) and SteamVR draws
your controllers over the game. Put the controllers down and after about 3 s HandDeck turns the laser off (it stays on
while you point it at the panel, and for 4 s after): SteamVR stops drawing them (no controllers lying on the desk in
your cockpit) and the game gets the controllers' input again. Pick one up and it is all back at once.
The gold point a little in front of a controller presses the keys too. CALIBRATE FINGER with a controller in your
hand: put the front of the controller on each gold dot (where you want it to press) and hold it still for 1.5 s.
The watch sits on your wrist behind the controller while you hold it. With no watch to show (no hand tracking, no
controller in your hand) the ALERTS show in the panel's header instead, where the ship's name is.
VIRTUAL BELT: on foot the panel goes onto your arm; with nothing to hang it on (no hand tracking, no controller in
your hand) it sits at your waist instead, about 35 cm in front of you, tilted up to your eyes. Look down to see it;
it follows you and turns with you once you turn further than 40 degrees. Take a controller and it is back on the arm.
CONTROLLER GHOST (SET): OFF (default) / TIP ONLY / FULL. TIP ONLY: a thin gold line from the controller's front to
the gold point that presses. FULL: also a glowing outline of the controller (from SteamVR's own model of it), shown
only while SteamVR doesn't draw the controllers itself.

META QUEST (VIRTUAL DESKTOP)
With a Quest through Virtual Desktop your hands work like bare hands: touch the keys with a finger, the two-finger
laser, the watch on your wrist. SteamVR's laser stays off, so no controllers are drawn over the game. Pick the
controllers up and HandDeck notices it within a second: they work as controllers (laser, the gold point). Put them
down and your hands take over again. The panel says which for a moment: QUEST: HANDS or QUEST: CONTROLLER.
How it tells: Virtual Desktop draws a held controller's fingers from its buttons: the middle, ring and little finger
always have exactly the same value (the grip), the index finger sits at exactly 0 or on the trigger, and the
controller itself never stands quite still in your hand. A real hand's fingers move on their own. When the Quest
loses a hand for a moment, Virtual Desktop holds it frozen where it was: that stays a hand (no SteamVR laser). Until
HandDeck is sure a controller is in your hand it counts as a hand, and after the tracking drops (or freezes) for a
moment it decides again. While SteamVR's laser is on
the panel SteamVR keeps the finger data back, so a hand or controller at touch distance of the panel (15 cm) turns
it off. Where it is is taken from the hand's position, not from the fingers, and it stays "at the panel" at least
1.5 s, so the laser doesn't blink (0.9.17 could switch it several times a second). When both are hands again (the
controllers put down), the laser goes off at once.
If HandDeck ever shows a controller on your bare hand: move your fingers in front of you (or touch the panel) and it
is a hand again within half a second. SHOW HANDS (SET page 7) draws your hands in the game.
Virtual Desktop settings, in the headset:
  STREAMING  Forward tracking data to PC, and under it Emulate Index controllers (without it SteamVR gets hardly any
             finger data). Track controllers in PCVR games stays on. Restart SteamVR after changing them.
  INPUT      Hand tracking on.
and on the PC, Virtual Desktop Streamer > OPTIONS: OpenXR Runtime = SteamVR (with VDXR the game goes past SteamVR
and HandDeck can't show in it).
QUEST HANDS (SET page 7): AUTO (default) / HANDS / CONTROLLERS. AUTO tells hands from controllers by the finger data;
choose HANDS (your hands always, no laser from a controller) or CONTROLLERS if AUTO ever gets it wrong. Each switch
is written to HandDeck_log.txt with the numbers it went by.

ALERTS (SET pages 10 to 16)
Small warnings on the watch (or the band) and as sounds, so you don't have to look at the panel. They come from
what the game reports (radar altitude, vertical speed, gear, landed, coupled, doors, health, oxygen, hull, shields,
fuel, the warning lights, quantum drive); nothing is sent to the game. Each one is OFF, LIGHT (the watch shows it)
or LIGHT + VOICE (spoken; a tone for DOOR OPEN and LANDED):
  Near the ground, gear UP (flying), called out like in a fighter jet:
  ALTITUDE (amber): under 100 m over the ground and coming closer. A voice says "ALTITUDE, ALTITUDE", again every
    3 s while it lasts. Default: LIGHT + VOICE.
  PULL UP (red, blinks): the ground is less than 5 s away at the rate it comes closer (faster than 4 m/s). "PULL
    UP, PULL UP" without a pause while it lasts; it goes before ALTITUDE. Default: LIGHT + VOICE.
  "Coming closer" is sinking, or the ground rising under you while you fly level towards a hill (HandDeck watches
  the radar altitude fall, like a real terrain warning; a jump over a cliff or a building edge doesn't count). The
  game only gives the height straight below the ship, so a steep wall right in front of you can still come late.
  Both stay on 1.5 s after they end, so they don't flick between each other.
  While you fly lower than 150 m, HandDeck_log.txt gets a line a second (height, vertical speed, how fast the
  ground comes up, gear), to see afterwards why a warning came or not ([alerts] flight_log = 0 turns it off).
  GEAR CALLOUTS (ON / OFF, default ON): "GEAR GOING DOWN" / "GEAR GOING UP" when the gear starts to move.
  Gear DOWN or coming down (landing): no ALTITUDE and no PULL UP. Instead:
  LANDING BEEPS (ON / OFF, default ON): beeps from 30 m over the ground, faster the lower you get, a steady tone in
    the last metre; they stop when you touch down (LANDED). Only while you go down: quiet while you hover.
  MISSILE (red, blinks): the ship's incoming missile warning is on: "MISSILE, MISSILE". Default: LIGHT + VOICE.
  HULL CRITICAL / EJECT (red, blinks): the hull under 15 %: "HULL CRITICAL. EJECT, EJECT", again every 4 s.
    Default: LIGHT + VOICE.
  HITS (SHIELD SIDE): when a shield side drops (you are hit from there), that side of your view glows red (front =
    top, rear = bottom, left, right), the watch shows SHLD FRONT ..., and with GLOW + VOICE "SHIELDS FRONT". On
    foot the game gives no direction: the whole edge flashes when your health drops. Default: SIDE GLOW.
  HEALTH / HULL (red): your health under 40 % ("HEALTH LOW"), or the ship's hull under 35 % ("HULL DAMAGE").
  OXYGEN LOW (red, under 25 %), BINGO FUEL (amber: hydrogen under 15 % or quantum fuel under 10 %), OVERHEAT
    (amber: the power, thruster or cooler light on MAJOR), QUANTUM READY (green: ready again after its cooldown or
    switched on). Default: OFF.
  DECOUPLED (amber, "DECOUPLED", and "COUPLED" when it's back), DOOR OPEN (amber, only in the air), LANDED (green:
    the ship is really on the ground).
  NEW BLUEPRINT (green): you just received a blueprint: "BLUEPRINT RECEIVED" (see BLUEPRINTS).
  The flying alerts are for ships (not ground vehicles) and the pilot's seat.
EDGE GLOW (default OFF): a soft red glow round the edge of your view while a red alert is on.
VOICE (SET page 15): FEMALE or MALE (Windows' own voices, made once on your PC, so nothing is downloaded), or a voice
  of your own: a folder in HandDeck\voices with a wav file per line (VOICES_README.txt there says the names and how
  to record them); a line without a file keeps the Windows voice. RADIO EFFECT: the cockpit-radio sound (ON) or the
  voice as it is (OFF). On a Windows without a speech voice the warnings beep instead.
SOUNDS: TOGETHER (the default) plays sounds over each other with HandDeck's own little mixer (GEAR GOING DOWN is
  heard over PULL UP); ONE AT A TIME plays only the most important one, as before.
SOUND OUTPUT (Customize HandDeck > Settings > Voice & sound, only there): where HandDeck's voices, alert sounds and
  clicks play. WINDOWS DEFAULT follows Windows' default output; an output chosen by its name stays, even when Windows
  changes its default (if it isn't there, HandDeck plays on the default until it is back). TEST says "HandDeck sound
  check" where the sounds play now. In Windows' volume mixer HandDeck's sounds show as Python while they play.
VOLUME (Customize HandDeck > Settings > Voice & sound, only there): how loud HandDeck's voices, alert sounds and
  clicks are, 0 to 100 %; the game's own volume stays as it is.

FADE WHEN NOT LOOKING (SET page 4)
The panel comes and goes smoothly: on the arm it shows when you raise the arm towards your eyes and fades when you
lower it. The panel in front of you fades while you look away from it (more than about 40 degrees) and comes back
as soon as you look at it. It never fades while your finger or the laser is on it, and the watch with its alerts
never fades. OFF, LIGHT (to half, the default) or STRONG (almost gone). It goes by where your head points, so it
works on every headset.

CALIBRATE FINGER (SET)
Tap < or > on CALIBRATE FINGER: three gold dots come one after the other. Put your main hand's index fingertip on
each dot (where you see your fingertip) and hold it still until the ring is full. HandDeck then knows how far off
the tracked fingertip is from where you really touch, and corrects it from then on (finger_calibration.json in this
folder; calibrate again any time). It also fixes where the dot sits when the game holds back finger data and
HandDeck only knows the hand's position. Calibrate again after changing hand-tracking models.
PRESS TEST (step 4, can be skipped): after the three dots, press a gold key three times the way you normally press.
HandDeck sees how deep your finger goes and sets when a press counts and when it lets go (press_mm and release_mm
in config.ini [touch]): FINGER CALIBRATED - PRESS AT N mm. Tap SKIP to keep the old values.
CANCEL (bottom left, with a finger, the laser or the finger gun) stops it any time; it stops by itself after 60 s
(the key counts down). While it runs, nothing else on the panel reacts.
CALIBRATE AT START: ASK (the default) offers CALIBRATE FINGER? with START and LATER for 12 seconds the first time
the panel shows after the game links, once HandDeck is sure it sees a bare hand (controllers point with the laser
and need no calibration; a Quest's hand counts once HandDeck has told it from a controller); ALWAYS starts the
calibration then; OFF never asks.

A controller lying on the desk is ignored while you use bare hands (it hasn't moved for 4 s), so the dot no longer
jumps to it when hand tracking drops for a moment.

FINGER DOT AND FINGER REACH (SET)
FINGER DOT: OFF (the default), AT THE PANEL (a small dot where HandDeck sees your fingertip, near the panel) or
ALWAYS (a dot on each bare hand's fingertip wherever your hands are, also while SteamVR holds the finger data back:
gold on the main hand, faint on the other; with MAIN HAND = BOTH both gold). The dot is where a press counts: the
key is pressed when the dot reaches the panel.
FINGER REACH moves the dot (and with it where a press counts) along your index finger, from -3 to +8 cm (default
+3): hand tracking often puts the fingertip short of your real one, so raise it until the dot sits on your
fingertip; below 0 it goes back towards the hand, if the dot sits beyond your fingertip. It counts for a bare hand
that isn't calibrated (CALIBRATE FINGER measures it for you). The finger gun's aim point and the calibration dots
always show.

SELF-CHECK
A few seconds after the start HandDeck tries each way a picture goes to SteamVR (the panel, pictures through files,
the alert light, the hand pictures as DirectX textures) on a hidden test overlay, and writes what works to
HandDeck_log.txt ("self-check: 5 of 5 ok ..."). Only if something doesn't, the panel says SELF-CHECK: 1 PROBLEM (SEE
LOG). (0.9.17's alert light had been refused for days before anyone saw it.)

BLACK BOX
HandDeck keeps the last 2 minutes of tracking in memory: where the headset, the panel and your hands or
controllers are, how your fingers bend, and what HandDeck made of it (hand or controller, SteamVR's laser on or
off). No picture of the game, no sound, no names. It saves them to a file in the blackbox folder (in the HandDeck
folder) when something odd happens (SteamVR's laser switching 5 times in 2 s, a Quest hand changing between hand
and controller 5 times in 10 s; at most once in 5 minutes), or when you ask: tray icon > Save the last 2 minutes
for a bug report (the panel says SAVED). The newest 10 files are kept. Nothing is sent anywhere: if something went
wrong, send the newest file with your bug report (shogy-hr.com/handdeck/feedback). The test bench plays such a
file through HandDeck's own code again, so a problem from a game becomes a test that keeps it from coming back.

RESTART / QUIT
On the last SET page and in the dashboard tab (tap twice). HandDeck never needs SteamVR (or the game) restarted.
SC-HANDDECK.bat first closes any older HandDeck that is still running (also one stuck in the background), and
SC-HANDDECK-STOP.bat (or Stop HandDeck at the tray icon or in the Start menu) closes every HandDeck; SteamVR and the game keep running.
Only one HandDeck runs at a time: starting one closes the other (also between the setup and the zip version).

SETTINGS IN VR
SET tab on the panel: theme, layout (HandDeck or Stream Deck), Stream Deck pages, opacity, size, tilt, height,
distance, reset position, hold time (0.3 to 3 s), finger dot, main hand, click sound, lock position, start with SteamVR,
updates.
The same settings are in HandDeck's tab of the SteamVR dashboard (laser pointer), with SHOW/HIDE PANEL and
RECENTER PANEL and RESET POSITION (back to the start place). Every change is saved in config.ini straight away.

SIDE PAGES AND SIZE (pinch the edges, like a window)
With the panel in front of you (not on the arm): bring a fingertip to the panel's left or right edge or a corner
and gold handles show. Pinch one (thumb and index finger together on it) and pull:
  a side edge   pull it out and another page stands beside the panel (3 pages in all); the panel itself stays where
                it is. Push the edge back in and the page goes. Each side page has its own tab bar (PAGE 2, PAGE 3:
                tap its tabs to change the page it shows) and its keys work like the panel's.
  a corner      the panel gets bigger or smaller (the same as SET > SIZE), the opposite corner stays where it is.
Open your fingers to let go; HandDeck keeps it (config.ini [panel] side_left, side_right, width_m). Without hand
tracking: SET > SIDE PAGES (page 19 in VR) adds or takes away side pages on the right. On the arm the side pages wait and
come back when the panel is in front of you again.

MOVING THE PANEL
Close your hand into a fist on the panel (anywhere on it) and move your hand; open the hand to put it down.
Or hold a fingertip on the dotted handle at the top of the panel for half a second: it grabs and follows your finger
every way, also further away or closer.
While the panel moves its whole edge glows and it says MOVING: HOLD STILL TO PIN IT. Hold your hand (or the
controller) still for 2 seconds and it pins there - whichever way you moved it. A shaky hand or a short tracking
jump doesn't start the count again; only a real move (more than 4 cm for a quarter of a second) does. With a laser (a controller or the finger gun) shoot the top bar of the panel: the panel
hangs on the beam and swings with it; push your hand forward to send it further away (even far), pull it back to
bring it closer, and click (or shoot) again to pin it there. The new place is saved: RECENTER brings the panel back to that place in front of you, RESET POSITION to
the start place. HEIGHT and DISTANCE in SET or the dashboard move it without your hands, from where it is now, in 2 cm steps;
while you move the panel by hand they show its distance and height as it goes.

BLUEPRINTS (its own tab, and the MISSION panel)
The BLUEPRINTS tab (in the first group of tabs) opens the list. Tap the MISSION panel to switch it MSN > OBJ > BP. The BP view shows how many blueprints the mission you track can
give, how many you already have (OWNED) and which are NOT YET yours. Tap it again for the BLUEPRINTS list.
The list has three parts, each on pages of its own: THIS MISSION CAN GIVE (NOT YET first, then OWNED), RECENTLY
RECEIVED (the newest, one page) and EVERY PLAYER HAS THESE FROM THE START. The header says which part a page shows
and which page it is (PAGE 2 / 4). < BACK goes a page back and NEXT > a page on (dimmed on the first and the last
page); GO TO jumps to the next part (its key says which: RECENT, STARTERS, MISSION). The tab bar takes you out of
the list. SEE LIST on NEW BLUEPRINT opens it at RECENTLY RECEIVED.
When the game says "Received Blueprint", HandDeck shows NEW BLUEPRINT with its name for 20 s (SEE LIST / OK) and
plays a chime (ALERT: NEW BLUEPRINT in SET), even after the game's own message is gone.
HandDeck keeps its own list: at the first start it reads all your old game logs once (UPDATING BLUEPRINT
RECORDS - PLEASE STAND BY, with a bar), then only the new ones, and follows Game.log live. The list is saved per
game branch in this folder (blueprints_LIVE.json, blueprints_PTU.json); the Fabrication Kiosk on shogy-hr.com
can import it. EMPTY LIST (after a wipe) empties it: from then on only blueprints you receive count. Touch it and
it says what it does; hold it 3 s to empty the list. For 59 s the key says UNDO: tap it and the list is back as it
was (with anything the game gave you in between).
Which mission gives which blueprints comes from the game's files, in a table on shogy-hr.com that HandDeck
downloads and keeps for offline use. Blueprints received before your oldest saved log are not known. Ship parts are
listed by their shop name (the game's log puts an item code in front, like "SHLD -IND -3-B -"; HandDeck leaves it out).
The game doesn't write every blueprint into its log. If the list says NOT YET for one you have (the fabricator shows
it), hold its row (HOLD TIME, at least 1 s): it counts as yours, in the Fabrication Kiosk too. On the day you mark
it, it says OWNED (YOU); from the next day it looks like the rest (OWNED) and is under RECENTLY RECEIVED with the day
you marked it. Hold it again to take your mark off. When the game later says "Received Blueprint" for it, its word
replaces your mark. The other way round too: hold a row that says OWNED when you don't have it (the game's log or
every player's start says so): it says NOT YET (YOU) that day, then NOT YET, and the Fabrication Kiosk's import
leaves it out. Hold it again and it goes back; if the game gives it to you later, its word wins.
The blueprints every player has from the start count as yours (OWNED), as in the Fabrication Kiosk, and the list
ends with them (EVERY PLAYER HAS THESE FROM THE START). EMPTY LIST takes your marks off too.

MEMORY: a game of pairs for the quiet moments (hidden at first)
Tap the HandDeck logo (top left) three times: the MEMORY tab appears as the last one and opens. Three taps again hide
it (config.ini [pages] memory keeps which it is). Twelve cards, six pairs of pictures (HandDeck's own drawings: a planet, a rocket, a comet ...). Tap two cards: a pair
stays open (green, with a tick), two that differ turn red and close again after a second (or at once when you tap
the next card). The bottom row: NEW GAME, MOVES (with how many pairs you found), TIME and BEST (your best game:
fewest moves, then the fastest; kept in memory.json in this folder). The time starts with your first card and only
runs while the MEMORY page shows: go to another page and the game waits for you. While a game is under way, hold
NEW GAME (at least 1 s) to start again, so a slip doesn't end it. A pair plays a short chime, all pairs three notes
(with CLICK SOUND on). It works with the game running or not, and nothing of it goes to the game; a side page can't
show it.
Pictures of your own: put PNG, JPG, WEBP, GIF or BMP files into the memory folder in the HandDeck folder (HandDeck
makes it when MEMORY first opens; tray icon > Open HandDeck folder). Each game takes six of them, a new six every
game; with fewer than six, HandDeck's own pictures fill in. Tap NEW GAME to see new ones. A photo fills its card, a
picture with a transparent background is shown whole. They stay on your PC, and uninstalling HandDeck leaves them.

START WITH STEAMVR
Turn it on in SET or in the dashboard tab: SteamVR then starts HandDeck by itself (no window; the log is
still HandDeck_log.txt) and the panel shows only while Star Citizen is running.

START WITH WINDOWS
Off at first. Turn it on in SET, in CUSTOMIZE HANDDECK > SETTINGS > App or with a right-click on HandDeck's icon >
Start with Windows: HandDeck then starts quietly when you sign in to Windows (its icon next to the clock, no panel
until the overlay key) and waits for the game. It never starts SteamVR. It is one entry for your Windows user
(Settings > Apps > Startup lists it as HandDeck); turning it off, or uninstalling HandDeck, takes it away.
Settings (panel position, size, press depth, main hand): HandDeck\config.ini, created on the first start.
Clicking into the black HandDeck window no longer pauses it.

LIMITS
Hand tracking quality depends on the headset and the light. The panel is drawn on top of the game.
Without VR: the game must run in Borderless or Windowed mode for the panel over the game; in flight a mouse click
may not reach it (use HAT NAVIGATION, a touch screen or a phone).

Support and privacy questions: https://github.com/Shogy-hr/HandDeck/issues (ShoGy-HR, https://shogy-hr.com/handdeck/)
Uses CIG's telemetry protocol definitions under the Star Citizen Developer Terms and Licence.
