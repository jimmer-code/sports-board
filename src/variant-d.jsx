import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { SPORTS } from './metadata.jsx';
import {
  getSportColor,
  getSportName,
  localizeText,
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
  formatEventStageBadge,
  getEventTitle,
  getEventStory,
  formatTime,
  formatTimezone,
  getSourceSummary,
  formatOutcomeLabel,
  eventHasScore,
  eventSideWinner,
  eventWinnerSide,
  formatUpcomingLabel,
  setScheduleTodayKey,
  TeamLogo,
  ArrowIcon,
  F1TrackVisual,
  FlagIcon,
  getCountryIso,
  getCountryFlagEmoji,
  syncThemeColor,
} from './shared-helpers.jsx';

const DetailPanel = React.lazy(() => import('./detail-panel.jsx'));

const SPORT_KEYS = ['nba', 'tennis', 'f1'];
const VIEW_STATE_KEY = 'sportsBoard.viewState.v2';
const WINDOW_DAYS = 7;
const PAST_DAYS = 3;

// 16x16 pixel tennis ball, centred in a 24x24 viewBox (4px margin).
const PIXEL_TENNIS_BALL = [
  '................',
  '....##....##....',
  '...##..##..##...',
  '..##..####..##..',
  '.###..####..###.',
  '.###..####..###.',
  '.##..######..##.',
  '###..######..###',
  '###..######..###',
  '.##..######..##.',
  '.###..####..###.',
  '.###..####..###.',
  '..##..####..##..',
  '...##..##..##...',
  '....##....##....',
  '................',
];

