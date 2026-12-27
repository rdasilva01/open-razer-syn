// Keyboard, keypad, headset, mouse mat and a generic device.
#pragma once
#include "tracer.h"
#include <string>

namespace keyboard {
enum { CASE, KEY, KNOB, ROLLER, REST };
struct Key { float x, y, hx, hy; int round; };
static std::vector<Key> keys; static std::vector<short> nearest; static std::vector<uint8_t> print;
static float W, H, rest_depth; static int pw, ph; static bool roller;
static const float PX = 8, M = 9, TOP = 13;                         // legend pixels per mm, margins
static int tw, th;

static float key2(const Key &k, float x, float y, float in) {
    if (k.round) return len2(x - k.x, y - k.y) - k.hx + in;
    return rect2(x - k.x, y - k.y, k.hx - in, k.hy - in, 1.7f);
}
static bool load(const char *layout, const char *legends) {         // files written by make_art.py
    FILE *f = std::fopen(layout, "r"); if (!f) return false;
    int r, has; if (std::fscanf(f, "%f %f %f %d", &W, &H, &rest_depth, &has) != 4) return false; roller = has;
    Key k; while (std::fscanf(f, "%f %f %f %f %d", &k.x, &k.y, &k.hx, &k.hy, &r) == 5) { k.round = r; keys.push_back(k); }
    std::fclose(f);
    f = std::fopen(legends, "rb"); if (!f) return false; int size[2]; if (std::fread(size, 4, 2, f) != 2) return false;
    pw = size[0]; ph = size[1]; print.resize((size_t)pw * ph); if (std::fread(print.data(), 1, print.size(), f) != print.size()) return false; std::fclose(f);
    tw = W + 60; th = H + 60; nearest.resize(tw * th);
    for (int j = 0; j < th; j++) for (int i = 0; i < tw; i++) {
        float best = 1e9; for (size_t n = 0; n < keys.size(); n++) { float d = key2(keys[n], i - 29.5f, 30.5f - j, 0); if (d < best) best = d, nearest[j * tw + i] = n; }
    }
    return true;
}
static const Key &at(float x, float y) {
    return keys[nearest[(int)clampf(30 - y, 0, th - 1) * tw + (int)clampf(x + 30, 0, tw - 1)]];
}
static float sdf(V p, int *id) {                                    // x to the right, rows go towards -y
    float cy = (TOP - H - M) / 2, hy = (H + M + TOP) / 2, hx = W / 2 + M;
    float r = smax(rect2(p.x - W / 2, p.y - cy, hx, hy, 5), std::fabs(p.z - 4) - 4.f, 1.6f); int part = CASE;
    float well = rect2(p.x - W / 2, p.y + H / 2, W / 2 + 1.6f, H / 2 + 1.6f, 2.f);
    r = smax(r, -std::max(well, 5.6f - p.z), .8f);
    const Key &k = at(p.x, p.y);
    if (k.round) {
        float d = smax(key2(k, p.x, p.y, 0), std::fabs(p.z - 7) - 3.5f, 1.2f) + .5f * bump(len2(p.x - k.x, p.y - k.y) - k.hx * .62f, .4f);
        if (d < r) { r = d; part = KNOB; }
    } else {
        float up = clampf((p.z - 7.2f) / 9.3f, 0, 1), dx = (p.x - k.x) / std::max(k.hx - 2.8f, 1.f);
        float side = key2(k, p.x, p.y, 2.7f * up) * .95f, topz = 16.0f + .55f * std::min(dx * dx, 1.3f) * (k.hx < 15);
        float d = smax(side, std::max(p.z - topz, 7.2f - p.z), 1.1f);
        if (d < r) { r = d; part = KEY; }
    }
    if (roller) {
        V q = {p.x - W + 34, p.y - 7.5f, p.z - 8}; float a = std::atan2(q.y, q.z);
        float d = smax(len2(q.y, q.z) - 5.2f - .22f * std::cos(a * 40), std::fabs(q.x) - 24, .8f) * .9f;
        r = smax(r, -box3(q, {25.2f, 6.2f, 9}, .8f), .5f);
        if (d < r) { r = d; part = ROLLER; }
    }
    if (rest_depth > 0) {
        V q = {p.x - W / 2, p.y + H + M + rest_depth / 2 - 1, p.z}; float hump = 13 - 5.5f * std::pow(std::fabs(q.y) / (rest_depth / 2), 2.f);
        float d = smax(rect2(q.x, q.y, hx, rest_depth / 2, 9), std::max(p.z - hump, -p.z), 3.f) * .9f;
        if (d < r) { r = d; part = REST; }
    }
    if (id) *id = part;
    return r;
}
static Material material(V p, V n, int id) {
    float grain = noise(p * 7.f) - .5f;
    if (id == KEY) {
        Material m = {{.0105f, .011f, .012f}, .40f + grain * .05f};
        int u = p.x * PX, v = -p.y * PX;
        if (n.z > .75f && u >= 0 && v >= 0 && u < pw && v < ph) { float ink = print[(size_t)v * pw + u] / 255.f; m.light = 1.5f * ink; m.albedo = m.albedo + V{.10f, .10f, .10f} * ink; }
        return m;
    }
    if (id == KNOB) return {{.03f, .031f, .033f}, .26f, .35f};
    if (id == ROLLER) return {{.04f, .041f, .043f}, .30f, .40f};
    if (id == REST) return {{.013f, .0135f, .0145f}, .58f + grain * .1f};
    Material m = {{.012f, .0125f, .0135f}, .36f + .10f * (noise({p.x * .6f, p.y * 14, 0}) - .5f), .05f};
    if (p.z < 6.6f && n.z > .5f && p.x > -1 && p.x < W + 1 && p.y < 1 && p.y > -H - 1) {      // light between the keys
        const Key &k = at(p.x, p.y); float d = len2((p.x - k.x) / std::max(k.hx * .8f, 9.f), (p.y - k.y) / 11);
        float gap = std::max(key2(k, p.x, p.y, 0), 0.f);
        m.light = k.round ? .1f : (.35f + 1.5f * std::exp(-d * d * .9f)) * std::exp(-gap * gap / 7);
    }
    if (std::fabs(n.z) < .35f && std::fabs(p.z - 2.6f) < .65f && rest_depth == 0) m.light = 1.6f;    // strip around the edge
    return m;
}
static Scene scene() {
    float bottom = -H - M - rest_depth; bool pad = rest_depth > 0;
    Scene s = {sdf, material, {-M - 1, bottom - 1, 0}, {W + M + 1, TOP + 1, 20}, {W / 2, (TOP + bottom) / 2, 5}, 1500, pad ? 200.f : 190.f, pad ? 50.f : 50.f, 0, 1400, 700,
               {W / 2, (TOP + bottom) / 2, 0}, W * .62f, H * .95f};
    s.fov = pad ? 9.0f : 11.4f; if (pad) { s.width = 900; s.height = 900; }
    return s;
}
}

