// Locally bundled on-demand Three.js 3MF/STL viewer + fireproof-dark lightbox.
// Zero bytes of Three.js load until the visitor asks for 3D; works offline.

type ClipAxis = "off" | "x" | "y" | "z";

type ThreeDeps = {
  THREE: typeof import("three");
  ThreeMFLoader: typeof import("three/examples/jsm/loaders/3MFLoader.js").ThreeMFLoader;
  STLLoader: typeof import("three/examples/jsm/loaders/STLLoader.js").STLLoader;
  RoomEnvironment: typeof import("three/examples/jsm/environments/RoomEnvironment.js").RoomEnvironment;
  toCreasedNormals: typeof import("three/examples/jsm/utils/BufferGeometryUtils.js").toCreasedNormals;
  CameraControls: typeof import("camera-controls").default;
  ViewportGizmo: typeof import("three-viewport-gizmo").ViewportGizmo;
};

const BODY_PALETTE = [0xd6d2c4, 0xc3beb0, 0xd8c3b0, 0xbec5be] as const;

// Paint back faces flat, so a section through a closed solid looks filled: one colour for a
// printable part, each part's own colour with hatching in an assembly (same colour twice = no hatching).
// Only while a section is on: otherwise the colour bleeds into the model's edges.
const FLAT_BACK_FACES = `
#if NUM_CLIPPING_PLANES > 0
  #ifdef FLIP_SIDED // THREE.BackSide swaps what counts as the front
    bool isCut = gl_FrontFacing;
  #else
    bool isCut = !gl_FrontFacing;
  #endif
  if (isCut) {
    float hatch = 1.0 - smoothstep(1.0, 2.0, abs(mod(gl_FragCoord.x + gl_FragCoord.y, 10.0) - 5.0));
    gl_FragColor.rgb = mix(cutColor, hatchColor, hatch);
  }
#endif`;
const CUT_COLOR = [0.66, 0.34, 0.24] as const;

// Where OpenSCAD's iso picture looks from (rotation 55,0,25), so 3D continues it.
const DEG = Math.PI / 180;
const ISO_DIR = [
  Math.sin(25 * DEG) * Math.sin(55 * DEG),
  -Math.cos(25 * DEG) * Math.sin(55 * DEG),
  Math.cos(55 * DEG),
] as const;

let threePromise: Promise<ThreeDeps> | null = null;
let controlsInstalled = false;

function loadThree(): Promise<ThreeDeps> {
  if (!threePromise) {
    threePromise = Promise.all([
      import("three"),
      import("three/examples/jsm/loaders/3MFLoader.js"),
      import("three/examples/jsm/loaders/STLLoader.js"),
      import("three/examples/jsm/environments/RoomEnvironment.js"),
      import("three/examples/jsm/utils/BufferGeometryUtils.js"),
      import("camera-controls"),
      import("three-viewport-gizmo"),
    ])
      .then(([THREE, mf3, stl, env, geomUtils, cc, gizmo]) => {
        if (!controlsInstalled) {
          cc.default.install({ THREE });
          controlsInstalled = true;
        }
        return {
          THREE,
          ThreeMFLoader: mf3.ThreeMFLoader,
          STLLoader: stl.STLLoader,
          RoomEnvironment: env.RoomEnvironment,
          toCreasedNormals: geomUtils.toCreasedNormals,
          CameraControls: cc.default,
          ViewportGizmo: gizmo.ViewportGizmo,
        };
      })
      .catch((err) => {
        threePromise = null;
        throw err;
      });
  }
  return threePromise;
}

function parseMaxBed(raw: string | undefined): [number, number, number] | null {
  if (!raw) return null;
  const nums = raw.split(",").map((s) => Number(s.trim()));
  if (nums.length !== 3 || nums.some((n) => !Number.isFinite(n) || n <= 0)) return null;
  return [nums[0]!, nums[1]!, nums[2]!];
}

function isEditableTarget(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false;
  if (el instanceof HTMLInputElement) return !["radio", "checkbox", "range", "button"].includes(el.type);
  return el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable;
}

type StaticViewInfo = {
  src: string;
  alt: string;
  caption: string;
  index: number;
  total: number;
};

type ModelInfo = {
  url: string;
  label: string;
  maxBed: [number, number, number] | null;
  /** Several parts in their own colours, instead of one printable file. */
  assembly: boolean;
};

