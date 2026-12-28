import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { apiCall } from '../../services/http';
import PrimacopPanel from './PrimacopPanel';

jest.mock('../../services/http', () => ({ apiCall: jest.fn() }));

beforeEach(() => { apiCall.mockReset(); });

const draft = {
  id: 'lot-1', reference: 'LOT-001', mode: 'production', status: 'draft', payment_status: 'paid',
  quote: { expires_at: '2099-01-01T00:00:00Z', freight_cents: 550 }, total_cents: 3200, currency: 'EUR',
  total_eur_cents: 3750, margin_cents: 1250,
};

function setup(mode, fields = {}) {
  const state = { enabled: true, mode, connected: true, order_create: true, publish: true, ...fields };
  apiCall.mockImplementation(async (path) => {
    if (path === '/admin/alibaba/status') return state;
    if (path === '/admin/alibaba/orders') return { items: [draft] };
    throw new Error('Appel non prévu');
  });
  render(<PrimacopPanel />);
}

test('un module désactivé ne demande que son statut', async () => {
  setup('simulation', { enabled: false });
  await screen.findByText('Connecteur désactivé');
  expect(screen.queryByText('Connecter PRIMACOP')).toBeNull();
  expect(screen.queryByText('Sourcing')).toBeNull();
  expect(apiCall.mock.calls.map(([path]) => path)).toEqual(['/admin/alibaba/status']);
});

test.each([
  ['simulation', {}], ['lecture', {}], ['production', { paused: true }],
  ['production', { order_create: false }], ['production', { connected: false }],
])('bloque la transmission en mode %s avec les limites %j', async (mode, flags) => {
  setup(mode, flags);
  fireEvent.click(await screen.findByText('Commandes et suivi'));
  await screen.findByText('LOT-001');
  expect(screen.queryByText('Vérifier avant transmission')).toBeNull();
  expect(screen.queryByText('Confirmer et transmettre à Alibaba')).toBeNull();
  expect(apiCall.mock.calls.every(([, options]) => options.method === 'GET')).toBe(true);
});

test('la référence complète du lot doit être recopiée avant tout envoi', async () => {
  setup('production');
  fireEvent.click(await screen.findByText('Commandes et suivi'));
  fireEvent.click(await screen.findByText('Vérifier avant transmission'));
  const consent = screen.getByLabelText(/Pour confirmer ce lot/);
  const transmit = screen.getByText('Confirmer et transmettre à Alibaba');
  expect(transmit.disabled).toBe(true);
  fireEvent.change(consent, { target: { value: 'LOT-002' } });
  expect(transmit.disabled).toBe(true);
  fireEvent.change(consent, { target: { value: 'LOT-001' } });
  await waitFor(() => expect(transmit.disabled).toBe(false));
  fireEvent.click(screen.getByText('Annuler'));
  expect(apiCall.mock.calls.every(([, options]) => options.method === 'GET')).toBe(true);
});
