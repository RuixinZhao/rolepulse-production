<script setup lang="ts">
import * as THREE from 'three'
import { computed, nextTick, onActivated, onDeactivated, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type {
  UnifiedKnowledgeGraph,
  UnifiedKnowledgeGraphEdge,
  UnifiedKnowledgeGraphNode,
} from '@/views/graph/unifiedKnowledgeGraph'
import {
  createNebulaLayout,
  nebulaColor,
  type NebulaLayoutPositions,
  type NebulaTheme,
} from './nebulaLayout'

const props = withDefaults(defineProps<{
  graphData: UnifiedKnowledgeGraph
  selectedNodeId?: string
  showAllLabels?: boolean
  height?: number
  theme?: NebulaTheme
}>(), {
  selectedNodeId: '',
  showAllLabels: false,
  height: 760,
  theme: 'dark',
})

const emit = defineEmits<{
  nodeSelect: [node: UnifiedKnowledgeGraphNode | null]
}>()

interface PointCloudRecord {
  points: THREE.Points<THREE.BufferGeometry, THREE.PointsMaterial>
  nodes: UnifiedKnowledgeGraphNode[]
  baseColors: THREE.Color[]
}

interface HoverState {
  node: UnifiedKnowledgeGraphNode
  degree: number
  x: number
  y: number
}

interface LabelEntry {
  nodeId: string
  element: HTMLSpanElement
  position: THREE.Vector3
  offsetX: number
  offsetY: number
}

const host = ref<HTMLDivElement | null>(null)
const labelsHost = ref<HTMLDivElement | null>(null)
const rendering = ref(true)
const renderError = ref('')
const hovered = ref<HoverState | null>(null)
const rotating = ref(true)

let renderer: THREE.WebGLRenderer | null = null
let scene: THREE.Scene | null = null
let camera: THREE.PerspectiveCamera | null = null
let graphGroup: THREE.Group | null = null
let centralCore: THREE.Group | null = null
let pointClouds: PointCloudRecord[] = []
let edgeLines: THREE.LineSegments<THREE.BufferGeometry, THREE.LineBasicMaterial> | null = null
let labelEntries: LabelEntry[] = []
let selectionHalo: THREE.Sprite | null = null
let haloTexture: THREE.CanvasTexture | null = null
let nodeTexture: THREE.CanvasTexture | null = null
let coreTexture: THREE.CanvasTexture | null = null
let coreTextTexture: THREE.CanvasTexture | null = null
let layoutPositions: NebulaLayoutPositions = {}
let resizeObserver: ResizeObserver | null = null
let animationFrame = 0
let reducedMotion = false
let dragging = false
let pointerMoved = false
let lastPointerX = 0
let lastPointerY = 0
let rotationVelocityX = 0
let rotationVelocityY = 0
let lastHoverPickAt = 0

interface NebulaHighlightScope {
  target: UnifiedKnowledgeGraphNode
  nodeIds: Set<string>
  edgeIds: Set<string>
}

function getNebulaHighlightScope(nodeId: string): NebulaHighlightScope | null {
  const target = props.graphData.nodes.find((node) => node.id === nodeId)
  if (!target) return null
  const nodeIds = new Set<string>([target.id])
  const edgeIds = new Set<string>()
  let frontier = new Set<string>([target.id])

  for (let depth = 0; depth < 2; depth += 1) {
    const next = new Set<string>()
    props.graphData.edges.forEach((edge) => {
      if (frontier.has(edge.source)) {
        next.add(edge.target)
        edgeIds.add(edge.id)
      }
      if (frontier.has(edge.target)) {
        next.add(edge.source)
        edgeIds.add(edge.id)
      }
    })
    next.forEach((id) => nodeIds.add(id))
    frontier = next
  }
  return { target, nodeIds, edgeIds }
}

const degreeByNodeId = computed(() => {
  const degrees = Object.fromEntries(props.graphData.nodes.map((node) => [node.id, 0]))
  props.graphData.edges.forEach((edge) => {
    degrees[edge.source] = (degrees[edge.source] ?? 0) + 1
    degrees[edge.target] = (degrees[edge.target] ?? 0) + 1
  })
  return degrees
})

const roleCount = computed(() => props.graphData.nodes.filter((node) => node.kind === 'role').length)
const skillCount = computed(() => props.graphData.nodes.filter((node) => node.kind === 'skill').length)
const selectedNode = computed(() => props.graphData.nodes.find(
  (node) => node.id === props.selectedNodeId,
) ?? null)
const selectedScope = computed(() => getNebulaHighlightScope(props.selectedNodeId))
const isLightTheme = computed(() => props.theme === 'light')

function edgeColor(kind: string) {
  if (kind === 'requirement') return new THREE.Color(isLightTheme.value ? '#008e92' : '#00f0d4')
  if (kind === 'prerequisite') return new THREE.Color(isLightTheme.value ? '#cc6800' : '#ffab38')
  if (kind === 'related_role') return new THREE.Color(isLightTheme.value ? '#bd168d' : '#ff35d3')
  return new THREE.Color(isLightTheme.value ? '#416f9f' : '#2d8dab')
}

function disposeObject(object: THREE.Object3D) {
  object.traverse((child) => {
    const disposable = child as THREE.Object3D & {
      geometry?: THREE.BufferGeometry
      material?: THREE.Material | THREE.Material[]
    }
    disposable.geometry?.dispose()
    if (Array.isArray(disposable.material)) {
      disposable.material.forEach((material) => material.dispose())
    } else {
      disposable.material?.dispose()
    }
  })
}

function createHaloTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 256
  const context = canvas.getContext('2d')
  if (context) {
    context.clearRect(0, 0, canvas.width, canvas.height)
    context.save()
    context.translate(128, 128)
    context.lineCap = 'round'

    const colors = isLightTheme.value
      ? ['rgba(0,92,255,.92)', 'rgba(185,0,232,.88)', 'rgba(0,163,184,.6)']
      : ['rgba(0,246,255,.98)', 'rgba(255,43,214,.96)', 'rgba(126,77,255,.78)']
    ;[88, 102, 116].forEach((radius, index) => {
      context.beginPath()
      context.setLineDash(index === 1 ? [18, 10] : index === 2 ? [5, 13] : [])
      context.lineDashOffset = index * 9
      context.arc(0, 0, radius, 0, Math.PI * 2)
      context.strokeStyle = colors[index]
      context.lineWidth = index === 0 ? 4 : 2
      context.stroke()
    })
    context.restore()
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.generateMipmaps = false
  texture.minFilter = THREE.LinearFilter
  texture.magFilter = THREE.LinearFilter
  return texture
}

function createNodeTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 256
  const context = canvas.getContext('2d')
  if (context) {
    context.clearRect(0, 0, canvas.width, canvas.height)
    const solidNode = context.createRadialGradient(128, 128, 0, 128, 128, 116)
    solidNode.addColorStop(0, 'rgba(255,255,255,1)')
    solidNode.addColorStop(0.72, 'rgba(248,252,255,.96)')
    solidNode.addColorStop(0.84, 'rgba(255,255,255,1)')
    solidNode.addColorStop(0.865, 'rgba(255,255,255,.18)')
    solidNode.addColorStop(0.9, 'rgba(255,255,255,0)')
    solidNode.addColorStop(1, 'rgba(255,255,255,0)')
    context.fillStyle = solidNode
    context.fillRect(0, 0, canvas.width, canvas.height)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.generateMipmaps = false
  texture.minFilter = THREE.LinearFilter
  texture.magFilter = THREE.LinearFilter
  return texture
}

function createCoreTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 256
  const context = canvas.getContext('2d')
  if (context) {
    const gradient = context.createRadialGradient(128, 128, 12, 128, 128, 124)
    gradient.addColorStop(0, isLightTheme.value ? 'rgba(255,255,255,.82)' : 'rgba(180,250,255,.92)')
    gradient.addColorStop(0.2, isLightTheme.value ? 'rgba(45,198,255,.34)' : 'rgba(35,220,255,.56)')
    gradient.addColorStop(0.52, isLightTheme.value ? 'rgba(82,90,255,.13)' : 'rgba(28,121,255,.2)')
    gradient.addColorStop(1, isLightTheme.value ? 'rgba(42,105,255,0)' : 'rgba(21,91,255,0)')
    context.fillStyle = gradient
    context.fillRect(0, 0, 256, 256)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

function createCoreTextTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 128
  const context = canvas.getContext('2d')
  if (context) {
    context.clearRect(0, 0, canvas.width, canvas.height)
    context.font = '700 52px "Microsoft YaHei", "PingFang SC", sans-serif'
    context.textAlign = 'center'
    context.textBaseline = 'middle'
    context.shadowColor = isLightTheme.value
      ? 'rgba(0, 129, 210, .38)'
      : 'rgba(47, 222, 255, .95)'
    context.shadowBlur = isLightTheme.value ? 9 : 14
    context.fillStyle = isLightTheme.value ? '#123e78' : '#f3feff'
    context.fillText('岗位能力图谱', canvas.width / 2, canvas.height / 2)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.minFilter = THREE.LinearFilter
  texture.magFilter = THREE.LinearFilter
  texture.generateMipmaps = false
  return texture
}

function buildCentralCore() {
  if (!graphGroup) return
  centralCore = new THREE.Group()
  centralCore.name = 'visual-core-not-business-node'

  const glowMaterial = new THREE.SpriteMaterial({
    map: coreTexture ??= createCoreTexture(),
    transparent: true,
    opacity: isLightTheme.value ? 0.13 : 0.1025,
    depthWrite: false,
    blending: isLightTheme.value ? THREE.NormalBlending : THREE.AdditiveBlending,
  })
  const glow = new THREE.Sprite(glowMaterial)
  glow.scale.set(288, 288, 1)
  centralCore.add(glow)

  const shell = new THREE.Mesh(
    new THREE.SphereGeometry(90, 36, 24),
    new THREE.MeshBasicMaterial({
      color: isLightTheme.value ? '#4075e8' : '#37d7ff',
      wireframe: true,
      transparent: true,
      opacity: 0.045,
      depthWrite: false,
      blending: isLightTheme.value ? THREE.NormalBlending : THREE.AdditiveBlending,
    }),
  )
  centralCore.add(shell)

  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(76, 48, 32),
    new THREE.ShaderMaterial({
      uniforms: {
        backColor: {
          value: new THREE.Color(isLightTheme.value ? '#b7d7ff' : '#032e4f'),
        },
        frontColor: {
          value: new THREE.Color(isLightTheme.value ? '#56c9e8' : '#0d94c2'),
        },
        surfaceAlpha: { value: isLightTheme.value ? 0.18 : 0.235 },
      },
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: `
        varying vec3 vNormal;
        varying vec3 vViewDirection;
        void main() {
          vec4 viewPosition = modelViewMatrix * vec4(position, 1.0);
          vNormal = normalize(normalMatrix * normal);
          vViewDirection = normalize(-viewPosition.xyz);
          gl_Position = projectionMatrix * viewPosition;
        }
      `,
      fragmentShader: `
        varying vec3 vNormal;
        varying vec3 vViewDirection;
        uniform vec3 backColor;
        uniform vec3 frontColor;
        uniform float surfaceAlpha;
        void main() {
          float facing = clamp(dot(normalize(vNormal), normalize(vViewDirection)), 0.0, 1.0);
          float edgeFade = smoothstep(0.0, 0.62, facing);
          vec3 coreColor = mix(backColor, frontColor, facing);
          gl_FragColor = vec4(coreColor, surfaceAlpha * pow(edgeFade, 0.7));
        }
      `,
    }),
  )
  centralCore.add(sphere)

  const nucleus = new THREE.Mesh(
    new THREE.SphereGeometry(31, 32, 20),
    new THREE.MeshBasicMaterial({
      color: isLightTheme.value ? '#b8edff' : '#a8fbff',
      transparent: true,
      opacity: 0.205,
      depthWrite: false,
      blending: isLightTheme.value ? THREE.NormalBlending : THREE.AdditiveBlending,
    }),
  )
  centralCore.add(nucleus)

  const textMaterial = new THREE.SpriteMaterial({
    map: coreTextTexture ??= createCoreTextTexture(),
    transparent: true,
    opacity: 0.8,
    alphaTest: 0.04,
    depthTest: true,
    depthWrite: false,
    fog: false,
    blending: isLightTheme.value ? THREE.NormalBlending : THREE.AdditiveBlending,
  })
  const coreText = new THREE.Sprite(textMaterial)
  coreText.name = 'core-title'
  coreText.scale.set(216, 53, 1)
  coreText.renderOrder = 4
  centralCore.add(coreText)
  graphGroup.add(centralCore)
}

function buildPointCloud(
  nodes: UnifiedKnowledgeGraphNode[],
  positions: NebulaLayoutPositions,
  size: number,
) {
  const geometry = new THREE.BufferGeometry()
  const coordinates = new Float32Array(nodes.length * 3)
  const colors = new Float32Array(nodes.length * 3)
  const baseColors = nodes.map((node) => (
    new THREE.Color(nebulaColor(node, props.theme)).multiplyScalar(
      isLightTheme.value ? 1 : 1.1,
    )
  ))
  nodes.forEach((node, index) => {
    const position = positions[node.id] ?? { x: 0, y: 0, z: 0 }
    coordinates[index * 3] = position.x
    coordinates[index * 3 + 1] = position.y
    coordinates[index * 3 + 2] = position.z
    colors[index * 3] = baseColors[index].r
    colors[index * 3 + 1] = baseColors[index].g
    colors[index * 3 + 2] = baseColors[index].b
  })
  geometry.setAttribute('position', new THREE.BufferAttribute(coordinates, 3))
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3))
  geometry.computeBoundingSphere()
  const material = new THREE.PointsMaterial({
    map: nodeTexture ??= createNodeTexture(),
    size,
    sizeAttenuation: true,
    vertexColors: true,
    transparent: true,
    opacity: 1,
    alphaTest: 0.12,
    depthWrite: true,
    blending: THREE.NormalBlending,
    toneMapped: false,
  })
  const points = new THREE.Points(geometry, material)
  points.userData.nodes = nodes
  points.renderOrder = 2
  graphGroup?.add(points)
  pointClouds.push({ points, nodes, baseColors })
}

