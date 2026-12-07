/* brick-ui native core: the pixel work of the looks, in C. Python keeps the logic; brick_ui/native/__init__.py
 * loads this with ctypes and falls back to the pygame code when it is missing or its self-check fails.
 *
 * Build (zig 0.17.0, see tools/build_native.sh for every target):
 *   zig cc -O3 -shared -fPIC -fno-sanitize=all -s -o _bui_native.so _bui_native.c
 *
 * Every function works in place on 32-bit pygame surfaces (4 bytes a pixel, rows `pitch` bytes apart). The four
 * bytes of a pixel are treated as four lanes, all the same way, so the channel order does not matter; colours
 * come in already in the surface's layout. Rects are in pixels of the surface they name and are already clipped
 * by the caller. `threads` splits the rows into bands, one thread each (ctypes lets go of the GIL for the call).
 *
 * VFD (brick_ui/looks/vfd.py): the frame is multiplied by the mesh ("lit"), shrunk to 1/8 ("near", the mean of
 * the even pixels of each 8 x 8 cell) and 1/32 ("far", the mean of 4 x 4 near cells, times FAR_GLOW), combined
 * ("comb" = near x NEAR_GLOW + far grown 4x + glass, at 1/8), and comb grown back to full size is added to lit
 * ("out"), then the wires. Each step takes a rect, so a partial finish redoes exactly what a whole one would. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#define EXPORT __declspec(dllexport)
#else
#include <pthread.h>
#define EXPORT __attribute__((visibility("default")))
#endif

#define VERSION 1

EXPORT int bn_version(void) { return VERSION; }

/* ------------------------------------------------------------------------------------------- threads --- */
typedef void (*band_fn)(void *ctx, int y0, int y1);
typedef struct { band_fn fn; void *ctx; int y0, y1; } job_t;

#ifdef _WIN32
static DWORD WINAPI run_job(LPVOID a) { job_t *j = a; j->fn(j->ctx, j->y0, j->y1); return 0; }
#else
static void *run_job(void *a) { job_t *j = a; j->fn(j->ctx, j->y0, j->y1); return 0; }
#endif

/* rows y0..y1 in n bands of whole `align` rows (from y0); the calling thread does the last band. A thread that
 * cannot be started has its band done by the calling thread. */
static void bands(int n, band_fn fn, void *ctx, int y0, int y1, int align) {
    int units = (y1 - y0 + align - 1) / align;
    if (n > units) n = units;
    if (n > 8) n = 8;
    if (n <= 1) { fn(ctx, y0, y1); return; }
    job_t jobs[8];
    int started[8] = {0};
#ifdef _WIN32
    HANDLE th[8];
#else
    pthread_t th[8];
#endif
    int done = 0;
    for (int i = 0; i < n; i++) {
        int take = (units - done) / (n - i);
        jobs[i].fn = fn; jobs[i].ctx = ctx;
        jobs[i].y0 = y0 + done * align;
        done += take;
        jobs[i].y1 = i == n - 1 ? y1 : y0 + done * align;
    }
    for (int i = 0; i < n - 1; i++) {
#ifdef _WIN32
        th[i] = CreateThread(0, 0, run_job, &jobs[i], 0, 0);
        started[i] = th[i] != 0;
#else
        started[i] = pthread_create(&th[i], 0, run_job, &jobs[i]) == 0;
#endif
        if (!started[i]) run_job(&jobs[i]);
    }
    run_job(&jobs[n - 1]);
    for (int i = 0; i < n - 1; i++) {
        if (!started[i]) continue;
#ifdef _WIN32
        WaitForSingleObject(th[i], INFINITE);
        CloseHandle(th[i]);
#else
        pthread_join(th[i], 0);
#endif
    }
}

/* ------------------------------------------------------------------------------------------ helpers --- */
static inline uint8_t sat(int v) { return v > 255 ? 255 : (uint8_t)v; }

/* d = d x m / 255 as pygame's BLEND_MULT does it: (d * m + 255) >> 8 */
static void mul_row(uint8_t *restrict d, const uint8_t *restrict s, const uint8_t *restrict m, int n) {
    for (int i = 0; i < n; i++) d[i] = (uint8_t)((s[i] * m[i] + 255) >> 8);
}

/* in place: d = d x m / 255 (one pointer read and written, so restrict still holds) */
static void mul_in(uint8_t *restrict d, const uint8_t *restrict m, int n) {
    for (int i = 0; i < n; i++) d[i] = (uint8_t)((d[i] * m[i] + 255) >> 8);
}

static void add_in(uint8_t *restrict d, const uint8_t *restrict g, int n) {
    for (int i = 0; i < n; i++) {
        int v = d[i] + g[i];
        d[i] = (uint8_t)(v > 255 ? 255 : v);
    }
}

