// (c) 2025-2026 Kevin G. Schlosser

// ASCII characters only -- this file is read with encoding='ascii'.
#version 330 core

// No vertex data: one quad, its corners taken from gl_VertexID (triangle strip),
// made just large enough for the box and its border.

uniform mat4 projection;
uniform mat4 view;

uniform vec3 uCenter;     // world position of the middle of the box
uniform vec2 uHalf;       // half the width (x) and half the height (z)
uniform float uRotation;  // radians about +Y
uniform float uWidth;     // width of the border
uniform float uBevel;     // width of each shaded band beside the border

out vec2 vLocal;          // position in the box, before rotation

void main() {
    vec2 corner = vec2((gl_VertexID >> 1) & 1, gl_VertexID & 1) * 2.0 - 1.0;
    vLocal = corner * (uHalf + uWidth + uBevel + 0.5);

    float c = cos(uRotation);
    float s = sin(uRotation);
    // turning about +Y takes +x toward -z
    vec2 turned = vec2(c * vLocal.x + s * vLocal.y, -s * vLocal.x + c * vLocal.y);

    gl_Position = projection * view * vec4(uCenter + vec3(turned.x, 0.0, turned.y), 1.0);
}
