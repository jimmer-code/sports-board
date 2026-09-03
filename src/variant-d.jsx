import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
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
  tennisPlayerSeed,
  formatTennisCountry,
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
  TeamLogo,
  ArrowIcon,
  F1TrackVisual,
} from './shared-helpers.jsx';

const DetailPanel = React.lazy(() => import('./detail-panel.jsx'));

const SPORT_KEYS = ['nba', 'mlb', 'tennis', 'f1'];
const VIEW_STATE_KEY = 'sportsBoard.viewState.v2';

function readStoredState() {
  try {
    const raw = localStorage.getItem(VIEW_STATE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveStoredState(state) {
  try {
    localStorage.setItem(VIEW_STATE_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage errors
  }
}

// -------------------------------------------------------------
// Root Component
// -------------------------------------------------------------
export default function VariantD() {
  const initialRef = useRef(readStoredState());
  const initial = initialRef.current;

  const [scheduleData, setScheduleData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [lastFetchAt, setLastFetchAt] = useState(null);

  const urlParams = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
  const initialSports = urlParams?.get('sport') ? [urlParams.get('sport')] : (initial.sports || []);
  const initialStatuses = urlParams?.get('status') ? [urlParams.get('status')] : (initial.statuses || []);
  const initialMode = urlParams?.get('mode') || initial.viewMode || 'grid';
  const initialQuery = urlParams?.get('q') || '';
  const initialDetailId = urlParams?.get('detail') || null;
  const initialDayKey = urlParams?.get('start') || urlParams?.get('day') || initial.dayKey || null;

  const [activeDay, setActiveDay] = useState(0);
  const [activeDayKey, setActiveDayKey] = useState(initialDayKey);

  const [filter, setFilter] = useState(() => ({
    sports: new Set(initialSports),
    statuses: new Set(initialStatuses),
  }));

  const [tennisDivision, setTennisDivision] = useState(initial.tennisDivision || 'all');
  const [searchQuery, setSearchQuery] = useState(initialQuery);
  const [viewMode, setViewMode] = useState(initialMode); // 'grid' | 'list'
  const [selectedEvent, setSelectedEvent] = useState(null);

  // Data fetching
  const fetchSchedule = useCallback(async (options = {}) => {
    const silent = options.silent === true;
    try {
      if (!silent) setLoading(true);
      setError(null);
      const url = '/api/schedule?days=3&view=dashboard';
      const resp = await fetch(url);
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        throw new Error(data.message || `HTTP ${resp.status}`);
      }
      setScheduleData(data);
      setLastFetchAt(new Date().toISOString());
    } catch (err) {
      setError({
        message: err.message || '无法连接赛事服务',
        time: new Date().toISOString(),
      });
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSchedule();
  }, [fetchSchedule]);

  // Handle direct detail deep link
  useEffect(() => {
    if (!initialDetailId || !scheduleData) return;
    const all = Object.values(scheduleData.eventsByDay || {}).flat();
    const match = all.find((e) => e.id === initialDetailId);
    if (match) setSelectedEvent(match);
  }, [initialDetailId, scheduleData]);

  // Live polling
  const hasLive = scheduleData?.hasLive === true;
  useEffect(() => {
    const interval = hasLive ? 30_000 : 180_000;
    const timer = setInterval(() => fetchSchedule({ silent: true }), interval);
    return () => clearInterval(timer);
  }, [fetchSchedule, hasLive]);

  // Sync state to local storage
  useEffect(() => {
    saveStoredState({
      dayKey: activeDayKey,
      sports: Array.from(filter.sports),
      statuses: Array.from(filter.statuses),
      tennisDivision,
      viewMode,
    });
  }, [activeDayKey, filter, tennisDivision, viewMode]);

  const days = scheduleData?.days || [];
  const eventsByDay = scheduleData?.eventsByDay || {};
  const day = days[activeDay] || days[0];
  const allEvents = day ? eventsByDay[day.key] || [] : [];

  // Match activeDay with activeDayKey
  useEffect(() => {
    if (days.length === 0) return;
    if (activeDayKey) {
      const idx = days.findIndex((d) => d.key === activeDayKey);
      if (idx >= 0 && idx !== activeDay) {
        setActiveDay(idx);
        return;
      }
    }
  }, [activeDay, activeDayKey, days]);

  // Counts
  const sportCounts = useMemo(() => {
    const c = {};
    allEvents.forEach((e) => {
      c[e.sport] = (c[e.sport] || 0) + 1;
    });
    return c;
  }, [allEvents]);

  const statusCounts = useMemo(() => ({
    live: allEvents.filter((e) => e.status === 'live').length,
    upcoming: allEvents.filter((e) => e.status === 'upcoming').length,
    final: allEvents.filter((e) => e.status === 'final').length,
  }), [allEvents]);

  const tennisDivisionCounts = useMemo(() => {
    const c = { all: 0, men: 0, women: 0 };
    allEvents.forEach((e) => {
      if (e.sport === 'tennis') {
        c.all++;
        const div = getTennisDivision(e);
        if (div === 'men') c.men++;
        if (div === 'women') c.women++;
      }
    });
    return c;
  }, [allEvents]);

  // Filtering
  const filteredEvents = useMemo(() => {
    return allEvents.filter((e) => {
      // Sport filter
      if (filter.sports.size > 0 && !filter.sports.has(e.sport)) return false;

      // Status filter
      if (filter.statuses.size > 0 && !filter.statuses.has(e.status)) return false;

      // Tennis division
      if (e.sport === 'tennis' && tennisDivision !== 'all') {
        if (getTennisDivision(e) !== tennisDivision) return false;
      }

      // Keyword search
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim();
        const awayName = (displayTeamName(e.away) || '').toLowerCase();
        const homeName = (displayTeamName(e.home) || '').toLowerCase();
        const awayEn = (e.away?.name || '').toLowerCase();
        const homeEn = (e.home?.name || '').toLowerCase();
        const venue = (e.venue || e.circuit || '').toLowerCase();
        const stage = (e.stage || '').toLowerCase();
        const headline = (e.headline || '').toLowerCase();

        const match =
          awayName.includes(q) ||
          homeName.includes(q) ||
          awayEn.includes(q) ||
          homeEn.includes(q) ||
          venue.includes(q) ||
          stage.includes(q) ||
          headline.includes(q);

        if (!match) return false;
      }

      return true;
    });
  }, [allEvents, filter, tennisDivision, searchQuery]);

  // Sorting: Live matches first, then seed / time order
  const sortedEvents = useMemo(() => {
    return [...filteredEvents].sort((a, b) => {
      const rank = { live: 0, upcoming: 1, final: 2 };
      if (rank[a.status] !== rank[b.status]) {
        return rank[a.status] - rank[b.status];
      }
      if (a.sport === 'tennis' && b.sport === 'tennis') {
        const seedOrder = compareTennisSeedOrder(a, b);
        if (seedOrder !== 0) return seedOrder;
      }
      return (a.time || '').localeCompare(b.time || '');
    });
  }, [filteredEvents]);

  // Spotlight Hero selection
  const heroEvent = useMemo(() => {
    if (sortedEvents.length === 0) return null;
    // Prefer an active live match first
    const liveMatch = sortedEvents.find((e) => e.status === 'live');
    if (liveMatch) return liveMatch;

    // Or a top seeded tennis hero
    const tennisHero = pickSeededTennisHero(sortedEvents, tennisDivision === 'women' ? 'women' : 'men');
    if (tennisHero) return tennisHero;

    // Or any hero eligible event
    const eligible = sortedEvents.find((e) => e.heroEligible || e.tier === 'hero');
    if (eligible) return eligible;

    return sortedEvents[0];
  }, [sortedEvents, tennisDivision]);

  const restEvents = useMemo(() => {
    if (!heroEvent) return sortedEvents;
    return sortedEvents.filter((e) => e.id !== heroEvent.id);
  }, [sortedEvents, heroEvent]);

  // Toggles
  const toggleSport = (sport) => {
    setFilter((prev) => {
      const next = new Set(prev.sports);
      if (next.has(sport)) next.delete(sport);
      else next.add(sport);
      return { ...prev, sports: next };
    });
  };

  const toggleStatus = (status) => {
    setFilter((prev) => {
      const next = new Set(prev.statuses);
      if (next.has(status)) next.delete(status);
      else next.add(status);
      return { ...prev, statuses: next };
    });
  };

  const clearFilters = () => {
    setFilter({ sports: new Set(), statuses: new Set() });
    setTennisDivision('all');
    setSearchQuery('');
  };

  const handleSelectDay = (index) => {
    setActiveDay(index);
    setActiveDayKey(days[index]?.key || null);
  };

  if (error && !scheduleData) {
    return <ErrorView error={error} onRetry={fetchSchedule} />;
  }

  if (loading && !scheduleData) {
    return <LoadingSkeleton />;
  }

  const isTennisFiltered = filter.sports.has('tennis') || (!filter.sports.size && sportCounts.tennis > 0);

  return (
    <div className="sb-app-root">
      {/* 1. Sticky Navigation Bar */}
      <header className="sb-header-wrap">
        <div className="sb-container sb-header">
          {/* Brand */}
          <div className="sb-brand">
            <div className="sb-brand-logo" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10" />
                <path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20" />
                <path d="M2 12h20" />
              </svg>
            </div>
            <div className="sb-brand-text">
              <span className="sb-brand-name">看球啦</span>
              <span className="sb-brand-sub">SportsBoard</span>
            </div>
          </div>

          {/* Date Slider Pills */}
          <nav className="sb-date-flow" aria-label="选择日期">
            {days.map((d, idx) => {
              const count = (eventsByDay[d.key] || []).length;
              const isActive = activeDay === idx;
              return (
                <button
                  key={d.key}
                  className={`sb-date-tab ${isActive ? 'active' : ''}`}
                  onClick={() => handleSelectDay(idx)}
                >
                  <span>{d.label}</span>
                  <span style={{ opacity: 0.6 }}>·</span>
                  <span>{d.dayNum} {formatMonthLabel(d.month)}</span>
                  <span className="sb-date-tab-count">{count}</span>
                </button>
              );
            })}
          </nav>

          {/* Controls: Search, View Mode, Theme */}
          <div className="sb-header-controls">
            {/* Search Input */}
            <div className="sb-search-box">
              <svg className="sb-search-icon" viewBox="0 0 20 20" fill="currentColor">
                <path fillRule="evenodd" d="M8 4a4 4 0 100 8 4 4 0 000-8zM2 8a6 6 0 1110.89 3.476l4.817 4.817a1 1 0 01-1.414 1.414l-4.816-4.816A6 6 0 012 8z" clipRule="evenodd" />
              </svg>
              <input
                type="text"
                className="sb-search-input"
                placeholder="搜索球员、球队、赛场..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              {searchQuery && (
                <button className="sb-search-clear" onClick={() => setSearchQuery('')} aria-label="清除搜索">
                  ✕
                </button>
              )}
            </div>

            {/* View Switcher: Grid vs List */}
            <div className="sb-view-toggle">
              <button
                className={`sb-view-btn ${viewMode === 'grid' ? 'active' : ''}`}
                onClick={() => setViewMode('grid')}
                title="网格看板视图"
                aria-label="网格看板视图"
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                  <rect x="1.5" y="1.5" width="5.5" height="5.5" rx="1.5" />
                  <rect x="9" y="1.5" width="5.5" height="5.5" rx="1.5" />
                  <rect x="1.5" y="9" width="5.5" height="5.5" rx="1.5" />
                  <rect x="9" y="9" width="5.5" height="5.5" rx="1.5" />
                </svg>
              </button>
              <button
                className={`sb-view-btn ${viewMode === 'list' ? 'active' : ''}`}
                onClick={() => setViewMode('list')}
                title="紧凑列表视图"
                aria-label="紧凑列表视图"
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                  <rect x="2" y="3" width="12" height="2" rx="0.8" />
                  <rect x="2" y="7" width="12" height="2" rx="0.8" />
                  <rect x="2" y="11" width="12" height="2" rx="0.8" />
                </svg>
              </button>
            </div>

            {/* Theme Switcher */}
            <ThemeSwitcher />
          </div>
        </div>
      </header>

      {/* 2. Secondary Filter Sub-bar */}
      <section className="sb-filter-bar-wrap">
        <div className="sb-container sb-filter-bar">
          <div className="sb-filter-left">
            {/* All Sports Pill */}
            <button
              className={`sb-sport-pill ${filter.sports.size === 0 ? 'active' : ''}`}
              onClick={() => setFilter((f) => ({ ...f, sports: new Set() }))}
            >
              <span>全部运动</span>
              <span className="sb-sport-count">{allEvents.length}</span>
            </button>

            {/* Individual Sports Pills */}
            {SPORT_KEYS.map((key) => {
              const meta = SPORTS[key];
              const count = sportCounts[key] || 0;
              if (count === 0) return null;
              const isActive = filter.sports.has(key);
              return (
                <button
                  key={key}
                  className={`sb-sport-pill ${isActive ? 'active' : ''}`}
                  onClick={() => toggleSport(key)}
                >
                  <span className="sb-sport-dot" style={{ background: meta.color }} />
                  <span>{meta.icon} {meta.name}</span>
                  <span className="sb-sport-count">{count}</span>
                </button>
              );
            })}

            {/* Tennis Division Selector (if tennis exists) */}
            {isTennisFiltered && tennisDivisionCounts.all > 0 && (
              <div className="sb-division-group" role="radiogroup" aria-label="网球组别">
                <button
                  className={`sb-division-pill ${tennisDivision === 'all' ? 'active' : ''}`}
                  onClick={() => setTennisDivision('all')}
                >
                  全部单打 ({tennisDivisionCounts.all})
                </button>
                <button
                  className={`sb-division-pill ${tennisDivision === 'men' ? 'active' : ''}`}
                  onClick={() => setTennisDivision('men')}
                >
                  男单 ({tennisDivisionCounts.men})
                </button>
                <button
                  className={`sb-division-pill ${tennisDivision === 'women' ? 'active' : ''}`}
                  onClick={() => setTennisDivision('women')}
                >
                  女单 ({tennisDivisionCounts.women})
                </button>
              </div>
            )}
          </div>

          <div className="sb-filter-right">
            {/* Status Filter Chips */}
            <button
              className={`sb-status-chip ${filter.statuses.size === 0 ? 'active' : ''}`}
              onClick={() => setFilter((f) => ({ ...f, statuses: new Set() }))}
            >
              全部状态
            </button>
            {statusCounts.live > 0 && (
              <button
                className={`sb-status-chip sb-status-chip-live ${filter.statuses.has('live') ? 'active' : ''}`}
                onClick={() => toggleStatus('live')}
              >
                <span className="sb-live-dot" />
                <span>直播中 {statusCounts.live}</span>
              </button>
            )}
            <button
              className={`sb-status-chip ${filter.statuses.has('upcoming') ? 'active' : ''}`}
              onClick={() => toggleStatus('upcoming')}
            >
              未开赛 {statusCounts.upcoming}
            </button>
            <button
              className={`sb-status-chip ${filter.statuses.has('final') ? 'active' : ''}`}
              onClick={() => toggleStatus('final')}
            >
              已结束 {statusCounts.final}
            </button>
          </div>
        </div>
      </section>

      {/* 3. Main Content Area */}
      <main className="sb-container" style={{ flex: 1 }}>
        {sortedEvents.length === 0 ? (
          <EmptyView onReset={clearFilters} />
        ) : (
          <>
            {/* Spotlight Hero Section */}
            {heroEvent && !searchQuery && (
              <section className="sb-hero-wrap">
                <HeroCard event={heroEvent} onSelect={() => setSelectedEvent(heroEvent)} />
              </section>
            )}

            {/* Match Grid or List Section */}
            <section style={{ marginTop: 24 }}>
              <div className="sb-section-bar">
                <div className="sb-section-title">
                  <span>{heroEvent && !searchQuery ? '同日所有赛事' : '赛事列表'}</span>
                  <span className="sb-section-count">{sortedEvents.length} 场</span>
                </div>
                <span className="sb-section-sort">
                  {isTennisFiltered ? '优先种子选手排序' : '按比赛阶段与时间排序'}
                </span>
              </div>

              {viewMode === 'grid' ? (
                <div className="sb-grid">
                  {(searchQuery ? sortedEvents : restEvents).map((event) => (
                    <MatchCard
                      key={event.id}
                      event={event}
                      onSelect={() => setSelectedEvent(event)}
                    />
                  ))}
                </div>
              ) : (
                <div className="sb-list">
                  {(searchQuery ? sortedEvents : restEvents).map((event) => (
                    <MatchRow
                      key={event.id}
                      event={event}
                      onSelect={() => setSelectedEvent(event)}
                    />
                  ))}
                </div>
              )}
              </section>
            </>
          )}
      </main>

      {/* 4. Footer */}
      <footer className="sb-foot">
        <div className="sb-container">
          <p>
            看球啦 · 实时体育看板 · 数据更新于 {formatTime(lastFetchAt)} · 时区 {scheduleData ? formatTimezone(scheduleData.timezone) : 'Asia/Shanghai'}
          </p>
        </div>
      </footer>

      {/* 5. Detail Modal */}
      {selectedEvent && (
        <React.Suspense fallback={null}>
          <DetailPanel event={selectedEvent} onClose={() => setSelectedEvent(null)} />
        </React.Suspense>
      )}
    </div>
  );
}

// -------------------------------------------------------------
// Hero Spotlight Card (大卡片焦点赛事)
// -------------------------------------------------------------
function HeroCard({ event, onSelect }) {
  const sportColor = getSportColor(event);
  const isTennis = event.sport === 'tennis';
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';

  return (
    <article
      className="sb-hero"
      onClick={onSelect}
      style={{ '--hero-accent': sportColor }}
    >
      <div className="sb-hero-glow" />
      <div className="sb-hero-inner">
        {/* Top Header */}
        <div className="sb-hero-head">
          <div className="sb-hero-badge-group">
            <span className="sb-hero-sport-badge">
              <span className="sb-card-badge-dot" style={{ background: sportColor }} />
              <span>{getSportName(event)}</span>
            </span>
            <span className="sb-hero-stage-badge">
              {getEventKicker(event)} {event.stage ? `· ${event.stage}` : ''}
            </span>
          </div>

          <div>
            {isLive && (
              <span className="sb-hero-status-pill sb-hero-status-live">
                <span className="sb-live-dot" />
                <span>LIVE {event.clock ? `· ${event.clock}` : '进行中'}</span>
              </span>
            )}
            {event.status === 'upcoming' && (
              <span className="sb-hero-status-pill sb-hero-status-upcoming">
                ⏳ {event.time ? `今日 ${event.time} 开赛` : '即将开赛'}
              </span>
            )}
            {isFinal && (
              <span className="sb-hero-status-pill sb-hero-status-final">
                ✓ 比赛已结束
              </span>
            )}
          </div>
        </div>

        {/* Center Matchup */}
        {event.sport === 'f1' ? (
          <F1HeroBody event={event} color={sportColor} />
        ) : (
          <div className="sb-hero-matchup">
            {/* Participant 1 */}
            <div className="sb-hero-participant away">
              <ParticipantAvatar participant={event.away} sport={event.sport} size={56} />
              <div className="sb-hero-name-block">
                <div className="sb-hero-name">
                  <span>{displayEntityName(event.away, event.sport)}</span>
                  {renderSeedBadge(event.away, event.sport)}
                </div>
                <div className="sb-hero-sub">
                  {isTennis ? formatTennisPlayerSub(event.away) : formatTeamSub(event.away)}
                </div>
              </div>
            </div>

            {/* Center Score / Time */}
            <div className="sb-hero-center">
              {isTennis ? (
                <TennisHeroScoreboard event={event} />
              ) : (
                <TeamHeroScoreboard event={event} />
              )}
            </div>

            {/* Participant 2 */}
            <div className="sb-hero-participant home">
              <ParticipantAvatar participant={event.home} sport={event.sport} size={56} />
              <div className="sb-hero-name-block">
                <div className="sb-hero-name">
                  <span>{displayEntityName(event.home, event.sport)}</span>
                  {renderSeedBadge(event.home, event.sport)}
                </div>
                <div className="sb-hero-sub">
                  {isTennis ? formatTennisPlayerSub(event.home) : formatTeamSub(event.home)}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Footer info */}
        <div className="sb-hero-foot">
          <div className="sb-hero-meta-items">
            <span className="sb-hero-meta-item">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M12 2a8 8 0 0 0-8 8c0 5.25 8 12 8 12s8-6.75 8-12a8 8 0 0 0-8-8z" />
                <circle cx="12" cy="10" r="3" />
              </svg>
              <span>{displayVenue(event.venue || event.circuit)}</span>
            </span>
            {event.broadcast && event.broadcast.length > 0 && (
              <span className="sb-hero-meta-item">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <rect x="2" y="7" width="20" height="15" rx="2" ry="2" />
                  <polyline points="17 2 12 7 7 2" />
                </svg>
                <span>{event.broadcast.join(' · ')}</span>
              </span>
            )}
          </div>
          <span className="sb-hero-btn">
            <span>赛事技术统计与对阵详情</span>
            <ArrowIcon />
          </span>
        </div>
      </div>
    </article>
  );
}

function TennisHeroScoreboard({ event }) {
  const sets = event.sets;
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const hasScores = Boolean(sets && sets.away && sets.away.length > 0);

  if (!hasScores) {
    return (
      <>
        <div className="sb-hero-time-badge">{event.time}</div>
        <div className="sb-hero-vs-badge">VS</div>
      </>
    );
  }

  const setCount = Math.max(sets.away.length, sets.home.length);

  return (
    <>
      <div className="sb-hero-score-main">
        <span>{setsWon.away}</span>
        <span className="sb-hero-score-sep">–</span>
        <span>{setsWon.home}</span>
      </div>
      <div className="sb-hero-sets-row">
        {Array.from({ length: setCount }, (_, i) => {
          const a = sets.away[i] || { value: 0 };
          const h = sets.home[i] || { value: 0 };
          const isCurrent = event.currentSet && event.currentSet.setNumber === i + 1;
          return (
            <div key={i} className={`sb-hero-set-box ${isCurrent ? 'current' : ''}`}>
              <span>{a.value}</span>
              <span style={{ opacity: 0.4 }}>-</span>
              <span>{h.value}</span>
            </div>
          );
        })}
      </div>
    </>
  );
}

function TeamHeroScoreboard({ event }) {
  const hasScore = event.away?.score != null && event.home?.score != null;
  if (!hasScore) {
    return (
      <>
        <div className="sb-hero-time-badge">{event.time}</div>
        <div className="sb-hero-vs-badge">VS</div>
      </>
    );
  }
  return (
    <div className="sb-hero-score-main">
      <span>{event.away.score}</span>
      <span className="sb-hero-score-sep">–</span>
      <span>{event.home.score}</span>
    </div>
  );
}

// F1 Components
function F1HeroBody({ event, color }) {
  return (
    <div className="sb-hero-f1">
      <div className="sb-hero-f1-info">
        <div className="sb-hero-f1-stage">{event.stage || '一级方程式'}</div>
        <div className="sb-hero-f1-circuit">{event.circuit || event.headline}</div>
        <div className="sb-hero-f1-meta">
          {event.circuitLen && <span>赛道长度 {event.circuitLen}</span>}
          {event.circuitLen && event.laps && <span>·</span>}
          {event.laps && <span>正赛 {event.laps} 圈</span>}
        </div>
      </div>
      <div className="sb-hero-f1-visual">
        <F1TrackVisual color={color || '#E10600'} />
      </div>
    </div>
  );
}

function F1CardBody({ event }) {
  return (
    <div className="sb-card-f1">
      <div className="sb-card-f1-title">{event.circuit || event.headline}</div>
      <div className="sb-card-f1-sub">{event.stage || '排位 / 正赛'}</div>
      <div className="sb-card-f1-meta">
        {event.circuitLen && <span>{event.circuitLen}</span>}
        {event.circuitLen && event.laps && <span>·</span>}
        {event.laps && <span>{event.laps} 圈</span>}
      </div>
    </div>
  );
}

// -------------------------------------------------------------
// Modern Match Card (The Golden Two-Row Standard)
// -------------------------------------------------------------
function MatchCard({ event, onSelect }) {
  const sportColor = getSportColor(event);
  const isTennis = event.sport === 'tennis';
  const isLive = event.status === 'live';
  const isFinal = event.status === 'final';
  const stage = isTennis ? formatTennisRound(event.stage) : event.stage || event.kicker;

  return (
    <article
      className="sb-card"
      onClick={onSelect}
      style={{ '--card-accent': sportColor }}
    >
      <div className="sb-card-stripe" />

      {/* Top Header */}
      <div className="sb-card-head">
        <div className="sb-card-badge">
          <span className="sb-card-badge-dot" />
          <span style={{ fontWeight: 700, color: 'var(--text-primary)' }}>{getSportName(event)}</span>
          {stage && <span className="sb-card-stage">· {stage}</span>}
        </div>

        <div>
          {isLive && (
            <span className="sb-card-status sb-card-status-live">
              <span className="sb-live-dot" />
              <span>{event.clock || 'LIVE'}</span>
            </span>
          )}
          {event.status === 'upcoming' && (
            <span className="sb-card-status sb-card-status-upcoming">
              {event.time}
            </span>
          )}
          {isFinal && (
            <span className="sb-card-status sb-card-status-final">
              终场
            </span>
          )}
        </div>
      </div>

      {/* Two-Row Standard Matchup */}
      <div className="sb-card-body">
        {event.sport === 'f1' ? (
          <F1CardBody event={event} />
        ) : isTennis ? (
          <TennisTwoRowBody event={event} />
        ) : (
          <TeamTwoRowBody event={event} />
        )}
      </div>

      {/* Card Footer */}
      <div className="sb-card-foot">
        <span className="sb-card-venue" title={displayVenue(event.venue || event.circuit)}>
          {displayVenue(event.venue || event.circuit)}
        </span>
        <span className="sb-card-action">
          <span>详情</span>
          <ArrowIcon />
        </span>
      </div>
    </article>
  );
}

// Golden Two-Row Tennis Scoreboard (SofaScore/Flashscore style)
function TennisTwoRowBody({ event }) {
  const sets = event.sets;
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const hasScores = Boolean(sets && sets.away && sets.away.length > 0);
  const setCount = hasScores ? Math.max(sets.away.length, sets.home.length) : 0;
  const isFinal = event.status === 'final';

  const awayWonMatch = isFinal && setsWon.away > setsWon.home;
  const homeWonMatch = isFinal && setsWon.home > setsWon.away;

  return (
    <>
      {/* Row 1: Away Player */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.away} sport="tennis" size={22} />
          <div className={`sb-card-entity-name ${awayWonMatch ? 'winner' : homeWonMatch ? 'loser' : ''}`}>
            <span>{displayEntityName(event.away, 'tennis')}</span>
            {renderSeedBadge(event.away, 'tennis')}
          </div>
        </div>

        {hasScores ? (
          <div className="sb-card-score-group">
            <span className={`sb-card-total-score ${awayWonMatch ? 'winner' : homeWonMatch ? 'loser' : ''}`}>
              {setsWon.away}
            </span>
            {Array.from({ length: setCount }, (_, i) => {
              const cell = sets.away[i];
              const opp = sets.home[i];
              const isWon = cell?.winner === true || (cell?.value != null && opp?.value != null && cell.value > opp.value);
              const isCurrent = event.currentSet && event.currentSet.setNumber === i + 1;
              return (
                <span key={i} className={`sb-card-set-cell ${isWon ? 'won' : ''} ${isCurrent ? 'current' : ''}`}>
                  {cell?.value ?? '-'}
                  {cell?.tiebreak != null && <span className="sb-card-tiebreak">{cell.tiebreak}</span>}
                </span>
              );
            })}
          </div>
        ) : (
          <span className="sb-card-country-badge">{formatTennisCountry(event.away?.country) || '单打'}</span>
        )}
      </div>

      {/* Row 2: Home Player */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.home} sport="tennis" size={22} />
          <div className={`sb-card-entity-name ${homeWonMatch ? 'winner' : awayWonMatch ? 'loser' : ''}`}>
            <span>{displayEntityName(event.home, 'tennis')}</span>
            {renderSeedBadge(event.home, 'tennis')}
          </div>
        </div>

        {hasScores ? (
          <div className="sb-card-score-group">
            <span className={`sb-card-total-score ${homeWonMatch ? 'winner' : awayWonMatch ? 'loser' : ''}`}>
              {setsWon.home}
            </span>
            {Array.from({ length: setCount }, (_, i) => {
              const cell = sets.home[i];
              const opp = sets.away[i];
              const isWon = cell?.winner === true || (cell?.value != null && opp?.value != null && cell.value > opp.value);
              const isCurrent = event.currentSet && event.currentSet.setNumber === i + 1;
              return (
                <span key={i} className={`sb-card-set-cell ${isWon ? 'won' : ''} ${isCurrent ? 'current' : ''}`}>
                  {cell?.value ?? '-'}
                  {cell?.tiebreak != null && <span className="sb-card-tiebreak">{cell.tiebreak}</span>}
                </span>
              );
            })}
          </div>
        ) : (
          <span className="sb-card-country-badge">{formatTennisCountry(event.home?.country) || '单打'}</span>
        )}
      </div>
    </>
  );
}

// Golden Two-Row Team Sports Scoreboard (NBA / MLB)
function TeamTwoRowBody({ event }) {
  const hasScores = event.away?.score != null && event.home?.score != null;
  const isFinal = event.status === 'final';
  const awayScore = Number(event.away?.score);
  const homeScore = Number(event.home?.score);

  const awayWon = isFinal && awayScore > homeScore;
  const homeWon = isFinal && homeScore > awayScore;

  return (
    <>
      {/* Row 1: Away Team */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.away} sport={event.sport} size={22} />
          <div className={`sb-card-entity-name ${awayWon ? 'winner' : homeWon ? 'loser' : ''}`}>
            <span>{displayEntityName(event.away, event.sport)}</span>
            {event.away?.record && <span className="sb-card-seed">({event.away.record})</span>}
          </div>
        </div>
        {hasScores ? (
          <span className={`sb-card-total-score ${awayWon ? 'winner' : homeWon ? 'loser' : ''}`}>
            {event.away.score}
          </span>
        ) : (
          <span className="sb-card-country-badge">客队</span>
        )}
      </div>

      {/* Row 2: Home Team */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.home} sport={event.sport} size={22} />
          <div className={`sb-card-entity-name ${homeWon ? 'winner' : awayWon ? 'loser' : ''}`}>
            <span>{displayEntityName(event.home, event.sport)}</span>
            {event.home?.record && <span className="sb-card-seed">({event.home.record})</span>}
          </div>
        </div>
        {hasScores ? (
          <span className={`sb-card-total-score ${homeWon ? 'winner' : awayWon ? 'loser' : ''}`}>
            {event.home.score}
          </span>
        ) : (
          <span className="sb-card-country-badge">主队</span>
        )}
      </div>
    </>
  );
}

// -------------------------------------------------------------
// Compact Table Row (≡ 紧凑列表视图)
// -------------------------------------------------------------
function MatchRow({ event, onSelect }) {
  const sportColor = getSportColor(event);
  const isTennis = event.sport === 'tennis';
  const isLive = event.status === 'live';

  const scoreText = useMemo(() => {
    if (event.status === 'upcoming') {
      return <span style={{ color: 'var(--text-quaternary)', fontSize: 13 }}>VS</span>;
    }
    if (isTennis && event.setsWon) {
      return `${event.setsWon.away} - ${event.setsWon.home}`;
    }
    if (event.away?.score != null && event.home?.score != null) {
      return `${event.away.score} - ${event.home.score}`;
    }
    return 'VS';
  }, [event, isTennis]);

  return (
    <div className="sb-row" onClick={onSelect}>
      {/* Time / Status */}
      <div className="sb-row-time">
        {isLive ? (
          <span style={{ color: 'var(--live)', display: 'flex', alignItems: 'center', gap: 6 }}>
            <span className="sb-live-dot" />
            <span>LIVE</span>
          </span>
        ) : event.status === 'final' ? (
          <span style={{ color: 'var(--text-tertiary)' }}>终场</span>
        ) : (
          event.time
        )}
      </div>

      {/* Stage */}
      <div className="sb-row-stage" style={{ color: sportColor }}>
        {isTennis ? formatTennisRound(event.stage) : event.stage || getSportName(event)}
      </div>

      {/* Matchup */}
      <div className="sb-row-matchup">
        {event.sport === 'f1' ? (
          <span className="sb-row-team">🏎 {event.circuit || event.headline}</span>
        ) : (
          <>
            <span className="sb-row-team">
              {displayEntityName(event.away, event.sport)} {renderSeedBadge(event.away, event.sport)}
            </span>
            <span className="sb-row-vs">vs</span>
            <span className="sb-row-team">
              {displayEntityName(event.home, event.sport)} {renderSeedBadge(event.home, event.sport)}
            </span>
          </>
        )}
      </div>

      {/* Score */}
      <div className="sb-row-score">
        {scoreText}
      </div>

      {/* Venue */}
      <div className="sb-row-venue">
        {displayVenue(event.venue || event.circuit)}
      </div>

      {/* Action */}
      <div style={{ textAlign: 'right', color: 'var(--text-tertiary)' }}>
        <ArrowIcon />
      </div>
    </div>
  );
}

// -------------------------------------------------------------
// Helper UI Components
// -------------------------------------------------------------
function displayEntityName(participant, sport) {
  if (!participant) return '待定';
  if (sport === 'tennis') {
    const pair = tennisPlayerNamePair(participant);
    return pair.primary;
  }
  return displayTeamName(participant) || participant.name || '待定';
}

function renderSeedBadge(participant, sport) {
  if (sport !== 'tennis') return null;
  const seed = tennisPlayerSeed(participant);
  if (seed == null) return null;
  return <span className="sb-card-seed">[{seed}]</span>;
}

function ParticipantAvatar({ participant, sport, size = 24 }) {
  if (!participant) {
    return <span className="sb-card-avatar" style={{ width: size, height: size, fontSize: size > 30 ? 15 : 9.5 }}>?</span>;
  }

  if (sport === 'tennis') {
    const country = formatTennisCountry(participant.country);
    const shortCode = country ? country.slice(0, 2) : (participant.code || '网');
    return (
      <span className="sb-card-avatar" style={{ width: size, height: size, fontSize: size > 30 ? 15 : 9.5 }}>
        {shortCode}
      </span>
    );
  }

  return (
    <TeamLogo
      team={participant}
      className="sb-card-avatar"
      style={{ width: size, height: size, fontSize: size > 30 ? 15 : 9.5 }}
    />
  );
}

function ThemeSwitcher() {
  const [theme, setTheme] = useState(() => {
    return document.documentElement.getAttribute('data-theme') || 'dark';
  });

  const toggle = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    document.documentElement.setAttribute('data-theme', next);
    document.cookie = `sk-theme-d=${next}; Max-Age=31536000; Path=/; SameSite=Lax`;
  };

  return (
    <button className="sb-icon-btn" onClick={toggle} title="切换浅色 / 深色模式" aria-label="切换主题">
      {theme === 'dark' ? '☀' : '☾'}
    </button>
  );
}

function LoadingSkeleton() {
  return (
    <div className="sb-app-root">
      <div className="sb-container" style={{ padding: '32px 24px' }}>
        <div className="sb-skeleton" style={{ height: 60, marginBottom: 24 }} />
        <div className="sb-skeleton" style={{ height: 220, marginBottom: 32, borderRadius: 16 }} />
        <div className="sb-grid">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="sb-skeleton" style={{ height: 180, borderRadius: 12 }} />
          ))}
        </div>
      </div>
    </div>
  );
}

function ErrorView({ error, onRetry }) {
  return (
    <div className="sb-empty">
      <div className="sb-empty-icon">⚠</div>
      <div className="sb-empty-title">无法加载赛事数据</div>
      <div className="sb-empty-sub">{error.message}</div>
      <button className="sb-empty-btn" onClick={() => onRetry()}>
        重新加载
      </button>
    </div>
  );
}

function EmptyView({ onReset }) {
  return (
    <div className="sb-empty">
      <div className="sb-empty-icon">🎾</div>
      <div className="sb-empty-title">暂无符合当前筛选条件的赛事</div>
      <div className="sb-empty-sub">可以尝试清除搜索关键词或调整运动筛选选项</div>
      <button className="sb-empty-btn" onClick={onReset}>
        清除全部筛选
      </button>
    </div>
  );
}