static void add_sat(uint8_t *restrict d, const uint8_t *restrict a, const uint8_t *restrict b, int n) {
    for (int i = 0; i < n; i++) {
        int v = a[i] + b[i];
        d[i] = (uint8_t)(v > 255 ? 255 : v);
    }
}

#define ROW(base, pitch, y) ((uint8_t *)(base) + (size_t)(y) * (pitch))

/* --------------------------------------------------------------------------------------------- VFD --- */
typedef struct {
    uint8_t *dst; int dpitch;            /* out: the finished frame; lit: where lit goes */
    const uint8_t *src; int spitch;      /* lit: the frame as drawn */
    uint8_t *copy; int cpitch;           /* lit: also kept here when not 0 */
    const uint8_t *mesh; int mpitch, mrows;
    uint32_t *sums; int sw;              /* lit: near cells' sums (whole frame only), sw cells a row */
    const uint8_t *comb; int compitch, cw, ch;
    int x, w;                            /* the columns of the rect */
    int wire_first, wire_step, wire_keep, wire_light;
} vfd_t;

static void lit_band(void *c, int y0, int y1) {
    vfd_t *v = c;
    for (int y = y0; y < y1; y++) {
        uint8_t *d = ROW(v->dst, v->dpitch, y) + v->x * 4;
        const uint8_t *s = ROW(v->src, v->spitch, y) + v->x * 4;
        const uint8_t *m = ROW(v->mesh, v->mpitch, y % v->mrows) + v->x * 4;
        if (d == s) {
            mul_in(d, m, v->w * 4);
        } else {
            mul_row(d, s, m, v->w * 4);
        }
        if (v->copy) memcpy(ROW(v->copy, v->cpitch, y) + v->x * 4, d, (size_t)v->w * 4);
        if (v->sums && !(y & 1)) {
            uint32_t *acc = v->sums + (size_t)(y / 8) * v->sw * 4;
            for (int x = 0; x < v->w; x += 2) {
                uint32_t *a = acc + ((v->x + x) / 8) * 4;
                const uint8_t *p = d + x * 4;
                a[0] += p[0]; a[1] += p[1]; a[2] += p[2]; a[3] += p[3];
            }
        }
    }
}

/* dst = src x mesh in the rect (dst may be src); the mesh is `mrows` rows of the whole width, repeated down.
 * copy: when not 0, lit is also written there. */
EXPORT int vfd_lit(uint8_t *dst, int dpitch, const uint8_t *src, int spitch, uint8_t *copy, int cpitch,
                   const uint8_t *mesh, int mpitch, int mrows, int x, int y, int w, int h, int threads) {
    vfd_t v;
    memset(&v, 0, sizeof v);
    v.dst = dst; v.dpitch = dpitch; v.src = src; v.spitch = spitch; v.copy = copy; v.cpitch = cpitch;
    v.mesh = mesh; v.mpitch = mpitch; v.mrows = mrows; v.x = x; v.w = w;
    bands(threads, lit_band, &v, y, y + h, 1);
    return 0;
}

/* near cells (cx, cy, cw, ch), in 1/8 units, from lit: the mean of the 16 even pixels of each 8 x 8 cell */
EXPORT int vfd_near(const uint8_t *lit, int lpitch, uint8_t *near_, int npitch, int cx, int cy, int cw, int ch) {
    for (int j = cy; j < cy + ch; j++) {
        uint8_t *out = ROW(near_, npitch, j);
        for (int i = cx; i < cx + cw; i++) {
            int s[4] = {0, 0, 0, 0};
            for (int a = 0; a < 8; a += 2) {
                const uint8_t *r = ROW(lit, lpitch, j * 8 + a) + i * 32;
                for (int b = 0; b < 8; b += 2)
                    for (int k = 0; k < 4; k++) s[k] += r[b * 4 + k];
            }
            for (int k = 0; k < 4; k++) out[i * 4 + k] = (uint8_t)((s[k] + 8) >> 4);
        }
    }
    return 0;
}

/* far cells (fx, fy, fw, fh), in 1/32 units: the mean of 4 x 4 near cells, times far_mul (BLEND_MULT) */
EXPORT int vfd_far(const uint8_t *near_, int npitch, uint8_t *far_, int fpitch, int fx, int fy, int fw, int fh,
                   int far_mul) {
    for (int j = fy; j < fy + fh; j++)
        for (int i = fx; i < fx + fw; i++)
            for (int k = 0; k < 4; k++) {
                int s = 0;
                for (int a = 0; a < 4; a++) {
                    const uint8_t *r = ROW(near_, npitch, j * 4 + a) + i * 16 + k;
                    s += r[0] + r[4] + r[8] + r[12];
                }
                ROW(far_, fpitch, j)[i * 4 + k] = (uint8_t)((((s + 8) >> 4) * far_mul + 255) >> 8);
            }
    return 0;
}

