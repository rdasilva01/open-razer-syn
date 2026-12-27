// A small path tracer for shapes described by distance functions (millimetres, z is up).
#pragma once
#include "logo.h"               // written by logo.py while building
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <algorithm>

struct V { float x, y, z; };
static inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static inline V operator*(V a, float s) { return {a.x * s, a.y * s, a.z * s}; }
static inline V operator*(V a, V b) { return {a.x * b.x, a.y * b.y, a.z * b.z}; }
static inline float dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline V cross(V a, V b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
static inline float len(V a) { return std::sqrt(dot(a, a)); }
static inline V norm(V a) { return a * (1.f / len(a)); }
static inline float len2(float x, float y) { return std::sqrt(x * x + y * y); }
static inline float clampf(float v, float a, float b) { return v < a ? a : v > b ? b : v; }
static inline float mixf(float a, float b, float t) { return a + (b - a) * t; }
static inline float step3(float a, float b, float v) { float t = clampf((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
static inline float bump(float v, float w) { v /= w; return std::exp(-v * v); }
static inline float smin(float a, float b, float k) { float h = std::max(k - std::fabs(a - b), 0.f) / k; return std::min(a, b) - h * h * k * .25f; }
static inline float smax(float a, float b, float k) { return -smin(-a, -b, k); }
static inline float rect2(float x, float y, float hx, float hy, float r) {   // rounded rectangle, centred
    float qx = std::fabs(x) - hx + r, qy = std::fabs(y) - hy + r;
    return len2(std::max(qx, 0.f), std::max(qy, 0.f)) + std::min(std::max(qx, qy), 0.f) - r;
}
static inline float box3(V p, V h, float r) {
    V q = {std::fabs(p.x) - h.x + r, std::fabs(p.y) - h.y + r, std::fabs(p.z) - h.z + r};
    return len({std::max(q.x, 0.f), std::max(q.y, 0.f), std::max(q.z, 0.f)}) + std::min(std::max(q.x, std::max(q.y, q.z)), 0.f) - r;
}
static inline float ellipse2(float x, float y, float a, float b) {           // approximate distance
    float k0 = len2(x / a, y / b), k1 = len2(x / (a * a), y / (b * b));
    return k1 < 1e-6f ? -std::min(a, b) : k0 * (k0 - 1) / k1;
}
static inline float hash3(int x, int y, int z) {
    uint32_t h = x * 374761393u + y * 668265263u + z * 2147483647u; h = (h ^ (h >> 13)) * 1274126177u;
    return ((h ^ (h >> 16)) & 0xffffff) / 16777215.f;
}
static float noise(V p) {
    int x = std::floor(p.x), y = std::floor(p.y), z = std::floor(p.z);
    float fx = p.x - x, fy = p.y - y, fz = p.z - z, r = 0;
    for (int i = 0; i < 8; i++)
        r += hash3(x + (i & 1), y + ((i >> 1) & 1), z + (i >> 2)) * ((i & 1) ? fx : 1 - fx) * ((i & 2) ? fy : 1 - fy) * ((i & 4) ? fz : 1 - fz);
    return r;
}

template <int N> static int turns(const float (&shape)[N][2], float x, float y) {   // how often a shape goes round a point
    int n = 0;
    for (int i = 0, j = N - 1; i < N; j = i++) {
        const float *a = shape[j], *b = shape[i];
        if ((a[1] <= y) == (b[1] <= y)) continue;
        if (((b[0] - a[0]) * (y - a[1]) > (x - a[0]) * (b[1] - a[1])) == (b[1] > a[1])) n += b[1] > a[1] ? 1 : -1;
    }
    return n;
}
static bool logo(float x, float y, float height) {                          // the snake, centred, y is up
    x /= height; y /= height;
    if (std::fabs(y) > .5f || std::fabs(x) > LOGO_WIDTH / 2) return false;
    return turns(LOGO_SNAKE, x, y) && !turns(LOGO_EYE_1, x, y) && !turns(LOGO_EYE_2, x, y);
}

struct Rng { uint64_t s; float next() { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (s >> 40) * (1.f / 16777216.f); } };

struct Material {
    V albedo; float rough; float f0 = .04f;
    float light = 0;            // coloured by the app: logo, key legends, light strips
    V lamp = {0, 0, 0};         // always on, for example a white status light
};

struct Scene {
    float (*sdf)(V, int*);              // distance and part number
    Material (*material)(V, V, int);    // position, normal, part number
    V low, high;                        // bounding box
    V target; float distance, azimuth, elevation, fov;      // camera, degrees
    int width, height;
    V pool; float pool_x, pool_y;       // coloured light on the floor: centre and radii
};

struct Softbox { float azimuth, elevation, half_w, half_h, soft; V colour; };

struct Tracer {
    Scene s; std::vector<Softbox> lights; std::vector<V> ld, lu, lv;
    float cell = 1.5f; int nx, ny, nz; std::vector<float> grid;

    void prepare() {
        nx = std::ceil((s.high.x - s.low.x) / cell); ny = std::ceil((s.high.y - s.low.y) / cell); nz = std::ceil((s.high.z - s.low.z) / cell);
        grid.resize((size_t)nx * ny * nz);
        #pragma omp parallel for schedule(dynamic)
        for (int k = 0; k < nz; k++) for (int j = 0; j < ny; j++) for (int i = 0; i < nx; i++)
            grid[((size_t)k * ny + j) * nx + i] = s.sdf({s.low.x + (i + .5f) * cell, s.low.y + (j + .5f) * cell, s.low.z + (k + .5f) * cell}, nullptr);
        const float rad = M_PI / 180;
        for (auto &l : lights) {
            float a = (l.azimuth + s.azimuth) * rad, e = l.elevation * rad;
            V d = {std::cos(e) * std::sin(a), std::cos(e) * std::cos(a), std::sin(e)};
            V u = std::fabs(d.z) > .98f ? V{std::cos(a), -std::sin(a), 0} : norm(cross(d, {0, 0, 1}));
            ld.push_back(d); lu.push_back(u); lv.push_back(cross(u, d));
        }
    }
    V sky(V d) const {
        float up = .5f + .5f * d.z;
        V c = V{.010f, .011f, .013f} * (.4f + up);
        for (size_t i = 0; i < lights.size(); i++) {
            float w = dot(d, ld[i]); if (w <= .05f) continue;
            float u = std::fabs(dot(d, lu[i]) / w), v = std::fabs(dot(d, lv[i]) / w); const Softbox &l = lights[i];
            float f = step3(l.half_w + l.soft, l.half_w - l.soft, u) * step3(l.half_h + l.soft, l.half_h - l.soft, v);
            c = c + l.colour * f;
        }
        return c;
    }
    // Returns the distance along the ray, or -1. A ray starting on a surface must be moved off it first.
    float march(V o, V d) const {
        float t0 = 0, t1 = 1e9f;
        for (int a = 0; a < 3; a++) {
            float oo = (&o.x)[a], dd = (&d.x)[a], lo = (&s.low.x)[a], hi = (&s.high.x)[a];
            if (std::fabs(dd) < 1e-9f) { if (oo < lo || oo > hi) return -1; continue; }
            float a0 = (lo - oo) / dd, a1 = (hi - oo) / dd; if (a0 > a1) std::swap(a0, a1);
            t0 = std::max(t0, a0); t1 = std::min(t1, a1);
        }
        float t = t0;
        for (int i = 0; i < 260 && t < t1; i++) {
            V p = o + d * t;
            int x = (p.x - s.low.x) / cell, y = (p.y - s.low.y) / cell, z = (p.z - s.low.z) / cell;
            if (x >= 0 && y >= 0 && z >= 0 && x < nx && y < ny && z < nz) {
                float g = grid[((size_t)z * ny + y) * nx + x] * .8f - cell * .9f;
                if (g > .8f) { t += g; continue; }
            }
            float dist = s.sdf(p, nullptr);
            if (dist < .012f) return t;
            t += std::max(dist * .6f, .010f);
        }
        return -1;
    }
    V normal(V p) const {
        const float e = .04f;
        float a = s.sdf({p.x + e, p.y - e, p.z - e}, nullptr), b = s.sdf({p.x - e, p.y - e, p.z + e}, nullptr),
              c = s.sdf({p.x - e, p.y + e, p.z - e}, nullptr), f = s.sdf({p.x + e, p.y + e, p.z + e}, nullptr);
        return norm({a - b - c + f, -a - b + c + f, -a + b - c + f});
    }
    void path(V o, V d, Rng &rng, float *out) const {
        V through = {1, 1, 1};
        for (int bounce = 0; bounce < 4; bounce++) {
            float t = march(o, d), floor = d.z < -1e-5f ? -o.z / d.z : -1;
            if (floor > 0 && (t < 0 || floor < t)) {
                if (bounce) {
                    V p = o + d * floor; float r = len2((p.x - s.pool.x) / s.pool_x, (p.y - s.pool.y) / s.pool_y);
                    out[4] += through.y * std::exp(-r * r * 1.6f);
                    for (int c = 0; c < 3; c++) out[c] += (&through.x)[c] * .008f;
                }
                return;
            }
            if (t < 0) { if (bounce) { V l = sky(d); for (int c = 0; c < 3; c++) out[c] += std::min((&through.x)[c] * (&l.x)[c], 6.f); } return; }
            if (!bounce) out[5] += 1;
            V p = o + d * t; int id = 0; s.sdf(p, &id);
            V n = normal(p); if (dot(n, d) > 0) n = norm(n - d * (1.02f * dot(n, d)));
            Material m = s.material(p, n, id);
            for (int c = 0; c < 3; c++) out[c] += (&through.x)[c] * (&m.lamp.x)[c];
            out[3] += through.y * m.light;
            V tx = norm(std::fabs(n.z) < .9f ? cross(n, {0, 0, 1}) : cross(n, {1, 0, 0})), ty = cross(n, tx);
            float cosv = std::max(-dot(n, d), .01f), fres = m.f0 + (1 - m.f0) * std::pow(1 - cosv, 5.f);
            float ps = clampf(fres / (fres + m.albedo.y), .3f, .9f), r1 = rng.next(), r2 = rng.next();
            V nd;
            if (rng.next() < ps) {                                       // shiny part: sample the visible GGX normals
                float a = m.rough * m.rough; V v = {-dot(d, tx), -dot(d, ty), cosv};
                V h = norm({a * v.x, a * v.y, v.z}); float l = h.x * h.x + h.y * h.y;
                V t1 = l > 0 ? V{-h.y, h.x, 0} * (1 / std::sqrt(l)) : V{1, 0, 0}, t2 = cross(h, t1);
                float r = std::sqrt(r1), ph = 2 * M_PI * r2, q1 = r * std::cos(ph), q2 = r * std::sin(ph), k = .5f * (1 + h.z);
                q2 = (1 - k) * std::sqrt(1 - q1 * q1) + k * q2;
                V nh = t1 * q1 + t2 * q2 + h * std::sqrt(std::max(0.f, 1 - q1 * q1 - q2 * q2));
                V w = norm({a * nh.x, a * nh.y, std::max(1e-6f, nh.z)}); float vw = dot(v, w); V lo = w * (2 * vw) - v;
                if (lo.z <= 0) return;
                float f = m.f0 + (1 - m.f0) * std::pow(1 - std::max(vw, 0.f), 5.f);
                auto lam = [&](V q) { return .5f * (-1 + std::sqrt(1 + a * a * (q.x * q.x + q.y * q.y) / (q.z * q.z))); };
                through = through * (f * (1 + lam(v)) / (1 + lam(v) + lam(lo)) / ps);
                nd = tx * lo.x + ty * lo.y + n * lo.z;
            } else {
                float r = std::sqrt(r1), ph = 2 * M_PI * r2;
                nd = tx * (r * std::cos(ph)) + ty * (r * std::sin(ph)) + n * std::sqrt(1 - r1);
                through = through * m.albedo * ((1 - fres) / (1 - ps));
            }
            o = p + n * .05f; d = norm(nd);
        }
    }
    void render(const char *file, int samples) {
        prepare();
        const float rad = M_PI / 180; float a = s.azimuth * rad, e = s.elevation * rad;
        V back = {std::cos(e) * std::sin(a), std::cos(e) * std::cos(a), std::sin(e)}, eye = s.target + back * s.distance;
        V right = norm(cross({0, 0, 1}, back)), up = cross(back, right); float k = std::tan(s.fov * rad / 2) * 2 / s.height;
        std::vector<float> image((size_t)s.width * s.height * 6);
        #pragma omp parallel for schedule(dynamic, 4)
        for (int y = 0; y < s.height; y++) for (int x = 0; x < s.width; x++) {
            Rng rng{0x9E3779B97F4A7C15ull ^ ((uint64_t)(y * s.width + x + 1) * 0xD1342543DE82EF95ull)}; for (int i = 0; i < 4; i++) rng.next();
            float sum[6] = {0};
            for (int i = 0; i < samples; i++) {
                float px = (x + rng.next() - s.width * .5f) * k, py = (s.height * .5f - y - rng.next()) * k;
                path(eye, norm(right * px + up * py - back), rng, sum);
                if (i == 7 && sum[5] == 0) break;                       // empty background
            }
            for (int c = 0; c < 6; c++) image[((size_t)y * s.width + x) * 6 + c] = sum[c] / samples;
        }
        FILE *f = std::fopen(file, "wb"); int size[2] = {s.width, s.height};
        std::fwrite(size, 4, 2, f); std::fwrite(image.data(), 4, image.size(), f); std::fclose(f);
    }
};
