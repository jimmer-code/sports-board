// =============================================================
// 变体 D · SportsBoard Dashboard
// 布局: 左侧筛选 + 顶部日期 Tab + Hero Card + 卡片网格
// 暗色运动风 · 响应式 (桌面 + 移动)
// =============================================================

import React from 'react';
import { SPORTS, TEAMS } from './metadata.jsx';

const SPORT_FILTER_ORDER = ['nba', 'mlb', 'wc', 'tennis', 'f1'];
const VIEW_STATE_STORAGE_KEY = 'sportsBoard.variantD.viewState.v1';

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
  const scheduleContext = React.useMemo(() => ({
    start: scheduleData?.requestContext?.start || days[0]?.key,
    days: scheduleData?.requestContext?.days || scheduleData?.dayCount || days.length || 3,
    tz: scheduleData?.requestContext?.tz || scheduleData?.timezone || 'Asia/Shanghai',
  }), [scheduleData, days]);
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
  const clearAll = () => setFilter({ sports: new Set(), statuses: new Set() });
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
                    <span className="vd-eyebrow vd-eyebrow-muted">按状态排序</span>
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

      {selected && <DetailPanel event={selected} onClose={closeDetail} scheduleContext={scheduleContext} />}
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
        <PredictionStats />
        <ThemeToggle />
      </div>
    </header>
  );
}

// =============================================================
// 世界杯 AI 预测命中统计（右上角主题切换按钮左侧）
// =============================================================
// 简化版大力神杯 SVG —— 金色地球 + 双手托举 + 双层底座
function WorldCupTrophyIcon() {
  return (
    <svg
      className="vd-wc-trophy"
      viewBox="0 0 24 28"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="vd-wc-trophy-gold" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#FFE89A" />
          <stop offset="55%" stopColor="#F5B642" />
          <stop offset="100%" stopColor="#B7791F" />
        </linearGradient>
        <linearGradient id="vd-wc-trophy-base" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#15803D" />
          <stop offset="100%" stopColor="#064E3B" />
        </linearGradient>
      </defs>
      {/* 双手托举（左右两片弧形手） */}
      <path
        d="M5.5 9.2 C 5 11.6, 6.6 12.8, 9 12.4 L 9.2 12.4 L 9.2 10.8 C 7.6 11.0, 6.6 10.4, 6.8 9.0 Z"
        fill="url(#vd-wc-trophy-gold)"
      />
      <path
        d="M18.5 9.2 C 19 11.6, 17.4 12.8, 15 12.4 L 14.8 12.4 L 14.8 10.8 C 16.4 11.0, 17.4 10.4, 17.2 9.0 Z"
        fill="url(#vd-wc-trophy-gold)"
      />
      {/* 地球 */}
      <circle cx="12" cy="6" r="4.6" fill="url(#vd-wc-trophy-gold)" />
      {/* 经纬线 */}
      <ellipse cx="12" cy="6" rx="4.6" ry="1.4" fill="none" stroke="rgba(120, 53, 15, 0.45)" strokeWidth="0.5" />
      <path d="M7.4 6 Q 12 7.6 16.6 6" fill="none" stroke="rgba(120, 53, 15, 0.45)" strokeWidth="0.5" />
      <path d="M9 2.2 Q 11 6 9 9.8" fill="none" stroke="rgba(120, 53, 15, 0.4)" strokeWidth="0.5" />
      <path d="M15 2.2 Q 13 6 15 9.8" fill="none" stroke="rgba(120, 53, 15, 0.4)" strokeWidth="0.5" />
      {/* 杯颈 */}
      <rect x="10.6" y="12.4" width="2.8" height="2.6" fill="url(#vd-wc-trophy-gold)" />
      {/* 上层底座（金） */}
      <path d="M8.5 15 H 15.5 L 14.6 16.8 H 9.4 Z" fill="url(#vd-wc-trophy-gold)" />
      {/* 中层（翡翠绿，呼应真品孔雀石环带） */}
      <path d="M7.4 16.8 H 16.6 L 15.8 19.0 H 8.2 Z" fill="url(#vd-wc-trophy-base)" />
      {/* 下层底座（更宽） */}
      <path d="M6 19.0 H 18 L 17 21.4 H 7 Z" fill="url(#vd-wc-trophy-gold)" />
      <path d="M4.4 21.4 H 19.6 L 19 23.6 H 5 Z" fill="url(#vd-wc-trophy-gold)" opacity="0.92" />
    </svg>
  );
}

