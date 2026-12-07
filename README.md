# Tape Deck

A cassette deck for [Music Assistant](https://music-assistant.io), on the TrimUI Brick
handheld running [KNULLI](https://knulli.org).

![Tape Deck playing](docs/playing.png)

On the Brick, with the LEDs following the artwork:

![Tape Deck playing on a TrimUI Brick, its reels and LEDs turning](docs/demo.webp)

- **Remote:** browse, search and play on any of your Music Assistant speakers.
- **Player:** the Brick can be a speaker itself, through headphones or a USB-C sound card
  in the top port (Options, Music, Sound out). Unplug it and the sound goes back to the Brick.
- The tape turns, winds and cues like a real deck, with your album art as its label. When the
  song changes, the old tape pops out and the new one goes in (Options, Tape, Moving tape).
  The older the music, the tattier the label.
- Three screen looks shared with our other Brick apps: plain, an 80s hi-fi VFD and a blue
  dot-matrix, each with its own colours and a dimmer. The tape can be the real one, made of
  dots, or a small icon with the cover (Options, Tape).
- Pick the tape's shell from a grid of pictures, or Random for one per song. Some came with only a
  paper strip, and the song is written on it by hand (Options, Tape, Shell). Clear, smoked and metal-framed shells show
  the whole of the tape inside, bent by their thick plastic.
- The keys sound like a real deck: a clunk for play and pause, a whirr while you wind, and the old
  tape popping out and the new one clicking home when the song changes (Options, Music, Key sounds).
  These sounds belong to the deck, not the speakers: they always play on the Brick itself, at its
  own volume, even when the music is on another speaker, and never go through Music Assistant.
  They come out of the Brick's Sound out, such as a USB-C dongle, while it is plugged in. The
  recordings are CC0, from Freesound (`art/sounds/CREDITS.md`).
- The LEDs take the artwork's colour and turn round the sticks like the reels.
- A queue you can see and change: play next, add, move and remove, or go back to what has played.
- Carries on with similar music when the queue ends, if you like (Options, Music, Keep playing).
- Shuffle, repeat, full artist pages, and every music service searched at once.
- Like Spotify songs, which puts a heart sticker on the tape, and sort your lists.
- Keeps your place when Music Assistant restarts or the Brick sleeps.
- Optional: use it away from home through your own Cloudflare Tunnel.

It is a hobby project. It is tested on one TrimUI Brick Pro with KNULLI and Music
Assistant 2.11. Other devices may need different button numbers (`tapedeck/inputs.py`).

| Browse | Artist | Queue |
|---|---|---|
| ![An album](docs/album.png) | ![An artist's songs and albums](docs/artist.png) | ![What has played and what is next](docs/queue.png) |

| Sort | Speakers | Options |
|---|---|---|
| ![Ways to sort a list](docs/sort.png) | ![Speaker list](docs/speakers.png) | ![Options](docs/options.png) |

## Install

You need a TrimUI Brick with KNULLI, and a Music Assistant server on your network.

1. Download the `tape-deck` zip from [Releases](https://github.com/Clinteastman/brick-tapedeck/releases/latest).
2. Unzip it into `roms/ports` on the Brick (its shared folder, or its card). You should
   then have `roms/ports/Tape Deck.sh` and `roms/ports/tapedeck`. Windows suggests a new
   folder to unzip into: take its name off the end, or move those two out of it.
3. Update the game list in KNULLI. **Tape Deck** appears under Ports.

To update, quit Tape Deck and unzip the new one over the old. Your settings stay.

Then open it and press **START**. The screen shows an address and a code. Open the
address on your phone or PC, type the code, and fill in your Music Assistant address
and a token (Music Assistant, Settings, your profile). Tape Deck tries them, and keeps
them only if they work.

Prefer files? Put the token in `token.txt` and the address in `config.json`:

```json
{ "server": "http://192.168.1.10:8095" }
```

### Extras

Three things need another program. Press **START** for Options, then **Extras**, and press A
on the ones you want. Tape Deck gets each from its maker and checks it is exactly the tested
file before keeping it.

| Extra | What you get | From |
|---|---|---|
| Music on the Brick | The Brick as a speaker. On the speaker screen press A on **This Brick**, then pair it in Music Assistant with the code it shows | [Sendspin](https://github.com/Sendspin/sendspin-cpp-cli) |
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

## Buttons

| Button | Now playing | Lists |
|---|---|---|
| A | Play or pause | Open or play |
| B | Tapes (browse) | Back |
| X | Speakers | Speakers |
| Y | Search | Search |
| L, R | Previous, next | Change tab |
| L2, R2 | Volume | Volume |
| Up, down | Volume | Move |
| Left, right | Wind 10 seconds | Change tab, or jump in search results |
| SELECT | Mute | Menu for a song, sort the list, or speak on the search screen |
| Logo (left of the bottom three) | Like a Spotify song | |
| START | Options and settings | Now playing |
| START+SELECT | Quit | Quit |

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

Keys: arrows, Enter is A, Backspace is B, X, Y, Q and E are L and R, minus and equals are
volume, Space is START, Tab is SELECT, L is the logo button, Esc quits.

```sh
python -m pytest
```

`tools/deploy.sh` copies it to a Brick over ssh. Set `BRICK_SSH` to your ssh command. Set up an
ssh key first, or it asks for the password several times.
`tools/package.py` makes the zip for a release.
`tools/make_labels.py` draws the worn labels, `tools/make_deck.py` the spools, and `tools/shots.py` makes the pictures.
`tools/make_shells.py` bakes the deck and the tape shells from the image model's pictures, and the see-through shells'
glass maps with brick-ui's `tools/glass_maps.py` (a checkout in `~/github/brick-ui`, or set `BRICK_UI`); run it after
`tools/make_deck.py`, which still draws a deck and sprocket of its own. `tools/make_thumbs.py` bakes the small
pictures of each tape for the tape picker; run it after `tools/make_shells.py`.

## Licence and thanks

The code is under the [MIT licence](LICENSE). The three cassette pictures in `art/sideb`
are by CharlexH, from [SideB](https://github.com/CharlexH/SideB), under the
[Apache License 2.0](LICENSE-APACHE.txt). The deck and the tape shells were made with Google's
Gemini image model from our own drawings, and the handwriting is the Caveat font (SIL Open Font
License). See [NOTICE](NOTICE). Tape Deck is not connected
with SideB, TrimUI, KNULLI, Spotify, Cloudflare or Music Assistant.
