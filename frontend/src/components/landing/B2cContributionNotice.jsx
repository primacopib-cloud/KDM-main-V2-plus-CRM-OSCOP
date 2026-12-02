import { useEffect, useState } from 'react';
import { Info } from 'lucide-react';

const API = process.env.REACT_APP_BACKEND_URL;

// Mention légale B2C conforme (Art. L.112-1 C. consom.) — Charte v3.3 DROM.
export const B2cContributionNotice = ({ className = '' }) => {
  const [mention, setMention] = useState('Prix TTC incluant la contribution solidaire de gestion et d\'infrastructure coopérative');
  useEffect(() => {
    fetch(`${API}/api/charte/b2c-disclaimer`).then((r) => r.json()).then((d) => d.mention && setMention(d.mention)).catch(() => {});
  }, []);
  return (
    <p className={`inline-flex items-start gap-1.5 text-[10px] leading-snug ${className}`}
      style={{ color: 'rgba(247,242,233,0.6)' }} data-testid="b2c-contribution-notice">
      <Info size={11} className="shrink-0 mt-px text-[#8CC63E]" />
      {mention}
    </p>
  );
};
