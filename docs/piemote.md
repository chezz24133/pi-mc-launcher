# Make your own emotes

An emote is one small text file that ends in `.piemote`. It lists poses, and when each one is reached. Pi Client moves your player smoothly from one to the next. You need nothing but a text editor, or the [emote window of the launcher](#with-the-launcher-without-writing).

![The example of this guide, in eight moments](piemote-my-emote.png)

- [Your first one, in five minutes](#your-first-one-in-five-minutes)
- [With the launcher, without writing](#with-the-launcher-without-writing)
- [The file](#the-file)
- [Frames](#frames)
- [What each number does](#what-each-number-does)
- [Adding a sound](#adding-a-sound)
- [What others see and hear](#what-others-see-and-hear)
- [Tips](#tips)
- [When it doesn't work](#when-it-doesnt-work)

## Your first one, in five minutes

1. In the game or on the title screen, press **B**, then **Add emote**.
2. Press **Example**. Pi Client puts `my-emote.piemote` into the folder `my-emotes` of your game, opens that folder, and shows your player doing it.
3. Open the file with any text editor: Text Editor, Notepad, VS Code. If double-clicking doesn't work, right-click it and choose *Open with*.
4. Change a number and save. The preview in the game follows by itself, and if something is wrong it says what and where.
5. Add a sound if you like, then press **Add**. Your emote is now under **Added** in the emote menu. Right-click it to put it on a number key.

If you already have a `.piemote` file, press **Choose a .piemote file**, or drag it onto the window.

## With the launcher, without writing

![The emote window of the launcher](piemote-window.png)

On the launcher's **Play** page, press **Open** next to **Emotes**. The window shows your player doing the emote, and you can change everything with sliders:

- **Look:** drag the player to turn it, and scroll to get closer. Space plays and pauses.
- **Frames** are the diamonds under the player. Click anywhere on the line to go to that moment, and drag a diamond to give its frame another time.
- **Change a pose:** open a part of the body on the right and move a slider. Between two frames, that makes a new frame there. The blue mark next to a part means that this frame sets it, and a click on it takes the part out again.
- **Mirror** swaps left and right, and **Shape…** next to the fingers makes a fist, a thumbs up and others.
- **Sound:** choose any sound or video file, and where in it to start.
- **Add to Game** puts the emote into the profile that is chosen in the launcher, also while the game runs. Open the emote menu with **B**, and it is under **Added**. Emotes that are already in the game are listed on the left, where you can change or delete them.
- **Save** makes a `.piemote` file that you can pass on or edit by hand. The sound isn't in it. Notes in a file get lost, so the launcher saves a file with notes under a new name.

Everything below explains the numbers, for this window as well as for the file.

## The file

This is the whole example:

```js
{
  // Everything after two slashes is a note for people. The game skips it.
  "format": 1,
  "name": "My Emote",
  "author": "you",
  "loop": true,    // goes on until you move. false: plays once
  "length": 2,     // seconds for one round

  "frames": [
    // The right arm is up at the side, and you look a little to the left
    { "time": 0.0, "right_arm": [0, 165], "left_arm": [0, 20], "head": [0, 20], "hips": 1, "up": 0 },

    // The hand goes out, back in, and out again: a wave
    { "time": 0.5, "right_arm": [0, 120] },
    { "time": 1.0, "right_arm": [0, 165], "head": [0, -20], "hips": -1, "up": 0 },

    // And a small hop
    { "time": 1.5, "right_arm": [0, 120], "up": 4 }

    // After the last frame, a loop moves back to the first one by itself
  ]
}
```

It is JSON, with notes allowed. Words go in quotes, and there is a comma between two things but none after the last.

| Word | Needed | What it is |
|---|---|---|
| `name` | yes | What the button says, up to 20 letters |
| `frames` | yes | The poses, in the order of their times. Up to 20,000 |
| `length` | no | How many seconds one round takes, 0.1 at least and as many as you like. Without it, the time of the last frame |
| `loop` | no | `true`: goes on until you move. `false` or left out: plays once |
| `author` | no | Who made it, up to 32 letters |
| `sound_start` | no | Where in the sound file to begin, in seconds. For the best part of a song |
| `sound_length` | no | How many seconds of the sound to use. Without it, all of it |
| `comment` | no | Anything you like |
| `format` | no | `1`. Later versions of Pi Client may know a `2` |

## Frames

A frame is one pose: a `time` in seconds, and the parts of the body that should be somewhere at that time.

```js
{ "time": 0.5, "right_arm": [0, 120], "head": 20 }
```

- **Only name what matters.** A part that a frame doesn't mention just keeps going from the last frame that named it to the next one that does.
- **A part that no frame names** hangs down the way it does when you stand still.
- **In a loop**, every part moves from its last frame back to its first. For a part that should rest until the end, name it once more at the `length`.
- **`ease`** says how the parts of this frame get there:

| `ease` | How it looks |
|---|---|
| `"smooth"` | Starts and stops softly. This is what you get without `ease` |
| `"linear"` | The same speed all the way. For spins and robots |
| `"jump"` | Waits, then is there at once |

## What each number does

Turns are in degrees: 90 is a quarter turn, 180 a half one. Distances are in pixels of a skin: 16 are one block, and a player is 32 tall. *Left* and *right* are those of the player, not yours when you look at them.

![A player for each of the examples below, seen from the front](piemote-numbers.png)

| Part | Numbers | Examples |
|---|---|---|
| `right_arm`, `left_arm` | raised to the front, out to the side, turned in across the chest | `90` points forward, `180` is straight up, `[0, 90]` points to the side, `-40` goes back |
| `right_leg`, `left_leg` | kicked to the front, out to the side | `60` is a kick, `[0, 40]` a step to the side, `90` for both sits down |
| `right_elbow`, `left_elbow` | how far the forearm is bent | `90` is a right angle, `0` straight. 150 at most |
| `right_knee`, `left_knee` | how far the lower leg is bent back | `90` with the leg at `90` sits on a chair. 150 at most |
| `right_fingers`, `left_fingers` | thumb, index, middle, ring and little finger, and the angle between them | `0` is a flat hand, `88` a fist. 100 at most |
| `body` | bent forward, turned to the left, bent to the left | `40` is a bow |
| `head` | down, turned to the left, tipped to the left | `30` looks down, `[0, 45]` looks left. It also follows the body |
| `hips` | moved to the left, moved to the front, in pixels | `4` and `-4` in turns is a sway. The feet stay where they are. 10 at most |
| `up` | off the ground, in pixels | `16` is a jump one block high. 48 at most |
| `spin` | the whole player turns to the left | `360` is once around |
| `flip` | tumbles forward, tumbles to the left, height of the point it turns around | `-360` is a backflip, `-90` lies on the back |

- Leave out numbers at the end and they are 0: `"head": 30` is the same as `"head": [30, 0, 0]`.
- Numbers below 0 go the other way: `"head": [0, -45]` looks right.
- The third number of `flip` is 12, the hips, if you leave it out.
- Your feet stay on the ground by themselves when you bend or spread your legs.

**An arm up in the air:** use the second number to raise it at the side, `[0, 180]`, and the first to raise it in front, `[180]`. Once an arm is up in front, the second number swings it the other way, toward the head. So for waving, go from `[0, 165]` to `[0, 120]`, as in the example.

**Elbows:** the forearm bends to the front, so with `"right_arm": 90` it goes up. The third number of the arm turns it around, which decides where the forearm goes:

| Pose | Numbers |
|---|---|
| Flexing, fist up | `"right_arm": [0, 90, -90], "right_elbow": 100` |
| The same, fist down | `"right_arm": [0, 90, 90], "right_elbow": 100` |
| Hand on the belly, or crossed arms with both | `"right_arm": [20, 5, 65], "right_elbow": 85` |
| Hand at the face | `"right_arm": [80, 0, 35], "right_elbow": 75` |
| Running | `"right_arm": 50, "right_elbow": 85`, then `"right_arm": -50` |

**Knees:** to crouch with the feet on the ground, bend each knee twice as far as its leg: `"right_leg": 45, "right_knee": 90`, and the same on the left.

**Fingers:** one number bends all five. In a list, each finger has its own:

| Hand | Numbers |
|---|---|
| Open, fingers spread | `[-20, 0, 0, 0, 0, 13]` |
| Fist | `88` |
| Pointing | `[75, 0, 88, 88, 88]` |
| Peace | `[90, 0, 0, 90, 90, 18]` |
| Thumbs up | `[-40, 90, 90, 90, 90]` |
| Rock on | `[85, 0, 90, 90, 0, 8]` |

![Six hands](piemote-hands.png)

The palm of a hanging arm faces the body, and its thumb points forward. So the thumb is up when the arm points forward, and the palm faces forward for `"right_arm": [0, 90, -90], "right_elbow": 90`, as you would wave. A hand that holds something always grips it. Without these words, the fingers are a little bent, as they are when you don't think of them.

**Spins and flips in a loop:** 0 and 360 look the same, so let one end at 360 and start over at 0 with `"jump"`:

```js
{ "time": 0, "ease": "jump", "spin": 0 },
{ "time": 2, "ease": "linear", "spin": 360 }
```

with `"length": 2`.

## Adding a sound

In **Add emote**, press **Choose a sound** and pick any file with sound in it: MP3, OGG, WAV, FLAC, M4A, Opus, and also videos. The launcher turns it into what the game needs, so you don't have to convert anything. Your file is only read, never changed.

- It can be as long as you like, also a whole song or an hour. To use only a part, set `sound_start` and `sound_length` in the `.piemote` file:

  ```js
  "sound_start": 42.5,
  "sound_length": 8,
  ```

- The sound begins with the emote and ends with it. **For a whole song, use `"loop": true`**: the moves go around until you move, and the song plays on over them. Without `loop`, it stops with the moves.
- In a loop the sound starts over when it is at its end, so it fits best if it is as long as one round, or two, or four.
- A minute of sound takes about 1 MB, on your disk and on the way to others.
- To stay on the beat: 120 beats a minute are 0.5 seconds for each beat, 100 are 0.6. That is 60 divided by the beats.
- Very loud sounds are turned down. How loud you hear them is set by *Jukebox/Note Blocks* in Minecraft's sound settings, and **Emote music** in the Pi Client menu turns them off.
- It needs PiMC Launcher to start the game. With the .deb on Linux, MP3 and some others need `gstreamer1.0-libav` and `gstreamer1.0-plugins-good`, which `apt` installs along with it.

Only share sounds that you may share. Others hear them.

## What others see and hear

Players with Pi Client and Friends on, on the same Minecraft server or in your party, see your emote and hear its sound, as with the built-in ones. They don't have to add it.

For that, your game sends the emote with its sound through the friends server, but only when someone near needs it. The moves come first and the sound plays while the rest of it is still on its way. The server never writes it to a disk. It keeps short ones in memory for a while, and passes long ones on without keeping them. Players with a version before 1.29 only see and hear those with up to 30 seconds of sound. The `name` and `author` in the file go along, so don't put anything private there. Your file names stay with you.

If you don't want to see or hear what others made, turn off **Emotes others added** in the Pi Client menu under *Client*.

To give an emote to a friend, send them the `.piemote` file and the sound.

## Tips

- Start with two or three frames, then add more where it looks dull.
- Real movement overlaps. Let the head or an arm arrive a tenth of a second after the body.
- Let the body go down a little before a jump, and bend the knees when it lands.
- Hardly anybody keeps their arms straight. Even 20 degrees in the elbows look more alive.
- For a dance, make the second half the mirror image of the first: swap `right_` and `left_`, and turn the signs of what goes to the left or right.
- Two more to learn from: [robot.piemote](examples/robot.piemote) uses `"linear"`, elbows and rests, and [backflip.piemote](examples/backflip.piemote) bends its knees and ends by itself. Open one on GitHub and press the download button.

## When it doesn't work

| What it says | What to do |
|---|---|
| A comma, quote or bracket is wrong near line 9 | Look at that line and the one above it. Most often a comma is missing at the end of the line above |
| Frame 3: there is no "rightarm" | The names have to be exactly as in the table: `right_arm` |
| Frame 3: its time has to be later than that of the one before | Sort the frames by time. Two can't have the same one |
| The last frame is after the "length" | Make the `length` bigger |
| There is no sound in this file that this computer can play | Try another file, or install `gstreamer1.0-libav` |
| No window to choose files here | Drag the file onto the game's window. On Linux, `zenity` or a desktop portal provides that window |

**Others don't see it:** they need Pi Client from launcher 1.28 or newer with Friends on, and *Emotes others added* switched on. For emotes with elbows, knees or fingers they need 1.29.

**Where they are kept:** what you add is copied to `config/pi-client-emotes` in the game folder of that profile. Changing your `.piemote` file later doesn't change the added one; add it again and delete the old one with its **x** under **Added**.
