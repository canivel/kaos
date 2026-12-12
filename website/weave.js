// A moving trefoil. Each strand follows the curve in a twisting local frame.
// The vertex shader computes all positions, so there's no per-frame mesh upload.
(() => {
  const scene = document.querySelector('.scene');
  const canvas = scene.querySelector('canvas');
  const toggle = scene.querySelector('button');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const preview = document.querySelector('.desk-shot video');
  // Keep the animation and the silent desktop preview on one pause control.
  function syncPreview() {
    const play = !paused && visible && !document.hidden;
    if (play) preview.play().catch(() => {});
    else preview.pause();
  }
  let visible = false, paused = motion.matches;
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false });
  if (!gl) return;

  const vertex = `#version 300 es
    precision highp float;
    uniform float time, scale;
    uniform vec2 tilt;
    out vec3 tint;
    const float TAU = 6.2831853;

    float noise1(uint x) {
      x ^= x >> 16;
      x *= 0x7feb352du;
      x ^= x >> 15;
      x *= 0x846ca68bu;
      x ^= x >> 16;
      return float(x) / 4294967296.;
    }
    mat2 turn(float a) {
      float c = cos(a), s = sin(a);
      return mat2(c,s,-s,c);
    }
    vec3 curve(float t) {
      return vec3(sin(t)+2.*sin(2.*t),cos(t)-2.*cos(2.*t),-1.24*sin(3.*t));
    }
    void main() {
      uint id = uint(gl_VertexID);
      uint strand = id / 1800u;
      float u = float(id % 1800u)/1800.;
      float seed = noise1(strand+1u);
      float r = noise1(id+133u);
      float a = noise1(id+7881u);
      float b = noise1(id+9918u);
      float t = TAU*(u+seed) + time*(.082+.023*seed);
      vec3 p = curve(t);
      vec3 tangent = normalize(curve(t+.002)-curve(t-.002));
      vec3 across = normalize(cross(tangent,vec3(0,0,1)));
      vec3 up = cross(across,tangent);
      float phase = 3.*t + time*.6;
      float twist = 2.*t + .67*sin(phase)+.48*sin(2.*t-time*.43)+time*.24;
      float v = float(strand)/144.;
      float angle = TAU*v + .24*sin(phase+TAU*v);
      float radius = .78+.16*sin(phase+.8)+.08*cos(5.*t-time);
      vec2 tube = vec2(cos(angle),.68*sin(angle));
      float intensity = .28+.9*seed*seed;
      float size = 1.95;
      if (strand >= 144u) {
        // Fine scattered fibers around the organized core.
        float fuzz = pow(r,1.8);
        tube *= 1.+(a-.34)*fuzz*1.9;
        tube.y += (b-.5)*fuzz*1.7;
        intensity = .14+.72*a*a;
        size = 1.25+b*b*1.55;
      } else {
        tube *= 1.+.09*sin(phase*2.+5.*angle)+.029*sin(phase*3.+47.*seed);
        tube += (vec2(a,b)-.5)*.022;
      }
      vec2 offset = turn(twist)*tube*radius;
      p += across*offset.x + up*offset.y;
      if (strand >= 192u) {
        p = vec3(r-.5,a-.5,b-.5)*9.;
        p.xy += .16*vec2(sin(time*.4+a*7.),cos(time*.33+7.*b));
        intensity = (.13+1.2*pow(noise1(id+2342u),6.))*(1.-smoothstep(2.4,4.7,length(p.xy)));
        size = 1.65+pow(b,9.)*2.6;
      }
      p.yz = turn(.36+.16*sin(time*.26)+tilt.y)*p.yz;
      p.xz = turn(-.12+.18*sin(time*.23)+tilt.x)*p.xz;
      p.xy = turn(.72+.14*sin(.28*time))*p.xy;
      float light = smoothstep(-1.9,2.,p.z);
      vec3 violet = mix(vec3(.34,.075,1.),vec3(.65,.46,1.),light);
      violet = mix(violet,vec3(.91,.85,1.),.85*pow(.5+.5*cos(phase+angle),4.));
      tint = violet*intensity*(.25+light*.74);
      gl_Position = vec4(p.xy * vec2(1.,.98) / 4.27,0.,1.);
      gl_PointSize = max(1.,size*scale);
    }`;
  const fragment = `#version 300 es
    precision highp float;
    in vec3 tint;
    out vec4 color;
    void main() {
      float d = length(gl_PointCoord-.5);
      color = vec4(tint*(1.-smoothstep(.08,.52,d)),1.);
    }`;

  const program = gl.createProgram();
  for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, code);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return;
  gl.useProgram(program);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE);
  const uniform = name => gl.getUniformLocation(program, name);
  const time = uniform('time'), scale = uniform('scale'), tilt = uniform('tilt');

  let x = 0, y = 0, targetX = 0, targetY = 0, pointer;
  let clock = 0, last = 0, request = 0;
  function draw() {
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform1f(time, clock);
    gl.uniform2f(tilt, x, y);
    gl.drawArrays(gl.POINTS, 0, 196 * 1800);
  }
  function frame(now) {
    request = 0;
    if (!visible || paused || document.hidden) return;
    // Limit GPU work on phones and high-refresh displays.
    const interval = canvas.width < 950 ? 1000 / 30 : 1000 / 60;
    if (now - last < interval - 1) {
      resume();
      return;
    }
    const dt = Math.min(.05, (now - last) / 1000);
    last = now;
    clock += dt;
    const ease = 1 - Math.exp(-dt * 7);
    x += (targetX - x) * ease;
    y += (targetY - y) * ease;
    draw();
    resume();
  }
  function resume() {
    if (!request && visible && !paused && !document.hidden) request = requestAnimationFrame(frame);
  }
  function resize() {
    const size = Math.min(1800, Math.round(canvas.clientWidth * Math.max(1.5, Math.min(devicePixelRatio, 2))));
    canvas.width = canvas.height = size;
    gl.viewport(0, 0, size, size);
    gl.uniform1f(scale, size / 815);
    draw();
  }
  function playback(stop) {
    paused = stop;
    syncPreview();
    toggle.setAttribute('aria-label', paused ? 'Play animation' : 'Pause animation');
    scene.classList.toggle('paused', paused);
    resume();
  }
  canvas.addEventListener('pointerdown', e => {
    pointer = e;
    canvas.setPointerCapture(e.pointerId);
    scene.classList.add('touched');
  });
  canvas.addEventListener('pointermove', e => {
    if (!pointer || e.pointerId !== pointer.pointerId) return;
    targetX += (e.clientX - pointer.clientX) * .008;
    targetY += (e.clientY - pointer.clientY) * .008;
    pointer = e;
    if (paused) {
      x = targetX;
      y = targetY;
      draw();
    }
  });
  canvas.addEventListener('lostpointercapture', () => { pointer = null; });
  toggle.addEventListener('click', () => playback(!paused));
  motion.addEventListener('change', () => playback(motion.matches));
  document.addEventListener('visibilitychange', () => { syncPreview(); resume(); });
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    syncPreview();
    resume();
  }).observe(canvas);
  new ResizeObserver(resize).observe(canvas);
  resize();
  playback(paused);
  scene.classList.add('ready');
  canvas.addEventListener('webglcontextlost', () => {
    playback(true);
    scene.classList.remove('ready');
  });
})();
