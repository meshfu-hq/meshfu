// Reading a QR code in the browser, from the camera or from a picture. The browser's own reader is used where there
// is one (Chrome on Android, Safari on a Mac); elsewhere a small reader (jsQR) is fetched the first time it is needed.
type Detector = { detect: (src: any) => Promise<{ rawValue: string }[]> }
type Source = HTMLVideoElement | HTMLImageElement | ImageBitmap

let detector: Detector | null | undefined
async function own(): Promise<Detector | null> {
  if (detector !== undefined) return detector
  let found: Detector | null = null
  try {
    const BD = (window as any).BarcodeDetector
    if (BD && (await BD.getSupportedFormats()).includes('qr_code')) found = new BD({ formats: ['qr_code'] })
  } catch { /* none here */ }
  detector = found
  return found
}

let canvas: HTMLCanvasElement | null = null
async function byPixels(src: Source, w: number, h: number, longest: number): Promise<string | null> {
  const scale = Math.min(1, longest / Math.max(w, h))
  const cw = Math.max(1, Math.round(w * scale)), ch = Math.max(1, Math.round(h * scale))
  canvas = canvas || document.createElement('canvas')
  canvas.width = cw
  canvas.height = ch
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  ctx.drawImage(src, 0, 0, cw, ch)
  const jsQR = (await import('jsqr')).default
  return jsQR(ctx.getImageData(0, 0, cw, ch).data, cw, ch)?.data || null
}

/** The text of the QR code in view, or null. `again`: for a picture, look a second time at full size. */
export async function readQr(src: Source, again = false): Promise<string | null> {
  const w = (src as HTMLVideoElement).videoWidth || (src as HTMLImageElement).naturalWidth || src.width
  const h = (src as HTMLVideoElement).videoHeight || (src as HTMLImageElement).naturalHeight || src.height
  if (!w || !h) return null
  const d = await own()
  if (d) {
    try {
      const found = await d.detect(src)
      if (found.length && found[0].rawValue) return found[0].rawValue
    } catch { /* the other reader below */ }
  }
  return (await byPixels(src, w, h, 1000)) || (again && Math.max(w, h) > 1000 ? byPixels(src, w, h, 2400) : null)
}

/** The text of the QR code in a picture file, or null when none is found. */
export async function readQrFile(file: Blob): Promise<string | null> {
  const picture = await createImageBitmap(file)
  try { return await readQr(picture, true) } finally { picture.close?.() }
}

/** Whether this page can open the camera (browsers allow it only over https, or on the computer itself). */
export const cameraAvailable = () => typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext
