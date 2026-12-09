import { describe, expect, it } from 'vitest';
import { api, IS_MOCK_MODE } from '@/lib/api';

describe('api client (mock mode)', () => {
  it('runs in mock mode when VITE_USE_MOCKS is active or backend URL unset', () => {
    expect(IS_MOCK_MODE).toBe(true);
  });

  it('searches company by alias code A03 -> HDFC Bank', async () => {
    const matches = await api.searchCompanies('A03');
    expect(matches.length).toBeGreaterThan(0);
    expect(matches[0].ticker).toBe('HDFCBANK.NS');
    expect(matches[0].name).toBe('HDFC Bank');
  });

  it('returns indices, movers, >= 5 news items, portfolio, and activity in mock mode', async () => {
    const [indices, movers, news, portfolio, activity] = await Promise.all([
      api.getMarketIndices(),
      api.getMarketMovers(),
      api.getMarketNews(6),
      api.getPortfolio(),
      api.getActivity(5),
    ]);

    expect(indices.indices.map((i) => i.name)).toEqual(['NIFTY 50', 'SENSEX']);
    expect(movers.gainers.length).toBeGreaterThanOrEqual(3);
    expect(movers.losers.length).toBeGreaterThanOrEqual(3);
    expect(news.items.length).toBeGreaterThanOrEqual(5);
    expect(portfolio.holdings.length).toBeGreaterThanOrEqual(5);
    expect(activity.length).toBeGreaterThanOrEqual(4);
  });
});