export function PixelTennisBallIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" shapeRendering="crispEdges" aria-hidden="true">
      {PIXEL_TENNIS_BALL.flatMap((row, y) =>
        Array.from(row).map((cell, x) => (
          cell === '#'
            ? <rect key={`${x}-${y}`} x={4 + x} y={4 + y} width="1" height="1" />
            : null
        ))
      )}
    </svg>
  );
}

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
  const dateFlowRef = useRef(null);
  // Set once the first payload has picked the initial date tab; later polling
  // refreshes must not override a day the user picked manually.
  const initializedDayRef = useRef(false);

  const [scheduleData, setScheduleData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [lastFetchAt, setLastFetchAt] = useState(null);

  const urlParams = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
  const requestedSport = urlParams?.get('sport') || initial.sport || (initial.sports?.[0] || 'all');
  // Unknown/stale sport values (e.g. a sport removed from the catalog) fall back to "all".
  const initialSport = requestedSport === 'all' || SPORT_KEYS.includes(requestedSport) ? requestedSport : 'all';
  const initialStatus = urlParams?.get('status') || initial.status || (initial.statuses?.[0] || 'all');
  const initialMode = urlParams?.get('mode') || initial.viewMode || 'grid';
  const initialQuery = urlParams?.get('q') || '';
  const initialDetailId = urlParams?.get('detail') || null;
  // ?start=YYYY-MM-DD deep link drives the API window and the initial tab.
  const deepLinkStartKey = urlParams?.get('start') || null;
  const initialDayKey = deepLinkStartKey || urlParams?.get('day') || null;

  const [activeDay, setActiveDay] = useState(0);
  const [activeDayKey, setActiveDayKey] = useState(initialDayKey);

  const [selectedSport, setSelectedSport] = useState(initialSport);
  const [selectedStatus, setSelectedStatus] = useState(initialStatus);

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
      const params = new URLSearchParams();
      params.set('days', String(WINDOW_DAYS));
      if (deepLinkStartKey) {
        params.set('start', deepLinkStartKey);
      } else {
        params.set('past', String(PAST_DAYS));
      }
      params.set('view', 'dashboard');
      const url = `/api/schedule?${params.toString()}`;
      const resp = await fetch(url);
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        throw new Error(data.message || `HTTP ${resp.status}`);
      }
      setScheduleData(data);
      // First successful load: choose the default tab in the same render batch
      // as the data, so the first paint is already "today" (or the ?start=
      // deep link) instead of flashing the first day of the 7-day window.
      if (!initializedDayRef.current) {
        const windowDays = Array.isArray(data?.days) ? data.days : [];
        if (windowDays.length > 0) {
          const linkedIdx = initialDayKey
            ? windowDays.findIndex((d) => d && d.key === initialDayKey)
            : -1;
          const todayIdx = windowDays.findIndex((d) => d && d.today === true);
          const labelIdx = todayIdx >= 0 ? -1 : windowDays.findIndex((d) => d && d.label === '今天');
          const targetIdx = linkedIdx >= 0
            ? linkedIdx
            : todayIdx >= 0 ? todayIdx : labelIdx >= 0 ? labelIdx : 0;
          const targetDay = windowDays[targetIdx];
          if (targetDay) {
            setActiveDay(targetIdx);
            setActiveDayKey(targetDay.key || null);
            initializedDayRef.current = true;
          }
        }
      }
      setLastFetchAt(new Date().toISOString());
    } catch (err) {
      setError({
        message: err.message || '无法连接赛事服务',
        time: new Date().toISOString(),
      });
    } finally {
      if (!silent) setLoading(false);
    }
  }, [deepLinkStartKey, initialDayKey]);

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

  // Live score stream. The backend publishes only changed NBA snapshots, so
  // the seven-day schedule does not need to be reloaded for every score tick.
  useEffect(() => {
    if (typeof window === 'undefined' || typeof EventSource === 'undefined') {
      const timer = setInterval(() => fetchSchedule({ silent: true }), 30_000);
      return () => clearInterval(timer);
    }

    let connected = false;
    const source = new EventSource('/api/live-score-stream');
    const fallbackTimer = setInterval(() => {
      if (!connected) fetchSchedule({ silent: true });
    }, 30_000);

    source.onopen = () => {
      connected = true;
    };
    source.onerror = () => {
      connected = false;
    };
    source.onmessage = (message) => {
      try {
        const payload = JSON.parse(message.data || '{}');
        const liveEvents = Array.isArray(payload.events) ? payload.events : [];
        if (liveEvents.length === 0) return;
        const updates = new Map(liveEvents.map((event) => [event.id, event]));
        setScheduleData((current) => {
          if (!current) return current;
          const eventsByDay = Object.fromEntries(
            Object.entries(current.eventsByDay || {}).map(([dayKey, events]) => {
              const currentEvents = events || [];
              const merged = currentEvents.map((event) => {
                const update = updates.get(event.id);
                if (!update) return event;
                updates.delete(event.id);
                return {
                  ...event,
                  ...update,
                  away: { ...event.away, ...update.away },
                  home: { ...event.home, ...update.home },
                };
              });
              liveEvents.forEach((update) => {
                if (update.dateKey === dayKey && updates.has(update.id)) {
                  merged.push(update);
                  updates.delete(update.id);
                }
              });
              return [dayKey, merged];
            })
          );
          const allEvents = Object.values(eventsByDay).flat();
          return {
            ...current,
            eventsByDay,
            hasLive: allEvents.some((event) => event.status === 'live'),
            liveUpdatedAt: payload.updatedAt || null,
          };
        });
      } catch {
        // A malformed stream message should not interrupt the schedule view.
      }
    };

    return () => {
      clearInterval(fallbackTimer);
      source.close();
    };
  }, [fetchSchedule]);

  // Sync state to local storage
  useEffect(() => {
    saveStoredState({
      dayKey: activeDayKey,
      sport: selectedSport,
      status: selectedStatus,
      tennisDivision,
      viewMode,
    });
  }, [activeDayKey, selectedSport, selectedStatus, tennisDivision, viewMode]);

  const days = useMemo(() => scheduleData?.days || [], [scheduleData]);
  const eventsByDay = useMemo(() => scheduleData?.eventsByDay || {}, [scheduleData]);
  const day = days[activeDay] || days[0];
  const allEvents = day ? eventsByDay[day.key] || [] : [];

  // Keep the shared date-label helper in sync with the API's "today" marker.
  useEffect(() => {
    setScheduleTodayKey(days);
  }, [days]);

  // Default tab = today; ?start= deep link wins when it exists in the window.
  useEffect(() => {
    if (days.length === 0) return;
    const linkedIdx = activeDayKey ? days.findIndex((d) => d.key === activeDayKey) : -1;
    if (linkedIdx >= 0) {
      if (linkedIdx !== activeDay) setActiveDay(linkedIdx);
      return;
    }
    const todayIdx = days.findIndex((d) => d && d.today === true);
    const labelIdx = todayIdx >= 0 ? -1 : days.findIndex((d) => d && d.label === '今天');
    const nextIdx = todayIdx >= 0 ? todayIdx : labelIdx >= 0 ? labelIdx : 0;
    if (nextIdx !== activeDay) setActiveDay(nextIdx);
    if (days[nextIdx] && days[nextIdx].key !== activeDayKey) setActiveDayKey(days[nextIdx].key);
  }, [activeDay, activeDayKey, days]);

  // Keep the active date tab inside the horizontally scrollable strip. On
  // narrow screens the 7 tabs overflow and the default "today" tab (4th) would
  // otherwise sit off-screen; on desktop nothing scrolls, so this is a no-op.
  useEffect(() => {
    const flow = dateFlowRef.current;
    if (!flow || flow.scrollWidth <= flow.clientWidth + 1) return;
    const activeTab = flow.querySelector('.sb-date-tab.active');
    if (!activeTab) return;
    const flowRect = flow.getBoundingClientRect();
    const tabRect = activeTab.getBoundingClientRect();
    const delta = (tabRect.left + tabRect.width / 2) - (flowRect.left + flowRect.width / 2);
    const maxLeft = flow.scrollWidth - flow.clientWidth;
    const nextLeft = Math.max(0, Math.min(flow.scrollLeft + delta, maxLeft));
    if (Math.abs(nextLeft - flow.scrollLeft) > 1) {
      flow.scrollLeft = nextLeft;
    }
  }, [activeDay, days]);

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

  // Single-select sports handler
  const selectSport = (sport) => {
    setSelectedSport((prev) => (prev === sport ? 'all' : sport));
  };

  // Single-select status handler
  const selectStatus = (status) => {
    setSelectedStatus((prev) => (prev === status ? 'all' : status));
  };

  const clearFilters = () => {
    setSelectedSport('all');
    setSelectedStatus('all');
    setTennisDivision('all');
    setSearchQuery('');
  };

  const isTennisFiltered = selectedSport === 'all' || selectedSport === 'tennis';

  // Filtering
  const filteredEvents = useMemo(() => {
    return allEvents.filter((e) => {
      // 1. Single sport filter
      if (selectedSport && selectedSport !== 'all') {
        if (e.sport !== selectedSport) return false;
      }

      // 2. Single status filter
      if (selectedStatus && selectedStatus !== 'all') {
        if (e.status !== selectedStatus) return false;
      }

      // 3. Tennis division
      if (e.sport === 'tennis' && tennisDivision !== 'all') {
        if (getTennisDivision(e) !== tennisDivision) return false;
      }

      // 4. Keyword search
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim();
        const awayName = (displayTeamName(e.away) || '').toLowerCase();
        const homeName = (displayTeamName(e.home) || '').toLowerCase();
        const awayEn = (e.away?.name || '').toLowerCase();
        const homeEn = (e.home?.name || '').toLowerCase();
        const venue = (e.venue || e.circuit || '').toLowerCase();
        const stage = (e.stage || '').toLowerCase();
        const headline = (e.headline || '').toLowerCase();
        const countryAway = (e.away?.country || '').toLowerCase();
        const countryHome = (e.home?.country || '').toLowerCase();
        const countryAwayZh = (formatTennisCountry(e.away?.country) || '').toLowerCase();
        const countryHomeZh = (formatTennisCountry(e.home?.country) || '').toLowerCase();

        const match =
          awayName.includes(q) ||
          homeName.includes(q) ||
          awayEn.includes(q) ||
          homeEn.includes(q) ||
          venue.includes(q) ||
          stage.includes(q) ||
          headline.includes(q) ||
          countryAway.includes(q) ||
          countryHome.includes(q) ||
          countryAwayZh.includes(q) ||
          countryHomeZh.includes(q);

        if (!match) return false;
      }

      return true;
    });
  }, [allEvents, selectedSport, selectedStatus, tennisDivision, searchQuery]);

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

  return (
    <div className="sb-app-root">
      {/* 1. Sticky Navigation Bar */}
      <header className="sb-header-wrap">
        <div className="sb-container sb-header">
          {/* Brand */}
          <div className="sb-brand">
            <div className="sb-brand-logo" aria-hidden="true">
              <PixelTennisBallIcon />
            </div>
            <div className="sb-brand-text">
              <span className="sb-brand-name">看球啦</span>
              <span className="sb-brand-sub">SportsBoard</span>
            </div>
          </div>

          {/* Date Slider Pills */}
          <nav className="sb-date-flow" aria-label="选择日期" ref={dateFlowRef}>
            {days.map((d, idx) => {
              const count = (eventsByDay[d.key] || []).length;
              const isActive = activeDay === idx;
              // 今天/明天…这类相对标签配「11月10日」；更远的日期标签已是
              // 11/14，第二行改显示星期，避免同一个日期出现两次。
              const isRelativeDay = ['今天', '明天', '后天', '昨天'].includes(d.label);
              const secondaryLabel = isRelativeDay
                ? `${formatMonthLabel(d.month)}${Number(d.dayNum)}日`
                : formatShortWeekday(d);
              return (
                <button
                  key={d.key}
                  type="button"
                  className={`sb-date-tab ${isActive ? 'active' : ''}`}
                  onClick={() => handleSelectDay(idx)}
                  title={`${d.key}${d.weekday ? ` ${d.weekday}` : ''}`}
                  aria-pressed={isActive}
                >
                  <span>{d.label}</span>
                  <span style={{ opacity: 0.6 }}>·</span>
                  <span>{secondaryLabel}</span>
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

            {/* Standings Page Link */}
            <a
              className="sb-icon-btn sb-page-link"
              href="/standings"
              title="东西部排名"
              aria-label="东西部排名"
            >
              <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" shapeRendering="crispEdges" aria-hidden="true">
                <rect x="4" y="1" width="8" height="2" />
                <rect x="2" y="3" width="12" height="2" />
                <rect x="2" y="5" width="2" height="2" />
                <rect x="12" y="5" width="2" height="2" />
                <rect x="4" y="5" width="8" height="2" />
                <rect x="5" y="7" width="6" height="1" />
                <rect x="6" y="8" width="4" height="2" />
                <rect x="7" y="10" width="2" height="2" />
                <rect x="4" y="12" width="8" height="2" />
                <rect x="3" y="14" width="10" height="1" />
              </svg>
            </a>

            {/* F1 Season Page Link */}
            <a
              className="sb-icon-btn sb-page-link"
              href="/f1"
              title="F1 赛季"
              aria-label="F1 赛季"
            >
              <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" shapeRendering="crispEdges" aria-hidden="true">
                <rect x="1" y="2" width="4" height="4" />
                <rect x="7" y="2" width="4" height="4" />
                <rect x="13" y="2" width="2" height="2" />
                <rect x="4" y="6" width="4" height="4" />
                <rect x="10" y="6" width="4" height="4" />
                <rect x="1" y="10" width="4" height="4" />
                <rect x="7" y="10" width="4" height="4" />
                <rect x="13" y="10" width="2" height="4" />
              </svg>
            </a>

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
              className={`sb-sport-pill ${selectedSport === 'all' ? 'active' : ''}`}
              onClick={() => setSelectedSport('all')}
            >
              <span>全部运动</span>
              <span className="sb-sport-count">{allEvents.length}</span>
            </button>

            {/* Individual Sports Pills */}
            {SPORT_KEYS.map((key) => {
              const meta = SPORTS[key];
              const count = sportCounts[key] || 0;
              if (count === 0 && selectedSport !== key) return null;
              const isActive = selectedSport === key;
              return (
                <button
                  key={key}
                  className={`sb-sport-pill ${isActive ? 'active' : ''}`}
                  onClick={() => selectSport(key)}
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
              className={`sb-status-chip ${selectedStatus === 'all' ? 'active' : ''}`}
              onClick={() => setSelectedStatus('all')}
            >
              全部状态
            </button>
            {statusCounts.live > 0 && (
              <button
                className={`sb-status-chip sb-status-chip-live ${selectedStatus === 'live' ? 'active' : ''}`}
                onClick={() => selectStatus('live')}
              >
                <span className="sb-live-dot" />
                <span>直播中 {statusCounts.live}</span>
              </button>
            )}
            <button
              className={`sb-status-chip ${selectedStatus === 'upcoming' ? 'active' : ''}`}
              onClick={() => selectStatus('upcoming')}
            >
              未开赛 {statusCounts.upcoming}
            </button>
            <button
              className={`sb-status-chip ${selectedStatus === 'final' ? 'active' : ''}`}
              onClick={() => selectStatus('final')}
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
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);
  const awayWinner = eventSideWinner(event, 'away');
  const homeWinner = eventSideWinner(event, 'home');
  const awayResultClass = awayWinner === true ? 'winner' : awayWinner === false ? 'loser' : '';
  const homeResultClass = homeWinner === true ? 'winner' : homeWinner === false ? 'loser' : '';
  const pendingOutcome = !isLive && !isFinal && outcomeLabel;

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
            <span className="sb-hero-stage-badge">{formatEventStageBadge(event)}</span>
          </div>

          <div>
            {isLive && (
              <span className="sb-hero-status-pill sb-hero-status-live">
                <span className="sb-live-dot" />
                <span>LIVE {event.clock ? `· ${event.clock}` : '进行中'}</span>
              </span>
            )}
            {!isLive && !isFinal && (
              pendingOutcome ? (
                <span className="sb-hero-status-pill" data-outcome={outcome}>
                  {outcome === 'canceled' ? '✕' : '⏸'} {outcomeLabel}
                </span>
              ) : (
                <span className="sb-hero-status-pill sb-hero-status-upcoming">
                  ⏳ {formatUpcomingLabel(event)}
                </span>
              )
            )}
            {isFinal && (
              <span className="sb-hero-status-pill sb-hero-status-final" data-outcome={outcome || undefined}>
                {outcomeLabel ? `✓ 已结束 · ${outcomeLabel}` : '✓ 已结束'}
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
                <div className={`sb-hero-name ${awayResultClass}`}>
                  <span>{displayEntityName(event.away, event.sport)}</span>
                  {renderSeedBadge(event.away, event.sport)}
                </div>
                <div className="sb-hero-sub">
                  {isTennis ? (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                      <FlagIcon country={event.away?.country} size={13} />
                      <span>{formatTennisPlayerSub(event.away)}</span>
                    </span>
                  ) : formatTeamSub(event.away)}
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
                <div className={`sb-hero-name ${homeResultClass}`}>
                  <span>{displayEntityName(event.home, event.sport)}</span>
                  {renderSeedBadge(event.home, event.sport)}
                </div>
                <div className="sb-hero-sub">
                  {isTennis ? (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                      <FlagIcon country={event.home?.country} size={13} />
                      <span>{formatTennisPlayerSub(event.home)}</span>
                    </span>
                  ) : formatTeamSub(event.home)}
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
  const sets = event.sets || { away: [], home: [] };
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const hasScores = eventHasScore(event);
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);

  if (!hasScores) {
    if (event.status === 'final' && outcomeLabel) {
      const winnerSide = eventWinnerSide(event);
      const winnerName = winnerSide ? displayEntityName(event[winnerSide], 'tennis') : '';
      return (
        <>
          <div className="sb-hero-outcome-badge" data-outcome={outcome}>{outcomeLabel}</div>
          {winnerName && <div className="sb-hero-outcome-note">{winnerName} 获胜</div>}
        </>
      );
    }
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
      {outcomeLabel && (
        <span className="sb-hero-outcome-note" data-outcome={outcome}>{outcomeLabel}</span>
      )}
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
  const hasScore = eventHasScore(event);
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);
  if (!hasScore) {
    if (event.status === 'final' && outcomeLabel) {
      return (
        <div className="sb-hero-outcome-badge" data-outcome={outcome}>{outcomeLabel}</div>
      );
    }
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
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);
  const stage = isTennis ? formatTennisRound(event.stage) : localizeText(event.stage || event.kicker);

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
          {!isLive && !isFinal && (
            outcomeLabel ? (
              <span className="sb-card-status" data-outcome={outcome}>{outcomeLabel}</span>
            ) : (
              <span className="sb-card-status sb-card-status-upcoming">
                {event.time}
              </span>
            )
          )}
          {isFinal && (
            <span className="sb-card-status sb-card-status-final" data-outcome={outcome || undefined}>
              {outcomeLabel ? `终场 · ${outcomeLabel}` : '终场'}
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
  const sets = event.sets || { away: [], home: [] };
  const setsWon = event.setsWon || { away: 0, home: 0 };
  const hasScores = eventHasScore(event);
  const setCount = hasScores ? Math.max(sets.away.length, sets.home.length) : 0;
  const isFinal = event.status === 'final';
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);

  // Prefer ESPN's winner flag; only fall back to sets won when it is absent.
  const winnerSide = eventWinnerSide(event);
  const awayWonMatch = winnerSide === 'away';
  const homeWonMatch = winnerSide === 'home';
  const showOutcomeResult = isFinal && !hasScores && Boolean(outcomeLabel);
  const showRetiredNote = isFinal && hasScores && outcome === 'retired' && Boolean(outcomeLabel);
  const outcomeBadgeText = outcome === 'walkover' ? 'W/O' : outcomeLabel;

  const setCellClass = (cell, opp, i) => {
    const isWon = cell?.winner === true
      || (cell?.winner == null && cell?.value != null && opp?.value != null && cell.value > opp.value);
    const isCurrent = event.currentSet && event.currentSet.setNumber === i + 1;
    return `sb-card-set-cell ${isWon ? 'won' : ''} ${isCurrent ? 'current' : ''}`;
  };

  return (
    <>
      {/* Row 1: Away Player */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.away} sport="tennis" size={26} />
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
              return (
                <span key={i} className={setCellClass(cell, opp, i)}>
                  {cell?.value ?? '-'}
                  {cell?.tiebreak != null && <span className="sb-card-tiebreak">{cell.tiebreak}</span>}
                </span>
              );
            })}
            {showRetiredNote && winnerSide !== 'home' && (
              <span className="sb-card-outcome" data-outcome={outcome}>{outcomeLabel}</span>
            )}
          </div>
        ) : showOutcomeResult ? (
          winnerSide !== 'home' ? (
            <span className="sb-card-outcome" data-outcome={outcome}>{outcomeBadgeText}</span>
          ) : (
            <span className="sb-card-outcome">—</span>
          )
        ) : (
          <span className="sb-card-country-badge">
            <FlagIcon country={event.away?.country} size={11} style={{ marginRight: 4 }} />
            <span>{formatTennisCountry(event.away?.country) || '单打'}</span>
          </span>
        )}
      </div>

      {/* Row 2: Home Player */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.home} sport="tennis" size={26} />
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
              return (
                <span key={i} className={setCellClass(cell, opp, i)}>
                  {cell?.value ?? '-'}
                  {cell?.tiebreak != null && <span className="sb-card-tiebreak">{cell.tiebreak}</span>}
                </span>
              );
            })}
            {showRetiredNote && winnerSide === 'home' && (
              <span className="sb-card-outcome" data-outcome={outcome}>{outcomeLabel}</span>
            )}
          </div>
        ) : showOutcomeResult ? (
          winnerSide !== 'away' ? (
            <span className="sb-card-outcome" data-outcome={outcome}>{outcomeBadgeText}</span>
          ) : (
            <span className="sb-card-outcome">—</span>
          )
        ) : (
          <span className="sb-card-country-badge">
            <FlagIcon country={event.home?.country} size={11} style={{ marginRight: 4 }} />
            <span>{formatTennisCountry(event.home?.country) || '单打'}</span>
          </span>
        )}
      </div>
    </>
  );
}

