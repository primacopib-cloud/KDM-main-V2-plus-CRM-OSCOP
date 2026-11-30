import { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';

// Le domaine public sert le frontend sur /sso/start (sans /api) ; seul le préfixe /api
// atteint le serveur. Ce relais transmet immédiatement la navigation au traitement
// serveur GET /api/sso/start en conservant les paramètres (issuer, protocol, next).
export default function SsoStartRelay() {
  const [params] = useSearchParams();
  useEffect(() => {
    const q = params.toString();
    window.location.replace(`/api/sso/start${q ? `?${q}` : ''}`);
  }, [params]);
  return (
    <div className="min-h-screen flex items-center justify-center text-white"
      style={{ background: 'linear-gradient(180deg, #2A1045 0%, #451F6B 55%, #2A1045 100%)' }}
      data-testid="sso-start-relay">
      <p className="text-sm text-white/70">Connexion à la CMC…</p>
    </div>
  );
}
