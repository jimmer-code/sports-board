import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { formatTime } from './shared-helpers.jsx';
import { PixelTennisBallIcon, ThemeSwitcher } from './variant-d.jsx';

const DetailPanel = React.lazy(() => import('./detail-panel.jsx'));

const POLL_INTERVAL_MS = 600_000;
const DEFAULT_YEAR = new Date().getFullYear();

function shortDate(dateKey) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateKey || ''));
  return m ? `${m[2]}/${m[3]}` : '';
}

function weekendDateRange(weekend) {
  const keys = (weekend?.sessions || [])
    .map((session) => session?.dateKey)
    .filter(Boolean)
    .sort();
  if (keys.length === 0) return shortDate(weekend?.dateKey);
  const first = keys[0];
  const last = keys[keys.length - 1];
  if (first === last) return shortDate(first);
  return `${shortDate(first)} – ${shortDate(last)}`;
}

function weekendStatusLabel(status) {
  if (status === 'final') return '已完赛';
  if (status === 'live') return '进行中';
  return '未开始';
}

function sessionStatusLabel(session) {
  if (session?.status === 'final') return '✓ 已结束';
  if (session?.status === 'live') return '进行中';
  return session?.time || '待定';
}

function buildSessionEvent(weekend, session) {
  const sessionKey = session?.key || '';
  const round = weekend?.round;
  return {
    sport: 'f1',
    id: session?.id || `f1-${weekend?.id}-${sessionKey}`,
    stage: `Round ${round} · ${session?.label || session?.abbr || ''}`.trim(),
    headline: `${weekend?.name || ''} · ${session?.label || session?.abbr || ''}`.trim(),
    circuit: weekend?.circuit,
    venue: weekend?.venue,
    time: session?.time,
    dateKey: session?.dateKey || weekend?.dateKey,
    startTime: session?.startTime,
    status: session?.status,
    kicker: weekend?.name,
    broadcast: null,
  };
}

// -------------------------------------------------------------
// Page header: same brand/theme chrome as the schedule page.
// -------------------------------------------------------------
function F1Header() {
  return (
    <header className="sb-header-wrap">
      <div className="sb-container sb-header">
        <a className="sb-brand sb-brand-link" href="/" title="返回赛程">
          <span className="sb-brand-logo" aria-hidden="true">
            <PixelTennisBallIcon />
          </span>
          <span className="sb-brand-text">
            <span className="sb-brand-name">看球啦</span>
            <span className="sb-brand-sub">SportsBoard</span>
          </span>
        </a>
        <div className="sb-header-controls">
          <a
            className="sb-icon-btn sb-page-link"
            href="/"
            title="返回赛程"
            aria-label="返回赛程"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" shapeRendering="crispEdges" aria-hidden="true">
              <rect x="2" y="3" width="12" height="2" />
              <rect x="2" y="4" width="2" height="9" />
              <rect x="12" y="4" width="2" height="9" />
              <rect x="2" y="11" width="12" height="2" />
              <rect x="5" y="6" width="2" height="2" />
              <rect x="9" y="6" width="2" height="2" />
              <rect x="5" y="9" width="2" height="2" />
              <rect x="9" y="9" width="2" height="2" />
            </svg>
          </a>
          <ThemeSwitcher />
        </div>
      </div>
    </header>
  );
}

function Podium({ podium, winner }) {
  const places = Array.isArray(podium) ? podium.filter(Boolean) : [];
  if (places.length === 0 && !winner) return null;
  const items = places.length > 0
    ? places
    : [{ position: 1, name: winner?.name, country: winner?.country }];
  return (
    <div className="sb-f1-podium">
      {items.map((entry, index) => (
        <span className="sb-f1-podium-item" data-position={entry.position ?? index + 1} key={`${entry.position || index}-${entry.name || ''}`}>
          <span className="sb-f1-podium-pos">{entry.position ?? index + 1}</span>
          <span className="sb-f1-podium-name">{entry.name || entry.shortName || '待定'}</span>
          {entry.country && <span className="sb-f1-podium-country">{entry.country}</span>}
        </span>
      ))}
    </div>
  );
}

