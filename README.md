# Tape Deck

A cassette deck for [Music Assistant](https://music-assistant.io), on the TrimUI Brick
handheld running [KNULLI](https://knulli.org).

![Tape Deck playing](docs/playing.png)

On the Brick, with the LEDs following the artwork:

![Tape Deck playing on a TrimUI Brick, its reels and LEDs turning](docs/demo.webp)

- **Remote:** browse, search and play on any of your Music Assistant speakers.
- **Player:** the Brick can be a speaker itself, through headphones.
- The tape turns, winds and cues like a real deck, with your album art as its label.
  The older the music, the tattier the label.
- The LEDs take the artwork's colour and turn round the sticks like the reels.
- A queue you can see and change: play next, add, move and remove, or go back to what has played.
- Carries on with similar music when the queue ends, if you like (Options, Keep playing).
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

1. Download this repository as a zip (the green **Code** button) and unzip it.
2. On your computer open the Brick's shared folder, then `roms/ports`.
3. Make a folder there called `tapedeck`, and copy these into it: `main.py`, `tapedeck`,
   `art`, `README.md`, `LICENSE`, `LICENSE-APACHE.txt`, `NOTICE`, and `port/uninstall`.
4. Copy `port/Tape Deck.sh` into `roms/ports` itself.
5. Update the game list in KNULLI. **Tape Deck** appears under Ports.

Then open it and press **START**. The screen shows an address and a code. Open the
address on your phone or PC, type the code, and fill in your Music Assistant address
and a token (Music Assistant, Settings, your profile). Tape Deck tries them, and keeps
them only if they work.

Prefer files? Put the token in `token.txt` and the address in `config.json`:

```json
{ "server": "http://192.168.1.10:8095" }
```

### Let the Brick play music itself

Download `sendspin-cli` for Linux ARM64 from
[Sendspin](https://github.com/Sendspin/sendspin-cpp-cli/releases) (tested with 1.0.1) and
put it in `tapedeck/vendor` as `sendspin-cli`. On the speaker screen press A on
**This Brick**, then pair it in Music Assistant with the code it shows.

### Search by voice

Download two files from Cactus Compute (Apache 2.0) and put them in `tapedeck/vendor/voice`:
`cactus` for Linux ARM64
([engine 4.2.2](https://huggingface.co/Cactus-Compute/cactus/tree/main/releases/4.2.2/linux-arm64))
and `whistle.cact` ([speech model](https://huggingface.co/Cactus-Compute/whistle)). Then press
SELECT on the search screen and speak. It all happens on the Brick: the sound is not sent
anywhere and not kept. Your own artists and albums help it hear names.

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

Needs `cloudflared` for Linux ARM64
([releases](https://github.com/cloudflare/cloudflared/releases)) in `tapedeck/vendor`, and a
Cloudflare Tunnel with two **TCP** addresses:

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
`tools/make_labels.py` draws the worn labels, and `tools/shots.py` makes the pictures.

## Licence and thanks

The code is under the [MIT licence](LICENSE). The four cassette pictures in `art/sideb`
are by CharlexH, from [SideB](https://github.com/CharlexH/SideB), under the
[Apache License 2.0](LICENSE-APACHE.txt). See [NOTICE](NOTICE). Tape Deck is not connected
with SideB, TrimUI, KNULLI, Spotify, Cloudflare or Music Assistant.