namespace headset {
enum { SHELL, PLATE, CUSHION, BAND, PAD, STEEL, FOAM };
static V cup(V p) {                                                 // into the space of one ear cup; x points outwards
    p.x = std::fabs(p.x) - 79; p.z -= 51;
    float a = .10f, b = .07f, c = std::cos(a), s = std::sin(a);
    p = {c * p.x + s * p.y, -s * p.x + c * p.y, p.z}; c = std::cos(b); s = std::sin(b);
    return {c * p.x + s * p.z, p.y, -s * p.x + c * p.z};
}
static float sdf(V p, int *id) {
    int part = SHELL; V q = cup(p); float oval = ellipse2(q.y, q.z, 40, 49);
    float r = smax(oval + 5.f * step3(6, 18, q.x) * step3(6, 18, q.x), std::fabs(q.x - 6) - 11.5f, 5.f) + .55f * bump(q.x - 1.5f, .35f);      // shell
    float face = ellipse2(q.y, q.z + 2, 28, 37);
    if (q.x > 10) { r += .7f * bump(face, .40f); if (face < 0) part = PLATE; }
    float ring = ellipse2(q.y, q.z, 26, 35), weave = .10f * std::sin(q.z * 3.3f) * std::sin(std::atan2(q.z, q.y) * 110);
    float d = (len2(ring * .92f, (q.x + 15) * 1.05f) - 11.5f + weave) * .85f;
    if (d < r) { r = d; part = CUSHION; }

    float ax = std::fabs(p.x), high = p.z - 92;                     // headband
    float arc = high > 0 ? ellipse2(p.x, high, 88, 92) : ax - 88, along = std::atan2(high, ax);
    float half = mixf(9.5f, 16.f, step3(0, 1.1f, along)); bool upper = p.z > 62;
    if (upper) {
        float seam = .5f * bump(along - .34f, .006f) + .5f * bump(along - .16f, .006f);
        d = smax(std::fabs(arc) - 3.6f, std::fabs(p.y) - half, 2.6f) * .85f + seam; d = smax(d, 62 - p.z, 1.5f);
        if (d < r) { r = d; part = BAND; }
        if (high > 0) {
            d = smax(std::fabs(arc + 9.5f) - 5.6f, std::fabs(p.y) - half + 2, 5.f) * .8f; d = smax(d, (.52f - along) * 70, 4.f);
            d += .10f * std::sin(along * 190) * std::sin(p.y * 2.4f);
            if (d < r) { r = d; part = PAD; }
        }
    }
    d = box3({ax - 86.5f, p.y, p.z - 88}, {4.2f, 10.5f, 17}, 3.f); if (d < r) { r = d; part = SHELL; }      // joint above the cup

    V a = {93, 24, 26}, b = {100, 62, -2}, c = {66, 104, 14};       // microphone on the wearer's side, a bent arm
    float best = 1e9; V last = a;
    for (int i = 1; i <= 14; i++) {
        float t = i / 14.f; V e = a * ((1 - t) * (1 - t)) + b * (2 * t * (1 - t)) + c * (t * t), pa = p - last, ba = e - last;
        best = std::min(best, len(pa - ba * clampf(dot(pa, ba) / dot(ba, ba), 0, 1))); last = e;
    }
    d = best - 1.9f; if (d < r) { r = d; part = STEEL; }
    V f = norm(c - b), m = p - c - f * 7; float l = dot(m, f); d = (len2(l / 14, len(m - f * l) / 9.5f) - 1) * 8.6f + .25f * (noise(p * 1.6f) - .5f);
    if (d < r) { r = d; part = FOAM; }
    if (id) *id = part;
    return r;
}
static Material material(V p, V n, int id) {
    float grain = noise(p * 7.f) - .5f;
    if (id == CUSHION || id == PAD) return {{.017f, .0175f, .0185f}, .78f + grain * .1f};
    if (id == FOAM) return {{.012f, .012f, .013f}, .95f};
    if (id == STEEL) return {{.02f, .02f, .02f}, .28f, .30f};
    Material m = {{.011f, .0115f, .0125f}, .36f + grain * .05f};
    if (id == PLATE) {
        V q = cup(p); m.rough = .30f; float face = ellipse2(q.y, q.z + 2, 28, 37);
        if (logo(p.x > 0 ? q.y : -q.y, q.z + 2, 24)) { m = {{.05f, .052f, .055f}, .20f, .08f}; m.light = 1.2f; }
        if (face > -1.0f) m.light = 1.0f;
    }
    return m;
}
static Scene scene() { return {sdf, material, {-104, -46, 0}, {112, 122, 190}, {2, 22, 92}, 1300, 38, 13, 10.6f, 1000, 1000, {0, 20, 0}, 115, 80}; }
}

