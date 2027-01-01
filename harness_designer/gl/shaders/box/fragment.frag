// (c) 2025-2026 Kevin G. Schlosser

// ASCII characters only -- this file is read with encoding='ascii'.
#version 330 core

in vec2 vLocal;

out vec4 FragColor;

uniform vec2 uHalf;
uniform float uWidth;
uniform float uCornerPart;  // corner radius as a part of the shorter side
uniform vec4 uBorderColor;  // alpha 0 draws no border
uniform vec4 uFillColor;    // alpha 0 draws no fill
uniform vec2 uDash;         // dash and gap lengths; dash 0 is a solid line
uniform float uRelief;      // 1 raised, -1 recessed, 0 flat
uniform float uBevel;       // width of the shaded band beside the border
uniform float uRotation;
uniform bool uMultiply;     // the fill is multiplied into what is under it

const float QUARTER = 1.5707963267948966;

// How far along the border the point nearest p is, going round clockwise on
// screen (+x right, +z down) from the left end of the top side.
float along(vec2 p, vec2 inner, float radius) {
    float a = inner.x;
    float b = inner.y;
    float arc = radius * QUARTER;
    vec2 q = abs(p) - inner;

    if (q.x > 0.0 && q.y > 0.0) {
        if (p.x > 0.0 && p.y < 0.0) return 2.0 * a + radius * atan(q.x, q.y);
        if (p.x > 0.0) return 2.0 * a + 2.0 * b + arc + radius * atan(q.y, q.x);
        if (p.y > 0.0) return 4.0 * a + 2.0 * b + 2.0 * arc + radius * atan(q.x, q.y);
        return 4.0 * a + 4.0 * b + 3.0 * arc + radius * atan(q.y, q.x);
    }

    if (q.y > q.x) {
        if (p.y < 0.0) return clamp(p.x + a, 0.0, 2.0 * a);
        return 2.0 * a + 2.0 * b + 2.0 * arc + clamp(a - p.x, 0.0, 2.0 * a);
    }

    if (p.x > 0.0) return 2.0 * a + arc + clamp(p.y + b, 0.0, 2.0 * b);
    return 4.0 * a + 2.0 * b + 3.0 * arc + clamp(b - p.y, 0.0, 2.0 * b);
}

void main() {
    float radius = 2.0 * min(uHalf.x, uHalf.y) * uCornerPart;
    vec2 inner = uHalf - radius;

    // signed distance to the rounded rectangle: negative inside
    vec2 q = abs(vLocal) - inner;
    float dist = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;

    float pixel = max(fwidth(vLocal.x), fwidth(vLocal.y));
    float fill = uFillColor.a * clamp(0.5 - dist / pixel, 0.0, 1.0);
    float border = uBorderColor.a * clamp((uWidth * 0.5 - abs(dist)) / pixel + 0.5, 0.0, 1.0);

    if (border > 0.0 && uDash.x > 0.0 && mod(along(vLocal, inner, radius), uDash.x + uDash.y) > uDash.x) {
        border = 0.0;
    }

    if (uMultiply) {
        // the blend is dst * this: white leaves it alone, the fill color at full opacity
        FragColor = vec4(mix(vec3(1.0), uFillColor.rgb, fill), 1.0);
        return;
    }

    // Light from the top left of the screen: one shaded band beside the border, outside it
    // for a raised box and inside it for a recessed one, lighter on the sides facing the
    // light and darker on the others.
    float shade = 0.0;
    float band = 0.0;

    if (uRelief != 0.0) {
        vec2 normal;

        if (q.x > 0.0 && q.y > 0.0) normal = normalize(q);
        else if (q.x > q.y) normal = vec2(1.0, 0.0);
        else normal = vec2(0.0, 1.0);

        normal *= sign(vLocal);
        float c = cos(uRotation);
        float s = sin(uRotation);
        normal = vec2(c * normal.x + s * normal.y, -s * normal.x + c * normal.y);
        shade = clamp(dot(normal, vec2(-0.7071, -0.7071)) * 3.0, -1.0, 1.0) * uRelief;

        float edge = uBorderColor.a > 0.0 ? uWidth * 0.5 : 0.0;
        float side = dist * uRelief;  // positive on the side that is shaded
        band = clamp((edge + uBevel - side) / pixel + 0.5, 0.0, 1.0)
               - clamp((edge - side) / pixel + 0.5, 0.0, 1.0);
    }

    // the border lies over the shading, and both over the fill
    float alpha = border;
    vec3 color = uBorderColor.rgb * border;
    float layer = 0.5 * abs(shade) * band * (1.0 - alpha);
    color += vec3(shade > 0.0 ? 1.0 : 0.0) * layer;
    alpha += layer;
    layer = fill * (1.0 - alpha);
    color += uFillColor.rgb * layer;
    alpha += layer;

    if (alpha < 0.004) {
        discard;
    }

    FragColor = vec4(color / alpha, alpha);
}
