import React, { useCallback, useEffect, useState } from 'react';
import { cachedLogoUrl, displayTeamName, formatTime } from './shared-helpers.jsx';
import { PixelTennisBallIcon, ThemeSwitcher } from './variant-d.jsx';

const POLL_INTERVAL_MS = 300_000;

const ZONE_ORDER = ['playoff', 'playin', 'lottery'];
const ZONE_LABELS = {
  playoff: '季后赛',
  playin: '附加赛',
  lottery: '乐透区',
};

// Display order: Western Conference on the left, Eastern on the right.
const CONFERENCE_DISPLAY_ORDER = ['West', 'East'];

function orderConferences(conferences) {
  const rank = (conference) => {
    const index = CONFERENCE_DISPLAY_ORDER.indexOf(String(conference?.abbreviation || ''));
    return index === -1 ? CONFERENCE_DISPLAY_ORDER.length : index;
  };
  return [...conferences].sort((a, b) => rank(a) - rank(b));
}

function getZone(rank) {
  if (rank <= 6) return 'playoff';
  if (rank <= 10) return 'playin';
  return 'lottery';
}

function formatWinPercent(team) {
  if (team?.winPercentText) return team.winPercentText;
  const value = Number(team?.winPercent);
  if (Number.isFinite(value)) return `${(value * 100).toFixed(1)}%`;
  return '-';
}

function streakResult(team) {
  const streak = String(team?.streak || '').toUpperCase();
  if (streak.startsWith('W')) return 'W';
  if (streak.startsWith('L')) return 'L';
  return undefined;
}

function diffSign(team) {
  const value = Number(team?.differentialValue);
  if (Number.isFinite(value)) {
    if (value > 0) return 'positive';
    if (value < 0) return 'negative';
    return 'neutral';
  }
  const text = String(team?.differential || '').trim();
  if (text.startsWith('+')) return 'positive';
  if (text.startsWith('-')) return 'negative';
  return 'neutral';
}

function displayStandingsTeam(team) {
  return displayTeamName({ name: team?.name || team?.shortName, code: team?.abbreviation })
    || team?.name
    || team?.shortName
    || '待定';
}

