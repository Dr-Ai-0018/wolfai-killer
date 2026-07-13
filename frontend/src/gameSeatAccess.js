const storageKey = (gameId) => `werewolf_seat_secrets:${gameId}`

export function storeSeatSecrets(gameId, seatSecrets) {
  if (!gameId || !seatSecrets || typeof seatSecrets !== 'object') return
  try {
    localStorage.setItem(storageKey(gameId), JSON.stringify(seatSecrets))
  } catch (_) {
    /* localStorage 不可用时，后续私密视角请求会正常收到 401。 */
  }
}

export function storeSeatSecret(gameId, seat, secret) {
  if (!gameId || seat == null || !secret) return
  try {
    const existing = JSON.parse(localStorage.getItem(storageKey(gameId)) || '{}')
    existing[seat] = secret
    localStorage.setItem(storageKey(gameId), JSON.stringify(existing))
  } catch (_) {}
}

export function getSeatSecret(gameId, seat) {
  try {
    const values = JSON.parse(localStorage.getItem(storageKey(gameId)) || '{}')
    return values?.[seat] || values?.[String(seat)] || ''
  } catch (_) {
    return ''
  }
}
