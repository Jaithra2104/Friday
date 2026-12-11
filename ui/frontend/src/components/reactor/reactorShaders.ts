export const CORE_VERTEX_SHADER = /* glsl */ `
  varying vec3 vNormal;
  varying vec3 vWorldPosition;
  varying vec2 vUv;

  void main() {
    vUv = uv;
    vNormal = normalize(normalMatrix * normal);
    vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
    vWorldPosition = mvPosition.xyz;
    gl_Position = projectionMatrix * mvPosition;
  }
`;

export const CORE_FRAGMENT_SHADER = /* glsl */ `
  uniform float uTime;
  uniform float uEnergy;
  uniform float uAudioLevel;
  uniform vec3 uColorPrimary;
  uniform vec3 uColorSecondary;

  varying vec3 vNormal;
  varying vec3 vWorldPosition;
  varying vec2 vUv;

  // Lightweight procedural 3D plasma turbulence
  float hash(vec3 p) {
    p = fract(p * 0.3183099 + 0.1);
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
  }

  float noise(vec3 x) {
    vec3 i = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(
        mix(hash(i + vec3(0, 0, 0)), hash(i + vec3(1, 0, 0)), f.x),
        mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x),
        f.y
      ),
      mix(
        mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x),
        mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x),
        f.y
      ),
      f.z
    );
  }

  void main() {
    vec3 viewDir = normalize(-vWorldPosition);
    float fresnel = pow(1.0 - max(dot(vNormal, viewDir), 0.0), 2.3);

    vec3 samplePos = vNormal * (2.8 + uAudioLevel * 1.4) + vec3(uTime * 0.45, -uTime * 0.32, uTime * 0.25);
    float n1 = noise(samplePos);
    float n2 = noise(samplePos * 2.1 - uTime * 0.65);
    float plasma = clamp(n1 * 0.65 + n2 * 0.45, 0.0, 1.0);

    float coreGlow = smoothstep(0.15, 0.95, plasma);
    vec3 baseCol = mix(uColorSecondary, uColorPrimary, coreGlow);
    vec3 hotWhite = vec3(0.92, 0.98, 1.0);

    vec3 finalColor = mix(baseCol, hotWhite, fresnel * 0.65 + pow(coreGlow, 3.0) * 0.45 * uEnergy);
    float alpha = clamp(0.55 + fresnel * 0.45 + uAudioLevel * 0.2, 0.0, 1.0);

    gl_FragColor = vec4(finalColor * (1.05 + uEnergy * 0.55 + uAudioLevel * 0.5), alpha);
  }
`;

export const HALO_VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export const HALO_FRAGMENT_SHADER = /* glsl */ `
  uniform float uTime;
  uniform float uEnergy;
  uniform float uAudioLevel;
  uniform vec3 uColorPrimary;
  uniform vec3 uColorSecondary;

  varying vec2 vUv;

  void main() {
    vec2 centered = (vUv - 0.5) * 2.0;
    float dist = length(centered);
    if (dist > 1.0) discard;

    float radial = exp(-dist * dist * 4.2);
    float wave = 0.5 + 0.5 * sin(dist * 26.0 - uTime * (3.0 + uEnergy * 3.0));
    float ringPulse = smoothstep(0.06, 0.0, abs(dist - (0.52 + uAudioLevel * 0.14))) * 0.45;

    vec3 col = mix(uColorSecondary, uColorPrimary, radial);
    float alpha = (radial * (0.34 + 0.16 * uEnergy + uAudioLevel * 0.22) + ringPulse * uEnergy) * (0.85 + 0.15 * wave);
    gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.85));
  }
`;
