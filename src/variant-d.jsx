// =============================================================
// 变体 D · SportsBoard Dashboard
// 布局: 左侧筛选 + 顶部日期 Tab + Hero Card + 卡片网格
// 暗色运动风 · 响应式 (桌面 + 移动)
// =============================================================

import React from 'react';
import { SPORTS, TEAMS } from './metadata.jsx';

const SPORT_FILTER_ORDER = ['nba', 'mlb', 'wc', 'tennis', 'f1'];

// =============================================================
// 根组件
// =============================================================
const VariantD = function VariantD() {
  const [scheduleData, setScheduleData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState(null);
  const [lastFetchAt, setLastFetchAt] = React.useState(null);
  const [filter, setFilter] = React.useState({
    sports: new Set(),       // 空 = 全部
    statuses: new Set(),     // 空 = 全部
  });
  const [activeDay, setActiveDay] = React.useState(0);
  const [selected, setSelected] = React.useState(null);
  const [sidebarOpen, setSidebarOpen] = React.useState(false);

  const fetchSchedule = React.useCallback(async (options = {}) => {
    const silent = options.silent === true;
    try {
      if (!silent) setLoading(true);
      setError(null);
      const resp = await fetch('/api/schedule?days=3');
      const detail = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        const apiError = new Error(detail.message || `HTTP ${resp.status}`);
        apiError.httpStatus = detail.httpStatus || resp.status;
        throw apiError;
      }
      setScheduleData(detail);
      setLastFetchAt(new Date().toISOString());
    } catch (err) {
      setError({
        message: err.message || '无法加载赛事数据',
        httpStatus: err.httpStatus,
        time: new Date().toISOString(),
      });
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    fetchSchedule();
  }, [fetchSchedule]);

  const hasLive = scheduleData?.hasLive === true;
  React.useEffect(() => {
    const interval = hasLive ? 60_000 : 300_000;
    const timer = setInterval(() => fetchSchedule({ silent: true }), interval);
    return () => clearInterval(timer);
  }, [fetchSchedule, hasLive]);

  const days = scheduleData?.days || [];
  const eventsByDay = scheduleData?.eventsByDay || {};
  const day = days[activeDay] || days[0];
  const allEvents = day ? (eventsByDay[day.key] || []) : [];

  React.useEffect(() => {
    if (days.length > 0 && activeDay >= days.length) setActiveDay(0);
  }, [activeDay, days.length]);

  // 按运动 / 状态统计
  const sportCounts = React.useMemo(() => {
    const c = {};
    allEvents.forEach((e) => { c[e.sport] = (c[e.sport] || 0) + 1; });
    return c;
  }, [allEvents]);

  const statusCounts = React.useMemo(() => ({
    live: allEvents.filter((e) => e.status === 'live').length,
    upcoming: allEvents.filter((e) => e.status === 'upcoming').length,
    final: allEvents.filter((e) => e.status === 'final').length,
  }), [allEvents]);

  // 过滤
  const filtered = allEvents.filter((e) => {
    if (filter.sports.size > 0 && !filter.sports.has(e.sport)) return false;
    if (filter.statuses.size > 0 && !filter.statuses.has(e.status)) return false;
    return true;
  });

  // 排序: live > upcoming(时间近) > final(时间远)
  const sorted = [...filtered].sort((a, b) => {
    const rank = { live: 0, upcoming: 1, final: 2 };
    if (rank[a.status] !== rank[b.status]) return rank[a.status] - rank[b.status];
    if (a.status === 'upcoming') return (a.time || '').localeCompare(b.time || '');
    return 0;
  });

  const heroEvents = sorted.filter((e) => e.heroEligible || e.tier === 'hero');
  const heroIds = new Set(heroEvents.map((e) => e.id));
  const rest = sorted.filter((e) => !heroIds.has(e.id));

  const toggleSport = (key) => {
    setFilter((f) => {
      const next = new Set(f.sports);
      if (next.has(key)) next.delete(key); else next.add(key);
      return { ...f, sports: next };
    });
  };
  const toggleStatus = (key) => {
    setFilter((f) => {
      const next = new Set(f.statuses);
      if (next.has(key)) next.delete(key); else next.add(key);
      return { ...f, statuses: next };
    });
  };
  const clearAll = () => setFilter({ sports: new Set(), statuses: new Set() });

  if (error && !scheduleData) {
    return <ErrorPanel error={error} onRetry={() => fetchSchedule()} lastFetchAt={lastFetchAt} />;
  }

  if (loading && !scheduleData) {
    return <LoadingSkeleton />;
  }

  return (
    <div className="vd-root">
      <TopBar
        onMenu={() => setSidebarOpen(true)}
        activeDay={day}
        liveCount={statusCounts.live}
        loading={loading}
      />

      <div className="vd-body">
        {/* 桌面端侧边栏 (移动端通过 portal-like 覆盖层) */}
        <Sidebar
          filter={filter}
          toggleSport={toggleSport}
          toggleStatus={toggleStatus}
          clearAll={clearAll}
          sportCounts={sportCounts}
          statusCounts={statusCounts}
          totalCount={allEvents.length}
          sourceSummary={getSourceSummary(scheduleData)}
          open={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
        />

        <main className="vd-main">
          <DateTabs
            days={days}
            active={activeDay}
            onSelect={setActiveDay}
            eventCounts={days.map((d) => (eventsByDay[d.key] || []).length)}
          />

          {sorted.length === 0 ? (
            <EmptyState onClear={clearAll} />
          ) : (
            <>
              {heroEvents.length > 0 && (
                <section className="vd-hero-stack">
                  {heroEvents.map((e) => (
                    <HeroCard key={e.id} event={e} onClick={() => setSelected(e)} />
                  ))}
                </section>
              )}

              {rest.length > 0 && (
                <section className="vd-grid-section">
                  <div className="vd-grid-head">
                    <span className="vd-eyebrow">
                      {heroEvents.length > 0 ? '同日其他' : '赛事列表'} · {rest.length} 场
                    </span>
                    <span className="vd-eyebrow vd-eyebrow-muted">按状态排序</span>
                  </div>
                  <div className="vd-grid">
                    {rest.map((e) => (
                      <EventCard key={e.id} event={e} onClick={() => setSelected(e)} />
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </main>
      </div>

      <Footer scheduleData={scheduleData} lastFetchAt={lastFetchAt} />

      {selected && <DetailPanel event={selected} onClose={() => setSelected(null)} />}
    </div>
  );
};

export default VariantD;

// =============================================================
// Loading / Error states
// =============================================================
function LoadingSkeleton() {
  return (
    <div className="vd-root vd-loading-root">
      <header className="vd-topbar">
        <div className="vd-brand">
          <div className="vd-brand-mark">SK</div>
          <div className="vd-brand-text">
            <div className="vd-brand-name">SportsBoard</div>
            <div className="vd-brand-sub">正在加载赛事数据</div>
          </div>
        </div>
        <ThemeToggle />
      </header>
      <main className="vd-loading-main">
        <div className="vd-loading-line vd-loading-line-wide" />
        <div className="vd-loading-tabs">
          <div /><div /><div />
        </div>
        <div className="vd-loading-hero" />
        <div className="vd-loading-grid">
          <div /><div /><div />
        </div>
      </main>
    </div>
  );
}

function ErrorPanel({ error, onRetry, lastFetchAt }) {
  return (
    <div className="vd-error-root">
      <div className="vd-error-card">
        <div className="vd-error-icon">⚠</div>
        <h2 className="vd-error-title">无法加载赛事数据</h2>
        <p className="vd-error-reason">{error.message}</p>
        <div className="vd-error-meta">
          <span>HTTP {error.httpStatus || '-'}</span>
          <span>·</span>
          <span>{formatTime(error.time)}</span>
          {lastFetchAt && (
            <>
              <span>·</span>
              <span>上次成功 {formatTime(lastFetchAt)}</span>
            </>
          )}
        </div>
        <button className="vd-error-retry" onClick={onRetry}>
          重试
        </button>
      </div>
    </div>
  );
}

// =============================================================
// 顶栏
// =============================================================
function TopBar({ onMenu, activeDay, liveCount, loading }) {
  return (
    <header className="vd-topbar">
      <div className="vd-topbar-left">
        <button className="vd-menu-btn" onClick={onMenu} aria-label="打开菜单">
          <span className="vd-menu-icon">
            <span /><span /><span />
          </span>
        </button>
        <div className="vd-brand">
          <div className="vd-brand-mark">SK</div>
          <div className="vd-brand-text">
            <div className="vd-brand-name">SportsBoard</div>
            <div className="vd-brand-sub">每日 3 日预报 · 全球赛事</div>
          </div>
        </div>
      </div>

      <div className="vd-topbar-center">
        <div className="vd-pill">
          <span className="vd-pill-label">{activeDay.label}</span>
          <span className="vd-pill-sep">·</span>
          <span className="vd-pill-day">{activeDay.dayNum} {activeDay.month}</span>
          <span className="vd-pill-sep">·</span>
          <span className="vd-pill-wd">{activeDay.weekday}</span>
        </div>
      </div>

      <div className="vd-topbar-right">
        {loading && (
          <div className="vd-refresh-pill">
            <span className="vd-refresh-dot" />
            <span>更新中</span>
          </div>
        )}
        {liveCount > 0 && (
          <div className="vd-live-pill">
            <span className="vd-live-dot" />
            <span className="vd-live-num">{liveCount}</span>
            <span className="vd-live-text">LIVE</span>
          </div>
        )}
        <ThemeToggle />
      </div>
    </header>
  );
}

// =============================================================
// 侧边栏
// =============================================================
function Sidebar({ filter, toggleSport, toggleStatus, clearAll, sportCounts, statusCounts, totalCount, sourceSummary, open, onClose }) {
  const activeCount = filter.sports.size + filter.statuses.size;
  return (
    <>
      {/* 移动端遮罩 */}
      <div
        className={'vd-overlay' + (open ? ' vd-overlay-open' : '')}
        onClick={onClose}
      />
      <aside className={'vd-sidebar' + (open ? ' vd-sidebar-open' : '')}>
        <div className="vd-side-section">
          <div className="vd-side-head">
            <span className="vd-eyebrow">筛选</span>
            {activeCount > 0 && (
              <button className="vd-clear" onClick={clearAll}>
                清除 {activeCount}
              </button>
            )}
          </div>
          <div className="vd-side-stat">
            <div className="vd-side-stat-num">{totalCount}</div>
            <div className="vd-side-stat-label">今日总场数</div>
          </div>
        </div>

        <div className="vd-side-section">
          <div className="vd-side-label">运动</div>
          <ul className="vd-sport-list">
            {SPORT_FILTER_ORDER.map((key) => {
              const s = SPORTS[key];
              const count = sportCounts[key] || 0;
              const active = filter.sports.has(key);
              const disabled = count === 0;
              return (
                <li key={key}>
                  <button
                    className={'vd-sport-item' + (active ? ' vd-active' : '') + (disabled ? ' vd-disabled' : '')}
                    onClick={() => !disabled && toggleSport(key)}
                    disabled={disabled}
                  >
                    <span className="vd-sport-mark" style={{ background: s.color }} />
                    <span className="vd-sport-icon">{s.icon}</span>
                    <span className="vd-sport-name">{s.name}</span>
                    <span className="vd-sport-count">{count}</span>
                    <span className="vd-sport-check">
                      {active && <CheckIcon />}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        <div className="vd-side-section">
          <div className="vd-side-label">状态</div>
          <div className="vd-status-grid">
            <StatusChip
              label="Live"
              count={statusCounts.live}
              active={filter.statuses.has('live')}
              onClick={() => toggleStatus('live')}
              variant="live"
            />
            <StatusChip
              label="即将开赛"
              count={statusCounts.upcoming}
              active={filter.statuses.has('upcoming')}
              onClick={() => toggleStatus('upcoming')}
              variant="upcoming"
            />
            <StatusChip
              label="已结束"
              count={statusCounts.final}
              active={filter.statuses.has('final')}
              onClick={() => toggleStatus('final')}
              variant="final"
            />
          </div>
        </div>

        <div className="vd-side-foot">
          <div className="vd-eyebrow">数据来源</div>
          <div className="vd-foot-line">{sourceSummary.primary}</div>
          <div className="vd-foot-line vd-foot-mute">{sourceSummary.secondary}</div>
        </div>
      </aside>
    </>
  );
}

function StatusChip({ label, count, active, onClick, variant }) {
  return (
    <button
      className={'vd-status-chip vd-status-' + variant + (active ? ' vd-active' : '') + (count === 0 ? ' vd-disabled' : '')}
      onClick={onClick}
      disabled={count === 0}
    >
      <span className="vd-status-num">{count}</span>
      <span className="vd-status-label">{label}</span>
    </button>
  );
}

function CheckIcon() {
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden="true">
      <path d="M1.5 5L4 7.5L8.5 2.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

// =============================================================
// 日期 Tab (顶部)
// =============================================================
function DateTabs({ days, active, onSelect, eventCounts }) {
  return (
    <div className="vd-tabs-wrap" role="tablist">
      {days.map((d, i) => {
        const count = eventCounts[i];
        return (
          <button
            key={d.key}
            role="tab"
            aria-selected={active === i}
            className={'vd-tab' + (active === i ? ' vd-active' : '')}
            onClick={() => onSelect(i)}
          >
            <div className="vd-tab-day-row">
              <span className="vd-tab-num">{d.dayNum}</span>
              <div className="vd-tab-meta">
                <span className="vd-tab-month">{d.month}</span>
                <span className="vd-tab-wd">{d.date}</span>
              </div>
            </div>
            <div className="vd-tab-foot">
              <span className="vd-tab-label">{d.label}</span>
              <span className="vd-tab-sep">·</span>
              <span className="vd-tab-weekday">{d.weekday}</span>
            </div>
            <div className="vd-tab-count">{count} 场</div>
            <span className="vd-tab-indicator" />
          </button>
        );
      })}
    </div>
  );
}

// =============================================================
// Hero Card (大卡片)
// =============================================================
function HeroCard({ event, onClick }) {
  const sport = SPORTS[event.sport];
  const color = getSportColor(event);
  return (
    <article
      className="vd-hero"
      onClick={onClick}
      style={{
        '--accent': color,
        '--accent-soft': hexToRgba(color, 0.18),
        '--accent-faint': hexToRgba(color, 0.08),
      }}
    >
      <div className="vd-hero-bg" />
      <div className="vd-hero-content">
        <div className="vd-hero-head">
          <div className="vd-hero-kicker">
            <span className="vd-hero-kicker-dot" />
            <span>{event.kicker || getSportName(event)}</span>
          </div>
          <div className="vd-hero-right">
            {event.status === 'live' && (
              <div className="vd-hero-live">
                <span className="vd-live-dot" />
                <span className="vd-hero-clock">{event.clock}</span>
                <span className="vd-hero-live-text">LIVE</span>
              </div>
            )}
            {event.status === 'upcoming' && (
              <div className="vd-hero-time">
                <span className="vd-eyebrow vd-eyebrow-on-accent">开赛</span>
                <span className="vd-hero-time-val">{event.time}</span>
              </div>
            )}
            {event.status === 'final' && (
              <div className="vd-hero-final">
                <span className="vd-eyebrow vd-eyebrow-on-accent">终场</span>
              </div>
            )}
          </div>
        </div>

        <div className="vd-hero-body">
          {event.sport === 'f1' ? (
            <F1HeroBody event={event} color={color} />
          ) : event.sport === 'tennis' ? (
            <TennisHeroBody event={event} color={color} />
          ) : (
            <MatchupHeroBody event={event} color={color} />
          )}
        </div>

        {event.story && event.sport !== 'tennis' && (
          <p className="vd-hero-story">"{event.story}"</p>
        )}

        <div className="vd-hero-foot">
          <div className="vd-hero-meta">
            <span className="vd-hero-venue">
              <PinIcon />
              {event.venue || event.circuit}
            </span>
            {event.broadcast && event.broadcast.length > 0 && (
              <span className="vd-hero-broadcast">
                <TvIcon />
                {event.broadcast.slice(0, 3).join(' · ')}
              </span>
            )}
          </div>
          <button className="vd-hero-cta">
            详情
            <ArrowIcon />
          </button>
        </div>
      </div>
    </article>
  );
}

function MatchupHeroBody({ event, color }) {
  const live = event.status === 'live';
  const isFinal = event.status === 'final';
  const hasScore = event.away.score !== undefined && event.away.score !== null
    && event.home.score !== undefined && event.home.score !== null;
  return (
    <div className="vd-hero-matchup">
      <HeroTeam team={event.away} score={event.away.score} color={color} live={live} position="away" />
      <div className="vd-hero-matchup-center">
        {hasScore ? (
          <div className="vd-hero-matchup-score">
            <span className={'vd-hero-matchup-num' + (live ? ' vd-hero-matchup-num-live' : '')}>{event.away.score}</span>
            <span className="vd-hero-matchup-sep">–</span>
            <span className={'vd-hero-matchup-num' + (live ? ' vd-hero-matchup-num-live' : '')}>{event.home.score}</span>
          </div>
        ) : (
          <>
            <span className="vd-hero-vs-line" />
            <span className="vd-hero-vs-text">VS</span>
            <span className="vd-hero-vs-line" />
          </>
        )}
        {(live || isFinal) && event.linescores && event.linescores.away && event.linescores.away.length > 0 && (
          <div className="vd-hero-matchup-lines">
            {event.linescores.away.map((v, i) => (
              <span key={`away-${i}`} className="vd-hero-matchup-line-cell">{v}</span>
            ))}
            <span className="vd-hero-matchup-line-sep" />
            {event.linescores.home.map((v, i) => (
              <span key={`home-${i}`} className="vd-hero-matchup-line-cell">{v}</span>
            ))}
          </div>
        )}
        {live && event.clock && (
          <div className="vd-hero-matchup-clock">{event.clock}</div>
        )}
      </div>
      <HeroTeam team={event.home} score={event.home.score} color={color} live={live} position="home" />
    </div>
  );
}

function HeroTeam({ team, score, color, live, position }) {
  return (
    <div className={'vd-hero-team vd-hero-team-' + position}>
      <TeamLogo team={team} className="vd-hero-team-mark" color={color} />
      <div className="vd-hero-team-info">
        <div className="vd-hero-team-name">{team.name}</div>
        <div className="vd-hero-team-sub">
          {team.city && <span>{team.city}</span>}
          {team.record && <span className="vd-hero-team-dot">·</span> && <span>{team.record}</span>}
          {team.rank && <span className="vd-hero-team-dot">·</span> && <span>#{team.rank}</span>}
        </div>
      </div>
    </div>
  );
}

function TennisHeroBody({ event, color }) {
  const sets = event.sets;
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const currentSet = event.currentSet;
  if (!sets || !sets.away || sets.away.length === 0) {
    return (
      <div className="vd-hero-tennis">
        <TennisHeroPlayer player={event.away} color={color} />
        <div className="vd-hero-vs vd-hero-vs-small">
          <span className="vd-hero-vs-line" />
          <span className="vd-hero-vs-text">VS</span>
          <span className="vd-hero-vs-line" />
        </div>
        <TennisHeroPlayer player={event.home} color={color} />
      </div>
    );
  }
  return (
    <div className="vd-hero-tennis">
      <div className="vd-hero-tennis-side">
        <TennisHeroPlayer player={event.away} color={color} />
      </div>
      <TennisScoreboard
        sets={sets}
        setsWon={setsWon}
        currentSet={currentSet}
        live={event.status === 'live'}
        color={color}
        compact
      />
      <div className="vd-hero-tennis-side">
        <TennisHeroPlayer player={event.home} color={color} />
      </div>
    </div>
  );
}

function TennisHeroPlayer({ player }) {
  return (
    <div className="vd-hero-tennis-player">
      <div className="vd-hero-team-name" style={{ fontSize: 20 }}>{player.name}</div>
      <div className="vd-hero-team-sub">#{player.rank} · {player.tour === 'wta' ? 'WTA' : 'ATP'}</div>
    </div>
  );
}

// ----- Tennis set scoreboard -----
// Used by hero, card and detail panel. The `currentSet` object indicates which
// set is in progress (used for highlighting + showing the running score big).
function TennisScoreboard({ sets, setsWon, currentSet, live, color, compact, dense }) {
  const setCount = Math.max(sets.away.length, sets.home.length);
  const cells = [];
  for (let i = 0; i < setCount; i++) {
    const a = sets.away[i] || { value: 0, winner: null };
    const h = sets.home[i] || { value: 0, winner: null };
    const isCurrent = currentSet && currentSet.setNumber === i + 1;
    const awayWon = a.winner === true;
    const homeWon = h.winner === true;
    cells.push(
      <div
        key={`set-${i}`}
        className={
          'vd-ts-cell' + (isCurrent ? ' vd-ts-current' : '') +
          (isCurrent ? ' vd-ts-pulse' : '')
        }
      >
        <div className={'vd-ts-cell-row vd-ts-cell-away' + (awayWon ? ' vd-ts-won' : '') + (homeWon ? ' vd-ts-lost' : '')}>
          <span className="vd-ts-num">{a.value}</span>
          {a.tiebreak != null && <span className="vd-ts-tb">{a.tiebreak}</span>}
        </div>
        <div className={'vd-ts-cell-row vd-ts-cell-home' + (homeWon ? ' vd-ts-won' : '') + (awayWon ? ' vd-ts-lost' : '')}>
          <span className="vd-ts-num">{h.value}</span>
          {h.tiebreak != null && <span className="vd-ts-tb">{h.tiebreak}</span>}
        </div>
      </div>
    );
  }
  const total = `Sets ${setsWon.away} – ${setsWon.home}`;
  return (
    <div
      className={'vd-ts ' + (compact ? 'vd-ts-compact' : '') + (dense ? ' vd-ts-dense' : '')}
      style={{ '--vd-ts-cols': setCount }}
    >
      <div className="vd-ts-head">
        <span className="vd-ts-head-num">SETS</span>
        <span className="vd-ts-head-total">{total}</span>
      </div>
      <div className="vd-ts-row vd-ts-row-labels">
        {cells.map((_, i) => <span key={i} className="vd-ts-label">{i + 1}</span>)}
      </div>
      <div className="vd-ts-board">
        <div className="vd-ts-cols">{cells}</div>
      </div>
      {live && currentSet && (
        <div className="vd-ts-current-line">
          <span className="vd-ts-live-dot" />
          <span className="vd-ts-current-text">第 {currentSet.setNumber} 盘 · {currentSet.away}–{currentSet.home}</span>
        </div>
      )}
      {live && !currentSet && (
        <div className="vd-ts-current-line">
          <span className="vd-ts-live-dot" />
          <span className="vd-ts-current-text">即将进入下一盘</span>
        </div>
      )}
    </div>
  );
}

function F1HeroBody({ event, color }) {
  return (
    <div className="vd-hero-f1">
      <div className="vd-hero-f1-left">
        <div className="vd-hero-f1-round">{event.stage}</div>
        <div className="vd-hero-f1-name">{event.circuit}</div>
        <div className="vd-hero-f1-meta">
          <span>{event.circuitLen}</span>
          <span className="vd-hero-team-dot">·</span>
          <span>{event.laps || 66} 圈</span>
        </div>
      </div>
      <div className="vd-hero-f1-right" aria-hidden="true">
        <F1TrackVisual color={color} />
      </div>
    </div>
  );
}

function F1TrackVisual({ color }) {
  // Stylised racing motif: checkered flag + speed line.
  return (
    <svg
      className="vd-hero-f1-track-svg"
      viewBox="0 0 320 180"
      xmlns="http://www.w3.org/2000/svg"
    >
      <defs>
        <linearGradient id="vd-f1-fade" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor={color} stopOpacity="0" />
          <stop offset="100%" stopColor={color} stopOpacity="0.55" />
        </linearGradient>
      </defs>
      {/* Speed lines */}
      <g stroke="url(#vd-f1-fade)" strokeWidth="2" strokeLinecap="round" opacity="0.7">
        <line x1="0" y1="40" x2="260" y2="40" />
        <line x1="40" y1="60" x2="320" y2="60" />
        <line x1="0" y1="80" x2="280" y2="80" />
        <line x1="60" y1="100" x2="320" y2="100" />
        <line x1="0" y1="120" x2="240" y2="120" />
        <line x1="20" y1="140" x2="300" y2="140" />
      </g>
      {/* Checkered flag */}
      <g transform="translate(200 24)">
        <rect x="0" y="0" width="96" height="64" rx="2" fill={color} fillOpacity="0.18" />
        {[0, 1, 2, 3].flatMap((r) =>
          [0, 1, 2, 3, 4, 5].map((c) => (
            <rect
              key={`${r}-${c}`}
              x={c * 16}
              y={r * 16}
              width={16}
              height={16}
              fill={(r + c) % 2 === 0 ? color : 'transparent'}
              fillOpacity={(r + c) % 2 === 0 ? 0.9 : 0}
            />
          ))
        )}
        <rect x="0" y="0" width="96" height="64" fill="none" stroke={color} strokeOpacity="0.4" />
        <line x1="48" y1="64" x2="48" y2="80" stroke={color} strokeOpacity="0.5" strokeWidth="2" />
      </g>
    </svg>
  );
}

// =============================================================
// Event Card (列表项)
// =============================================================
function EventCard({ event, onClick }) {
  const color = getSportColor(event);
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';
  return (
    <button
      className="vd-card"
      onClick={onClick}
      style={{ '--accent': color, '--sport-color': color }}
    >
      <span className="vd-card-stripe" style={{ background: color }} />
      <div className="vd-card-head">
        <span className="vd-card-sport">
          <span className="vd-card-sport-icon">{SPORTS[event.sport].icon}</span>
          <span className="vd-card-sport-name">{getSportName(event)}</span>
        </span>
        {isLive && (
          <span className="vd-card-live">
            <span className="vd-live-dot" />
            {event.clock}
          </span>
        )}
      </div>
      <div className="vd-card-mid">
        {event.sport === 'f1' ? (
          <F1CardMid event={event} />
        ) : event.sport === 'tennis' ? (
          <TennisCardMid event={event} />
        ) : (
          <MatchupCardMid event={event} />
        )}
      </div>
      <div className="vd-card-foot">
        <span className="vd-card-venue">
          {event.venue || event.circuit}
        </span>
        <div className="vd-card-right">
          {isFinal ? (
            <span className="vd-card-final">终场</span>
          ) : (
            <span className="vd-card-time">{event.time}</span>
          )}
          {event.broadcast && event.broadcast[0] && (
            <span className="vd-card-broadcast">{event.broadcast[0]}</span>
          )}
        </div>
      </div>
    </button>
  );
}

function MatchupCardMid({ event }) {
  const isLive = event.status === 'live';
  const hasScore = event.away.score !== undefined && event.away.score !== null
    && event.home.score !== undefined && event.home.score !== null;
  const showLines = (isLive || event.status === 'final') && event.linescores
    && event.linescores.away && event.linescores.away.length > 0;
  // Prefer the city for cards (compact) — falls back to full name for sports
  // like tennis or world cup where the "name" already is the short form.
  const awayLabel = event.away.city || event.away.name;
  const homeLabel = event.home.city || event.home.name;
  return (
    <div className="vd-card-matchup">
      <div className="vd-card-team">
        <TeamLogo team={event.away} className="vd-card-team-mark" />
        <span className="vd-card-team-name">{awayLabel}</span>
      </div>
      <div className="vd-card-score">
        {hasScore ? (
          <>
            <span className={'vd-card-score-num' + (isLive ? ' vd-card-score-num-live' : '')}>{event.away.score}</span>
            <span className="vd-card-score-sep">–</span>
            <span className={'vd-card-score-num' + (isLive ? ' vd-card-score-num-live' : '')}>{event.home.score}</span>
          </>
        ) : (
          <span className="vd-card-vs">VS</span>
        )}
      </div>
      <div className="vd-card-team vd-card-team-right">
        <span className="vd-card-team-name">{homeLabel}</span>
        <TeamLogo team={event.home} className="vd-card-team-mark vd-card-team-mark-home" />
      </div>
      {showLines && (
        <div
          className="vd-card-matchup-lines"
          style={{ '--vd-line-cols': event.linescores.away.length }}
        >
          <div className="vd-card-matchup-line-row">
            <span>{event.away.code || '客'}</span>
            {event.linescores.away.map((v, i) => <span key={`a${i}`}>{v}</span>)}
          </div>
          <div className="vd-card-matchup-line-row">
            <span>{event.home.code || '主'}</span>
            {event.linescores.home.map((v, i) => <span key={`h${i}`}>{v}</span>)}
          </div>
        </div>
      )}
    </div>
  );
}

function TennisCardMid({ event }) {
  const sets = event.sets;
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const currentSet = event.currentSet;
  if (!sets || !sets.away || sets.away.length === 0) {
    return (
      <div className="vd-card-tennis">
        <div className="vd-card-tennis-player">
          <span className="vd-card-tennis-name">{event.away.name}</span>
        </div>
        <span className="vd-card-vs">VS</span>
        <div className="vd-card-tennis-player vd-card-tennis-right">
          <span className="vd-card-tennis-name">{event.home.name}</span>
        </div>
      </div>
    );
  }
  // Compact: render a small set-by-set row + a final "Sets X-Y" total
  const setCount = Math.max(sets.away.length, sets.home.length);
  const cells = [];
  for (let i = 0; i < setCount; i++) {
    const a = sets.away[i] || { value: 0, winner: null };
    const h = sets.home[i] || { value: 0, winner: null };
    const isCurrent = currentSet && currentSet.setNumber === i + 1;
    cells.push(
      <span
        key={i}
        className={
          'vd-card-tennis-set' +
          (isCurrent ? ' vd-card-tennis-set-current' : '') +
          (a.winner === true ? ' vd-card-tennis-set-away-win' : '') +
          (h.winner === true ? ' vd-card-tennis-set-home-win' : '')
        }
      >
        {a.value}-{h.value}
      </span>
    );
  }
  return (
    <div className="vd-card-tennis">
      <div className="vd-card-tennis-head">
        <span className="vd-card-tennis-name">{event.away.name}</span>
        <span className="vd-card-tennis-sets-won">{setsWon.away}</span>
      </div>
      <div className="vd-card-tennis-sets">
        {cells.map((c, i) => <span key={i} className="vd-card-tennis-set-wrap">{c}</span>)}
      </div>
      <div className="vd-card-tennis-head vd-card-tennis-head-right">
        <span className="vd-card-tennis-sets-won">{setsWon.home}</span>
        <span className="vd-card-tennis-name">{event.home.name}</span>
      </div>
    </div>
  );
}

function F1CardMid({ event }) {
  return (
    <div className="vd-card-f1">
      <div className="vd-card-f1-circuit">{event.circuit}</div>
      <div className="vd-card-f1-stage">{event.stage}</div>
    </div>
  );
}

// =============================================================
// Empty State
// =============================================================
function EmptyState({ onClear }) {
  return (
    <div className="vd-empty">
      <div className="vd-empty-icon">∅</div>
      <div className="vd-empty-title">该日期暂无符合筛选的赛事</div>
      <div className="vd-empty-sub">试试清除筛选条件,或切换到其他日期</div>
      <button className="vd-empty-cta" onClick={onClear}>清除筛选</button>
    </div>
  );
}

// =============================================================
// Footer
// =============================================================
function Footer({ scheduleData, lastFetchAt }) {
  return (
    <footer className="vd-foot">
      <div className="vd-foot-inner">
        <div className="vd-foot-brand">SportsBoard</div>
        <div className="vd-foot-meta">
          <div>每日 3 日预报 · 全球赛事</div>
          <div className="vd-foot-mute">
            {scheduleData ? `Live API · ${formatTime(scheduleData.generatedAt)} · ${scheduleData.timezone}` : 'Live API'}
            {lastFetchAt ? ` · 本地刷新 ${formatTime(lastFetchAt)}` : ''}
          </div>
        </div>
      </div>
    </footer>
  );
}

// =============================================================
// Detail Panel
// =============================================================
function DetailPanel({ event, onClose }) {
  const color = getSportColor(event);
  React.useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', h);
    return () => document.removeEventListener('keydown', h);
  }, [onClose]);
  return (
    <div className="vd-dp-overlay" onClick={onClose}>
      <div
        className="vd-dp"
        onClick={(e) => e.stopPropagation()}
        style={{ '--accent': color }}
      >
        <div className="vd-dp-band" style={{ background: color }} />
        <div className="vd-dp-head">
          <div className="vd-dp-kicker">
            <span className="vd-eyebrow" style={{ color: color }}>{event.kicker || getSportName(event)}</span>
          </div>
          <button className="vd-dp-close" onClick={onClose} aria-label="关闭">
            <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
              <path d="M2 2L12 12M2 12L12 2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        {event.headline && (
          <h2 className="vd-dp-title">{event.headline}</h2>
        )}
        {event.byline && (
          <div className="vd-dp-byline">{event.byline}</div>
        )}
        <div className="vd-dp-status">
          <div>
            <div className="vd-eyebrow">状态</div>
            <div className="vd-dp-status-val">
              {event.status === 'live' && (
                <>
                  <span className="vd-live-dot" />
                  <span style={{ color: 'var(--live)' }}>LIVE</span>
                  <span style={{ marginLeft: 8, color: 'var(--text-primary)' }}>{event.clock}</span>
                </>
              )}
              {event.status === 'final' && <span>终场</span>}
              {event.status === 'upcoming' && <span>即将开赛</span>}
            </div>
          </div>
          {event.time && (
            <div style={{ textAlign: 'right' }}>
              <div className="vd-eyebrow">{event.status === 'live' ? '当前' : '开赛'}</div>
              <div className="vd-dp-time">{event.time}</div>
            </div>
          )}
        </div>

        <div className="vd-dp-body">
          {event.sport === 'f1' ? <DetailF1 event={event} color={color} />
            : event.sport === 'tennis' ? <DetailTennis event={event} color={color} />
            : <DetailMatchup event={event} color={color} />}
        </div>

        {event.story && (
          <div className="vd-dp-story" style={{ borderLeftColor: color }}>
            <div className="vd-eyebrow">本场看点</div>
            <p>{event.story}</p>
          </div>
        )}

        {event.tags && event.tags.length > 0 && (
          <div className="vd-dp-tags">
            {event.tags.map((t) => (
              <span key={t} className="vd-dp-tag">#{t}</span>
            ))}
          </div>
        )}

        <div className="vd-dp-info">
          <DetailRow label="场馆" value={event.venue || event.circuit} />
          {event.attendance && <DetailRow label="观众" value={event.attendance} />}
          {event.series && <DetailRow label="系列赛" value={event.series} />}
          {event.circuitLen && <DetailRow label="赛道长度" value={event.circuitLen} />}
          {event.laps && <DetailRow label="圈数" value={event.laps + ' 圈'} />}
        </div>

        {event.broadcast && event.broadcast.length > 0 && (
          <div className="vd-dp-broadcast">
            <div className="vd-eyebrow">转播</div>
            <div className="vd-dp-bc-list">
              {event.broadcast.map((b) => <span key={b} className="vd-dp-bc">{b}</span>)}
            </div>
          </div>
        )}

        <div className="vd-dp-actions">
          <button className="vd-dp-btn-primary" style={{ background: color }}>添加到日历</button>
          <button className="vd-dp-btn">提醒我</button>
        </div>
      </div>
    </div>
  );
}

function DetailRow({ label, value }) {
  return (
    <div className="vd-dp-row">
      <span className="vd-eyebrow">{label}</span>
      <span className="vd-dp-row-val">{value}</span>
    </div>
  );
}

function DetailMatchup({ event, color }) {
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';
  const hasScore = event.away.score !== undefined && event.away.score !== null
    && event.home.score !== undefined && event.home.score !== null;
  const showLines = (isLive || isFinal) && event.linescores
    && event.linescores.away && event.linescores.away.length > 0;
  const awayLines = showLines ? event.linescores.away : [];
  const homeLines = showLines ? event.linescores.home || [] : [];
  const lineCount = Math.max(awayLines.length, homeLines.length);
  const padLines = (values) => Array.from({ length: lineCount }, (_, index) => values[index]);
  return (
    <div className="vd-dp-matchup">
      <div className="vd-dp-team">
        <TeamLogo team={event.away} className="vd-dp-team-mark" />
        <div className="vd-dp-team-info">
          <div className="vd-dp-team-name">{event.away.name}</div>
          <div className="vd-dp-team-sub">{event.away.city}{event.away.record && ` · ${event.away.record}`}{event.away.rank && ` · #${event.away.rank}`}</div>
        </div>
        {hasScore && (
          <div className={'vd-dp-team-score' + (isLive ? ' vd-dp-team-score-live' : '')}>
            {event.away.score}
          </div>
        )}
      </div>
      <div className="vd-dp-matchup-sep" />
      <div className="vd-dp-team">
        <TeamLogo team={event.home} className="vd-dp-team-mark" color={color} />
        <div className="vd-dp-team-info">
          <div className="vd-dp-team-name">{event.home.name}</div>
          <div className="vd-dp-team-sub">{event.home.city}{event.home.record && ` · ${event.home.record}`}{event.home.rank && ` · #${event.home.rank}`}</div>
        </div>
        {hasScore && (
          <div className={'vd-dp-team-score' + (isLive ? ' vd-dp-team-score-live' : '')}>
            {event.home.score}
          </div>
        )}
      </div>
      {showLines && (
        <div className="vd-dp-matchup-lines" style={{ '--vd-dp-line-cols': lineCount }}>
          <div className="vd-dp-matchup-lines-head">
            <span className="vd-dp-matchup-lines-label">{isLive ? '实时 · 各节比分' : '各节比分'}</span>
            {isLive && event.clock && <span className="vd-dp-matchup-lines-clock">{event.clock}</span>}
          </div>
          <div className="vd-dp-matchup-lines-row">
            <span className="vd-dp-matchup-lines-name">{event.away.code || '客'}</span>
            <div className="vd-dp-matchup-lines-cells">
              {padLines(awayLines).map((v, i) => (
                <span key={i} className={v === undefined ? 'vd-dp-matchup-lines-empty' : undefined}>
                  {v ?? ''}
                </span>
              ))}
            </div>
          </div>
          <div className="vd-dp-matchup-lines-row">
            <span className="vd-dp-matchup-lines-name">{event.home.code || '主'}</span>
            <div className="vd-dp-matchup-lines-cells">
              {padLines(homeLines).map((v, i) => (
                <span key={i} className={v === undefined ? 'vd-dp-matchup-lines-empty' : undefined}>
                  {v ?? ''}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function DetailTennis({ event, color }) {
  const sets = event.sets;
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const currentSet = event.currentSet;
  if (!sets || !sets.away || sets.away.length === 0) {
    return (
      <div className="vd-dp-tennis">
        <div className="vd-dp-tennis-player">
          <div className="vd-dp-team-name">{event.away.name}</div>
          <div className="vd-dp-team-sub">#{event.away.rank} · {event.away.tour === 'wta' ? 'WTA' : 'ATP'}</div>
        </div>
        <span className="vd-dp-vs">VS</span>
        <div className="vd-dp-tennis-player">
          <div className="vd-dp-team-name">{event.home.name}</div>
          <div className="vd-dp-team-sub">#{event.home.rank} · {event.home.tour === 'wta' ? 'WTA' : 'ATP'}</div>
        </div>
      </div>
    );
  }
  const setCount = Math.max(sets.away.length, sets.home.length);
  return (
    <div className="vd-dp-tennis vd-dp-tennis-with-score">
      <div className="vd-dp-tennis-players">
        <div className="vd-dp-tennis-player">
          <div className="vd-dp-team-name">{event.away.name}</div>
          <div className="vd-dp-team-sub">#{event.away.rank} · {event.away.tour === 'wta' ? 'WTA' : 'ATP'}</div>
        </div>
        <div className="vd-dp-tennis-sep" />
        <div className="vd-dp-tennis-player">
          <div className="vd-dp-team-name">{event.home.name}</div>
          <div className="vd-dp-team-sub">#{event.home.rank} · {event.home.tour === 'wta' ? 'WTA' : 'ATP'}</div>
        </div>
      </div>
      <div
        className="vd-dp-tennis-scoreboard"
        style={{ '--vd-dp-ts-cols': setCount }}
      >
        <div className="vd-dp-tennis-row vd-dp-tennis-row-head">
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">选手</span>
          {Array.from({ length: setCount }).map((_, i) => (
            <span
              key={i}
              className={'vd-dp-tennis-cell' + (currentSet && currentSet.setNumber === i + 1 ? ' vd-dp-tennis-cell-current' : '')}
            >S{i + 1}</span>
          ))}
          <span className="vd-dp-tennis-cell vd-dp-tennis-cell-total">盘</span>
        </div>
        <div className="vd-dp-tennis-row">
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">{event.away.name}</span>
          {sets.away.map((s, i) => (
            <span
              key={i}
              className={
                'vd-dp-tennis-cell' +
                (s.winner === true ? ' vd-dp-tennis-cell-won' : '') +
                (s.winner === false ? ' vd-dp-tennis-cell-lost' : '') +
                (currentSet && currentSet.setNumber === i + 1 ? ' vd-dp-tennis-cell-current' : '')
              }
            >
              {s.value}{s.tiebreak != null && <span className="vd-dp-tennis-tb">({s.tiebreak})</span>}
            </span>
          ))}
          <span className="vd-dp-tennis-cell vd-dp-tennis-cell-total">{setsWon.away}</span>
        </div>
        <div className="vd-dp-tennis-row">
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">{event.home.name}</span>
          {sets.home.map((s, i) => (
            <span
              key={i}
              className={
                'vd-dp-tennis-cell' +
                (s.winner === true ? ' vd-dp-tennis-cell-won' : '') +
                (s.winner === false ? ' vd-dp-tennis-cell-lost' : '') +
                (currentSet && currentSet.setNumber === i + 1 ? ' vd-dp-tennis-cell-current' : '')
              }
            >
              {s.value}{s.tiebreak != null && <span className="vd-dp-tennis-tb">({s.tiebreak})</span>}
            </span>
          ))}
          <span className="vd-dp-tennis-cell vd-dp-tennis-cell-total">{setsWon.home}</span>
        </div>
      </div>
      {event.status === 'live' && currentSet && (
        <div className="vd-dp-tennis-live">
          <span className="vd-dp-tennis-live-dot" />
          第 {currentSet.setNumber} 盘进行中 · {currentSet.away} – {currentSet.home}
        </div>
      )}
      {event.story && (
        <div className="vd-dp-tennis-story">{event.story}</div>
      )}
    </div>
  );
}

function DetailF1({ event, color }) {
  return (
    <div className="vd-dp-f1">
      <div className="vd-dp-f1-track-art" aria-hidden="true">
        <F1TrackVisual color={color} />
      </div>
      <div className="vd-dp-f1-circuit">{event.circuit}</div>
      <div className="vd-dp-f1-stage">{event.stage}</div>
      <div className="vd-dp-f1-meta">
        <span>{event.circuitLen}</span>
        <span>·</span>
        <span>{event.laps || 66} 圈</span>
      </div>
    </div>
  );
}

// =============================================================
// Icons
// =============================================================
function PinIcon() {
  return (
    <svg width="11" height="11" viewBox="0 0 11 11" fill="none" aria-hidden="true">
      <path d="M5.5 9.5C7.7 7 9 5.2 9 4a3.5 3.5 0 10-7 0c0 1.2 1.3 3 3.5 5.5z" stroke="currentColor" strokeWidth="1.2" />
      <circle cx="5.5" cy="4" r="1.2" stroke="currentColor" strokeWidth="1.2" />
    </svg>
  );
}
function TvIcon() {
  return (
    <svg width="11" height="11" viewBox="0 0 11 11" fill="none" aria-hidden="true">
      <rect x="1" y="2" width="9" height="6" rx="0.8" stroke="currentColor" strokeWidth="1.2" />
      <path d="M3.5 10h4" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
    </svg>
  );
}
function ArrowIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
      <path d="M2 6h8M7 3l3 3-3 3" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

// =============================================================
// Theme Toggle
// =============================================================
const THEME_COOKIE = 'sk-theme-d';

function readThemeCookie() {
  try {
    const value = document.cookie
      .split('; ')
      .find((item) => item.startsWith(`${THEME_COOKIE}=`))
      ?.split('=')
      .slice(1)
      .join('=');
    const theme = value ? decodeURIComponent(value) : '';
    return theme === 'dark' || theme === 'light' ? theme : 'light';
  } catch {
    return 'light';
  }
}

function writeThemeCookie(theme) {
  document.cookie = `${THEME_COOKIE}=${encodeURIComponent(theme)}; Max-Age=31536000; Path=/; SameSite=Lax`;
}

function ThemeToggle() {
  const [theme, setTheme] = React.useState(readThemeCookie);
  React.useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    writeThemeCookie(theme);
  }, [theme]);
  return (
    <button
      className="vd-theme-toggle"
      onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
      aria-label="切换主题"
    >
      {theme === 'dark' ? '☾' : '☀'}
    </button>
  );
}

// =============================================================
// Helpers
// =============================================================
function TeamLogo({ team, className, color }) {
  const label = team?.name || team?.code || 'Team';
  const fallback = team?.flag || team?.code || 'TBD';
  const logo = team?.logo;
  const [failedLogo, setFailedLogo] = React.useState(null);
  const style = { borderColor: color || 'var(--border-default)' };
  if (logo && failedLogo !== logo) {
    return (
      <span className={className} style={style}>
        <img
          src={logo}
          alt={`${label} logo`}
          loading="lazy"
          onError={() => setFailedLogo(logo)}
        />
      </span>
    );
  }
  return (
    <span className={className + ' vd-team-mark-fallback'} style={style}>
      {fallback}
    </span>
  );
}

function getSportColor(event) {
  if (event.sport === 'tennis') {
    if (event.slam && SPORTS.tennis.slams[event.slam]) return SPORTS.tennis.slams[event.slam].color;
    if (event.tour && SPORTS.tennis.tour[event.tour]) return SPORTS.tennis.tour[event.tour].color;
    return SPORTS.tennis.color;
  }
  return SPORTS[event.sport].color;
}
function getSportName(event) {
  if (event.sport === 'tennis') {
    if (event.slam && SPORTS.tennis.slams[event.slam]) return SPORTS.tennis.slams[event.slam].name;
    if (event.tour && SPORTS.tennis.tour[event.tour]) return SPORTS.tennis.tour[event.tour].name;
    return SPORTS.tennis.name;
  }
  return SPORTS[event.sport].name;
}
function formatTime(value) {
  if (!value) return '-';
  try {
    return new Date(value).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '-';
  }
}
function getSourceSummary(scheduleData) {
  const entries = Object.entries(scheduleData?.sources || {});
  if (entries.length === 0) {
    return { primary: 'Live API', secondary: '等待数据源' };
  }
  const ok = entries.filter(([, info]) => ['ok', 'empty', 'stale'].includes(info.status)).length;
  const stale = entries.filter(([, info]) => info.status === 'stale').length;
  const failed = entries.length - ok;
  const primary = `${ok}/${entries.length} sources`;
  const bits = [];
  if (stale > 0) bits.push(`${stale} stale`);
  if (failed > 0) bits.push(`${failed} failed`);
  bits.push(formatTime(scheduleData.generatedAt));
  return { primary, secondary: bits.join(' · ') };
}
function hexToRgba(hex, a) {
  const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex);
  if (!m) return `rgba(255,255,255,${a})`;
  return `rgba(${parseInt(m[1], 16)},${parseInt(m[2], 16)},${parseInt(m[3], 16)},${a})`;
}
