// (c) 2025-2026 Kevin G. Schlosser

// ASCII characters only -- this file is read with encoding='ascii'.
#version 330 core

// takes the same meshes and transform uniforms as the faces program

layout(location = 0) in vec3 in_vertexLocal;

uniform mat4 projection;
uniform mat4 view;
uniform vec3 objectPosition;
uniform vec4 objectRotation;  // quaternion (w, x, y, z)
uniform vec3 objectScale;

out vec2 vWorld;

vec3 turn(vec4 q, vec3 v) {
    return v + 2.0 * cross(q.yzw, cross(q.yzw, v) + q.x * v);
}

void main() {
    vec3 world = turn(objectRotation, in_vertexLocal * objectScale) + objectPosition;
    vWorld = world.xz;
    gl_Position = projection * view * vec4(world, 1.0);
}