function PredictionStats() {
  const [state, setState] = React.useState({ status: 'loading', total: 0, exactCount: 0, outcomeCount: 0, error: null });
  React.useEffect(() => {
    let cancelled = false;
    setState((prev) => ({ ...prev, status: 'loading' }));
    fetch('/api/world-cup/prediction-archives?limit=100&finalOnly=1')
      .then(async (resp) => {
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.error?.message || body.message || `HTTP ${resp.status}`);
        return body.data?.predictionArchives || body.predictionArchives || [];
      })
      .then((items) => {
        const total = items.length;
        const exactCount = items.filter((item) => {
          const c = item.comparison;
          return c && c.exactScore;
        }).length;
        const outcomeCount = items.filter((item) => {
          const c = item.comparison;
          return c && (c.exactScore || c.outcomeMatched);
        }).length;
        if (!cancelled) setState({ status: 'success', total, exactCount, outcomeCount, error: null });
      })
      .catch((err) => {
        if (!cancelled) setState({ status: 'failed', total: 0, exactCount: 0, outcomeCount: 0, error: err.message });
      });
    return () => { cancelled = true; };
  }, []);

  const exactRate = state.total > 0 ? Math.round((state.exactCount / state.total) * 100) : 0;
  const outcomeRate = state.total > 0 ? Math.round((state.outcomeCount / state.total) * 100) : 0;
  const isLoading = state.status === 'loading';
  const isFailed = state.status === 'failed';
  const title = state.status === 'success'
    ? `比分 ${exactRate}% · 输赢 ${outcomeRate}% · 共 ${state.total} 场`
    : isFailed
      ? 'AI 预测统计加载失败'
      : '世界杯 AI 预测准确率加载中';
  return (
    <div className="vd-prediction-stats" title={title} aria-label={title}>
      <span className="vd-prediction-stats-trophy">
        <WorldCupTrophyIcon />
      </span>
      <div className="vd-prediction-stats-body">
        <div className="vd-prediction-stats-label">世界杯AI预测准确率</div>
        <div className="vd-prediction-stats-sub">
          {isLoading ? (
            <span className="vd-prediction-stats-value vd-prediction-stats-value-loading">--</span>
          ) : isFailed ? (
            <span className="vd-prediction-stats-value vd-prediction-stats-value-error">--</span>
          ) : (
            <>
              <span className="vd-prediction-stats-value">比分{exactRate}%</span>
              <span className="vd-prediction-stats-sub-sep">·</span>
              <span className="vd-prediction-stats-value">输赢{outcomeRate}%</span>
            </>
          )}
          <span className="vd-prediction-stats-sub-sep">·</span>
          <span className="vd-prediction-stats-sub-count">{state.total} 场</span>
        </div>
      </div>
    </div>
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

        {event.sport === 'wc' && <WorldCupCardSignals event={event} />}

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
  if (!odds && !analysis) return null;
  const balanced = odds?.confidence === 'balanced';
  const consensus = odds?.sourceSummary?.mode === 'multi_bookmaker';
  const disagreement = odds?.primaryMarket?.disagreement?.level;
  const badge = consensus && disagreement === 'high' ? '平台分歧'
    : consensus ? '共识赔率'
      : balanced ? '市场接近'
        : odds ? '市场赔率' : null;
  const summary = odds?.favoriteLabel
    ? `看好 ${displayWorldCupOutcome(event, { outcomeKey: odds.favoriteOutcomeKey, label: odds.favoriteLabel })}`
    : (analysis?.headline || null);
  if (!badge && !summary) return null;
  return (
    <div className="vd-wc-card-signals">
      {badge && <span className="vd-wc-card-badge">{badge}</span>}
      {summary && (
        <span className="vd-wc-card-summary">
          {summary}
        </span>
      )}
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
    // Lock body scroll while modal is open, restore previous overflow on close.
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', h);
      document.body.style.overflow = prevOverflow;
    };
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
        {getEventStory(event) && (
          <p className="vd-dp-headline">{getEventStory(event)}</p>
        )}
        {event.tags && event.tags.length > 0 && (
          <div className="vd-dp-head-meta">
            {event.tags.map((t) => (
              <span key={t} className="vd-dp-tag">#{t}</span>
            ))}
          </div>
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

        <div className="vd-dp-grid">
          <div className="vd-dp-col-main">
            {event.sport === 'wc' && (
              <>
                <div className="vd-dp-block vd-dp-block-odds">
                  <WorldCupAnalysisPanel event={event} color={color} />
                </div>
                <div className="vd-dp-block vd-dp-block-prediction">
                  <WorldCupScorePrediction event={event} color={color} scheduleContext={scheduleContext} />
                </div>
                <div className="vd-dp-block vd-dp-block-match-intel">
                  <WorldCupMatchIntel event={event} />
                </div>
              </>
            )}
          </div>
          <aside className="vd-dp-col-side">
            {event.sport === 'wc' && (
              <>
                <div className="vd-dp-block vd-dp-block-poly">
                  <WorldCupPolymarketPanel event={event} />
                </div>
                <div className="vd-dp-block vd-dp-block-context">
                  <WorldCupContextCards contexts={event.teamContext || []} />
                </div>
                {/* 赔率术语速查 (WorldCupBeginnerHelp) intentionally removed — UI cleanup per user. */}
              </>
            )}
            <div className="vd-dp-block vd-dp-block-info">
              <div className="vd-dp-info">
                <DetailRow label="场馆" value={displayVenue(event.venue || event.circuit)} />
                {event.attendance && <DetailRow label="观众" value={event.attendance} />}
                {event.series && <DetailRow label="系列赛" value={event.series} />}
                {event.circuitLen && <DetailRow label="赛道长度" value={event.circuitLen} />}
                {event.laps && <DetailRow label="圈数" value={event.laps + ' 圈'} />}
              </div>

              {/* 转播 (broadcast) block intentionally removed — UI cleanup per user. */}
            </div>
          </aside>
        </div>

        {event.sport === 'wc' && (
          <div className="vd-dp-block vd-dp-block-db-health">
            <WorldCupDatabaseHealth event={event} />
          </div>
        )}

      </div>
    </div>
  );
}

function WorldCupAnalysisPanel({ event, color }) {
  const odds = event.odds;
  const analysis = event.analysis || {};
  const confidence = odds?.confidence || analysis.confidence || 'data_limited';
  const primary = odds?.primaryMarket || {};
  const sourceSummary = odds?.sourceSummary || {};
  const sourceCount = sourceSummary.bookmakerCount || primary.bookmakerCount;
  const disagreement = primary.disagreement;
  const sourceMeta = formatWorldCupOddsSourceMeta(sourceCount, disagreement);
  const noOdds = !odds;
  // When the panel has no usable odds we collapse the verbose five-line
  // "暂无赔率 / 数据源返回了… / 部分盘口未覆盖…" stack into a single
  // "无赔率" headline plus one short subline. The subline is the most
  // informative reason from the data-quality notices; if none is useful
  // we fall back to a generic "临近开赛再刷新" so the line still has
  // shape without inventing a new state.
  const noOddsReason = noOdds ? _pickPrimaryNoOddsReason(event.dataQuality) : null;
  return (
    <section className="vd-wc-poly vd-wc-odds" aria-label="世界杯赔率">
      <div className="vd-wc-poly-head">
        <div className="vd-eyebrow">赔率</div>
        {!noOdds && confidence !== 'data_limited' && confidence !== 'stale' && (
          <span className={'vd-wc-confidence vd-wc-confidence-' + confidence}>
            {formatWorldCupConfidence(confidence)}
          </span>
        )}
      </div>

      {noOdds ? (
        <div className="vd-wc-poly-empty">
          <div className="vd-wc-poly-empty-text vd-wc-poly-empty-text-strong">无赔率</div>
          {noOddsReason && (
            <div className="vd-wc-poly-empty-sub">{noOddsReason}</div>
          )}
        </div>
      ) : (
        <>
          {analysis.headline && (
            <div className="vd-wc-odds-summary">
              {localizeWorldCupText(analysis.headline)}
            </div>
          )}
          <WorldCupCompactOdds event={event} odds={odds} />
          {sourceMeta && (
            <div className="vd-wc-odds-footer">
              <div className="vd-wc-odds-source-meta">{sourceMeta}</div>
            </div>
          )}
        </>
      )}
    </section>
  );
}

// Pick the single most useful subline to show under "无赔率". We surface
// the first qualifying notice; the rest are intentionally hidden — the
// page shouldn't lay out five stacked explanations for one absent thing.
function _pickPrimaryNoOddsReason(notices) {
  if (!Array.isArray(notices) || notices.length === 0) {
    return '临近开赛再刷新。';
  }
  for (const notice of notices) {
    if (!notice) continue;
    const label = formatWorldCupNoticeLabel(notice.code);
    const message = localizeWorldCupText(notice.message || '').trim();
    if (label && label !== '数据提示') {
      // The label is the same as the headline when it's just "无赔率"
      // with no extra detail — skip it so the subline carries new info.
      if (label === '无赔率' && !message) continue;
      return message ? `${label} · ${message}` : label;
    }
  }
  return '临近开赛再刷新。';
}

function WorldCupCompactOdds({ event, odds }) {
  const primary = odds.primaryMarket || {};
  const secondaryGroups = groupSecondaryWorldCupMarkets(
    (odds.markets || []).filter((market) => market && market.marketKey !== primary.marketKey),
  );
  return (
    <div className="vd-wc-odds-body">
      <div className="vd-wc-poly-section">
        <div className="vd-wc-poly-section-title">
          {formatWorldCupMarketType(primary.marketType, primary.marketLabel)}
        </div>
        <WorldCupCompactOutcomeRows event={event} market={primary} />
      </div>

      {secondaryGroups.length > 0 && (
        <details className="vd-wc-accordion vd-wc-accordion-compact">
          <summary>
            更多盘口
            <span className="vd-wc-accordion-count">{secondaryGroups.length}</span>
          </summary>
          <div className="vd-wc-secondary-grid">
            {secondaryGroups.map((group) => (
              group.grouped
                ? <WorldCupCompactMarketGroup key={group.groupKey} event={event} group={group} />
                : <WorldCupCompactMarketCard key={group.market.marketId || group.market.marketGroupKey || group.market.marketKey} event={event} market={group.market} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

function WorldCupCompactOutcomeRows({ event, market }) {
  const outcomes = [...(market.outcomes || [])];
  if (outcomes.length === 2 && isTwoOutcomeWorldCupMarket(market.marketType)) {
    return <WorldCupTwoOutcomeBar event={event} market={market} outcomes={outcomes} />;
  }
  outcomes.sort((a, b) => {
    const order = { home: 0, draw: 1, away: 2, advance_home: 0, advance_away: 1, over: 0, under: 1, yes: 0, no: 1 };
    return (order[a.outcomeKey] ?? 9) - (order[b.outcomeKey] ?? 9);
  });
  return (
    <div className="vd-wc-poly-prob-grid">
      {outcomes.map((outcome) => (
        <WorldCupProbRow
          key={outcome.outcomeKey}
          event={event}
          market={market}
          outcome={outcome}
        />
      ))}
    </div>
  );
}

function WorldCupProbRow({ event, market, outcome }) {
  const probability = outcome.medianNoVigProbability
    ?? outcome.noVigProbability
    ?? outcome.marginAdjustedProbability
    ?? outcome.rawImpliedProbability;
  const label = displayWorldCupOutcome(event, outcome, market);
  const oddsText = formatConsensusOdds(outcome);
  const hasOdds = oddsText && oddsText !== '-';
  // Pick a side-key so the bar can be tinted light blue (home / over / yes)
  // or light pink (away / under / no). Mirrors the team-comparison palette.
  const sideKey = normalizeProbBarSide(outcome.outcomeKey);
  return (
    <div className="vd-wc-poly-prob-row">
      <div className="vd-wc-poly-prob-top">
        <span className="vd-wc-poly-prob-label">
          {label}
          {hasOdds && <span className="vd-wc-odds-val">{oddsText}</span>}
        </span>
        <span className="vd-wc-poly-prob-val">{formatPercent(probability)}</span>
      </div>
      <div className={`vd-wc-poly-prob-bar vd-wc-poly-prob-bar-${sideKey}`} aria-hidden="true">
        <span style={{ width: `${Math.max(2, Math.min(100, (probability || 0) * 100))}%` }} />
      </div>
      {outcome.movement && (
        <div className={'vd-wc-move vd-wc-move-' + outcome.movement.direction}>
          {formatWorldCupMovement(outcome.movement)}
        </div>
      )}
    </div>
  );
}

function isTwoOutcomeWorldCupMarket(marketType) {
  return marketType === 'handicap'
    || marketType === 'total_goals'
    || marketType === 'both_teams_to_score'
    || marketType === 'draw_no_bet'
    || marketType === 'team_to_advance';
}

// Map raw outcome keys to the bar palette (home/over/yes → light blue,
// away/under/no → light pink, draw → neutral). Used by every prob-bar
// component on the WC detail page.
function normalizeProbBarSide(outcomeKey) {
  if (!outcomeKey) return 'draw';
  const key = String(outcomeKey).toLowerCase();
  if (key === 'home' || key === 'advance_home' || key === 'over' || key === 'yes') return 'home';
  if (key === 'away' || key === 'advance_away' || key === 'under' || key === 'no') return 'away';
  if (key === 'draw') return 'draw';
  return 'draw';
}

function displayWorldCupTwoOutcomeName(event, outcome, market) {
  if (market?.marketType === 'handicap') {
    const key = outcome?.outcomeKey;
    if (key === 'home' || key === 'advance_home') {
      return displayTeamName(event.home || event.homeTeam);
    }
    if (key === 'away' || key === 'advance_away') {
      return displayTeamName(event.away || event.awayTeam);
    }
  }
  return displayWorldCupOutcome(event, outcome, market);
}

function WorldCupTwoOutcomeBar({ event, market, outcomes }) {
  const ordered = [...(outcomes || [])].sort((a, b) => {
    const order = { home: 0, advance_home: 0, over: 0, yes: 0, away: 1, advance_away: 1, under: 1, no: 1 };
    return (order[a.outcomeKey] ?? 9) - (order[b.outcomeKey] ?? 9);
  });
  const [left, right] = ordered;
  const leftProb = left?.medianNoVigProbability
    ?? left?.noVigProbability
    ?? left?.marginAdjustedProbability
    ?? left?.rawImpliedProbability
    ?? 0;
  const rightProb = right?.medianNoVigProbability
    ?? right?.noVigProbability
    ?? right?.marginAdjustedProbability
    ?? right?.rawImpliedProbability
    ?? 0;
  const leftPct = Math.max(0, Math.min(100, (Number(leftProb) || 0) * 100));
  const rightPct = Math.max(0, Math.min(100, (Number(rightProb) || 0) * 100));
  const leftFavored = leftPct >= rightPct;
  const leftName = displayWorldCupTwoOutcomeName(event, left, market);
  const rightName = displayWorldCupTwoOutcomeName(event, right, market);
  // Skip the odds span entirely when there's no real odds (formatConsensusOdds
  // returns "-" for Polymarket since prediction markets don't carry book odds);
  // keeps the bookmaker panel rendering real ranges like "1.44 ~ 1.62".
  const leftOdds = formatConsensusOdds(left);
  const rightOdds = formatConsensusOdds(right);
  const hasLeftOdds = leftOdds && leftOdds !== '-';
  const hasRightOdds = rightOdds && rightOdds !== '-';
  return (
    <div className="vd-wc-2way" role="group" aria-label="两结果盘口对比">
      <div className="vd-wc-2way-side vd-wc-2way-side-left">
        <div className="vd-wc-2way-name">{leftName}</div>
        <div className="vd-wc-2way-meta">
          {hasLeftOdds && <span className="vd-wc-2way-odds">{leftOdds}</span>}
          <span className="vd-wc-2way-pct">{formatPercent(leftProb)}</span>
        </div>
      </div>
      <div className="vd-wc-2way-bar" aria-hidden="true">
        <span
          className={[
            'vd-wc-2way-seg',
            `vd-wc-2way-seg-${normalizeProbBarSide(left?.outcomeKey)}`,
            leftFavored ? 'vd-wc-2way-seg-favored' : 'vd-wc-2way-seg-under',
          ].join(' ')}
          style={{ width: `${leftPct}%` }}
        />
        <span
          className={[
            'vd-wc-2way-seg',
            `vd-wc-2way-seg-${normalizeProbBarSide(right?.outcomeKey)}`,
            !leftFavored ? 'vd-wc-2way-seg-favored' : 'vd-wc-2way-seg-under',
          ].join(' ')}
          style={{ width: `${rightPct}%` }}
        />
      </div>
      <div className="vd-wc-2way-side vd-wc-2way-side-right">
        <div className="vd-wc-2way-name">{rightName}</div>
        <div className="vd-wc-2way-meta">
          <span className="vd-wc-2way-pct">{formatPercent(rightProb)}</span>
          {hasRightOdds && <span className="vd-wc-2way-odds">{rightOdds}</span>}
        </div>
      </div>
    </div>
  );
}

function WorldCupCompactMarketCard({ event, market }) {
  if (!market) return null;
  return (
    <div className="vd-wc-market-card vd-wc-market-card-compact">
      <div className="vd-wc-market-card-head">
        <div>
          <div className="vd-wc-market-title">
            {formatWorldCupMarketType(market.marketType, market.marketLabel)}
          </div>
          <div className="vd-wc-market-sub">
            {market.bookmakerCount ? `${market.bookmakerCount} 家平台` : market.providerName}
          </div>
        </div>
        {shouldShowMarketKeyBadge(market.marketType, market.marketKey) && (
          <span className="vd-wc-market-key">{formatWorldCupMarketKey(market.marketKey)}</span>
        )}
      </div>
      {market.marketType === 'handicap' && (
        <div className="vd-wc-market-note">{formatWorldCupHandicapNote()}</div>
      )}
      <WorldCupCompactOutcomeRows event={event} market={market} />
    </div>
  );
}

function WorldCupCompactMarketGroup({ event, group }) {
  const markets = group.markets || [];
  return (
    <div className="vd-wc-market-card vd-wc-market-group vd-wc-market-group-compact">
      <div className="vd-wc-market-card-head">
        <div>
          <div className="vd-wc-market-title">
            {formatWorldCupMarketType(group.marketType, group.marketLabel)}
          </div>
          <div className="vd-wc-market-sub">
            {group.marketCount} 条盘口 · 最多 {group.maxBookmakerCount || '-'} 家平台
          </div>
        </div>
        {shouldShowMarketKeyBadge(group.marketType, group.marketKey) && (
          <span className="vd-wc-market-key">{formatWorldCupMarketKey(group.marketKey)}</span>
        )}
      </div>
      {group.marketType === 'handicap' && (
        <div className="vd-wc-market-note">{formatWorldCupHandicapNote()}</div>
      )}
      <div className="vd-wc-line-stack">
        {markets.map((market) => (
          <div key={market.marketId || market.marketGroupKey || market.lineSignature} className="vd-wc-line-block">
            <div className="vd-wc-line-block-head">
              <span>{formatWorldCupLineTitle(event, market)}</span>
              <small>{market.bookmakerCount ? `${market.bookmakerCount} 家平台` : '平台有限'}</small>
            </div>
            <WorldCupCompactOutcomeRows event={event} market={market} />
          </div>
        ))}
      </div>
    </div>
  );
}

function WorldCupDatabaseHealth({ event }) {
  const [state, setState] = React.useState({ status: 'loading', detail: null, error: null });
  React.useEffect(() => {
    let cancelled = false;
    setState({ status: 'loading', detail: null, error: null });
    fetch(`/api/world-cup/matches/${encodeURIComponent(event.id)}`)
      .then(async (resp) => {
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.error?.message || body.message || `HTTP ${resp.status}`);
        return body.data?.match || body.match;
      })
      .then((detail) => {
        if (!cancelled) setState({ status: 'success', detail, error: null });
      })
      .catch((err) => {
        if (!cancelled) setState({ status: 'failed', detail: null, error: err.message || '数据库详情暂不可用' });
      });
    return () => { cancelled = true; };
  }, [event.id]);

  const detail = state.detail;
  const oddsCount = detail?.bookmakerOdds?.length || 0;
  const source = detail?.sources?.[0];
  return (
    <div className="vd-wc-db-health">
      <div className="vd-wc-db-health-row">
        <span className="vd-wc-db-chip">数据 {state.status === 'success' ? '已就绪' : state.status === 'loading' ? '读取中' : '不可用'}</span>
        <span className="vd-wc-db-chip">健康 {detail?.dataHealth || event.dataHealth || '未知'}</span>
        <span className="vd-wc-db-chip">赔率源 {oddsCount} 条</span>
      </div>
      {source && (
        <div className="vd-wc-db-source">
          {source.source} · {formatWorldCupFreshness({ state: source.freshness })} · {formatShortTime(source.fetchedAt)}
        </div>
      )}
      {state.error && <div className="vd-wc-db-source">数据详情暂不可用：{state.error}</div>}
      {detail?.availability && (
        <div className="vd-wc-db-health-row">
          <span className="vd-wc-db-chip">伤停 {detail.availability.home?.status || '未知'} / {detail.availability.away?.status || '未知'}</span>
          <span className="vd-wc-db-chip">首发 {detail.availability.home?.lineup || '未知'} / {detail.availability.away?.lineup || '未知'}</span>
          <span className="vd-wc-db-chip">战术 {detail.availability.home?.tactics || '未知'} / {detail.availability.away?.tactics || '未知'}</span>
        </div>
      )}
    </div>
  );
}

function WorldCupMatchIntel({ event }) {
  const [state, setState] = React.useState({ status: 'loading', detail: null, error: null });
  React.useEffect(() => {
    let cancelled = false;
    setState({ status: 'loading', detail: null, error: null });
    fetch(`/api/world-cup/matches/${encodeURIComponent(event.id)}`)
      .then(async (resp) => {
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.error?.message || body.message || `HTTP ${resp.status}`);
        return body.data?.match || body.match;
      })
      .then((detail) => {
        if (!cancelled) setState({ status: 'success', detail, error: null });
      })
      .catch((err) => {
        if (!cancelled) setState({ status: 'failed', detail: null, error: err.message || '数据暂不可用' });
      });
    return () => { cancelled = true; };
  }, [event.id]);

  const detail = state.detail;
  const lineups = sortWorldCupLineups(detail?.lineups || [], detail);
  const recap = detail?.matchRecap || {};
  const goals = recap.goals || [];
  const topPlayers = recap.topThreePlayers || [];
  const hasLineups = lineups.some((item) => (item.starters || []).length > 0);
  const hasRecap = goals.length > 0 || topPlayers.length > 0 || recap.score;
  const source = recap.source || lineups.find((item) => item.source)?.source;
  const score = recap.score || worldCupScoreFromDetail(detail);

  return (
    <div className="vd-wc-apifb">
      <div className="vd-wc-apifb-head">
        <div>
          <div className="vd-eyebrow">首发与赛后回顾</div>
          <div className="vd-wc-apifb-title">{formatWorldCupMatchIntelTitle(event, lineups, recap)}</div>
        </div>
        {source && (
          <div className="vd-wc-apifb-source">
            {source.provider || source.source} · {formatShortTime(source.fetchedAt)}
          </div>
        )}
      </div>

      {state.status === 'loading' && <div className="vd-wc-apifb-state">加载中…</div>}
      {state.status === 'failed' && <div className="vd-wc-apifb-state vd-wc-apifb-state-error">{state.error}</div>}
      {state.status === 'success' && !hasLineups && !hasRecap && (
        <div className="vd-wc-apifb-state">暂无首发或赛后回顾数据。</div>
      )}

      {topPlayers.length > 0 && (
        <section className="vd-wc-apifb-section">
          <div className="vd-wc-apifb-section-title">最佳前三球员</div>
          <div className="vd-wc-apifb-players">
            {topPlayers.map((player, index) => (
              <div className="vd-wc-apifb-player-card" key={`${player.playerId || player.displayName}-${index}`}>
                <span className="vd-wc-apifb-player-rank">{index + 1}</span>
                <WorldCupPlayerPhoto player={player} size={40} />
                <div className="vd-wc-apifb-player-meta">
                  <div className="vd-wc-apifb-player-name">{player.displayNameZh || localizeWorldCupText(player.displayName)}</div>
                  <div className="vd-wc-apifb-player-team">{formatWorldCupPlayerSide(player.side, detail, event)}</div>
                  {player.position && <div className="vd-wc-apifb-player-tags">{player.position}</div>}
                </div>
                <div className="vd-wc-apifb-player-rating">{formatRating(player.rating)}</div>
              </div>
            ))}
          </div>
        </section>
      )}

      {goals.length > 0 && (
        <section className="vd-wc-apifb-section">
          <div className="vd-wc-apifb-section-title">进球记录</div>
          <ol className="vd-wc-apifb-timeline">
            {goals.map((goal, index) => (
              <li className="vd-wc-apifb-timeline-item vd-wc-apifb-timeline-goal" key={goal.eventId || index}>
                <span className="vd-wc-apifb-timeline-min">{formatWorldCupMinute(goal)}</span>
                <span className="vd-wc-apifb-timeline-icon">球</span>
                <span className="vd-wc-apifb-timeline-body">
                  <span className="vd-wc-apifb-timeline-player">{goal.player?.displayNameZh || localizeWorldCupText(goal.player?.displayName || '未知球员')}</span>
                  {goal.assist?.displayName && (
                    <span className="vd-wc-apifb-timeline-assist"> · 助攻 {goal.assist.displayNameZh || localizeWorldCupText(goal.assist.displayName)}</span>
                  )}
                  {goal.detail?.ownGoal && <span className="vd-wc-apifb-timeline-detail"> · 乌龙</span>}
                </span>
                <span className="vd-wc-apifb-timeline-team">
                  {formatWorldCupGoalScore(goal.scoreAfter)}
                </span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {hasLineups && (
        <section className="vd-wc-apifb-section">
          <div className="vd-wc-apifb-section-title">首发阵容</div>
          <div className="vd-wc-apifb-lineups">
            {lineups.map((lineup) => (
              <WorldCupLineupCard key={lineup.teamId} lineup={lineup} detail={detail} event={event} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function WorldCupLineupCard({ lineup, detail, event }) {
  const team = lineup.teamId === detail?.homeTeam?.id ? detail?.homeTeam : detail?.awayTeam;
  const eventTeam = lineup.teamId === detail?.homeTeam?.id ? event.home : event.away;
  const starters = lineup.starters || [];
  // We deliberately don't render the formation / "替补 N" / lineup-status
  // prefix here — the lineup card is a list of people, not a match brief.
  return (
    <div className="vd-wc-apifb-lineup-team">
      <div className="vd-wc-apifb-lineup-head">
        <div className="vd-wc-apifb-lineup-head-text">
          <div className="vd-wc-apifb-lineup-name">{worldCupDetailTeamLabel(team, eventTeam)}</div>
        </div>
      </div>
      <div className="vd-wc-apifb-lineup-grid">
        {starters.slice(0, 11).map((player, index) => (
          <div className="vd-wc-apifb-lineup-player" key={`${player.playerId || player.displayName}-${index}`}>
            <WorldCupPlayerPhoto player={player} size={32} />
            <div className="vd-wc-apifb-lineup-player-meta">
              <span className="vd-wc-apifb-lineup-num">{player.jersey || player.number || '-'}</span>
              <span className="vd-wc-apifb-lineup-pname">{player.displayNameZh || localizeWorldCupText(player.displayName)}</span>
            </div>
            <span className="vd-wc-apifb-lineup-pos">{player.position || (player.isCaptain ? 'C' : '')}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function WorldCupPlayerPhoto({ player, size = 36 }) {
  const [failed, setFailed] = React.useState(false);
  const src = player?.photo;
  const label = localizeWorldCupText(player?.displayName || '');
  if (src && !failed) {
    return (
      <img
        className="vd-wc-apifb-photo"
        src={src}
        alt={label}
        width={size}
        height={size}
        onError={() => setFailed(true)}
      />
    );
  }
  return (
    <div
      className="vd-wc-apifb-photo vd-wc-apifb-photo-fallback"
      style={{ width: size, height: size }}
      aria-label={label}
    >
      {playerInitials(label)}
    </div>
  );
}

// (Removed: WorldCupDataQualityNotices and the WORLD_CUP_ODDS_NOTICE_CODES
// allowlist. The odds panel used to render up to four stacked pills
// ("暂无赔率：数据源返回了…", "部分盘口未覆盖", etc.) for the same
// no-odds state. The new `WorldCupAnalysisPanel` collapses those into
// a single "无赔率" headline + one short subline; raw notices are still
// received from the backend but only the most useful one is surfaced.)

function WorldCupProbabilityRows({ event, odds }) {
  const primary = odds.primaryMarket || {};
  const sourceSummary = odds.sourceSummary || {};
  const secondaryGroups = groupSecondaryWorldCupMarkets(
    (odds.markets || []).filter((market) => market && market.marketKey !== primary.marketKey),
  );
  const sourceStats = [
    {
      label: '平台',
      value: sourceSummary.bookmakerCount || primary.bookmakerCount || '-',
      hint: sourceSummary.mode === 'multi_bookmaker' ? '多家平台共识' : '仅一家平台',
    },
    {
      label: '更新',
      value: formatShortTime(sourceSummary.lastUpdatedAt || primary.sourceUpdatedAt || primary.capturedAt),
      hint: primary.freshness?.state ? formatWorldCupFreshness(primary.freshness) : '本地缓存',
    },
  ];
  return (
    <div className="vd-wc-intel">
      <div className="vd-wc-intel-top">
        <div>
          <div className="vd-wc-intel-title">赔率共识</div>
          <div className="vd-wc-intel-summary">
            {buildWorldCupConsensusSummary(event, odds)}
          </div>
        </div>
        <span className={'vd-wc-disagreement vd-wc-disagreement-' + (primary.disagreement?.level || 'unknown')}>
          {formatWorldCupDisagreement(primary.disagreement)}
        </span>
      </div>

      <div className="vd-wc-intel-meta">
        {sourceStats.map((item, i) => (
          <span key={item.label} className="vd-wc-intel-meta-item" title={item.hint}>
            <span className="vd-wc-intel-meta-label">{item.label}</span>
            <strong>{item.value}</strong>
            {i < sourceStats.length - 1 && <span className="vd-wc-intel-meta-sep" aria-hidden="true">·</span>}
          </span>
        ))}
      </div>

      <WorldCupMarketCard event={event} market={primary} primary />

      {secondaryGroups.length > 0 && (
        <details className="vd-wc-accordion">
          <summary>
            更多盘口
            <span className="vd-wc-accordion-count">{secondaryGroups.length}</span>
          </summary>
          <div className="vd-wc-secondary-grid">
            {secondaryGroups.map((group) => (
              group.grouped
                ? <WorldCupMarketGroup key={group.groupKey} event={event} group={group} />
                : <WorldCupMarketCard key={group.market.marketId || group.market.marketGroupKey || group.market.marketKey} event={event} market={group.market} />
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

function uniqueMarketKeys(markets) {
  return [...new Set((markets || []).filter(Boolean))];
}

function groupSecondaryWorldCupMarkets(markets) {
  const grouped = new Map();
  const order = [];
  markets.forEach((market) => {
    const canGroup = ['spreads', 'alternate_spreads', 'totals', 'alternate_totals'].includes(market.marketKey);
    const key = canGroup ? market.marketKey : (market.marketId || market.marketGroupKey || market.marketKey);
    if (!grouped.has(key)) {
      grouped.set(key, []);
      order.push(key);
    }
    grouped.get(key).push(market);
  });
  return order.map((key) => {
    const items = grouped.get(key) || [];
    if (items.length > 1) {
      return {
        grouped: true,
        groupKey: key,
        marketKey: items[0].marketKey,
        marketType: items[0].marketType,
        marketLabel: items[0].marketLabel,
        markets: items.sort(compareWorldCupLineMarkets),
        marketCount: items.length,
        maxBookmakerCount: Math.max(...items.map((item) => Number(item.bookmakerCount || 0))),
      };
    }
    return { grouped: false, market: items[0] };
  });
}

function compareWorldCupLineMarkets(a, b) {
  return lineSortValue(a) - lineSortValue(b);
}

function lineSortValue(market) {
  const points = (market.outcomes || [])
    .map((outcome) => Number(outcome.point))
    .filter((point) => Number.isFinite(point));
  if (!points.length) return 999;
  const primary = points.find((point) => point >= 0) ?? points[0];
  return Math.abs(primary);
}

function WorldCupMarketGroup({ event, group }) {
  const markets = group.markets || [];
  return (
    <div className="vd-wc-market-card vd-wc-market-group">
      <div className="vd-wc-market-card-head">
        <div>
          <div className="vd-wc-market-title">
            {formatWorldCupMarketType(group.marketType, group.marketLabel)}
          </div>
          <div className="vd-wc-market-sub">
            {group.marketCount} 条盘口 · 最多 {group.maxBookmakerCount || '-'} 家平台
          </div>
        </div>
        {shouldShowMarketKeyBadge(group.marketType, group.marketKey) && (
        <span className="vd-wc-market-key">{formatWorldCupMarketKey(group.marketKey)}</span>
      )}
      </div>
      {group.marketType === 'handicap' && (
        <div className="vd-wc-market-note">{formatWorldCupHandicapNote()}</div>
      )}
      <div className="vd-wc-line-stack">
        {markets.map((market) => (
          <div key={market.marketId || market.marketGroupKey || market.lineSignature} className="vd-wc-line-block">
            <div className="vd-wc-line-block-head">
              <span>{formatWorldCupLineTitle(event, market)}</span>
              <small>{market.bookmakerCount ? `${market.bookmakerCount} 家平台` : '平台有限'}</small>
            </div>
            <WorldCupOutcomeRows event={event} market={market} compact />
          </div>
        ))}
      </div>
    </div>
  );
}

function WorldCupMarketCard({ event, market, primary = false }) {
  if (!market) return null;
  return (
    <div className={'vd-wc-market-card' + (primary ? ' vd-wc-market-card-primary' : '')}>
      <div className="vd-wc-market-card-head">
        <div>
          <div className="vd-wc-market-title">
            {formatWorldCupMarketType(market.marketType, market.marketLabel)}
          </div>
          <div className="vd-wc-market-sub">
            {market.bookmakerCount ? `${market.bookmakerCount} 家平台` : market.providerName}
          </div>
        </div>
        {shouldShowMarketKeyBadge(market.marketType, market.marketKey) && (
          <span className="vd-wc-market-key">{formatWorldCupMarketKey(market.marketKey)}</span>
        )}
      </div>
      {market.lineSummary && (
        <div className="vd-wc-line-note">{localizeWorldCupText(formatLineSummary(market.lineSummary))}</div>
      )}
      {market.marketType === 'handicap' && (
        <div className="vd-wc-market-note">{formatWorldCupHandicapNote()}</div>
      )}
      <WorldCupOutcomeRows event={event} market={market} />
      {primary && market.disagreement?.message && market.disagreement?.level !== 'low' && (
        <div className="vd-wc-market-note">{localizeWorldCupText(market.disagreement.message)}</div>
      )}
    </div>
  );
}

function WorldCupOutcomeRows({ event, market, compact = false }) {
  const outcomes = [...(market.outcomes || [])].sort((a, b) => {
    const order = { home: 0, draw: 1, away: 2, advance_home: 0, advance_away: 1, over: 0, under: 1, yes: 0, no: 1 };
    return (order[a.outcomeKey] ?? 9) - (order[b.outcomeKey] ?? 9);
  });
  return (
    <div className={'vd-wc-prob-grid' + (compact ? ' vd-wc-prob-grid-compact' : '')}>
      {outcomes.map((outcome) => {
        const probability = outcome.medianNoVigProbability
          ?? outcome.noVigProbability
          ?? outcome.marginAdjustedProbability
          ?? outcome.rawImpliedProbability;
        const sideKey = normalizeProbBarSide(outcome.outcomeKey);
        return (
          <div key={outcome.outcomeKey} className="vd-wc-prob-row">
            <div className="vd-wc-prob-main">
              <span className="vd-wc-prob-label">{displayWorldCupOutcome(event, outcome, market)}</span>
              <span className="vd-wc-odds">{formatConsensusOdds(outcome)}</span>
            </div>
            <div className={`vd-wc-prob-bar vd-wc-prob-bar-${sideKey}`} aria-hidden="true">
              <span style={{ width: `${Math.max(4, Math.min(100, (probability || 0) * 100))}%` }} />
            </div>
            <div className="vd-wc-prob-val">
              {formatPercent(probability)}
              <span>{formatWorldCupProbabilityCaption(market)}</span>
            </div>
            {!compact && (
              <div className="vd-wc-prob-meta">
                {outcome.bookmakerCount != null && <span>{outcome.bookmakerCount} 家平台</span>}
                {outcome.point != null && <span>盘口 {formatSignedNumber(outcome.point)}</span>}
              </div>
            )}
            {outcome.movement && (
              <div className={'vd-wc-move vd-wc-move-' + outcome.movement.direction}>
                {formatWorldCupMovement(outcome.movement)}
              </div>
            )}
          </div>
        );
      })}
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
                <span>赢面</span>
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
    </div>
  );
}

const CONTEXT_STATUS_NOISE = /已接入|已有部分|已有基础|仍缺|资料库|种子数据|基础资料|部分资料/;

function isContextLabelUseful(label) {
  if (!label) return false;
  const text = localizeWorldCupText(label);
  return !CONTEXT_STATUS_NOISE.test(text);
}

const WC_BEST_FINISH_ZH = {
  Winners: '冠军',
  Champion: '冠军',
  'Runners-up': '亚军',
  'Runner-up': '亚军',
  'Second place': '亚军',
  'Third place': '季军',
  'Fourth place': '第四名',
  'Semi-finals': '四强',
  'Quarter-finals': '八强',
  'Round of 16': '16 强',
  'Round of 32': '32 强',
  'Group stage': '小组赛',
  Debut: '首次参赛',
  'Did not qualify': '未晋级',
  'Not qualified': '未晋级',
  Unknown: '暂无数据',
};

function translateWorldCupBestFinish(finish) {
  if (!finish) return '暂无数据';
  return WC_BEST_FINISH_ZH[finish] || finish;
}

function WorldCupContextCards({ contexts }) {
  if (!contexts || contexts.length === 0) return null;
  return (
    <div className="vd-wc-context-merged">
      <div className="vd-eyebrow vd-wc-context-merged-head">FIFA / 世界杯履历</div>
      <div className="vd-wc-context-merged-grid">
        {contexts.map((context) => {
          const profile = context.profile || {};
          const rank = profile.fifaRank || context.rankLabel?.match(/第\s*(\d+)/)?.[1] || null;
          const finishRaw = profile.worldCupHistory?.bestFinish || context.historyLabel;
          const finish = translateWorldCupBestFinish(finishRaw);
          const teamName = displayTeamName({ code: context.teamId, name: profile.displayName });
          const teamCode = displayTeamAbbreviation({ code: context.teamId });
          return (
            <div key={`${context.side}-${context.teamId}`} className="vd-wc-context-col">
              <div className="vd-wc-context-team">
                {teamName}
                {teamCode && <span className="vd-dp-team-code">{teamCode}</span>}
              </div>
              <div className="vd-wc-context-row">
                <span className="vd-wc-context-row-label">FIFA 排名</span>
                <span className="vd-wc-context-row-value">{rank ? `第 ${rank}` : '暂无数据'}</span>
              </div>
              <div className="vd-wc-context-row">
                <span className="vd-wc-context-row-label">世界杯最佳战绩</span>
                <span className="vd-wc-context-row-value">{finish}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function WorldCupBeginnerHelp({ items }) {
  if (!items || items.length === 0) return null;
  return (
    <details className="vd-wc-help">
      <summary>赔率术语速查</summary>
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

function WorldCupPolymarketPanel({ event }) {
  const [state, setState] = React.useState({ status: 'loading', data: null, error: null });
  React.useEffect(() => {
    let cancelled = false;
    setState({ status: 'loading', data: null, error: null });
    fetch(`/api/world-cup/matches/${encodeURIComponent(event.id)}/polymarket`)
      .then(async (resp) => {
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.error?.message || body.message || `HTTP ${resp.status}`);
        return body.data?.polymarket || body.polymarket;
      })
      .then((data) => {
        if (!cancelled) setState({ status: 'success', data, error: null });
      })
      .catch((err) => {
        if (!cancelled) setState({ status: 'failed', data: null, error: err.message || '数据暂不可用' });
      });
    return () => { cancelled = true; };
  }, [event.id]);

  const summary = state.data?.summary;
  const probabilities = summary?.probabilities;
  const spread = summary?.spread;
  const total = summary?.total;
  const secondarySpreads = summary?.secondarySpreads;
  const secondaryTotals = summary?.secondaryTotals;

  const homeLabel = displayTeamName(event.home);
  const awayLabel = displayTeamName(event.away);

  // Map a Polymarket English outcome name to the Chinese display name.
  const localName = (raw) => {
    const r = (raw || '').toLowerCase();
    const hName = (event.home?.name || '').toLowerCase();
    const hCode = (event.home?.code || '').toLowerCase();
    const aName = (event.away?.name || '').toLowerCase();
    const aCode = (event.away?.code || '').toLowerCase();
    if (r && (r === hName || r === hCode || hName.includes(r) || r.includes(hName))) return homeLabel;
    if (r && (r === aName || r === aCode || aName.includes(r) || r.includes(aName))) return awayLabel;
    return raw;
  };

  if (state.status === 'loading') {
    return null;
  }

  if (state.status === 'failed') {
    return (
      <div className="vd-wc-poly vd-wc-poly-empty">
        <div className="vd-eyebrow">Polymarket 预测市场</div>
        <div className="vd-wc-poly-empty-text">{state.error || '数据暂不可用'}</div>
      </div>
    );
  }

  return (
    <div className="vd-wc-poly">
      <div className="vd-wc-poly-head">
        <div className="vd-eyebrow">Polymarket 预测市场</div>
        {summary.updatedAt && (
          <span className="vd-wc-poly-time" title={summary.updatedAt}>
            {formatShortTime(summary.updatedAt)}
          </span>
        )}
      </div>

      <div className="vd-wc-poly-section">
        <div className="vd-wc-poly-section-title">90 分钟赛果</div>
        {probabilities ? (
          <WorldCupCompactOutcomeRows
            event={event}
            market={{
              marketType: 'three_way_result',
              outcomes: [
                { outcomeKey: 'home', label: homeLabel, medianNoVigProbability: probabilities.home },
                { outcomeKey: 'draw', label: '平局', medianNoVigProbability: probabilities.draw },
                { outcomeKey: 'away', label: awayLabel, medianNoVigProbability: probabilities.away },
              ],
            }}
          />
        ) : (
          <PolymarketNoData />
        )}
      </div>

      {/* ── 让球盘 (all lines) ── */}
      <div className="vd-wc-poly-section">
        <div className="vd-wc-poly-section-title">让球盘</div>
        {spread && spread.point != null ? (
          <>
          <PolymarketSpreadLine
            fav={localName(spread.favoriteOutcome) || homeLabel}
            dog={localName(spread.underdogOutcome) || awayLabel}
            point={spread.point}
            favPct={spread.favoritePrice ?? spread.homePrice}
            dogPct={spread.underdogPrice ?? spread.awayPrice}
            primary
          />
          {secondarySpreads && secondarySpreads.map((ss, i) => (
            <PolymarketSpreadLine
              key={i}
              fav={localName(ss.favoriteOutcome)}
              dog={localName(ss.underdogOutcome)}
              point={ss.point}
              favPct={ss.favoritePrice}
              dogPct={ss.underdogPrice}
            />
          ))}
          </>
        ) : (
          <PolymarketNoData />
        )}
      </div>

      {/* ── 大小球 (all lines) ── */}
      <div className="vd-wc-poly-section">
        <div className="vd-wc-poly-section-title">大小球</div>
        {total && total.point != null ? (
          <>
          <PolymarketTotalLine
            point={total.point}
            overPct={total.overPrice}
            underPct={total.underPrice}
            primary
          />
          {secondaryTotals && secondaryTotals.map((st, i) => (
            <PolymarketTotalLine
              key={i}
              point={st.point}
              overPct={st.overPrice}
              underPct={st.underPrice}
            />
          ))}
          </>
        ) : (
          <PolymarketNoData />
        )}
      </div>

      {summary.sourceUrl && (
        <a className="vd-wc-poly-link" href={summary.sourceUrl} target="_blank" rel="noreferrer">
          在 Polymarket 查看详情
          <ArrowIcon />
        </a>
      )}
    </div>
  );
}

/* ── Compact Polymarket line components ── */

function PolymarketNoData() {
  return <div className="vd-wc-poly-empty-text">无数据</div>;
}

function PolymarketSpreadLine({ fav, dog, point, favPct, dogPct, primary }) {
  const abs = Math.abs(point);
  const favW = `${Math.round((favPct || 0) * 100)}%`;
  const dogW = `${Math.round((dogPct || 0) * 100)}%`;
  const favIsBigger = (favPct || 0) >= (dogPct || 0);
  return (
    <div className="vd-poly-line" data-primary={primary ? '' : undefined}>
      <div className="vd-poly-line-row">
        <span className="vd-poly-line-side vd-poly-line-left">
          <span className="vd-poly-line-team">{fav}</span>
        </span>
        <span className="vd-poly-line-hcap">
          <span className="vd-poly-line-hcap-num">−{abs}</span>
          <span className="vd-poly-line-hcap-num vd-poly-line-hcap-plus">+{abs}</span>
        </span>
        <span className="vd-poly-line-side vd-poly-line-right">
          <span className="vd-poly-line-team">{dog}</span>
        </span>
      </div>
      <div className="vd-poly-line-row vd-poly-line-pcts">
        <span className="vd-poly-line-side vd-poly-line-left">{formatPercent(favPct)}</span>
        <span className="vd-poly-line-side vd-poly-line-right">{formatPercent(dogPct)}</span>
      </div>
      <div className="vd-poly-line-bar">
        <span className={`vd-poly-line-bar-fill${favIsBigger ? ' vd-poly-line-bar-strong' : ''}`} style={{ width: favW }} />
        <span className={`vd-poly-line-bar-fill${!favIsBigger ? ' vd-poly-line-bar-strong' : ''}`} style={{ width: dogW }} />
      </div>
    </div>
  );
}

function PolymarketTotalLine({ point, overPct, underPct, primary }) {
  const overW = `${Math.round((overPct || 0) * 100)}%`;
  const underW = `${Math.round((underPct || 0) * 100)}%`;
  const overIsBigger = (overPct || 0) >= (underPct || 0);
  return (
    <div className="vd-poly-line" data-primary={primary ? '' : undefined}>
      <div className="vd-poly-line-row">
        <span className="vd-poly-line-side vd-poly-line-left">
          <span className="vd-poly-line-team">大 {point} 球</span>
        </span>
        <span className="vd-poly-line-hcap">
          <span className="vd-poly-line-hcap-num vd-poly-line-hcap-total">{point}球</span>
        </span>
        <span className="vd-poly-line-side vd-poly-line-right">
          <span className="vd-poly-line-team">小 {point} 球</span>
        </span>
      </div>
      <div className="vd-poly-line-row vd-poly-line-pcts">
        <span className="vd-poly-line-side vd-poly-line-left">{formatPercent(overPct)}</span>
        <span className="vd-poly-line-side vd-poly-line-right">{formatPercent(underPct)}</span>
      </div>
      <div className="vd-poly-line-bar">
        <span className={`vd-poly-line-bar-fill${overIsBigger ? ' vd-poly-line-bar-strong' : ''}`} style={{ width: overW }} />
        <span className={`vd-poly-line-bar-fill${!overIsBigger ? ' vd-poly-line-bar-strong' : ''}`} style={{ width: underW }} />
      </div>
    </div>
  );
}

function WorldCupScorePrediction({ event, color, scheduleContext }) {
  const [state, setState] = React.useState({ status: 'idle', data: null, error: null, streaming: null });
  React.useEffect(() => {
    setState({ status: 'idle', data: null, error: null, streaming: null });
  }, [event.id]);

  const isFinal = event.status === 'final';
  const loading = state.status === 'loading';
  const hasData = state.data !== null;
  const canRequest = !loading && !isFinal;
  const requestPrediction = async () => {
    if (!canRequest) return;
    const requestStartedAt = Date.now();
    setState({ status: 'loading', data: null, error: null, streaming: { content: '', status: 'thinking' } });
    try {
      const resp = await fetch(`/api/world-cup/matches/${encodeURIComponent(event.id)}/prediction/stream`, {
        headers: { Accept: 'text/event-stream' },
      });
      if (!resp.ok || !resp.body) throw new Error('stream_unavailable');
      let finalPrediction = null;
      let finalCacheStatus = null;
      await readWorldCupPredictionStream(resp, ({ event: streamEvent, data }) => {
        if (streamEvent === 'thinking') {
          setState((prev) => ({
            ...prev,
            streaming: {
              ...(prev.streaming || {}),
              status: 'thinking',
              thinking: `${prev.streaming?.thinking || ''}${data.text || ''}`,
            },
          }));
        } else if (streamEvent === 'content') {
          setState((prev) => ({
            ...prev,
            streaming: {
              ...(prev.streaming || {}),
              status: 'answering',
              content: `${prev.streaming?.content || ''}${data.text || ''}`,
            },
          }));
        } else if (streamEvent === 'baseline') {
          setState((prev) => ({
            ...prev,
            streaming: { ...(prev.streaming || {}), status: 'thinking' },
          }));
        } else if (streamEvent === 'provider_error') {
          setState((prev) => ({
            ...prev,
            streaming: {
              ...(prev.streaming || {}),
              status: 'fallback',
              error: data.message,
            },
          }));
        } else if (streamEvent === 'final') {
          finalPrediction = data.prediction;
          finalCacheStatus = data.cacheStatus;
        }
      });
      if (finalPrediction) {
        if (finalPrediction.status === 'in_progress') {
          setState({
            status: 'in_progress',
            data: null,
            error: {
              code: 'in_progress',
              message: finalPrediction.message || 'AI 正在生成这场比赛的预测，请稍等片刻。',
              retryable: true,
              dataLimitations: [],
            },
            streaming: null,
          });
          return;
        }
        if (finalCacheStatus === 'hit') {
          await playCachedWorldCupPredictionDraft(finalPrediction, event, setState, requestStartedAt);
        }
        setState({
          status: finalPrediction.status || 'success',
          data: { ...finalPrediction, cacheStatus: finalCacheStatus },
          error: null,
          streaming: null,
        });
        return;
      }
      throw new Error('stream_missing_final');
    } catch (streamError) {
      try {
        const resp = await fetch(`/api/world-cup/matches/${encodeURIComponent(event.id)}/prediction`);
        const data = await resp.json().catch(() => ({}));
        const prediction = data.data?.prediction || data.prediction;
        if (resp.ok && prediction) {
          if (prediction.status === 'in_progress') {
            setState({
              status: 'in_progress',
              data: null,
              error: {
                code: 'in_progress',
                message: prediction.message || 'AI 正在生成这场比赛的预测，请稍等片刻。',
                retryable: true,
                dataLimitations: [],
              },
              streaming: null,
            });
            return;
          }
          await playCachedWorldCupPredictionDraft(prediction, event, setState, requestStartedAt);
          setState({ status: prediction.status || 'success', data: prediction, error: null, streaming: null });
          return;
        }
        setState({
          status: data.data?.prediction?.status || data.status || 'failed',
          data: null,
          error: {
            code: data.error?.code || data.data?.prediction?.error?.code || 'failed',
            message: data.error?.message || data.data?.prediction?.error?.message || '比分预测暂时不可用。',
            retryable: data.error?.retryable !== false,
            dataLimitations: data.data?.prediction?.dataWarnings || data.dataLimitations || [],
          },
          streaming: null,
        });
      } catch {
        setState({
          status: 'failed',
          data: null,
          error: { code: 'network_error', message: '连不上服务，请稍后再试。', retryable: true, dataLimitations: [] },
          streaming: null,
        });
      }
    }
  };

  const buttonLabel = loading ? '正在算...' : hasData ? '重新算一下' : '猜个比分';

  if (isFinal) {
    return <WorldCupFinalScoreNotice event={event} />;
  }

  return (
    <div className="vd-wc-prediction">
      <div className="vd-wc-prediction-head">
        <div>
          <div className="vd-eyebrow">比分预测</div>
          <div className="vd-wc-prediction-sub">结合阵容、历史、风格和盘口，给出一个老球迷视角的比分判断。</div>
        </div>
        <button
          className="vd-wc-prediction-btn"
          type="button"
          onClick={requestPrediction}
          disabled={!canRequest}
          aria-busy={loading ? 'true' : 'false'}
          style={{ '--accent': color }}
        >
          {buttonLabel}
        </button>
      </div>
      {loading && state.streaming && (
        <WorldCupPredictionStreamPreview stream={state.streaming} />
      )}
      {loading && !state.streaming && (
        <div className="vd-wc-prediction-skeleton" aria-busy="true">
          <div className="vd-wc-prediction-skel-line vd-wc-prediction-skel-line-lg" />
          <div className="vd-wc-prediction-skel-line" />
          <div className="vd-wc-prediction-skel-line vd-wc-prediction-skel-line-short" />
        </div>
      )}
      {state.error && <WorldCupScorePredictionError error={state.error} status={state.status} />}
      {state.data && <WorldCupScorePredictionResult result={state.data} event={event} />}
    </div>
  );
}

function WorldCupFinalScoreNotice({ event }) {
  const [archiveState, setArchiveState] = React.useState({ status: 'loading', data: null, error: null });
  React.useEffect(() => {
    let cancelled = false;
    setArchiveState({ status: 'loading', data: null, error: null });
    fetch(`/api/world-cup/matches/${encodeURIComponent(event.id)}/prediction/archive`)
      .then(async (resp) => {
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.error?.message || body.message || `HTTP ${resp.status}`);
        return body.data?.predictionArchive || body.predictionArchive;
      })
      .then((data) => {
        if (!cancelled) setArchiveState({ status: 'success', data, error: null });
      })
      .catch((err) => {
        if (!cancelled) setArchiveState({ status: 'failed', data: null, error: err.message || '预测归档暂不可用' });
      });
    return () => { cancelled = true; };
  }, [event.id]);

  const homeLabel = displayTeamName(event.home);
  const awayLabel = displayTeamName(event.away);
  const archive = archiveState.data?.archive;
  const comparison = archiveState.data?.comparison;
  const actualScore = archiveState.data?.actualScore || worldCupActualScoreFromEvent(event);
  const hasScore = Boolean(actualScore);
  const resultKey = comparison && comparison.exactScore != null
    ? (comparison.exactScore ? 'correct' : 'wrong')
    : null;
  const resultLabel = resultKey === 'correct' ? '正确' : resultKey === 'wrong' ? '错误' : null;
  return (
    <div className="vd-wc-prediction vd-wc-prediction-final">
      <div className="vd-wc-prediction-head">
        <div>
          <div className="vd-eyebrow">比分预测</div>
          <div className="vd-wc-prediction-sub">比赛已经结束，对比 AI 赛前预测与真实比分。</div>
        </div>
        <span className="vd-wc-prediction-final-badge">终场</span>
      </div>
      {archive || hasScore ? (
        <div className="vd-wc-prediction-final-stack">
          {archive && (
            <WorldCupFinalScoreLine
              label="AI 预测"
              score={archive.predictedScore}
              homeLabel={homeLabel}
              awayLabel={awayLabel}
              stamp={resultLabel ? { text: resultLabel, kind: resultKey } : null}
            />
          )}
          {hasScore && (
            <WorldCupFinalScoreLine
              label="真实比分"
              score={actualScore}
              homeLabel={homeLabel}
              awayLabel={awayLabel}
              highlight
            />
          )}
        </div>
      ) : (
        <div className="vd-wc-prediction-state">最终比分还没有同步完成。</div>
      )}
      {!comparison && archiveState.status === 'loading' && (
        <div className="vd-wc-prediction-state">正在读取赛前预测归档...</div>
      )}
      {!comparison && !archive && archiveState.status !== 'loading' && (
        <div className="vd-wc-prediction-state">{archiveState.error ? '暂时读不到预测归档。' : '这场比赛没有赛前预测归档。'}</div>
      )}
    </div>
  );
}

function WorldCupFinalScoreLine({ label, score, homeLabel, awayLabel, highlight = false, stamp = null }) {
  return (
    <div className={'vd-wc-prediction-final-score' + (highlight ? ' vd-wc-prediction-final-score-highlight' : '') + (stamp ? ' vd-wc-prediction-final-score-has-stamp' : '')}>
      <div className="vd-wc-prediction-final-meta">
        <span className="vd-wc-prediction-final-label">{label}</span>
      </div>
      <span className="vd-wc-prediction-team vd-wc-prediction-team-bold vd-wc-prediction-team-home">{homeLabel}</span>
      <span className="vd-wc-prediction-score">
        <span className="vd-wc-prediction-num vd-wc-prediction-num-home">{score?.homeGoals ?? '-'}</span>
        <span className="vd-wc-prediction-sep">:</span>
        <span className="vd-wc-prediction-num vd-wc-prediction-num-away">{score?.awayGoals ?? '-'}</span>
      </span>
      <span className="vd-wc-prediction-team vd-wc-prediction-team-bold vd-wc-prediction-team-away">{awayLabel}</span>
      {stamp && (
        <span className={'vd-wc-prediction-stamp ' + (stamp.kind === 'correct' ? 'vd-wc-prediction-stamp-correct' : 'vd-wc-prediction-stamp-wrong')}>
          <span className="vd-wc-prediction-stamp-text">{stamp.text}</span>
        </span>
      )}
    </div>
  );
}

function sortWorldCupLineups(lineups, detail) {
  const order = new Map([
    [detail?.homeTeam?.id, 0],
    [detail?.awayTeam?.id, 1],
  ]);
  return [...(lineups || [])]
    .filter((item) => item && Array.isArray(item.starters) && item.starters.length > 0)
    .sort((a, b) => (order.get(a.teamId) ?? 9) - (order.get(b.teamId) ?? 9));
}

function formatWorldCupMatchIntelTitle(event, lineups, recap) {
  const confirmed = (lineups || []).filter((item) => item.lineupType === 'confirmed').length;
  const projected = (lineups || []).filter((item) => item.lineupType === 'projected').length;
  const goals = recap?.goals?.length || 0;
  const topPlayers = recap?.topThreePlayers?.length || 0;
  if (event.status === 'final' && goals > 0) return `已同步 ${goals} 个进球和赛后球员表现`;
  if (event.status === 'final' && topPlayers > 0) return '已同步赛后球员表现，进球回顾同步中';
  if (event.status === 'final' && confirmed + projected > 0) return '已同步首发，赛后回顾同步中';
  if (event.status === 'final') return '赛后回顾同步中';
  if (confirmed >= 2) return '两队首发已经确认';
  if (confirmed === 1) return '一队首发已经确认';
  if (projected >= 2) return '已同步预计首发，等待公开首发';
  if (projected === 1) return '已同步一队预计首发，等待公开首发';
  return '等待公开首发';
}

function worldCupScoreFromDetail(detail) {
  const score = detail?.score;
  if (score?.home == null && score?.away == null) return null;
  return {
    home: score.home,
    away: score.away,
    homeName: worldCupDetailTeamLabel(detail?.homeTeam),
    awayName: worldCupDetailTeamLabel(detail?.awayTeam),
  };
}

function worldCupDetailTeamLabel(team, fallback = null) {
  return localizeWorldCupText(team?.displayName || team?.name || displayTeamName(fallback) || '球队');
}

function formatWorldCupPlayerSide(side, detail, event) {
  if (side === 'home') return worldCupDetailTeamLabel(detail?.homeTeam, event.home);
  if (side === 'away') return worldCupDetailTeamLabel(detail?.awayTeam, event.away);
  return '比赛球员';
}

function formatRating(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return '-';
  return num.toFixed(1);
}

function formatWorldCupMinute(event) {
  if (event?.minute == null) return '-';
  return event.addedTime ? `${event.minute}+${event.addedTime}'` : `${event.minute}'`;
}

function formatWorldCupGoalScore(score) {
  if (!score || (score.home == null && score.away == null)) return '';
  return `${score.home ?? '-'}:${score.away ?? '-'}`;
}

function formatWorldCupLineupStatus(value) {
  if (value === 'confirmed') return '确认首发';
  if (value === 'projected') return '预计首发';
  return '阵容';
}

function playerInitials(name) {
  const text = String(name || '').trim();
  if (!text) return '?';
  const parts = text.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return text.slice(0, 2).toUpperCase();
}

function worldCupActualScoreFromEvent(event) {
  const homeGoals = Number.parseInt(event.home?.score, 10);
  const awayGoals = Number.parseInt(event.away?.score, 10);
  if (!Number.isFinite(homeGoals) || !Number.isFinite(awayGoals)) return null;
  return {
    label: `${homeGoals}-${awayGoals}`,
    homeGoals,
    awayGoals,
    status: event.status,
  };
}

function formatWorldCupPredictionComparison(comparison) {
  if (!comparison) return '';
  if (comparison.outcomeMatched || comparison.exactScore) return '正确';
  return '错误';
}

async function readWorldCupPredictionStream(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf('\n\n');
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const parsed = parseWorldCupSseBlock(block);
      if (parsed) onEvent(parsed);
      boundary = buffer.indexOf('\n\n');
    }
  }
  if (buffer.trim()) {
    const parsed = parseWorldCupSseBlock(buffer);
    if (parsed) onEvent(parsed);
  }
}

function parseWorldCupSseBlock(block) {
  const lines = String(block || '').split(/\r?\n/);
  let event = 'message';
  const dataLines = [];
  lines.forEach((line) => {
    if (line.startsWith('event:')) event = line.slice(6).trim();
    if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart());
  });
  if (dataLines.length === 0) return null;
  try {
    return { event, data: JSON.parse(dataLines.join('\n')) };
  } catch {
    return null;
  }
}

const WORLD_CUP_CACHED_DRAFT_MIN_MS = 2000;
const WORLD_CUP_CACHED_DRAFT_THINK_MS = 320;

async function playCachedWorldCupPredictionDraft(prediction, event, setState, requestStartedAt = Date.now()) {
  const replayStartedAt = Date.now();
  const elapsedBeforeReplay = Math.max(0, replayStartedAt - requestStartedAt);
  const replayDuration = Math.max(900, WORLD_CUP_CACHED_DRAFT_MIN_MS - elapsedBeforeReplay);
  const thinkingDuration = Math.min(WORLD_CUP_CACHED_DRAFT_THINK_MS, Math.max(180, Math.floor(replayDuration * 0.25)));
  const draft = buildCachedWorldCupPredictionDraft(prediction, event);
  const chunks = chunkWorldCupPredictionDraft(draft);
  setState((prev) => ({
    ...prev,
    status: 'loading',
    data: null,
    error: null,
    streaming: { content: '', status: 'thinking' },
  }));
  await waitWorldCupPredictionDraft(thinkingDuration);
  const chunkDelay = Math.max(24, Math.floor((replayDuration - thinkingDuration) / Math.max(chunks.length, 1)));
  for (const chunk of chunks) {
    await waitWorldCupPredictionDraft(chunkDelay);
    setState((prev) => ({
      ...prev,
      status: 'loading',
      streaming: {
        ...(prev.streaming || {}),
        status: 'answering',
        content: `${prev.streaming?.content || ''}${chunk}`,
      },
    }));
  }
  const remaining = replayDuration - (Date.now() - replayStartedAt);
  if (remaining > 0) await waitWorldCupPredictionDraft(remaining);
}

function buildCachedWorldCupPredictionDraft(prediction, event) {
  const homeLabel = displayTeamName(event.home);
  const awayLabel = displayTeamName(event.away);
  const primary = prediction.primaryScore || prediction.primaryScoreline;
  const baseline = prediction.baselineModel || {};
  const expected = baseline.expectedGoals || prediction.expectedGoals;
  const lines = [
    `先看 ${homeLabel} vs ${awayLabel}。`,
    '我会把赔率方向、预测市场热度和球队信息放在一起重新过一遍。',
  ];
  if (expected?.home !== undefined && expected?.away !== undefined) {
    lines.push(`预估进球：${homeLabel} ${expected.home}，${awayLabel} ${expected.away}。`);
  }
  if (prediction.bookmakerView?.summary) {
    lines.push(`赔率信号：${localizeWorldCupText(prediction.bookmakerView.summary)}`);
  }
  if (prediction.polymarketView?.summary) {
    lines.push(`预测市场：${localizeWorldCupText(prediction.polymarketView.summary)}`);
  }
  if (prediction.headline) {
    lines.push(localizeWorldCupText(prediction.headline));
  }
  if (primary) {
    const label = primary.label || `${primary.homeGoals ?? '-'}-${primary.awayGoals ?? '-'}`;
    lines.push(`综合比分倾向：${label}。`);
  }
  if (prediction.reasoning?.length) {
    lines.push('关键理由：');
    prediction.reasoning.slice(0, 3).forEach((item) => {
      lines.push(`- ${localizeWorldCupText(item)}`);
    });
  }
  if (prediction.commonScript?.score || prediction.upsetScript?.score) {
    lines.push('再拆两个剧本：');
    if (prediction.commonScript?.score) {
      lines.push(`常见剧本 ${prediction.commonScript.score}${prediction.commonScript.summary ? `：${localizeWorldCupText(prediction.commonScript.summary)}` : '。'}`);
    }
    if (prediction.upsetScript?.score) {
      lines.push(`反方向剧本 ${prediction.upsetScript.score}${prediction.upsetScript.summary ? `：${localizeWorldCupText(prediction.upsetScript.summary)}` : '。'}`);
    }
  }
  return lines.filter(Boolean).join('\n');
}

function chunkWorldCupPredictionDraft(text) {
  const source = String(text || '正在整合赔率、球队状态和预测市场信号。');
  const chunks = [];
  const chunkSize = Math.max(12, Math.ceil(source.length / 22));
  let cursor = 0;
  while (cursor < source.length) {
    const next = Math.min(source.length, cursor + chunkSize);
    chunks.push(source.slice(cursor, next));
    cursor = next;
  }
  return chunks.length ? chunks : [source];
}

function waitWorldCupPredictionDraft(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function WorldCupPredictionStreamPreview({ stream }) {
  const hasContent = Boolean(stream.content);
  const rawThinking = stream.thinking || '';
  // Show the latest thinking sentence so the user sees the AI is "actually thinking".
  const thinkingSnippet = rawThinking
    .replace(/\n+/g, ' ')
    .trim()
    .split(/(?<=[。；.!?])/)
    .filter((s) => s.trim())
    .slice(-2)
    .join('')
    .trim();
  const statusText = stream.status === 'fallback'
    ? 'AI 输出未通过校验，正在回退基线...'
    : hasContent ? '正在生成回答...' : 'AI 正在思考中...';
  return (
    <div className="vd-wc-prediction-stream" aria-busy="true">
      <div className="vd-wc-prediction-state">{statusText}</div>
      {thinkingSnippet && !hasContent && (
        <div className="vd-wc-prediction-stream-card">
          <div className="vd-eyebrow">AI 思路</div>
          <pre>{thinkingSnippet}</pre>
        </div>
      )}
      {hasContent && (
        <div className="vd-wc-prediction-stream-card">
          <div className="vd-eyebrow">回答草稿</div>
          <pre>{stream.content}</pre>
        </div>
      )}
      {stream.error && <div className="vd-wc-prediction-state">{localizeWorldCupText(stream.error)}</div>}
    </div>
  );
}

function WorldCupScorePredictionError({ error, status }) {
  const title = {
    not_configured: '预测服务还没配置',
    data_insufficient: '数据还不够',
    in_progress: '正在算',
    rate_limited: '算得太快了，稍后再试',
    failed: '预测没算出来',
  }[status] || '预测暂不可用';
  return (
    <div className="vd-wc-prediction-error">
      <div className="vd-wc-prediction-error-title">{title}</div>
      <p>{formatWorldCupAIErrorMessage(error)}</p>
      {error.dataLimitations && error.dataLimitations.length > 0 && (
        <ul>
          {error.dataLimitations.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}
        </ul>
      )}
    </div>
  );
}

function WorldCupScorePredictionResult({ result, event }) {
  if (result.status === 'data_insufficient') {
    return (
      <div className="vd-wc-prediction-error">
        <div className="vd-wc-prediction-error-title">数据还不够</div>
        <p>这场比赛的赔率或球队信息还没补全，我们先不瞎猜。</p>
        {result.dataWarnings?.length > 0 && (
          <ul>{result.dataWarnings.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}</ul>
        )}
      </div>
    );
  }
  if (result.primaryScoreline) {
    return <WorldCupModelPredictionResult prediction={result} event={event} />;
  }
  const analysis = result.analysis || {};
  const matrix = event.analysis?.poissonMatrix;
  const divergence = computeWorldCupDivergence(analysis, event);
  const [hStr, aStr] = (analysis.pick || '0-0').split('-');
  const hScore = Number.parseInt(hStr, 10);
  const aScore = Number.parseInt(aStr, 10);
  const awayLabel = displayTeamName(event.away);
  const homeLabel = displayTeamName(event.home);
  const h2hOutcomes = event.odds?.primaryMarket?.outcomes || [];
  const h2hHome = h2hOutcomes.find((o) => o.outcomeKey === 'home');
  const h2hDraw = h2hOutcomes.find((o) => o.outcomeKey === 'draw');
  const h2hAway = h2hOutcomes.find((o) => o.outcomeKey === 'away');
  const altAnchor = getWorldCupAlternativeAnchor(analysis, matrix);
  return (
    <div className="vd-wc-prediction-result">
      <div className="vd-wc-prediction-cache">
        AI 预测完成
      </div>
      {divergence && (
        <div className="vd-wc-prediction-divergence">
          <strong>⚠ 这次预测和赔率走势不太一致</strong>
          <p>{divergence.reason}</p>
        </div>
      )}
      <div className="vd-wc-prediction-pick">
        <div className="vd-wc-prediction-team">{awayLabel}</div>
        <div className="vd-wc-prediction-score">
          <span className="vd-wc-prediction-num vd-wc-prediction-num-away">{Number.isFinite(aScore) ? aScore : '-'}</span>
          <span className="vd-wc-prediction-sep">:</span>
          <span className="vd-wc-prediction-num vd-wc-prediction-num-home">{Number.isFinite(hScore) ? hScore : '-'}</span>
        </div>
        <div className="vd-wc-prediction-team">{homeLabel}</div>
        <div className={'vd-wc-prediction-tag vd-wc-prediction-tag-' + (analysis.pickType || 'favorite')}>
          {formatWorldCupPickTag(analysis.pickType, h2hHome, h2hAway)}
        </div>
      </div>
      {matrix?.available && (
        <div className="vd-wc-prediction-baseline">
          <div className="vd-eyebrow">为什么这么猜</div>
          <ul>
            {matrix.source === 'spread_and_total' ? (
              <>
                <li>按盘口看：让球 {matrix.spreadPoint > 0 ? '+' : ''}{matrix.spreadPoint} · 大小球 {matrix.totalPoint}</li>
                <li>预估进球：主队 {matrix.lambdaHome} 个 / 客队 {matrix.lambdaAway} 个</li>
                <li>{analysis.pick} 的概率大约 {((matrix.matrix?.[analysis.pick] || 0) * 100).toFixed(1)}%</li>
              </>
            ) : (
              <>
                <li>这场比赛没有让球/大小球盘口，只能按胜负赔率反推进球</li>
                <li>预估进球：主队 {matrix.lambdaHome} 个 / 客队 {matrix.lambdaAway} 个</li>
                <li>参考价值有限，谨慎看待</li>
              </>
            )}
          </ul>
        </div>
      )}
      <div className="vd-wc-prediction-reasoning">
        <div className="vd-eyebrow">为什么不是别的比分{altAnchor ? `，比如 ${altAnchor}` : ''}</div>
        <p>{analysis.reasoning}</p>
      </div>
      <div className="vd-wc-prediction-alts">
        <div className="vd-eyebrow">另外两种可能</div>
        <div className="vd-wc-prediction-alt">
          <span className="vd-wc-prediction-alt-label">最可能剧本</span>
          <span className="vd-wc-prediction-alt-score">{analysis.commonScript?.score}</span>
          <span className="vd-wc-prediction-alt-prob">概率 {((analysis.commonScript?.poissonProb || 0) * 100).toFixed(1)}%</span>
        </div>
        <div className="vd-wc-prediction-alt">
          <span className="vd-wc-prediction-alt-label">爆冷剧本</span>
          <span className="vd-wc-prediction-alt-score">{analysis.upsetScript?.score}</span>
          <span className="vd-wc-prediction-alt-prob">概率 {((analysis.upsetScript?.poissonProb || 0) * 100).toFixed(1)}%</span>
        </div>
      </div>
      {(h2hHome || h2hDraw || h2hAway) && (
        <div className="vd-wc-prediction-market">
          <div className="vd-eyebrow">赔率怎么看</div>
          <div className="vd-wc-prediction-market-row">
            <span className="vd-wc-prediction-market-team">{homeLabel}</span>
            <strong className="vd-wc-prediction-market-pct">{formatH2hPercent(h2hHome)}%</strong>
            <span className="vd-wc-prediction-market-draw">平 {formatH2hPercent(h2hDraw)}%</span>
            <strong className="vd-wc-prediction-market-pct">{formatH2hPercent(h2hAway)}%</strong>
            <span className="vd-wc-prediction-market-team">{awayLabel}</span>
          </div>
          {event.odds?.sourceSummary && formatWorldCupOddsSourceMeta(
            event.odds.sourceSummary.bookmakerCount || event.odds.primaryMarket?.bookmakerCount,
            event.odds.primaryMarket?.disagreement,
          ) && (
            <div className="vd-wc-prediction-market-meta">
              {formatWorldCupOddsSourceMeta(
                event.odds.sourceSummary.bookmakerCount || event.odds.primaryMarket?.bookmakerCount,
                event.odds.primaryMarket?.disagreement,
              )}
            </div>
          )}
        </div>
      )}
      {analysis.dataLimitations && analysis.dataLimitations.length > 0 && (
        <div className="vd-wc-prediction-limitations">
          <span className="vd-wc-prediction-limitations-label">数据说明</span>
          <ul>
            {analysis.dataLimitations.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}
          </ul>
        </div>
      )}
      <div className="vd-wc-prediction-responsible">{analysis.responsibleUseText}</div>
    </div>
  );
}

const SQUAD_POSITION_LABELS = {
  GK: '门将',
  DF: '后卫',
  MF: '中场',
  FW: '前锋',
  Unknown: '其他',
};

function _formatPositionGroups(groups, counts) {
  if (!groups) return null;
  return Object.entries(groups).map(([pos, names]) => {
    const label = SQUAD_POSITION_LABELS[pos] || pos;
    const count = counts?.[pos] ?? names.length;
    const displayNames = names.slice(0, 5).join('、');
    return `${label}（${count}）：${displayNames}${names.length > 5 ? '…' : ''}`;
  });
}

function WorldCupPredictionTeamFundamentals({ modelInputs, homeLabel, awayLabel }) {
  const profiles = (modelInputs || {}).teamProfiles || {};
  const squads = (modelInputs || {}).squadSummary || {};
  const hasData = profiles.home?.status === 'available' || profiles.away?.status === 'available'
    || squads.home?.playerCount > 0 || squads.away?.playerCount > 0;
  if (!hasData) return null;
  const sides = [
    { key: 'home', label: homeLabel },
    { key: 'away', label: awayLabel },
  ];
  return (
    <div className="vd-wc-prediction-fundamentals">
      <div className="vd-eyebrow">AI 参考的球队基本面</div>
      <div className="vd-wc-prediction-fundamentals-grid">
        {sides.map(({ key, label }) => {
          const profile = profiles[key] || {};
          const squad = squads[key] || {};
          const history = profile.worldCupHistory || {};
          const rankText = profile.fifaRank ? `FIFA 第 ${profile.fifaRank} 名` : '暂无排名';
          const historyText = history.bestFinish
            ? `世界杯 ${history.bestFinish}${history.appearances ? `（${history.appearances} 次参赛）` : ''}`
            : '暂无世界杯历史';
          const positionLines = _formatPositionGroups(squad.positionGroups, squad.positionCounts);
          const styles = (profile.styleTags || []).slice(0, 3).join('、') || null;
          const injuries = (profile.injuries || []).slice(0, 2).join('、') || null;
          return (
            <div key={key} className="vd-wc-prediction-fundamentals-card">
              <div className="vd-wc-prediction-fundamentals-team">{label}</div>
              <ul className="vd-wc-prediction-clean-list">
                <li>{rankText}</li>
                <li>{historyText}</li>
                {squad.playerCount > 0 && (
                  <li>
                    大名单 {squad.playerCount} 人
                    {squad.averageAge ? ` · 平均年龄 ${squad.averageAge}` : ''}
                  </li>
                )}
                {positionLines?.map((line) => <li key={line}>{line}</li>)}
                {styles && <li>风格：{styles}</li>}
                {injuries && <li>伤停：{injuries}</li>}
              </ul>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function WorldCupModelPredictionResult({ prediction, event }) {
  const primary = prediction.primaryScore || prediction.primaryScoreline;
  const baseline = prediction.baselineModel || {};
  const baselinePrimary = baseline.primaryScoreline || prediction.primaryScoreline;
  const pickType = prediction.pickType || 'favorite';
  const awayLabel = displayTeamName(event.away);
  const homeLabel = displayTeamName(event.home);
  return (
    <div className="vd-wc-prediction-result">
      <div className="vd-wc-prediction-cache">
        {formatWorldCupAIStatus(prediction.aiStatus)}
      </div>
      {prediction.headline && (
        <div className="vd-wc-odds-summary">
          {localizeWorldCupText(prediction.headline)}
        </div>
      )}
      {primary && (
      <div className="vd-wc-prediction-pick">
        <div className="vd-wc-prediction-team">{homeLabel}</div>
        <div className="vd-wc-prediction-score">
          <span className="vd-wc-prediction-num vd-wc-prediction-num-home">{primary.homeGoals}</span>
          <span className="vd-wc-prediction-sep">:</span>
          <span className="vd-wc-prediction-num vd-wc-prediction-num-away">{primary.awayGoals}</span>
        </div>
        <div className="vd-wc-prediction-team">{awayLabel}</div>
        <div className={'vd-wc-prediction-tag vd-wc-prediction-tag-' + pickType}>
          {primary.source === 'deterministic_baseline' ? '按赔率推算' : '综合判断'}
        </div>
      </div>
      )}
      {prediction.reasoning?.length > 0 && (
        <div className="vd-wc-prediction-reasoning">
          <div className="vd-eyebrow">为什么这么猜 {primary?.label}</div>
          <ul className="vd-wc-prediction-clean-list">
            {prediction.reasoning.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}
          </ul>
        </div>
      )}
      <WorldCupPredictionTeamFundamentals modelInputs={prediction.modelInputs} homeLabel={homeLabel} awayLabel={awayLabel} />
      <div className="vd-wc-prediction-baseline">
        <div className="vd-eyebrow">怎么算出来的</div>
        <ul>
          <li>最可能比分 {baselinePrimary?.label || '-'} · 概率 {formatPercent(baselinePrimary?.probability)}</li>
          <li>预估进球：主队 {baseline.expectedGoals?.home ?? prediction.expectedGoals?.home} 个 / 客队 {baseline.expectedGoals?.away ?? prediction.expectedGoals?.away} 个</li>
          <li>胜负概率：主胜 {formatPercent(prediction.probabilities?.homeWin)} · 平 {formatPercent(prediction.probabilities?.draw)} · 客胜 {formatPercent(prediction.probabilities?.awayWin)}</li>
          <li>大小球：{prediction.totalGoalsLean?.lean === 'over_2_5' ? '倾向大球' : '倾向小球'} · 和赔率方向一致性 {formatMarketAgreement(prediction.marketAgreement?.level)}</li>
        </ul>
      </div>
      {prediction.upsetWatch && (
        <div className="vd-wc-prediction-divergence">
          <strong>冷门关注</strong>
          <p>{prediction.upsetWatch.scoreline?.label} 也进入了备选：{prediction.upsetWatch.basis}</p>
        </div>
      )}
      {prediction.riskNotes?.length > 0 && (
        <div className="vd-wc-prediction-limitations">
          <span className="vd-wc-prediction-limitations-label">风险提示</span>
          <ul>{prediction.riskNotes.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}</ul>
        </div>
      )}
      {prediction.dataNotes?.length > 0 && (
        <div className="vd-wc-prediction-limitations">
          <span className="vd-wc-prediction-limitations-label">AI 数据说明</span>
          <ul>{prediction.dataNotes.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}</ul>
        </div>
      )}
      {prediction.dataWarnings?.length > 0 && (
        <div className="vd-wc-prediction-limitations">
          <span className="vd-wc-prediction-limitations-label">数据说明</span>
          <ul>{prediction.dataWarnings.map((item) => <li key={item}>{localizeWorldCupText(item)}</li>)}</ul>
        </div>
      )}
      <div className="vd-wc-prediction-responsible">{prediction.responsibleUseText || '这只是根据赔率和数据的推算，不是投注建议。'}</div>
    </div>
  );
}

function formatMarketAgreement(level) {
  return {
    aligned: '接近',
    moderate_difference: '有差异',
    model_disagreement: '分歧较大',
    available: '可用',
    unavailable: '不可用',
  }[level] || '未知';
}

function formatWorldCupAIStatus(status) {
  return {
    ready: '综合判断',
    not_configured: '按赔率推算',
    unavailable: '按赔率推算',
    unsafe: '按赔率推算',
    not_requested: '尚未生成',
  }[status] || '比分预测';
}

function formatPolymarketStatus(status) {
  return {
    separate_signal_available: '有参考数据',
    unmapped_candidates: '有候选但未确认',
    no_mapped_markets: '暂无相关市场',
    not_evaluated: '未评估',
    unavailable: '不可用',
  }[status] || '暂无相关市场';
}

function formatH2hPercent(outcome) {
  if (!outcome) return 0;
  const prob = outcome.medianNoVigProbability || outcome.marginAdjustedProbability || 0;
  return Math.round(prob * 100);
}

function formatWorldCupPickTag(pickType, h2hHome, h2hAway) {
  if (pickType === 'draw') return '↑ 平局';
  if (pickType === 'upset') {
    const homeP = h2hHome?.medianNoVigProbability || 0;
    const awayP = h2hAway?.medianNoVigProbability || 0;
    return homeP >= awayP ? '↑ 客队爆冷' : '↑ 主队爆冷';
  }
  const homeP = h2hHome?.medianNoVigProbability || 0;
  const awayP = h2hAway?.medianNoVigProbability || 0;
  return homeP >= awayP ? '↑ 主队小胜' : '↑ 客队小胜';
}

function getWorldCupAlternativeAnchor(analysis, matrix) {
  if (!matrix?.matrix || !analysis?.pick) return null;
  const sorted = Object.entries(matrix.matrix)
    .filter(([score]) => score !== analysis.pick)
    .sort((a, b) => b[1] - a[1]);
  return sorted[0]?.[0] || null;
}

function computeWorldCupDivergence(analysis, event) {
  if (!event.odds?.primaryMarket?.outcomes || !analysis?.pick) return null;
  const outcomes = event.odds.primaryMarket.outcomes;
  const homeP = outcomes.find((o) => o.outcomeKey === 'home')?.medianNoVigProbability || 0;
  const awayP = outcomes.find((o) => o.outcomeKey === 'away')?.medianNoVigProbability || 0;
  const drawP = outcomes.find((o) => o.outcomeKey === 'draw')?.medianNoVigProbability || 0;
  const favoriteP = Math.max(homeP, awayP, drawP);
  if (favoriteP <= 0) return null;
  const favoriteKey = favoriteP === homeP ? 'home' : favoriteP === awayP ? 'away' : 'draw';
  const [hStr, aStr] = analysis.pick.split('-');
  const hScore = Number.parseInt(hStr, 10);
  const aScore = Number.parseInt(aStr, 10);
  if (!Number.isFinite(hScore) || !Number.isFinite(aScore)) return null;
  let agrees = false;
  if (analysis.pickType === 'favorite') {
    if (favoriteKey === 'home' && hScore > aScore) agrees = true;
    if (favoriteKey === 'away' && aScore > hScore) agrees = true;
    if (favoriteKey === 'draw' && hScore === aScore) agrees = true;
  } else if (analysis.pickType === 'draw') {
    if (hScore === aScore) agrees = true;
  } else if (analysis.pickType === 'upset') {
    if (favoriteKey === 'home' && aScore > hScore) agrees = true;
    if (favoriteKey === 'away' && hScore > aScore) agrees = true;
  }
  if (agrees) return null;
  const matrix = event.analysis?.poissonMatrix?.matrix;
  const aiPickProb = matrix?.[analysis.pick] || 0;
  if ((favoriteP - aiPickProb) < 0.15) return null;
  const favName = favoriteKey === 'home'
    ? displayTeamName(event.home)
    : favoriteKey === 'away' ? displayTeamName(event.away) : '平局';
  const favPct = Math.round(favoriteP * 100);
  const pickDesc = analysis.pickType === 'draw'
    ? `${analysis.pick} 平局`
    : analysis.pickType === 'upset' ? `${analysis.pick} 爆冷` : `${analysis.pick}`;
  const reason = analysis.reasoning ? `我们的理由: ${analysis.reasoning}` : '';
  return {
    favoriteKey,
    favoriteProb: favoriteP,
    aiPickProb,
    reason: `市场把 ${favName} 看成 ${favPct}% 热门, 但我们这次判 ${pickDesc}。${reason}`,
  };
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
          <div className="vd-dp-team-name">
            {displayTeamName(event.away)}
            {displayTeamAbbreviation(event.away) && (
              <span className="vd-dp-team-code">{displayTeamAbbreviation(event.away)}</span>
            )}
          </div>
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
          <div className="vd-dp-team-name">
            {displayTeamName(event.home)}
            {displayTeamAbbreviation(event.home) && (
              <span className="vd-dp-team-code">{displayTeamAbbreviation(event.home)}</span>
            )}
          </div>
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
            <span className="vd-dp-matchup-lines-name">{displayTeamCode(event.away.code) || '客'}</span>
            <div className="vd-dp-matchup-lines-cells">
              {padLines(awayLines).map((v, i) => (
                <span key={i} className={v === undefined ? 'vd-dp-matchup-lines-empty' : undefined}>
                  {v ?? ''}
                </span>
              ))}
            </div>
          </div>
          <div className="vd-dp-matchup-lines-row">
            <span className="vd-dp-matchup-lines-name">{displayTeamCode(event.home.code) || '主'}</span>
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
const COUNTRY_CODE_ZH = {
  MEX: '墨西哥', RSA: '南非', BRA: '巴西', ARG: '阿根廷', FRA: '法国',
  CPV: '佛得角', CUW: '库拉索',
  GER: '德国', ESP: '西班牙', ENG: '英格兰', POR: '葡萄牙', NED: '荷兰',
  BEL: '比利时', CRO: '克罗地亚', JPN: '日本', KOR: '韩国', AUS: '澳大利亚',
  USA: '美国', CAN: '加拿大', MRC: '摩洛哥', MAR: '摩洛哥', SEN: '塞内加尔',
  GHA: '加纳', CMR: '喀麦隆', TUN: '突尼斯', ECU: '厄瓜多尔', URU: '乌拉圭',
  COL: '哥伦比亚', PER: '秘鲁', CHI: '智利', POL: '波兰', DEN: '丹麦',
  SUI: '瑞士', SRB: '塞尔维亚', WAL: '威尔士', IRN: '伊朗', SAU: '沙特',
  QAT: '卡塔尔', CRC: '哥斯达黎加', PAN: '巴拿马', PAR: '巴拉圭', BOL: '玻利维亚',
  CHN: '中国', NGA: '尼日利亚', ALG: '阿尔及利亚', EGY: '埃及', CIV: '科特迪瓦',
  ITA: '意大利', SWE: '瑞典', NOR: '挪威',   CZE: '捷克', CZECH: '捷克',
  AUT: '奥地利', SCO: '苏格兰', IRL: '爱尔兰', NZL: '新西兰',
  BIH: '波黑', HAI: '海地', TUR: '土耳其', HON: '洪都拉斯',
  UKR: '乌克兰', NIR: '北爱尔兰', SVK: '斯洛伐克', ROU: '罗马尼亚',
  NIR2: '北爱尔兰',
};

// Map English full country/team names to Chinese.
const COUNTRY_NAME_ZH = {
  'United States': '美国', USA: '美国',
  'South Korea': '韩国', Korea: '韩国',
  'Bosnia-Herzegovina': '波黑', 'Bosnia and Herzegovina': '波黑',
  'Czechia': '捷克', 'Czech Republic': '捷克',
  'Türkiye': '土耳其', Turkey: '土耳其',
  'South Africa': '南非',
  'Haiti': '海地', 'Scotland': '苏格兰', 'Switzerland': '瑞士',
  'Morocco': '摩洛哥', 'Brazil': '巴西', 'Canada': '加拿大',
  'Australia': '澳大利亚', 'Qatar': '卡塔尔', 'Paraguay': '巴拉圭',
  'Mexico': '墨西哥', 'England': '英格兰', 'France': '法国',
  'Germany': '德国', 'Spain': '西班牙', 'Portugal': '葡萄牙',
  'Netherlands': '荷兰', 'Belgium': '比利时', 'Croatia': '克罗地亚',
  'Japan': '日本', 'Argentina': '阿根廷', 'Uruguay': '乌拉圭',
  'Colombia': '哥伦比亚', 'Peru': '秘鲁', 'Chile': '智利',
  'Poland': '波兰', 'Denmark': '丹麦', 'Sweden': '瑞典',
  'Norway': '挪威', 'Italy': '意大利', 'Austria': '奥地利',
  'Ireland': '爱尔兰', 'Wales': '威尔士', 'Iran': '伊朗',
  'Saudi Arabia': '沙特', 'Egypt': '埃及', 'Nigeria': '尼日利亚',
  'Algeria': '阿尔及利亚', 'Cameroon': '喀麦隆', 'Ghana': '加纳',
  'Senegal': '塞内加尔', 'Tunisia': '突尼斯', 'Ecuador': '厄瓜多尔',
  'Costa Rica': '哥斯达黎加', 'Panama': '巴拿马', 'Bolivia': '玻利维亚',
  'Honduras': '洪都拉斯', 'Ukraine': '乌克兰',
  'New Zealand': '新西兰', 'China': '中国', 'China PR': '中国',
  'Ivory Coast': '科特迪瓦', "Côte d'Ivoire": '科特迪瓦',
  'Cape Verde': '佛得角', 'Cabo Verde': '佛得角',
  Curaçao: '库拉索', Curacao: '库拉索',
};

function TeamLogo({ team, className, color }) {
  const label = displayTeamName(team);
  const code = team?.code || '';
  const fallback = team?.flag || COUNTRY_CODE_ZH[code] || COUNTRY_CODE_ZH[code.toUpperCase()] || code || '待定';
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
  'Czech Republic': '捷克',
  Czechia: '捷克',
  Dodgers: '道奇',
  Japan: '日本',
  'Korea Republic': '韩国',
  'South Korea': '韩国',
  Korea: '韩国',
  Mexico: '墨西哥',
  Mets: '大都会',
  Morocco: '摩洛哥',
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
  if (!team) return '待定';
  const code = team.code || '';
  const name = team.name || '';
  // Try in order: explicit Chinese name → country code → country full name → raw name
  const candidates = [
    name,
    COUNTRY_CODE_ZH[code],
    COUNTRY_CODE_ZH[code.toUpperCase()],
    COUNTRY_NAME_ZH[name],
    COUNTRY_NAME_ZH[code],
    code,
  ].filter(Boolean);
  for (const c of candidates) {
    if (TEAM_NAME_ZH[c]) return TEAM_NAME_ZH[c];
    if (COUNTRY_NAME_ZH[c]) return COUNTRY_NAME_ZH[c];
    if (COUNTRY_CODE_ZH[c]) return COUNTRY_CODE_ZH[c];
  }
  return candidates[0] || '待定';
}

function displayTeamAbbreviation(team) {
  if (!team) return '';
  const code = (team.code || '').toUpperCase();
  if (!code) return '';
  // Only show 3-letter FIFA-style codes
  if (/^[A-Z]{2,4}$/.test(code)) return code;
  return '';
}
function displayTeamCity(team) {
  if (!team?.city) return '';
  return CITY_NAME_ZH[team.city]
    || COUNTRY_NAME_ZH[team.city]
    || TEAM_NAME_ZH[team.city]
    || COUNTRY_CODE_ZH[team.city]
    || team.city;
}
function displayTeamLabel(team) {
  // For country sports (soccer/wc), "city" is the country — don't surface a duplicate.
  if (team?.sport === 'wc' || team?.sport === 'soccer') {
    return displayTeamName(team);
  }
  return displayTeamCity(team) || displayTeamName(team);
}
function displayTeamCode(code) {
  if (!code) return '';
  return COUNTRY_CODE_ZH[code] || COUNTRY_CODE_ZH[code.toUpperCase()] || code;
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
  const parts = [];
  const isCountry = team?.sport === 'wc' || team?.sport === 'soccer';
  if (!isCountry) {
    const city = displayTeamCity(team);
    if (city) parts.push(city);
  }
  if (team?.record) {
    parts.push(formatRecord(team.record, team.sport));
  }
  if (team?.rank) {
    parts.push(`第 ${team.rank} 种子`);
  }
  return parts.join(' · ');
}

function formatRecord(record, sport) {
  if (record == null) return '';
  const parts = String(record).split('-');
  if (sport === 'wc' || sport === 'soccer' || parts.length === 3) {
    const [w, d, l] = parts;
    return `${w}胜${d}平${l}负`;
  }
  if (parts.length === 2) {
    const [w, l] = parts;
    return `${w}胜${l}负`;
  }
  return record;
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
  const oddsQuota = formatOddsApiQuota(scheduleData?.sources?.wcOddsApi);
  if (oddsQuota) bits.push(oddsQuota);
  if (stale > 0) bits.push(`${stale} 个缓存数据`);
  if (failed > 0) bits.push(`${failed} 个失败`);
  bits.push(formatTime(scheduleData.generatedAt));
  return { primary, secondary: bits.join(' · ') };
}
function formatOddsApiQuota(source) {
  const quota = source?.quota;
  if (!quota) return '';
  const pieces = [];
  if (quota.remaining != null) pieces.push(`剩余 ${quota.remaining}`);
  const usableKeys = oddsApiUsableKeyCount(source);
  if (usableKeys != null) pieces.push(`可用 key ${usableKeys}`);
  return pieces.length ? `Odds API ${pieces.join(' / ')}` : '';
}
function oddsApiUsableKeyCount(source) {
  const total = Number(source?.credentialCount);
  if (!Number.isFinite(total) || total <= 0) return null;
  const failedIndexes = new Set(
    (source?.credentialFailures || [])
      .map((item) => Number(item?.credentialIndex))
      .filter((value) => Number.isFinite(value)),
  );
  return Math.max(0, total - failedIndexes.size);
}
function displayWorldCupOutcome(event, outcome, market = null) {
  const key = outcome?.outcomeKey;
  if (market?.marketType === 'handicap' && (key === 'home' || key === 'away')) {
    const team = key === 'home'
      ? displayTeamName(event.home || event.homeTeam)
      : displayTeamName(event.away || event.awayTeam);
    return outcome?.point != null ? `${team} ${formatSignedNumber(outcome.point)}` : team;
  }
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
  Object.entries(COUNTRY_NAME_ZH).forEach(([from, to]) => {
    if (from) text = text.replaceAll(from, to);
  });
  text = text.replace(/Over\s+(\d+\.?\d*)\s*goals?/gi, '大$1球');
  text = text.replace(/Under\s+(\d+\.?\d*)\s*goals?/gi, '小$1球');
  text = text.replace(/Over\s+(\d+\.?\d*)/g, '大$1');
  text = text.replace(/Under\s+(\d+\.?\d*)/g, '小$1');
  [
    ['Market probability', '各家综合概率'],
    ['FIFA ranking', 'FIFA 排名'],
    ['World Cup history', '世界杯历史'],
    ['Context limit', '背景数据有限'],
    ['Draw risk', '平局风险'],
    ['Data quality', '数据提示'],
    ['bookmaker margin', '平台利润'],
    ['Bookmakers mostly agree, but the price range is visible.', '多数平台看法一致，但赔率有价差。'],
    ['Bookmakers are closely aligned on this market.', '各平台在这个盘口上看法接近。'],
    ['Only one bookmaker is available, so there is no real cross-book consensus yet.', '只有一个平台有数据，还不能算共识。'],
    ['Most books are aligned around', '多数平台集中在'],
    ['Lines range from', '盘口范围'],
    ['compare prices only after noting the line.', '比较赔率前先看清盘口。'],
    ['movement', '变动'],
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
function americanToDecimal(value) {
  const num = Number(value);
  if (Number.isNaN(num) || num === 0) return null;
  if (num > 0) return 1 + num / 100;
  return 1 + 100 / Math.abs(num);
}
function formatDecimalOdds(value) {
  const dec = americanToDecimal(value);
  if (dec == null) return '-';
  return dec.toFixed(2);
}
function formatConsensusOdds(outcome) {
  const primary = outcome.medianAmericanOdds ?? outcome.americanOdds;
  const best = outcome.bestAmericanOdds;
  const worst = outcome.worstAmericanOdds;
  if (best != null && worst != null && best !== worst) {
    const decW = americanToDecimal(worst);
    const decB = americanToDecimal(best);
    if (decW != null && decB != null) {
      return `${formatDecimalOdds(worst)} ~ ${formatDecimalOdds(best)}`;
    }
  }
  return formatDecimalOdds(primary);
}
function formatProbabilityRange(value) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return '-';
  return `${(Number(value) * 100).toFixed(1)}%`;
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
  if (type === 'team_to_advance') return '谁能晋级';
  if (type === 'handicap') return '让球盘';
  if (type === 'total_goals') return '总进球';
  if (type === 'draw_no_bet') return '平局退钱';
  if (type === 'both_teams_to_score') return '两边都进球';
  return localizeText(label || '盘口类型待确认');
}
function formatWorldCupMarketKey(key) {
  return {
    h2h: '赛果',
    h2h_3_way: '赛果',
    spreads: '让球盘',
    alternate_spreads: '更多让球',
    totals: '总进球',
    alternate_totals: '更多进球数',
    draw_no_bet: '平局退钱',
    btts: '两边都进球',
  }[key] || '盘口类型待确认';
}
function shouldShowMarketKeyBadge(marketType, marketKey) {
  if (!marketKey) return false;
  // 徽章只用于区分主/备盘口（让球 / 总进球的 alternate_*），
  // 其他市场类型（赛果 / 平局退款 / 双方进球）只有一种 key，徽章与标题重复。
  return marketKey.startsWith('alternate_');
}
function formatWorldCupOddsSourceMeta(bookmakerCount, disagreement) {
  const count = Number(bookmakerCount || 0);
  const countText = count > 0 ? `${count} 家平台` : '';
  const disagreementText = formatWorldCupDisagreement(disagreement);
  return [countText, disagreementText].filter(Boolean).join(' · ');
}
function formatWorldCupDisagreement(disagreement) {
  const level = disagreement?.level || 'unknown';
  if (!disagreement || level === 'unknown') return '';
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
  if (freshness.state === 'fresh') return `刚刚更新 ${formatAge(freshness.ageSeconds)}`;
  return '更新状态未知';
}
function formatAge(seconds) {
  const value = Number(seconds || 0);
  if (value < 60) return `${Math.max(0, Math.round(value))} 秒`;
  if (value < 3600) return `${Math.round(value / 60)} 分钟`;
  return `${Math.round(value / 3600)} 小时`;
}
function formatWorldCupMovement(movement) {
  const delta = Math.abs(Number(movement?.deltaProbabilityPoints || 0)).toFixed(1);
  const base = movement?.baseline === 'previous_snapshot' ? '比上次' : '比开盘';
  if (movement?.direction === 'flat') return `${base}基本持平`;
  if (movement?.direction === 'toward') return `${base}上升 ${delta}%`;
  return `${base}下降 ${delta}%`;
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
    ? `${bookmakerCount} 家平台、${marketCount || 1} 种盘口`
    : '当前可读赔率';
  if (!favorite) return `${base}；暂无明确方向。`;
  return `${base}；更看好 ${favorite}。`;
}
function formatLineSummary(summary) {
  if (!summary) return '';
  if (summary.pointRange != null && Math.abs(Number(summary.pointRange)) >= 0.001) {
    return `盘口线 ${formatSignedNumber(summary.pointMin)} 到 ${formatSignedNumber(summary.pointMax)}`;
  }
  if (summary.pointMedian != null) return `盘口线集中在 ${formatSignedNumber(summary.pointMedian)}`;
  return summary.message || '';
}
function formatWorldCupLineTitle(event, market) {
  const outcomes = market?.outcomes || [];
  const points = outcomes
    .map((outcome) => Number(outcome.point))
    .filter((point) => Number.isFinite(point));
  if (market?.marketType === 'total_goals') {
    const point = points.find((item) => item >= 0) ?? points[0];
    return point != null ? `总进球 ${formatSignedNumber(point).replace('+', '')}` : '总进球盘口';
  }
  if (market?.marketType === 'handicap') {
    const home = outcomes.find((item) => item.outcomeKey === 'home')?.point;
    const away = outcomes.find((item) => item.outcomeKey === 'away')?.point;
    if (home != null && away != null) {
      return `${displayTeamName(event.home || event.homeTeam)} ${formatSignedNumber(home)} / ${displayTeamName(event.away || event.awayTeam)} ${formatSignedNumber(away)}`;
    }
    const point = points[0];
    return point != null ? `让球 ${formatSignedNumber(point)}` : '让球盘口';
  }
  return formatWorldCupMarketKey(market?.marketKey);
}
function formatWorldCupProbabilityCaption(market) {
  if (['handicap', 'total_goals', 'draw_no_bet', 'both_teams_to_score'].includes(market?.marketType)) {
    return '打出概率';
  }
  return '赢面';
}
function formatWorldCupHandicapNote() {
  return '博彩公司为主队和客队各设一个让球数（如 −0.5 / +0.5），按"实际比分 + 让球数"判定谁赢——只有主队打出 / 客队打出两项，没有平局这一项。和常见的胜平负三项盘不同。';
}
function formatWorldCupNoticeLabel(code) {
  return {
    odds_missing: '无赔率',
    odds_stale: '赔率过期',
    odds_partial: '赔率不完整',
    odds_conflict: '赔率分歧',
    market_ambiguous: '盘口类型',
    market_limited: '盘口有限',
    source_limited: '平台有限',
    provider_quota_limited: '额度限制',
    provider_auth_error: '平台认证失败',
    provider_error: '平台异常',
    provider_empty: '平台无盘口',
    provider_not_configured: '平台未配置',
    multi_market_unmatched: '部分盘口未覆盖',
  }[code] || '数据提示';
}
function formatProfileCoverage(coverage) {
  if (coverage?.profileAvailable === false) return '资料待补全';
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
function formatWorldCupAIErrorMessage(error) {
  return {
    not_configured: '预测服务还没配置好。',
    data_insufficient: '赔率或球队履历不足，暂时算不出比分。',
    provider_error: '预测服务暂时不可用，请稍后再试。',
    rate_limited: '请求太频繁，请稍后再试。',
    invalid_provider_response: '预测结果格式异常，未展示。',
    unsafe_output: '预测结果未通过安全检查。',
    in_progress: '正在推算，请稍候。',
    network_error: '连不上服务，请稍后再试。',
  }[error?.code] || localizeWorldCupText(error?.message || '比分预测暂不可用。');
}
function translateWorldCupTerm(term) {
  return {
    'Consensus probability': '各家综合概率',
    'American odds': '赔率数字',
    'Implied probability': '赔率反映的概率',
    'Bookmaker margin': '平台利润',
    '90-minute result': '90 分钟赛果',
    Movement: '盘口变动',
    'Source disagreement': '各平台分歧',
  }[term] || term;
}
function translateWorldCupHelp(text) {
  const translations = [
    ["A cross-bookmaker view after removing each bookmaker's margin, usually shown as a median to reduce one-book noise.", '去掉各平台利润后取中位数，避免一家平台带偏结果。'],
    ['A minus number means the market favorite; a plus number means the payout is larger because the outcome is less expected.', '数字越小越被看好，正数越大说明平台觉得越难发生。'],
    ['The odds converted into a rough percentage before removing the bookmaker margin.', '赔率换算成百分比，还没去掉平台利润。'],
    ['The extra percentage built into the market; adjusted probabilities remove it so outcomes are easier to compare.', '赔率里包含的平台利润空间；去掉后更容易比较真实概率。'],
    ["Soccer's normal market for regulation time: home win, draw, or away win.", '常规时间赛果：主胜、平局、客胜。'],
    ['How the market probability changed compared with a previous local snapshot or the opening number.', '和上次更新或开盘相比，概率是涨了还是跌了。'],
    ['How far bookmakers differ after margin adjustment; a larger range means the market signal is less clean.', '去掉利润后各平台差异越大，说明看法越不一致。'],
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
