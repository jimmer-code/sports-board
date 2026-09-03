import React from 'react';
import { SPORTS } from './metadata.jsx';
import {
  getSportColor,
  getSportName,
  formatMonthLabel,
  formatShortWeekday,
  displayTennisPlayerName,
  tennisPlayerNamePair,
  getTennisDivision,
  formatTennisDivision,
  formatTennisRound,
  formatTennisPlayerSub,
  isTennisDivisionView,
  countTennisDivisions,
  pickSeededTennisHero,
  compareTennisSeedOrder,
  displayTeamName,
  displayTeamCity,
  displayTeamLabel,
  displayTeamCode,
  displayVenue,
  formatTeamSub,
  getEventKicker,
  getEventTitle,
  getEventStory,
  formatTime,
  formatTimezone,
  getSourceSummary,
  hexToRgba,
  TeamLogo,
  ArrowIcon,
  F1TrackVisual,
} from './shared-helpers.jsx';

const DetailPanel = React.lazy(() => import('./detail-panel.jsx'));

const SPORT_FILTER_ORDER = ['nba', 'mlb', 'tennis', 'f1'];
const VIEW_STATE_STORAGE_KEY = 'sportsBoard.variantD.viewState.v1';
const TENNIS_DIVISIONS = [
  { key: 'men', label: '男子单打' },
  { key: 'women', label: '女子单打' },
];

function pageScheduleStart() {
  if (typeof window === 'undefined') return null;
  try {
    return new URLSearchParams(window.location.search).get('start') || null;
  } catch {
    return null;
  }
}

function readVariantDViewState() {
  if (typeof window === 'undefined') return {};
  const start = pageScheduleStart();
  try {
    const raw = window.localStorage.getItem(VIEW_STATE_STORAGE_KEY);
    if (!raw) return start ? { dayKey: start } : {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return start ? { dayKey: start } : {};
    return start ? { ...parsed, dayKey: start } : parsed;
  } catch {
    return start ? { dayKey: start } : {};
  }
}

function writeVariantDViewState(state) {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(VIEW_STATE_STORAGE_KEY, JSON.stringify({
      dayKey: state.dayKey || null,
      sports: Array.isArray(state.sports) ? state.sports : [],
      statuses: Array.isArray(state.statuses) ? state.statuses : [],
      selectedEventId: state.selectedEventId || null,
    }));
  } catch {
    // Ignore storage failures; the dashboard should still work without persistence.
  }
}

function scheduleRequestUrl() {
  const params = new URLSearchParams({ days: '3', view: 'dashboard' });
  if (typeof window !== 'undefined') {
    const pageParams = new URLSearchParams(window.location.search);
    ['sports', 'days', 'tz', 'timezone', 'start'].forEach((key) => {
      const value = pageParams.get(key);
      if (value) params.set(key, value);
    });
  }
  return `/api/schedule?${params.toString()}`;
}