// Golden Two-Row Team Sports Scoreboard (NBA)
function TeamTwoRowBody({ event }) {
  const hasScores = eventHasScore(event);
  const isFinal = event.status === 'final';
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);
  const winnerSide = eventWinnerSide(event);

  const awayWon = winnerSide === 'away';
  const homeWon = winnerSide === 'home';
  const showOutcomeResult = isFinal && !hasScores && Boolean(outcomeLabel);

  return (
    <>
      {/* Row 1: Away Team */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.away} sport={event.sport} size={26} />
          <div className={`sb-card-entity-name ${awayWon ? 'winner' : homeWon ? 'loser' : ''}`}>
            <span>{displayEntityName(event.away, event.sport)}</span>
            {event.away?.record && <span className="sb-card-seed">({event.away.record})</span>}
          </div>
        </div>
        {hasScores ? (
          <span className={`sb-card-total-score ${awayWon ? 'winner' : homeWon ? 'loser' : ''}`}>
            {event.away.score}
          </span>
        ) : showOutcomeResult ? (
          winnerSide !== 'home' ? (
            <span className="sb-card-outcome" data-outcome={outcome}>{outcomeLabel}</span>
          ) : (
            <span className="sb-card-outcome">—</span>
          )
        ) : (
          <span className="sb-card-country-badge">客队</span>
        )}
      </div>

      {/* Row 2: Home Team */}
      <div className="sb-card-row">
        <div className="sb-card-entity">
          <ParticipantAvatar participant={event.home} sport={event.sport} size={26} />
          <div className={`sb-card-entity-name ${homeWon ? 'winner' : awayWon ? 'loser' : ''}`}>
            <span>{displayEntityName(event.home, event.sport)}</span>
            {event.home?.record && <span className="sb-card-seed">({event.home.record})</span>}
          </div>
        </div>
        {hasScores ? (
          <span className={`sb-card-total-score ${homeWon ? 'winner' : awayWon ? 'loser' : ''}`}>
            {event.home.score}
          </span>
        ) : showOutcomeResult ? (
          winnerSide !== 'away' ? (
            <span className="sb-card-outcome" data-outcome={outcome}>{outcomeLabel}</span>
          ) : (
            <span className="sb-card-outcome">—</span>
          )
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
  const isFinal = event.status === 'final';
  const outcome = event.outcome || null;
  const outcomeLabel = formatOutcomeLabel(outcome);
  const pendingOutcome = !isLive && !isFinal && Boolean(outcomeLabel);
  const hasScore = eventHasScore(event);

  const scoreText = useMemo(() => {
    if (event.status === 'upcoming') {
      if (outcomeLabel) {
        return <span className="sb-row-outcome" data-outcome={outcome}>{outcomeLabel}</span>;
      }
      return <span style={{ color: 'var(--text-quaternary)' }}>—</span>;
    }
    if (event.sport === 'f1') return 'VS';
    if (isTennis) {
      const setsWon = event.setsWon;
      if (outcome === 'walkover' && !hasScore) {
        return <span className="sb-row-outcome" data-outcome="walkover">W/O</span>;
      }
      if (outcome === 'retired' && hasScore && setsWon) {
        return `${setsWon.away} - ${setsWon.home} RET`;
      }
      if (hasScore && setsWon) {
        return `${setsWon.away} - ${setsWon.home}`;
      }
    } else if (hasScore) {
      return `${event.away.score} - ${event.home.score}`;
    }
    if (outcomeLabel) {
      return <span className="sb-row-outcome" data-outcome={outcome}>{outcomeLabel}</span>;
    }
    return '—';
  }, [event, isTennis, hasScore, outcome, outcomeLabel]);

  return (
    <div className="sb-row" onClick={onSelect}>
      {/* Time / Status */}
      <div className="sb-row-time">
        {isLive ? (
          <span style={{ color: 'var(--live)', display: 'flex', alignItems: 'center', gap: 6 }}>
            <span className="sb-live-dot" />
            <span>LIVE</span>
          </span>
        ) : isFinal ? (
          <span style={{ color: 'var(--text-tertiary)' }}>终场</span>
        ) : pendingOutcome ? (
          <span style={{ color: 'var(--warning, var(--text-secondary))' }}>{outcomeLabel}</span>
        ) : (
          event.time
        )}
      </div>

      {/* Stage */}
      <div className="sb-row-stage" style={{ color: sportColor }}>
        {isTennis ? formatTennisRound(event.stage) : localizeText(event.stage || getSportName(event))}
      </div>

      {/* Matchup */}
      <div className="sb-row-matchup">
        {event.sport === 'f1' ? (
          <span className="sb-row-team">🏎 {event.circuit || event.headline}</span>
        ) : (
          <>
            <span className="sb-row-team">
              {isTennis && <FlagIcon country={event.away?.country} size={12} style={{ marginRight: 6 }} />}
              <span>{displayEntityName(event.away, event.sport)}</span>
              {renderSeedBadge(event.away, event.sport)}
            </span>
            <span className="sb-row-vs">vs</span>
            <span className="sb-row-team">
              {isTennis && <FlagIcon country={event.home?.country} size={12} style={{ marginRight: 6 }} />}
              <span>{displayEntityName(event.home, event.sport)}</span>
              {renderSeedBadge(event.home, event.sport)}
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
    const iso = getCountryIso(participant.country);
    const emoji = getCountryFlagEmoji(participant.country);
    const countryZh = formatTennisCountry(participant.country);

    if (iso) {
      return (
        <span
          className="sb-card-avatar sb-card-flag-avatar"
          style={{
            width: size,
            height: size,
            padding: 0,
            overflow: 'hidden',
            borderRadius: '50%',
            position: 'relative',
          }}
          title={countryZh ? `${countryZh} 国旗` : `${participant.country} 国旗`}
        >
          <img
            src={`https://flagcdn.com/w${size > 30 ? '160' : '80'}/${iso}.png`}
            srcSet={`https://flagcdn.com/w${size > 30 ? '320' : '160'}/${iso}.png 2x`}
            alt={countryZh || participant.country}
            onError={(e) => {
              e.currentTarget.style.display = 'none';
              const fallback = e.currentTarget.nextElementSibling;
              if (fallback) fallback.style.display = 'flex';
            }}
            style={{ width: '100%', height: '100%', objectFit: 'cover', borderRadius: '50%' }}
          />
          <span
            className="sb-flag-emoji-fallback"
            style={{
              display: 'none',
              width: '100%',
              height: '100%',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: size * 0.62,
              lineHeight: 1,
            }}
          >
            {emoji}
          </span>
        </span>
      );
    }

    if (emoji) {
      return (
        <span
          className="sb-card-avatar"
          style={{ width: size, height: size, fontSize: size * 0.62, display: 'flex', alignItems: 'center', justifyContent: 'center' }}
          title={countryZh}
        >
          {emoji}
        </span>
      );
    }

    const shortCode = countryZh ? countryZh.slice(0, 2) : (participant.code || '网');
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

export function ThemeSwitcher() {
  const [theme, setTheme] = useState(() => {
    return document.documentElement.getAttribute('data-theme') || 'dark';
  });

  const toggle = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    document.documentElement.setAttribute('data-theme', next);
    syncThemeColor();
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
