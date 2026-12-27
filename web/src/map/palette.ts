import type { Look, State } from '../core/types'

type Ramp = Record<Theme, readonly string[]>
/** Sequential palettes run one way in lightness per theme; `ryg` is an opt-in diverging Red–Yellow–Green ramp. */
export const STEPS: Record<Look, Ramp> = {
  teal: {
    light: ['#cfe6df', '#a3d3c8', '#6fb9b1', '#43959a', '#2a7084', '#1e4d6b', '#162f4e'],
    dark: ['#25444f', '#2d606d', '#398089', '#4e9f9b', '#72bfab', '#a3dcc0', '#dff8e2'],
  },
  heat: {
    light: ['#fbe3a0', '#f7c063', '#ee9440', '#da6530', '#b83c2c', '#872333', '#531430'],
    dark: ['#54262f', '#7c2e36', '#a93e38', '#d05a38', '#ec8743', '#f8bb61', '#fdeba8'],
  },
  violet: {
    light: ['#e6dcf0', '#cbb8e0', '#ae93cd', '#9070b8', '#724f9f', '#553480', '#38205c'],
    dark: ['#3f3459', '#54457a', '#6d5a9b', '#8a75ba', '#aa95d4', '#cbbae9', '#f0e7fb'],
  },
  spectrum: {
    light: ['#e6dc4a', '#a5cf4d', '#55b86d', '#239a83', '#2a768c', '#3b4f8a', '#440f54'],
    dark: ['#50397f', '#465a94', '#377c94', '#289c8c', '#4abb79', '#9bd556', '#fbec5d'],
  },
  ryg: {
    light: ['#c82333', '#e45c34', '#f29f41', '#f3d459', '#99cc52', '#4aa353', '#167540'],
    dark: ['#d93b3b', '#ee6d40', '#f7a44a', '#f7dc6f', '#a6d96a', '#57bd68', '#229954'],
  },
}
/** Change has a neutral middle, with falling and rising in opposite colours. */
export const CHANGE: Record<Look, Ramp> = {
  teal: {
    light: ['#a8431c', '#d07b4f', '#e9bfa3', '#d5dbd9', '#a3c8cd', '#4f909c', '#1d5c6d'],
    dark: ['#f39468', '#bd6e4c', '#7a5140', '#4d5758', '#41707a', '#58a1ae', '#95dbe3'],
  },
  heat: {
    light: ['#23528f', '#5c8cc0', '#aac6de', '#d9dada', '#ecb9a4', '#d47252', '#a3302a'],
    dark: ['#8fc0f5', '#5b8dc4', '#43607f', '#525657', '#86503f', '#cb6b4b', '#ffa07c'],
  },
  violet: {
    light: ['#8a5200', '#c08a35', '#e3c990', '#dadad8', '#c9b9e0', '#9070b8', '#553480'],
    dark: ['#f0b95e', '#b98a42', '#75603c', '#545656', '#66568a', '#927cc2', '#cdbaf0'],
  },
  spectrum: {
    light: ['#9b1c66', '#cf6aa3', '#e8b8d2', '#dadbd8', '#b4d69a', '#69a744', '#346b18'],
    dark: ['#f58fc6', '#bf6198', '#7c4a68', '#535756', '#56743f', '#83ac56', '#c1ee8c'],
  },
  ryg: {
    light: ['#b81f2d', '#db5b48', '#efa593', '#d7dad8', '#a3d5a5', '#52a85c', '#18723d'],
    dark: ['#f26b6b', '#cc564c', '#854540', '#535756', '#3f6e49', '#58a867', '#8ce098'],
  },
}
export const GROUND = {
  light: { land: '#f4f5f2', water: '#d4e1e6', green: '#e5ecdf', road: '#ffffff', building: '#e4e6e1', block: '#f1f2ef', none: '#d9dcd8', text: '#53605c', strong: '#22302c', halo: '#ffffff', ring: '#ffffff', mark: '#c2410c' },
  dark: { land: '#1b2122', water: '#11181c', green: '#1f2a27', road: '#2d3536', building: '#262d2e', block: '#343c3e', none: '#3a4243', text: '#9daaa6', strong: '#e2eae7', halo: '#12181a', ring: '#12181a', mark: '#ffb088' },
} as const
export type Theme = 'light' | 'dark'
export function stepsFor({ measure, look, flip }: Pick<State, 'measure' | 'look' | 'flip'>, theme: Theme): readonly string[] {
  const ramp = (measure === 'chg' ? CHANGE : STEPS)[look][theme]
  return flip ? [...ramp].reverse() : ramp
}
/** With fewer steps than colours, spread them so the extremes stay apart. */
export const colourOf = (step: number, total: number, colours: readonly string[]) =>
  colours[total <= 1 ? 3 : Math.round((step / (total - 1)) * (colours.length - 1))]