function buildEdges(
  edges: UnifiedKnowledgeGraphEdge[],
  positions: NebulaLayoutPositions,
) {
  const validEdges = edges.filter((edge) => positions[edge.source] && positions[edge.target])
  const coordinates = new Float32Array(validEdges.length * 6)
  const colors = new Float32Array(validEdges.length * 6)
  validEdges.forEach((edge, index) => {
    const source = positions[edge.source]
    const target = positions[edge.target]
    const color = edgeColor(edge.kind)
    coordinates.set(
      [source.x, source.y, source.z, target.x, target.y, target.z],
      index * 6,
    )
    colors.set([color.r, color.g, color.b, color.r, color.g, color.b], index * 6)
  })
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(coordinates, 3))
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3))
  const material = new THREE.LineBasicMaterial({
    vertexColors: true,
    transparent: true,
    opacity: isLightTheme.value ? 0.72 : 0.88,
    depthWrite: false,
    blending: isLightTheme.value ? THREE.NormalBlending : THREE.AdditiveBlending,
  })
  edgeLines = new THREE.LineSegments(geometry, material)
  graphGroup?.add(edgeLines)
}

function renderSelectionEdges(scope: NebulaHighlightScope | null) {
  if (edgeLines) {
    graphGroup?.remove(edgeLines)
    edgeLines.geometry.dispose()
    edgeLines.material.dispose()
    edgeLines = null
  }
  if (!scope) return
  buildEdges(
    props.graphData.edges.filter((edge) => scope.edgeIds.has(edge.id)),
    layoutPositions,
  )
}