type ViewerEngine = {
  loadModel: (model: ModelInfo, seq: number) => Promise<void>;
  resetView: () => void;
  resize: () => void;
  setClipAxis: (axis: ClipAxis) => { min: number; max: number; value: number } | null;
  setClipValue: (value: number) => void;
  setShowBed: (show: boolean) => void;
  setMaxBed: (maxBed: [number, number, number] | null) => void;
  getBounds: () => { x: number; y: number; z: number } | null;
  dispose: () => void;
};

type LightboxApi = {
  open: (info: StaticViewInfo) => void;
  isOpen: () => boolean;
  update: (info: StaticViewInfo) => void;
};

function initStage(lightbox: LightboxApi): (delta: -1 | 1) => StaticViewInfo | null {
  const stage = document.querySelector<HTMLElement>("[data-stage]");
  if (!stage) return () => null;

  const toggleBtn = stage.querySelector<HTMLButtonElement>("[data-toggle-3d]");
  const viewerEl = stage.querySelector<HTMLElement>("[data-viewer]");
  const toolsEl = stage.querySelector<HTMLElement>("[data-3d-tools]");
  const captionEl = stage.querySelector<HTMLElement>("[data-stage-caption]");
  const hintStatic = stage.querySelector<HTMLElement>("[data-hint-static]");
  const hint3d = stage.querySelector<HTMLElement>("[data-hint-3d]");
  const expandBtn = stage.querySelector<HTMLButtonElement>("[data-expand-stage]");
  const resetBtn = stage.querySelector<HTMLButtonElement>("[data-reset-3d]");
  const bedBtn = stage.querySelector<HTMLButtonElement>("[data-bed-3d]");
  const clipRadios = Array.from(stage.querySelectorAll<HTMLInputElement>('input[name="clip-axis"]'));
  const clipRange = stage.querySelector<HTMLInputElement>("[data-clip-range]");
  const clip = stage.querySelector<HTMLElement>("[data-clip]");
  const clipValue = stage.querySelector<HTMLElement>("[data-clip] output");
  const stageRadios = Array.from(stage.querySelectorAll<HTMLInputElement>('input[name="stage"]'));
  const groups = Array.from(stage.querySelectorAll<HTMLElement>(".stage-group"));

  const defaultModel = stage.dataset.defaultModel || stage.dataset.defaultStl || "";
  const defaultMaxBed = parseMaxBed(stage.dataset.defaultMaxBed);
  const defaultLabel = stage.dataset.defaultLabel ?? "Part";

  let mode3d = false;
  let activeLabel = "";
  let activeMaxBed: [number, number, number] | null = defaultMaxBed;
  let showBed = false;
  let activeClipAxis: ClipAxis = "off";
  let engine: ViewerEngine | null = null;
  let loadSeq = 0;

  const activeStageRadio = () => stageRadios.find((r) => r.checked) ?? null;

  function activeStageId(): string {
    const sr = activeStageRadio();
    return sr ? sr.value : (groups[0]?.dataset.stageId ?? "");
  }

  function currentActiveImage(): HTMLAnchorElement | null {
    const id = activeStageId();
    if (!id) return null;
    const vr = stage?.querySelector<HTMLInputElement>(`input[name="view-${id}"]:checked`);
    if (vr) {
      const a = stage?.querySelector<HTMLAnchorElement>(
        `.stage-group[data-stage-id="${id}"] .stage-img[data-view="${vr.value}"]`,
      );
      if (a) return a;
    }
    return stage?.querySelector<HTMLAnchorElement>(`.stage-group[data-stage-id="${id}"] .stage-img`) ?? null;
  }

  function currentViewInfo(): StaticViewInfo | null {
    const id = activeStageId();
    if (!id) return null;
    const radios = Array.from(stage?.querySelectorAll<HTMLInputElement>(`input[name="view-${id}"]`) ?? []);
    const idx = Math.max(
      0,
      radios.findIndex((r) => r.checked),
    );
    const a = currentActiveImage();
    if (!a) return null;
    const thumb = a.querySelector("img");
    return {
      src: a.getAttribute("href") ?? "",
      alt: thumb?.alt ?? "",
      caption: a.dataset.caption ?? "",
      index: idx,
      total: Math.max(1, radios.length),
    };
  }

  function stepStaticView(delta: -1 | 1): StaticViewInfo | null {
    const id = activeStageId();
    if (!id) return null;
    const radios = Array.from(stage?.querySelectorAll<HTMLInputElement>(`input[name="view-${id}"]`) ?? []);
    if (radios.length <= 1) return currentViewInfo();
    const cur = radios.findIndex((r) => r.checked);
    const next = ((cur === -1 ? 0 : cur) + delta + radios.length) % radios.length;
    const target = radios[next]!;
    target.checked = true;
    syncChrome();
    return currentViewInfo();
  }

  function syncBedButton() {
    if (!bedBtn) return;
    if (activeMaxBed) {
      bedBtn.hidden = false;
      bedBtn.textContent = `Bed ${Math.round(activeMaxBed[0])}×${Math.round(activeMaxBed[1])}`;
      bedBtn.setAttribute("aria-pressed", showBed ? "true" : "false");
    } else {
      bedBtn.hidden = true;
      bedBtn.setAttribute("aria-pressed", "false");
    }
  }

  function syncClipUI(rangeInfo?: { min: number; max: number; value: number } | null) {
    if (!clip || !clipRange || !clipValue) return;
    clip.hidden = activeClipAxis === "off" || !rangeInfo;
    if (!rangeInfo) return;
    clipRange.min = String(rangeInfo.min);
    clipRange.max = String(rangeInfo.max);
    clipRange.value = String(rangeInfo.value);
    sayClip(rangeInfo.value);
  }

  /** Where the section is, for the eye and for a screen reader. */
  function sayClip(value: number) {
    const words = `${activeClipAxis.toUpperCase()} ${value.toFixed(1)} mm`;
    if (clipValue) clipValue.textContent = words;
    clipRange?.setAttribute("aria-valuetext", words);
  }

  function resetClipControls() {
    activeClipAxis = "off";
    for (const r of clipRadios) r.checked = r.value === "off";
    syncClipUI(null);
  }

  function syncChrome() {
    toggleBtn?.setAttribute("aria-pressed", mode3d ? "true" : "false");
    if (viewerEl) viewerEl.hidden = !mode3d;
    if (toolsEl) toolsEl.hidden = !mode3d;
    for (const g of groups) g.style.display = mode3d ? "none" : "";
    if (expandBtn) expandBtn.hidden = mode3d;
    if (resetBtn) resetBtn.hidden = !mode3d;
    if (hintStatic) hintStatic.hidden = mode3d;
    if (hint3d) hint3d.hidden = !mode3d;
    syncBedButton();
    if (captionEl) captionEl.textContent = mode3d ? `${activeLabel}, 3D view` : (currentViewInfo()?.caption ?? "");
  }

  function setError(msg: string) {
    if (!viewerEl) return;
    let notice = viewerEl.querySelector<HTMLElement>(".viewer-status");
    if (!notice) {
      notice = document.createElement("p");
      notice.className = "viewer-status";
      viewerEl.appendChild(notice);
    }
    notice.textContent = msg;
    const canvas = viewerEl.querySelector("canvas");
    if (canvas) canvas.hidden = true;
  }

  function clearStatus() {
    if (!viewerEl) return;
    viewerEl.querySelector(".viewer-status")?.remove();
    const canvas = viewerEl.querySelector("canvas");
    if (canvas) canvas.hidden = false;
  }

  function createEngine(container: HTMLElement, deps: ThreeDeps): ViewerEngine {
    const { THREE, ThreeMFLoader, STLLoader, RoomEnvironment, toCreasedNormals, CameraControls, ViewportGizmo } = deps;

    // OpenSCAD parts are Z-up; keep Object3D.DEFAULT_UP aligned so CameraControls and ViewportGizmo match.
    THREE.Object3D.DEFAULT_UP.set(0, 0, 1);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x1c1b1a);

    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 10000);
    camera.up.set(0, 0, 1);

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.localClippingEnabled = false;
    container.textContent = "";
    container.appendChild(renderer.domElement);

    const pmrem = new THREE.PMREMGenerator(renderer);
    const envScene = new RoomEnvironment();
    const envRT = pmrem.fromScene(envScene, 0.04);
    scene.environment = envRT.texture;
    scene.environmentIntensity = 0.72;
    envScene.dispose();
    pmrem.dispose();

    const key = new THREE.DirectionalLight(0xfff8ef, 1.3);
    key.position.set(1.2, -1.6, 2.2);
    scene.add(key);
    const fill = new THREE.DirectionalLight(0xc9c6bd, 0.45);
    fill.position.set(-2, 1.2, 0.6);
    scene.add(fill);
    const rim = new THREE.DirectionalLight(0xe08a6e, 0.35);
    rim.position.set(0.4, 2.2, 1.0);
    scene.add(rim);

    const controls = new CameraControls(camera, renderer.domElement);
    controls.smoothTime = 0.22;
    controls.draggingSmoothTime = 0.12;
    controls.dollyToCursor = false;
    // One finger up or down scrolls the page (touch-action in Stage.astro), so two fingers tilt.
    controls.touches.two = CameraControls.ACTION.TOUCH_DOLLY_ROTATE;

    const monoFont = getComputedStyle(container).getPropertyValue("--fp-mono").trim() || "ui-monospace, monospace";
    const gizmo = new ViewportGizmo(camera, renderer, {
      container,
      type: "sphere",
      placement: "top-right",
      size: 88,
      offset: { top: 8, right: 8 },
      className: "viewer-gizmo",
      background: { enabled: true, color: 0x282726, opacity: 0.75, hover: { color: 0x343331, opacity: 0.9 } },
      font: { family: monoFont, weight: 700 },
      x: { label: "X", color: 0xdb5f53, labelColor: 0x1c1b1a },
      y: { label: "Y", color: 0x879a39, labelColor: 0x1c1b1a },
      z: { label: "Z", color: 0x4d8ec6, labelColor: 0x1c1b1a },
    });

    const stlLoader = new STLLoader();
    const mf3Loader = new ThreeMFLoader();
    const clipPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), Number.POSITIVE_INFINITY);

    let currentGroup: import("three").Group | null = null;
    let currentGrid: import("three").GridHelper | null = null;
    let currentBedOutline: import("three").LineLoop | null = null;
    let currentMaxBed: [number, number, number] | null = null;
    let currentShowBed = false;
    let currentSize: { x: number; y: number; z: number } | null = null;
    let currentIsAssembly = false;
    let translucent: { outside: import("three").Material; cutFace: import("three").Mesh }[] = [];
    let fittedCam: import("three").Vector3 | null = null;
    let fittedTarget: import("three").Vector3 | null = null;
    let gizmoActive = false;
    let disposed = false;
    let rafId: number | null = null;
    const clock = new THREE.Clock();

    function setToneMapping(neutral: boolean) {
      renderer.toneMapping = neutral ? THREE.NeutralToneMapping : THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = neutral ? 0.6 : 1.05;
    }

    function renderFrame() {
      if (disposed) return;
      const delta = Math.min(clock.getDelta(), 0.1);
      const updated = controls.update(delta);
      // ACES bleaches the strong colours of an assembly. The gizmo shares the renderer and keeps ACES.
      setToneMapping(currentIsAssembly);
      renderer.render(scene, camera);
      setToneMapping(false);
      gizmo.render();
      if (updated || gizmoActive || gizmo.animating) {
        rafId = requestAnimationFrame(renderFrame);
      } else {
        rafId = null;
      }
    }

    function requestRender() {
      if (disposed || rafId !== null) return;
      clock.getDelta();
      rafId = requestAnimationFrame(renderFrame);
    }

    gizmo.addEventListener("start", () => {
      gizmoActive = true;
      controls.enabled = false;
      requestRender();
    });
    gizmo.addEventListener("change", () => {
      controls.setPosition(camera.position.x, camera.position.y, camera.position.z, false);
      requestRender();
    });
    gizmo.addEventListener("end", () => {
      gizmoActive = false;
      controls.enabled = true;
      requestRender();
    });

    controls.addEventListener("update", () => {
      controls.getTarget(gizmo.target);
      gizmo.cameraUpdate();
      requestRender();
    });
    controls.addEventListener("wake", requestRender);
    controls.addEventListener("control", requestRender);
    // Without a frame after release, camera-controls ignores the next drag.
    controls.addEventListener("controlend", requestRender);

    const gizmoEl = container.querySelector<HTMLElement>(".viewer-gizmo");
    if (gizmoEl) {
      gizmoEl.addEventListener("pointermove", requestRender);
      gizmoEl.addEventListener("pointerdown", requestRender);
      gizmoEl.addEventListener("pointerleave", requestRender);
    }

    function disposeObject(obj: import("three").Object3D) {
      obj.traverse((child) => {
        if (child instanceof THREE.Mesh || child instanceof THREE.Line || child instanceof THREE.LineLoop) {
          child.geometry.dispose();
          const mat = child.material;
          if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
          else mat.dispose();
        }
      });
    }

    function disposeCurrentModel() {
      if (currentGroup) {
        scene.remove(currentGroup);
        disposeObject(currentGroup);
        currentGroup = null;
      }
      translucent = [];
      currentSize = null;
    }

    function rebuildGridAndBed() {
      if (currentGrid) {
        scene.remove(currentGrid);
        currentGrid.geometry.dispose();
        const mat = currentGrid.material;
        if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
        else mat.dispose();
        currentGrid = null;
      }
      if (currentBedOutline) {
        scene.remove(currentBedOutline);
        currentBedOutline.geometry.dispose();
        (currentBedOutline.material as import("three").Material).dispose();
        currentBedOutline = null;
      }
      const partSpan = currentSize ? Math.max(currentSize.x, currentSize.y) * 1.6 : 40;
      const bedSpan = currentShowBed && currentMaxBed ? Math.max(currentMaxBed[0], currentMaxBed[1]) * 1.15 : 0;
      const span = Math.max(40, Math.ceil(Math.max(partSpan, bedSpan) / 10) * 10);
      currentGrid = new THREE.GridHelper(span, span / 10, 0x4a4845, 0x2d2c2a);
      currentGrid.rotation.x = Math.PI / 2;
      currentGrid.position.z = -0.1; // clear of the part's underside, or it shows through sections
      scene.add(currentGrid);

      if (currentShowBed && currentMaxBed) {
        const hw = currentMaxBed[0] / 2;
        const hd = currentMaxBed[1] / 2;
        const z = 0.05;
        const pts = [
          new THREE.Vector3(-hw, -hd, z),
          new THREE.Vector3(hw, -hd, z),
          new THREE.Vector3(hw, hd, z),
          new THREE.Vector3(-hw, hd, z),
        ];
        const geo = new THREE.BufferGeometry().setFromPoints(pts);
        const mat = new THREE.LineBasicMaterial({ color: 0xcf6a4c });
        currentBedOutline = new THREE.LineLoop(geo, mat);
        scene.add(currentBedOutline);
      }
      requestRender();
    }

    function resetView() {
      if (!fittedCam || !fittedTarget) return;
      void controls.setLookAt(
        fittedCam.x,
        fittedCam.y,
        fittedCam.z,
        fittedTarget.x,
        fittedTarget.y,
        fittedTarget.z,
        true,
      );
      requestRender();
    }

    function setClipping(on: boolean) {
      renderer.localClippingEnabled = on;
      // With depth on, the outside covers the cut face everywhere but at the cut.
      for (const { outside, cutFace } of translucent) {
        outside.depthWrite = on;
        cutFace.visible = on;
      }
    }

    function setClipAxis(axis: ClipAxis): { min: number; max: number; value: number } | null {
      if (axis === "off" || !currentSize) {
        setClipping(false);
        clipPlane.constant = Number.POSITIVE_INFINITY;
        requestRender();
        return null;
      }
      setClipping(true);
      let min = 0;
      let max = currentSize.z;
      if (axis === "z") {
        clipPlane.normal.set(0, 0, -1);
        min = 0;
        max = currentSize.z;
      } else if (axis === "x") {
        clipPlane.normal.set(-1, 0, 0);
        min = -currentSize.x / 2;
        max = currentSize.x / 2;
      } else {
        // The camera starts on the -Y side, so cut away the near half.
        clipPlane.normal.set(0, 1, 0);
        min = -currentSize.y / 2;
        max = currentSize.y / 2;
      }
      const value = Math.round(((min + max) / 2) * 2) / 2;
      setClipValue(value);
      return { min: Math.floor(min * 2) / 2, max: Math.ceil(max * 2) / 2, value };
    }

    function setClipValue(value: number) {
      clipPlane.constant = clipPlane.normal.y > 0 ? -value : value;
      requestRender();
    }

    function setShowBed(show: boolean) {
      currentShowBed = show;
      rebuildGridAndBed();
    }

    function setMaxBed(maxBed: [number, number, number] | null) {
      currentMaxBed = maxBed;
      rebuildGridAndBed();
    }

    function loadRawGroup(url: string): Promise<import("three").Group> {
      const is3mf = /\.3mf(?:$|\?)/i.test(url);
      if (is3mf) {
        return new Promise((resolve, reject) => {
          mf3Loader.load(url, (group) => resolve(group), undefined, reject);
        });
      }
      return new Promise((resolve, reject) => {
        stlLoader.load(
          url,
          (geometry) => {
            const g = new THREE.Group();
            g.add(new THREE.Mesh(geometry));
            resolve(g);
          },
          undefined,
          reject,
        );
      });
    }

    async function loadModel({ url, maxBed, assembly }: ModelInfo, seq: number): Promise<void> {
      const group = await loadRawGroup(url);
      if (seq !== loadSeq || disposed) {
        disposeObject(group);
        return;
      }
      disposeCurrentModel();

      const meshes: import("three").Mesh[] = [];
      group.traverse((child) => {
        if (child instanceof THREE.Mesh) meshes.push(child);
      });
      if (!meshes.length) {
        disposeObject(group);
        throw new Error("Loaded model contains no meshes");
      }

      meshes.forEach((mesh, idx) => {
        const creased = toCreasedNormals(mesh.geometry, Math.PI / 6);
        if (creased !== mesh.geometry) {
          mesh.geometry.dispose();
          mesh.geometry = creased;
        }
        // The 3MF loader makes one mesh per colour; it sets opacity, but not `transparent`.
        const fileMats = [mesh.material].flat() as import("three").MeshPhongMaterial[];
        const { color: fileColor, opacity: fileOpacity } = fileMats[0]!;
        fileMats.forEach((m) => m.dispose());

        // The shader writes these straight to the screen, hence sRGB values.
        const cutColor = new THREE.Color(...CUT_COLOR);
        const hatchColor = cutColor.clone();
        if (assembly) {
          cutColor.copy(fileColor).convertLinearToSRGB().multiplyScalar(0.8);
          const isDark = cutColor.r * 0.3 + cutColor.g * 0.59 + cutColor.b * 0.11 < 0.32;
          hatchColor.copy(cutColor).lerp(new THREE.Color(isDark ? 0xffffff : 0x000000), 0.45);
        }
        const makeMaterial = (extra: import("three").MeshStandardMaterialParameters) => {
          const material = new THREE.MeshStandardMaterial({
            color: assembly ? fileColor : BODY_PALETTE[idx % BODY_PALETTE.length]!,
            metalness: 0.05,
            roughness: 0.55,
            clippingPlanes: [clipPlane],
            ...extra,
          });
          // Uniforms, not constants: three shares one program between materials with the same onBeforeCompile.
          material.onBeforeCompile = (shader) => {
            shader.uniforms.cutColor = { value: cutColor };
            shader.uniforms.hatchColor = { value: hatchColor };
            shader.fragmentShader =
              "uniform vec3 cutColor;\nuniform vec3 hatchColor;\n" +
              shader.fragmentShader.replace(
                "#include <dithering_fragment>",
                `#include <dithering_fragment>\n${FLAT_BACK_FACES}`,
              );
          };
          return material;
        };

        if (!assembly || fileOpacity === 1) {
          mesh.material = makeMaterial({ side: THREE.DoubleSide });
          return;
        }
        // Only the outside: the far wall would show through it.
        const outside = makeMaterial({ transparent: true, opacity: fileOpacity, depthWrite: false });
        mesh.material = outside;
        // three sorts translucent meshes by origin, so move it to the part's middle.
        mesh.geometry.computeBoundingBox();
        const mid = mesh.geometry.boundingBox!.getCenter(new THREE.Vector3());
        mesh.geometry.translate(-mid.x, -mid.y, -mid.z);
        mesh.position.copy(mid);
        // `transparent` and renderOrder put the cut face after every outside.
        const cutFace = new THREE.Mesh(mesh.geometry, makeMaterial({ side: THREE.BackSide, transparent: true }));
        cutFace.renderOrder = 1;
        mesh.add(cutFace);
        translucent.push({ outside, cutFace });
      });

      group.updateMatrixWorld(true);
      const bb = new THREE.Box3().setFromObject(group);
      const center = bb.getCenter(new THREE.Vector3());
      const size = bb.getSize(new THREE.Vector3());
      const diag = Math.max(size.length(), 1);

      // Center in X/Y, rest the part on the bed grid (z = 0).
      group.position.set(-center.x, -center.y, -bb.min.z);
      scene.add(group);
      currentGroup = group;
      currentSize = { x: size.x, y: size.y, z: size.z };
      currentMaxBed = maxBed;
      currentIsAssembly = assembly;
      setClipping(false);
      clipPlane.constant = Number.POSITIVE_INFINITY;

      rebuildGridAndBed();

      fittedTarget = new THREE.Vector3(0, 0, size.z / 2);
      fittedCam = assembly
        ? new THREE.Vector3(...ISO_DIR).multiplyScalar(diag * 1.3).add(fittedTarget)
        : new THREE.Vector3(diag * 0.9, -diag * 0.9, diag * 0.7);
      camera.near = Math.max(diag / 100, 0.05);
      camera.far = Math.max(diag * 25, 2000);
      camera.updateProjectionMatrix();
      void controls.setLookAt(
        fittedCam.x,
        fittedCam.y,
        fittedCam.z,
        fittedTarget.x,
        fittedTarget.y,
        fittedTarget.z,
        false,
      );
      controls.getTarget(gizmo.target);
      gizmo.update();
      requestRender();
    }

    function resize() {
      if (disposed) return;
      const w = container.clientWidth;
      const h = container.clientHeight;
      if (w === 0 || h === 0) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      gizmo.update();
      requestRender();
    }
    const ro = new ResizeObserver(resize);
    ro.observe(container);
    resize();

    function dispose() {
      disposed = true;
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      ro.disconnect();
      disposeCurrentModel();
      if (currentGrid) {
        scene.remove(currentGrid);
        currentGrid.geometry.dispose();
        const mat = currentGrid.material;
        if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
        else mat.dispose();
        currentGrid = null;
      }
      if (currentBedOutline) {
        scene.remove(currentBedOutline);
        currentBedOutline.geometry.dispose();
        (currentBedOutline.material as import("three").Material).dispose();
        currentBedOutline = null;
      }
      scene.environment = null;
      envRT.dispose();
      gizmo.dispose();
      controls.dispose();
      renderer.dispose();
    }

    return {
      loadModel,
      resetView,
      resize,
      setClipAxis,
      setClipValue,
      setShowBed,
      setMaxBed,
      getBounds: () => currentSize,
      dispose,
    };
  }

  function show3D(model: ModelInfo) {
    if (!viewerEl || !model.url) return;
    mode3d = true;
    activeLabel = model.label || defaultLabel;
    activeMaxBed = model.maxBed;
    resetClipControls();
    engine?.setClipAxis("off");
    syncChrome();

    const seq = ++loadSeq;
    clearStatus();
    if (!engine) viewerEl.textContent = "Loading the 3D model";
    loadThree()
      .then((deps) => {
        if (seq !== loadSeq || !mode3d) return;
        if (!engine) engine = createEngine(viewerEl, deps);
        else engine.resize();
        engine.setShowBed(showBed);
        return engine.loadModel(model, seq);
      })
      .then(() => {
        if (seq !== loadSeq) return;
        clearStatus();
        // A section chosen while the model was loading
        syncClipUI(engine?.setClipAxis(activeClipAxis) ?? null);
      })
      .catch(() => {
        if (seq === loadSeq) setError("The 3D model did not load. Its files still download.");
      });
  }

  function exit3D() {
    if (!mode3d) return;
    mode3d = false;
    loadSeq += 1;
    syncChrome();
  }

  /** The model behind a tab, or null when it only has pictures. */
  function stageModel(sr: HTMLInputElement | null): ModelInfo | null {
    const url = sr?.dataset.model || sr?.dataset.stl;
    if (!sr || !url) return null;
    return {
      url,
      label: sr.dataset.label ?? defaultLabel,
      maxBed: parseMaxBed(sr.dataset.maxBed),
      assembly: sr.dataset.kind === "assembly",
    };
  }

  toggleBtn?.addEventListener("click", () => {
    if (mode3d) {
      exit3D();
      return;
    }
    let sr = activeStageRadio();
    if (sr && !stageModel(sr)) {
      // An assembled view without a model: move to the printable one, so tab and caption match it.
      sr = stageRadios.find((r) => r.value === "plate") ?? sr;
      sr.checked = true;
    }
    show3D(stageModel(sr) ?? { url: defaultModel, label: defaultLabel, maxBed: defaultMaxBed, assembly: false });
  });

  expandBtn?.addEventListener("click", () => {
    const info = currentViewInfo();
    if (info) lightbox.open(info);
  });

  resetBtn?.addEventListener("click", () => engine?.resetView());

  bedBtn?.addEventListener("click", () => {
    if (!activeMaxBed) return;
    showBed = !showBed;
    syncBedButton();
    engine?.setShowBed(showBed);
  });

  for (const r of clipRadios) {
    r.addEventListener("change", () => {
      if (!r.checked) return;
      activeClipAxis = (r.value as ClipAxis) || "off";
      const info = engine?.setClipAxis(activeClipAxis) ?? null;
      syncClipUI(info);
    });
  }

  clipRange?.addEventListener("input", () => {
    const val = Number(clipRange.value);
    if (!Number.isFinite(val)) return;
    engine?.setClipValue(val);
    if (activeClipAxis !== "off") sayClip(val);
  });

  for (const sr of stageRadios) {
    sr.addEventListener("change", () => {
      if (!sr.checked) return;
      if (mode3d) {
        const model = stageModel(sr);
        if (model) show3D(model);
        else exit3D();
      } else {
        syncChrome();
      }
    });
  }

  stage.querySelectorAll<HTMLInputElement>('.stage-thumbs input[type="radio"]').forEach((vr) => {
    vr.addEventListener("change", () => {
      if (!vr.checked) return;
      if (mode3d) exit3D();
      else syncChrome();
    });
  });

  document.querySelectorAll<HTMLButtonElement>("[data-view-3d]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sr = stageRadios.find((r) => r.value === btn.getAttribute("data-view-3d"));
      if (sr) sr.checked = true;
      stage.scrollIntoView({ behavior: "smooth", block: "start" });
      show3D({
        url: btn.dataset.model || btn.dataset.stl || defaultModel,
        label: btn.dataset.label ?? defaultLabel,
        maxBed: parseMaxBed(btn.dataset.maxBed) ?? defaultMaxBed,
        assembly: false,
      });
    });
  });

  document.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey || lightbox.isOpen() || isEditableTarget(e.target)) return;
    if (e.key === "3" && toggleBtn) {
      e.preventDefault();
      toggleBtn.click();
    } else if ((e.key === "r" || e.key === "R") && mode3d && engine) {
      e.preventDefault();
      engine.resetView();
    } else if (!mode3d && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
      if (e.target instanceof HTMLInputElement && e.target.type === "radio") return;
      e.preventDefault();
      stepStaticView(e.key === "ArrowRight" ? 1 : -1);
    }
  });

  window.addEventListener("pagehide", (e) => {
    if (e.persisted) return; // kept for the Back button, which restores the page with its viewer
    engine?.dispose();
    engine = null;
  });

  syncChrome();
  return stepStaticView;
}