namespace microphone {
enum { SHELL, GRILLE, STAND };
static const float R = 28, HALF = 27, MIDDLE = 107, LOW = -11;      // the body is a pill of 56 x 110 mm on a round stand
static V body(V p) {                                                // into the space of the body, tilted back a little
    p.z -= MIDDLE; float a = .10f, c = std::cos(a), s = std::sin(a);
    return {p.x, c * p.y - s * p.z, s * p.y + c * p.z};
}
static float sdf(V p, int *id) {
    V q = body(p); int part = SHELL;
    float r = len({q.x, q.y, q.z - clampf(q.z, -HALF, HALF)}) - R;
    if (q.z > LOW) {
        part = GRILLE; r += .5f;
        if (r < 2) {                                                // rows of small holes, fewer towards the top
            float v = q.z < HALF ? q.z : HALF + R * std::asin(std::min((q.z - HALF) / R, 1.f)), step = 2.35f;
            int line = std::floor(v / step); float mid = (line + .5f) * step;
            float ring = mid < HALF ? R : R * std::cos(std::min((mid - HALF) / R, 1.55f)), count = std::max(std::floor(6.2832f * ring / 2.7f), 1.f);
            float at = std::atan2(q.y, q.x) / 6.2832f * count + (line & 1) * .5f, du = (at - std::floor(at) - .5f) * 6.2832f * ring / count;
            r += .8f * step3(1.0f, .72f, len2(du, v - mid));
        }
        r *= .8f;
    }
    r += .7f * bump(q.z - LOW, .5f);                                // the line between both halves
    float d = smax(len2(p.x, p.y) - 45.5f, std::fabs(p.z - 4.2f) - 4.f, 2.6f) + .4f * bump(len2(p.x, p.y) - 38, .35f) * (p.z > 6);
    d = smin(d, smax(len2(p.x, p.y) - 6.5f, std::fabs(p.z - 28) - 27, 1.f), 5.f);
    d = std::min(d, len({p.x, p.y, p.z - 50}) - 10.5f);             // the joint
    if (d < r) { r = d; part = STAND; }
    if (id) *id = part;
    return r;
}
static Material material(V p, V n, int id) {
    float grain = noise(p * 7.f) - .5f; V q = body(p);
    if (id == GRILLE) return {{.020f, .0205f, .022f}, .34f, .25f};
    Material m = {{.011f, .0115f, .0125f}, .38f + grain * .05f};
    if (id == SHELL && q.y < 0 && logo(q.x, q.z + 25, 20)) { m = {{.16f, .165f, .17f}, .42f, .08f}; m.light = 1.2f; }
    if (id == SHELL && q.y < 0 && len2(q.x, q.z + 42) < .9f) m.lamp = {.9f, .9f, .9f};
    return m;
}
static Scene scene() { return {sdf, material, {-47, -47, 0}, {47, 47, 165}, {0, 0, 80}, 1300, 203, 15, 8.4f, 700, 1000, {0, 0, 0}, 78, 78}; }
}