// -------------------------------------------------------------
// Page header: same brand/theme chrome as the schedule page.
// -------------------------------------------------------------
function StandingsHeader() {
  return (
    <header className="sb-header-wrap sb-standings-header">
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

function StandingsLoading() {
  return (
    <div className="sb-standings-loading" aria-live="polite">
      <div className="sb-skeleton" style={{ height: 34, width: '45%', marginBottom: 18 }} />
      <div className="sb-skeleton" style={{ height: 360 }} />
    </div>
  );
}

function StandingsError({ error, onRetry }) {
  return (
    <div className="sb-standings-error">
      <div className="sb-standings-error-title">无法加载排名数据</div>
      <div className="sb-standings-error-sub">{error?.message || '请稍后重试'}</div>
      <button className="sb-empty-btn" type="button" onClick={onRetry}>
        重新加载
      </button>
    </div>
  );
}

function StreakCell({ team }) {
  const result = streakResult(team);
  const text = team?.streakText || team?.streak || '-';
  return (
    <td className="sb-standings-streak" data-result={result}>{text}</td>
  );
}

function StandingsTable({ conference }) {
  const teams = Array.isArray(conference?.teams) ? conference.teams : [];
  return (
    <div className="sb-standings-table-wrap">
      <table className="sb-standings-table">
        <thead>
          <tr>
            <th className="sb-standings-rank">#</th>
            <th>球队</th>
            <th>胜-负</th>
            <th>胜率</th>
            <th>胜差</th>
            <th className="sb-standings-l10-head">近10场</th>
            <th>连续</th>
            <th>净胜</th>
          </tr>
        </thead>
        <tbody>
          {teams.map((team, index) => {
            const rank = Number(team?.seed ?? team?.rank ?? index + 1);
            const zone = getZone(rank);
            const showDivider = (rank === 6 || rank === 10) && index < teams.length - 1;
            const diffClass = diffSign(team);
            return (
              <React.Fragment key={team?.abbreviation || team?.name || index}>
                <tr
                  className="sb-standings-row"
                  data-zone={zone}
                >
                  <td className="sb-standings-rank">{rank}</td>
                  <td className="sb-standings-team">
                    {team?.logo && (
                      <img
                        className="sb-standings-team-logo"
                        src={cachedLogoUrl(team.logo)}
                        alt=""
                        loading="lazy"
                        onError={(e) => { e.currentTarget.style.display = 'none'; }}
                      />
                    )}
                    <span className="sb-standings-team-name">{displayStandingsTeam(team)}</span>
                    {team?.abbreviation && (
                      <span className="sb-standings-team-code">{team.abbreviation}</span>
                    )}
                  </td>
                  <td className="sb-standings-wl">{team?.wins ?? '-'}-{team?.losses ?? '-'}</td>
                  <td className="sb-standings-pct">{formatWinPercent(team)}</td>
                  <td className="sb-standings-gb">{team?.gamesBehind ?? '-'}</td>
                  <td className="sb-standings-l10">{team?.lastTen || '-'}</td>
                  <StreakCell team={team} />
                  <td
                    className={`sb-standings-diff ${diffClass}`}
                    data-sign={diffClass}
                  >
                    {team?.differential ?? '-'}
                  </td>
                </tr>
                {showDivider && (
                  <tr className="sb-standings-divider" aria-hidden="true">
                    <td colSpan={8} />
                  </tr>
                )}
              </React.Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function StandingsConference({ conference }) {
  const englishName = conference?.englishName || '';
  return (
    <section className="sb-standings-conf">
      <div className="sb-standings-conf-head">
        <span className="sb-standings-conf-name">{conference?.name || '联盟'}</span>
        {englishName && <span className="sb-standings-conf-sub">{englishName}</span>}
      </div>
      <StandingsTable conference={conference} />
    </section>
  );
}

export default function StandingsPage() {
  const [standings, setStandings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchStandings = useCallback(async (options = {}) => {
    const silent = options.silent === true;
    try {
      if (!silent) setLoading(true);
      setError(null);
      const resp = await fetch('/api/standings?sport=nba');
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || data.error) {
        throw new Error(data.message || `HTTP ${resp.status}`);
      }
      setStandings(data);
    } catch (err) {
      setError({ message: err.message || '无法连接排名服务' });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchStandings();
    const timer = setInterval(() => fetchStandings({ silent: true }), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [fetchStandings]);

  useEffect(() => {
    document.title = 'NBA 东西部排名 · 看球啦';
  }, []);

  const conferences = orderConferences(
    Array.isArray(standings?.conferences) ? standings.conferences : []
  );
  const seasonLabel = standings?.season?.label || standings?.season?.displayName || '';
  const hasData = conferences.length > 0;

  return (
    <div className="sb-standings-page">
      <StandingsHeader />

      <main className="sb-container" style={{ flex: 1 }}>
        <section className="sb-standings-hero">
          <div className="sb-standings-eyebrow">NBA · 常规赛排名</div>
          <h1 className="sb-standings-title">NBA 东西部排名</h1>
          <div className="sb-standings-meta">
            {seasonLabel && <span>{seasonLabel}</span>}
            <span>更新于 {formatTime(standings?.fetchedAt)}</span>
            <span>每 5 分钟检查更新</span>
          </div>
        </section>

        {loading && !hasData ? (
          <StandingsLoading />
        ) : error && !hasData ? (
          <StandingsError error={error} onRetry={fetchStandings} />
        ) : !hasData ? (
          <div className="sb-standings-empty">暂无排名数据</div>
        ) : (
          <>
            <div className="sb-standings-grid">
              {conferences.map((conference, index) => (
                <StandingsConference
                  key={conference?.abbreviation || conference?.name || index}
                  conference={conference}
                />
              ))}
            </div>
            <div className="sb-standings-legend">
              {ZONE_ORDER.map((zone) => (
                <span className={`sb-standings-legend-item ${zone}`} key={zone} data-zone={zone}>
                  <span className="sb-standings-legend-dot" aria-hidden="true" />
                  {zone === 'playoff' ? '1-6 ' : zone === 'playin' ? '7-10 ' : '11-15 '}
                  {ZONE_LABELS[zone]}
                </span>
              ))}
            </div>
          </>
        )}
      </main>

      <footer className="sb-foot">
        <div className="sb-container">
          <p>
            看球啦 · NBA 东西部排名 · 数据更新于 {formatTime(standings?.fetchedAt)} · 每 5 分钟检查更新
          </p>
        </div>
      </footer>
    </div>
  );
}
