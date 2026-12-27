// A light symmetrical gaming mouse, 127 x 64 x 40 mm. The front points to +y.
#pragma once
#include "tracer.h"

namespace mouse {
enum { SHELL, BUTTONS, WHEEL, BRIDGE, SIDE };

static float curve(const float (*k)[2], int n, float y) {          // smooth curve through points, y falling
    if (y >= k[0][0]) return k[0][1];
    for (int i = 0; i + 1 < n; i++) if (y >= k[i + 1][0]) {
        auto slope = [&](int j) { int a = std::max(j - 1, 0), b = std::min(j + 1, n - 1); return (k[b][1] - k[a][1]) / (k[b][0] - k[a][0]); };
        float h = k[i + 1][0] - k[i][0], t = (y - k[i][0]) / h, t2 = t * t, t3 = t2 * t;
        return (2 * t3 - 3 * t2 + 1) * k[i][1] + (t3 - 2 * t2 + t) * h * slope(i) + (3 * t2 - 2 * t3) * k[i + 1][1] + (t3 - t2) * h * slope(i + 1);
    }
    return k[n - 1][1];
}
static const float WIDTH[][2] = {{64, 30.9f}, {54, 30.8f}, {23, 30.1f}, {4, 29.7f}, {-12, 30.7f}, {-28, 32.f}, {-64, 32.f}};
static float top(float y) { float t = y + 14; return y > -14 ? 39.9f - t * t * .0046f : 39.9f - t * t * .0060f; }

static float hull(V p) {
    float under = clampf((17 - p.z) / 17, 0, 1), w = curve(WIDTH, 7, p.y) * (1 - .075f * under * under);
    float rear = std::max(0.f, -24 - p.y) / 39.5f, x = std::fabs(p.x) / w, n = mixf(3.3f, 2.3f, step3(5, -50, p.y));
    float u = std::pow(std::pow(x, 2.2f) + std::pow(rear, 2.2f), 1 / 2.2f);
    return std::pow(std::pow(u, n) + std::pow(std::max(p.z, 0.f) / top(p.y), n), 1 / n) - 1;
}
static float panel(float x, float y) {                              // the two main buttons, seen from above
    float qx = std::fabs(x) - 27.2f + 7, qy = 2.9f - y + 7;
    return len2(std::max(qx, 0.f), std::max(qy, 0.f)) + std::min(std::max(qx, qy), 0.f) - 7;
}
static float thumb(V p) {                                           // the two side buttons, seen from the left
    float z = p.z - 22.5f - .03f * (p.y - 2), y = p.y + .30f * z;
    return std::min(rect2(y - 12.6f, z, 8.6f, 3.5f, 2.2f), rect2(y + 7.2f, z, 8.7f, 3.5f - .03f * std::fabs(y + 7), 2.2f));
}
static float sdf(V p, int *id) {
    const float e = .02f; float f = hull(p);
    V g = {hull({p.x + e, p.y, p.z}) - f, hull({p.x, p.y + e, p.z}) - f, hull({p.x, p.y, p.z + e}) - f};
    float body = f * e / std::max(len(g), 1e-6f);
    body = clampf(body, -30, 200);
    body = smax(body, .9f - p.z, 1.2f);
    body = smax(body, (p.y - 63.5f + std::max(std::fabs(p.x) - 4.8f, 0.f) * .372f) * .937f, 3.f);
    int part = SHELL;
    if (std::fabs(body) < 3) {
        if (p.z > 9) {
            float side = panel(p.x, p.y), seam = std::fabs(side);
            if (side < 0) { part = BUTTONS; if (p.y < 30) seam = std::min(seam, std::fabs(p.x)); }
            body += 1.0f * bump(seam, .27f) + .22f * bump(seam, .9f) - .30f * step3(.2f, -.5f, side);
        }
        if (p.x < -15) {
            float t = thumb(p); if (t < .1f) part = SIDE;
            body += .75f * bump(t - .45f, .38f) - 1.05f * step3(.25f, -1.9f, t);
        }
    }
    float slot = std::max(std::max(std::fabs(p.x) - 4.75f, 28.2f - p.y), top(p.y) - 15 - p.z);
    float r = smax(body, -slot, .9f);

    V w = {p.x, p.y - 37.6f, p.z - 19.6f};                          // wheel
    float rad = len2(w.y, w.z), ang = std::atan2(w.y, w.z), edge = std::fabs(w.x);
    float ribs = .34f * step3(-.25f, .35f, std::cos(ang * 34)) * step3(3.1f, 2.7f, edge) * step3(.12f, .3f, std::fabs(std::fmod(edge + .95f, 1.25f) - .62f));
    float wheel = smax(rad - 11.2f - ribs, edge - 3.45f, .9f);
    V b = {p.x, p.y - 54.4f, p.z - top(p.y) + 9.4f};                // bridge with the status light
    float bridge = box3(b, {4.45f, 6.4f, 6}, 1.f) * .9f;
    if (wheel < r) { r = wheel; part = WHEEL; }
    if (bridge < r) { r = bridge; part = BRIDGE; }
    if (id) *id = part;
    return r;
}
static bool lit;                                                    // a model with a light in its logo
static Material material(V p, V n, int id) {
    float grain = noise(p * 9.f) - .5f;
    Material m = {{.011f, .0115f, .0125f}, .41f + grain * .05f};
    if (id == BUTTONS) m.rough = .37f + grain * .05f;
    if (id == SIDE) m = {{.009f, .0095f, .010f}, .27f};
    if (id == WHEEL) m = {{.022f, .022f, .023f}, .50f};
    if (id == BRIDGE) {
        m = {{.013f, .013f, .014f}, .24f};
        if (n.z > .7f && rect2(p.x, p.y - 54.6f, 1.5f, .42f, .2f) < 0) m.lamp = {2.2f, 2.3f, 2.4f};
    }
    if (id == SHELL && n.z > .3f && p.y < -10 && logo(p.x, p.y + 33, 17.5f)) { m = {{.05f, .052f, .055f}, .20f, .08f}; m.light = 1.1f; }
    return m;
}
static Scene scene() {
    return {sdf, material, {-36, -67, 0}, {36, 67, 42}, {0, -1, 12}, 900, 197, 52, 9.0f, 860, 1080, {0, 0, 0}, 62, 92};
}
}
