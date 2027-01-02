# PiMC Launcher

A lightweight Minecraft: Java Edition launcher for **Raspberry Pi, Linux PCs and Windows**. It has a native GTK4/Libadwaita interface on all of them. On Linux it falls back to a simpler Tkinter one if GTK4 isn't installed. No pip packages are needed.

## Features

**Playing**
- Vanilla, Fabric, Quilt, Forge, NeoForge and custom version JSONs, with separate folders for every profile.
- On ARM, the ARM builds of LWJGL are fetched automatically. Minecraft 1.13–1.18.2 is moved to LWJGL 3.2.3 where needed, the first release with ARM builds.
- The right Java is picked for each version, and Temurin is downloaded into the launcher's folder if you don't have it.
- On ARM, an optional x86 mode through box64 or FEX.
- Per-profile memory, window size, fullscreen, environment variables, wrapper command and JVM flags, with a tuner that suggests flags.
- **Repair** re-checks every file of a version and downloads damaged ones again.

**Mods and modpacks**
- Search, install and update mods from Modrinth (or CurseForge with an API key), including required dependencies.
- Browse and install Modrinth modpacks, import `.mrpack` files, and export a profile as `.mrpack`.
- Resource packs, shader packs, and the one-click Pi FPS Pack.
- A scanner that finds missing dependencies, duplicates, and mods made for another version or loader.

