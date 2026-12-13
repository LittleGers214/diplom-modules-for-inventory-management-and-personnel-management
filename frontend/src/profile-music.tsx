import { useEffect, useRef, useState } from 'react'

export function ProfileMusic() {
  const audioRef = useRef<HTMLAudioElement>(null)
  const active = useRef(false)
  const requested = useRef(false)
  const [playing, setPlaying] = useState(false)
  const [error, setError] = useState(false)
  useEffect(() => {
    active.current = true
    const audio = audioRef.current
    return () => {
      active.current = false
      requested.current = false
      if (audio) { audio.pause(); audio.removeAttribute('src'); audio.load() }
    }
  }, [])
  const toggle = () => {
    const audio = audioRef.current
    if (!audio) return
    setError(false)
    if (requested.current) {
      requested.current = false
      audio.pause()
      audio.currentTime = 0
      setPlaying(false)
    } else {
      requested.current = true
      audio.src = '/audio/maria-easter-egg.mp3'
      void audio.play().catch(reason => {
        if (!active.current || reason?.name === 'AbortError') return
        requested.current = false
        setPlaying(false)
        setError(true)
      })
    }
  }
  return <>
    <button type="button" className="profile-easter-egg" onClick={toggle}
      aria-pressed={playing} aria-label={playing ? 'Остановить музыку' : 'Включить музыку'}
      title={playing ? 'Остановить музыку' : 'Маленькая пасхалка 🎵'}>!</button>
    <audio ref={audioRef} preload="none" hidden
      onPlaying={() => setPlaying(true)}
      onEnded={() => { requested.current = false; setPlaying(false) }}
      onError={() => { if (active.current && requested.current) { requested.current = false; setPlaying(false); setError(true) } }} />
    {error && <small role="alert" className="profile-music-error">Не удалось включить музыку. Нажмите «!» для повтора.</small>}
  </>
}
