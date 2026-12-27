import type { HomeIndex } from './types'

const SHORT: Record<string, string> = {
  AVENUE: 'AVE', STREET: 'ST', ROAD: 'RD', DRIVE: 'DR', CRESCENT: 'CRES', CENTRAL: 'CTRL', CENTRE: 'CTR', CENTER: 'CTR', CLOSE: 'CL',
  NORTH: 'NTH', SOUTH: 'STH', UPPER: 'UPP', LORONG: 'LOR', JALAN: 'JLN', BUKIT: 'BT', TERRACE: 'TER', PLACE: 'PL', GARDENS: 'GDNS',
  GARDEN: 'GDN', HEIGHTS: 'HTS', PARK: 'PK', TANJONG: 'TG', KAMPONG: 'KG', KAMPUNG: 'KG', COMMONWEALTH: 'CWEALTH', SAINT: 'ST', MOUNT: 'MT', SQUARE: 'SQ',
}
const DISTRICT_NAMES: Record<string, string> = {
  D01: 'Raffles Place, Marina', D02: 'Tanjong Pagar, Anson', D03: 'Queenstown, Tiong Bahru', D04: 'Telok Blangah, Harbourfront',
  D05: 'Pasir Panjang, Clementi', D06: 'City Hall, Clarke Quay', D07: 'Bugis, Beach Road', D08: 'Little India, Farrer Park',
  D09: 'Orchard, River Valley', D10: 'Bukit Timah, Holland', D11: 'Novena, Thomson', D12: 'Balestier, Toa Payoh',
  D13: 'MacPherson, Potong Pasir', D14: 'Geylang, Paya Lebar', D15: 'Katong, Marine Parade, East Coast', D16: 'Bedok, Upper East Coast',
  D17: 'Loyang, Changi', D18: 'Tampines, Pasir Ris', D19: 'Serangoon, Hougang, Punggol', D20: 'Bishan, Ang Mo Kio',
  D21: 'Upper Bukit Timah, Clementi Park', D22: 'Jurong, Boon Lay', D23: 'Hillview, Bukit Panjang, Choa Chu Kang', D24: 'Lim Chu Kang, Tengah',
  D25: 'Kranji, Woodlands', D26: 'Upper Thomson, Springleaf', D27: 'Yishun, Sembawang', D28: 'Seletar, Yio Chu Kang',
}
const plain = (s: string) =>
  s.replace(/@/g, ' at ').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toUpperCase().replace(/['’`]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim().replace(/^(BLK|BLOCK) /, '')
const LONG = new Map(Object.entries(SHORT).map(([long, short]) => [short, long]))
const short = (w: string) => SHORT[w] ?? w
/** Every name is kept both abbreviated and in full, so a word matches while it is still being typed. */
const forms = (s: string) => {
  const words = plain(s).split(' ')
  return ` ${words.map(short).join(' ')} \n ${words.map((w, k) => (w === 'ST' && k > 0 && (k === words.length - 1 || /^\d/.test(words[k + 1])) ? 'STREET' : (LONG.get(w) ?? w))).join(' ')} `
}

export interface Hit {
  kind: 'home' | 'station' | 'area'
  index: number
  label: string
  detail: string
  score: number
  view?: { lat: number; lon: number; zoom: number }
}
export type Search = (query: string, limit?: number) => Hit[]

export function areaDisplayName(code: string): string {
  const alias = DISTRICT_NAMES[code]
  return alias ? `${code} (${alias})` : code
}

export function buildSearch(data: HomeIndex): Search {
  const h = data.homes
  const homes = h.name.map((n, i) => forms(n) + (h.alt[i] ? `\n${forms(h.alt[i])}` : ''))
  const homeAreas = h.area.map((a) => (a ? forms(a) : ''))
  const stations = data.stations.map((s) => forms(`${s.name} ${s.codes.join(' ')} MRT LRT STATION`))

  // Build area hits from distinct towns and URA postal districts present in the data.
  const areaBuckets = new Map<string, { sumLat: number; sumLon: number; minLat: number; maxLat: number; minLon: number; maxLon: number; located: number; total: number }>()
  for (let i = 0; i < h.id.length; i++) {
    const a = h.area[i]
    if (!a) continue
    let b = areaBuckets.get(a)
    if (!b) areaBuckets.set(a, (b = { sumLat: 0, sumLon: 0, minLat: Infinity, maxLat: -Infinity, minLon: Infinity, maxLon: -Infinity, located: 0, total: 0 }))
    b.total++
    if (h.loc[i] !== 2) {
      b.located++
      b.sumLat += h.lat[i]
      b.sumLon += h.lon[i]
      if (h.lat[i] < b.minLat) b.minLat = h.lat[i]
      if (h.lat[i] > b.maxLat) b.maxLat = h.lat[i]
      if (h.lon[i] < b.minLon) b.minLon = h.lon[i]
      if (h.lon[i] > b.maxLon) b.maxLon = h.lon[i]
    }
  }
  const areaList = [...areaBuckets.entries()]
    .filter(([, b]) => b.located > 0)
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .map(([name, b]) => {
      const lat = b.sumLat / b.located, lon = b.sumLon / b.located
      const span = Math.max(b.maxLat - b.minLat, b.maxLon - b.minLon)
      const zoom = Number(Math.max(12.6, Math.min(14.4, 14.2 - Math.log2(Math.max(0.008, span / 0.015)))).toFixed(2))
      const alias = DISTRICT_NAMES[name]
      return {
        name,
        text: forms(alias ? `${name} ${alias} DISTRICT` : `${name} TOWN`),
        detail: `${alias ? `${alias} · ` : ''}${b.total} ${b.total === 1 ? 'home' : 'homes'}`,
        view: { lat: Number(lat.toFixed(5)), lon: Number(lon.toFixed(5)), zoom },
      }
    })

  return (query, limit = 8) => {
    const words = plain(query).split(' ').filter(Boolean)
    if (!words.length) return []
    const joined = ` ${words.map(short).join(' ')}`
    const rate = (text: string): number => {
      for (const [k, w] of words.entries()) {
        // A block number must match whole: "10" is not "101", unless it is still being typed.
        const whole = /^\d/.test(w) && k < words.length - 1
        if (!text.includes(whole ? ` ${w} ` : ` ${w}`) && !text.includes(` ${short(w)} `)) return 0
      }
      return text.startsWith(`${joined} `) ? 4 : text.startsWith(joined) ? 3 : text.includes(joined) ? 2 : 1
    }
    const hits: Hit[] = []
    stations.forEach((t, index) => {
      const score = rate(t)
      if (score) hits.push({ kind: 'station', index, label: data.stations[index].name, detail: `Station ${data.stations[index].codes.join(' ')}`, score: score + 0.5 })
    })
    areaList.forEach((a, index) => {
      const score = rate(a.text)
      if (score) hits.push({ kind: 'area', index, label: a.name, detail: a.detail, score: score + 0.25, view: a.view })
    })
    homes.forEach((t, index) => {
      const nameScore = rate(t)
      const areaScore = nameScore ? 0 : homeAreas[index] ? rate(homeAreas[index]) * 0.5 : 0
      const score = nameScore || areaScore
      if (score) hits.push({ kind: 'home', index, label: h.name[index], detail: [h.area[index], h.alt[index]].filter(Boolean).join(', '), score })
    })
    return hits.sort((a, b) => b.score - a.score || a.label.length - b.label.length || (a.label < b.label ? -1 : 1)).slice(0, limit)
  }
}
