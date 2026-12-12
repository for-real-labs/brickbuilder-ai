import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { RoundedBox } from '@react-three/drei';
import * as THREE from 'three';
import { panels, sides, type Artwork, type Panel, type Side } from './design';

import { AccessoryMesh } from './AccessoryMesh';
import type { Accessory } from './OrderKit';

const porcelain = '#faf8f3';
function Box({
  at,
  size,
  color = porcelain,
}: {
  at: [number, number, number];
  size: [number, number, number];
  color?: string;
}) {
  return (
    <RoundedBox args={size} position={at} radius={0.6} smoothness={3}>
      <meshStandardMaterial color={color} />
    </RoundedBox>
  );
}

function Patch({
  panel,
  src,
  y,
  radius,
  angle = 0,
  depth = 0,
}: {
  panel: Panel;
  src?: string;
  y: number;
  radius?: number;
  angle?: number;
  depth?: number;
}) {
  const [tex, setTex] = useState<THREE.Texture>();
  useEffect(() => {
    setTex(undefined);
    if (!src) return;
    let active = true;
    const texture = new THREE.TextureLoader().load(src, (map) => {
      map.colorSpace = THREE.SRGBColorSpace;
      if (active) setTex(map);
    });
    return () => {
      active = false;
      texture.dispose();
    };
  }, [src]);
  const { width, height } = panels[panel];
  if (!tex) return null;
  return (
    <group rotation-y={angle}>
      <mesh position={[0, y, depth]}>
        {radius ? (
          <cylinderGeometry
            args={[
              radius,
              radius,
              height,
              48,
              1,
              true,
              -width / (2 * radius),
              width / radius,
            ]}
          />
        ) : (
          <planeGeometry args={[width, height]} />
        )}
        <meshStandardMaterial
          map={tex}
          transparent
          depthWrite={false}
          polygonOffset
          polygonOffsetFactor={-2}
        />
      </mesh>
    </group>
  );
}

function Arm({ sign, art }: { sign: number; art: Artwork }) {
  const panel = sign > 0 ? 'leftSleeve' : 'rightSleeve';
  return (
    <group position={[sign * 8.5, 24, 0]} rotation-z={sign * 0.15}>
      <mesh>
        <capsuleGeometry args={[2.55, 7, 6, 24]} />
        <meshStandardMaterial color={porcelain} />
      </mesh>
      <Patch
        panel={panel}
        src={art[panel]}
        y={0}
        radius={2.57}
        angle={(sign * Math.PI) / 2}
      />
      <group position={[0, -6.8, 0.8]} rotation-y={Math.PI / 2}>
        <mesh rotation-z={-Math.PI * 0.25}>
          <torusGeometry args={[1.9, 0.82, 12, 32, Math.PI * 1.5]} />
          <meshStandardMaterial color={porcelain} />
        </mesh>
      </group>
    </group>
  );
}

function Body({
  art,
  side,
  offset,
  accessories,
}: {
  accessories: Accessory[];
  art: Artwork;
  side: Side;
  offset: number;
}) {
  const head = accessories.find(p => p.group === 'Extra head');
  const headColor = head ? (head.color === 14 ? '#f2cd37' : '#f6d7b3') : porcelain;
  const ref = useRef<THREE.Group>(null);
  const shape = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(-7.5, 17);
    s.lineTo(7.5, 17);
    s.lineTo(5.9, 29);
    s.lineTo(-5.9, 29);
    s.closePath();
    return s;
  }, []);
  useFrame((_, dt) => {
    const target = (sides.indexOf(side) * Math.PI) / 2 + offset;
    const delta = target - ref.current!.rotation.y;
    ref.current!.rotation.y +=
      Math.atan2(Math.sin(delta), Math.cos(delta)) * (1 - Math.exp(-dt * 12));
  });
  return (
    <group ref={ref} position-y={-20}>
      <mesh position={[0, 0, -3.55]}>
        <extrudeGeometry
          args={[
            shape,
            {
              depth: 7.1,
              bevelEnabled: true,
              bevelThickness: 0.35,
              bevelSize: 0.35,
              bevelSegments: 3,
            },
          ]}
        />
        <meshStandardMaterial color={porcelain} />
      </mesh>
      <Patch panel="chest" src={art.chest} y={23} depth={3.92} />
      <Patch panel="back" src={art.back} y={23} angle={Math.PI} depth={3.92} />
      {accessories.filter(p => p.group !== 'Extra head').map(p => <AccessoryMesh key={p.sku} part={p} />)}
      <mesh position-y={34}>
        <cylinderGeometry args={[4.95, 4.95, 8.7, 64]} />
        <meshStandardMaterial color={headColor} />
      </mesh>
      <mesh position-y={39.2}>
        <cylinderGeometry args={[2.5, 2.5, 1.8, 48]} />
        <meshStandardMaterial color={headColor} />
      </mesh>
      <Patch panel="face" src={art.face} y={34} radius={4.97} />
      <Patch
        panel="helmetBack"
        src={art.helmetBack}
        y={34}
        radius={4.97}
        angle={Math.PI}
      />
      <Box at={[0, 15.7, 0]} size={[15.4, 2.1, 7.7]} />
      {[-1, 1].map((sign) => (
        <React.Fragment key={sign}>
          <Arm sign={sign} art={art} />
          <Box at={[sign * 4, 8.3, 0]} size={[7.65, 13.4, 7.7]} />
          <group position-x={sign * 4}>
            <Patch
              panel={sign > 0 ? 'leftLeg' : 'rightLeg'}
              src={art[sign > 0 ? 'leftLeg' : 'rightLeg']}
              y={9}
              depth={3.88}
            />
            <Patch
              panel={sign > 0 ? 'leftLegBack' : 'rightLegBack'}
              src={art[sign > 0 ? 'leftLegBack' : 'rightLegBack']}
              y={9}
              angle={Math.PI}
              depth={3.88}
            />
          </group>
          <Box at={[sign * 4, 2, 0.75]} size={[7.65, 4, 9.2]} />
        </React.Fragment>
      ))}
    </group>
  );
}

export default function Figure(props: {
  art: Artwork;
  side: Side;
  viewVersion: number;
  accessories: Accessory[];
}) {
  const [offset, setOffset] = useState(0);
  const drag = useRef<{ start: number; angle: number } | null>(null);
  useEffect(() => {
    setOffset(0);
  }, [props.side, props.viewVersion]);
  return (
    <div
      className="minifig-canvas"
      onPointerDown={(e) => {
        drag.current = { start: e.clientX, angle: offset };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (drag.current)
          setOffset(
            drag.current.angle + (e.clientX - drag.current.start) * 0.015
          );
      }}
      onPointerUp={() => {
        drag.current = null;
      }}
      onPointerCancel={() => {
        drag.current = null;
      }}
    >
      <Canvas
        camera={{ position: [0, 4, 65], fov: 44 }}
        dpr={[1, 2]}
        onCreated={({ camera }) => camera.lookAt(0, 0, 0)}
      >
        <ambientLight intensity={1.25} />
        <directionalLight position={[-28, 45, 30]} intensity={2} />
        <directionalLight position={[20, 8, -18]} intensity={1} />
        <Body {...props} offset={offset} />
      </Canvas>
    </div>
  );
}
