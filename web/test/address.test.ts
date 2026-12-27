import { describe, expect, it } from 'vitest'
import { cleanWeights, decode, defaultState, encode, isValidSgCoord, previousWeights } from '../src/core/address'
import type { State } from '../src/core/types'

const full: State = {
  ...defaultState(), ctx: 'rent', measure: 'yld', classes: [0, 1], flat: '4 ROOM', tenure: 'fh', ranges: { rent: [1000, 3000], station: [null, 800], yld: [0.021, null] },
  every: true, reverse: true, year: 2024, look: 'heat', flip: true, spans: { psf: [900.5, 2400], chg: [-0.2, 0.2] }, weights: { hawker_centre: 40, park: 100 }, home: 'the-oak', compare: ['the-oak', 'cedar-heights'],
  view: { lat: 1.3, lon: 103.81234, zoom: 14.5, pitch: 45, bearing: -20 },
}
describe('address, REQ-property-map-explorer-013', () => {
  it('reproduces every part of the view', () => expect(decode(encode(full))).toEqual(full))
  it('is empty for the first view', () => expect(encode(defaultState())).toBe(''))
  it('leaves saved places out unless asked, and says so', () => {
    const s = { ...full, places: [{ name: 'Mum’s. flat~1', lat: 1.31, lon: 103.8, weight: 70 }] }
    expect(encode(s)).not.toMatch(/Mum|1_31/)
    expect(decode(encode(s))).toMatchObject({ places: [], sharedPlacesOmitted: true })
    expect(decode(encode(s, { includePlaces: true }))).toMatchObject({ places: s.places, sharedPlacesOmitted: false })
  })
  it('drops unusable values one by one', () => {
    const s = decode('?for=rent&by=price&type=0.9.x&tenure=bad&psf=9~1&rent=1000~2000&year=abc&want=park~900.bus_stop~20&home=%3Cb%3E&at=95,103,12&page=nope')
    expect(s).toEqual({ ...defaultState(), ctx: 'rent', measure: 'rent', classes: [0], ranges: { rent: [1000, 2000] }, weights: { bus_stop: 20 } })
  })
  it('encodes and decodes tenure filter values cleanly', () => {
    expect(decode(encode({ ...defaultState(), tenure: 'lh' })).tenure).toBe('lh')
    expect(decode('?tenure=fh').tenure).toBe('fh')
    expect(decode('?tenure=other').tenure).toBeNull()
  })
  it('never throws on damaged input', () => {
    for (const q of ['?places=%E0%A4%A.x~y', '?want=~~..', '?m.aw=%7Bbad', '?compare=....', '?at=', '?psf=~', '?places=%25~1_3~103_8~5']) expect(() => decode(q)).not.toThrow()
  })
  it('keeps usable colour ranges and drops the rest', () => {
    expect(decode('?look=neon&span=psf~9~1,nope~1~2,price~5e5~2e6,chg~-0.05~0.2')).toMatchObject({ look: 'teal', flip: false, spans: { price: [5e5, 2e6], chg: [-0.2, 0.2] } })
    expect(decode('?span=~~,psf~~').spans).toEqual({})
    expect(encode({ ...defaultState(), look: 'ryg', flip: true })).toBe('?look=ryg&flip=1')
    expect(decode('?look=ryg&flip=1')).toMatchObject({ look: 'ryg', flip: true })
  })
  it('caps a comparison at four', () => expect(decode('?compare=a.b.c.d.e').compare).toHaveLength(4))
  it('opens links from the previous version', () => {
    const s = decode(`?m.lat=1.3&m.lon=103.85&m.z=15&m.mode=buy&m.hm=accessibility&m.aw=${encodeURIComponent('{"train_station_exit":80,"park":20,"bad":-4}')}`)
    expect(s).toMatchObject({ ctx: 'sale', measure: 'match', weights: { train_station: 80, park: 20 }, view: { lat: 1.3, lon: 103.85, zoom: 14 } })
    expect(decode('?m.z=12').ctx).toBe('rent')
  })
  it('keeps only usable weights', () => expect(cleanWeights({ park: 5, x: 'y', z: Infinity, 'A b': 3 })).toEqual({ park: 5 }))
  it('drops retired school_quality weights from storage, legacy links, and v2 URLs without losing valid weights', () => {
    expect(cleanWeights({ school_quality: 80, park: 60, preschool: 60, school: 80 })).toEqual({ park: 60, preschool: 60, school: 80 })
    expect(cleanWeights({ school_quality: 80 })).toEqual({})
    expect(previousWeights({ school_quality: 80, childcare: 60, park: 50, school: 80 })).toEqual({ preschool: 60, park: 50, school: 80 })
    expect(decode('?by=match&want=school_quality~80')).toMatchObject({ measure: 'match', weights: {} })
    expect(decode('?by=match&want=school_quality~80.park~60.preschool~60.school~80').weights).toEqual({ park: 60, preschool: 60, school: 80 })
    expect(decode(`?m.hm=accessibility&m.aw=${encodeURIComponent('{"school_quality":80,"park":40}')}`).weights).toEqual({ park: 40 })
    expect(encode({ ...defaultState(), weights: { school_quality: 80, school: 80 } })).toBe('?want=school~80')
  })
  it('rejects blank, boolean, non-finite and out-of-Singapore coordinates', () => {
    expect(isValidSgCoord(1.35, 103.82)).toBe(true)
    expect(isValidSgCoord('1.35', '103.82')).toBe(true)
    for (const [la, lo] of [['', ''], ['   ', '103.82'], [true, 103.82], [1.35, false], [null, 103.82], [0, 0], [999, 103.82], [1.35, 999], [NaN, 103.82]]) {
      expect(isValidSgCoord(la, lo), `${String(la)},${String(lo)}`).toBe(false)
    }
  })
})
