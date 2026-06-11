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
  const scheduleContext = React.useMemo(() => ({
    start: scheduleData?.requestContext?.start || days[0]?.key,
    days: scheduleData?.requestContext?.days || scheduleData?.dayCount || days.length || 3,
    tz: scheduleData?.requestContext?.tz || scheduleData?.timezone || 'Asia/Shanghai',
  }), [scheduleData, days]);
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

      {selected && <DetailPanel event={selected} onClose={() => setSelected(null)} scheduleContext={scheduleContext} />}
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
        <div className="vd-topbar-left">
          <div className="vd-brand">
            <div className="vd-brand-text">
              <div className="vd-brand-name">看球啦</div>
            </div>
          </div>
        </div>
        <div className="vd-topbar-center" />
        <div className="vd-topbar-right">
          <ThemeToggle />
        </div>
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
          <div className="vd-brand-text">
            <div className="vd-brand-name">看球啦</div>
          </div>
        </div>
      </div>

      <div className="vd-topbar-center">
        <div className="vd-pill">
          <span className="vd-pill-label">{activeDay.label}</span>
          <span className="vd-pill-sep">·</span>
          <span className="vd-pill-day">{activeDay.dayNum} {formatMonthLabel(activeDay.month)}</span>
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
            <span className="vd-live-text">直播</span>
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
              label="直播中"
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
                  <span className="vd-tab-month">{formatMonthLabel(d.month)}</span>
                  <span className="vd-tab-wd">{formatShortWeekday(d)}</span>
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
            <span>{getEventKicker(event)}</span>
          </div>
          <div className="vd-hero-right">
            {event.status === 'live' && (
              <div className="vd-hero-live">
                <span className="vd-live-dot" />
                <span className="vd-hero-clock">{event.clock}</span>
                <span className="vd-hero-live-text">直播</span>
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

        {getEventStory(event) && event.sport !== 'tennis' && (
          <p className="vd-hero-story">{getEventStory(event)}</p>
        )}

        <div className="vd-hero-foot">
          <div className="vd-hero-meta">
            <span className="vd-hero-venue">
              <PinIcon />
              {displayVenue(event.venue || event.circuit)}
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
  const showLines = (live || isFinal) && event.linescores && event.linescores.away && event.linescores.away.length > 0;
  return (
    <div className="vd-hero-matchup-wrap">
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
            <div className="vd-hero-vs vd-hero-vs-main">
              <span className="vd-hero-vs-line" />
              <span className="vd-hero-vs-text">VS</span>
              <span className="vd-hero-vs-line" />
            </div>
          )}
          {showLines && (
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

      <div className="vd-hero-matchup-mobile">
        <HeroMobileTeamRow team={event.away} score={event.away.score} color={color} live={live} />
        <HeroMobileTeamRow team={event.home} score={event.home.score} color={color} live={live} />
        {!hasScore && (
          <div className="vd-hero-mobile-vs">
            <span className="vd-hero-vs-line" />
            <span className="vd-hero-vs-text">VS</span>
            <span className="vd-hero-vs-line" />
          </div>
        )}
        {showLines && (
          <div className="vd-hero-mobile-lines">
            <div className="vd-hero-mobile-line-row">
              <span>{event.away.code || '客'}</span>
              {event.linescores.away.map((v, i) => <span key={`ma${i}`}>{v}</span>)}
            </div>
            <div className="vd-hero-mobile-line-row">
              <span>{event.home.code || '主'}</span>
              {event.linescores.home.map((v, i) => <span key={`mh${i}`}>{v}</span>)}
            </div>
          </div>
        )}
        {live && event.clock && (
          <div className="vd-hero-matchup-clock">{event.clock}</div>
        )}
      </div>
    </div>
  );
}

function HeroTeam({ team, score, color, live, position }) {
  return (
    <div className={'vd-hero-team vd-hero-team-' + position}>
      <TeamLogo team={team} className="vd-hero-team-mark" color={color} />
      <div className="vd-hero-team-info">
        <div className="vd-hero-team-name">{displayTeamName(team)}</div>
        <div className="vd-hero-team-sub">
          {displayTeamCity(team) && <span>{displayTeamCity(team)}</span>}
          {team.record && <><span className="vd-hero-team-dot">·</span><span>{team.record}</span></>}
          {team.rank && <><span className="vd-hero-team-dot">·</span><span>第 {team.rank}</span></>}
        </div>
      </div>
    </div>
  );
}

function HeroMobileTeamRow({ team, score, color, live }) {
  return (
    <div className="vd-hero-mobile-row">
      <TeamLogo team={team} className="vd-hero-mobile-mark" color={color} />
      <div className="vd-hero-mobile-info">
        <div className="vd-hero-mobile-name">{displayTeamName(team)}</div>
        <div className="vd-hero-mobile-sub">{formatTeamSub(team)}</div>
      </div>
      <div className={'vd-hero-mobile-score' + (live ? ' vd-hero-mobile-score-live' : '')}>
        {score !== undefined && score !== null ? score : '待定'}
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
      <div className="vd-hero-team-name" style={{ fontSize: 20 }}>{displayTeamName(player)}</div>
      <div className="vd-hero-team-sub">第 {player.rank} · {player.tour === 'wta' ? 'WTA' : 'ATP'}</div>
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
  const total = `盘分 ${setsWon.away} – ${setsWon.home}`;
  return (
    <div
      className={'vd-ts ' + (compact ? 'vd-ts-compact' : '') + (dense ? ' vd-ts-dense' : '')}
      style={{ '--vd-ts-cols': setCount }}
    >
      <div className="vd-ts-head">
        <span className="vd-ts-head-num">盘分</span>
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
      {event.sport === 'wc' && <WorldCupCardSignals event={event} />}
      <div className="vd-card-foot">
        <span className="vd-card-venue">
          {displayVenue(event.venue || event.circuit)}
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

function WorldCupCardSignals({ event }) {
  const odds = event.odds;
  const analysis = event.analysis;
  const quality = event.dataQuality || [];
  if (!odds && !analysis && quality.length === 0) return null;
  const stale = quality.some((item) => item.code === 'odds_stale');
  const missing = quality.some((item) => item.code === 'odds_missing');
  const balanced = odds?.confidence === 'balanced';
  const consensus = odds?.sourceSummary?.mode === 'multi_bookmaker';
  const disagreement = odds?.primaryMarket?.disagreement?.level;
  const badge = stale ? '赔率过期'
    : missing ? '暂无赔率'
      : consensus && disagreement === 'high' ? '来源分歧'
        : consensus ? '共识赔率'
          : balanced ? '市场接近'
            : odds ? '市场赔率' : '数据有限';
  const summary = consensus
    ? `${odds.sourceSummary?.bookmakerCount || odds.primaryMarket?.bookmakerCount || 1} 家 · ${odds.sourceSummary?.marketCount || odds.markets?.length || 1} 市场 · ${odds?.favoriteLabel ? `看好 ${displayWorldCupOutcome(event, { outcomeKey: odds.favoriteOutcomeKey, label: odds.favoriteLabel })}` : '等待更多盘口'}`
    : (odds?.favoriteLabel ? `看好 ${displayWorldCupOutcome(event, { outcomeKey: odds.favoriteOutcomeKey, label: odds.favoriteLabel })}` : (analysis?.headline || '等待更多数据'));
  return (
    <div className="vd-wc-card-signals">
      <span className={'vd-wc-card-badge' + (stale || missing ? ' vd-wc-card-badge-warn' : '')}>{badge}</span>
      <span className="vd-wc-card-summary">
        {summary}
      </span>
    </div>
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
  const awayLabel = displayTeamLabel(event.away);
  const homeLabel = displayTeamLabel(event.home);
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
          <span className="vd-card-tennis-name">{displayTeamName(event.away)}</span>
        </div>
        <span className="vd-card-vs">VS</span>
        <div className="vd-card-tennis-player vd-card-tennis-right">
          <span className="vd-card-tennis-name">{displayTeamName(event.home)}</span>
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
        <span className="vd-card-tennis-name">{displayTeamName(event.away)}</span>
        <span className="vd-card-tennis-sets-won">{setsWon.away}</span>
      </div>
      <div className="vd-card-tennis-sets">
        {cells.map((c, i) => <span key={i} className="vd-card-tennis-set-wrap">{c}</span>)}
      </div>
      <div className="vd-card-tennis-head vd-card-tennis-head-right">
        <span className="vd-card-tennis-sets-won">{setsWon.home}</span>
        <span className="vd-card-tennis-name">{displayTeamName(event.home)}</span>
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
        <div className="vd-foot-brand">看球啦</div>
        <div className="vd-foot-meta">
          <div className="vd-foot-mute">
            {scheduleData ? `实时数据 · ${formatTime(scheduleData.generatedAt)} · ${formatTimezone(scheduleData.timezone)}` : '实时数据'}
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
function DetailPanel({ event, onClose, scheduleContext }) {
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
            <span className="vd-eyebrow" style={{ color: color }}>{getEventKicker(event)}</span>
          </div>
          <button className="vd-dp-close" onClick={onClose} aria-label="关闭">
            <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
              <path d="M2 2L12 12M2 12L12 2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        {event.headline && (
          <h2 className="vd-dp-title">{getEventTitle(event)}</h2>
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
                  <span style={{ color: 'var(--live)' }}>直播</span>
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

        {event.sport === 'wc' && <WorldCupAnalysisPanel event={event} color={color} scheduleContext={scheduleContext} />}

        {getEventStory(event) && (
          <div className="vd-dp-story" style={{ borderLeftColor: color }}>
            <div className="vd-eyebrow">本场看点</div>
            <p>{getEventStory(event)}</p>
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
          <DetailRow label="场馆" value={displayVenue(event.venue || event.circuit)} />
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

function WorldCupAnalysisPanel({ event, color, scheduleContext }) {
  const odds = event.odds;
  const analysis = event.analysis || {};
  const quality = event.dataQuality || [];
  const confidence = odds?.confidence || analysis.confidence || 'data_limited';
  return (
    <section className="vd-wc-panel" aria-label="世界杯赔率分析">
      <div className="vd-wc-panel-head">
        <div>
          <div className="vd-eyebrow">多市场赔率情报 · 球队背景</div>
          <div className="vd-wc-headline">
            {localizeWorldCupText(analysis.headline || '目前数据还不完整，只能先看赛程和球队背景。')}
          </div>
        </div>
        <span className={'vd-wc-confidence vd-wc-confidence-' + confidence}>
          {formatWorldCupConfidence(confidence)}
        </span>
      </div>

      <WorldCupDataQuality notices={quality} />

      {odds ? (
        <WorldCupProbabilityRows event={event} odds={odds} />
      ) : (
        <div className="vd-wc-empty">
          <div className="vd-wc-empty-title">暂无当前赔率</div>
          <div className="vd-wc-empty-text">可以先看球队背景；临近开赛时再刷新，数据可能会补齐。</div>
        </div>
      )}

      <WorldCupContextCards contexts={event.teamContext || []} />
      <WorldCupReasons analysis={analysis} />
      {odds?.beginnerHelp && <WorldCupBeginnerHelp items={odds.beginnerHelp} />}
      <WorldCupAIAnalysis event={event} color={color} scheduleContext={scheduleContext} />

      {(analysis.responsibleUseText || analysis.noGuaranteeText || odds) && (
        <div className="vd-wc-responsible">
          {analysis.responsibleUseText || '赔率只是市场信号和看球参考，不是操作建议。'}
          {' '}
          {analysis.noGuaranteeText || '足球有不确定性，概率不能当成结果承诺。'}
        </div>
      )}
    </section>
  );
}

function WorldCupProbabilityRows({ event, odds }) {
  const primary = odds.primaryMarket || {};
  const sourceSummary = odds.sourceSummary || {};
  const secondaryMarkets = (odds.markets || [])
    .filter((market) => market && market.marketKey !== primary.marketKey)
    .slice(0, 4);
  const sourceStats = [
    {
      label: 'Bookmakers',
      value: sourceSummary.bookmakerCount || primary.bookmakerCount || '-',
      hint: sourceSummary.mode === 'multi_bookmaker' ? '多来源共识' : '单来源',
    },
    {
      label: 'Markets',
      value: sourceSummary.marketCount || (odds.markets || []).length || (primary.marketKey ? 1 : '-'),
      hint: (sourceSummary.markets || []).slice(0, 3).map(formatWorldCupMarketKey).join(' / ') || '主市场',
    },
    {
      label: 'Updated',
      value: formatShortTime(sourceSummary.lastUpdatedAt || primary.sourceUpdatedAt || primary.capturedAt),
      hint: primary.freshness?.state ? formatWorldCupFreshness(primary.freshness) : '本地快照',
    },
  ];
  return (
    <div className="vd-wc-intel">
      <div className="vd-wc-intel-top">
        <div>
          <div className="vd-wc-intel-title">赔率市场共识</div>
          <div className="vd-wc-intel-summary">
            {buildWorldCupConsensusSummary(event, odds)}
          </div>
        </div>
        <span className={'vd-wc-disagreement vd-wc-disagreement-' + (primary.disagreement?.level || 'unknown')}>
          {formatWorldCupDisagreement(primary.disagreement)}
        </span>
      </div>

      <div className="vd-wc-intel-stats">
        {sourceStats.map((item) => (
          <div key={item.label} className="vd-wc-stat">
            <span>{item.label}</span>
            <strong>{item.value}</strong>
            <small>{item.hint}</small>
          </div>
        ))}
      </div>

      <WorldCupMarketCard event={event} market={primary} primary />

      {secondaryMarkets.length > 0 && (
        <div className="vd-wc-secondary">
          <div className="vd-wc-section-title">盘口分市场</div>
          <div className="vd-wc-secondary-grid">
            {secondaryMarkets.map((market) => (
              <WorldCupMarketCard key={market.marketId || market.marketGroupKey || market.marketKey} event={event} market={market} />
            ))}
          </div>
        </div>
      )}

      {sourceSummary.fallbackSources && sourceSummary.fallbackSources.length > 0 && (
        <div className="vd-wc-market-note">
          若多来源盘口缺失，页面会保留 {sourceSummary.fallbackSources.join(', ')} 的备用主市场。
        </div>
      )}
    </div>
  );
}

function WorldCupMarketCard({ event, market, primary = false }) {
  if (!market) return null;
  const outcomes = [...(market.outcomes || [])].sort((a, b) => {
    const order = { home: 0, draw: 1, away: 2, advance_home: 0, advance_away: 1, over: 0, under: 1, yes: 0, no: 1 };
    return (order[a.outcomeKey] ?? 9) - (order[b.outcomeKey] ?? 9);
  });
  const movement = outcomes.find((item) => item.movement)?.movement;
  const showAdjusted = outcomes.some((item) => (
    item.medianNoVigProbability != null
    || item.noVigProbability != null
    || item.marginAdjustedProbability != null
  ));
  return (
    <div className={'vd-wc-market-card' + (primary ? ' vd-wc-market-card-primary' : '')}>
      <div className="vd-wc-market-card-head">
        <div>
          <div className="vd-wc-market-title">
            {formatWorldCupMarketType(market.marketType, market.marketLabel)}
          </div>
          <div className="vd-wc-market-sub">
            {market.bookmakerCount ? `${market.bookmakerCount} 家 bookmaker` : market.providerName}
            {market.favoriteAgreement != null ? ` · 偏好一致度 ${formatPercent(market.favoriteAgreement, 0)}` : ''}
          </div>
        </div>
        {market.marketKey && <span className="vd-wc-market-key">{formatWorldCupMarketKey(market.marketKey)}</span>}
      </div>
      {market.lineSummary && (
        <div className="vd-wc-line-note">{localizeWorldCupText(formatLineSummary(market.lineSummary))}</div>
      )}
      <div className="vd-wc-prob-grid">
        {outcomes.map((outcome) => {
          const probability = outcome.medianNoVigProbability
            ?? outcome.noVigProbability
            ?? outcome.marginAdjustedProbability
            ?? outcome.rawImpliedProbability;
          return (
            <div key={outcome.outcomeKey} className="vd-wc-prob-row">
              <div className="vd-wc-prob-main">
                <span className="vd-wc-prob-label">{displayWorldCupOutcome(event, outcome)}</span>
                <span className="vd-wc-odds">{formatConsensusOdds(outcome)}</span>
              </div>
              <div className="vd-wc-prob-bar" aria-hidden="true">
                <span style={{ width: `${Math.max(4, Math.min(100, (probability || 0) * 100))}%` }} />
              </div>
              <div className="vd-wc-prob-val">
                {formatPercent(probability)}
                <span>{showAdjusted ? '中位去水概率' : '原始隐含概率'}</span>
              </div>
              <div className="vd-wc-prob-meta">
                {outcome.meanNoVigProbability != null && <span>均值 {formatPercent(outcome.meanNoVigProbability)}</span>}
                {outcome.noVigProbabilityRange != null && <span>来源区间 {formatProbabilityRange(outcome.noVigProbabilityRange)}</span>}
                {outcome.bookmakerCount != null && <span>{outcome.bookmakerCount} 家报价</span>}
                {outcome.point != null && <span>盘口 {formatSignedNumber(outcome.point)}</span>}
              </div>
              {outcome.movement && (
                <div className={'vd-wc-move vd-wc-move-' + outcome.movement.direction}>
                  {formatWorldCupMovement(outcome.movement)}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {market.overround != null && (
        <div className="vd-wc-market-note">
          主市场中位庄家利润约 {formatPercent(market.overround, 1)}，概率已按去水口径展示。
        </div>
      )}
      {movement && (
        <div className="vd-wc-market-note">
          变化基准：{movement.baseline === 'previous_snapshot' ? '上次本地快照' : '开盘赔率'}。
        </div>
      )}
      {market.disagreement?.message && (
        <div className="vd-wc-market-note">{localizeWorldCupText(market.disagreement.message)}</div>
      )}
    </div>
  );
}

function LegacyWorldCupProbabilityRows({ event, odds }) {
  const primary = odds.primaryMarket || {};
  const outcomes = [...(primary.outcomes || [])].sort((a, b) => {
    const order = { home: 0, draw: 1, away: 2, advance_home: 0, advance_away: 1 };
    return (order[a.outcomeKey] ?? 9) - (order[b.outcomeKey] ?? 9);
  });
  const adjusted = outcomes.some((item) => item.marginAdjustedProbability != null);
  const movement = outcomes.find((item) => item.movement)?.movement;
  return (
    <div className="vd-wc-market">
      <div className="vd-wc-market-meta">
        <span>{formatWorldCupMarketType(primary.marketType, primary.marketLabel)}</span>
        {primary.providerName && <span>{primary.providerName}</span>}
        {primary.freshness?.state && <span>{formatWorldCupFreshness(primary.freshness)}</span>}
      </div>
      <div className="vd-wc-prob-grid">
        {outcomes.map((outcome) => {
          const probability = adjusted ? outcome.marginAdjustedProbability : outcome.rawImpliedProbability;
          return (
            <div key={outcome.outcomeKey} className="vd-wc-prob-row">
              <div className="vd-wc-prob-main">
                <span className="vd-wc-prob-label">{displayWorldCupOutcome(event, outcome)}</span>
                <span className="vd-wc-odds">{formatAmericanOdds(outcome.americanOdds)}</span>
              </div>
              <div className="vd-wc-prob-bar" aria-hidden="true">
                <span style={{ width: `${Math.max(4, Math.min(100, (probability || 0) * 100))}%` }} />
              </div>
              <div className="vd-wc-prob-val">
                {formatPercent(probability)}
                <span>{adjusted ? '调整后概率' : '原始隐含概率'}</span>
              </div>
              {outcome.movement && (
                <div className={'vd-wc-move vd-wc-move-' + outcome.movement.direction}>
                  {formatWorldCupMovement(outcome.movement)}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {primary.overround != null && (
        <div className="vd-wc-market-note">
          已扣除约 {formatPercent(primary.overround, 1)} 的庄家利润，方便比较三种结果。
        </div>
      )}
      {movement && (
        <div className="vd-wc-market-note">
          变化基准：{movement.baseline === 'previous_snapshot' ? '上次本地快照' : '开盘赔率'}。
        </div>
      )}
    </div>
  );
}

function WorldCupContextCards({ contexts }) {
  if (!contexts || contexts.length === 0) return null;
  return (
    <div className="vd-wc-context">
      {contexts.map((context) => {
        const coverage = context.profileCoverage || context.profile?.coverage;
        return (
          <div key={`${context.side}-${context.teamId}`} className="vd-wc-context-card">
            <div className="vd-wc-context-team">{context.teamId || (context.side === 'home' ? '主队' : '客队')}</div>
            {coverage && (
              <div className="vd-wc-context-coverage">
                {coverage.group ? `${coverage.group} 组 · ` : ''}{formatProfileCoverage(coverage)}
              </div>
            )}
            <div>{localizeWorldCupText(context.rankLabel)}</div>
            <div>{localizeWorldCupText(context.historyLabel)}</div>
            <div>{localizeWorldCupText(context.formLabel)}</div>
            {context.styleTags && context.styleTags.length > 0 && (
              <div className="vd-wc-style-tags">
                {context.styleTags.slice(0, 3).map((tag) => <span key={tag}>{localizeWorldCupText(tag)}</span>)}
              </div>
            )}
            {context.limitations && context.limitations.length > 0 && (
              <span className="vd-wc-low-confidence">数据有限：{localizeWorldCupText(context.limitations[0])}</span>
            )}
          </div>
        );
      })}
    </div>
  );
}

function WorldCupReasons({ analysis }) {
  const supporting = analysis.supportingReasons || [];
  const caution = analysis.cautionReasons || [];
  if (supporting.length === 0 && caution.length === 0) return null;
  return (
    <div className="vd-wc-reasons">
      <WorldCupReasonList title="支持因素" reasons={supporting} />
      <WorldCupReasonList title="风险和不确定" reasons={caution} caution />
    </div>
  );
}

function WorldCupReasonList({ title, reasons, caution }) {
  if (!reasons || reasons.length === 0) return null;
  return (
    <div className={'vd-wc-reason-list' + (caution ? ' vd-wc-reason-list-caution' : '')}>
      <div className="vd-wc-reason-title">{title}</div>
      {reasons.slice(0, 4).map((reason, index) => (
        <div key={`${reason.type}-${index}`} className="vd-wc-reason">
          <span>{localizeWorldCupText(reason.label || '提示')}</span>
          <p>{localizeWorldCupText(reason.summary)}</p>
        </div>
      ))}
    </div>
  );
}

function WorldCupDataQuality({ notices }) {
  if (!notices || notices.length === 0) return null;
  return (
    <div className="vd-wc-quality">
      {notices.slice(0, 4).map((notice, index) => (
        <span key={`${notice.code}-${index}`} className={'vd-wc-quality-pill vd-wc-quality-' + (notice.severity || 'info')}>
          {formatDataQualityCode(notice.code)} · {notice.message}
        </span>
      ))}
    </div>
  );
}

function WorldCupBeginnerHelp({ items }) {
  if (!items || items.length === 0) return null;
  return (
    <details className="vd-wc-help">
      <summary>新手看赔率小词典</summary>
      <div className="vd-wc-help-list">
        {items.map((item) => (
          <div key={item.term} className="vd-wc-help-item">
            <span>{translateWorldCupTerm(item.term)}</span>
            <p>{translateWorldCupHelp(item.summary)}</p>
          </div>
        ))}
      </div>
    </details>
  );
}

function WorldCupAIAnalysis({ event, color, scheduleContext }) {
  const [state, setState] = React.useState({ status: 'idle', data: null, error: null });
  React.useEffect(() => {
    setState({ status: 'idle', data: null, error: null });
  }, [event.id]);

  const loading = state.status === 'loading';
  const canRequest = event.aiAnalysisAvailable && !loading;
  const requestAnalysis = async () => {
    if (!canRequest) return;
    setState({ status: 'loading', data: null, error: null });
    try {
      const resp = await fetch(`/api/wc/matches/${encodeURIComponent(event.id)}/ai-analysis`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scheduleContext }),
      });
      const data = await resp.json().catch(() => ({}));
      if (resp.ok && data.status === 'ok' && data.analysis) {
        setState({ status: data.cacheStatus === 'hit' ? 'cached' : 'success', data, error: null });
        return;
      }
      setState({
        status: data.status || 'failed',
        data: null,
        error: {
          code: data.error?.code || 'failed',
          message: data.error?.message || 'AI 分析暂时不可用。',
          retryable: data.error?.retryable !== false,
          dataLimitations: data.dataLimitations || [],
        },
      });
    } catch {
      setState({
        status: 'failed',
        data: null,
        error: { code: 'network_error', message: '无法连接到本地后端，请稍后再试。', retryable: true, dataLimitations: [] },
      });
    }
  };

  return (
    <div className="vd-wc-ai">
      <div className="vd-wc-ai-head">
        <div>
          <div className="vd-eyebrow">AI 分析</div>
          <div className="vd-wc-ai-sub">基于本场已有赔率、球队背景和数据质量生成通俗解读。</div>
        </div>
        <button
          className="vd-wc-ai-btn"
          type="button"
          onClick={requestAnalysis}
          disabled={!canRequest}
          aria-busy={loading ? 'true' : 'false'}
          style={{ '--accent': color }}
        >
          {loading ? '分析中...' : 'AI 分析'}
        </button>
      </div>
      {!event.aiAnalysisAvailable && (
        <div className="vd-wc-ai-state">这场比赛的数据还不足，暂时不能生成 AI 分析。</div>
      )}
      {loading && <div className="vd-wc-ai-state">正在读取当前比赛数据，不会向前端暴露 API key。</div>}
      {state.error && <WorldCupAIError error={state.error} status={state.status} />}
      {state.data?.analysis && <WorldCupAIResult result={state.data} />}
    </div>
  );
}

function WorldCupAIError({ error, status }) {
  const title = {
    not_configured: '后端还没配置 DeepSeek key',
    data_insufficient: '当前数据还不够完整',
    in_progress: '这场比赛正在分析中',
    rate_limited: 'AI 服务暂时限流',
    failed: 'AI 分析暂时失败',
  }[status] || 'AI 分析暂时不可用';
  return (
    <div className="vd-wc-ai-error">
      <div className="vd-wc-ai-error-title">{title}</div>
      <p>{formatWorldCupAIErrorMessage(error)}</p>
      {error.dataLimitations && error.dataLimitations.length > 0 && (
        <ul>
          {error.dataLimitations.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}
        </ul>
      )}
    </div>
  );
}

function WorldCupAIResult({ result }) {
  const analysis = result.analysis;
  return (
    <div className="vd-wc-ai-result">
      <div className="vd-wc-ai-cache">
        {result.cacheStatus === 'hit' ? '缓存结果' : '新生成'} · {formatTime(result.generatedAt)}
      </div>
      <div className="vd-wc-ai-summary">{analysis.summary}</div>
      <WorldCupAISection title="市场/赔率怎么看" body={analysis.marketView} />
      <WorldCupAISection title="历史和实力怎么看" body={analysis.historyAndStrengthView} />
      <WorldCupAISection title="主要支持因素" items={analysis.supportingFactors} />
      <WorldCupAISection title="主要风险或不确定" items={analysis.riskFactors} />
      <WorldCupAISection title="给普通球迷的通俗解读" body={analysis.fanTakeaway} />
      {analysis.dataLimitations && analysis.dataLimitations.length > 0 && (
        <WorldCupAISection title="数据限制" items={analysis.dataLimitations} />
      )}
      <div className="vd-wc-ai-responsible">{analysis.responsibleUseText}</div>
    </div>
  );
}

function WorldCupAISection({ title, body, items }) {
  return (
    <div className="vd-wc-ai-section">
      <div className="vd-wc-ai-section-title">{title}</div>
      {body && <p>{body}</p>}
      {items && items.length > 0 && (
        <ul>
          {items.map((item) => <li key={item}>{item}</li>)}
        </ul>
      )}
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
          <div className="vd-dp-team-name">{displayTeamName(event.away)}</div>
          <div className="vd-dp-team-sub">{formatTeamSub(event.away)}</div>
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
          <div className="vd-dp-team-name">{displayTeamName(event.home)}</div>
          <div className="vd-dp-team-sub">{formatTeamSub(event.home)}</div>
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
          <div className="vd-dp-team-name">{displayTeamName(event.away)}</div>
          <div className="vd-dp-team-sub">第 {event.away.rank} · {event.away.tour === 'wta' ? 'WTA' : 'ATP'}</div>
        </div>
        <span className="vd-dp-vs">VS</span>
        <div className="vd-dp-tennis-player">
          <div className="vd-dp-team-name">{displayTeamName(event.home)}</div>
          <div className="vd-dp-team-sub">第 {event.home.rank} · {event.home.tour === 'wta' ? 'WTA' : 'ATP'}</div>
        </div>
      </div>
    );
  }
  const setCount = Math.max(sets.away.length, sets.home.length);
  return (
    <div className="vd-dp-tennis vd-dp-tennis-with-score">
      <div className="vd-dp-tennis-players">
        <div className="vd-dp-tennis-player">
          <div className="vd-dp-team-name">{displayTeamName(event.away)}</div>
          <div className="vd-dp-team-sub">第 {event.away.rank} · {event.away.tour === 'wta' ? 'WTA' : 'ATP'}</div>
        </div>
        <div className="vd-dp-tennis-sep" />
        <div className="vd-dp-tennis-player">
          <div className="vd-dp-team-name">{displayTeamName(event.home)}</div>
          <div className="vd-dp-team-sub">第 {event.home.rank} · {event.home.tour === 'wta' ? 'WTA' : 'ATP'}</div>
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
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">{displayTeamName(event.away)}</span>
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
          <span className="vd-dp-tennis-cell vd-dp-tennis-name-cell">{displayTeamName(event.home)}</span>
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
      {getEventStory(event) && (
        <div className="vd-dp-tennis-story">{getEventStory(event)}</div>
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
  const label = displayTeamName(team);
  const fallback = team?.flag || team?.code || '待定';
  const logo = team?.logo;
  const [failedLogo, setFailedLogo] = React.useState(null);
  const style = { borderColor: color || 'var(--border-default)' };
  if (logo && failedLogo !== logo) {
    return (
      <span className={className} style={style}>
        <img
          src={logo}
          alt={`${label} 标志`}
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

const MONTH_LABELS = {
  JAN: '1月',
  FEB: '2月',
  MAR: '3月',
  APR: '4月',
  MAY: '5月',
  JUN: '6月',
  JUL: '7月',
  AUG: '8月',
  SEP: '9月',
  OCT: '10月',
  NOV: '11月',
  DEC: '12月',
};

const WEEKDAY_SHORT_LABELS = {
  星期一: '周一',
  星期二: '周二',
  星期三: '周三',
  星期四: '周四',
  星期五: '周五',
  星期六: '周六',
  星期日: '周日',
  Mon: '周一',
  Tue: '周二',
  Wed: '周三',
  Thu: '周四',
  Fri: '周五',
  Sat: '周六',
  Sun: '周日',
};

const TEAM_NAME_ZH = {
  'Atlanta Braves': '亚特兰大勇士',
  'Boston Celtics': '波士顿凯尔特人',
  'Boston Red Sox': '波士顿红袜',
  'Brooklyn Nets': '布鲁克林篮网',
  'Canada': '加拿大',
  'Chicago Bulls': '芝加哥公牛',
  'Chicago Cubs': '芝加哥小熊',
  'Cleveland Cavaliers': '克利夫兰骑士',
  'Dallas Mavericks': '达拉斯独行侠',
  'Denver Nuggets': '丹佛掘金',
  'Detroit Pistons': '底特律活塞',
  'England': '英格兰',
  'Florida Panthers': '佛罗里达美洲豹',
  'France': '法国',
  'Golden State Warriors': '金州勇士',
  'Houston Astros': '休斯敦太空人',
  'Houston Rockets': '休斯敦火箭',
  'Indiana Pacers': '印第安纳步行者',
  'Los Angeles Clippers': '洛杉矶快船',
  'Los Angeles Dodgers': '洛杉矶道奇',
  'Los Angeles Lakers': '洛杉矶湖人',
  'Memphis Grizzlies': '孟菲斯灰熊',
  'Miami Heat': '迈阿密热火',
  'Milwaukee Bucks': '密尔沃基雄鹿',
  'Minnesota Timberwolves': '明尼苏达森林狼',
  'New Orleans Pelicans': '新奥尔良鹈鹕',
  'New York Knicks': '纽约尼克斯',
  'New York Mets': '纽约大都会',
  'New York Yankees': '纽约扬基',
  'Oklahoma City Thunder': '俄克拉荷马城雷霆',
  'Philadelphia 76ers': '费城76人',
  'Philadelphia Phillies': '费城费城人',
  'Phoenix Suns': '菲尼克斯太阳',
  'Portland Trail Blazers': '波特兰开拓者',
  'San Antonio Spurs': '圣安东尼奥马刺',
  'San Francisco Giants': '旧金山巨人',
  'Senegal': '塞内加尔',
  'South Africa': '南非',
  'St. Louis Cardinals': '圣路易斯红雀',
  'Tampa Bay Rays': '坦帕湾光芒',
  'Toronto Raptors': '多伦多猛龙',
  'Utah Jazz': '犹他爵士',
  'Washington Nationals': '华盛顿国民',
  'Washington Wizards': '华盛顿奇才',
  Argentina: '阿根廷',
  Astros: '太空人',
  Braves: '勇士',
  Brazil: '巴西',
  Cardinals: '红雀',
  Celtics: '凯尔特人',
  Cubs: '小熊',
  Dodgers: '道奇',
  Japan: '日本',
  Mexico: '墨西哥',
  Mets: '大都会',
  Knicks: '尼克斯',
  Oilers: '油人',
  Panthers: '美洲豹',
  Phillies: '费城人',
  Rays: '光芒',
  Nationals: '国民',
  Giants: '巨人',
  Spain: '西班牙',
  Spurs: '马刺',
  Thunder: '雷霆',
  USA: '美国',
  Yankees: '扬基',
};

const CITY_NAME_ZH = {
  Atlanta: '亚特兰大',
  Boston: '波士顿',
  Brooklyn: '布鲁克林',
  Chicago: '芝加哥',
  Cleveland: '克利夫兰',
  Dallas: '达拉斯',
  Denver: '丹佛',
  Detroit: '底特律',
  Edmonton: '埃德蒙顿',
  Florida: '佛罗里达',
  Golden: '金州',
  Houston: '休斯敦',
  Indiana: '印第安纳',
  'Los Angeles': '洛杉矶',
  Memphis: '孟菲斯',
  Miami: '迈阿密',
  Milwaukee: '密尔沃基',
  Minnesota: '明尼苏达',
  'New Orleans': '新奥尔良',
  'New York': '纽约',
  'Oklahoma City': '俄克拉荷马城',
  Philadelphia: '费城',
  Phoenix: '菲尼克斯',
  Portland: '波特兰',
  'San Antonio': '圣安东尼奥',
  'San Francisco': '旧金山',
  'South Africa': '南非',
  'St. Petersburg': '圣彼得堡',
  'St. Louis': '圣路易斯',
  'Tampa Bay': '坦帕湾',
  Toronto: '多伦多',
  Utah: '犹他',
  Washington: '华盛顿',
};

const VENUE_TEXT_ZH = [
  ['Estadio Banorte', '巴诺特体育场'],
  ['Madison Square Garden', '麦迪逊广场花园'],
  ['Tropicana Field', '纯品康纳球场'],
  ['Cleveland, Ohio', '克利夫兰'],
  ['Mexico City, Mexico', '墨西哥城'],
  ['New York, NY', '纽约'],
  ['San Francisco, California', '旧金山'],
  ['St. Petersburg, Florida', '圣彼得堡'],
  ['Tampa Bay', '坦帕湾'],
  ['Washington, District of Columbia', '华盛顿'],
  ['Washington, DC', '华盛顿'],
  ['Florida', '佛罗里达'],
  ['Ohio', '俄亥俄'],
];

const TEXT_TRANSLATIONS = [
  [/FIFA World Cup/gi, '世界杯'],
  [/World Cup/gi, '世界杯'],
  [/Formula 1/gi, '一级方程式'],
  [/Post Season/gi, '季后赛'],
  [/Postseason/gi, '季后赛'],
  [/Regular Season/gi, '常规赛'],
  [/Preseason/gi, '季前赛'],
  [/Group Stage/gi, '小组赛'],
  [/Finals/gi, '总决赛'],
  [/Final/gi, '决赛'],
  [/Semifinal/gi, '半决赛'],
  [/Semi-Final/gi, '半决赛'],
  [/Quarterfinal/gi, '四分之一决赛'],
  [/Quarter-Final/gi, '四分之一决赛'],
  [/Knockout/gi, '淘汰赛'],
  [/Grand Slam/gi, '大满贯'],
  [/Australian Open/gi, '澳大利亚网球公开赛'],
  [/Roland-Garros/gi, '法国网球公开赛'],
  [/Wimbledon/gi, '温布尔登网球锦标赛'],
  [/US Open/gi, '美国网球公开赛'],
  [/Match/gi, '比赛'],
  [/Round/gi, '第'],
  [/Schedule/gi, '赛程'],
  [/session/gi, '阶段'],
];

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
function formatMonthLabel(month) {
  const raw = String(month || '').trim();
  if (!raw) return '';
  return MONTH_LABELS[raw.toUpperCase()] || raw.replace(/^0?(\d{1,2})$/, '$1月');
}
function formatShortWeekday(day) {
  return WEEKDAY_SHORT_LABELS[day.weekday] || WEEKDAY_SHORT_LABELS[day.date] || day.date || '';
}
function localizeText(value) {
  let text = String(value || '').trim();
  TEXT_TRANSLATIONS.forEach(([pattern, replacement]) => {
    text = text.replace(pattern, replacement);
  });
  return text;
}
function displayTeamName(team) {
  const raw = team?.name || team?.code || '待定';
  return TEAM_NAME_ZH[raw] || raw;
}
function displayTeamCity(team) {
  if (!team?.city) return '';
  return CITY_NAME_ZH[team.city] || TEAM_NAME_ZH[team.city] || team.city;
}
function displayTeamLabel(team) {
  return displayTeamCity(team) || displayTeamName(team);
}
function displayVenue(value) {
  if (!value) return '';
  let text = String(value);
  VENUE_TEXT_ZH.forEach(([from, to]) => {
    text = text.replaceAll(from, to);
  });
  return text;
}
function formatTeamSub(team) {
  return [
    displayTeamCity(team),
    team?.record,
    team?.rank ? `第 ${team.rank}` : null,
  ].filter(Boolean).join(' · ');
}
function getEventKicker(event) {
  if (!event) return '';
  if (event.kicker) return localizeText(event.kicker);
  return getSportName(event);
}
function getEventTitle(event) {
  if (!event) return '';
  if (event.away && event.home && event.sport !== 'f1') {
    return `${displayTeamName(event.away)} VS ${displayTeamName(event.home)}`;
  }
  return localizeText(event.headline || event.stage || getSportName(event));
}
function getEventStory(event) {
  if (!event) return '';
  if (event.story && /[\u4e00-\u9fa5]/.test(event.story)) {
    return localizeText(event.story);
  }
  if (event.sport === 'f1') {
    const stage = localizeText(event.stage || event.headline || '本阶段');
    if (event.status === 'final') return `${stage}已经结束，赛程结果以实时数据为准。`;
    if (event.status === 'live') return `${stage}正在进行，赛况实时更新。`;
    return `${stage}将于 ${event.time || '待定'} 开始。`;
  }
  if (event.away && event.home) {
    const matchup = `${displayTeamName(event.away)}对阵${displayTeamName(event.home)}`;
    if (event.status === 'final') {
      const hasScore = event.away.score !== undefined && event.away.score !== null
        && event.home.score !== undefined && event.home.score !== null;
      return hasScore
        ? `${matchup}已经结束，比分 ${event.away.score} – ${event.home.score}。`
        : `${matchup}已经结束。`;
    }
    if (event.status === 'live') return `${matchup}正在进行，比分和赛况实时更新。`;
    return `${matchup}将于 ${event.time || '待定'} 开赛。`;
  }
  return localizeText(event.story || '');
}
function formatTime(value) {
  if (!value) return '-';
  try {
    return new Date(value).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '-';
  }
}
function formatTimezone(value) {
  if (value === 'Asia/Shanghai') return '北京时间';
  return value || '';
}
function getSourceSummary(scheduleData) {
  const entries = Object.entries(scheduleData?.sources || {});
  if (entries.length === 0) {
    return { primary: '实时数据', secondary: '等待数据源' };
  }
  const ok = entries.filter(([, info]) => ['ok', 'empty', 'stale'].includes(info.status)).length;
  const stale = entries.filter(([, info]) => info.status === 'stale').length;
  const failed = entries.length - ok;
  const primary = `${ok}/${entries.length} 个数据源可用`;
  const bits = [];
  if (stale > 0) bits.push(`${stale} 个缓存数据`);
  if (failed > 0) bits.push(`${failed} 个失败`);
  bits.push(formatTime(scheduleData.generatedAt));
  return { primary, secondary: bits.join(' · ') };
}
function displayWorldCupOutcome(event, outcome) {
  const key = outcome?.outcomeKey;
  if (key === 'draw') return '平局';
  if (key === 'over') return localizeWorldCupText(outcome?.label || '大球');
  if (key === 'under') return localizeWorldCupText(outcome?.label || '小球');
  if (key === 'yes') return '是';
  if (key === 'no') return '否';
  if (key === 'home' || key === 'advance_home') return displayTeamName(event.home || event.homeTeam);
  if (key === 'away' || key === 'advance_away') return displayTeamName(event.away || event.awayTeam);
  return localizeText(outcome?.label || '结果');
}
function localizeWorldCupText(value) {
  let text = localizeText(value || '');
  Object.entries(TEAM_NAME_ZH).forEach(([from, to]) => {
    text = text.replaceAll(from, to);
  });
  [
    ['Market probability', '市场概率'],
    ['FIFA ranking', 'FIFA 排名'],
    ['World Cup history', '世界杯历史'],
    ['Context limit', '背景数据限制'],
    ['Draw risk', '平局风险'],
    ['Data quality', '数据质量'],
    ['bookmaker margin', '庄家利润'],
    ['Bookmakers disagree materially, so read the consensus with caution.', 'bookmaker 分歧较大，解读共识时要更谨慎。'],
    ['Bookmakers mostly agree, but the price range is visible.', 'bookmaker 大体一致，但能看到明显价差。'],
    ['Bookmakers are closely aligned on this market.', 'bookmaker 在这个市场上的方向比较一致。'],
    ['Only one bookmaker is available, so there is no real cross-book consensus yet.', '当前只有一个 bookmaker，还不能形成真正的跨来源共识。'],
    ['Most books are aligned around', '多数来源集中在'],
    ['Lines range from', '盘口范围从'],
    ['compare prices only after noting the line.', '比较赔率前要先确认盘口线。'],
    ['movement', '变化'],
  ].forEach(([from, to]) => {
    text = text.replaceAll(from, to);
  });
  return text;
}
function formatPercent(value, digits = 1) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return '-';
  return `${(Number(value) * 100).toFixed(digits)}%`;
}
function formatAmericanOdds(value) {
  if (value === undefined || value === null || value === '') return '-';
  const num = Number(value);
  if (Number.isNaN(num)) return String(value);
  return num > 0 ? `+${num}` : String(num);
}
function formatConsensusOdds(outcome) {
  const primary = outcome.medianAmericanOdds ?? outcome.americanOdds;
  const best = outcome.bestAmericanOdds;
  const worst = outcome.worstAmericanOdds;
  if (best != null && worst != null && best !== worst) {
    return `${formatAmericanOdds(worst)} 至 ${formatAmericanOdds(best)}`;
  }
  return formatAmericanOdds(primary);
}
function formatProbabilityRange(value) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return '-';
  return `${(Number(value) * 100).toFixed(1)} pct`;
}
function formatSignedNumber(value) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return '-';
  const num = Number(value);
  const text = Number.isInteger(num) ? String(num) : String(Number(num.toFixed(2)));
  return num > 0 ? `+${text}` : text;
}
function formatWorldCupConfidence(value) {
  return {
    strong: '强势热门',
    moderate: '中等热门',
    slight: '小幅热门',
    balanced: '市场接近',
    data_limited: '数据有限',
    stale: '赔率过期',
  }[value] || '数据有限';
}
function formatWorldCupMarketType(type, label) {
  if (type === 'three_way_result') return '90 分钟赛果';
  if (type === 'team_to_advance') return '晋级市场';
  if (type === 'handicap') return '让球盘口';
  if (type === 'total_goals') return '总进球';
  if (type === 'draw_no_bet') return '平局退款';
  if (type === 'both_teams_to_score') return '双方进球';
  return localizeText(label || '市场类型待确认');
}
function formatWorldCupMarketKey(key) {
  return {
    h2h: '赛果',
    h2h_3_way: '赛果',
    spreads: '让球',
    alternate_spreads: '备选让球',
    totals: '总进球',
    alternate_totals: '备选总进球',
    draw_no_bet: '平局退款',
    btts: '双方进球',
  }[key] || localizeText(String(key || 'market').replaceAll('_', ' '));
}
function formatWorldCupDisagreement(disagreement) {
  const level = disagreement?.level || 'unknown';
  const range = disagreement?.maxProbabilityRange != null ? ` · 最大差 ${formatProbabilityRange(disagreement.maxProbabilityRange)}` : '';
  return ({
    low: '低分歧',
    medium: '中等分歧',
    high: '高分歧',
    unknown: '分歧未知',
  }[level] || '分歧未知') + range;
}
function formatWorldCupFreshness(freshness) {
  if (!freshness) return '';
  if (freshness.state === 'stale') return `已过期 ${formatAge(freshness.ageSeconds)}`;
  if (freshness.state === 'fresh') return `新鲜 ${formatAge(freshness.ageSeconds)}`;
  return '状态未知';
}
function formatAge(seconds) {
  const value = Number(seconds || 0);
  if (value < 60) return `${Math.max(0, Math.round(value))} 秒`;
  if (value < 3600) return `${Math.round(value / 60)} 分钟`;
  return `${Math.round(value / 3600)} 小时`;
}
function formatWorldCupMovement(movement) {
  const delta = Math.abs(Number(movement?.deltaProbabilityPoints || 0)).toFixed(1);
  const base = movement?.baseline === 'previous_snapshot' ? '较上次快照' : '较开盘';
  if (movement?.direction === 'flat') return `${base}基本不变`;
  if (movement?.direction === 'toward') return `${base}升 ${delta} 个百分点`;
  return `${base}降 ${delta} 个百分点`;
}
function buildWorldCupConsensusSummary(event, odds) {
  const primary = odds.primaryMarket || {};
  const source = odds.sourceSummary || {};
  const favorite = odds.favoriteOutcomeKey
    ? displayWorldCupOutcome(event, { outcomeKey: odds.favoriteOutcomeKey, label: odds.favoriteLabel })
    : null;
  const bookmakerCount = source.bookmakerCount || primary.bookmakerCount;
  const marketCount = source.marketCount || odds.markets?.length;
  const base = bookmakerCount
    ? `${bookmakerCount} 家 bookmaker、${marketCount || 1} 个市场形成当前视图`
    : '当前使用可读赔率形成市场视图';
  if (!favorite) return `${base}；还没有稳定偏好。`;
  return `${base}；主市场更看好 ${favorite}，以中位去水概率展示，避免单一来源噪声。`;
}
function formatLineSummary(summary) {
  if (!summary) return '';
  if (summary.pointRange != null && Math.abs(Number(summary.pointRange)) >= 0.001) {
    return `盘口线 ${formatSignedNumber(summary.pointMin)} 到 ${formatSignedNumber(summary.pointMax)}`;
  }
  if (summary.pointMedian != null) return `盘口线集中在 ${formatSignedNumber(summary.pointMedian)}`;
  return summary.message || '';
}
function formatProfileCoverage(coverage) {
  const statuses = [
    coverage.rankingStatus,
    coverage.recentFormStatus,
    coverage.historyStatus,
    coverage.corePlayersStatus,
    coverage.injuryStatus,
    coverage.styleStatus,
  ];
  const complete = statuses.filter((item) => item === 'fresh' || item === 'complete').length;
  const partial = statuses.filter((item) => item === 'partial').length;
  const planned = statuses.filter((item) => item === 'planned').length;
  if (planned >= 4) return '资料规划中';
  if (complete >= 3) return '基础资料已覆盖';
  if (partial > 0) return '资料部分覆盖';
  return '覆盖状态待确认';
}
function formatShortTime(value) {
  if (!value) return '-';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false });
}
function formatDataQualityCode(code) {
  return {
    odds_missing: '暂无赔率',
    odds_stale: '赔率过期',
    odds_partial: '赔率不完整',
    odds_conflict: '数据冲突',
    market_limited: '市场有限',
    profile_gap: '资料缺口',
    provider_quota_limited: '来源限额',
    provider_auth_error: '来源认证失败',
    provider_error: '来源异常',
    provider_empty: '来源无盘口',
    provider_not_configured: '来源未配置',
    history_missing: '历史数据有限',
    ranking_stale: '排名需刷新',
    market_ambiguous: '市场类型提示',
    source_error: '数据源异常',
    source_limited: '来源有限',
  }[code] || '数据提示';
}
function formatWorldCupAIErrorMessage(error) {
  return {
    not_configured: '这台 SportsBoard 后端还没有配置 DeepSeek API key。',
    data_insufficient: '当前比赛的赔率、球队背景或数据质量信息还不够完整，AI 不应该硬编。',
    provider_error: 'AI 服务暂时没有成功返回结果，可以稍后再试。',
    rate_limited: 'AI 服务暂时限流，可以稍后再试。',
    invalid_provider_response: 'AI 返回内容格式不符合页面要求，所以没有展示。',
    unsafe_output: 'AI 返回内容没有通过安全文案检查，所以没有展示。',
    in_progress: '这场比赛已有一次 AI 分析正在进行，请稍等。',
    network_error: '无法连接到本地后端，请稍后再试。',
  }[error?.code] || localizeWorldCupText(error?.message || 'AI 分析暂时不可用。');
}
function translateWorldCupTerm(term) {
  return {
    'Consensus probability': '共识概率',
    'American odds': '美式赔率',
    'Implied probability': '隐含概率',
    'Bookmaker margin': '庄家利润',
    '90-minute result': '90 分钟赛果',
    Movement: '赔率变化',
    'Source disagreement': '来源分歧',
  }[term] || term;
}
function translateWorldCupHelp(text) {
  const translations = [
    ["A cross-bookmaker view after removing each bookmaker's margin, usually shown as a median to reduce one-book noise.", '把每家 bookmaker 的利润扣掉后，再用中位数看整体共识，减少单一来源噪声。'],
    ['A minus number means the market favorite; a plus number means the payout is larger because the outcome is less expected.', '负数通常代表市场更看好这一边；正数越大，代表市场认为发生概率越低。'],
    ['The odds converted into a rough percentage before removing the bookmaker margin.', '把赔率换算成百分比，但还没扣掉市场里的庄家利润。'],
    ['The extra percentage built into the market; adjusted probabilities remove it so outcomes are easier to compare.', '赔率市场里多出来的那部分百分比；扣掉后更容易比较三种结果。'],
    ["Soccer's normal market for regulation time: home win, draw, or away win.", '足球常见的常规时间市场：主队胜、平局、客队胜。'],
    ['How the market probability changed compared with a previous local snapshot or the opening number.', '和上次本地快照或开盘赔率相比，市场概率往哪边动了。'],
    ['How far bookmakers differ after margin adjustment; a larger range means the market signal is less clean.', '去水后各来源差得越大，说明市场信号越不干净。'],
  ];
  let value = String(text || '');
  translations.forEach(([from, to]) => { value = value.replace(from, to); });
  return value;
}
function hexToRgba(hex, a) {
  const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex);
  if (!m) return `rgba(255,255,255,${a})`;
  return `rgba(${parseInt(m[1], 16)},${parseInt(m[2], 16)},${parseInt(m[3], 16)},${a})`;
}
