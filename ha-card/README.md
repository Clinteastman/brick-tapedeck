# Tape Deck card for Home Assistant

A dashboard card that shows a media player the way Tape Deck draws it on the Brick:

- a real cassette shell from Tape Deck's art;
- a worn paper label with the song, the artist and album, and the cover;
- reels that turn while it plays and stop when it pauses (the emptier reel turns faster);
- tape that moves from one reel to the other as the song goes on;
- previous, play/pause, next, a seek bar and a volume slider with mute.

It is one plain JavaScript file, `tapedeck-card.js`. There is no build step.

## Add it

1. In Home Assistant, go to **Settings > Dashboards > Resources** and add `tapedeck-card.js` as a
   **JavaScript module**. You can copy it to `/config/www/` and use `/local/tapedeck-card.js`, or paste
   it in as an inline resource.
2. Add the card to a dashboard:

```yaml
type: custom:tapedeck-card
entity: media_player.living_room        # the player to show and control
volume_entity: media_player.amplifier   # optional: what the volume slider works (default: entity)
shell: black-matte                      # optional, see below
name: Living room                       # optional: shown as the speaker
art: /local/tapedeck/art                # optional: where the pictures are (see below)
```

## Shells

`black-matte` (the default), `black-ribbed`, `navy`, `black`, `grey`, `slate`, `white` and `red`.

The see-through shells are not in the card yet: they need the app's glass, which is a lot more work to
draw in a browser.

## The pictures

The card draws with Tape Deck's own pictures from the `art` folder: the shells and their masks, the tape
pack, the spools and sprockets, and the worn labels. By default it loads them from the tagged release on
jsDelivr (`v1.3.0`), so nothing else has to be copied. To serve them yourself, copy the `art` folder to
`/config/www/tapedeck/art` and set `art: /local/tapedeck/art`.

Where the pictures come from, and their licences, is in `NOTICE` in the root of this repo.

## How it matches the app

The sizes, the label layout, which worn label a song gets, the roll sizes and how fast the reels turn all
come from `tapedeck/cassette.py`. A song's label is picked from its album name, so every song on an album
gets the same label, as in the app. Home Assistant does not give the year a song came out, so every label
is the lightly worn one.