function SessionChips({ weekend, onSelectSession }) {
  const sessions = Array.isArray(weekend?.sessions) ? weekend.sessions : [];
  return (
    <div className="sb-f1-sessions">
      {sessions.map((session, index) => (
        <button
          type="button"
          className="sb-f1-session"
          data-status={session?.status || 'upcoming'}
          data-final={session?.status === 'final' ? 'true' : undefined}
          key={`${session?.key || 'session'}-${index}`}
          onClick={() => onSelectSession(weekend, session)}
          title={`${weekend?.name || ''} · ${session?.label || ''} · ${weekendStatusLabel(session?.status)}`}
        >
          <span className="sb-f1-session-label">{session?.abbr || session?.label || 'Session'}</span>
          <span className="sb-f1-session-time">{sessionStatusLabel(session)}</span>
        </button>
      ))}
    </div>
  );
}

function WeekendCard({ weekend, onSelectSession }) {
  const status = weekend?.status || 'upcoming';
  const podium = Array.isArray(weekend?.podium) ? weekend.podium : [];
  return (
    <article className="sb-f1-weekend" data-status={status}>
      <div className="sb-f1-weekend-head">
        <span className="sb-f1-round">R{weekend?.round ?? '-'}</span>
        <div className="sb-f1-weekend-info">
          <div className="sb-f1-weekend-name">{weekend?.name || weekend?.shortName || '待定'}</div>
          <div className="sb-f1-weekend-meta">
            <span>{weekend?.circuit || '—'}</span>
            <span>·</span>
            <span>{weekendDateRange(weekend) || '—'}</span>
            <span>·</span>
            <span>{weekendStatusLabel(status)}</span>
          </div>
        </div>
      </div>
      {status === 'final' && (podium.length > 0 || weekend?.winner) && (
        <Podium podium={podium} winner={weekend.winner} />
      )}
      <SessionChips weekend={weekend} onSelectSession={onSelectSession} />
    </article>
  );
}