/* comb cells (cx, cy, cw, ch), in 1/8 units: near x near_mul + far grown 4x (far pixel i lands on near pixel
 * 1 + 4i, linear between; black before 1 and from the last far pixel on, as areas.up) + glass. fw, fh: far's size. */
EXPORT int vfd_comb(const uint8_t *near_, int npitch, const uint8_t *far_, int fpitch, int fw, int fh,
                    const uint8_t *glass, int gpitch, uint8_t *comb, int cpitch, int cx, int cy, int cw, int ch,
                    int near_mul) {
    for (int y = cy; y < cy + ch; y++) {
        int ty = y - 1, gy = ty >= 0 ? ty / 4 : -1, wy = ty >= 0 ? ty % 4 : 0;
        int yin = ty >= 0 && gy < fh - 1;
        for (int x = cx; x < cx + cw; x++) {
            int tx = x - 1, gx = tx >= 0 ? tx / 4 : -1, wx = tx >= 0 ? tx % 4 : 0;
            int in = yin && tx >= 0 && gx < fw - 1;
            for (int k = 0; k < 4; k++) {
                int g = 0;
                if (in) {
                    const uint8_t *r0 = ROW(far_, fpitch, gy) + gx * 4 + k;
                    const uint8_t *r1 = wy ? r0 + fpitch : r0;
                    int b = wx ? 4 : 0;
                    g = ((r0[0] * (4 - wx) + r0[b] * wx) * (4 - wy) + (r1[0] * (4 - wx) + r1[b] * wx) * wy + 8) >> 4;
                }
                int n = (ROW(near_, npitch, y)[x * 4 + k] * near_mul + 255) >> 8;
                ROW(comb, cpitch, y)[x * 4 + k] = sat(n + g + ROW(glass, gpitch, y)[x * 4 + k]);
            }
        }
    }
    return 0;
}

/* The glow for half-size row hy, half columns hx0..hx1-1, into g (4 bytes each): comb grown 4x, comb pixel i on
 * half pixel 1 + 4i, linear between (rows first, then columns, each rounded); black before 1 and from the last
 * comb pixel on, as areas.up (smoothscale to n * (k - 1) leaves the last one out). */
static void glow_row(const vfd_t *v, int hy, int hx0, int hx1, uint8_t *g) {
    memset(g, 0, (size_t)(hx1 - hx0) * 4);
    int ty = hy - 1;
    if (ty < 0) return;
    int cy = ty / 4, wy = ty % 4;
    if (cy >= v->ch - 1) return;
    const uint8_t *r0 = ROW(v->comb, v->compitch, cy), *r1 = wy ? r0 + v->compitch : r0;
    for (int hx = hx0 < 1 ? 1 : hx0; hx < hx1; hx++) {
        int tx = hx - 1, cx = tx / 4, wx = tx % 4;
        if (cx >= v->cw - 1) break;
        int b = wx ? 4 : 0;
        uint8_t *o = g + (hx - hx0) * 4;
        for (int k = 0; k < 4; k++) {
            int i = cx * 4 + k;
            int a = (r0[i] * (4 - wy) + r1[i] * wy + 2) >> 2;
            int c = (r0[i + b] * (4 - wy) + r1[i + b] * wy + 2) >> 2;
            o[k] = (uint8_t)((a * (4 - wx) + c * wx + 2) >> 2);
        }
    }
}

static void out_band(void *c, int y0, int y1) {
    vfd_t *v = c;
    int hx0 = v->x / 2, hx1 = (v->x + v->w + 1) / 2;
    uint8_t *half = malloc((size_t)(hx1 - hx0) * 4), *full = malloc((size_t)(hx1 - hx0) * 8);
    if (!half || !full) { free(half); free(full); return; }
    int last = -1;
    for (int y = y0; y < y1; y++) {
        if (y / 2 != last) {
            last = y / 2;
            glow_row(v, last, hx0, hx1, half);
            const uint32_t *h32 = (const uint32_t *)half;
            uint32_t *f32 = (uint32_t *)full;
            for (int i = 0; i < hx1 - hx0; i++) f32[2 * i] = f32[2 * i + 1] = h32[i];
        }
        uint8_t *d = ROW(v->dst, v->dpitch, y) + v->x * 4;
        const uint8_t *l = ROW(v->src, v->spitch, y) + v->x * 4;
        const uint8_t *g = full + (v->x - hx0 * 2) * 4;
        if (d == l) {
            add_in(d, g, v->w * 4);
        } else {
            add_sat(d, l, g, v->w * 4);
        }
        if (y >= v->wire_first && (y - v->wire_first) % v->wire_step == 0)
            for (int i = 0; i < v->w * 4; i++) d[i] = sat(((d[i] * v->wire_keep + 255) >> 8) + v->wire_light);
    }
    free(half);
    free(full);
}

