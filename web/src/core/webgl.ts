export function canDraw(): boolean {
  try { return document.createElement('canvas').getContext('webgl2') != null } catch { return false }
}
