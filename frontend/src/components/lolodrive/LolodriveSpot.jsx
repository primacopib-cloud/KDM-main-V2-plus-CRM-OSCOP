import { useEffect, useRef, useState } from 'react';
import i18n from '@/i18n';
import { X, Play, Pause, RotateCcw, Ticket, Share2, Link as LinkIcon, Volume2, VolumeX } from 'lucide-react';
import { useNavigate } from 'react-router-dom';

const SPOT_URL = '/api/uploads/videos/lolospot_mascotte_web.mp4';
/*
 * Spot LOLODRIVE — vidéo mascotte originale (10 s, multi-scènes, audio intégré), version
 * compressée web 2,2 Mo faststart (démarrage instantané en 4G ; originale 6,7 Mo conservée
 * sur le CDN). La variante v2 (visière avant, 8 s) reste : /api/uploads/videos/lolospot_mascotte_v2.mp4.
 */
const SCENES = [
  { video: SPOT_URL,
    img: '/images/spot/spot-mascotte.jpg',
    imgMobile: '/images/spot/spot-mascotte.jpg',
    duration: 10030, kicker: '', title: '', sub: '', final: true },
];

const API = process.env.REACT_APP_BACKEND_URL;
const mediaUrl = (u) => (u && u.startsWith('/') ? `${API}${u}` : u);
const wordGroups = (title) => {
  const words = title.split(' ');
  const groups = [];
  for (let i = 0; i < words.length; i += 2) groups.push(words.slice(i, i + 2).join(' '));
  return groups;
};

// Voix off : désactivée — la vidéo mascotte embarque sa propre piste audio
const VOICE = {};

