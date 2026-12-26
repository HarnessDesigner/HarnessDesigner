// (c) 2025-2026 Kevin G. Schlosser

// ASCII characters only -- this file is read with encoding='ascii'.
#version 330 core

// Flat color, lightened wherever the boxes under it leave the background too dark to see it.

#define MAX_BOXES 64

in vec2 vWorld;

out vec4 FragColor;

uniform vec4 uColor;
uniform vec3 uUnder;                // the housing's color as it shows on screen
uniform vec3 uTint;                 // the color box fills multiply by
uniform int uBoxCount;
uniform vec4 uBoxes[MAX_BOXES];     // lowest x, lowest z, highest x, highest z
uniform float uFills[MAX_BOXES];    // how opaque each box's fill is

const vec3 LUMA = vec3(0.299, 0.587, 0.114);

// how bright black is made on a dark background: a soft mid gray, never white
const float SOFT_GRAY = 0.26;

void main() {
    vec3 under = uUnder;

    for (int i = 0; i < uBoxCount; i++) {
        vec4 box = uBoxes[i];

        if (vWorld.x >= box.x && vWorld.y >= box.y && vWorld.x <= box.z && vWorld.y <= box.w) {
            under *= mix(vec3(1.0), uTint, uFills[i]);
        }
    }

    float dark = dot(under, LUMA);
    float have = dot(uColor.rgb, LUMA);
    vec3 color = uColor.rgb;

    // the darker the background, the lighter it is made
    if (dark < 0.3) {
        float want = SOFT_GRAY + 0.6 * dark;

        if (have < want) {
            color = mix(color, vec3(1.0), (want - have) / (1.0 - have));
        }
    }

    FragColor = vec4(color, uColor.a);
}
