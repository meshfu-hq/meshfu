// This device's position, shared with the server for as long as the page is open (Settings, Location and the
// Server location box both offer it). The watch belongs to the page, not to the screen that started it: any screen
// shows whether it is running and can stop it, and starting it twice never leaves a second watch behind.
import { api } from './api'
import { say } from './state.svelte'

export const sharePos = $state({ on: false })
let watch: number | null = null

/** Start sharing. Says why not when the browser cannot; returns whether it is running. */
export function startSharing(): boolean {
  if (watch != null) { sharePos.on = true; return true }
  if (!('geolocation' in navigator)) { say('This browser cannot provide a position.'); return false }
  if (!window.isSecureContext) { say('Browsers only share a position over https.'); return false }
  sharePos.on = true
  watch = navigator.geolocation.watchPosition(
    // a position that could not be handed over is not reported each time: the next one follows within seconds
    (p) => { api('/api/location/offer', 'POST', { lat: p.coords.latitude, lon: p.coords.longitude, alt: p.coords.altitude, accuracy: p.coords.accuracy }).catch(() => {}) },
    (e) => { stopSharing(); say(e.code === 1 ? 'Permission to use this device\'s position was denied.' : 'This device could not determine its position.') },
    { enableHighAccuracy: true, maximumAge: 10000 })
  return true
}

export function stopSharing() {
  if (watch != null) navigator.geolocation.clearWatch(watch)
  watch = null
  sharePos.on = false
}