// Spot publicitaire LOLODRIVE — vidéo remplaçable par le Super Admin (GET /api/spots/config)
export const LolodriveSpot = ({ onClose }) => {
  const navigate = useNavigate();
  const [cfg, setCfg] = useState(null);
  useEffect(() => {
    fetch(`${API}/api/spots/config`).then((r) => (r.ok ? r.json() : null)).then(setCfg).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const scenes = [{
    ...SCENES[0],
    video: cfg?.slots?.main?.url || SCENES[0].video,
    duration: cfg?.slots?.main?.duration_ms || SCENES[0].duration,
  }];
  const cfgUrl = (slot, fallback) => cfg?.slots?.[slot]?.url || fallback;
  const [scene, setScene] = useState(0);
  const [done, setDone] = useState(false);
  const [paused, setPaused] = useState(false);
  const [muted, setMuted] = useState(true);
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState({});
  const timer = useRef(null);
  const startRef = useRef(0);
  const remainingRef = useRef(scenes[0].duration);
  const autoPausedRef = useRef(false);
  const viewedRef = useRef(false);
  const videoRef = useRef(null);
  const voiceRef = useRef(typeof Audio !== 'undefined' ? new Audio() : null);
  const musicRef = useRef(null);
  const reduced = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Musique d'ambiance désactivée : la vidéo mascotte embarque sa propre bande-son
  useEffect(() => {
    musicRef.current = null;
    return () => { voiceRef.current?.pause(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    const m = musicRef.current;
    if (!m) return;
    if (muted || paused || done) { m.pause(); return; }
    m.play().catch(() => {});
  }, [muted, paused, done]);

  // Voix off : la vidéo embarque son audio — aucun clip externe n'est lu (VOICE vide)
  useEffect(() => {
    const a = voiceRef.current;
    if (!a || !VOICE[0]) return;
    a.src = `/api/uploads/videos/voice/voice_${VOICE[0]}.mp3`;
    a.play().then(() => setMuted(false)).catch(() => {});
    return () => a.pause();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Lecture de la voix off de la scène courante, synchronisée avec pause/fin/mute
  useEffect(() => {
    const a = voiceRef.current;
    if (!a) return;
    const key = VOICE[scene];
    if (done || paused || muted || !key) { a.pause(); return; }
    if (!a.src.endsWith(`voice_${key}.mp3`)) a.src = `/api/uploads/videos/voice/voice_${key}.mp3`;
    a.currentTime = 0;
    a.play().catch(() => {});
  }, [scene, done, paused, muted]);

  useEffect(() => {
    if (viewedRef.current) return;
    viewedRef.current = true;
    fetch(`${API}/api/lolodrive/spot/view`, { method: 'POST' }).catch(() => {});
  }, []);

  useEffect(() => { remainingRef.current = scenes[scene].duration; }, [scene, cfg]);

  useEffect(() => {
    if (done || paused) return undefined;
    // Dernière scène = vidéo : on attend sa vraie fin (événement ended) pour lire le spot EN ENTIER,
    // sans coupure liée aux délais de buffering — le minuteur ne sert que pour les scènes image.
    const isLastVideo = scene === scenes.length - 1 && scenes[scene].video && !failed[scene];
    if (isLastVideo) return undefined;
    startRef.current = Date.now();
    timer.current = setTimeout(() => {
      setScene((prev) => {
        if (prev < scenes.length - 1) return prev + 1;
        setDone(true);
        return prev;
      });
    }, Math.max(200, remainingRef.current));
    return () => {
      clearTimeout(timer.current);
      remainingRef.current -= Date.now() - startRef.current;
    };
  }, [scene, done, paused, failed]);

  // Pause quand l'onglet devient invisible ; reprise si la pause était automatique
  useEffect(() => {
    const onVis = () => {
      if (document.hidden) {
        setPaused((p) => { if (!p) autoPausedRef.current = true; return true; });
      } else if (autoPausedRef.current) {
        autoPausedRef.current = false;
        setPaused(false);
      }
    };
    document.addEventListener('visibilitychange', onVis);
    return () => document.removeEventListener('visibilitychange', onVis);
  }, []);

  // Synchronise lecture vidéo / pause / son (le son est DANS la vidéo : on suit l'état muted)
  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    v.muted = muted;
    if (paused || done) { v.pause(); return; }
    const p = v.play();
    // Ne replier sur l'image qu'en cas d'erreur média réelle (AbortError transitoire ignoré)
    if (p && p.catch) p.catch(() => { if (v.error) setFailed((f) => ({ ...f, [scene]: true })); });
  }, [scene, paused, done, muted]);
  const unmute = () => {
    if (videoRef.current) videoRef.current.muted = false;
    setMuted(false);
  };

  // Tente le son dès l'ouverture : un clic « Regarder le spot » est un geste utilisateur,
  // le navigateur accepte alors le son immédiatement ; sinon repli en lecture muette (jamais de blocage)
  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    v.muted = false;
    const p = v.play();
    if (p && p.then) p.then(() => setMuted(false)).catch(() => {
      v.muted = true;
      v.play().catch(() => {});
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const s = scenes[scene];
  const showVideo = s.video && !failed[scene];
  const next = scenes[scene + 1];
  const anim = (delay, name = 'spotIn') => (reduced ? {} : { animation: `${name} 450ms ${delay}ms ease-out backwards` });

  return (
    <div className="fixed inset-0 z-[120] bg-black flex items-center justify-center overflow-hidden" data-testid="lolodrive-spot"
      role="dialog" aria-label="Spot publicitaire LOLODRIVE">
      <style>{`
        @keyframes spotIn { 0% { opacity: 0; transform: translateY(10px); } 100% { opacity: 1; transform: translateY(0); } }
        @keyframes spotSceneFade { 0% { opacity: 0; } 100% { opacity: 1; } }
        @keyframes spotBar { 0% { width: 0; } 100% { width: 100%; } }
      `}</style>
      {/* Scène */}
      <div key={scene} className="absolute inset-0" style={reduced ? {} : { animation: 'spotSceneFade 350ms ease-out' }}>
        {showVideo ? (
          <video
            ref={videoRef}
            src={mediaUrl(s.video)}
            poster={s.poster ? mediaUrl(s.poster) : undefined}
            className="w-full h-full object-cover"
            autoPlay
            muted={muted}
            playsInline
            preload="auto"
            onEnded={() => setDone(true)}
            onError={(e) => {
              const code = e.currentTarget && e.currentTarget.error && e.currentTarget.error.code;
              console.warn('[spot] video error scene', scene, 'code', code, 'src', e.currentTarget && e.currentTarget.currentSrc);
              if (code) setFailed((f) => ({ ...f, [scene]: true }));
            }}
          />
        ) : (
          <picture className="contents">
            {s.imgMobile && <source media="(max-width: 640px)" srcSet={mediaUrl(s.imgMobile)} data-testid={`spot-scene-src-mobile-${scene}`} />}
            <img src={mediaUrl(s.img)} alt="" className="w-full h-full object-cover" style={s.pos ? { objectPosition: s.pos } : undefined} />
          </picture>
        )}
        <div className="absolute inset-0" style={{ background: 'linear-gradient(180deg, rgba(8,4,16,0.30) 0%, rgba(8,4,16,0.10) 45%, rgba(8,4,16,0.85) 100%)' }} />
        {/* Bandes ciné */}
        <div className="absolute top-0 left-0 right-0 h-[6vh] bg-black" />
        <div className="absolute bottom-0 left-0 right-0 h-[6vh] bg-black" />
        {/* Cartouche LOT ×3 (offre réelle du concept), discret */}
        {!s.final && (
          <div className="absolute top-[9vh] left-4 px-2.5 py-1 rounded-md text-[11px] sm:text-xs font-bold tracking-wide text-white/90 bg-black/45 border border-white/25 backdrop-blur-sm select-none">
            LOT ×3
          </div>
        )}
        {/* Textes */}
        <div className="absolute inset-x-0 bottom-[26vh] sm:bottom-[11vh] px-6 text-center">
          <p className="text-[#8CC63E] font-semibold text-[11px] sm:text-sm uppercase m-0 tracking-[0.24em]" style={anim(80)}>{s.kicker}</p>
          <h2 className="text-white font-black m-0 mt-2 text-2xl sm:text-4xl lg:text-5xl leading-tight" style={{ textShadow: '0 2px 18px rgba(0,0,0,0.55)' }}>
            {wordGroups(s.title).map((g, gi) => (
              <span key={gi} className="inline-block mr-[0.3em]" style={anim(180 + gi * 140)}>{g}</span>
            ))}
          </h2>
          <p className="text-white/80 text-sm sm:text-base m-0 mt-2 max-w-2xl mx-auto" style={anim(420)}>{s.sub}</p>
          {s.final && (
            <div style={anim(560)} className="mt-5 flex items-center justify-center gap-3 flex-wrap">
              <button type="button" data-testid="spot-cta-pass" onClick={() => {
                fetch(`${API}/api/lolodrive/spot/cta`, { method: 'POST' }).catch(() => {});
                onClose();
                navigate('/pass-lolodrive');
              }}
                className="px-6 h-12 rounded-full font-bold text-sm text-[#1F0A33] hover:brightness-110 transition-[filter]"
                style={{ background: 'linear-gradient(135deg, #D9B35A, #8CC63E)' }}>
                <Ticket className="w-4 h-4 inline mr-2" /> Découvrir le PASS LOLODRIVE
              </button>
            </div>
          )}
        </div>
      </div>
      {/* Préchargement de la prochaine séquence vidéo uniquement */}
      {next && next.video && !failed[scene + 1] && (
        <video src={mediaUrl(next.video)} preload="auto" muted playsInline className="hidden" aria-hidden="true" />
      )}
      {/* Progression scènes */}
      <div className="absolute top-[7vh] left-1/2 -translate-x-1/2 flex gap-1.5 z-10">
        {scenes.map((sc, i) => (
          <div key={i} className="h-1 rounded-full bg-white/25 overflow-hidden" style={{ width: `${Math.max(22, sc.duration / 140)}px` }}>
            {i < scene || done ? <div className="h-full w-full bg-[#D9B35A]" />
              : i === scene && !paused ? <div key={`${scene}-${paused}`} className="h-full bg-[#D9B35A]" style={{ animation: `spotBar ${remainingRef.current}ms linear forwards` }} />
                : i === scene ? <div className="h-full bg-[#D9B35A]" style={{ width: `${100 - (remainingRef.current / sc.duration) * 100}%` }} /> : null}
          </div>
        ))}
      </div>
      {/* Commandes accessibles */}
      <div className="absolute top-[8vh] right-4 z-10 flex items-center gap-2">
        {!done && (
          <button type="button" data-testid="spot-pause" aria-label={paused ? 'Reprendre le spot' : 'Mettre le spot en pause'}
            onClick={() => { autoPausedRef.current = false; setPaused((p) => !p); }}
            className="p-2 rounded-full text-white bg-white/10 border border-white/25 hover:bg-white/20 transition-colors">
            {paused ? <Play className="w-5 h-5" /> : <Pause className="w-5 h-5" />}
          </button>
        )}
        <button type="button" data-testid="spot-mute" aria-label={muted ? 'Activer le son' : 'Couper le son'}
          onClick={() => (muted ? unmute() : setMuted(true))}
          className="p-2 rounded-full text-white bg-white/10 border border-white/25 hover:bg-white/20 transition-colors">
          {muted ? <VolumeX className="w-5 h-5" /> : <Volume2 className="w-5 h-5" />}
        </button>
        <button type="button" data-testid="spot-close" aria-label="Fermer le spot" onClick={onClose}
          className="p-2 rounded-full text-white bg-white/10 border border-white/25 hover:bg-white/20 transition-colors">
          <X className="w-5 h-5" />
        </button>
      </div>
      {done && (
        <div className="absolute bottom-[3vh] left-1/2 -translate-x-1/2 z-10 flex items-center gap-1.5 sm:gap-2 flex-wrap justify-center max-w-[94vw]">
          <button type="button" data-testid="spot-replay" onClick={() => { setScene(0); setDone(false); setPaused(false); remainingRef.current = scenes[0].duration; }}
            className="inline-flex items-center gap-2 px-3 sm:px-4 h-9 sm:h-10 rounded-full text-[10px] sm:text-xs font-bold text-white bg-white/10 border border-white/25 hover:bg-white/20 transition-colors">
            <RotateCcw className="w-3.5 h-3.5" /> Revoir le spot
          </button>
          <a data-testid="spot-share-wa"
            href={`https://wa.me/?text=${encodeURIComponent(`🎬 Regarde le spot LOLODRIVE : les courses par lot ×3 à prix mini, en ligne et en point relais ! ${window.location.origin}/catalogue-lolodrive?spot=1`)}`}
            target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-2 px-3 sm:px-4 h-9 sm:h-10 rounded-full text-[10px] sm:text-xs font-bold text-white bg-[#25D366]/25 border border-[#25D366]/50 hover:bg-[#25D366]/40 transition-colors">
            <Share2 className="w-3.5 h-3.5" /> Partager sur WhatsApp
          </a>
          <button type="button" data-testid="spot-share-copy"
            onClick={() => {
              navigator.clipboard.writeText(`${window.location.origin}/catalogue-lolodrive?spot=1`)
                .then(() => setCopied(true)).catch(() => {});
              setTimeout(() => setCopied(false), 2500);
            }}
            className="inline-flex items-center gap-2 px-3 sm:px-4 h-9 sm:h-10 rounded-full text-[10px] sm:text-xs font-bold text-white bg-white/10 border border-white/25 hover:bg-white/20 transition-colors">
            <LinkIcon className="w-3.5 h-3.5" /> {copied ? 'Lien copié ✓' : 'Copier le lien du spot'}
          </button>
          <a data-testid="spot-download-vertical" href={mediaUrl(cfgUrl('story', '/api/uploads/videos/lolospot_mascotte_story.mp4'))} download="spot-lolodrive-story.mp4"
            className="inline-flex items-center gap-2 px-3 sm:px-4 h-9 sm:h-10 rounded-full text-[10px] sm:text-xs font-bold text-white bg-[#D9B35A]/20 border border-[#D9B35A]/50 hover:bg-[#D9B35A]/35 transition-colors">
            ⬇️ Version story (9:16)
          </a>
          <a data-testid="spot-download-offre" href={mediaUrl(cfgUrl('offre', '/api/uploads/videos/lolospot_offre_15s.mp4'))} download="spot-lolodrive-offre-du-mois.mp4"
            className="inline-flex items-center gap-2 px-3 sm:px-4 h-9 sm:h-10 rounded-full text-[10px] sm:text-xs font-bold text-white bg-[#8CC63E]/20 border border-[#8CC63E]/50 hover:bg-[#8CC63E]/35 transition-colors">
            ⬇️ Offre du mois (16 s)
          </a>
          <a data-testid="spot-download-offre-story" href={mediaUrl(cfgUrl('offre_story', '/api/uploads/videos/lolospot_offre_15s_story.mp4'))} download="spot-lolodrive-offre-story.mp4"
            className="inline-flex items-center gap-2 px-3 sm:px-4 h-9 sm:h-10 rounded-full text-[10px] sm:text-xs font-bold text-white bg-[#8CC63E]/20 border border-[#8CC63E]/50 hover:bg-[#8CC63E]/35 transition-colors">
            ⬇️ Offre story (9:16)
          </a>
        </div>
      )}
    </div>
  );
};

// Bouton déclencheur réutilisable — autoPlay : lance le spot à la première visite (flag localStorage)
export const LolodriveSpotButton = ({ className = '', autoPlay = false }) => {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    // Lien de partage : ?spot=1 ouvre le spot directement
    if (new URLSearchParams(window.location.search).has('spot')) {
      setOpen(true);
      return undefined;
    }
    if (!autoPlay) return undefined;
    try {
      if (localStorage.getItem('kdm_spot_seen')) return undefined;
      const t = setTimeout(() => {
        localStorage.setItem('kdm_spot_seen', '1');
        setOpen(true);
      }, 1200);
      return () => clearTimeout(t);
    } catch { return undefined; }
  }, [autoPlay]);
  return (
    <>
      <button type="button" data-testid="open-lolodrive-spot" onClick={() => setOpen(true)}
        className={`inline-flex items-center gap-2 px-4 h-10 rounded-full text-xs sm:text-sm font-bold text-white border border-[#8CC63E]/50 bg-[#8CC63E]/15 hover:bg-[#8CC63E]/30 transition-colors ${className}`}>
        <Play className="w-4 h-4 fill-current" /> {i18n.t('lolo.voir_spot')}
      </button>
      {open && <LolodriveSpot onClose={() => setOpen(false)} />}
    </>
  );
};
