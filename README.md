<img src="assets/icon.svg" width="64" height="64" alt="">

# LICDJ: Let It Cook DJ

An AI DJ that mixes your own songs, live, like a very good human DJ. You pick what comes next, or you don't, and it never stops.

It knows every song bar by bar: where the beat is, when every word is sung, which section is the chorus, what can be looped. From that it builds real transitions: medleys where one singer takes over the other's beat, word loops, scratches, long teases, fake drops. All mixing happens on your computer. No AI service is called while it plays.

![The player](docs/player.png)

## Start

You need [git](https://git-scm.com/downloads) and a Mac with Apple silicon or a 64-bit Windows 10/11 PC. Everything else, Python included, installs itself on the first start.

```bash
git clone https://github.com/akshit2434/lic-dj.git
cd lic-dj
```

| | Mac | Windows |
|---|---|---|
| **Start the player** | double-click `Start LICDJ.command`, or `./dj` | double-click `Start LICDJ.bat`, or `dj` |
| **Get the newest version** | `./dj update` | `dj update` |

The player opens in your browser at http://localhost:8766. It also runs on 64-bit Linux (`./dj`).

**The repository contains no music.** You need at least two songs, from either of these:

### Songs you already processed on another computer

```bash
./dj export                       # there: packs the music folder into licdj-music.zip
./dj import licdj-music.zip       # here: nothing is downloaded or processed again
```

Or unpack the zip into this folder by hand, so that the songs end up in `music/`.

### New songs

Press **+ Add songs** in the player, or:

```bash
./dj add "Kala Chashma - Badshah" "Tunak Tunak Tun - Daler Mehndi"
./dj add --file songs.txt         # one song per line
./dj add                          # your own audio files from music/inbox/
```

The first time, this installs the tools for taking songs apart (about 2.5 GB). After that a song takes one to a few minutes and about 85 MB. It shows up in the open player by itself. How that works, what it needs and what to do when a song comes out wrong: **[docs/ADDING-SONGS.md](docs/ADDING-SONGS.md)**.

Only add music you are allowed to use, for yourself.

## Updating

`./dj update` fetches the newest DJ from GitHub. Your songs live in `music/`, which git ignores, so they are never touched. If the DJ learned new rules, it refreshes the songs' cue sheets on the next start (a second per song). Nothing has to be downloaded or processed again.

## All commands

On Windows leave out the `./`.

| | |
|---|---|
| `./dj` | start the player |
| `./dj add …` | download and process songs |
| `./dj songs` | list your songs, and why one can't be mixed |
| `./dj redo SONG` | process a song again |
| `./dj update` | newest version of the DJ |
| `./dj export`, `./dj import ZIP` | move songs between computers |
| `./dj doctor` | check that everything is in place |

## If something goes wrong

- **Windows says "Windows protected your PC".** Choose *More info*, then *Run anyway*. That appears for any script that was downloaded as a zip. `git clone` avoids it.
- **"Another window is in control".** One window at a time steers the set. Press *Control it from here* in the one you want.
- **A song won't download.** Run `./dj update`, then try again. Or put your own file into `music/inbox/`.
- **Anything else:** `./dj doctor`.

## For developers and coding agents

[AGENTS.md](AGENTS.md) has the rules and the map of the code. [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) explains the DJ. [docs/README.md](docs/README.md) lists the rest, including the research behind it.