function buildAmbientStars() {
  if (!scene) return
  const count = 360
  const positions = new Float32Array(count * 3)
  for (let index = 0; index < count; index += 1) {
    const radius = 900 + (index % 17) * 58
    const direction = new THREE.Vector3(
      Math.sin(index * 12.9898),
      Math.cos(index * 78.233),
      Math.sin(index * 37.719),
    ).normalize()
    positions[index * 3] = direction.x * radius
    positions[index * 3 + 1] = direction.y * radius
    positions[index * 3 + 2] = direction.z * radius
  }
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  const material = new THREE.PointsMaterial({
    color: isLightTheme.value ? '#667fc4' : '#2f9abb',
    size: isLightTheme.value ? 1.8 : 1.5,
    transparent: true,
    opacity: isLightTheme.value ? 0.2 : 0.18,
    depthWrite: false,
  })
  const stars = new THREE.Points(geometry, material)
  stars.name = 'ambient-stars'
  scene.add(stars)
}

function buildSelectionLabels(scope: NebulaHighlightScope | null) {
  if (!labelsHost.value) return
  labelsHost.value.replaceChildren()
  labelEntries = []
  if (!scope) return

  const limit = props.showAllLabels ? 120 : 48
  const nodes = props.graphData.nodes
    .filter((node) => scope.nodeIds.has(node.id))
    .sort((left, right) => (
      Number(right.id === scope.target.id) - Number(left.id === scope.target.id)
      || (degreeByNodeId.value[right.id] ?? 0) - (degreeByNodeId.value[left.id] ?? 0)
      || left.label.localeCompare(right.label, 'zh-CN')
    ))
    .slice(0, limit)
  labelEntries = nodes.flatMap((node, index) => {
    const position = layoutPositions[node.id]
    if (!position) return []
    const element = document.createElement('span')
    element.className = node.id === scope.target.id
      ? 'three-node-label is-selected'
      : 'three-node-label'
    element.textContent = node.label.length > 12 ? `${node.label.slice(0, 12)}…` : node.label
    labelsHost.value?.appendChild(element)
    const angle = index * Math.PI * (3 - Math.sqrt(5))
    const offsetRadius = index === 0 ? 10 : 14 + (index % 5) * 4
    return [{
      nodeId: node.id,
      element,
      position: new THREE.Vector3(position.x, position.y, position.z),
      offsetX: Math.cos(angle) * offsetRadius,
      offsetY: Math.sin(angle) * offsetRadius,
    }]
  })
}

