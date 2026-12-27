// render <device> <output.raw> <samples> <scale> [key layout] [key legends]
#include "mouse.h"
#include "others.h"

int main(int argc, char **argv) {
    if (argc < 5) return std::puts("usage: render <device> <output.raw> <samples> <scale> [key layout] [key legends]"), 1;
    std::string name = argv[1]; Tracer t; float scale = std::atof(argv[4]);
    if (name == "keyboard" || name == "keypad") {
        if (argc < 7 || !keyboard::load(argv[5], argv[6])) return std::puts("cannot read the key layout"), 1;
        t.s = keyboard::scene();
    } else if (name == "mouse") t.s = mouse::scene();
    else if (name == "headset") t.s = headset::scene();
    else if (name == "microphone") t.s = microphone::scene();
    else if (name == "mousemat") t.s = mat::scene();
    else t.s = generic::scene();
    t.s.width *= scale; t.s.height *= scale;
    // Studio lights, placed around the camera: azimuth and elevation in degrees, then the size.
    t.lights = {{166, 60, .40f, .24f, .18f, {4.6f, 4.8f, 5.2f}},       // soft light behind and above
                {-104, 14, .34f, .60f, .14f, {11.f, 11.6f, 12.7f}},    // edge light on the left
                {116, 10, .30f, .60f, .14f, {12.f, 12.6f, 13.8f}},     // edge light on the right
                {180, 12, 1.1f, .16f, .10f, {5.4f, 5.6f, 6.1f}},       // edge light from behind
                {-38, 52, .16f, .55f, .14f, {1.9f, 2.0f, 2.2f}}};      // soft reflection towards the camera
    if (name == "headset") t.lights.push_back({-52, 26, .30f, .50f, .22f, {3.4f, 3.55f, 3.9f}});
    t.render(argv[2], std::atoi(argv[3]));
}