// =============================================================
// 根组件
// =============================================================
const VariantD = function VariantD() {
  const initialViewStateRef = React.useRef(null);
  if (initialViewStateRef.current === null) {
    initialViewStateRef.current = readVariantDViewState();
  }
  const initialViewState = initialViewStateRef.current;
  const [scheduleData, setScheduleData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState(null);
  const [lastFetchAt, setLastFetchAt] = React.useState(null);
  const [filter, setFilter] = React.useState(() => ({
    sports: new Set(initialViewState.sports || []),       // 空 = 全部
    statuses: new Set(initialViewState.statuses || []),   // 空 = 全部
  }));
  const [activeDay, setActiveDay] = React.useState(0);
  const [activeDayKey, setActiveDayKey] = React.useState(initialViewState.dayKey || null);
  const [selected, setSelected] = React.useState(null);
  const [selectedEventId, setSelectedEventId] = React.useState(initialViewState.selectedEventId || null);
  const [tennisDivision, setTennisDivision] = React.useState('men');
  const [sidebarOpen, setSidebarOpen] = React.useState(false);

  const fetchSchedule = React.useCallback(async (options = {}) => {
    const silent = options.silent === true;
    try {
      if (!silent) setLoading(true);
      setError(null);
      const resp = await fetch(scheduleRequestUrl());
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
    if (days.length === 0) return;
    if (activeDayKey) {
      const index = days.findIndex((item) => item.key === activeDayKey);
      if (index >= 0 && index !== activeDay) {
        setActiveDay(index);
        return;
      }
      if (index < 0) {
        setActiveDayKey(null);
      }
    }
    if (activeDay >= days.length) setActiveDay(0);
  }, [activeDay, activeDayKey, days]);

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

  const tennisDivisionVisible = React.useMemo(
    () => isTennisDivisionView(allEvents, filter),
    [allEvents, filter],
  );
  const tennisDivisionCounts = React.useMemo(
    () => countTennisDivisions(allEvents, filter.statuses),
    [allEvents, filter.statuses],
  );

  // 过滤
  const filtered = allEvents.filter((e) => {
    if (filter.sports.size > 0 && !filter.sports.has(e.sport)) return false;
    if (filter.statuses.size > 0 && !filter.statuses.has(e.status)) return false;
    if (tennisDivisionVisible && e.sport === 'tennis' && getTennisDivision(e) !== tennisDivision) return false;
    return true;
  });

  // 网球单打视图优先按双方最高种子排序；其他视图保持状态 / 时间排序。
  const sorted = [...filtered].sort((a, b) => {
    if (tennisDivisionVisible && a.sport === 'tennis' && b.sport === 'tennis') {
      const seedOrder = compareTennisSeedOrder(a, b);
      if (seedOrder !== 0) return seedOrder;
    }
    const rank = { live: 0, upcoming: 1, final: 2 };
    if (rank[a.status] !== rank[b.status]) return rank[a.status] - rank[b.status];
    if (a.status === 'upcoming') return (a.time || '').localeCompare(b.time || '');
    return 0;
  });

  const seededTennisHero = tennisDivisionVisible ? pickSeededTennisHero(sorted, tennisDivision) : null;
  const baseHeroEvents = sorted.filter((e) => e.heroEligible || e.tier === 'hero');
  const heroEvents = seededTennisHero
    ? [
        seededTennisHero,
        ...baseHeroEvents.filter((e) => e.id !== seededTennisHero.id && e.sport !== 'tennis'),
      ]
    : baseHeroEvents;
  const heroIds = new Set(heroEvents.map((e) => e.id));
  const rest = sorted.filter((e) => !heroIds.has(e.id));
  const currentDayEvents = React.useMemo(() => Object.values(eventsByDay).flat(), [eventsByDay]);

  React.useEffect(() => {
    writeVariantDViewState({
      dayKey: day?.key || activeDayKey || null,
      sports: [...filter.sports],
      statuses: [...filter.statuses],
      selectedEventId,
    });
  }, [activeDayKey, day?.key, filter, selectedEventId]);

  React.useEffect(() => {
    if (!selectedEventId || currentDayEvents.length === 0) return;
    const nextSelected = currentDayEvents.find((event) => event.id === selectedEventId);
    if (!nextSelected) {
      setSelected(null);
      setSelectedEventId(null);
      return;
    }
    if (!selected || selected.id !== nextSelected.id || selected !== nextSelected) {
      setSelected(nextSelected);
    }
  }, [currentDayEvents, selected, selectedEventId]);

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
  const clearAll = () => {
    setFilter({ sports: new Set(), statuses: new Set() });
    setTennisDivision('men');
  };
  const selectDay = (index) => {
    setActiveDay(index);
    setActiveDayKey(days[index]?.key || null);
  };
  const selectEvent = (event) => {
    setSelected(event);
    setSelectedEventId(event?.id || null);
  };
  const closeDetail = () => {
    setSelected(null);
    setSelectedEventId(null);
  };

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
            onSelect={selectDay}
            eventCounts={days.map((d) => (eventsByDay[d.key] || []).length)}
          />

          {tennisDivisionVisible && (
            <TennisDivisionTabs
              value={tennisDivision}
              counts={tennisDivisionCounts}
              onChange={setTennisDivision}
            />
          )}

          {sorted.length === 0 ? (
            <EmptyState onClear={clearAll} />
          ) : (
            <>
              {heroEvents.length > 0 && (
                <section className="vd-hero-stack">
                  {heroEvents.map((e) => (
                    <HeroCard key={e.id} event={e} onClick={() => selectEvent(e)} />
                  ))}
                </section>
              )}

              {rest.length > 0 && (
                <section className="vd-grid-section">
                  <div className="vd-grid-head">
                    <span className="vd-eyebrow">
                      {heroEvents.length > 0 ? '同日其他' : '赛事列表'} · {rest.length} 场
                    </span>
                    <span className="vd-eyebrow vd-eyebrow-muted">{tennisDivisionVisible ? '按种子排序' : '按状态排序'}</span>
                  </div>
                  <div className="vd-grid">
                    {rest.map((e) => (
                      <EventCard key={e.id} event={e} onClick={() => selectEvent(e)} />
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </main>
      </div>

      <Footer scheduleData={scheduleData} lastFetchAt={lastFetchAt} />

      {selected && (
        <React.Suspense fallback={null}>
          <DetailPanel event={selected} onClose={closeDetail} />
        </React.Suspense>
      )}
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

function TennisDivisionTabs({ value, counts, onChange }) {
  return (
    <div className="vd-tennis-division" aria-label="网球单打组别">
      <div className="vd-tennis-division-head">
        <span className="vd-eyebrow">网球单打</span>
      </div>
      <div className="vd-tennis-division-control" role="radiogroup" aria-label="选择男子或女子单打">
        {TENNIS_DIVISIONS.map((division) => {
          const active = value === division.key;
          const count = counts[division.key] || 0;
          return (
            <button
              key={division.key}
              type="button"
              role="radio"
              aria-checked={active}
              className={'vd-tennis-division-btn' + (active ? ' vd-active' : '')}
              onClick={() => onChange(division.key)}
              disabled={count === 0 && !active}
            >
              <span>{division.label}</span>
              <span className="vd-tennis-division-count">{count} 场</span>
            </button>
          );
        })}
      </div>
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
            {event.sport === 'tennis' && (
              <span className="vd-hero-kicker-badge">
                {formatTennisDivision(getTennisDivision(event))}
              </span>
            )}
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
              <span>{displayTeamCode(event.away.code) || '客'}</span>
              {event.linescores.away.map((v, i) => <span key={`ma${i}`}>{v}</span>)}
            </div>
            <div className="vd-hero-mobile-line-row">
              <span>{displayTeamCode(event.home.code) || '主'}</span>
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
  const pair = tennisPlayerNamePair(player);
  return (
    <div className="vd-hero-tennis-player">
      <div className="vd-hero-team-name vd-entity-name" style={{ fontSize: 20 }}>
        <span className="vd-entity-name-primary">{pair.primary}</span>
        {pair.secondary ? <span className="vd-entity-name-secondary">{pair.secondary}</span> : null}
      </div>
      <div className="vd-hero-team-sub">{formatTennisPlayerSub(player)}</div>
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

// =============================================================
// Event Card (列表项)
// =============================================================
function EventCard({ event, onClick }) {
  const color = getSportColor(event);
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';
  const isTennis = event.sport === 'tennis';
  const roundLabel = isTennis ? formatTennisRound(event.stage) : '';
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
        <div className="vd-card-head-meta">
          {roundLabel && <span className="vd-card-round">{roundLabel}</span>}
          {isLive && (
            <span className="vd-card-live">
              <span className="vd-live-dot" />
              {event.clock}
            </span>
          )}
        </div>
      </div>
      <div className="vd-card-mid">
        {event.sport === 'f1' ? (
          <F1CardMid event={event} />
        ) : isTennis ? (
          <TennisCardMid event={event} />
        ) : (
          <MatchupCardMid event={event} />
        )}
      </div>
      <div className="vd-card-foot">
        <span className="vd-card-venue">
          {displayVenue(event.venue || event.circuit)}
        </span>
        <div className="vd-card-right">
          {isFinal && <span className="vd-card-final">终场</span>}
          <span className="vd-card-time">{event.time}</span>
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
  // Prefer the city for compact cards, falling back to the full participant name.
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
            <span>{displayTeamCode(event.away.code) || '客'}</span>
            {event.linescores.away.map((v, i) => <span key={`a${i}`}>{v}</span>)}
          </div>
          <div className="vd-card-matchup-line-row">
            <span>{displayTeamCode(event.home.code) || '主'}</span>
            {event.linescores.home.map((v, i) => <span key={`h${i}`}>{v}</span>)}
          </div>
        </div>
      )}
    </div>
  );
}

function renderTennisNameBlock(player, extraClass) {
  const pair = tennisPlayerNamePair(player);
  return (
    <span className={'vd-card-tennis-name vd-entity-name' + (extraClass ? ' ' + extraClass : '')}>
      <span className="vd-entity-name-primary">{pair.primary}</span>
      {pair.secondary ? <span className="vd-entity-name-secondary">{pair.secondary}</span> : null}
    </span>
  );
}

function TennisCardMid({ event }) {
  const sets = event.sets;
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const currentSet = event.currentSet;
  const hasScores = Boolean(sets && sets.away && sets.away.length > 0);

  // Unified 3-row structure so every tennis card has the same shape:
  // row 1 = away player + away sets-won, row 2 = set scores (or "VS" for
  // upcoming), row 3 = home sets-won + home player. This keeps cards visually
  // aligned regardless of score state.
  let middle;
  if (hasScores) {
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
          <span className="vd-card-tennis-set-num vd-card-tennis-set-away">{a.value}</span>
          <span className="vd-card-tennis-set-dash">-</span>
          <span className="vd-card-tennis-set-num vd-card-tennis-set-home">{h.value}</span>
        </span>
      );
    }
    middle = (
      <div className="vd-card-tennis-sets" aria-label="盘分">
        {cells.map((c, i) => <span key={i} className="vd-card-tennis-set-wrap">{c}</span>)}
      </div>
    );
  } else {
    middle = (
      <div className="vd-card-tennis-sets vd-card-tennis-sets-empty" aria-label="尚未开赛">
        <span className="vd-card-vs">VS</span>
      </div>
    );
  }

  return (
    <div className="vd-card-tennis">
      <div className="vd-card-tennis-head">
        {renderTennisNameBlock(event.away)}
        <span className="vd-card-tennis-sets-won">{setsWon.away}</span>
      </div>
      {middle}
      <div className="vd-card-tennis-head">
        {renderTennisNameBlock(event.home)}
        <span className="vd-card-tennis-sets-won">{setsWon.home}</span>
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
