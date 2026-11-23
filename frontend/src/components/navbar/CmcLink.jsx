import { ExternalLink } from 'lucide-react';
import { API } from '../../services/http';

export const CmcLink = ({ className = '' }) => (
  <a href={`${API}/sso/to-cmc`} data-testid="cmc-space-link"
    title="Ouvrir la CMC sans reconnexion (session partagée)"
    className={`inline-flex items-center gap-1 px-3 py-1.5 text-xs text-white/60 hover:text-white hover:bg-white/10 rounded-lg transition-colors ${className}`}>
    <ExternalLink size={12} /> CMC
  </a>
);