function StandingsPanel({ standings }) {
  const [tab, setTab] = React.useState('drivers');
  const isDrivers = tab === 'drivers';
  const rows = isDrivers ? standings?.drivers : standings?.constructors;
  const list = Array.isArray(rows) ? rows : [];
  return (
    <section className="sb-f1-standings-panel">
      <div className="sb-f1-standings-tabs" role="tablist" aria-label="积分榜切换">
        <button
          type="button"
          role="tab"
          aria-selected={isDrivers}
          className={isDrivers ? 'active' : ''}
          onClick={() => setTab('drivers')}
        >
          车手积分榜
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={!isDrivers}
          className={!isDrivers ? 'active' : ''}
          onClick={() => setTab('constructors')}
        >
          车队积分榜
        </button>
      </div>
      {list.length === 0 ? (
        <div className="sb-f1-standings-empty">暂无数据</div>
      ) : (
        <table className="sb-f1-standings-table">
          <thead>
            <tr>
              <th>#</th>
              <th>{isDrivers ? '车手' : '车队'}</th>
              <th>积分</th>
            </tr>
          </thead>
          <tbody>
            {list.map((row, index) => (
              <tr key={`${row?.rank ?? index}-${row?.name || row?.shortName || ''}`}>
                <td>{row?.rank ?? index + 1}</td>
                <td>{row?.name || row?.shortName || '待定'}</td>
                <td>{row?.points ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export default function F1Page() {
  const query = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
  const requestedYear = useMemo(() => {
    const raw = query?.get('year') || '';
    return /^\d{4}$/.test(raw) ? Number(raw) : null;
  }, [query]);

  const [seasonData, setSeasonData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selectedEvent, setSelectedEvent] = useState(null);

  const fetchSeason = useCallback(async (options = {}) => {
    const silent = options.silent === true;
    try {
      if (!silent) setLoading(true);
      setError(null);
      const params = new URLSearchParams();
      if (requestedYear) params.set('year', String(requestedYear));
      const url = `/api/f1/season${params.toString() ? `?${params.toString()}` : ''}`;
      const resp = await fetch(url);
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || data.error) {
        throw new Error(data.message || `HTTP ${resp.status}`);
      }
      setSeasonData(data);
    } catch (err) {
      setError({ message: err.message || '无法连接 F1 数据服务' });
    } finally {
      setLoading(false);
    }
  }, [requestedYear]);

  useEffect(() => {
    fetchSeason();
    const timer = setInterval(() => fetchSeason({ silent: true }), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [fetchSeason]);

  const year = seasonData?.year || requestedYear || DEFAULT_YEAR;
  useEffect(() => {
    document.title = `F1 ${year} 赛季 · 看球啦`;
  }, [year]);

  const weekends = useMemo(() => {
    const list = Array.isArray(seasonData?.weekends) ? [...seasonData.weekends] : [];
    list.sort((a, b) => (Number(a?.round) || 0) - (Number(b?.round) || 0));
    return list;
  }, [seasonData]);
  const standings = seasonData?.standings || null;
  const completedCount = weekends.filter((weekend) => weekend?.status === 'final').length;
  const hasData = weekends.length > 0;

  const openSession = (weekend, session) => {
    if (!session) return;
    setSelectedEvent(buildSessionEvent(weekend, session));
  };

  return (
    <div className="sb-f1-page">
      <F1Header />

      <main className="sb-container" style={{ flex: 1 }}>
        <section className="sb-f1-hero">
          <div className="vd-eyebrow sb-f1-eyebrow">一级方程式 · 赛季回顾</div>
          <h1 className="sb-f1-title">F1 {year} 赛季</h1>
          <div className="sb-f1-meta">
            <span>已完赛 {completedCount} / 共 {weekends.length || '—'} 站</span>
            <span>更新于 {formatTime(seasonData?.fetchedAt)}</span>
            <span>每 10 分钟自动刷新</span>
            <a className="sb-f1-pitwall-link" href="/f1/pitwall">打开 Pit Wall →</a>
          </div>
        </section>

        {loading && !hasData ? (
          <div className="sb-f1-loading" aria-live="polite">
            <div className="sb-skeleton" style={{ height: 34, width: '40%', marginBottom: 18 }} />
            <div className="sb-skeleton" style={{ height: 420 }} />
          </div>
        ) : error && !hasData ? (
          <div className="sb-f1-error">
            <div className="sb-f1-error-title">无法加载 F1 赛季数据</div>
            <div className="sb-f1-error-sub">{error.message}</div>
            <button className="sb-empty-btn" type="button" onClick={() => fetchSeason()}>
              重新加载
            </button>
          </div>
        ) : !hasData ? (
          <div className="sb-f1-empty">暂无 F1 赛季数据</div>
        ) : (
          <div className="sb-f1-layout">
            <div className="sb-f1-weekends">
              {weekends.map((weekend, index) => (
                <WeekendCard
                  key={`${weekend?.id || 'weekend'}-${weekend?.round ?? index}`}
                  weekend={weekend}
                  onSelectSession={openSession}
                />
              ))}
            </div>
            <aside className="sb-f1-standings">
              <StandingsPanel standings={standings} />
            </aside>
          </div>
        )}
      </main>

      <footer className="sb-foot">
        <div className="sb-container">
          <p>
            看球啦 · F1 {year} 赛季 · 数据更新于 {formatTime(seasonData?.fetchedAt)} · 每 10 分钟自动刷新
          </p>
        </div>
      </footer>

      {selectedEvent && (
        <React.Suspense fallback={null}>
          <DetailPanel event={selectedEvent} onClose={() => setSelectedEvent(null)} />
        </React.Suspense>
      )}
    </div>
  );
}
