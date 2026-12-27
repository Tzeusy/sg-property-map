import * as gl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { Protocol } from 'pmtiles'
import type { App, FacilityKind, FacilityPoint, LocateRing, MapPin, Shown, Surface } from '../core/app'
import { areas, bucket, grid, isThin, needsSample, THIN, type Area, type Data, type Result } from '../core/evidence'
import {
  ALL_FACILITY_KINDS,
  AREA_MAX,
  areaFillOpacityAt,
  areaHexZoomFor,
  areasAreInteractive,
  circleBounds,
  circleRing,
  FACILITY_META,
  facilityTipText,
  mergeFacilities,
} from '../core/facilities'
import { HOME_VIEW } from '../core/address'
import { formatValue } from '../core/format'
import { outlineOf, type Look, type Measure, type Shape, type View } from '../core/types'
import type { Loader } from '../core/load'
import { CHANGE, GROUND, STEPS, type Theme } from './palette'

const POINT_MAX = 14.4, BUILDING_MIN = 14.2, LABEL_MIN = 14.6
/** The background map draws whole blocks from this zoom; below it, neighbours are merged into one shape. */
const SURROUNDINGS_MIN = 15
/** Two or three floors: what most buildings of unknown height in Singapore are. */
const LOW_RISE_M = 9
const ISLAND: [[number, number], [number, number]] = [[103.655, 1.24], [104.0, 1.465]]
/** Roughly Singapore, so labels across the straits do not compete with homes. */
const AROUND: GeoJSON.Polygon = { type: 'Polygon', coordinates: [[[103.6, 1.2], [103.62, 1.32], [103.68, 1.43], [103.75, 1.448], [103.8, 1.476], [103.87, 1.462], [103.93, 1.425], [104.0, 1.424], [104.09, 1.36], [104.04, 1.27], [103.87, 1.2], [103.6, 1.2]]] }
const HIDDEN = -2, BLANK = -1, CHG_OFFSET = 7
const STEP: gl.ExpressionSpecification = ['coalesce', ['feature-state', 'k'], HIDDEN]
const visible = (v: number): gl.ExpressionSpecification => ['case', ['>', STEP, HIDDEN], v, 0]
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }
const FONT = ['Noto Sans Regular'], BOLD = ['Noto Sans Medium']
const K_STATE: Record<number, { k: number }> = Object.fromEntries(Array.from({ length: 16 }, (_, idx) => [idx - 2, { k: idx - 2 }]))
const kState = (k: number) => K_STATE[k] ?? { k }
const TIP_UNIT: Record<Measure, string> = { psf: '/sqft', price: '', chg: ' (12m)', yld: ' yield', lease: '', psf_yr: '/sqft/yr', station: ' to station', match: '/100', rent: '/mo', rpsf: '/sqft/mo' }

const VS = `#version 300 es
uniform mat4 u_matrix;
uniform float u_size;
uniform vec4 u_colors[15];
in vec2 a_pos;
in float a_k;
out vec4 v_color;
void main() {
  if (a_k < -1.5) {
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    gl_PointSize = 0.0;
    v_color = vec4(0.0);
    return;
  }
  int idx = int(a_k + 1.5);
  v_color = u_colors[idx];
  gl_Position = u_matrix * vec4(a_pos, 0.0, 1.0);
  gl_PointSize = u_size;
}`

const FS = `#version 300 es
precision mediump float;
uniform float u_stroke;
uniform vec4 u_ring;
in vec4 v_color;
out vec4 fragColor;
void main() {
  float d = length(gl_PointCoord - vec2(0.5)) * 2.0;
  if (d > 1.0) discard;
  float aa = max(fwidth(d), 0.04);
  float outer = 1.0 - smoothstep(1.0 - aa, 1.0, d);
  float inner = 1.0 - smoothstep(1.0 - u_stroke - aa, 1.0 - u_stroke, d);
  vec3 rgb = mix(u_ring.rgb, v_color.rgb, inner);
  fragColor = vec4(rgb * outer, outer);
}`

function hexToRgba(hex: string, out: Float32Array, offset: number) {
  out[offset] = parseInt(hex.slice(1, 3), 16) / 255
  out[offset + 1] = parseInt(hex.slice(3, 5), 16) / 255
  out[offset + 2] = parseInt(hex.slice(5, 7), 16) / 255
  out[offset + 3] = 1
}

function packPalette(look: Look, flip: boolean, theme: Theme, out: Float32Array, ringOut: Float32Array) {
  const c = GROUND[theme]
  const seq = flip ? [...STEPS[look][theme]].reverse() : STEPS[look][theme]
  const chg = flip ? [...CHANGE[look][theme]].reverse() : CHANGE[look][theme]
  hexToRgba(c.none, out, 0)
  for (let k = 0; k < 7; k++) hexToRgba(seq[k], out, (1 + k) * 4)
  for (let k = 0; k < 7; k++) hexToRgba(chg[k], out, (8 + k) * 4)
  hexToRgba(c.ring, ringOut, 0)
}

function radiusPx(z: number): number {
  if (z <= 10) return 2
  if (z <= 12.3) return 2 + (z - 10) / 2.3
  if (z <= 14.4) return 3 + ((z - 12.3) / 2.1) * 3.5
  return 6.5
}
function strokePx(z: number): number {
  if (z <= 11) return 0.3
  if (z <= 13) return 0.3 + ((z - 11) / 2) * 0.7
  return 1
}

/**
 * Encodes both sequential (0..6) and diverging change (7..13) ramps in one paint expression,
 * so switching measures never calls setPaintProperty or triggers a MapLibre tile rebuild.
 */
function dualBucketPaint(look: Look, flip: boolean, theme: Theme, blankColour: string, hiddenColour: string): gl.ExpressionSpecification {
  const seq = flip ? [...STEPS[look][theme]].reverse() : STEPS[look][theme]
  const chg = flip ? [...CHANGE[look][theme]].reverse() : CHANGE[look][theme]
  const expr: unknown[] = ['match', STEP]
  for (let k = 0; k < 7; k++) expr.push(k, seq[k])
  for (let k = 0; k < 7; k++) expr.push(CHG_OFFSET + k, chg[k])
  expr.push(BLANK, blankColour, hiddenColour)
  return expr as gl.ExpressionSpecification
}

function slotOf(b: number, total: number, isChange: boolean): number {
  const slot = total <= 1 ? 3 : Math.round((b / (total - 1)) * 6)
  return isChange ? CHG_OFFSET + slot : slot
}

function areasFillOpacity(every: boolean): gl.ExpressionSpecification {
  const at = (normal: number, thin: number): gl.ExpressionSpecification =>
    ['case', ['<=', STEP, HIDDEN], 0, ['boolean', ['feature-state', 'thin'], false], thin, normal]
  return every
    ? ['interpolate', ['linear'], ['zoom'], 14.5, at(0.18, 0.10), 16.0, at(0.11, 0.06)]
    : [
        'interpolate', ['linear'], ['zoom'],
        11.8, at(0.86, 0.45),
        12.0, at(0.86, 0.45),
        12.6, at(0.18, 0.10),
        14.5, at(0.18, 0.10),
        16.0, at(0.11, 0.06),
      ]
}

function areasOutlineOpacity(): gl.ExpressionSpecification {
  const vis = (v: number): gl.ExpressionSpecification => ['case', ['<=', STEP, HIDDEN], 0, v]
  return ['interpolate', ['linear'], ['zoom'], 12.0, vis(0), 12.4, vis(0.14), 16.0, vis(0.07)]
}