function updateLabels() {
  if (!camera || !graphGroup || !host.value) return
  graphGroup.updateMatrixWorld()
  const width = host.value.clientWidth
  const height = host.value.clientHeight
  labelEntries.forEach((entry) => {
    const projected = entry.position.clone()
      .applyMatrix4(graphGroup?.matrixWorld ?? new THREE.Matrix4())
      .project(camera as THREE.PerspectiveCamera)
    const visible = projected.z > -1 && projected.z < 1
    entry.element.style.display = visible ? '' : 'none'
    entry.element.style.transform = `translate3d(${(projected.x * 0.5 + 0.5) * width + entry.offsetX}px, ${(-projected.y * 0.5 + 0.5) * height + entry.offsetY}px, 0)`
    entry.element.style.opacity = entry.nodeId === props.selectedNodeId ? '1' : '0.82'
  })
}

function updateSelectionHalo(positions: NebulaLayoutPositions) {
  if (!graphGroup) return
  if (selectionHalo) {
    graphGroup.remove(selectionHalo)
    selectionHalo.material.dispose()
    selectionHalo = null
  }
  const node = selectedNode.value
  const position = node ? positions[node.id] : null
  if (!node || !position) return
  haloTexture ??= createHaloTexture()
  const material = new THREE.SpriteMaterial({
    map: haloTexture,
    transparent: true,
    opacity: isLightTheme.value ? 0.78 : 0.9,
    depthWrite: false,
    blending: isLightTheme.value ? THREE.NormalBlending : THREE.AdditiveBlending,
  })
  selectionHalo = new THREE.Sprite(material)
  selectionHalo.position.set(position.x, position.y, position.z)
  const size = node.kind === 'role' ? 46 : 33
  selectionHalo.scale.set(size, size, 1)
  graphGroup.add(selectionHalo)
}

function applySelectionHighlight(nodeId = props.selectedNodeId) {
  const scope = getNebulaHighlightScope(nodeId)
  pointClouds.forEach((cloud) => {
    const attribute = cloud.points.geometry.getAttribute('color') as THREE.BufferAttribute
    cloud.nodes.forEach((node, index) => {
      const base = cloud.baseColors[index]
      const color = !scope
        ? base
        : node.id === scope.target.id
          ? new THREE.Color(isLightTheme.value ? '#102a66' : '#ffffff')
          : scope.nodeIds.has(node.id)
            ? base.clone().multiplyScalar(isLightTheme.value ? 1.16 : 1.35)
            : isLightTheme.value
              ? base.clone().multiplyScalar(0.62).lerp(new THREE.Color('#aebed5'), 0.26)
              : base.clone().multiplyScalar(0.48).lerp(new THREE.Color('#10263a'), 0.18)
      attribute.setXYZ(index, color.r, color.g, color.b)
    })
    attribute.needsUpdate = true
  })

  renderSelectionEdges(scope)
  buildSelectionLabels(scope)
  updateSelectionHalo(layoutPositions)
}

function pointerCoordinates(event: PointerEvent) {
  const element = renderer?.domElement
  if (!element) return new THREE.Vector2()
  const rect = element.getBoundingClientRect()
  return new THREE.Vector2(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1,
  )
}

function pickNode(event: PointerEvent) {
  if (!camera) return null
  const raycaster = new THREE.Raycaster()
  raycaster.params.Points = { threshold: 12 }
  raycaster.setFromCamera(pointerCoordinates(event), camera)
  const intersections = raycaster.intersectObjects(
    pointClouds.map((cloud) => cloud.points),
    false,
  )
  for (const intersection of intersections) {
    const index = intersection.index
    const nodes = intersection.object.userData.nodes as UnifiedKnowledgeGraphNode[] | undefined
    if (index !== undefined && nodes?.[index]) return nodes[index]
  }
  return null
}

