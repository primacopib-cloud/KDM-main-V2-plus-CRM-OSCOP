import { useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { API, getAuthHeaders } from '../services/http';

const CMC_BASE = 'https://cmc.objectifscopoutremer.com';

export default function SsoCmcPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const done = useRef(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (done.current) return;
    done.current = true;
    // Erreur renvoyée par le callback serveur (code invalide, compte inconnu, CMC injoignable…)
    const errParam = params.get('error');
    if (errParam) {
      setError(errParam);
      return;
    }
    (async () => {
      try {
        const r = await fetch(`${API}/auth/me`, { credentials: 'include', headers: getAuthHeaders() });
        if (!r.ok) throw new Error('session');
        const user = await r.json();
        localStorage.setItem('user', JSON.stringify(user));
        const next = params.get('next') || '/dashboard';
        navigate(next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard', { replace: true });
      } catch {
        setError('Votre session CMC n\'a pas pu être établie — reconnectez-vous depuis la CMC.');
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div data-testid="sso-cmc-page" className="min-h-screen flex items-center justify-center p-4 text-white"
      style={{ background: 'linear-gradient(180deg, #2A1045 0%, #451F6B 55%, #2A1045 100%)' }}>
      <div className="text-center max-w-md">
        {!error ? (
          <>
            <Loader2 className="w-10 h-10 animate-spin mx-auto mb-4 text-[#D9B35A]" />
            <h1 className="text-xl font-semibold mb-2">Connexion depuis la CMC…</h1>
            <p className="text-sm text-white/60">Ouverture automatique de votre espace avec votre tarif associé.</p>
          </>
        ) : (
          <>
            <h1 className="text-xl font-semibold mb-2 text-red-300">Connexion impossible</h1>
            <p className="text-sm text-white/60 mb-4">{error}</p>
            <div className="flex items-center justify-center gap-3 flex-wrap">
              <a href={CMC_BASE} data-testid="sso-cmc-retry"
                className="px-5 py-2.5 rounded-full text-sm font-bold on-gold text-[#2A1045] inline-block"
                style={{ background: 'linear-gradient(90deg, #E9CF8E, #D9B35A)' }}>
                Retourner à la CMC
              </a>
              <button type="button" data-testid="sso-cmc-back"
                onClick={() => navigate('/connexion', { replace: true })}
                className="px-5 py-2.5 rounded-full text-sm font-semibold text-white/80 border border-white/25 hover:bg-white/10 transition-colors">
                Connexion Centrale
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