**Worlds**
- Back up, restore, import and open worlds, or jump straight into one (Minecraft 1.20 or newer).
- Browse screenshots.
- Snapshots of worlds and settings before each launch, with rollback. The state before a rollback is saved too.
- Backups on another drive: after each game, the worlds you played in are zipped and copied to a USB drive, a network folder, or anywhere [rclone](https://rclone.org) reaches (SFTP, SMB, cloud storage). Choose the place and how many copies to keep in the launcher's settings. If the drive isn't there, nothing is written and the launcher tells you.
- Your own scripts before and after a game, for every profile or only one. **Settings → Start and Stop Scripts** opens the folder, and the README.txt in it explains how.

**Servers and accounts**
- Server bookmarks and a server list with live status, including addresses that use SRV records.
- Sign in with Microsoft in the browser, offline accounts, Microsoft tokens, and import from Prism Launcher. Skin and cape preview and upload.

**Friends**
- See who is online, chat, make a party and join each other's worlds with one click. See [Friends](#friends).
- Mark places in the world for your party, show them pictures, and decide what each guest in your world may do.
- Public parties that anyone can join. When the leader joins a server or world, the party goes along.
- Your status on Discord, also with Legcord. See [Discord](#discord).
- 63 emotes with music, where elbows, knees and every finger bend, that other Pi Client players on your server see and hear. Add your own with any sound, see [Make your own emotes](#make-your-own-emotes).
- A title screen with you on it, in a 3D village or a place you captured in your world: grab your player, throw it around like a ragdoll with elbows, knees and loose fingers, dance, and your party stands next to you. Your faces talk and blink in calls.
- [A website](#website) to write to and call your friends from any browser, with your Discord account.
- Voice and video calls with friends, in the game and in the launcher: show your webcam, your game, a video, or what a camera in your world films, on screens you put anywhere.
- Play YouTube, videos, live streams and web radio on a screen in your world, with sound. Others with Pi Client watch along on the same screen, at the same moment.

**Music**
- Control what plays on your phone (through KDE Connect) or on your computer, in the launcher and in the game. See [Music](#music).

**Everything else**
- Console with search, and explanations for common crashes.
- Built-in updates: the launcher checks GitHub Releases at startup and can install a new version for you. Turn it off in Settings.
- Storage overview with clean-up, app-menu shortcuts for profiles, and trash instead of permanent deletion.

## Pi Client

Pi Client is a small mod that comes with the launcher. Turn on **Pi Client** in a Fabric profile for Minecraft 1.21.11, 26.3 or 26.4 and it is loaded when the game starts. Nothing is put in your mods folder, and turning the switch off removes it again.

In a world, open its menu with Right Shift (Right Ctrl if Meteor is installed) or with the button in the pause menu:

- **HUD:** FPS, coordinates, direction, ping, speed, clicks per second, clock, play time, memory, keystrokes, mouse buttons, armor and tool, potion effects, biome, day and time, the block you look at, a compass bar, a graph of your frame times, light level, Nether coordinates, item count, free slots, saturation, and how hot and fast the processor is (Linux). Drag each part where you want it and choose the size. Click **All worlds** to give the world or server you are in its own HUD and theme; everywhere else the usual ones come back.
- **Look:** twelve color themes for the menu and the HUD, your own crosshair, a colored outline around the block you look at, and bloom, a glow around bright things. Set how strong it is, how far it reaches and what glows. Bloom costs some FPS (20 to 35% on a Pi 5).
- **Client:** zoom (scroll to change how close), always sprint, looking all the way around past straight up and down, looking around without turning (hold Left Alt), a view that leans into curves, a far camera, ragdolls (press X to go limp, and everyone who dies falls over; others with Pi Client see it too), being knocked over for some seconds by explosions and hard falls (off by default, because you can't move meanwhile), big heads, paper players, full brightness, no fire overlay, no damage shake, hide boss bars, the scoreboard, the portal swirl or the pumpkin and frost overlay, the time in front of chat messages, a warning when your tool is about to break, a message with the place where you died, and a postcard of your death: a picture from outside with the cause, the biome, the place and the day, saved with your screenshots (off by default).
- **Places:** save where you are and find it again. Each place is marked in the world with its distance, and on the compass. You can rename, recolor, hide or delete them, and your last death is saved for you. Places are kept for each world and server in `config/pi-client-places.json` on your computer, and nobody else can see them.
- **Performance:** hide particles, weather, clouds, shadows, texture animations, and far mobs and chests, or slow the game down in the background. **Cool down when hot** switches bloom off and shortens the view while the processor is too hot or the memory is full, and takes it back afterwards. Pick single switches or a preset.
- **Tune:** shows what limits your FPS right now, measures it, and finds settings that help. See below.

Right-click any switch in the menu to give it a key, so you can turn it on and off while you play.

Apart from the sprint key and what you share through [Friends](#friends), it only changes what you see on your own screen. With **Look all around**, servers are told the usual angles that look the same way, and forward is where you look. Some servers don't allow full brightness, and a strict anti-cheat may not like looking upside down.

### Finding more FPS

The **Tune** tab doesn't guess. It switches a setting on and off in random order while it times the frames, keeps it only if the gain is clear, and otherwise puts it back.

- **Find the best** tries everything that could help, until your FPS goal is reached. Stand still in a typical place. It takes a few minutes, longer on a slow computer.
- **Mode:** *By hand* changes nothing on its own. *Suggest* tells you what to try when you are below your goal. *Automatic* tests changes while you play, and gives the last one back when there is plenty of room.
- **Undo tuning** puts back everything the tuner changed.
- **3D resolution** draws the world with fewer pixels and stretches it. The hand, HUD and menus stay sharp. It is off while Iris, Vivecraft or Distant Horizons is installed.
- **Benchmark** measures for 20 seconds and compares with your last run in the same place. Play for a minute first, because the first run after joining is often slower. In single player the camera turns around once.

Results are kept in `pi-client-report.txt` in the game folder. It lists your hardware, settings and mods, but no names or addresses.

What we measured on a Raspberry Pi 5 at 1280x720 with a render distance of 6 (your numbers will differ):

| Setting | 1.21.11 | 1.21.11 with Sodium and other mods | 26.4 with Sodium and other mods |
| --- | --- | --- | --- |
| 3D resolution 75% | 13 to 17 FPS | 33 to 39 FPS | 30 to 41 FPS |
| 3D resolution 50% (from 75%) | 16 to 20 FPS | not measured | 41 to 58 FPS |
| No shadows, no clouds, hide far mobs | no clear gain | no clear gain | no clear gain |
| No particles, still textures, hide far chests | not measured | no clear gain | no clear gain |

The graphics chip was the limit in all of these places, so fewer pixels helped most. Somewhere with many mobs or chests the other switches may still be worth it, which is why the tuner tests them where you stand.

Pi Client leaves chunk building, culling, lighting, memory and network to Sodium, Lithium, EntityCulling, FerriteCore, ScalableLux and Krypton. They do that well, and doing it twice would only cause trouble.

## Joining worlds and servers with mods

**Worlds of friends:** if a hosted world has mods that you lack, or has them in another version, Pi Client and the launcher tell you which ones before you join. **Get mods** in the game, or **Get Mods and Join** in the launcher, downloads them and starts Minecraft with them for that visit. Your mods folder stays as it is. Mods that only matter to the host, such as performance mods, are left out.

**Other servers:** when a Fabric server sends you away because of missing mods, Pi Client shows them with a **Get mods** button. One click gets them, restarts Minecraft with them and takes you back to the server. Without Pi Client, the launcher asks you if it is open. **Direct Jump** remembers what a server needed. The server only says what is missing, not which version, so you get the newest one for your Minecraft version, and some servers need an older one. Forge and NeoForge servers are not supported.

Minecraft can only load mods while it starts, which is why it has to restart.

Mods are programs, so the launcher never loads a file that a host or server sends. The host's game shares the names, versions and fingerprints of its mods with players who may join. The files come from [Modrinth](https://modrinth.com) and are checked. Mods that are not there are listed, and you have to get them yourself. Modrinth also has mods made by strangers: only join people you trust.

## System priority

**System Priority** in a profile sets how much of the computer Minecraft gets when other programs want it too. You can change it while you play, and the launcher shows what is in effect. It needs no administrator password.

| | Linux: processor share compared to another app | Linux: threads that draw and run your world | Windows |
| --- | --- | --- | --- |
| Low | 0.2× | normal | Below normal |
| Normal | the same | normal | Normal |
| High | 4× | nice -5 | Above normal |
| Highest | 20× | nice -11 | High |
| Hyper Drive | 20× | nice -20, the rest of the game -5 | High, and full speed |

On Linux the disk also serves the game earlier or later. This uses systemd and RealtimeKit; what your system lacks is skipped. It helps when something else is busy, such as a browser or a download. A game that has the computer to itself does not get faster. With **Low** the game stutters whenever other programs are busy.

Except with Low, the launcher also keeps the game out of swap if your computer has plenty of memory for it. A game that is partly in swap stands still again and again. If yours stutters, look for `Stutter:` in the game's log: once a minute it says how long the game waited for memory, for the processor and for Java to clean up (the first two on Linux only).

**Hyper Drive** (Linux) is Highest plus what only root can do: the processor and, where possible, the graphics chip stay at full speed, the game's threads go before everything else in it, and if memory runs out, other programs are closed first. Your desktop asks for your password each time a game starts with it. Without the password you get Highest. A small helper ([hyper.py](src/pi_mc_launcher/core/hyper.py)) runs as root while you play and puts everything back when the game ends, when you pick another level, or when the launcher closes. It does not overclock, and the Pi still protects itself from heat, but it gets warmer: use a cooler. The game itself never runs as root.

**Hyper Drive on Windows** needs no password. While you play, it switches to the High performance power plan (or the Best performance mode on laptops without that plan) and keeps Windows from slowing the game down to save power. Your own plan comes back when the game ends or the launcher closes. If the launcher is killed, the plan comes back the next time you open it.

**Fast Graphics Chip** (Windows) is for laptops with two graphics chips: Windows then gives Minecraft the faster one. It is the same setting as in Windows Settings > Display > Graphics.

**GameMode** asks [GameMode](https://github.com/FeralInteractive/gamemode) to run the processor at full speed while you play. The switch only shows if it is installed, and on some systems you have to be in the `gamemode` group.

## Music

You can control music, videos and podcasts without leaving the launcher or the game: cover, title, seek bar, previous, pause, next, volume and mute. On Linux it works with your phone if it is connected with [KDE Connect](https://kdeconnect.kde.org) (allow its media controls, and notification access on the phone), and with programs on your computer such as Spotify, VLC or a browser. For a phone you also see its battery. Shuffle and repeat appear for players that offer them, which phones don't.

- **In the launcher:** press the music note at the top of the window. It is colored while something plays.
- **In the game:** press J (comma if JourneyMap is installed), with [Pi Client](#pi-client). Space pauses, the left and right arrows skip, up, down and the mouse wheel change the volume, and M mutes. You can choose another key in the **Client** tab of the Pi Client menu.
- **While you play:** turn on **Music** in the **HUD** tab to see the song on your screen. **Move HUD…** puts it anywhere.

On Windows it shows what Windows shows above its own volume slider, such as Spotify, Media Player or a video in your browser. Windows offers no volume there, so that slider is missing.

If more than one player is open, the one that started last is shown; you can pick another. Cover pictures come from the player itself, from Windows, or from the web address it gives.

## Sign in with Microsoft

**Sign In With Microsoft** on the **Accounts** page opens Microsoft's own page in your browser. The launcher never sees your password. Microsoft only allows this for registered apps, so you need an app ID of your own, once:

1. Open [App registrations](https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade) and choose **New registration**.
2. Account types: **Personal Microsoft accounts only**. Redirect address: platform **Public client/native**, address `http://localhost`.
3. Copy the **Application (client) ID**. Ask Mojang to allow it for Minecraft with [this form](https://aka.ms/mce-reviewappid). Until they do, sign-in stops at the last step.
4. Enter the ID in the launcher.

Please don't use the ID of another launcher. It tells Microsoft and you that you are signing in to that app.

## Discord

While the launcher or a game it started is open, Discord shows it: whether you are in the launcher, the main menu, a world or a server, the Minecraft version, and for how long. It never shows which server. A public party appears with its size and an **Ask to Join** button. The button opens a web page, which opens PiMC Launcher and asks before joining.

This works with Discord on Linux and Windows, and with programs that listen the same way, such as Legcord and Vesktop. Nothing has to be set up. Minecraft's own entry stays away, because the launcher starts the game without the text that Discord looks for. To turn it all off, use **Discord Status** in the settings (the gear). Then Discord finds Minecraft by itself again.

**Overlay on Linux, also Raspberry Pi:** Discord's new app can draw its overlay over the game. Legcord and Vesktop have none. Open Discord before you press Play, and turn the overlay on in Discord's own settings. The launcher then starts the game so that Discord can find it and its window, through X11 if Discord uses that. With Pi Client, exclusive fullscreen then draws in the resolution you chose and stretches it over the screen, so the overlay fits at any resolution. Discord may show Minecraft as a second status; to avoid that, turn off **Discord Overlay** in the launcher's settings.

You don't see the button on your own status; Discord only shows it to others.

## Website

[chezz.party](https://chezz.party) is Friends in a browser: write to your friends, call them with your microphone, webcam or screen, and manage your party. Calls work with players in the game and in the launcher too.

1. Turn on **Friends** in the launcher and press **Link Discord** on that page. Your browser opens `auth.chezz.party`, where you agree at Discord.
2. Open [chezz.party](https://chezz.party) and press **Log in with Discord**. It stays logged in for 30 days on that device. Afterwards the address opens your dashboard directly.

The server gets your Discord ID and name, nothing else, and stores them with your Minecraft account. Your friends don't see your Discord name. Without a linked Minecraft account there is nothing to log in to, so everyone there is still a real player. **Unlink** in the launcher removes the link and logs out every browser. Chats are kept in the browser until you log out. A message arrives at whichever of your launcher, game and website is open; if none is, it waits for the first one.

## Friends

Friends is off until you turn it on, on the launcher's **Friends** page or with **Pi Friends** on the game's title screen and in the pause menu. You need a Microsoft account, and so does everyone you play with.

- **Friends and chat:** add someone by Minecraft name. Messages to a friend who is offline are kept for two weeks.
- **Party:** up to 8 players with their own chat. They can join each other's worlds without being friends.
- **Encryption:** messages to friends and your party, and the sound and pictures of calls, are encrypted from device to device. The friends server passes them on and can't read them. Above a chat you see **Encrypted** or **Not encrypted**; the second means that the other one has an older PiMC Launcher, without encryption. Press it in the launcher or the game, or **More** > **Compare codes** on the website, for a code with that friend. If both of you see the same numbers, nobody is in between. You are told when a friend gets a new device. Each computer and each browser has its own key, so a message that was sent before you used a device can't be read there.
- **Public party:** switch on **Public Party** on the **Friends** page, or in the game under pause menu > **Pi Friends** > **Party**, and choose how many can be in it. Everyone who uses Friends sees it and can join. Strangers in it can't call you, and only the leader's world opens to the party. Someone the leader removes can't come back without an invitation.
- **Following the leader:** when the leader's game joins a server or a world in Friends, the games of the others go there too after 6 seconds, unless they press **Stay here**. If your game isn't running, the launcher offers to start it. Everyone needs the same Minecraft version. Pi Client tells the friends server which server the leader is on, and the party sees it. That server sees your internet address, as always when you join one, so think about whom you follow. Turn it off with **Follow the leader** in the Party tab. A public party is never taken to addresses in a home network.
- **Party voice:** press **Party voice** on the title screen, **Voice** under **Pi Friends** > **Party**, or **Join** next to **Party Voice Chat** in the launcher and on the website. It stays open while the party lasts, also when only one is in it.
- **Host a world:** open a single-player world, then pause menu > **Pi Friends** > **Worlds** > **Host this world**. Friends and your party can join, up to 8 players in all. Guests can't use commands.
- **What guests may do:** in the same place, press the button next to a guest's name. A **Visitor** walks around and looks, but can't break, build, use or hit anything. A **Member** plays like in any other world, and that is what everyone is at first. An **Operator** can use commands too, so choose that only for people you trust. **New** decides whether the next ones start as members or visitors. Roles end when you stop hosting.
- **Clips:** turn on **Replay** in the Pi Client menu, and press I in a world to save the last 30 seconds as a video, without your chat and menus. Clips have no sound. They are WebM files in the folder `clips` of the profile. Until you press the key, the pictures are only in the memory of your computer. Press I again to see your clips and screenshots: **Party** shows one to your party, and **Link** copies a chezz.party address that anyone can open in a browser. A link ends after a day, when you press **End link**, when the server restarts, or when you share a sixth one. The page shows your Minecraft name.
- **Links:** while your world is open, **Copy link** in the Worlds tab of Friends copies an address that lets whoever opens it join, also if they are not your friend, until you close the world. Next to a modpack in the launcher, the copy button makes a link that installs it. Both open PiMC Launcher, which asks first.
- **Songs in the party:** turn on **Share what I hear** in the Pi Client menu, and your party sees the title of what plays on your phone or computer: in the title screen, in the launcher and in the music window (J). It is off until you turn it on, and nobody outside your party sees it. **Play on screen** in the music window puts your song, or that of someone in your party, on a screen in the world. The launcher looks it up on YouTube. If something plays there already, or on the screen of someone in your party close to you, the song waits in a queue of up to 20. The one who owns the screen can skip songs in the call window (N), and turn off **Party songs** to choose alone.
- **Party marks:** look at something and press Z. Your party sees a mark there with your name and the distance, also through walls and at the edge of the screen. Chests and monsters get their own mark, and pressing twice means danger. It goes away after 9 seconds. Only players of your party on the same Minecraft server see it. **Mark with middle click** in the Pi Client menu uses the mouse instead.
- **Show a picture:** press U and your party gets a picture of what you see, in the party chat under **Pi Friends** > **Chat**. Click the line there to open it, and **Save** keeps it with your screenshots.
- **Home network:** turn this on in the Worlds tab of Friends, and games in the same home find each other directly: hosted worlds, emotes and ragdolls. It works without a Friends account, without the server and, once the game is installed, without internet. Everyone in the same network can see your Minecraft name and the world you host, and can join it, so leave it off in a public Wi-Fi. Nobody proves who they are there. Chat, parties, calls and shared screens still need Friends. If worlds don't show up, a firewall or the "guest" mode of a Wi-Fi may be in the way.
- **Public:** while this switch is on, everyone who uses Friends sees your world and can join it. It is off each time you start hosting. You can kick or block guests.
- **Multiplayer screen:** worlds you can join are listed there too, below your saved servers.
- **Emotes:** press B in the game and pick one of 63 dances, tricks and moods, or press B and then a number for a favorite. Right-click an emote to add it to your favorites. Move to stop. The moves and the music are Pi Client's own. **Add emote** in that menu adds yours, see [Make your own emotes](#make-your-own-emotes).
- **Title screen:** your player and your party stand on it. Click one to make it hop, drag it to pick it up and throw it, and drag with the right button to turn it. The number keys start your favorite emotes, and the party sees them. **Singleplayer** and **Multiplayer** are at the bottom right, everything else is on the left. Buttons that other mods add, such as Mod Menu's, are listed there under **Mods**. For the usual title screen, turn off **Lobby title screen** in the Pi Client menu.
- **Loading screen:** Pi Client's own, with a turning logo, the last lines of the log and the memory. It keeps moving while the game loads on Minecraft 26.3 and 26.4; on 1.21.11 it can stop for a moment. For Mojang's, turn off **Loading screen** in the Pi Client menu. Until Minecraft has a window, the launcher shows one with what the game is doing. Turn that off with **Loading Window** in the profile's settings.
- **Loading animations:** 13 of them, such as a block that rolls along, one that is built from 27 pieces, or day and night passing over the logo. Choose one in the launcher's settings under *Loading Animation*, or in the game in the Pi Client menu under *Client*, *Loading screen…*. Both play a preview. They follow how far the game really is, and the launcher's window before the game shows the same one
- **Place:** behind the title screen is a 3D village. To see your own place there, stand in it, open the pause menu and press **Capture for title**. **Place** on the title screen switches between your places, the village and Minecraft's own picture, which is the fastest. Captured places stay on your computer, in `config/pi-client-places` in the game folder, unless you press **Share** next to one: then your party can take it from the party chat. The name of your world and the coordinates are not in it.
- **Group photo:** press **Photo** on the title screen. Drag to move the camera around your party, scroll to get closer, start an emote with a number key, and freeze everyone in the right moment. The picture has no buttons or names in it and is saved with your screenshots, as big as the window. **Share** shows it to your party.
- **Play here:** the world of the place loads behind the title screen, paused, already while the game starts. Press **Play here** and the menu fades, the camera flies into your eyes, and you are in that world, without a loading screen. Your party can join you there and appears next to you. If you captured the place in one of your own worlds, you are in that world, and if you had left it somewhere else, that spot is saved as the place **Where you left**. For places from servers, the village and captures from before 1.27.0, you get a mini world: a copy with only the captured blocks and nothing around them, in creative mode. Chests in it are empty at first. It is saved when you quit, and the next time you are back where you were. It is not in the list of worlds, and it is deleted together with its place. **Play here in a copy** in Pi Client's menu does the same for your own worlds, so that they stay as they are. It takes memory: turn off **World ready on title**, and the world only loads once you press the button.
- **Talking faces:** players blink, and during a call their mouth and eyebrows move while they talk. Pi Client looks for the eyes and mouth on the skin. If it is wrong or you want another look, press **Face** on the title screen or **My face** in a call and paint them yourself. **Brow height** moves the eyebrows up or down. Your friends and party see your face as you made it. The **+** buttons at the top keep up to six faces, so you can change between them. Turn it off with **Talking faces**.
- **Calls:** press N in the game and pick a friend or someone from your party, up to 8 in one call. Everyone starts with voice only. These buttons choose what the others see, and you can change it at any time:
  - **Webcam:** you. Needs Minecraft 26.3 or newer.
  - **My game:** what you see in the world, without your chat and menus.
  - **Camera:** what the camera in your world films. **Put camera** places it where you stand, and it films what you see right then.
  - **Video:** the video you play, with its sound.
  - **Put screen** puts a big screen on the wall or ground you look at. It shows the others in the call; a second screen shows the next player. Your camera and screens are gone when you leave the world.
  - Pictures come up to 20 times a second, and less often when many players show something at once. The camera in your world also needs a game that runs smoothly, because each of its pictures is drawn by your game.
  - While others can see you, **LIVE** is next to your name at the side of the screen. Turning off **Microphone** closes it. Use headphones, or the others hear themselves.
- **Tab list:** a π in front of a name means that player uses Pi Client with Friends on, or is in your home network with **Home network** on. This works on any server that uses real accounts. Turn it off with **Pi Client players** in the Pi Client menu; then nobody there sees you or your emotes either.
- **Join from the launcher:** **Join** starts the right profile and takes you into the world, or sends a game that is already running there. Everyone needs the same Minecraft version, and the same mods if they add blocks or items.

- **Stream to OBS:** press N, then **Stream**, and turn on **For OBS**. In OBS add a **Browser** source with the address that **Copy address** gives you, and the same size. If your OBS has no Browser source, add a **Media Source**, turn off **Local File** and use the address with `camera.mjpg` at the end. It shows the camera in your world, or what you see, without your chat and menus. Choose from 360p to 1080p, 4:3, upright or square, and 15 to 60 pictures a second. The window can have any shape, be fullscreen or minimized. Only programs on your computer can open the address, web pages can't. It is off until you turn it on, and off again when the game closes.
- **As a webcam (Linux, also Raspberry Pi):** **As a webcam** in the same place makes the camera a webcam called *Pi Client Camera*. For Discord, browsers and most other apps, first press **Set Up** next to **Game Camera as a Webcam** in the launcher's settings. That installs [v4l2loopback](https://github.com/v4l2loopback/v4l2loopback) and asks for your password. Without it, only apps that find cameras through PipeWire can see it, and not with the AppImage. On Windows, use the virtual camera of OBS.
- **Streaming light:** a red light with *LIVE* on the screen shows that OBS or your webcam gets your picture, a yellow one that nobody does yet. It is never in the stream. Move it or turn it off like the rest of the HUD.
- **Calls in the launcher:** press **Call** next to a friend on the **Friends** page. Friends in the game can call you there and the other way round. The buttons for the microphone and webcam are above the pictures. Your webcam is off until you turn it on.
- **Notifications:** the launcher tells you when a friend writes, calls, comes online, or sends a friend request or party invitation, and when a download is done. They appear on your desktop, on Windows also in the notification center, and you can answer calls and requests right there. Choose what you want in the settings (the gear) under **Notifications**.
- **In the background:** notifications need a running launcher. With **Keep Running in the Background** in the settings, closing the window only hides it. An icon in the top bar, or next to the clock on Windows, shows that it still runs, and its menu opens or quits it. Windows may put new icons behind the small arrow (^); drag it out to always see it. On desktops without such icons, open the launcher again to bring it back. **Start at Login** starts it hidden with your computer. To end it, press **Quit** in the settings or Ctrl+Q, or run it with `--quit`. Closing the window hangs up a call.
- **Videos on screens:** press N in the game, paste an address and press **Play**. It works with video files, live streams (HLS), web radio and many network cameras. It gets quieter as you walk away. During a call, **Video** shows it to the others too, wherever they are. This works without Friends as well.
  - For YouTube and other video sites, the launcher downloads [yt-dlp](https://github.com/yt-dlp/yt-dlp) from its makers when you first need it (3 MB), checks it, and keeps it up to date. Finding the video takes a few seconds. Private videos and those with an age limit don't work. Follow the rules of the site.
  - Your computer loads the address directly, so the site sees your internet address. The others in a call get the pictures through the friends server.
- **Watching together:** players with Pi Client and Friends on the same Minecraft server see each other's screens and cameras. The video on a screen plays for them too, at the same moment. Videos of friends, your party and players in your call start by themselves when you are near, if they are from YouTube, Twitch, Vimeo or SoundCloud. Anyone can make a site to find out internet addresses, so videos from elsewhere wait until you press N and then **Watch**, and the game names the site first. After that, the same site may start by itself until you close the game. Turn the question off with **Ask before links**. For a stranger's video, press N and then **Watch**: your computer loads an address that they chose, so that site sees your internet address. What someone shows from a call is only visible to those in the call. **Shared screens** in the Pi Client menu turns all of this off, for both directions.
  - The .deb needs GStreamer for videos and launcher calls. `apt` installs it along with the launcher: `gstreamer1.0-plugins-good`, `gstreamer1.0-plugins-bad` and `gstreamer1.0-libav`. The AppImage and the Windows app bring it along.

What others can see: friends see whether you are online, in the game or hosting. Pi Client players on the same Minecraft server see that you use it, your emotes, with the files and sounds of those you added, and your screens and camera with the address of the video you play. Don't play private links there, or turn off **Shared screens** first. For that, your game tells the friends server which players are on the server you are on. It keeps that list in memory only, and shows two players to each other only when both of their games list the other. Nobody sees your internet address, because all traffic goes through the server. An emote you added is sent through the server when someone near sees it. The server keeps it in memory for a while and never on its disk. The server checks your name with Mojang, the way Minecraft servers do, and never gets your login. It stores names, friends, blocks and unread messages. Messages and calls between current versions are end-to-end encrypted, but the server still sees who writes to or calls whom, and when. Somebody who steals the key from your computer could read messages they recorded earlier. The code of the website itself comes from the server, so there you trust whoever runs it; the launcher and the game don't have that weakness. Pictures, clips, places, marks and songs that you share with your party are not end-to-end encrypted. Pictures and places you share wait in the server's memory for half an hour at most, never on its disk, and only who was in your party then can open them. What you share by a link, and every clip for your party, waits there for a day at most, and anyone with the address can open it. Calls pass through the friends server, which never keeps sound or pictures. Only friends and your party can call you, nobody you blocked is ever in a call with you, and your webcam stays off until you choose it.

Hosting also opens the world to your home network, like Minecraft's own "Open to LAN". **Stop hosting** closes it again.

### Make your own emotes

The easiest way is in the launcher: press **Open** next to **Emotes** on the **Play** page. You see your player move, change poses with sliders, choose a sound, and press **Add to Game**.

![The emote window](docs/piemote-window.png)

An emote is a small text file that ends in `.piemote`, and you can also write one yourself. This one waves until you move:

```js
{
  "name": "My Wave",
  "loop": true,
  "length": 1,
  "frames": [
    { "time": 0.0, "right_arm": [0, 165], "head": [0, 15] },
    { "time": 0.5, "right_arm": [0, 120] }
  ]
}
```

1. Save it as `my-wave.piemote`.
2. In the game or on the title screen press **B**, then **Add emote**, and choose the file or drag it onto the window. Your player shows it at once, and follows when you change and save the file.
3. If you like, choose a sound. Any sound or video file works, and it can be as long as you like.
4. Press **Add**. It is now under **Added** in the emote menu, and other Pi Client players see and hear it.

![An emote in eight moments](docs/piemote-my-emote.png)

**[The full guide](docs/piemote.md)** explains every number with pictures, how to stay on the beat, and what to do when something is wrong. **How to make one** in the game opens it, and **Example** there gives you a file to start from. More to learn from are in [docs/examples](docs/examples).

### Running your own server

The launcher uses `wss://friends.chezz.net`. To run your own on Linux with Python 3.11 or newer:

```bash
server/install.sh
```

For the website, set `SITE`, `AUTH` and `DISCORD_APP` in front of that command to your own addresses and Discord application, add `https://your.auth.address/discord/callback` as a redirect in the Discord Developer Portal, and run `python3 ~/.local/share/pimc-friends/friends_server.py discord-secret` to enter the client secret.

It listens on `127.0.0.1:8790` and has to be reached through a [Cloudflare tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/): add a public hostname with the service `http://127.0.0.1:8790`. Then set `friends_server` in the launcher's `config.json` to `wss://your.hostname`. Players on different servers don't see each other. Ban someone with:

```bash
python3 ~/.local/share/pimc-friends/friends_server.py ban NAME
```

## Download

Get the latest version from the [Releases page](https://github.com/chezz24133/pi-mc-launcher/releases/latest).

| Your computer | File |
| --- | --- |
| Windows 10 or 11 (64-bit) | `PiMC-Launcher-*-windows-x86_64-setup.exe` |
| Linux on a PC (x86_64) | `PiMC-Launcher-*-x86_64.AppImage` |
| Raspberry Pi and other 64-bit ARM Linux | `PiMC-Launcher-*-aarch64.AppImage` |

- **Windows:** the installer needs no administrator password. There is also a `.zip` that runs without installing, but it can't update itself. The files aren't signed, so Windows may warn that the app is unknown.
- **AppImage:** nothing to install, and it also runs on older systems such as Debian 12 and Ubuntu 22.04. Make it executable (`chmod +x PiMC-Launcher-*.AppImage`), then open it.
- **.deb:** for PCs and Raspberry Pi with Debian 13, Ubuntu 24.04, Raspberry Pi OS (Trixie) or newer. Install it with `sudo apt install ./pimc-launcher_*_all.deb`.

Java is not included. The launcher uses the Java you have or downloads the right one.

## Run from source

On Debian, Ubuntu or Raspberry Pi OS, install these first:

```bash
sudo apt update
sudo apt install -y python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cryptography
```

For the Tkinter fallback, install `python3-tk` instead of the last four packages. The fallback has the basics: profiles, mods, versions, accounts and the console.

Then start it:

```bash
python3 launcher.py
```

Start a profile right away, by name or id:

```bash
python3 launcher.py --launch "My Profile"
```

The Pi Client mod is built separately. It needs JDK 25 and downloads Minecraft to compile against:

```bash
packaging/build_client.py
```

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| Ctrl+Enter | Play |
| Ctrl+1 to Ctrl+7 | Switch tab |
| Ctrl+, | Settings |
| F5 | Refresh |

## Data folder

Everything is stored in `~/.local/share/pi-mc-launcher`, or `%LOCALAPPDATA%\pi-mc-launcher` on Windows. Uninstalling the launcher keeps this folder. Set `PI_MC_DIR=/path/to/dir` to use another folder.

If `config.json` gets damaged, the launcher loads the last good copy (`config.json.bak`) and keeps the damaged file next to it.

## Tests

```bash
python3 -m unittest discover -s tests/unit
```

Where things are in `src/pi_mc_launcher`:

| Folder | What is in it |
| --- | --- |
| `core` | Settings, accounts, updates, the computer and its processes |
| `game` | Getting, starting and looking after Minecraft |
| `content` | Mods, packs, worlds, emotes and their copies |
| `social` | Friends, calls, their encryption, and Discord |
| `multimedia` | Sound, video, music and the webcam |
| `ui` | Everything with a window |

And in `tests`: `unit` needs nothing but Python, `games` plays real Minecraft, `screens` uses the launcher's windows and the website, `java` checks parts of the mod, and `helpers` stand in for Mojang, music players and the web.

## Releases

Every push to `main` that changes more than documentation is tested on GitHub's arm64, x86_64 and Windows machines, then published as a new release with all packages. Starting the workflow by hand also opens Minecraft on Windows and x86_64 Linux, and lets two games join and call each other through the friends server. To pick the version number, change `__version__` in `src/pi_mc_launcher/__init__.py`. If that version is already released, the build number is added (for example `1.2.0-15`).

To build the packages yourself, run `packaging/build_client.py` once, then `packaging/build-deb.sh` or `packaging/build-appimage.sh`. The Windows app is built with `packaging/build_windows.py` in an MSYS2 UCRT64 shell, and `packaging/windows/setup.iss` makes the installer.

Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft. 