/* reuse frames: lit and out in one pass over each row (the glow is not worked out again) */
static void lit_out_band(void *c, int y0, int y1) {
    vfd_t *v = c;
    for (int y = y0; y < y1; y++)
        mul_in(ROW(v->dst, v->dpitch, y), ROW(v->mesh, v->mpitch, y % v->mrows), v->w * 4);
    out_band(c, y0, y1);
}

/* dst = lit + comb grown 8x (to half size by vfd's rule, then each half pixel twice), then the wires (rows
 * wire_first + k * wire_step: x wire_keep (BLEND_MULT), + wire_light), in the rect. dst may be lit.
 * cw, ch: comb's size. */
EXPORT int vfd_out(uint8_t *dst, int dpitch, const uint8_t *lit, int lpitch, const uint8_t *comb, int cpitch,
                   int cw, int ch, int x, int y, int w, int h, int wire_first, int wire_step, int wire_keep,
                   int wire_light, int threads) {
    vfd_t v;
    memset(&v, 0, sizeof v);
    v.dst = dst; v.dpitch = dpitch; v.src = lit; v.spitch = lpitch; v.comb = comb; v.compitch = cpitch;
    v.cw = cw; v.ch = ch; v.x = x; v.w = w;
    v.wire_first = wire_first; v.wire_step = wire_step > 0 ? wire_step : 1 << 30;
    v.wire_keep = wire_keep; v.wire_light = wire_light;
    bands(threads, out_band, &v, y, y + h, 2);
    return 0;
}

/* The whole frame, in place, in two passes over it: lit (and, if glow, near's sums at once), then out. With glow
 * the near, far and comb layers are worked out afresh (and kept by the caller); without, the comb given is used.
 * copy: when not 0, lit is also kept there. w and h: whole 32 px cells. Returns 0, or -1 for a bad size. */
EXPORT int vfd_whole(uint8_t *px, int pitch, int w, int h, uint8_t *copy, int cpitch, const uint8_t *mesh,
                     int mpitch, int mrows, int glow, uint8_t *near_, int npitch, uint8_t *far_, int fpitch,
                     uint8_t *comb, int compitch, const uint8_t *glass, int gpitch, int near_mul, int far_mul,
                     int wire_first, int wire_step, int wire_keep, int wire_light, int threads) {
    if (w <= 0 || h <= 0 || w % 32 || h % 32) return -1;
    int nw = w / 8, nh = h / 8;
    vfd_t v;
    memset(&v, 0, sizeof v);
    v.dst = px; v.dpitch = pitch; v.src = px; v.spitch = pitch; v.copy = copy; v.cpitch = cpitch;
    v.mesh = mesh; v.mpitch = mpitch; v.mrows = mrows; v.x = 0; v.w = w; v.sw = nw;
    if (!glow && !copy) {  /* the glow kept from before: one pass, row by row */
        v.comb = comb; v.compitch = compitch; v.cw = nw; v.ch = nh;
        v.wire_first = wire_first; v.wire_step = wire_step > 0 ? wire_step : 1 << 30;
        v.wire_keep = wire_keep; v.wire_light = wire_light;
        bands(threads, lit_out_band, &v, 0, h, 2);
        return 0;
    }
    if (glow) {
        v.sums = calloc((size_t)nw * nh * 4, sizeof(uint32_t));
        if (!v.sums) return -2;
    }
    bands(threads, lit_band, &v, 0, h, 8);  /* bands of whole cells, so no two threads add to one cell */
    if (glow) {
        for (int j = 0; j < nh; j++)
            for (int i = 0; i < nw * 4; i++) ROW(near_, npitch, j)[i] = (uint8_t)((v.sums[(size_t)j * nw * 4 + i] + 8) >> 4);
        free(v.sums);
        vfd_far(near_, npitch, far_, fpitch, 0, 0, w / 32, h / 32, far_mul);
        vfd_comb(near_, npitch, far_, fpitch, w / 32, h / 32, glass, gpitch, comb, compitch, 0, 0, nw, nh, near_mul);
    }
    return vfd_out(px, pitch, px, pitch, comb, compitch, nw, nh, 0, 0, w, h, wire_first, wire_step, wire_keep,
                   wire_light, threads);
}