function onPointerDown(event: PointerEvent) {
  dragging = true
  pointerMoved = false
  lastPointerX = event.clientX
  lastPointerY = event.clientY
  rotationVelocityX = 0
  rotationVelocityY = 0
  renderer?.domElement.setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent) {
  if (dragging && graphGroup) {
    const deltaX = event.clientX - lastPointerX
    const deltaY = event.clientY - lastPointerY
    if (Math.abs(deltaX) + Math.abs(deltaY) > 2) pointerMoved = true
    rotationVelocityY = deltaX * 0.0045
    rotationVelocityX = deltaY * 0.0035
    graphGroup.rotation.y += rotationVelocityY
    graphGroup.rotation.x = THREE.MathUtils.clamp(
      graphGroup.rotation.x + rotationVelocityX,
      -Math.PI * 0.48,
      Math.PI * 0.48,
    )
    lastPointerX = event.clientX
    lastPointerY = event.clientY
    hovered.value = null
    return
  }
  if (event.timeStamp - lastHoverPickAt < 40) return
  lastHoverPickAt = event.timeStamp
  const node = pickNode(event)
  const current = hovered.value
  const nextX = event.offsetX + 16
  const nextY = event.offsetY + 16
  if (
    node?.id !== current?.node.id
    || Math.abs(nextX - (current?.x ?? 0)) > 12
    || Math.abs(nextY - (current?.y ?? 0)) > 12
  ) {
    hovered.value = node ? {
      node,
      degree: degreeByNodeId.value[node.id] ?? 0,
      x: nextX,
      y: nextY,
    } : null
  }
  if (renderer) renderer.domElement.style.cursor = node ? 'pointer' : 'grab'
}

function onPointerUp(event: PointerEvent) {
  const wasMoved = pointerMoved
  dragging = false
  if (renderer?.domElement.hasPointerCapture(event.pointerId)) {
    renderer.domElement.releasePointerCapture(event.pointerId)
  }
  if (wasMoved) return
  const node = pickNode(event)
  emit('nodeSelect', node)
}

function onPointerLeave() {
  dragging = false
  hovered.value = null
}

function onWheel(event: WheelEvent) {
  if (!camera) return
  event.preventDefault()
  camera.position.z = THREE.MathUtils.clamp(
    camera.position.z + event.deltaY * 0.55,
    760,
    2200,
  )
}

function bindInteractions() {
  const element = renderer?.domElement
  if (!element) return
  element.addEventListener('pointerdown', onPointerDown)
  element.addEventListener('pointermove', onPointerMove)
  element.addEventListener('pointerup', onPointerUp)
  element.addEventListener('pointerleave', onPointerLeave)
  element.addEventListener('wheel', onWheel, { passive: false })
}

function unbindInteractions() {
  const element = renderer?.domElement
  if (!element) return
  element.removeEventListener('pointerdown', onPointerDown)
  element.removeEventListener('pointermove', onPointerMove)
  element.removeEventListener('pointerup', onPointerUp)
  element.removeEventListener('pointerleave', onPointerLeave)
  element.removeEventListener('wheel', onWheel)
}

let paused = false
function animate() {
  if (paused) return
  animationFrame = window.requestAnimationFrame(animate)
  if (!renderer || !scene || !camera || !graphGroup) return
  if (centralCore) {
    centralCore.rotation.y += 0.0018
    centralCore.rotation.x += 0.00035
    const pulse = 1 + Math.sin(performance.now() * 0.0016) * 0.025
    centralCore.scale.setScalar(pulse)
  }
  if (!dragging) {
    graphGroup.rotation.y += rotationVelocityY
    graphGroup.rotation.x = THREE.MathUtils.clamp(
      graphGroup.rotation.x + rotationVelocityX,
      -Math.PI * 0.48,
      Math.PI * 0.48,
    )
    rotationVelocityX *= 0.94
    rotationVelocityY *= 0.94
    if (rotating.value && !reducedMotion) graphGroup.rotation.y += 0.00075
  }
  updateLabels()
  renderer.render(scene, camera)
  rendering.value = false
}

function resize() {
  if (!renderer || !camera || !host.value) return
  const width = Math.max(host.value.clientWidth, 1)
  const height = Math.max(host.value.clientHeight, 1)
  renderer.setSize(width, height, false)
  camera.aspect = width / height
  camera.updateProjectionMatrix()
}

function destroyScene() {
  window.cancelAnimationFrame(animationFrame)
  unbindInteractions()
  resizeObserver?.disconnect()
  resizeObserver = null
  if (scene) disposeObject(scene)
  haloTexture?.dispose()
  haloTexture = null
  nodeTexture?.dispose()
  nodeTexture = null
  coreTexture?.dispose()
  coreTexture = null
  coreTextTexture?.dispose()
  coreTextTexture = null
  renderer?.dispose()
  renderer?.domElement.remove()
  renderer = null
  scene = null
  camera = null
  graphGroup = null
  centralCore = null
  pointClouds = []
  edgeLines = null
  layoutPositions = {}
  labelEntries = []
  labelsHost.value?.replaceChildren()
  selectionHalo = null
}

