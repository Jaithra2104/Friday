import React, { useEffect, useRef } from "react";
import * as THREE from "three";
import type { AssistantState } from "../../bridge/types";
import {
  CORE_FRAGMENT_SHADER,
  CORE_VERTEX_SHADER,
  HALO_FRAGMENT_SHADER,
  HALO_VERTEX_SHADER,
} from "./reactorShaders";

interface ReactorCanvasProps {
  state: AssistantState;
  audioLevel: number;
  compact?: boolean;
  onCoreClick?: () => void;
}

interface StateProfile {
  primary: THREE.Color;
  secondary: THREE.Color;
  speed: number;
  energy: number;
}

const STATE_PROFILES: Record<AssistantState, StateProfile> = {
  locked: {
    primary: new THREE.Color("#ff4d6d"),
    secondary: new THREE.Color("#9e1b32"),
    speed: 0.45,
    energy: 0.75,
  },
  standby: {
    primary: new THREE.Color("#00e5ff"),
    secondary: new THREE.Color("#0066aa"),
    speed: 0.85,
    energy: 0.9,
  },
  listening: {
    primary: new THREE.Color("#00ffa3"),
    secondary: new THREE.Color("#008f68"),
    speed: 1.45,
    energy: 1.25,
  },
  thinking: {
    primary: new THREE.Color("#38bdf8"),
    secondary: new THREE.Color("#facc15"),
    speed: 2.35,
    energy: 1.4,
  },
  speaking: {
    primary: new THREE.Color("#00e5ff"),
    secondary: new THREE.Color("#38bdf8"),
    speed: 1.85,
    energy: 1.5,
  },
  alert: {
    primary: new THREE.Color("#fb7185"),
    secondary: new THREE.Color("#f59e0b"),
    speed: 2.5,
    energy: 1.6,
  },
};