function initLightbox(getStepView: () => (delta: -1 | 1) => StaticViewInfo | null): LightboxApi {
  const overlay = document.createElement("div");
  overlay.className = "lightbox";
  overlay.hidden = true;
  overlay.setAttribute("role", "dialog");
  overlay.setAttribute("aria-modal", "true");
  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "fp-button lightbox-close";
  closeBtn.dataset.variant = "icon";
  closeBtn.title = "Close";
  closeBtn.innerHTML = '<span class="fp-icon" data-icon="close"></span><span class="fp-visually-hidden">Close</span>';
  const img = document.createElement("img");
  const caption = document.createElement("p");
  caption.className = "lightbox-caption";
  overlay.append(closeBtn, img, caption);
  document.body.appendChild(overlay);

  let lastFocus: HTMLElement | null = null;

  function apply(info: StaticViewInfo) {
    img.src = info.src;
    img.alt = info.alt;
    img.classList.remove("zoomed");
    const suffix = info.total > 1 ? ` (${info.index + 1}/${info.total})` : "";
    caption.textContent = `${info.caption}${suffix}`;
    caption.hidden = !info.caption;
  }

  function open(info: StaticViewInfo) {
    apply(info);
    lastFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    overlay.hidden = false;
    document.body.style.overflow = "hidden";
    closeBtn.focus();
    document.addEventListener("keydown", onKey);
  }

  function close() {
    overlay.hidden = true;
    img.src = "";
    document.body.style.overflow = "";
    document.removeEventListener("keydown", onKey);
    lastFocus?.focus();
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === "Escape") {
      close();
    } else if (e.key === "Tab") {
      e.preventDefault();
      closeBtn.focus();
    } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      const next = getStepView()(e.key === "ArrowRight" ? 1 : -1);
      if (next) {
        e.preventDefault();
        apply(next);
      }
    }
  }

  closeBtn.addEventListener("click", close);
  overlay.addEventListener("click", (e) => {
    if (e.target === overlay) close();
  });
  img.addEventListener("click", (e) => {
    e.stopPropagation();
    img.classList.toggle("zoomed");
  });

  document.addEventListener("click", (e) => {
    const target = e.target instanceof Element ? e.target : null;
    const a = target?.closest<HTMLAnchorElement>("a.stage-img");
    if (!a) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    const thumb = a.querySelector("img");
    const group = a.closest(".stage-group");
    const links = Array.from(group?.querySelectorAll<HTMLAnchorElement>("a.stage-img") ?? []);
    const idx = Math.max(0, links.indexOf(a));
    open({
      src: a.getAttribute("href") ?? "",
      alt: thumb?.alt ?? "",
      caption: a.dataset.caption ?? "",
      index: idx,
      total: Math.max(1, links.length),
    });
  });

  return { open, isOpen: () => !overlay.hidden, update: apply };
}

let stepViewFn: (delta: -1 | 1) => StaticViewInfo | null = () => null;
const lightbox = initLightbox(() => stepViewFn);
stepViewFn = initStage(lightbox);