/** Draws a 48×48 (2× HiDPI -> 24×24 CSS px) colour-coded circular badge icon for one facility class. */
function drawFacilityIcon(kind: FacilityKind, theme: Theme): ImageData | null {
  const canvas = document.createElement('canvas')
  canvas.width = 48
  canvas.height = 48
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  const fill = FACILITY_META[kind].colour
  const ring = theme === 'dark' ? '#12181a' : '#ffffff'

  ctx.save()
  ctx.shadowColor = 'rgba(0, 0, 0, 0.24)'
  ctx.shadowBlur = 3
  ctx.shadowOffsetY = 1.5
  ctx.beginPath()
  ctx.arc(24, 23.5, 19, 0, Math.PI * 2)
  ctx.fillStyle = fill
  ctx.fill()
  ctx.restore()

  ctx.beginPath()
  ctx.arc(24, 23.5, 19, 0, Math.PI * 2)
  ctx.lineWidth = 3
  ctx.strokeStyle = ring
  ctx.stroke()

  ctx.fillStyle = '#ffffff'
  ctx.strokeStyle = '#ffffff'
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'

  switch (kind) {
    case 'supermarket': {
      ctx.lineWidth = 2.4
      ctx.beginPath()
      ctx.moveTo(13, 16)
      ctx.lineTo(16.5, 16)
      ctx.lineTo(19, 27)
      ctx.lineTo(31.5, 27)
      ctx.lineTo(34, 19)
      ctx.lineTo(17.5, 19)
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(20.5, 31.5, 2.2, 0, Math.PI * 2)
      ctx.arc(29.5, 31.5, 2.2, 0, Math.PI * 2)
      ctx.fill()
      break
    }
    case 'hawker': {
      ctx.beginPath()
      ctx.arc(24, 24, 9.2, 0, Math.PI)
      ctx.closePath()
      ctx.fill()
      ctx.lineWidth = 2.2
      ctx.beginPath()
      ctx.moveTo(13.5, 24)
      ctx.lineTo(34.5, 24)
      ctx.moveTo(20, 34)
      ctx.lineTo(28, 34)
      ctx.stroke()
      ctx.lineWidth = 2
      for (const x of [19, 24, 29]) {
        ctx.beginPath()
        ctx.moveTo(x, 20.5)
        ctx.quadraticCurveTo(x - 1.6, 17.5, x + 0.6, 14.5)
        ctx.stroke()
      }
      break
    }
    case 'mall': {
      ctx.beginPath()
      ctx.moveTo(16, 20)
      ctx.lineTo(32, 20)
      ctx.lineTo(33.5, 34)
      ctx.lineTo(14.5, 34)
      ctx.closePath()
      ctx.fill()
      ctx.lineWidth = 2.6
      ctx.beginPath()
      ctx.arc(24, 20, 4.6, Math.PI, 0)
      ctx.stroke()
      break
    }
    case 'park': {
      ctx.fillRect(22.2, 29, 3.6, 6)
      ctx.beginPath()
      ctx.moveTo(24, 18)
      ctx.lineTo(14.5, 30)
      ctx.lineTo(33.5, 30)
      ctx.closePath()
      ctx.fill()
      ctx.beginPath()
      ctx.moveTo(24, 11.5)
      ctx.lineTo(16.5, 23)
      ctx.lineTo(31.5, 23)
      ctx.closePath()
      ctx.fill()
      break
    }
    case 'primary_school': {
      ctx.beginPath()
      ctx.moveTo(24, 13.5)
      ctx.lineTo(35.5, 20)
      ctx.lineTo(24, 26)
      ctx.lineTo(12.5, 20)
      ctx.closePath()
      ctx.fill()
      ctx.beginPath()
      ctx.moveTo(17.5, 24)
      ctx.lineTo(17.5, 29.8)
      ctx.quadraticCurveTo(24, 33.5, 30.5, 29.8)
      ctx.lineTo(30.5, 24)
      ctx.closePath()
      ctx.fill()
      ctx.lineWidth = 2.1
      ctx.beginPath()
      ctx.moveTo(34, 20.5)
      ctx.lineTo(34, 28.8)
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(34, 29.8, 1.6, 0, Math.PI * 2)
      ctx.fill()
      break
    }
    case 'station': {
      ctx.beginPath()
      ctx.roundRect(16.5, 13, 15, 17, 3.5)
      ctx.fill()
      ctx.fillStyle = fill
      ctx.fillRect(19, 16, 10, 6.2)
      ctx.beginPath()
      ctx.arc(20.2, 26.2, 1.5, 0, Math.PI * 2)
      ctx.arc(27.8, 26.2, 1.5, 0, Math.PI * 2)
      ctx.fill()
      ctx.lineWidth = 2.3
      ctx.beginPath()
      ctx.moveTo(20, 30.5)
      ctx.lineTo(17.2, 35.2)
      ctx.moveTo(28, 30.5)
      ctx.lineTo(30.8, 35.2)
      ctx.stroke()
      break
    }
  }
  return ctx.getImageData(0, 0, 48, 48)
}

let protocolReady = false