const ReactorCanvasComponent: React.FC<ReactorCanvasProps> = ({
  state,
  audioLevel,
  compact = false,
  onCoreClick,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const stateRef = useRef<AssistantState>(state);
  const audioRef = useRef<number>(audioLevel);
  const clickCallbackRef = useRef(onCoreClick);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    audioRef.current = audioLevel;
  }, [audioLevel]);

  useEffect(() => {
    clickCallbackRef.current = onCoreClick;
  }, [onCoreClick]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const width = Math.max(120, container.clientWidth);
    const height = Math.max(120, container.clientHeight);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, width / height, 0.1, 100);
    camera.position.set(0, 0, compact ? 6.4 : 6.1);

    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.setClearColor(0x000000, 0);
    container.appendChild(renderer.domElement);

    const root = new THREE.Group();
    scene.add(root);

    // Track disposable resources
    const geometries: THREE.BufferGeometry[] = [];
    const materials: THREE.Material[] = [];

    const initialProfile = STATE_PROFILES[stateRef.current];
    const currentPrimary = initialProfile.primary.clone();
    const currentSecondary = initialProfile.secondary.clone();
    let currentSpeed = initialProfile.speed;
    let currentEnergy = initialProfile.energy;
    let smoothAudio = 0.08;

    // 1. Volumetric Halo Billboard
    const haloGeo = new THREE.PlaneGeometry(5.8, 5.8);
    geometries.push(haloGeo);
    const haloMat = new THREE.ShaderMaterial({
      vertexShader: HALO_VERTEX_SHADER,
      fragmentShader: HALO_FRAGMENT_SHADER,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: {
        uTime: { value: 0 },
        uEnergy: { value: currentEnergy },
        uAudioLevel: { value: smoothAudio },
        uColorPrimary: { value: currentPrimary.clone() },
        uColorSecondary: { value: currentSecondary.clone() },
      },
    });
    materials.push(haloMat);
    const haloMesh = new THREE.Mesh(haloGeo, haloMat);
    haloMesh.position.z = -0.35;
    scene.add(haloMesh);

    // 2. Central Plasma Core
    const coreGeo = new THREE.SphereGeometry(0.68, 48, 48);
    geometries.push(coreGeo);
    const coreMat = new THREE.ShaderMaterial({
      vertexShader: CORE_VERTEX_SHADER,
      fragmentShader: CORE_FRAGMENT_SHADER,
      transparent: true,
      uniforms: {
        uTime: { value: 0 },
        uEnergy: { value: currentEnergy },
        uAudioLevel: { value: smoothAudio },
        uColorPrimary: { value: currentPrimary.clone() },
        uColorSecondary: { value: currentSecondary.clone() },
      },
    });
    materials.push(coreMat);
    const coreMesh = new THREE.Mesh(coreGeo, coreMat);
    root.add(coreMesh);

    // Inner crystalline wireframe cage
    const cageGeo = new THREE.IcosahedronGeometry(0.82, 1);
    geometries.push(cageGeo);
    const cageMat = new THREE.MeshBasicMaterial({
      color: currentPrimary.clone(),
      wireframe: true,
      transparent: true,
      opacity: 0.34,
      blending: THREE.AdditiveBlending,
    });
    materials.push(cageMat);
    const cageMesh = new THREE.Mesh(cageGeo, cageMat);
    root.add(cageMesh);

    // 3. Stator Coils (12 radial arc-reactor emitter fins)
    const statorGroup = new THREE.Group();
    const coilGeo = new THREE.BoxGeometry(0.08, 0.24, 0.14);
    geometries.push(coilGeo);
    const coilMat = new THREE.MeshBasicMaterial({
      color: currentPrimary.clone(),
      transparent: true,
      opacity: 0.78,
      blending: THREE.AdditiveBlending,
    });
    materials.push(coilMat);

    for (let i = 0; i < 12; i++) {
      const angle = (i / 12) * Math.PI * 2;
      const coil = new THREE.Mesh(coilGeo, coilMat);
      coil.position.set(Math.cos(angle) * 1.12, Math.sin(angle) * 1.12, 0);
      coil.rotation.z = angle + Math.PI / 2;
      statorGroup.add(coil);
    }
    root.add(statorGroup);

    // 4. Three Counter-Rotating 3D Gimbal Rings
    const ring1Group = new THREE.Group();
    const ring2Group = new THREE.Group();
    const ring3Group = new THREE.Group();
    root.add(ring1Group, ring2Group, ring3Group);

    const ring1Mat = new THREE.MeshBasicMaterial({
      color: currentPrimary.clone(),
      transparent: true,
      opacity: 0.85,
      blending: THREE.AdditiveBlending,
    });
    const ring2Mat = new THREE.MeshBasicMaterial({
      color: currentSecondary.clone(),
      transparent: true,
      opacity: 0.72,
      blending: THREE.AdditiveBlending,
    });
    const ring3Mat = new THREE.MeshBasicMaterial({
      color: currentPrimary.clone(),
      transparent: true,
      opacity: 0.6,
      blending: THREE.AdditiveBlending,
    });
    materials.push(ring1Mat, ring2Mat, ring3Mat);

    // Ring 1: 6 segmented precision arcs
    const seg1Geo = new THREE.TorusGeometry(1.38, 0.025, 10, 28, Math.PI * 0.23);
    geometries.push(seg1Geo);
    for (let i = 0; i < 6; i++) {
      const seg = new THREE.Mesh(seg1Geo, ring1Mat);
      seg.rotation.z = (i / 6) * Math.PI * 2;
      ring1Group.add(seg);
    }
    ring1Group.rotation.set(0.32, 0.18, 0);

    // Ring 2: Continuous inner torus + 24 tick markers
    const torus2Geo = new THREE.TorusGeometry(1.72, 0.018, 12, 96);
    const tickGeo = new THREE.BoxGeometry(0.025, 0.11, 0.03);
    geometries.push(torus2Geo, tickGeo);
    ring2Group.add(new THREE.Mesh(torus2Geo, ring2Mat));
    for (let i = 0; i < 24; i++) {
      const a = (i / 24) * Math.PI * 2;
      const tick = new THREE.Mesh(tickGeo, ring1Mat);
      tick.position.set(Math.cos(a) * 1.72, Math.sin(a) * 1.72, 0);
      tick.rotation.z = a + Math.PI / 2;
      ring2Group.add(tick);
    }
    ring2Group.rotation.set(-0.28, -0.34, 0);

    // Ring 3: Outer segmented containment halo (4 large arcs)
    const seg3Geo = new THREE.TorusGeometry(2.08, 0.022, 10, 42, Math.PI * 0.36);
    const bracketGeo = new THREE.TorusGeometry(2.24, 0.012, 8, 22, Math.PI * 0.14);
    geometries.push(seg3Geo, bracketGeo);
    for (let i = 0; i < 4; i++) {
      const angle = (i / 4) * Math.PI * 2;
      const arc = new THREE.Mesh(seg3Geo, ring3Mat);
      arc.rotation.z = angle;
      ring3Group.add(arc);

      const bracket = new THREE.Mesh(bracketGeo, ring1Mat);
      bracket.rotation.z = angle + 0.16;
      ring3Group.add(bracket);
    }
    ring3Group.rotation.set(0.14, -0.18, 0);

    // 5. Shockwave Pulse Ring (for listening / speaking / alert)
    const waveGeo = new THREE.RingGeometry(0.95, 1.0, 64);
    geometries.push(waveGeo);
    const waveMat = new THREE.MeshBasicMaterial({
      color: currentPrimary.clone(),
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.0,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    materials.push(waveMat);
    const waveMesh = new THREE.Mesh(waveGeo, waveMat);
    root.add(waveMesh);

    // 6. 3D Orbiting Particle Cloud
    const particleCount = 240;
    const positions = new Float32Array(particleCount * 3);
    const particleRadii = new Float32Array(particleCount);
    const particleAngles = new Float32Array(particleCount);
    const particleSpeeds = new Float32Array(particleCount);
    const particleInclinations = new Float32Array(particleCount);

    for (let i = 0; i < particleCount; i++) {
      const r = 1.25 + Math.random() * 1.45;
      const theta = Math.random() * Math.PI * 2;
      const inc = (Math.random() - 0.5) * 1.4;
      particleRadii[i] = r;
      particleAngles[i] = theta;
      particleSpeeds[i] = (0.25 + Math.random() * 0.75) * (Math.random() > 0.5 ? 1 : -1);
      particleInclinations[i] = inc;

      positions[i * 3] = Math.cos(theta) * r;
      positions[i * 3 + 1] = Math.sin(theta) * r * Math.cos(inc);
      positions[i * 3 + 2] = Math.sin(theta) * r * Math.sin(inc);
    }

    const particlesGeo = new THREE.BufferGeometry();
    particlesGeo.setAttribute(
      "position",
      new THREE.BufferAttribute(positions, 3)
    );
    geometries.push(particlesGeo);

    const particlesMat = new THREE.PointsMaterial({
      color: currentPrimary.clone(),
      size: compact ? 0.055 : 0.045,
      transparent: true,
      opacity: 0.72,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    materials.push(particlesMat);
    const particlesMesh = new THREE.Points(particlesGeo, particlesMat);
    root.add(particlesMesh);

    // Interactive orbit & parallax state
    let isDragging = false;
    let movedDuringDrag = false;
    let prevPointer = { x: 0, y: 0 };
    let targetRotX = 0;
    let targetRotY = 0;
    let hoverParallaxX = 0;
    let hoverParallaxY = 0;

    const dom = renderer.domElement;

    const onPointerDown = (e: PointerEvent) => {
      isDragging = true;
      movedDuringDrag = false;
      prevPointer = { x: e.clientX, y: e.clientY };
      dom.setPointerCapture(e.pointerId);
    };

    const onPointerMove = (e: PointerEvent) => {
      const rect = dom.getBoundingClientRect();
      const nx = ((e.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
      const ny = ((e.clientY - rect.top) / Math.max(1, rect.height)) * 2 - 1;
      hoverParallaxY = nx * 0.18;
      hoverParallaxX = ny * 0.14;

      if (!isDragging) return;
      const dx = e.clientX - prevPointer.x;
      const dy = e.clientY - prevPointer.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) movedDuringDrag = true;
      targetRotY += dx * 0.008;
      targetRotX = Math.max(-1.1, Math.min(1.1, targetRotX + dy * 0.008));
      prevPointer = { x: e.clientX, y: e.clientY };
    };

    const onPointerUp = (e: PointerEvent) => {
      if (isDragging) {
        isDragging = false;
        if (dom.hasPointerCapture(e.pointerId)) {
          dom.releasePointerCapture(e.pointerId);
        }
        if (!movedDuringDrag) {
          clickCallbackRef.current?.();
        }
      }
    };

    const onDoubleClick = () => {
      targetRotX = 0;
      targetRotY = 0;
    };

    dom.addEventListener("pointerdown", onPointerDown);
    dom.addEventListener("pointermove", onPointerMove);
    dom.addEventListener("pointerup", onPointerUp);
    dom.addEventListener("dblclick", onDoubleClick);

    const resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      const w = Math.max(120, Math.floor(entry.contentRect.width));
      const h = Math.max(120, Math.floor(entry.contentRect.height));
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    resizeObserver.observe(container);

    let rafId = 0;
    let lastTime = performance.now();
    let elapsed = 0;
    let isPaused = false;

    const onPause = () => {
      isPaused = true;
    };
    const onResume = () => {
      if (isPaused) {
        isPaused = false;
        lastTime = performance.now();
        rafId = requestAnimationFrame(animate);
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        onPause();
      } else {
        onResume();
      }
    };

    window.addEventListener("friday-pause-render", onPause);
    window.addEventListener("friday-resume-render", onResume);
    document.addEventListener("visibilitychange", onVisibility);

    const animate = (now: number) => {
      if (isPaused || document.hidden) {
        return;
      }
      rafId = requestAnimationFrame(animate);
      const dt = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;
      elapsed += dt;

      const profile = STATE_PROFILES[stateRef.current];
      const lerpAlpha = 1 - Math.exp(-dt * 5.0);

      currentPrimary.lerp(profile.primary, lerpAlpha);
      currentSecondary.lerp(profile.secondary, lerpAlpha);
      currentSpeed += (profile.speed - currentSpeed) * lerpAlpha;
      currentEnergy += (profile.energy - currentEnergy) * lerpAlpha;
      smoothAudio += (audioRef.current - smoothAudio) * (1 - Math.exp(-dt * 14.0));

      // Update shaders
      coreMat.uniforms.uTime.value = elapsed;
      coreMat.uniforms.uEnergy.value = currentEnergy;
      coreMat.uniforms.uAudioLevel.value = smoothAudio;
      coreMat.uniforms.uColorPrimary.value.copy(currentPrimary);
      coreMat.uniforms.uColorSecondary.value.copy(currentSecondary);

      haloMat.uniforms.uTime.value = elapsed;
      haloMat.uniforms.uEnergy.value = currentEnergy;
      haloMat.uniforms.uAudioLevel.value = smoothAudio;
      haloMat.uniforms.uColorPrimary.value.copy(currentPrimary);
      haloMat.uniforms.uColorSecondary.value.copy(currentSecondary);

      // Sync material colors
      cageMat.color.copy(currentPrimary);
      coilMat.color.copy(currentPrimary);
      ring1Mat.color.copy(currentPrimary);
      ring2Mat.color.copy(currentSecondary);
      ring3Mat.color.copy(currentPrimary);
      particlesMat.color.copy(currentPrimary);
      waveMat.color.copy(currentPrimary);

      // Core & cage breathing
      const coreScale = 1 + Math.sin(elapsed * 3.1) * 0.035 + smoothAudio * 0.14;
      coreMesh.scale.setScalar(coreScale);
      cageMesh.rotation.y += dt * 0.65 * currentSpeed;
      cageMesh.rotation.x += dt * 0.35 * currentSpeed;
      cageMesh.scale.setScalar(1 + smoothAudio * 0.18);

      // Stator rotation
      statorGroup.rotation.z -= dt * 0.25 * currentSpeed;

      // 3D Gimbal Rings precession
      ring1Group.rotation.z += dt * 1.15 * currentSpeed;
      ring1Group.rotation.x = 0.32 + Math.sin(elapsed * 0.8) * 0.18;

      ring2Group.rotation.z -= dt * 0.72 * currentSpeed;
      ring2Group.rotation.y = -0.34 + Math.cos(elapsed * 0.65) * 0.22;

      ring3Group.rotation.z += dt * 0.38 * currentSpeed;
      ring3Group.rotation.x = 0.14 + Math.sin(elapsed * 0.5 + 1.2) * 0.15;

      // Shockwave pulse in active states
      const activeWave =
        stateRef.current === "listening" ||
        stateRef.current === "speaking" ||
        stateRef.current === "alert";
      if (activeWave) {
        const cycle = (elapsed * (stateRef.current === "speaking" ? 1.5 : 0.9)) % 1;
        waveMesh.scale.setScalar(1 + cycle * 1.75);
        waveMat.opacity = (1 - cycle) * (0.45 + smoothAudio * 0.4);
      } else {
        waveMat.opacity *= 0.88;
      }

      // Update orbiting particles
      const posAttr = particlesGeo.getAttribute("position") as THREE.BufferAttribute;
      const posArr = posAttr.array as Float32Array;
      for (let i = 0; i < particleCount; i++) {
        particleAngles[i] += dt * particleSpeeds[i] * (0.45 + currentSpeed * 0.55);
        const a = particleAngles[i];
        const r = particleRadii[i] * (1 + smoothAudio * 0.08);
        const inc = particleInclinations[i];
        posArr[i * 3] = Math.cos(a) * r;
        posArr[i * 3 + 1] = Math.sin(a) * r * Math.cos(inc);
        posArr[i * 3 + 2] = Math.sin(a) * r * Math.sin(inc);
      }
      posAttr.needsUpdate = true;

      // Smooth spring-back when not dragging
      if (!isDragging) {
        targetRotX *= Math.exp(-dt * 1.8);
        targetRotY *= Math.exp(-dt * 1.8);
      }
      root.rotation.x += (targetRotX + hoverParallaxX - root.rotation.x) * lerpAlpha;
      root.rotation.y += (targetRotY + hoverParallaxY - root.rotation.y) * lerpAlpha;

      renderer.render(scene, camera);
    };

    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("friday-pause-render", onPause);
      window.removeEventListener("friday-resume-render", onResume);
      document.removeEventListener("visibilitychange", onVisibility);
      resizeObserver.disconnect();
      dom.removeEventListener("pointerdown", onPointerDown);
      dom.removeEventListener("pointermove", onPointerMove);
      dom.removeEventListener("pointerup", onPointerUp);
      dom.removeEventListener("dblclick", onDoubleClick);
      geometries.forEach((g) => g.dispose());
      materials.forEach((m) => m.dispose());
      renderer.dispose();
      if (dom.parentNode === container) {
        container.removeChild(dom);
      }
    };
  }, [compact]);

  return (
    <div
      ref={containerRef}
      className="reactor-canvas-host"
      title="Click reactor core to toggle microphone • Drag to rotate • Double-click to reset"
    />
  );
};

export const ReactorCanvas = React.memo(ReactorCanvasComponent, (prev, next) => {
  return (
    prev.state === next.state &&
    prev.compact === next.compact &&
    Math.abs(prev.audioLevel - next.audioLevel) < 0.05
  );
});
