# Tape Deck

A cassette deck for [Music Assistant](https://music-assistant.io), on the TrimUI Brick
handheld running [KNULLI](https://knulli.org).

Your music plays on a tape. The reels turn, wind and cue like a real deck, your album art is the
label, and when the song changes the old tape pops out and the next one goes in.

![Tape Deck playing a song on a smoked see-through tape](docs/playing.webp)

![The tape winds on, then pops out and a metal tape goes in for the next song](docs/demo.webp)

All the pictures here are made on a PC with a pretend Music Assistant, so the songs, covers and
speakers in them are made up.

## What it does

- **Remote:** browse, search and play on any of your Music Assistant speakers.
- **Player:** the Brick can be a speaker itself, through headphones or a USB-C sound card in the
  top port. Unplug the sound card and the sound goes back to the Brick.
- **16 tape shells**, 8 solid and 8 see-through, picked from a grid of pictures. Or Random: each
  song gets a tape of its own. See-through shells show the whole tape inside, bent by the plastic.
- **Real deck key sounds:** a clunk for play and pause, a whirr while you wind, and the tape
  popping out and clicking home (with Moving tape on). They play on the Brick, with their own volume.
- **Three screen looks** shared with our other Brick apps: plain, an 80s hi-fi VFD and a blue
  dot-matrix, each with its own colours and a dimmer.
- **Worn labels:** the older the music, the tattier the label.
- **The LEDs** take the artwork's colour and turn round the sticks like the reels.
- **A queue you can see and change:** play next, add, move and remove, or go back to what has played.
- **Keep playing:** carries on with similar music when the queue ends, if you like.
- Shuffle, repeat, full artist pages, and every music service searched at once.
- Like Spotify songs, which puts a heart sticker on the tape, and sort your lists.
- Keeps your place when Music Assistant restarts or the Brick sleeps.
- Optional: search by voice, and use it away from home through your own Cloudflare Tunnel.

Want the same tape on a Home Assistant dashboard? The [Tape Deck card](https://github.com/Clinteastman/tapedeck-card)
shows any media player as a Tape Deck cassette, drawn with this app's shells and labels.

It is a hobby project. It is tested on one TrimUI Brick Pro with KNULLI and Music
Assistant 2.11. Other devices may need different button numbers (`tapedeck/inputs.py`).

## Install

You need a TrimUI Brick with KNULLI, and a Music Assistant server on your network.

1. Download the `tape-deck` zip from [Releases](https://github.com/Clinteastman/brick-tapedeck/releases/latest).
2. Unzip it into `roms/ports` on the Brick (its shared folder, or its card). You should
   then have `roms/ports/Tape Deck.sh` and `roms/ports/tapedeck`. Windows suggests a new
   folder to unzip into: take its name off the end, or move those two out of it.
3. Update the game list in KNULLI. **Tape Deck** appears under Ports.

### Update

Quit Tape Deck, then unzip the new zip into `roms/ports` over the old one. Your settings,
token and extras stay.

### Connect it to Music Assistant

Open Tape Deck. With no token yet it says so: press **START**.

![The settings screen: an address, a QR code and a code to type](docs/settings.png)

1. On your phone or PC, on the same wifi, open the address on the screen (or scan the QR code).
2. Type the code from the screen.
3. Fill in your Music Assistant address, such as `http://192.168.1.10:8095`, and a token
   (in Music Assistant: Settings, your profile, make a token).
4. Send it. Tape Deck tries them, and keeps them only if they work.

To change them later: **START** for Options, then **Server**.

Prefer files? Put the token in `token.txt` and the address in `config.json`:

```json
{ "server": "http://192.168.1.10:8095" }
```

Then press **X** for Speakers and pick the one to play on.

### Extras

Three things need another program. Press **START** for Options, then **Extras**, and press A
on the ones you want. Tape Deck gets each from its maker and checks it is exactly the tested
file before keeping it.

![The Extras screen](docs/extras.png)

| Extra | What you get | From |
|---|---|---|
| Music on the Brick | The Brick as a speaker. See [This Brick](#this-brick-as-a-speaker) | [Sendspin](https://github.com/Sendspin/sendspin-cpp-cli) |
| Search by voice | Press SELECT on the search screen and speak. The sound stays on the Brick and is not kept. Your own artists and albums help it hear names | [Cactus Compute](https://huggingface.co/Cactus-Compute) |
| Away from home | See [below](#away-from-home) | [cloudflared](https://github.com/cloudflare/cloudflared) |

All three are under the Apache License 2.0. No internet on the Brick? Put `sendspin-cli`,
`cloudflared`, `voice/cactus` and `voice/whistle.cact` in `tapedeck/vendor` yourself.
The exact versions are in `tapedeck/extras.py`.

### Less pumping on headphones

The Brick's audio chip has a built-in compressor that comes on with every sound, so
heavy bass pulls everything else down. `brick/` holds a small service that turns it off
while a music app plays on headphones, and leaves games and the speaker alone.
It writes to the audio chip as root, so read it first. Loud peaks can be higher without
the compressor: turn your headphones down before you try it.

```sh
BRICK_SSH="ssh root@knulli.local" sh tools/compressor.sh install   # or: undo
```

## Now playing

The tape fills the top of the screen. Below it: playing, paused or cueing, the time, where the
music comes from, the speaker and its volume. The bottom line shows what each button does.

| Playing | Liked |
|---|---|
| ![Now playing](docs/playing.webp) | ![A liked Spotify song gets a heart sticker](docs/liked.webp) |

- **A** plays or pauses, **L** and **R** go to the last or next song.
- **Left** and **right** wind 10 seconds back or on. The reels spin and the key sound whirrs.
- **Up** and **down**, or **L2** and **R2**, change the volume. **SELECT** mutes.
- The **logo button** (left of the bottom three) likes a Spotify song: a heart sticker goes on the
  tape. Press it again for a menu to keep or take back the like.

## The tape

### Shells

Pick a shell in Options, Tape, **SHELL**. There are 16, plus **Original** (the SideB pictures the
app started with) and **Random**.

![All 16 tape shells](docs/shells.webp)

**Random** is how it comes. Each song gets one of the 17 tapes (the 16 shells and Original), and
the same song nearly always gets the same one. The next song's tape is made ready while this one
plays, so it goes in at once.

### Solid and see-through

The first 8 are solid. The other 8 (smoked, tinted, clear and metal-framed) are see-through:
you see the reels, the tape wound on them and the inside of the shell, bent and blurred by the
thick plastic.

![The same paper strip on a solid shell and a see-through one](docs/solid-and-see-through.webp)

### Stickers

**STICKER** says what goes on the tape:

- **Artwork:** your album art as a big label, on every shell.
- **Real label:** the shells that came with only a paper strip (Black strip and most of the
  see-through ones) get the song written on it by hand. The others keep your artwork.

![The same clear shell with the Artwork sticker and with its real label](docs/stickers.webp)

The artwork label wears with age: light after 3 years, worn after 15, tatty after 30.

### Tape styles

**TAPE** says how the tape is drawn: the real one, one made of dots in the screen's colour, or a
small icon with the cover beside it.

![The tape drawn three ways: real, dots, and an icon with the cover](docs/tape-styles.webp)

### Moving tape

With **Moving tape** on and the tape drawn **Real**, a new song pops the old tape up and slides it
out, then lays the new one in and presses it home. With it off, or with the tape in dots or as an
icon, the label just changes.

### See-through shells are made on the Brick

The bent look of each see-through shell is made the first time it is needed and kept in `cache/`,
so later it is instant. On a Brick that takes about a minute for all of them. A see-through tape
that goes in before its look is ready shows unbent for that song.

### Every shell

<details>
<summary>Each shell on its own (16 pictures)</summary>

| | |
|---|---|
| ![Black matte](docs/shells/01-black-matte.webp) Black matte | ![Black, ribbed](docs/shells/02-black-ribbed.webp) Black, ribbed |
| ![Navy](docs/shells/03-navy.webp) Navy | ![Black, strip](docs/shells/04-black.webp) Black, strip |
| ![Grey](docs/shells/05-grey.webp) Grey | ![Slate](docs/shells/06-slate.webp) Slate |
| ![Off-white](docs/shells/07-white.webp) Off-white | ![Red](docs/shells/08-red.webp) Red |
| ![Smoked, big label](docs/shells/09-smoked-label.webp) Smoked, big label | ![Smoked, clear band](docs/shells/10-smoked-band.webp) Smoked, clear band |
| ![Smoked, wide band](docs/shells/11-smoked-wide.webp) Smoked, wide band | ![Tinted, oval window](docs/shells/12-smoked-oval.webp) Tinted, oval window |
| ![Clear](docs/shells/13-clear.webp) Clear | ![Clear, printed band](docs/shells/14-clear-band.webp) Clear, printed band |
| ![Metal, figure-8 view](docs/shells/15-metal-figure8.webp) Metal, figure-8 view | ![Metal, clear face](docs/shells/16-metal-view.webp) Metal, clear face |

</details>

## The lists

Press **B** (Tapes) on Now playing for the lists. **L** and **R** (or left and right) change tab:
Recent, Playlists, Radio, Albums, Artists, Sources and Queue. **A** opens or plays, **B** goes back.

| Recent | Radio | An album |
|---|---|---|
| ![Recently played](docs/recent.png) | ![Saved radio stations](docs/radio.png) | ![An album's songs](docs/album.png) |

| An artist | Menu for a song | Sort |
|---|---|---|
| ![An artist's songs and albums](docs/artist.png) | ![Play now, play next, add to the end, like](docs/song-menu.png) | ![Ways to sort a list](docs/sort.png) |

- An artist's page has their songs and albums. Play a song there and the songs below it follow.
- **SELECT** opens the menu for the row you are on: play now, play next, add to the end, like,
  and refresh the list. On the Playlists, Radio, Albums and Artists tabs it can sort the list too:
  A to Z, by artist, newest, oldest, recently played, most played or recently added. Each tab keeps
  its own order. An artist's page sorts too: popular, newest albums, oldest albums or A to Z.
- **Sources** lets you go through each music service's own folders, such as radio directories.

## Search

Press **Y** to search. Type with the keyboard on the screen, then press **START**. Every music
service is searched at once.

| Typing | Results |
|---|---|
| ![The search keyboard](docs/search.png) | ![Search results](docs/results.png) |

- **A** types the letter, **L** deletes, **R** adds a space, **B** deletes or goes back, **Y** closes
  the keyboard. The keys on the screen also have Space, Delete, Clear and Search.
- With **Search by voice** from Extras, press **SELECT** and speak.
- In the results, **left** and **right** jump down the list, **Y** starts a new search, and
  **SELECT** opens the menu (which can also offer "Find playlists on Spotify too").

## Speakers

Press **X** for the speakers Music Assistant knows. **A** picks one to play on. **Y** moves the
music that is playing here over to it.

| Speakers | Move the music |
|---|---|
| ![The speaker list, with This Brick at the top](docs/speakers.png) | ![Move the music from one speaker to another](docs/move.png) |

### This Brick as a speaker

With **Music on the Brick** from Extras, **This Brick** is at the top of the list. Press A to turn
it on. The first time, it shows a pairing code: type it into Music Assistant. **SELECT** turns it
off again. It plays through the Brick's speaker, headphones, or the sound card set in
Options, Music, **Sound out**.

## Queue

The Queue tab shows what has played and what is next. **SELECT** on a song opens its menu.

| Queue | Queue menu |
|---|---|
| ![What has played and what is next](docs/queue.png) | ![Play now, play next, move, remove, like, clear](docs/queue-menu.png) |

Play it now, play it next, move it up or down, remove it, like it, or clear the whole queue.
Go back to a song that has played by playing it again from here.

## Options

Press **START** on Now playing. Up and down pick a section, **A** opens it, **B** or **START**
goes back to the tape. In a section, up and down pick a row, and **A**, left or right change it.
**B** goes back to Options.

![The Options page: Music, Tape, Screen, Server, Extras](docs/options.png)

### Music

![The Music section](docs/music.png)

| Row | What it does |
|---|---|
| Shuffle | Mix up the order of what is left to play |
| Repeat | Off, all of it, or this song |
| Keep playing | Carry on with similar music when the queue ends |
| Key sounds | The deck's own sounds: on or off. See [Key sounds](#key-sounds) |
| Key volume | 1 to 10 (10 is loudest). Only the key sounds, not the music |
| Sound out | Where This Brick plays: the usual output, or a sound card plugged in. Only with Music on the Brick |

Shuffle, Repeat and Keep playing belong to the speaker's queue in Music Assistant.

### Tape

| The Tape section | Pick a tape |
|---|---|
| ![The Tape section](docs/tape.png) | ![The tape picker: a grid of shells](docs/pick-a-tape.png) |

| Row | What it does |
|---|---|
| TAPE | Real, made of dots, or an icon and the cover |
| SHELL | Opens **Pick a tape**: a grid of pictures. Random first, then Original and the 16 shells. The title says which is in use. D-pad moves, **A** picks, **B** goes back |
| STICKER | Artwork on every shell, or each shell's own real label |
| Moving tape | On: the old tape comes out and the new one goes in (with the tape drawn Real). Off: the label just changes |

### Screen

![The Screen section](docs/screen.png)

| Row | What it does |
|---|---|
| LOOK | Plain, VFD or Dot-matrix |
| COLOUR | The colour of the light for this look |
| DIMMER | 1 to 4. 4 is brightest; lower saves battery |
| MESH | VFD only: the mesh over the light, Bold or Fine |
| This app only | On: a look just for Tape Deck. Off: the look shared with our other Brick apps |
| Screen off | After 30 seconds, 1 minute, 5 minutes or never, while This Brick plays and no button is pressed. Any button brings it back. With music on another speaker, KNULLI's own sleep is in charge |
| LEDs | Lit like the artwork, or left to KNULLI |

### Server and Extras

**Server** opens the settings page from [Connect it to Music Assistant](#connect-it-to-music-assistant).
**Extras** is [above](#extras).

## Screen looks

Three looks, shared with our other Brick apps. Set them in Options, Screen.

![The three looks, each with the tape in dots and the Options page](docs/looks.webp)

| Look | Colours |
|---|---|
| Plain | Amber, Blue, Green, Red |
| VFD, an 80s hi-fi display, with a Bold or Fine mesh | Blue-green, Green, Amber, White |
| Dot-matrix, a backlit blue panel | Blue, Green, Amber, Red |

The tape can be real in every look. Drawn in dots, it takes the look's colour:

| Plain | VFD | Dot-matrix |
|---|---|---|
| ![Plain look](docs/look-plain.png) | ![VFD look](docs/look-vfd.png) | ![Dot-matrix look](docs/look-dotmatrix.png) |

## Key sounds

Pressing the keys sounds like a real deck:

- a clunk for play, and another for pause;
- a whirr for as long as you wind;
- the old tape popping out and the new one clicking home when the song changes (with Moving tape on
  and the tape drawn Real).

These sounds belong to the deck, not the speakers. They always play on the Brick itself, at
their own volume (Options, Music, Key volume), even when the music is on another speaker, and
never go through Music Assistant. With a USB-C sound card set as Sound out and plugged in, they
come out of that. Turn them off with Options, Music, Key sounds. The recordings are CC0, from
Freesound (`art/sounds/CREDITS.md`).

## Buttons

| Button | Now playing | Lists, search, speakers | Options |
|---|---|---|---|
| A | Play or pause | Open or play | Open, or change a row |
| B | The lists (Tapes) | Back | Back |
| X | Speakers | Speakers; on Speakers, back | Speakers |
| Y | Search | Search; on Speakers, move the music there; while typing, close the keyboard | |
| L, R | Last song, next song | Change tab; while typing, delete and space | |
| L2, R2 | Volume | Volume | Volume |
| Up, down | Volume | Move | Move |
| Left, right | Wind 10 seconds | Change tab, or jump in search results | Change a row |
| SELECT | Mute | Menu, or speak on the search screen; on Speakers, turn This Brick off | |
| Logo (left of the bottom three) | Like a Spotify song | | |
| START | Options | Now playing (while typing: search; on Speakers: nothing) | Now playing; in a section, back to Options |
| START+SELECT | Quit | Quit | Quit |

## Away from home

Needs **Away from home** from Extras, and a Cloudflare Tunnel with two **TCP** addresses:

| Address goes to | In Settings |
|---|---|
| Music Assistant, port 8095 | Address for Music Assistant |
| Sendspin, port 8927 | Address for the sound |

Put **both** behind Cloudflare Access with a policy that only lets in one service token,
and do that before you add the addresses. Fill in the addresses and the token on the
settings page. Tape Deck uses your home network whenever it can reach it, and checks it is
really your server before sending its token.

## Keeping your tokens safe

The Brick's card has no file protection, so anyone holding the card can read the tokens.
If you lose the Brick, delete its token in Music Assistant and its service token in
Cloudflare. The settings page only runs while its screen is open, only answers the local
network and needs the code on the screen, but it is plain http: use it on your own wifi.

## Remove it

```sh
sh /userdata/roms/ports/tapedeck/uninstall
```

## For developers

Python 3.12 and pygame 2.5. Run it on a computer with a pretend server:

```sh
python main.py --fake --play
```

Other flags: `--window` runs in a window, `--look plain|vfd|dotmatrix` and `--tape real|dots|icon`
start that way (with `--fake`), `--seconds N` stops after N seconds.

```sh
python main.py --premake
```

`--premake` makes the see-through shells' bent looks into `cache/` with no screen, then stops, so the
first run is fast. Run it with Tape Deck closed.

Keys: arrows, Enter is A, Backspace is B, X, Y, Q and E are L and R, minus and equals are
volume, Space is START, Tab is SELECT, L is the logo button, Esc quits.

```sh
python -m pytest
```

- `tools/deploy.sh` copies it to a Brick over ssh. Set `BRICK_SSH` to your ssh command. Set up an
  ssh key first, or it asks for the password several times.
- `tools/package.py` makes the zip for a release. It leaves `docs/` out and points the README's
  pictures at GitHub.
- `tools/shots.py` draws every screen to `shots/` with the pretend server, to check a change.
- `tools/docs_pictures.py` makes the pictures in `docs/` for this README, and `docs/demo.webp`.
  It needs Pillow too.
- `tools/make_labels.py` draws the worn labels, `tools/make_deck.py` the spools.
- `tools/make_shells.py` bakes the deck and the tape shells from the image model's pictures, and the
  see-through shells' glass maps with brick-ui's `tools/glass_maps.py` (a checkout in `~/github/brick-ui`,
  or set `BRICK_UI`). Run it after `tools/make_deck.py`, which still draws a deck and sprocket of its own.
- `tools/make_thumbs.py` bakes the small pictures of each tape for the tape picker. Run it after
  `tools/make_shells.py`.

The screen parts and the looks come from brick-ui, vendored in `brick_ui/` (`brick_ui/VENDORED.json`).

## Licence and thanks

The code is under the [MIT licence](LICENSE). The three cassette pictures in `art/sideb`
are by CharlexH, from [SideB](https://github.com/CharlexH/SideB), under the
[Apache License 2.0](LICENSE-APACHE.txt). They are the Original shell. The deck and the tape
shells were made with Google's Gemini image model from our own drawings, and the handwriting is
the Caveat font (SIL Open Font License). The key sounds are CC0 recordings from Freesound. See
[NOTICE](NOTICE). Tape Deck is not connected with SideB, TrimUI, KNULLI, Spotify, Cloudflare or
Music Assistant.
