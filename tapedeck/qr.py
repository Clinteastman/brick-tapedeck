"""A small QR code maker: one size (version 3, level L), up to 53 bytes. Enough for an address."""

SIZE = 29
DATA, CHECK = 55, 15
LIMIT = 53

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a, b):
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _check_bytes(data):
    gen = [1]
    for i in range(CHECK):
        gen = [a ^ b for a, b in zip([*gen, 0], [0, *(_mul(g, _EXP[i]) for g in gen)])]
    rest = list(data) + [0] * CHECK
    for i in range(len(data)):
        lead = rest[i]
        for j, g in enumerate(gen):
            rest[i + j] ^= _mul(g, lead)
    return rest[-CHECK:]


def _codewords(text):
    raw = text.encode()
    if len(raw) > LIMIT:
        raise ValueError("too long for this QR code")
    bits = f"0100{len(raw):08b}" + "".join(f"{b:08b}" for b in raw)
    bits += "0" * min(4, DATA * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i : i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(DATA - len(data))]
    return data + _check_bytes(data)


def matrix(text):
    """Rows of True (dark) and False."""
    grid = [[None] * SIZE for _ in range(SIZE)]

    def put(y, x, dark):
        if 0 <= y < SIZE and 0 <= x < SIZE:
            grid[y][x] = dark

    for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):
        for y in range(-1, 8):
            for x in range(-1, 8):
                ring = max(abs(y - 3), abs(x - 3))
                put(top + y, left + x, ring in (0, 1, 3))
    for y in range(-2, 3):
        for x in range(-2, 3):
            put(22 + y, 22 + x, max(abs(y), abs(x)) != 1)
    for i in range(8, SIZE - 8):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    put(SIZE - 8, 8, True)

    # which error level and mask: level L, mask 0
    value = 0b01000 << 10
    for i in range(4, -1, -1):
        if value >> (i + 10) & 1:
            value ^= 0x537 << i
    form = ((0b01000 << 10) | value) ^ 0x5412
    for i in range(15):
        dark = bool(form >> i & 1)
        # down the side of the top left corner, then along the bottom
        put(*((i, 8) if i < 6 else (i + 1, 8) if i < 8 else (SIZE - 15 + i, 8)), dark)
        # along the top right, then across the top left
        put(*((8, SIZE - 1 - i) if i < 8 else (8, 7) if i == 8 else (8, 14 - i)), dark)

    bits = [w >> (7 - n) & 1 for w in _codewords(text) for n in range(8)]
    at, x, up = 0, SIZE - 1, True
    while x > 0:
        if x == 6:
            x -= 1
        for step in range(SIZE):
            y = SIZE - 1 - step if up else step
            for col in (x, x - 1):
                if grid[y][col] is None:
                    bit = bits[at] if at < len(bits) else 0
                    at += 1
                    grid[y][col] = bool(bit) ^ ((y + col) % 2 == 0)
        x, up = x - 2, not up
    return grid
