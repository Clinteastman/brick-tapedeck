/* Tape Deck card for Home Assistant.
 *
 * A Lovelace card that shows a media player as the Tape Deck app on the Brick draws it: a real cassette shell,
 * a worn paper label with the song, artist and cover, reels that turn while it plays, and tape that moves from
 * one reel to the other as the song goes on. It is a plain web component: no build step.
 *
 * The pictures are Tape Deck's own (see NOTICE in the repo root). By default they load from the tagged release
 * on jsDelivr; `art:` points the card at another copy, such as /local/tapedeck/art.
 *
 *   type: custom:tapedeck-card
 *   entity: media_player.den_3           # the player to show and control
 *   volume_entity: media_player.den      # optional: the volume slider works this one (default: entity)
 *   shell: black-matte                   # optional: which tape (see SHELLS below)
 *   name: Den                            # optional: shown as the speaker
 */

const VERSION = "1.0.0";
const ART = "https://cdn.jsdelivr.net/gh/Clinteastman/brick-tapedeck@v1.3.0/art";

// Sizes from tapedeck/cassette.py, in the art's own pixels.
const NATIVE = [992, 584];
const PLATE_AT = [52, 40];
const REELS = [[292, 264], [700, 264]];
const HOLE = 64;
const WINDOW = [380, 203, 236, 124];
const ROLL_MIN = 84, ROLL_MAX = 214;
const FACE = [888, 384];
const STRIP = [34, 28, 820, 80];
const LABELS = 3;
const CREAM = "rgb(240,232,214)", INK = "rgb(38,34,32)", RED = "rgb(196,64,52)", SUB = "rgb(82,68,58)";
const TAPES = [[255, 107, 94], [63, 184, 175], [244, 201, 93], [143, 122, 229], [90, 169, 230], [236, 127, 177]];
const AMBER = "rgb(255,150,30)";

// The solid shells. The see-through ones need the app's glass, which this card does not draw.
const SHELLS = {
  "black-matte": { file: "03-black-matte", liner: [58, 58, 62], caption: "Black matte" },
  "black-ribbed": { file: "04-black-ribbed", liner: [58, 58, 62], caption: "Black, ribbed" },
  navy: { file: "05-navy", liner: [58, 58, 62], caption: "Navy" },
  black: { file: "07-black", liner: [58, 58, 62], caption: "Black, strip" },
  grey: { file: "09-grey", liner: [150, 152, 156], caption: "Grey" },
  slate: { file: "10-slate", liner: [58, 58, 62], caption: "Slate" },
  white: { file: "11-white", liner: [196, 194, 188], caption: "Off-white" },
  red: { file: "14-red", liner: [58, 58, 62], caption: "Red" },
};

const CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(text) {
  const bytes = new TextEncoder().encode(text);
  let c = 0xffffffff;
  for (const b of bytes) c = CRC[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** Radius of the left and right tape rolls: the tape's area is shared between them. */
function rollSizes(progress) {
  const p = Math.min(1, Math.max(0, progress || 0));
  const lo = ROLL_MIN ** 2, hi = ROLL_MAX ** 2;
  return [Math.sqrt(hi - p * (hi - lo)), Math.sqrt(lo + p * (hi - lo))];
}

/** Which worn label a tape has, and which way round. The same tape always looks the same (as in the app). */
function lookFor(text, stage = 1) {
  const n = crc32(text);
  return { stage, n: n % LABELS, flip: Boolean((n >>> 8) & 1) };
}

const images = new Map();
function load(url) {
  if (!images.has(url)) {
    images.set(url, new Promise((resolve) => {
      const img = new Image();
      img.decoding = "async";
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = url;
    }));
  }
  return images.get(url);
}

function clock(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "-:--";
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${r}` : `${m}:${r}`;
}

class TapeDeckCard extends HTMLElement {
  static getStubConfig(hass) {
    const player = Object.keys(hass?.states || {}).find((e) => e.startsWith("media_player."));
    return { entity: player || "media_player.example" };
  }

  setConfig(config) {
    if (!config || !config.entity) throw new Error("tapedeck-card needs an entity");
    this._config = { shell: "black-matte", ...config };
    if (!SHELLS[this._config.shell]) this._config.shell = "black-matte";
    this._art = (this._config.art || ART).replace(/\/$/, "");
    this._angle = [0, 0];
    this._labelKey = null;
    if (this.shadowRoot) this._loadShell();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this.shadowRoot) this._build();
    this._update();
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  connectedCallback() {
    this._live = true;
    this._loop();
  }

  disconnectedCallback() {
    this._live = false;
    cancelAnimationFrame(this._raf);
  }

  _build() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; }
        ha-card { overflow: hidden; padding: 12px; background: var(--ha-card-background, var(--card-background-color)); }
        .tape { position: relative; width: 100%; aspect-ratio: ${NATIVE[0]} / ${NATIVE[1]}; }
        .tape canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
        .tape .front { filter: drop-shadow(0 6px 10px rgba(0,0,0,.45)); }
        .panel { margin-top: 10px; color: var(--primary-text-color); }
        .ruler { position: relative; height: 18px; cursor: pointer; touch-action: none; }
        .ruler .line { position: absolute; left: 0; right: 0; top: 4px; height: 2px; background: rgba(255,255,255,.75); }
        .ruler .ticks { position: absolute; left: 0; right: 0; top: 6px; height: 6px;
          background: repeating-linear-gradient(90deg, rgba(255,255,255,.35) 0 1px, transparent 1px 2.5%); }
        .ruler .mark { position: absolute; top: 0; width: 4px; height: 14px; margin-left: -2px; background: ${AMBER}; border-radius: 1px; }
        .row { display: flex; align-items: flex-end; gap: 16px; margin-top: 4px; }
        .cell { min-width: 0; }
        .cell.grow { flex: 1; }
        .head { font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--secondary-text-color); }
        .head.on { color: ${AMBER}; }
        .value { font-size: 15px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .time { font-size: 26px; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1.1; }
        .time small { font-size: 14px; font-weight: 400; color: var(--secondary-text-color); margin-left: 6px; }
        .controls { display: flex; align-items: center; gap: 8px; margin-top: 10px; }
        button { all: unset; cursor: pointer; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%;
          color: var(--primary-text-color); background: rgba(127,127,127,.14); }
        button:hover { background: rgba(127,127,127,.24); }
        button:focus-visible { outline: 2px solid ${AMBER}; outline-offset: 2px; }
        button.play { width: 56px; height: 56px; background: ${AMBER}; color: #1a1206; }
        button[disabled] { opacity: .35; cursor: default; }
        ha-icon { --mdc-icon-size: 24px; }
        .volume { flex: 1; display: flex; align-items: center; gap: 8px; min-width: 0; margin-left: 8px; }
        .volume button { width: 36px; height: 36px; background: none; }
        .volume ha-icon { --mdc-icon-size: 20px; color: var(--secondary-text-color); }
        input[type=range] { flex: 1; min-width: 60px; accent-color: ${AMBER}; height: 24px; }
        .vol { width: 30px; text-align: right; font-variant-numeric: tabular-nums; color: var(--secondary-text-color); font-size: 13px; }
        .off .tape { opacity: .55; }
      </style>
      <ha-card>
        <div class="tape">
          <canvas class="inside"></canvas>
          <canvas class="front"></canvas>
        </div>
        <div class="panel">
          <div class="ruler" title="Seek"><div class="line"></div><div class="ticks"></div><div class="mark"></div></div>
          <div class="row">
            <div class="cell"><div class="head state">Stopped</div><div class="time"><span class="pos">0:00</span><small class="dur">-:--</small></div></div>
            <div class="cell grow"><div class="head">Source</div><div class="value source">-</div></div>
            <div class="cell grow"><div class="head">Speaker</div><div class="value speaker">-</div></div>
          </div>
          <div class="controls">
            <button class="prev" title="Previous" aria-label="Previous"><ha-icon icon="mdi:skip-previous"></ha-icon></button>
            <button class="play" title="Play" aria-label="Play"><ha-icon icon="mdi:play"></ha-icon></button>
            <button class="next" title="Next" aria-label="Next"><ha-icon icon="mdi:skip-next"></ha-icon></button>
            <div class="volume">
              <button class="mute" title="Mute" aria-label="Mute"><ha-icon icon="mdi:volume-high"></ha-icon></button>
              <input class="level" type="range" min="0" max="100" step="1" aria-label="Volume">
              <span class="vol">-</span>
            </div>
          </div>
        </div>
      </ha-card>`;
    const $ = (s) => root.querySelector(s);
    this._el = {
      card: $("ha-card"), tape: $(".tape"), inside: $(".inside"), front: $(".front"), mark: $(".mark"), ruler: $(".ruler"),
      state: $(".state"), pos: $(".pos"), dur: $(".dur"), source: $(".source"), speaker: $(".speaker"),
      prev: $(".prev"), play: $(".play"), next: $(".next"), mute: $(".mute"), level: $(".level"), vol: $(".vol"),
    };
    this._el.prev.addEventListener("click", () => this._call("media_previous_track"));
    this._el.next.addEventListener("click", () => this._call("media_next_track"));
    this._el.play.addEventListener("click", () => this._call("media_play_pause"));
    this._el.mute.addEventListener("click", () => {
      const v = this._volumeState();
      if (v) this._call("volume_mute", { is_volume_muted: !v.attributes.is_volume_muted }, this._volumeEntity());
    });
    this._el.level.addEventListener("input", () => { this._el.vol.textContent = this._el.level.value; this._dragging = true; });
    this._el.level.addEventListener("change", () => {
      this._dragging = false;
      this._call("volume_set", { volume_level: Number(this._el.level.value) / 100 }, this._volumeEntity());
    });
    this._el.ruler.addEventListener("click", (ev) => {
      const s = this._state();
      const d = s?.attributes.media_duration;
      if (!d) return;
      const r = this._el.ruler.getBoundingClientRect();
      const at = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
      this._call("media_seek", { seek_position: Math.round(at * d) });
    });
    this._resize = new ResizeObserver(() => this._sizeCanvases());
    this._resize.observe(this._el.tape);
    this._loadShell();
  }

  async _loadShell() {
    const art = this._art;
    const spec = SHELLS[this._config.shell];
    const want = this._config.shell;
    const [shell, mask, pack, spool, sprocket, light] = await Promise.all([
      load(`${art}/shells/${spec.file}.jpg`), load(`${art}/shells/${spec.file}-mask.png`),
      load(`${art}/shells/pack-brown.png`), load(`${art}/deck/spool.png`), load(`${art}/deck/sprocket.png`),
      load(`${art}/deck/light.png`),
    ]);
    if (want !== this._config.shell) return;
    this._parts = { shell, mask, pack, spool, sprocket, light, liner: spec.liner };
    this._labelKey = null;
    this._update();
  }

  _sizeCanvases() {
    const box = this._el.tape.getBoundingClientRect();
    if (!box.width) return;
    const k = (box.width / NATIVE[0]) * (window.devicePixelRatio || 1);
    const w = Math.round(NATIVE[0] * k), h = Math.round(NATIVE[1] * k);
    for (const c of [this._el.inside, this._el.front]) {
      if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    }
    this._k = k;
    this._labelKey = null;
    this._update();
  }

  _state() {
    return this._hass?.states[this._config.entity];
  }

  _volumeEntity() {
    return this._config.volume_entity || this._config.entity;
  }

  _volumeState() {
    return this._hass?.states[this._volumeEntity()];
  }

  _call(service, data = {}, entity = this._config.entity) {
    this._hass?.callService("media_player", service, { entity_id: entity, ...data });
  }

  /** How far through the song, in seconds, now. */
  _position(s) {
    const a = s?.attributes || {};
    let pos = Number(a.media_position);
    if (!Number.isFinite(pos)) return NaN;
    if (s.state === "playing" && a.media_position_updated_at) {
      pos += (Date.now() - new Date(a.media_position_updated_at).getTime()) / 1000;
    }
    const d = Number(a.media_duration);
    return Number.isFinite(d) && d > 0 ? Math.min(pos, d) : pos;
  }

  _progress(s) {
    const d = Number(s?.attributes.media_duration);
    const p = this._position(s);
    return Number.isFinite(d) && d > 0 && Number.isFinite(p) ? p / d : 0;
  }

  _update() {
    if (!this._el || !this._hass) return;
    const s = this._state();
    const a = s?.attributes || {};
    const playing = s?.state === "playing";
    const off = !s || ["off", "unavailable", "unknown"].includes(s.state);
    this._el.card.classList.toggle("off", off);
    this._el.state.textContent = !s ? "Not found" : { playing: "Playing", paused: "Paused", idle: "Stopped", off: "Off", unavailable: "Unavailable" }[s.state] || s.state;
    this._el.state.classList.toggle("on", playing);
    this._el.dur.textContent = clock(Number(a.media_duration));
    this._el.source.textContent = a.source || a.app_name || "-";
    this._el.speaker.textContent = this._config.name || a.friendly_name || "-";
    this._el.play.querySelector("ha-icon").setAttribute("icon", playing ? "mdi:pause" : "mdi:play");
    this._el.play.title = playing ? "Pause" : "Play";
    this._el.play.setAttribute("aria-label", this._el.play.title);
    for (const b of [this._el.prev, this._el.play, this._el.next]) b.disabled = off;

    const v = this._volumeState();
    const level = Number(v?.attributes.volume_level);
    if (!this._dragging) {
      this._el.level.value = Number.isFinite(level) ? Math.round(level * 100) : 0;
      this._el.vol.textContent = Number.isFinite(level) ? Math.round(level * 100) : "-";
    }
    this._el.level.disabled = !Number.isFinite(level);
    const muted = Boolean(v?.attributes.is_volume_muted);
    this._el.mute.querySelector("ha-icon").setAttribute("icon", muted ? "mdi:volume-off" : level < 0.34 ? "mdi:volume-low" : level < 0.67 ? "mdi:volume-medium" : "mdi:volume-high");

    const title = a.media_title || (off ? "" : "Nothing playing");
    const sub = [a.media_artist, a.media_album_name].filter(Boolean).join(", ");
    const cover = a.entity_picture_local || a.entity_picture || "";
    const key = [this._config.shell, title, sub, cover, this._k, Boolean(this._parts)].join("|");
    if (key !== this._labelKey) {
      this._labelKey = key;
      this._drawFront(title, sub, cover, a.media_album_name || title);
    }
    this._playing = playing;
    this._tick();
    this._loop();
  }

  _loop() {
    if (!this._live || !this._playing || this._raf) return;
    let last = performance.now();
    const step = (now) => {
      this._raf = 0;
      if (!this._live || !this._playing) return;
      const s = this._state();
      const [l, r] = rollSizes(this._progress(s));
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      // both reels turn anticlockwise to play, as on a real deck; the emptier one turns faster
      this._angle[0] = (this._angle[0] - dt * 17000 / l) % 360;
      this._angle[1] = (this._angle[1] - dt * 17000 / r) % 360;
      this._tick();
      this._raf = requestAnimationFrame(step);
    };
    this._raf = requestAnimationFrame(step);
  }

  /** The moving parts and the readouts that change as the song goes on. */
  _tick() {
    const s = this._state();
    const pos = this._position(s);
    this._el.pos.textContent = clock(pos);
    this._el.mark.style.left = `${(this._progress(s) * 100).toFixed(2)}%`;
    this._drawInside(this._progress(s));
  }

  _drawInside(progress) {
    const c = this._el.inside, p = this._parts, k = this._k;
    if (!p || !k) return;
    const g = c.getContext("2d");
    g.setTransform(k, 0, 0, k, 0, 0);
    g.clearRect(0, 0, NATIVE[0], NATIVE[1]);
    // the dark behind the hub holes
    g.fillStyle = "rgb(14,14,15)";
    for (const [cx, cy] of REELS) g.fillRect(cx - HOLE, cy - HOLE, HOLE * 2, HOLE * 2);
    // the window: the liner, lit from above, and the two packs of tape on it
    const [x, y, w, h] = WINDOW;
    g.save();
    g.beginPath();
    g.rect(x, y, w, h);
    g.clip();
    const grad = g.createLinearGradient(0, y, 0, y + h);
    for (let i = 0; i <= 8; i++) {
      const yy = y + (h * i) / 8;
      const m = 1.08 - 0.25 * Math.abs(yy - 264) / 160;
      grad.addColorStop(i / 8, `rgb(${p.liner.map((v) => Math.min(255, Math.round(v * m))).join(",")})`);
    }
    g.fillStyle = grad;
    g.fillRect(x, y, w, h);
    if (p.pack) {
      rollSizes(progress).forEach((r, i) => {
        const [cx, cy] = REELS[i];
        g.drawImage(p.pack, cx - r, cy - r, r * 2, r * 2);
      });
    }
    g.restore();
    // the deck's sprocket inside the tape's spool, each with the light on it, which does not turn
    REELS.forEach(([cx, cy], i) => {
      for (const [part, size] of [["sprocket", 72], ["spool", 120]]) {
        const wheel = this._wheel(part, size, this._angle[i]);
        if (wheel) g.drawImage(wheel, cx - size / 2, cy - size / 2, size, size);
      }
    });
  }

  _wheel(part, size, angle) {
    const p = this._parts;
    if (!p[part]) return null;
    this._wheels ||= {};
    const px = Math.max(1, Math.round(size * this._k));
    let c = this._wheels[part];
    if (!c || c.width !== px) { c = this._wheels[part] = document.createElement("canvas"); c.width = c.height = px; }
    const g = c.getContext("2d");
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalCompositeOperation = "source-over";
    g.clearRect(0, 0, px, px);
    const turn = () => { g.translate(px / 2, px / 2); g.rotate((angle * Math.PI) / 180); g.drawImage(p[part], -px / 2, -px / 2, px, px); g.setTransform(1, 0, 0, 1, 0, 0); };
    turn();
    if (p.light) {
      g.globalCompositeOperation = "multiply";
      g.drawImage(p.light, 0, 0, px, px);
      g.globalCompositeOperation = "destination-in";
      turn();
    }
    g.globalCompositeOperation = "source-over";
    return c;
  }

  async _drawFront(title, sub, coverUrl, lookKey) {
    const p = this._parts, k = this._k;
    if (!p || !k) return;
    const ticket = (this._frontTicket = (this._frontTicket || 0) + 1);
    const look = lookFor(lookKey || title || "tape");
    const art = this._art;
    const [shape, wear, under, cover] = await Promise.all([
      load(`${art}/labels/shape${look.stage}${look.n}.png`), load(`${art}/labels/wear${look.stage}${look.n}.png`),
      load(`${art}/labels/under${look.stage}${look.n}.png`), coverUrl ? load(this._hass.hassUrl ? this._hass.hassUrl(coverUrl) : coverUrl) : null,
    ]);
    if (ticket !== this._frontTicket) return;

    // the paper label, at the art's size
    const paper = document.createElement("canvas");
    paper.width = Math.round(FACE[0] * k);
    paper.height = Math.round(FACE[1] * k);
    const g = paper.getContext("2d");
    g.setTransform(k, 0, 0, k, 0, 0);
    g.fillStyle = CREAM;
    g.fillRect(0, 0, FACE[0], FACE[1]);
    if (cover) {
      const s = Math.max(FACE[0] / cover.width, FACE[1] / cover.height);
      const w = cover.width * s, h = cover.height * s;
      g.drawImage(cover, (FACE[0] - w) / 2, (FACE[1] - h) / 2, w, h);
    } else {
      this._printed(g, TAPES[crc32(title || "") % TAPES.length]);
    }
    const [sx, sy, sw, sh] = STRIP;
    if (cover) {
      g.fillStyle = CREAM;
      g.beginPath(); g.roundRect(sx, sy, sw, sh, 4); g.fill();
      g.strokeStyle = "rgb(150,136,116)"; g.lineWidth = 1;
      g.beginPath(); g.roundRect(sx + 0.5, sy + 0.5, sw - 1, sh - 1, 4); g.stroke();
    }
    const flipped = (img, mode) => {
      if (!img) return;
      g.save();
      g.globalCompositeOperation = mode;
      if (look.flip) { g.translate(FACE[0], 0); g.scale(-1, 1); }
      g.drawImage(img, 0, 0, FACE[0], FACE[1]);
      g.restore();
    };
    flipped(wear, "source-over");
    this._words(g, title, sub);
    flipped(shape, "destination-in");

    // the shell, cut out by its mask, then the label's shadow and the label on it
    const c = this._el.front;
    const f = c.getContext("2d");
    f.setTransform(1, 0, 0, 1, 0, 0);
    f.clearRect(0, 0, c.width, c.height);
    if (p.shell) {
      f.drawImage(p.shell, 0, 0, c.width, c.height);
      if (p.mask) {
        f.globalCompositeOperation = "destination-in";
        f.drawImage(p.mask, 0, 0, c.width, c.height);
        f.globalCompositeOperation = "source-over";
      }
    }
    f.setTransform(k, 0, 0, k, 0, 0);
    if (under) {
      f.save();
      if (look.flip) { f.translate(PLATE_AT[0] + FACE[0], PLATE_AT[1]); f.scale(-1, 1); f.drawImage(under, 0, 0, FACE[0], FACE[1]); }
      else f.drawImage(under, PLATE_AT[0], PLATE_AT[1], FACE[0], FACE[1]);
      f.restore();
    }
    f.setTransform(1, 0, 0, 1, 0, 0);
    f.drawImage(paper, Math.round(PLATE_AT[0] * k), Math.round(PLATE_AT[1] * k));
  }

  /** What a tape with no artwork looks like: stripes and ruled lines. */
  _printed(g, colour) {
    const [w, h] = FACE;
    const cream = [240, 232, 214];
    [[0.40, 0.13], [0.55, 0.09], [0.66, 0.06], [0.74, 0.03]].forEach(([y, deep], i) => {
      const shade = colour.map((c, j) => Math.round(c + (cream[j] - c) * i * 0.2));
      g.fillStyle = `rgb(${shade.join(",")})`;
      g.fillRect(0, Math.round(h * y), w, Math.round(h * deep));
    });
    g.strokeStyle = "rgb(176,164,144)";
    g.lineWidth = 1;
    for (const y of [0.86, 0.94]) {
      g.beginPath(); g.moveTo(40, Math.round(h * y) + 0.5); g.lineTo(w - 40, Math.round(h * y) + 0.5); g.stroke();
    }
  }

  _words(g, title, sub) {
    const [sx, sy, sw, sh] = STRIP;
    const family = '"DejaVu Sans", Verdana, "Segoe UI", Roboto, sans-serif';
    g.textBaseline = "middle";
    g.fillStyle = RED;
    g.font = `bold 40px ${family}`;
    const side = g.measureText("A").width;
    g.fillText("A", sx + sw - 18 - side, sy + sh / 2 + 1);
    const x = sx + 18;
    const room = sx + sw - 36 - side - x;
    const fit = (text) => {
      if (g.measureText(text).width <= room) return text;
      let lo = 0, hi = text.length;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if (g.measureText(text.slice(0, mid).trimEnd() + "...").width <= room) lo = mid; else hi = mid - 1;
      }
      return text.slice(0, lo).trimEnd() + "...";
    };
    g.textBaseline = "top";
    if (sub) {
      g.fillStyle = INK; g.font = `bold 28px ${family}`;
      g.fillText(fit(title), x, sy + 10);
      g.fillStyle = SUB; g.font = `19px ${family}`;
      g.fillText(fit(sub), x, sy + 50);
    } else {
      g.fillStyle = INK; g.font = `bold 28px ${family}`;
      g.textBaseline = "middle";
      g.fillText(fit(title), x, sy + sh / 2);
    }
  }
}

if (!customElements.get("tapedeck-card")) {
  customElements.define("tapedeck-card", TapeDeckCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "tapedeck-card",
    name: "Tape Deck",
    description: "A media player drawn as a Tape Deck cassette: real shell, worn label with the cover, turning reels.",
    preview: false,
  });
  console.info(`%c TAPEDECK-CARD %c ${VERSION} `, "background:#ff961e;color:#1a1206;font-weight:700", "background:#222;color:#ddd");
}