async function initialize() {
  destroyScene()
  rendering.value = true
  renderError.value = ''
  await nextTick()
  if (!host.value) return
  try {
    reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.6))
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.domElement.className = 'three-canvas'
    renderer.domElement.setAttribute('aria-label', '可旋转的三维岗位能力图谱，中心为岗位能力图谱')
    host.value.appendChild(renderer.domElement)

    scene = new THREE.Scene()
    scene.fog = new THREE.FogExp2(
      isLightTheme.value ? '#fbfdff' : '#00040b',
      isLightTheme.value ? 0.00042 : 0.00048,
    )
    scene.add(new THREE.AmbientLight(isLightTheme.value ? '#b9d8ff' : '#42cfff', 1.2))
    const coreLight = new THREE.DirectionalLight(
      isLightTheme.value ? '#ffffff' : '#d9fdff',
      isLightTheme.value ? 2.2 : 2.8,
    )
    coreLight.position.set(-2, 3, 5)
    scene.add(coreLight)
    camera = new THREE.PerspectiveCamera(48, 1, 1, 4000)
    camera.position.set(0, 0, 1550)
    camera.lookAt(0, 0, 0)
    graphGroup = new THREE.Group()
    graphGroup.rotation.set(-0.12, 0.25, 0)
    scene.add(graphGroup)

    layoutPositions = createNebulaLayout(props.graphData)
    buildAmbientStars()
    buildCentralCore()
    buildPointCloud(
      props.graphData.nodes.filter((node) => node.kind === 'skill'),
      layoutPositions,
      19.5,
    )
    buildPointCloud(
      props.graphData.nodes.filter((node) => node.kind === 'role'),
      layoutPositions,
      36,
    )
    buildPointCloud(
      props.graphData.nodes.filter((node) => node.kind !== 'skill' && node.kind !== 'role'),
      layoutPositions,
      22.5,
    )
    applySelectionHighlight()
    bindInteractions()
    resizeObserver = new ResizeObserver(resize)
    resizeObserver.observe(host.value)
    resize()
    animate()
  } catch (error) {
    renderError.value = error instanceof Error ? error.message : 'WebGL 三维图谱初始化失败'
    rendering.value = false
  }
}

async function fitView() {
  if (!camera || !graphGroup) return
  camera.position.set(0, 0, 1550)
  camera.lookAt(0, 0, 0)
  graphGroup.rotation.set(-0.12, 0.25, 0)
  rotationVelocityX = 0
  rotationVelocityY = 0
}

function clearSelection() {
  emit('nodeSelect', null)
}

watch(() => props.graphData, () => void initialize())
watch(() => props.showAllLabels, () => void initialize())
watch(() => props.theme, () => void initialize())
watch(() => props.selectedNodeId, () => applySelectionHighlight())

onMounted(() => void initialize())
onDeactivated(() => {
  paused = true
  window.cancelAnimationFrame(animationFrame)
})
onActivated(() => {
  if (!paused) return
  paused = false
  resize()
  if (renderer) animate()
})
onBeforeUnmount(destroyScene)

defineExpose({ fitView, applySelectionHighlight })
</script>

<template>
  <div
    class="nebula-shell"
    :class="`is-${theme}`"
    :style="{ height: `${height}px` }"
    :data-relation-state="selectedNode ? 'highlighted' : 'hidden'"
    :data-rendered-relation-count="selectedScope?.edgeIds.size ?? 0"
    :data-label-state="selectedNode ? 'highlighted' : 'hidden'"
    data-testid="knowledge-graph"
  >
    <div
      class="nebula-grid"
      aria-hidden="true"
    />
    <div
      ref="host"
      class="three-host"
      data-testid="nebula-3d-canvas"
    />
    <div
      ref="labelsHost"
      class="three-labels"
      aria-hidden="true"
    />

    <div class="nebula-hud">
      <span class="hud-kicker">FULL LOCAL GRAPH · WEBGL 3D</span>
      <strong>{{ graphData.nodes.length.toLocaleString('zh-CN') }}</strong>
      <span>全部可视真实节点</span>
      <div class="hud-metrics">
        <span><i class="is-role" />岗位 {{ roleCount }}</span>
        <span><i class="is-skill" />技能 {{ skillCount }}</span>
        <span><i class="is-edge" />关系 {{ graphData.edges.length }}</span>
      </div>
      <button
        type="button"
        @click="rotating = !rotating"
      >
        {{ rotating ? '暂停自动旋转' : '继续自动旋转' }}
      </button>
    </div>

    <div
      class="webgl-badge"
      aria-hidden="true"
    >
      <i />TRUE 3D · WEBGL
    </div>

    <div
      v-if="hovered && selectedScope?.nodeIds.has(hovered.node.id)"
      class="three-tooltip"
      :style="{ left: `${hovered.x}px`, top: `${hovered.y}px` }"
    >
      <span>{{ hovered.node.kind === 'role' ? '岗位' : '专业技能' }}</span>
      <strong>{{ hovered.node.label }}</strong>
      <small>{{ hovered.degree }} 条直接关系</small>
    </div>

    <div
      v-if="selectedNode"
      class="selection-panel"
      data-testid="nebula-selection"
    >
      <span>当前高亮 · {{ selectedNode.kind === 'role' ? '岗位' : '专业技能' }}</span>
      <strong>{{ selectedNode.label }}</strong>
      <small>
        {{ selectedScope?.nodeIds.size ?? 1 }} 个关联节点 ·
        {{ selectedScope?.edgeIds.size ?? 0 }} 条真实关系
      </small>
      <button
        type="button"
        data-testid="nebula-clear-selection"
        @click="clearSelection"
      >
        清除高亮
      </button>
    </div>

    <div
      v-if="renderError"
      class="nebula-error"
    >
      <strong>三维图谱暂时无法显示</strong>
      <span>{{ renderError }}</span>
    </div>

    <div
      v-else-if="rendering"
      class="nebula-loading"
    >
      <span class="nebula-loading__core" />
      正在装载全部真实节点并建立三维空间…
    </div>

    <div class="nebula-hint">
      <span>拖拽旋转</span><i />滚轮缩放<i />点击显示关系与名称
    </div>
  </div>