namespace mat {
enum { CLOTH, EDGE, BOX };
static float sdf(V p, int *id) {
    float flat = rect2(p.x, p.y, 178, 128, 12), r = smax(flat, std::fabs(p.z - 1.7f) - 1.7f, 1.2f); int part = flat > -2.2f ? EDGE : CLOTH;
    if (part == EDGE) r += .5f * bump(flat + 2.2f, .35f);
    float d = box3({p.x, p.y - 121, p.z - 4}, {30, 10, 5}, 2.5f); if (d < r) { r = d; part = BOX; }
    if (id) *id = part;
    return r;
}
static Material material(V p, V n, int id) {
    float weave = noise({p.x * 1.7f, p.y * 1.7f, 0}) - .5f;
    if (id == EDGE) { Material m = {{.05f, .05f, .05f}, .35f}; m.light = 1.5f; return m; }
    if (id == BOX) { Material m = {{.011f, .0115f, .0125f}, .30f}; if (n.z > .8f && logo(p.x, p.y - 121, 13)) m.light = 1.2f; return m; }
    Material m = {V{.013f, .0135f, .0145f} * (1 + weave * .8f), .52f + weave * .25f};
    if (logo(p.x - 138, p.y + 92, 32)) m.albedo = {.045f, .047f, .05f};
    return m;
}
static Scene scene() { return {sdf, material, {-180, -130, 0}, {180, 133, 11}, {0, 0, 0}, 1500, 203, 46, 14.2f, 1300, 860, {0, 0, 0}, 235, 175}; }
}

namespace generic {
enum { SHELL, RING };
static float sdf(V p, int *id) {
    float side = rect2(p.x, p.y, 48, 48, 26), r = smax(side + 3.f * step3(20, 44, p.z), std::fabs(p.z - 21) - 20, 9.f);
    r += .8f * bump(p.z - 9.5f, 1.1f) * (side > -6) + .6f * bump(len2(p.x, p.y) - 27, .45f) * (p.z > 30);
    if (id) *id = std::fabs(p.z - 9.5f) < 1.1f && side > -6 ? RING : SHELL;
    return r * .9f;
}
static Material material(V p, V n, int id) {
    float grain = noise(p * 7.f) - .5f;
    if (id == RING) { Material m = {{.05f, .05f, .05f}, .3f}; m.light = 1.6f; return m; }
    Material m = {{.011f, .0115f, .0125f}, .36f + grain * .05f};
    if (n.z > .7f && logo(p.x, p.y, 32)) { m = {{.05f, .052f, .055f}, .20f, .08f}; m.light = 1.1f; }
    return m;
}
static Scene scene() { return {sdf, material, {-50, -50, 0}, {50, 50, 44}, {0, 0, 19}, 1000, 205, 36, 8.6f, 900, 800, {0, 0, 0}, 84, 84}; }
}