export function createMap(app: App, container: HTMLElement, loader: Loader): Surface {
  gl.setWorkerUrl(workerUrl)
  if (!protocolReady) {
    gl.addProtocol('pmtiles', new Protocol().tile)
    protocolReady = true
  }
  const { basemap, fonts } = loader.manifest
  const start = app.shown.get().state.view
  const calm = matchMedia('(prefers-reduced-motion: reduce)')
  let theme: Theme = app.shown.get().theme
  let current: Shown | null = null
  let ready = false, wanted = 0, settled = -1
  let transit: GeoJSON.FeatureCollection = EMPTY
  let footprints: Shape[] | null = null
  let footprintsAsked = false
  let drawnKey = ''
  let hovered: number | null = null
  let activePin: MapPin | null = null
  let pinHome: number | null = app.shown.get().home
  let globalFacilities: FacilityPoint[] = []
  let locateRing: LocateRing | null = null
  let locateHome: number | null = null

  const map = new gl.Map({
    container, style: baseStyle(theme), center: [start.lon, start.lat], zoom: start.zoom, pitch: start.pitch, bearing: start.bearing,
    minZoom: 9.4, maxZoom: 18.5, maxBounds: [[103.3, 1.0], [104.4, 1.65]], attributionControl: false,
    // Beyond two pixels per point the eye gains little and a phone's graphics chip pays for it.
    pixelRatio: Math.min(devicePixelRatio, 2), canvasContextAttributes: { antialias: devicePixelRatio < 2 }, fadeDuration: calm.matches ? 0 : 150,
  })
  // Views are measured from the middle of the uncovered area, so a link shows the same place at any size.
  const phone = () => container.clientWidth < 760
  const covered = () => {
    if (!phone()) return { top: 0, bottom: 0, left: container.clientWidth > 1180 ? 340 : 312, right: 0 }
    // A full-height sheet hides the map, so the view stays as it was at half height.
    return { top: 60, left: 0, right: 0, bottom: container.parentElement?.dataset.sheet === 'peek' ? 124 : Math.round(container.clientHeight * 0.5) }
  }
  /** The part of the map a visitor can see: beside a home panel on the right, too. */
  const open = () => {
    const p = covered(), right = container.clientWidth > 1180 && app.shown.get().home != null ? 360 : 0
    return { left: p.left, top: p.top, right: container.clientWidth - right, bottom: container.clientHeight - p.bottom }
  }
  map.setPadding(covered())
  const isIsland = (v: View) => v.lat === HOME_VIEW.lat && v.lon === HOME_VIEW.lon && v.zoom === HOME_VIEW.zoom
  let island = false
  /** Where the map is heading, so that an interrupted move still arrives. */
  let target: View | null = null
  let adjusting = false
  let revealed = app.shown.get().home
  const showIsland = (animate: boolean) => {
    island = true
    target = null
    map.fitBounds(ISLAND, { padding: phone() ? 8 : 40, pitch: 0, bearing: 0, duration: animate && !calm.matches ? 600 : 0 }, { island: true })
  }
  if (isIsland(start)) showIsland(false)
  else map.jumpTo({ center: [start.lon, start.lat], zoom: start.zoom, pitch: start.pitch, bearing: start.bearing })
  map.on('movestart', (e) => { if (e.originalEvent) { island = false; target = null } })
  map.on('resize', () => {
    if (!container.clientWidth) return
    const going = target
    adjusting = true
    map.setPadding(covered())
    adjusting = false
    if (island) showIsland(false)
    else if (going) map.jumpTo(camera(going))
    else report()
  })
  map.addControl(new gl.NavigationControl({ showCompass: true, showZoom: true, visualizePitch: true }), 'bottom-right')
  map.addControl(new gl.AttributionControl({ compact: false, customAttribution: basemap ? undefined : 'No basemap in this data set' }), 'bottom-right')
  map.getCanvas().setAttribute('aria-label', 'Map of homes. Arrow keys move it and Enter describes the middle. The list beside it holds the same homes.')

  const camera = (v: View) => ({ center: [v.lon, v.lat] as [number, number], zoom: v.zoom, pitch: v.pitch, bearing: v.bearing })
  function goTo(v: View, animate: boolean) {
    if (isIsland(v)) return showIsland(animate)
    island = false
    target = v
    // A hidden map has no size to move in; it arrives once it is shown again.
    if (!animate || calm.matches || !container.clientWidth) map.jumpTo(camera(v))
    else map.easeTo({ ...camera(v), duration: 600 })
  }
  /** A panel changed: measure from the new middle without moving the picture, and keep an opened home in sight. */
  function fit() {
    if (!container.clientWidth) return
    const shown = app.shown.get(), home = shown.home, h = shown.data?.homes, next = covered(), was = map.getPadding()
    if (next.bottom !== was.bottom || next.left !== was.left) {
      const going = target
      if (island) { map.setPadding(next); showIsland(true) }
      else if (going) { adjusting = true; map.setPadding(next); adjusting = false; goTo(going, true) }
      else map.jumpTo({ center: map.unproject([(next.left + container.clientWidth) / 2, (next.top + container.clientHeight - next.bottom) / 2]), padding: next })
    }
    const isNew = home !== revealed
    revealed = home
    if (isNew && home != null && h && h.loc[home] !== 2 && !target) {
      const p = map.project([h.lon[home], h.lat[home]]), o = open()
      if (p.x < o.left + 16 || p.x > o.right - 16 || p.y < o.top + 16 || p.y > o.bottom - 16)
        return goTo({ lat: h.lat[home], lon: h.lon[home], zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() }, true)
    }
    if (!map.isMoving()) report()
  }

  function baseStyle(t: Theme): gl.StyleSpecification {
    const c = GROUND[t]
    const layers: gl.LayerSpecification[] = [{ id: 'ground', type: 'background', paint: { 'background-color': basemap ? c.water : c.land } }]
    const kind = (...k: string[]): gl.FilterSpecification => ['in', ['get', 'kind'], ['literal', k]]
    if (basemap) {
      const v = { source: 'base' }
      layers.push(
        { ...v, id: 'land', 'source-layer': 'earth', type: 'fill', paint: { 'fill-color': c.land } },
        { ...v, id: 'green', 'source-layer': 'landuse', type: 'fill', filter: kind('park', 'nature_reserve', 'forest', 'wood', 'golf_course', 'garden', 'cemetery', 'recreation_ground', 'grass'), paint: { 'fill-color': c.green } },
        { ...v, id: 'water', 'source-layer': 'water', type: 'fill', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': c.water } },
        { ...v, id: 'streets', 'source-layer': 'roads', type: 'line', minzoom: 12.5, filter: kind('minor_road', 'other'), paint: { 'line-color': c.road, 'line-width': ['interpolate', ['exponential', 1.6], ['zoom'], 12, 0.4, 18, 12] } },
        { ...v, id: 'roads', 'source-layer': 'roads', type: 'line', filter: kind('highway', 'major_road'), paint: { 'line-color': c.road, 'line-width': ['interpolate', ['exponential', 1.6], ['zoom'], 9, 0.7, 18, 20] } },
        { ...v, id: 'other-buildings', 'source-layer': 'buildings', type: 'fill', minzoom: 14, paint: { 'fill-color': c.building } },
      )
    }
    return {
      version: 8,
      light: { intensity: t === 'light' ? 0.3 : 0.5 },
      ...(fonts ? { glyphs: loader.url(fonts).replace(/\/?$/, '/') + '{fontstack}/{range}.pbf' } : {}),
      sources: basemap ? { base: { type: 'vector', url: `pmtiles://${loader.url(basemap.path)}`, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>, <a href="https://protomaps.com">Protomaps</a>' } } : {},
      layers,
    }
  }

  // GPU-native point layer for `homes` (< POINT_MAX): recolouring 13,430 homes uploads 13 KB via bufferSubData (~0.1 ms).
  let locatedIds: number[] = []
  let pointCoords: Float32Array | null = null
  let pointSlots: Int8Array | null = null
  let coordsDirty = false, slotsDirty = false
  let layerReady = false, slotGen = 0, renderedGen = -1
  const paletteUniform = new Float32Array(15 * 4)
  const ringUniform = new Float32Array(4)
  const mvp = new Float32Array(16)

  function createHomesPointLayer(): gl.CustomLayerInterface {
    let prog: WebGLProgram | null = null
    let vao: WebGLVertexArrayObject | null = null
    let posBuf: WebGLBuffer | null = null
    let slotBuf: WebGLBuffer | null = null
    let uMatrix: WebGLUniformLocation | null = null
    let uSize: WebGLUniformLocation | null = null
    let uStroke: WebGLUniformLocation | null = null
    let uColors: WebGLUniformLocation | null = null
    let uRing: WebGLUniformLocation | null = null
    let uploadedCount = 0

    const dispose = (g: WebGL2RenderingContext) => {
      if (posBuf) g.deleteBuffer(posBuf)
      if (slotBuf) g.deleteBuffer(slotBuf)
      if (vao) g.deleteVertexArray(vao)
      if (prog) g.deleteProgram(prog)
      posBuf = null; slotBuf = null; vao = null; prog = null
      layerReady = false
      renderedGen = -1
    }

    return {
      id: 'homes',
      type: 'custom',
      renderingMode: '2d',
      onAdd(_map, ctx) {
        const g = ctx as WebGL2RenderingContext
        layerReady = false
        renderedGen = -1
        const compile = (type: number, src: string) => {
          const sh = g.createShader(type)
          if (!sh) return null
          g.shaderSource(sh, src)
          g.compileShader(sh)
          if (!g.getShaderParameter(sh, g.COMPILE_STATUS)) {
            console.warn('homes shader:', g.getShaderInfoLog(sh))
            g.deleteShader(sh)
            return null
          }
          return sh
        }
        const vs = compile(g.VERTEX_SHADER, VS), fs = compile(g.FRAGMENT_SHADER, FS)
        prog = vs && fs ? g.createProgram() : null
        if (!vs || !fs || !prog) {
          if (vs) g.deleteShader(vs)
          if (fs) g.deleteShader(fs)
          dispose(g)
          app.problem('homes', 'The browser graphics context could not draw home points.')
          return
        }
        g.attachShader(prog, vs)
        g.attachShader(prog, fs)
        g.linkProgram(prog)
        g.deleteShader(vs)
        g.deleteShader(fs)
        if (!g.getProgramParameter(prog, g.LINK_STATUS)) {
          console.warn('homes program:', g.getProgramInfoLog(prog))
          dispose(g)
          app.problem('homes', 'The browser graphics context could not draw home points.')
          return
        }
        uMatrix = g.getUniformLocation(prog, 'u_matrix')
        uSize = g.getUniformLocation(prog, 'u_size')
        uStroke = g.getUniformLocation(prog, 'u_stroke')
        uColors = g.getUniformLocation(prog, 'u_colors')
        uRing = g.getUniformLocation(prog, 'u_ring')
        const aPos = g.getAttribLocation(prog, 'a_pos')
        const aK = g.getAttribLocation(prog, 'a_k')
        vao = g.createVertexArray()
        posBuf = g.createBuffer()
        slotBuf = g.createBuffer()
        if (!vao || !posBuf || !slotBuf || aPos < 0 || aK < 0) {
          dispose(g)
          app.problem('homes', 'The browser graphics context could not draw home points.')
          return
        }
        g.bindVertexArray(vao)
        g.bindBuffer(g.ARRAY_BUFFER, posBuf)
        g.enableVertexAttribArray(aPos)
        g.vertexAttribPointer(aPos, 2, g.FLOAT, false, 0, 0)
        g.bindBuffer(g.ARRAY_BUFFER, slotBuf)
        g.enableVertexAttribArray(aK)
        g.vertexAttribPointer(aK, 1, g.BYTE, false, 0, 0)
        g.bindVertexArray(null)
        coordsDirty = true
        slotsDirty = true
        uploadedCount = 0
        layerReady = true
        app.problem('homes', null)
      },
      render(ctx, args) {
        const s = current
        if (!layerReady || !prog || !vao || !pointCoords || !pointSlots || !locatedIds.length || !s) return
        const z = map.getZoom()
        if (z >= POINT_MAX || (z < AREA_MAX && !s.state.every)) return
        const g = ctx as WebGL2RenderingContext
        if (coordsDirty) {
          g.bindBuffer(g.ARRAY_BUFFER, posBuf)
          g.bufferData(g.ARRAY_BUFFER, pointCoords, g.STATIC_DRAW)
          coordsDirty = false
          uploadedCount = 0
        }
        if (slotsDirty) {
          g.bindBuffer(g.ARRAY_BUFFER, slotBuf)
          if (uploadedCount !== pointSlots.length) {
            g.bufferData(g.ARRAY_BUFFER, pointSlots, g.DYNAMIC_DRAW)
            uploadedCount = pointSlots.length
          } else {
            g.bufferSubData(g.ARRAY_BUFFER, 0, pointSlots)
          }
          slotsDirty = false
        }
        const r = radiusPx(z), sw = strokePx(z), dpr = map.getPixelRatio()
        // `defaultProjectionData.mainMatrix` maps [0..1] MercatorCoordinate values into clip space.
        mvp.set(args.defaultProjectionData.mainMatrix)
        g.useProgram(prog)
        g.bindVertexArray(vao)
        g.uniformMatrix4fv(uMatrix, false, mvp)
        g.uniform1f(uSize, (r + sw) * 2 * dpr)
        g.uniform1f(uStroke, sw / (r + sw))
        g.uniform4fv(uColors, paletteUniform)
        g.uniform4fv(uRing, ringUniform)
        g.drawArrays(g.POINTS, 0, locatedIds.length)
        g.bindVertexArray(null)
        renderedGen = slotGen
      },
      onRemove(_map, ctx) {
        dispose(ctx as WebGL2RenderingContext)
      },
    }
  }

  function addFacilityIcons() {
    for (const kind of ALL_FACILITY_KINDS) {
      const id = `fac-${kind}`
      const img = drawFacilityIcon(kind, theme)
      if (!img) continue
      if (map.hasImage(id)) map.removeImage(id)
      map.addImage(id, img, { pixelRatio: 2 })
    }
  }

  function syncFacilities() {
    const merged = mergeFacilities(globalFacilities, locateRing?.items ?? [])
    container.dataset.facilities = String(merged.length)
    container.dataset.locate = String(locateRing ? locateRing.items.length : 0)
    container.dataset.locateRing = locateRing ? '1' : '0'
    if (!ready) return
    const ringFeatures: GeoJSON.Feature[] = locateRing
      ? [{ type: 'Feature', geometry: { type: 'Polygon', coordinates: [circleRing(locateRing.lat, locateRing.lon, locateRing.radiusM)] }, properties: {} }]
      : []
    send('locate-ring', ringFeatures)
    send('facilities', merged.map((f, idx) => ({
      type: 'Feature',
      id: idx,
      geometry: { type: 'Point', coordinates: [f.lon, f.lat] },
      properties: { kind: f.kind, name: f.name, detail: f.detail ?? '' },
    })))
  }

  function syncHexDataset() {
    if (!ready || !current) return
    const opacity = areaFillOpacityAt(map.getZoom(), current.state.every, false)
    container.dataset.hexOpacity = opacity.toFixed(3)
    container.dataset.hexCells = String(cells.shown.reduce((n, a) => n + (a ? 1 : 0), 0))
  }

  function addData() {
    const c = GROUND[theme]
    const st = app.shown.get().state
    const accent = theme === 'dark' ? '#6fd0bd' : '#0b6b5f'
    map.addSource('areas', { type: 'geojson', data: EMPTY, maxzoom: 12 })
    map.addSource('unmatched', { type: 'geojson', data: EMPTY, maxzoom: 14, buffer: 32 })
    map.addSource('buildings', { type: 'geojson', data: EMPTY, maxzoom: 16 })
    map.addSource('marks', { type: 'geojson', data: EMPTY, maxzoom: 14 })
    map.addSource('locate-ring', { type: 'geojson', data: EMPTY })
    map.addSource('facilities', { type: 'geojson', data: EMPTY })
    sentUnmatched = null
    sentBuildings = null
    desiredK = null
    desiredBucket = null
    desiredResult = null
    unmatchedDirty = false
    buildingsDirty = false
    cells = { home: null, level: -1, result: null, shown: [] }
    placed = null
    paints = `${theme}/${st.look}/${st.flip ? 1 : 0}`
    packPalette(st.look, st.flip, theme, paletteUniform, ringUniform)
    marksKey = ''
    labelItems = []
    addFacilityIcons()
    map.addSource('transit', { type: 'geojson', data: transit })
    map.addLayer({ id: 'areas', source: 'areas', type: 'fill', paint: { 'fill-color': dualBucketPaint(st.look, st.flip, theme, 'rgba(0,0,0,0)', 'rgba(0,0,0,0)'), 'fill-opacity': areasFillOpacity(st.every) } })
    map.addLayer({ id: 'areas-outline', source: 'areas', type: 'line', minzoom: 12, paint: { 'line-color': c.text, 'line-width': 0.75, 'line-opacity': areasOutlineOpacity() } })
    map.addLayer({ id: 'transit', source: 'transit', type: 'line', filter: ['in', ['geometry-type'], ['literal', ['LineString', 'MultiLineString']]], paint: { 'line-color': ['get', 'c'], 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 1, 15, 3], 'line-opacity': ['interpolate', ['linear'], ['zoom'], 11, 0.45, 13, 0.75] } })
    map.addLayer(createHomesPointLayer())
    addSurroundings()
    map.addLayer({ id: 'buildings', source: 'buildings', type: 'fill-extrusion', minzoom: BUILDING_MIN, paint: { 'fill-extrusion-color': dualBucketPaint(st.look, st.flip, theme, c.none, c.block), 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-base': ['get', 'f'] } })
    map.addLayer({ id: 'unmatched', source: 'unmatched', type: 'circle', minzoom: POINT_MAX, paint: { 'circle-color': dualBucketPaint(st.look, st.flip, theme, c.none, 'rgba(0,0,0,0)'), 'circle-radius': 7.5, 'circle-stroke-opacity': visible(1), 'circle-stroke-color': c.ring, 'circle-stroke-width': 1.5 } })
    map.addLayer({ id: 'marks', source: 'marks', type: 'circle', paint: { 'circle-radius': ['case', ['get', 'main'], 13, 10], 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': c.mark, 'circle-stroke-width': ['case', ['get', 'main'], 3, 2] } })
    map.addLayer({ id: 'locate-ring-fill', source: 'locate-ring', type: 'fill', paint: { 'fill-color': accent, 'fill-opacity': 0.06 } })
    map.addLayer({ id: 'locate-ring-line', source: 'locate-ring', type: 'line', paint: { 'line-color': accent, 'line-width': 2, 'line-opacity': 0.75, 'line-dasharray': [4, 3] } })
    map.addLayer({
      id: 'facilities',
      source: 'facilities',
      type: 'symbol',
      layout: {
        'icon-image': ['concat', 'fac-', ['get', 'kind']],
        'icon-allow-overlap': true,
        'icon-ignore-placement': true,
        'icon-size': ['interpolate', ['linear'], ['zoom'], 11, 0.72, 14, 0.95, 16, 1.1],
      },
    })
    if (!fonts) return
    const text = (id: string, source: string, layout: gl.SymbolLayerSpecification['layout'], more: Partial<gl.SymbolLayerSpecification>, colour: string = c.text) =>
      map.addLayer({ id, source, type: 'symbol', layout: { 'text-font': FONT, 'text-size': 11, ...layout }, paint: { 'text-color': colour, 'text-halo-color': c.halo, 'text-halo-width': 1.5 }, ...more } as gl.LayerSpecification)
    text('stations', 'transit', { 'text-field': ['get', 'n'] }, { minzoom: 11.6, filter: ['==', ['geometry-type'], 'Point'] })
    if (basemap) text('places', 'base', { 'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name']], 'text-font': BOLD, 'text-size': 12, 'text-padding': 14 }, { 'source-layer': 'places', maxzoom: 13, filter: ['all', ['within', AROUND], ['in', ['get', 'kind'], ['literal', ['locality', 'neighbourhood', 'macrohood']]]] }, c.strong)
  }

  /** Every other building, in one quiet colour. It waits until the homes' own buildings are known, to leave those out. */
  function addSurroundings() {
    if (!basemap || map.getLayer('surroundings') || (!footprints && loader.has('home_footprints'))) return
    const own = [...new Set((footprints ?? []).map((s) => s.b))]
    const others: gl.ExpressionSpecification = own.length ? ['match', ['id'], own, false, true] as unknown as gl.ExpressionSpecification : ['literal', true]
    map.addLayer({
      id: 'surroundings', source: 'base', 'source-layer': 'buildings', type: 'fill-extrusion', minzoom: SURROUNDINGS_MIN,
      filter: ['all', ['>=', ['coalesce', ['get', 'layer'], 0], 0], others],
      paint: { 'fill-extrusion-color': GROUND[theme].block, 'fill-extrusion-height': ['max', 3, ['coalesce', ['get', 'height'], LOW_RISE_M]], 'fill-extrusion-base': ['coalesce', ['get', 'min_height'], 0] },
    }, map.getLayer('buildings') ? 'buildings' : undefined)
  }

  const step = (s: Shown, v: number) => bucket(s.result!.scale, v)
  const send = (id: string, features: GeoJSON.Feature[]) => {
    ;(map.getSource(id) as gl.GeoJSONSource).setData({ type: 'FeatureCollection', features })
  }
  const matched = new Set<number>()

  function askFootprints() {
    if (footprintsAsked || map.getZoom() < 13.4 || !loader.has('home_footprints')) return
    footprintsAsked = true
    loader.footprints().then((f) => {
      footprints = f.shapes
      matched.clear()
      for (const s of f.shapes) matched.add(s.i)
      app.problem('footprints', null)
      if (ready) addSurroundings()
      placed = null
      drawnKey = ''
      if (current) draw(current, wanted)
    }).catch(() => {
      footprintsAsked = false
      app.problem('footprints', 'Building shapes could not be loaded, so homes are shown as points.')
    })
  }

  let sentUnmatched: Int8Array | null = null
  let sentBuildings: Int8Array | null = null
  let desiredK: Int8Array | null = null
  let desiredBucket: Int8Array | null = null
  let desiredResult: Result | null = null
  let unmatchedDirty = false
  let buildingsDirty = false
  let unmatchedIds: number[] = []
  let matchedIds: number[] = []
  let placed: Data | null = null
  let paints = ''
  let marksKey = ''
  let labelItems: { lon: number; lat: number; text: string }[] = []
  let labelsVisible = false
  let labelled: { result: unknown; bounds: unknown; home: unknown } = { result: null, bounds: null, home: null }

  // Synchronized HiDPI 2D canvas for street-level value labels: zero worker round-trip, priority collision culling.
  const labelCanvas = document.createElement('canvas')
  labelCanvas.className = 'map-labels'
  labelCanvas.setAttribute('aria-hidden', 'true')
  container.append(labelCanvas)
  const labelCtx = labelCanvas.getContext('2d')

  const ARROWS = ['→', '↘', '↓', '↙', '←', '↖', '↑', '↗']

  function roundRectPath(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
    const rad = Math.min(r, w / 2, h / 2)
    ctx.beginPath()
    ctx.moveTo(x + rad, y)
    ctx.lineTo(x + w - rad, y)
    ctx.quadraticCurveTo(x + w, y, x + w, y + rad)
    ctx.lineTo(x + w, y + h - rad)
    ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h)
    ctx.lineTo(x + rad, y + h)
    ctx.quadraticCurveTo(x, y + h, x, y + h - rad)
    ctx.lineTo(x, y + rad)
    ctx.quadraticCurveTo(x, y, x + rad, y)
    ctx.closePath()
  }

  function fitPillText(ctx: CanvasRenderingContext2D, text: string, maxW: number): string {
    if (ctx.measureText(text).width <= maxW) return text
    let s = text
    while (s.length > 4 && ctx.measureText(`${s}…`).width > maxW) s = s.slice(0, -1)
    return `${s}…`
  }

  function drawCalloutPill(
    ctx: CanvasRenderingContext2D,
    cx: number,
    cy: number,
    text: string,
    o: { left: number; top: number; right: number; bottom: number },
    bg: string,
    border: string,
    fg: string,
  ) {
    const padX = 9, h = 24, margin = 8
    const maxTextW = Math.max(80, o.right - o.left - margin * 2 - padX * 2)
    const shownText = fitPillText(ctx, text, maxTextW)
    const w = ctx.measureText(shownText).width + padX * 2
    const bx = Math.max(o.left + margin, Math.min(cx - w / 2, o.right - w - margin))
    const by = Math.max(o.top + margin, Math.min(cy - h / 2, o.bottom - h - margin))
    ctx.save()
    ctx.shadowColor = theme === 'dark' ? 'rgba(0, 0, 0, 0.45)' : 'rgba(18, 28, 24, 0.18)'
    ctx.shadowBlur = 8
    ctx.shadowOffsetY = 2
    roundRectPath(ctx, bx, by, w, h, 12)
    ctx.fillStyle = bg
    ctx.fill()
    ctx.restore()
    roundRectPath(ctx, bx, by, w, h, 12)
    ctx.lineWidth = 1.5
    ctx.strokeStyle = border
    ctx.stroke()
    ctx.fillStyle = fg
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(shownText, bx + w / 2, by + h / 2 + 0.5)
  }

  function pinBox() {
    const o = open(), ch = container.clientHeight
    return phone()
      ? o
      : { left: o.left, right: o.right, top: Math.max(o.top, 60), bottom: Math.min(o.bottom, ch - 60) }
  }

  function drawPinOverlay(ctx: CanvasRenderingContext2D, pin: MapPin) {
    const o = open(), box = pinBox()
    if (box.right - box.left < 24 || box.bottom - box.top < 24) return
    const c = GROUND[theme]
    const accent = theme === 'dark' ? '#6fd0bd' : '#0b6b5f'
    const onAccent = theme === 'dark' ? '#10201c' : '#ffffff'
    const pillBg = theme === 'dark' ? 'rgba(32, 40, 42, 0.94)' : 'rgba(255, 255, 255, 0.96)'
    const p1 = map.project([pin.lon, pin.lat])

    if (pin.from && Number.isFinite(pin.from[0]) && Number.isFinite(pin.from[1])) {
      const p0 = map.project([pin.from[1], pin.from[0]])
      ctx.save()
      ctx.beginPath()
      ctx.rect(o.left, o.top, o.right - o.left, o.bottom - o.top)
      ctx.clip()
      ctx.lineCap = 'round'
      ctx.setLineDash([5, 4])
      ctx.strokeStyle = c.halo
      ctx.lineWidth = 4
      ctx.beginPath()
      ctx.moveTo(p0.x, p0.y)
      ctx.lineTo(p1.x, p1.y)
      ctx.stroke()
      ctx.strokeStyle = accent
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(p0.x, p0.y)
      ctx.lineTo(p1.x, p1.y)
      ctx.stroke()
      ctx.setLineDash([])
      ctx.beginPath()
      ctx.arc(p0.x, p0.y, 4.5, 0, Math.PI * 2)
      ctx.fillStyle = c.halo
      ctx.fill()
      ctx.lineWidth = 2
      ctx.strokeStyle = accent
      ctx.stroke()
      ctx.restore()
    }

    const inPad = 14
    const inside = p1.x >= box.left + inPad && p1.x <= box.right - inPad && p1.y >= box.top + inPad && p1.y <= box.bottom - inPad
    const caption = pin.detail ? `${pin.label} · ${pin.detail}` : pin.label
    ctx.font = "600 12px 'Noto Sans', system-ui, -apple-system, sans-serif"

    if (inside) {
      const x = p1.x, y = p1.y
      ctx.save()
      ctx.beginPath()
      ctx.ellipse(x, y + 1, 5.5, 2.2, 0, 0, Math.PI * 2)
      ctx.fillStyle = theme === 'dark' ? 'rgba(0, 0, 0, 0.45)' : 'rgba(18, 28, 24, 0.24)'
      ctx.fill()
      ctx.beginPath()
      ctx.moveTo(x, y)
      ctx.bezierCurveTo(x - 2, y - 6, x - 9.5, y - 12, x - 9.5, y - 20)
      ctx.arc(x, y - 20, 9.5, Math.PI, 0, false)
      ctx.bezierCurveTo(x + 9.5, y - 12, x + 2, y - 6, x, y)
      ctx.closePath()
      ctx.lineWidth = 3.5
      ctx.lineJoin = 'round'
      ctx.strokeStyle = c.halo
      ctx.stroke()
      ctx.fillStyle = accent
      ctx.fill()
      ctx.beginPath()
      ctx.arc(x, y - 20, 3.3, 0, Math.PI * 2)
      ctx.fillStyle = onAccent
      ctx.fill()
      ctx.restore()

      const pillY = y - 46 >= box.top + 20 ? y - 46 : y + 18
      drawCalloutPill(ctx, x, pillY, caption, box, pillBg, accent, c.strong)
    } else {
      const refX = (box.left + box.right) / 2, refY = (box.top + box.bottom) / 2
      const dx = p1.x - refX, dy = p1.y - refY
      const angle = Math.atan2(dy, dx)
      const arrow = ARROWS[((Math.round(angle / (Math.PI / 4)) % 8) + 8) % 8]
      const edgePad = 16
      const halfW = Math.max(1, (box.right - box.left) / 2 - edgePad)
      const halfH = Math.max(1, (box.bottom - box.top) / 2 - edgePad)
      const tX = dx !== 0 ? Math.abs(halfW / dx) : Infinity
      const tY = dy !== 0 ? Math.abs(halfH / dy) : Infinity
      const t = Math.min(tX, tY, 1)
      drawCalloutPill(ctx, refX + dx * t, refY + dy * t, `${arrow} ${caption}`, box, pillBg, accent, c.strong)
    }
  }

  function renderLabels() {
    if (!labelCtx) return
    const z = map.getZoom()
    const showLabels = z >= LABEL_MIN && labelItems.length > 0
    const showPin = activePin != null
    if (!showLabels && !showPin) {
      if (labelsVisible) { labelCtx.clearRect(0, 0, labelCanvas.width, labelCanvas.height); labelsVisible = false }
      return
    }
    const cw = container.clientWidth, ch = container.clientHeight
    if (!cw || !ch) return
    const dpr = map.getPixelRatio()
    const pw = Math.round(cw * dpr), ph = Math.round(ch * dpr)
    if (labelCanvas.width !== pw || labelCanvas.height !== ph) { labelCanvas.width = pw; labelCanvas.height = ph }
    labelCtx.setTransform(dpr, 0, 0, dpr, 0, 0)
    labelCtx.clearRect(0, 0, cw, ch)
    if (showLabels) {
      const c = GROUND[theme], o = open(), pad = 10
      labelCtx.font = "600 12px 'Noto Sans', system-ui, -apple-system, sans-serif"
      labelCtx.textAlign = 'center'
      labelCtx.textBaseline = 'middle'
      labelCtx.lineWidth = 3.5
      labelCtx.lineJoin = 'round'
      labelCtx.strokeStyle = c.halo
      labelCtx.fillStyle = c.strong
      const boxes: [number, number, number, number][] = []
      for (let k = 0; k < labelItems.length; k++) {
        const it = labelItems[k]
        const p = map.project([it.lon, it.lat])
        const tw = labelCtx.measureText(it.text).width + pad * 2, th = 14 + pad * 2
        const x0 = p.x - tw / 2, x1 = p.x + tw / 2, y0 = p.y - th / 2, y1 = p.y + th / 2
        if (x0 < o.left || x1 > o.right || y0 < o.top || y1 > o.bottom) continue
        let clash = false
        for (let b = 0; b < boxes.length; b++) {
          const bx = boxes[b]
          if (x0 < bx[2] && x1 > bx[0] && y0 < bx[3] && y1 > bx[1]) { clash = true; break }
        }
        if (clash) continue
        boxes.push([x0, y0, x1, y1])
        labelCtx.strokeText(it.text, p.x, p.y)
        labelCtx.fillText(it.text, p.x, p.y)
      }
    }
    if (activePin) drawPinOverlay(labelCtx, activePin)
    labelsVisible = true
  }

  function setPin(pin: MapPin | null, frame = false) {
    if (pin && (!Number.isFinite(pin.lat) || !Number.isFinite(pin.lon))) pin = null
    activePin = pin
    pinHome = app.shown.get().home
    if (pin) labelCanvas.dataset.pin = pin.label
    else delete labelCanvas.dataset.pin
    if (pin && frame && ready && container.clientWidth) {
      const box = pinBox(), openW = box.right - box.left, openH = box.bottom - box.top
      if (openW >= 40 && openH >= 40) {
        const lons = [pin.lon], lats = [pin.lat]
        if (pin.from && Number.isFinite(pin.from[0]) && Number.isFinite(pin.from[1])) {
          lats.push(pin.from[0])
          lons.push(pin.from[1])
        }
        const rightOpen = container.clientWidth - box.right
        const chromeY = phone() ? 0 : 60
        const padX = Math.min(phone() ? 36 : 72, Math.floor(openW * 0.2))
        const padY = Math.min(phone() ? 40 : 64, Math.floor(openH * 0.2))
        island = false
        target = null
        map.fitBounds(
          [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
          {
            padding: { top: chromeY + padY + 24, bottom: chromeY + padY, left: padX, right: rightOpen + padX },
            maxZoom: 16.5,
            linear: true,
            duration: calm.matches ? 0 : 450,
          },
        )
      }
    }
    renderLabels()
  }

  const unmatchedRef = { source: 'unmatched', id: 0 }
  const bldgRef = { source: 'buildings', id: 0 }

  function syncPalette(shown: Shown) {
    const key = `${theme}/${shown.state.look}/${shown.state.flip ? 1 : 0}`
    if (key === paints) return
    paints = key
    const c = GROUND[theme]
    packPalette(shown.state.look, shown.state.flip, theme, paletteUniform, ringUniform)
    map.setPaintProperty('areas', 'fill-color', dualBucketPaint(shown.state.look, shown.state.flip, theme, 'rgba(0,0,0,0)', 'rgba(0,0,0,0)'))
    map.setPaintProperty('unmatched', 'circle-color', dualBucketPaint(shown.state.look, shown.state.flip, theme, c.none, 'rgba(0,0,0,0)'))
    map.setPaintProperty('buildings', 'fill-extrusion-color', dualBucketPaint(shown.state.look, shown.state.flip, theme, c.none, c.block))
  }

  /** Only what is visible at this zoom is updated, so an action costs one map update. */
  function draw(shown: Shown, sequence: number) {
    current = shown
    wanted = sequence
    if (shown.home !== pinHome) {
      pinHome = shown.home
      if (activePin) {
        activePin = null
        delete labelCanvas.dataset.pin
        renderLabels()
      }
    }
    if (!ready || !shown.result || !shown.data) return
    if (shown.theme !== theme) {
      theme = shown.theme
      restyle()
      return
    }
    if (locateRing && (shown.home == null || (locateHome != null && shown.home !== locateHome))) {
      locateRing = null
      locateHome = null
      syncFacilities()
    }
    const r = shown.result, z = map.getZoom(), mode = modeAt(z, shown)
    let sent = false
    if (mode !== drawnKey || last.result !== r || last.every !== shown.state.every) {
      drawnKey = mode
      if (last.every !== shown.state.every) {
        map.setPaintProperty('areas', 'fill-opacity', areasFillOpacity(shown.state.every))
      }
      last = { result: r, every: shown.state.every }
      syncPalette(shown)
      colourAreas(shown, shown.data, areaHexZoomFor(z, shown.state.every))
      if (!mode.startsWith('areas')) colourHomes(shown, shown.data, z)
      sent = true
    }
    if (z >= LABEL_MIN && (labelled.result !== r || labelled.bounds !== shown.bounds || labelled.home !== shown.home)) {
      labelled = { result: r, bounds: shown.bounds, home: shown.home }
      label(shown, shown.data)
    }
    if (sent) app.counters.mapUpdates++
    marks()
    syncHexDataset()
    map.triggerRepaint()
  }
  const modeAt = (z: number, s: Shown) => (areasAreInteractive(z, s.state.every) ? `areas/${Math.round(z)}` : 'homes')
  let last: { result: unknown; every: boolean } = { result: null, every: app.shown.get().state.every }

  let cells: { home: unknown; level: number; result: unknown; shown: (Area | null)[] } = { home: null, level: -1, result: null, shown: [] }
  function colourAreas(shown: Shown, data: Data, z: number) {
    const level = Math.max(9, Math.min(12, Math.round(z)))
    if (cells.home === data.homes && cells.level === level && cells.result === shown.result) return
    const now = areas(data, shown.result!, level)
    if (cells.home !== data.homes || cells.level !== level) {
      map.removeFeatureState({ source: 'areas' })
      send('areas', grid(data, level).map((c, id) => ({ type: 'Feature', id, geometry: { type: 'Polygon', coordinates: [c.ring] }, properties: {} })))
    }
    cells = { home: data.homes, level, result: shown.result, shown: now }
    const total = shown.result!.scale.steps.length + 1, isChange = shown.state.measure === 'chg'
    now.forEach((a, id) => map.setFeatureState({ source: 'areas', id }, { k: a ? slotOf(step(shown, a.value), total, isChange) : HIDDEN, thin: a != null && a.count < 3 }))
  }

  function colourHomes(shown: Shown, data: Data, z: number) {
    const r = shown.result!, h = data.homes, n = h.id.length
    if (placed !== data && placed?.homes !== h) {
      placed = data
      sentUnmatched = new Int8Array(n).fill(HIDDEN)
      sentBuildings = new Int8Array(n).fill(HIDDEN)
      desiredK = new Int8Array(n).fill(HIDDEN)
      desiredBucket = new Int8Array(n).fill(HIDDEN)
      desiredResult = null
      locatedIds = []
      unmatchedIds = []
      matchedIds = []
      const unmatchedPoints: GeoJSON.Feature[] = []
      for (let i = 0; i < n; i++) {
        if (h.loc[i] === 2) continue
        locatedIds.push(i)
        if (matched.has(i)) matchedIds.push(i)
        else {
          unmatchedIds.push(i)
          unmatchedPoints.push({ type: 'Feature', id: i, geometry: { type: 'Point', coordinates: [h.lon[i], h.lat[i]] }, properties: {} })
        }
      }
      pointCoords = new Float32Array(locatedIds.length * 2)
      pointSlots = new Int8Array(locatedIds.length).fill(HIDDEN)
      for (let k = 0; k < locatedIds.length; k++) {
        const i = locatedIds[k]
        const mc = gl.MercatorCoordinate.fromLngLat([h.lon[i], h.lat[i]])
        pointCoords[k * 2] = mc.x
        pointCoords[k * 2 + 1] = mc.y
      }
      coordsDirty = true
      slotsDirty = true
      map.removeFeatureState({ source: 'unmatched' })
      map.removeFeatureState({ source: 'buildings' })
      send('unmatched', unmatchedPoints)
      if (footprints) send('buildings', footprints.map((s) => ({ type: 'Feature', id: s.i, geometry: { type: 'Polygon', coordinates: [outlineOf(s)] }, properties: { h: s.h, f: s.f ?? 0 } })))
    }
    if (desiredResult !== r) {
      const steps = r.scale.steps, sLen = steps.length, total = sLen + 1, isChange = shown.state.measure === 'chg'
      const slotLut = Int8Array.from({ length: total }, (_, b) => slotOf(b, total, isChange))
      const loc = h.loc, shownArr = r.shown, blankArr = r.blank, vals = r.values, dk = desiredK!, db = desiredBucket!, ps = pointSlots!
      for (let idx = 0; idx < locatedIds.length; idx++) {
        const i = locatedIds[idx]
        if (loc[i] === 2) { dk[i] = HIDDEN; db[i] = HIDDEN; ps[idx] = HIDDEN; continue }
        if (shownArr[i]) {
          const v = vals[i]!
          let b = 0
          while (b < sLen && v >= steps[b]) b++
          db[i] = b
          const sl = slotLut[b]
          dk[i] = sl
          ps[idx] = sl
        } else {
          const v = blankArr[i] ? BLANK : HIDDEN
          db[i] = v
          dk[i] = v
          ps[idx] = v
        }
      }
      slotsDirty = true
      slotGen++
      desiredResult = r
      unmatchedDirty = true
      buildingsDirty = true
    }
    syncStreetLayers(data, z, shown.bounds)
  }

  /** Syncs street-level layers (`buildings` & `unmatched`) inside the visible viewport; never touches them below `BUILDING_MIN`. */
  function syncStreetLayers(data: Data, z: number, bounds: Shown['bounds']) {
    if (!desiredK || !sentUnmatched || !sentBuildings) return
    if (z < BUILDING_MIN) return
    const h = data.homes, dk = desiredK, su = sentUnmatched, sb = sentBuildings
    let w: number, e: number, s: number, no: number
    if (bounds) {
      const padLon = Math.max(0.002, (bounds.e - bounds.w) * 0.2), padLat = Math.max(0.002, (bounds.n - bounds.s) * 0.2)
      w = bounds.w - padLon; e = bounds.e + padLon; s = bounds.s - padLat; no = bounds.n + padLat
    } else {
      const mb = map.getBounds()
      const padLon = Math.max(0.002, (mb.getEast() - mb.getWest()) * 0.2), padLat = Math.max(0.002, (mb.getNorth() - mb.getSouth()) * 0.2)
      w = mb.getWest() - padLon; e = mb.getEast() + padLon; s = mb.getSouth() - padLat; no = mb.getNorth() + padLat
    }
    const lon = h.lon, lat = h.lat

    if (z >= POINT_MAX && unmatchedDirty) {
      let anyLeft = false
      for (let m = 0; m < unmatchedIds.length; m++) {
        const i = unmatchedIds[m], k = dk[i]
        if (k === su[i]) continue
        if (lon[i] < w || lon[i] > e || lat[i] < s || lat[i] > no) { anyLeft = true; continue }
        su[i] = k
        unmatchedRef.id = i
        map.setFeatureState(unmatchedRef, kState(k))
      }
      unmatchedDirty = anyLeft
    }

    if (footprints && buildingsDirty) {
      let anyLeft = false
      for (let m = 0; m < matchedIds.length; m++) {
        const i = matchedIds[m], k = dk[i]
        if (k === sb[i]) continue
        if (lon[i] < w || lon[i] > e || lat[i] < s || lat[i] > no) { anyLeft = true; continue }
        sb[i] = k
        bldgRef.id = i
        map.setFeatureState(bldgRef, kState(k))
      }
      buildingsDirty = anyLeft
    }
  }

  function label(shown: Shown, data: Data) {
    const r = shown.result!, h = data.homes, b = shown.bounds
    const checkThin = needsSample(shown.state.measure)
    const c = map.getCenter(), clat = c.lat, clon = c.lng
    const maxLabels = phone() ? 45 : 90
    const picked: { i: number; thin: number; d2: number }[] = []
    for (let i = 0; i < r.values.length; i++) {
      if (!r.shown[i] || h.loc[i] === 2) continue
      if (b && (h.lon[i] < b.w || h.lon[i] > b.e || h.lat[i] < b.s || h.lat[i] > b.n)) continue
      const dy = h.lat[i] - clat, dx = h.lon[i] - clon
      picked.push({ i, thin: i === shown.home ? -1 : checkThin && (r.samples[i] ?? 0) < THIN ? 1 : 0, d2: dx * dx + dy * dy })
    }
    picked.sort((a, d) => a.thin - d.thin || a.d2 - d.d2)
    if (picked.length > maxLabels) picked.length = maxLabels
    labelItems = picked.map(({ i }) => ({
      lon: h.lon[i], lat: h.lat[i], text: formatValue(shown.state.measure, r.values[i]),
    }))
  }

  function marks() {
    const s = current
    if (!s?.data) return
    const nextKey = `${s.home ?? ''}|${hovered ?? ''}|${s.compare.join(',')}`
    if (nextKey === marksKey) return
    marksKey = nextKey
    const ids = new Map<number, boolean>()
    for (const i of s.compare) ids.set(i, false)
    if (hovered != null) ids.set(hovered, false)
    if (s.home != null) ids.set(s.home, true)
    const h = s.data.homes
    ;(map.getSource('marks') as gl.GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: [...ids].filter(([i]) => h.loc[i] !== 2).map(([i, main]) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [h.lon[i], h.lat[i]] }, properties: { main } })),
    })
  }

  function whenStyled(then: () => void) {
    // A style event can fire before our layers exist, so look for the layer itself.
    const check = () => {
      if (!map.getLayer('ground')) return
      map.off('styledata', check)
      then()
    }
    map.on('styledata', check)
    check()
  }
  function restyle() {
    ready = false
    drawnKey = ''
    map.setStyle(baseStyle(theme), { diff: false })
    whenStyled(begin)
  }
  function begin() {
    addData()
    ready = true
    last = { result: null, every: !app.shown.get().state.every }
    labelled = { result: null, bounds: null, home: null }
    syncFacilities()
    draw(app.shown.get(), app.sequence())
  }
  const report = () => {
    if (adjusting || !container.clientWidth) return
    const c = map.getCenter(), o = open()
    // "In view" means the uncovered part of the map.
    const corners = [[o.left, o.top], [o.right, o.top], [o.left, o.bottom], [o.right, o.bottom]].map(([x, y]) => map.unproject([x, y]))
    const lat = corners.map((k) => k.lat), lon = corners.map((k) => k.lng)
    app.moved(island ? HOME_VIEW : { lat: c.lat, lon: c.lng, zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() },
      { w: Math.min(...lon), e: Math.max(...lon), s: Math.min(...lat), n: Math.max(...lat) })
  }

  whenStyled(() => {
    begin()
    app.mapStatus('ready')
    report()
    askFootprints()
  })
  if (loader.has('transit')) loader.transit().then((t) => {
    transit = t
    const source = map.getSource('transit') as gl.GeoJSONSource | undefined
    source?.setData(t)
  }).catch(() => app.problem('transit', 'Train lines could not be loaded.'))
  map.on('error', (e) => {
    const id = (e as unknown as { sourceId?: string }).sourceId
    if (id === 'base') app.problem('basemap', 'The background map could not be loaded. Homes and prices are unaffected.')
    else console.warn('map:', e.error?.message)
  })
  map.on('webglcontextlost', () => {
    layerReady = false
    renderedGen = -1
  })
  map.on('webglcontextrestored', () => {
    restyle()
  })
  map.on('zoom', () => {
    askFootprints()
    if (!current || !ready || !current.data) return
    const z = map.getZoom(), mode = modeAt(z, current)
    if (mode !== drawnKey) draw(current, wanted)
    else {
      if (!mode.startsWith('areas') && (unmatchedDirty || buildingsDirty)) syncStreetLayers(current.data, z, null)
      syncHexDataset()
    }
  })
  map.on('moveend', () => {
    if (!adjusting && container.clientWidth) target = null
    if (ready && current?.data && !modeAt(map.getZoom(), current).startsWith('areas') && (unmatchedDirty || buildingsDirty))
      syncStreetLayers(current.data, map.getZoom(), null)
    report()
  })
  // The latest state is on screen once a frame is drawn with our sources up to date.
  map.on('render', () => {
    renderLabels()
    if (!ready || settled === wanted || !current?.result || !['areas', 'unmatched', 'buildings'].every((id) => map.isSourceLoaded(id))) return
    const z = map.getZoom(), pointsActive = z < POINT_MAX && (current.state.every || z >= AREA_MAX) && locatedIds.length > 0
    if (pointsActive && layerReady && renderedGen !== slotGen) return
    if (settled < 0) performance.mark('map-shown')
    settled = wanted
  })

  const tip = document.createElement('div')
  tip.className = 'map-tip'
  tip.setAttribute('role', 'status')
  tip.setAttribute('aria-live', 'polite')
  tip.hidden = true
  container.append(tip)
  const say = (point: gl.Point, title: string, detail = '') => {
    const a = document.createElement('b')
    a.textContent = title
    if (detail) {
      const b = document.createElement('span')
      b.textContent = detail
      tip.replaceChildren(a, b)
    } else {
      tip.replaceChildren(a)
    }
    tip.hidden = false
    const o = open(), pad = 8
    const w = tip.offsetWidth || 220, h = tip.offsetHeight || 48
    let tx = point.x + 14
    if (tx + w > o.right - pad) tx = point.x - w - 14
    tx = Math.max(o.left + pad, Math.min(tx, o.right - w - pad))
    const ty = Math.max(o.top + pad, Math.min(point.y - 12, o.bottom - h - pad))
    tip.style.transform = `translate(${Math.round(tx)}px, ${Math.round(ty)}px)`
  }

  const STREET_PICK = ['buildings', 'unmatched']
  const pickPoint = (p: gl.Point): number | null => {
    if (!current?.data || !desiredK) return null
    const z = map.getZoom()
    if (z >= POINT_MAX || (z < AREA_MAX && !current.state.every)) return null
    const hitR = Math.max(8, radiusPx(z) + 5)
    const c1 = map.unproject([p.x - hitR, p.y - hitR]), c2 = map.unproject([p.x + hitR, p.y - hitR])
    const c3 = map.unproject([p.x - hitR, p.y + hitR]), c4 = map.unproject([p.x + hitR, p.y + hitR])
    const minLon = Math.min(c1.lng, c2.lng, c3.lng, c4.lng), maxLon = Math.max(c1.lng, c2.lng, c3.lng, c4.lng)
    const minLat = Math.min(c1.lat, c2.lat, c3.lat, c4.lat), maxLat = Math.max(c1.lat, c2.lat, c3.lat, c4.lat)
    const { lon, lat } = current.data.homes
    let best = -1, bestD2 = hitR * hitR
    for (let k = 0; k < locatedIds.length; k++) {
      const i = locatedIds[k]
      if (desiredK[i] <= HIDDEN) continue
      const x = lon[i], y = lat[i]
      if (x < minLon || x > maxLon || y < minLat || y > maxLat) continue
      const proj = map.project([x, y])
      const d2 = (proj.x - p.x) ** 2 + (proj.y - p.y) ** 2
      if (d2 <= bestD2) { bestD2 = d2; best = i }
    }
    return best >= 0 ? best : null
  }
  const under = (p: gl.Point) => {
    const live = STREET_PICK.filter((l) => map.getLayer(l))
    if (live.length) {
      const near: [gl.PointLike, gl.PointLike] = [[p.x - 4, p.y - 4], [p.x + 4, p.y + 4]]
      const on = (g: gl.MapGeoJSONFeature) => ((g.state.k as number | undefined) ?? HIDDEN) > HIDDEN
      const f = map.queryRenderedFeatures(p, { layers: live }).find(on) ?? map.queryRenderedFeatures(near, { layers: live }).find(on)
      if (f) return f.id as number
    }
    return pickPoint(p)
  }
  const facilityUnder = (p: gl.Point) => {
    if (!map.getLayer('facilities')) return null
    const near: [gl.PointLike, gl.PointLike] = [[p.x - 4, p.y - 4], [p.x + 4, p.y + 4]]
    const f = map.queryRenderedFeatures(p, { layers: ['facilities'] })[0]
      ?? map.queryRenderedFeatures(near, { layers: ['facilities'] })[0]
    if (!f?.properties) return null
    const kind = f.properties.kind as FacilityKind | undefined
    const name = String(f.properties.name ?? '')
    const detail = String(f.properties.detail ?? '')
    return kind && name ? { kind, name, detail } : null
  }
  const areaId = (p: gl.Point) => {
    if (!current || !areasAreInteractive(map.getZoom(), current.state.every)) return undefined
    return map.getLayer('areas') ? (map.queryRenderedFeatures(p, { layers: ['areas'] })[0]?.id as number | undefined) : undefined
  }
  const sayArea = (p: gl.Point, a: Area, more = '') => {
    const { count: n, hdb } = a
    say(p, `${formatValue(current!.state.measure, a.value)} median`, `${n} ${n === 1 ? 'home' : 'homes'}: ${hdb} HDB, ${n - hdb} private${n < 3 ? '. Few homes' : ''}${more}`)
  }
  const homeTipDetail = (s: Shown, i: number) => {
    const r = s.result!, v = r.values[i]
    if (v == null) return 'No data for this measure'
    const base = `${formatValue(s.state.measure, v)}${TIP_UNIT[s.state.measure]}`
    return isThin(r, i) ? `${base} · few ${s.state.ctx === 'rent' ? 'rentals' : 'sales'}` : base
  }
  map.on('mousemove', (e) => {
    if (e.originalEvent.buttons || !ready || !current?.data || !current.result || map.isMoving()) return
    const fac = facilityUnder(e.point)
    if (fac) {
      map.getCanvas().style.cursor = 'pointer'
      if (app.hover.get() !== null) app.hover.set(null)
      say(e.point, facilityTipText(fac.kind, fac.name, fac.detail))
      return
    }
    const i = under(e.point), id = i == null ? areaId(e.point) : undefined, cell = id == null ? null : cells.shown[id]
    map.getCanvas().style.cursor = i != null || cell ? 'pointer' : ''
    if (i !== app.hover.get()) app.hover.set(i)
    if (i != null) say(e.point, current.data.homes.name[i], homeTipDetail(current, i))
    else if (cell) sayArea(e.point, cell)
    else tip.hidden = true
  })
  const leave = () => { tip.hidden = true; described = null; app.hover.set(null) }
  map.on('mouseout', leave)
  map.on('movestart', leave)
  /** Without a hovering pointer, the first press describes an area and the second goes there. */
  let described: number | null = null
  const press = (p: gl.Point, hover: boolean) => {
    if (!ready || !current?.data) return
    const fac = facilityUnder(p)
    if (fac) return say(p, facilityTipText(fac.kind, fac.name, fac.detail))
    const i = under(p)
    if (i != null) return app.update({ home: current.data.homes.id[i] }, 'push')
    const id = areaId(p), cell = id == null ? null : cells.shown[id]
    if (id == null || !cell) return leave()
    if (!hover && described !== id) {
      described = id
      return sayArea(p, cell, '. Again to zoom in.')
    }
    island = false
    map.easeTo({ center: map.unproject(p), zoom: 13, duration: calm.matches ? 0 : 500 })
  }
  map.on('click', (e) => press(e.point, matchMedia('(hover: hover)').matches))
  map.getCanvas().addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return
    const o = open()
    press(new gl.Point((o.left + o.right) / 2, (o.top + o.bottom) / 2), false)
  })

  return {
    draw,
    setHover: (i) => {
      hovered = i
      if (ready) marks()
    },
    setPin,
    setFacilities: (items) => {
      globalFacilities = items
      syncFacilities()
    },
    setLocate: (ring) => {
      const sameRing = ring != null && locateRing != null
        && ring.lat === locateRing.lat && ring.lon === locateRing.lon && ring.radiusM === locateRing.radiusM
      locateRing = ring
      locateHome = ring ? (current?.home ?? app.shown.get().home) : null
      syncFacilities()
      if (ring && !sameRing && container.clientWidth) {
        island = false
        target = null
        // `map.setPadding(covered())` already insets the left/top/bottom panels; add only extra margin + right detail panel.
        const right = container.clientWidth > 1180 && app.shown.get().home != null ? 360 : 0
        const pad = phone() ? 24 : 36
        map.fitBounds(circleBounds(ring.lat, ring.lon, ring.radiusM), {
          padding: { top: pad, bottom: pad, left: pad, right: right + pad },
          pitch: 0,
          bearing: 0,
          maxZoom: 15.2,
          duration: calm.matches ? 0 : 600,
        })
      }
    },
    goTo,
    fit,
    settledAt: () => (map.isMoving() || !ready ? -1 : settled),
    drawn: () => {
      if (!ready) return []
      const seen = new Map<number, { home: number; bucket: number; shape: 'point' | 'building' }>()
      for (const f of map.queryRenderedFeatures({ layers: STREET_PICK })) {
        if (((f.state.k as number | undefined) ?? HIDDEN) >= 0) {
          const id = f.id as number
          const b = desiredBucket ? desiredBucket[id] : (f.state.k as number)
          seen.set(id, { home: id, bucket: b >= 0 ? b : (f.state.k as number), shape: f.layer.id === 'buildings' ? 'building' : 'point' })
        }
      }
      const z = map.getZoom()
      if (layerReady && map.getLayer('homes') != null && renderedGen === slotGen && z < POINT_MAX && current?.data && desiredBucket && (current.state.every || z >= AREA_MAX)) {
        const mb = map.getBounds(), w = mb.getWest(), e = mb.getEast(), s = mb.getSouth(), no = mb.getNorth()
        const { lon, lat } = current.data.homes
        for (let k = 0; k < locatedIds.length; k++) {
          const i = locatedIds[k], b = desiredBucket[i]
          if (b < 0 || seen.has(i)) continue
          if (lon[i] >= w && lon[i] <= e && lat[i] >= s && lat[i] <= no) seen.set(i, { home: i, bucket: b, shape: 'point' })
        }
      }
      return [...seen.values()]
    },
    areasDrawn: () => {
      const s = current
      if (!ready || !s || !areasAreInteractive(map.getZoom(), s.state.every)) return []
      const ids = new Set(map.queryRenderedFeatures({ layers: ['areas'] }).map((f) => f.id as number))
      return [...ids].flatMap((id) => {
        const a = cells.shown[id]
        return a ? [{ value: formatValue(s.state.measure, a.value), count: a.count, bucket: step(s, a.value) }] : []
      })
    },
    background: () => map.areTilesLoaded(),
    surroundings: () => (ready && map.getLayer('surroundings') ? new Set(map.queryRenderedFeatures({ layers: ['surroundings'] }).map((f) => f.id)).size : 0),
    size: () => { const b = map.getCanvas().getBoundingClientRect(); return [Math.round(b.width), Math.round(b.height)] },
    renderer: () => {
      const ctx = map.getCanvas().getContext('webgl2')
      const ext = ctx?.getExtension('WEBGL_debug_renderer_info')
      return ctx && ext ? String(ctx.getParameter(ext.UNMASKED_RENDERER_WEBGL)) : 'unknown'
    },
    destroy: () => { labelCanvas.remove(); map.remove() },
  }
}