</template>

<style scoped>
.nebula-shell {
  position: relative;
  overflow: hidden;
  min-height: 620px;
  border: 1px solid rgba(0, 244, 255, .44);
  border-radius: 12px;
  background:
    radial-gradient(circle at 50% 48%, rgba(0, 132, 255, .1), transparent 29%),
    radial-gradient(circle at 18% 20%, rgba(137, 42, 255, .08), transparent 28%),
    radial-gradient(circle at 84% 76%, rgba(0, 246, 255, .055), transparent 25%),
    #00040b;
  box-shadow:
    inset 0 0 0 1px rgba(115, 88, 255, .08),
    inset 0 0 170px rgba(0, 0, 0, .82),
    0 18px 55px rgba(1, 12, 26, .22);
  isolation: isolate;
}

.nebula-grid {
  position: absolute;
  inset: 0;
  z-index: 0;
  opacity: .2;
  background-image:
    linear-gradient(rgba(0, 221, 255, .13) 1px, transparent 1px),
    linear-gradient(90deg, rgba(0, 221, 255, .13) 1px, transparent 1px),
    linear-gradient(135deg, transparent 49.7%, rgba(132, 83, 255, .13) 50%, transparent 50.3%);
  background-size: 56px 56px, 56px 56px, 190px 190px;
  mask-image: radial-gradient(circle at center, #000 12%, transparent 86%);
  pointer-events: none;
}

.three-host,
.three-labels {
  position: absolute;
  inset: 0;
}

.three-host {
  z-index: 1;
  cursor: grab;
  touch-action: none;
}

.three-host:active { cursor: grabbing; }
.three-host :deep(.three-canvas) { display: block; width: 100%; height: 100%; outline: 0; }

.three-labels {
  z-index: 2;
  overflow: hidden;
  pointer-events: none;
}

.three-labels :deep(.three-node-label) {
  position: absolute;
  top: 0;
  left: 0;
  max-width: 130px;
  padding: 2px 5px;
  overflow: hidden;
  border: 1px solid rgba(76, 210, 255, .18);
  border-radius: 4px;
  color: #d9f8ff;
  font-size: 9px;
  line-height: 15px;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: rgba(3, 16, 29, .7);
  transform-origin: left center;
}

.three-labels :deep(.three-node-label.is-selected) {
  border-color: rgba(255, 88, 203, .72);
  color: #ffffff;
  background: rgba(69, 16, 69, .82);
  box-shadow: 0 0 14px rgba(255, 79, 199, .28);
}

.nebula-hud {
  position: absolute;
  top: 16px;
  left: 16px;
  z-index: 5;
  display: grid;
  min-width: 166px;
  padding: 12px 14px;
  border: 1px solid rgba(64, 205, 255, .22);
  border-radius: 8px;
  color: #9fc9dc;
  font-size: 10px;
  background: linear-gradient(135deg, rgba(6, 28, 49, .92), rgba(3, 17, 31, .78));
  box-shadow: 0 12px 30px rgba(0, 0, 0, .25);
  backdrop-filter: blur(8px);
}

.hud-kicker { color: #00f6ff; font-size: 8px; letter-spacing: .13em; }
.nebula-hud > strong { margin-top: 3px; color: #f3fdff; font-size: 27px; line-height: 1.1; }
.hud-metrics { display: grid; gap: 5px; margin-top: 10px; padding-top: 9px; border-top: 1px solid rgba(85, 203, 242, .14); }
.hud-metrics span { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.hud-metrics i { width: 5px; height: 5px; margin-right: auto; border-radius: 50%; box-shadow: 0 0 8px currentColor; }
.hud-metrics .is-role { color: #2f8cff; background: currentColor; }
.hud-metrics .is-skill { color: #00f6ff; background: currentColor; }
.hud-metrics .is-edge { color: #23ffb5; background: currentColor; }

.nebula-hud button,
.selection-panel button {
  margin-top: 10px;
  padding: 6px 8px;
  border: 1px solid rgba(65, 208, 250, .28);
  border-radius: 5px;
  color: #aeeaff;
  font-size: 9px;
  background: rgba(25, 136, 177, .12);
  cursor: pointer;
}

.webgl-badge {
  position: absolute;
  top: 16px;
  right: 16px;
  z-index: 4;
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 6px 9px;
  border: 1px solid rgba(69, 210, 248, .18);
  border-radius: 999px;
  color: #69cfe9;
  font-size: 8px;
  letter-spacing: .12em;
  background: rgba(2, 16, 29, .7);
  pointer-events: none;
}

.webgl-badge i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #54efbd;
  box-shadow: 0 0 9px #54efbd;
}

.three-tooltip,
.selection-panel {
  position: absolute;
  z-index: 7;
  display: grid;
  padding: 9px 11px;
  border: 1px solid rgba(62, 214, 255, .28);
  border-radius: 7px;
  color: #9fc7da;
  font-size: 9px;
  background: rgba(3, 18, 32, .9);
  box-shadow: 0 10px 30px rgba(0, 0, 0, .32), 0 0 22px rgba(20, 183, 226, .08);
  backdrop-filter: blur(9px);
  pointer-events: none;
}

.three-tooltip strong,
.selection-panel strong { color: #f4fdff; font-size: 12px; }
.three-tooltip small,
.selection-panel small { color: #628ba1; }

.selection-panel {
  right: 16px;
  bottom: 42px;
  min-width: 190px;
  pointer-events: auto;
}

.selection-panel button { justify-self: start; }

.nebula-loading,
.nebula-error {
  position: absolute;
  inset: 0;
  z-index: 9;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: #bfeaff;
  font-size: 12px;
  letter-spacing: .06em;
  background: rgba(2, 13, 25, .86);
  backdrop-filter: blur(5px);
}

.nebula-error { flex-direction: column; color: #ff9bba; }
.nebula-error span { max-width: 520px; color: #8db0c3; text-align: center; }

.nebula-loading__core {
  width: 11px;
  height: 11px;
  border: 2px solid #1ee7ff;
  border-radius: 50%;
  box-shadow: 0 0 18px #1ee7ff, 0 0 32px rgba(255, 79, 199, .65);
  animation: core-pulse 900ms ease-in-out infinite alternate;
}

.nebula-hint {
  position: absolute;
  right: 14px;
  bottom: 12px;
  z-index: 5;
  display: flex;
  align-items: center;
  gap: 7px;
  color: #648aa0;
  font-size: 9px;
  letter-spacing: .06em;
  pointer-events: none;
}

.nebula-hint i { width: 3px; height: 3px; border-radius: 50%; background: #25cce9; }

.nebula-shell.is-light {
  border-color: rgba(43, 65, 190, .38);
  background:
    radial-gradient(circle at 50% 48%, rgba(0, 140, 255, .1), transparent 30%),
    radial-gradient(circle at 82% 18%, rgba(95, 32, 211, .08), transparent 25%),
    radial-gradient(circle at 16% 82%, rgba(0, 152, 171, .07), transparent 24%),
    #fbfdff;
  box-shadow:
    inset 0 0 0 1px rgba(102, 73, 230, .06),
    inset 0 0 120px rgba(58, 98, 166, .12),
    0 18px 50px rgba(52, 84, 135, .12);
}

.nebula-shell.is-light .nebula-grid {
  opacity: .38;
  background-image:
    linear-gradient(rgba(31, 84, 181, .12) 1px, transparent 1px),
    linear-gradient(90deg, rgba(31, 84, 181, .12) 1px, transparent 1px),
    linear-gradient(135deg, transparent 49.7%, rgba(99, 50, 217, .1) 50%, transparent 50.3%);
}

.nebula-shell.is-light .three-labels :deep(.three-node-label) {
  border-color: rgba(45, 91, 173, .2);
  color: #24466f;
  background: rgba(247, 251, 255, .82);
  box-shadow: 0 5px 14px rgba(46, 79, 125, .1);
}

.nebula-shell.is-light .three-labels :deep(.three-node-label.is-selected) {
  border-color: rgba(193, 10, 144, .55);
  color: #7b135d;
  background: rgba(255, 243, 252, .92);
  box-shadow: 0 0 15px rgba(209, 0, 168, .16);
}

.nebula-shell.is-light .nebula-hud {
  border-color: rgba(46, 98, 184, .2);
  color: #536f91;
  background: linear-gradient(135deg, rgba(255, 255, 255, .92), rgba(235, 245, 255, .84));
  box-shadow: 0 14px 30px rgba(54, 85, 130, .13);
}

.nebula-shell.is-light .hud-kicker { color: #006eaf; }
.nebula-shell.is-light .nebula-hud > strong { color: #163b70; }
.nebula-shell.is-light .hud-metrics { border-top-color: rgba(44, 92, 164, .14); }

.nebula-shell.is-light .nebula-hud button,
.nebula-shell.is-light .selection-panel button {
  border-color: rgba(29, 103, 193, .25);
  color: #145eaa;
  background: rgba(41, 120, 215, .08);
}

.nebula-shell.is-light .webgl-badge {
  border-color: rgba(40, 91, 171, .18);
  color: #2d619a;
  background: rgba(248, 252, 255, .8);
  box-shadow: 0 8px 18px rgba(54, 84, 125, .09);
}

.nebula-shell.is-light .three-tooltip,
.nebula-shell.is-light .selection-panel {
  border-color: rgba(44, 98, 183, .22);
  color: #5a7391;
  background: rgba(249, 252, 255, .93);
  box-shadow: 0 12px 30px rgba(52, 80, 120, .16), 0 0 22px rgba(35, 147, 218, .07);
}

.nebula-shell.is-light .three-tooltip strong,
.nebula-shell.is-light .selection-panel strong { color: #173d73; }
.nebula-shell.is-light .three-tooltip small,
.nebula-shell.is-light .selection-panel small { color: #7087a3; }

.nebula-shell.is-light .nebula-loading,
.nebula-shell.is-light .nebula-error {
  color: #245a91;
  background: rgba(240, 247, 255, .9);
}

.nebula-shell.is-light .nebula-error { color: #c1265e; }
.nebula-shell.is-light .nebula-error span { color: #6e8299; }
.nebula-shell.is-light .nebula-hint { color: #607c9d; }
.nebula-shell.is-light .nebula-hint i { background: #247cc4; }

@keyframes core-pulse {
  from { opacity: .5; transform: scale(.82); }
  to { opacity: 1; transform: scale(1.12); }
}

@media (max-width: 720px) {
  .nebula-hud { top: 10px; left: 10px; transform: scale(.86); transform-origin: top left; }
  .webgl-badge { top: 10px; right: 10px; }
  .nebula-hint { display: none; }
  .selection-panel { right: 10px; bottom: 10px; }
}

@media (prefers-reduced-motion: reduce) {
  .nebula-loading__core { animation: none; }
}
</style>
