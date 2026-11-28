import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { ThemeSwitcher } from './variant-d.jsx';

const REFRESH_MS = 6000;
const TELEMETRY_REFRESH_MS = 8000;
const DRIVER_COLORS = ['#e10600', '#00d2be', '#3671c6', '#ff8700', '#229971', '#6692ff', '#b6babd', '#64c4ff', '#52e252', '#9b59b6'];

function fetchJson(url, options = {}) {
  return fetch(url, { headers: { Accept: 'application/json' }, ...options }).then(async (response) => {
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.error) throw new Error(data.message || `HTTP ${response.status}`);
    return data;
  });
}

function formatSeconds(value, suffix = 's') {
  const number = Number(value);
  if (!Number.isFinite(number)) return '—';
  return `${number.toFixed(1)}${suffix}`;
}

function formatTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function sessionLabel(session) {
  const status = session?.status === 'live' ? 'LIVE' : session?.status === 'final' ? 'REPLAY' : 'UPCOMING';
  return `${session?.meeting_name || session?.circuit_short_name || 'F1'} · ${session?.session_name || 'Race'} · ${status}`;
}

function sessionKeyOf(session) {
  return session?.session_key == null ? '' : String(session.session_key);
}

function driverLabel(driver) {
  return driver?.acronym || driver?.full_name || `#${driver?.driver_number || '—'}`;
}

function tyreClass(compound) {
  const value = String(compound || '').toLowerCase();
  if (value.includes('soft') || value === 's') return 'soft';
  if (value.includes('medium') || value === 'm') return 'medium';
  if (value.includes('hard') || value === 'h') return 'hard';
  if (value.includes('inter') || value === 'i') return 'intermediate';
  if (value.includes('wet') || value === 'w') return 'wet';
  return 'unknown';
}

function PitwallHeader() {
  return (
    <header className="pitwall-header">
      <div className="pitwall-shell pitwall-header-inner">
        <a className="pitwall-wordmark" href="/f1" aria-label="返回 F1 赛季页">
          <span className="pitwall-wordmark-mark" aria-hidden="true">F1</span>
          <span>
            <strong>PIT WALL</strong>
            <small>SPORTSBOARD / VP398 LINK</small>
          </span>
        </a>
        <nav className="pitwall-nav" aria-label="F1 页面导航">
          <a href="/f1">赛季</a>
          <a className="active" href="/f1/pitwall">Pit Wall</a>
          <ThemeSwitcher />
        </nav>
      </div>
    </header>
  );
}

function SectionHeader({ kicker, title, meta }) {
  return (
    <div className="pitwall-section-head">
      <div>
        <span className="pitwall-kicker">{kicker}</span>
        <h2>{title}</h2>
      </div>
      {meta && <span className="pitwall-section-meta">{meta}</span>}
    </div>
  );
}

function TimingTower({ rows, focusDriver, onFocus }) {
  return (
    <section className="pitwall-panel pitwall-timing-panel" aria-labelledby="timing-title">
      <SectionHeader kicker="01 / ORDER" title="Timing Tower" meta={`${rows.length} CARS`} />
      <div className="pitwall-table-wrap" role="region" aria-labelledby="timing-title" tabIndex="0">
        <table className="pitwall-timing-table">
          <caption id="timing-title" className="pitwall-sr-only">F1 实时名次塔</caption>
          <thead>
            <tr>
              <th scope="col">P</th>
              <th scope="col">车手</th>
              <th scope="col">Gap</th>
              <th scope="col">Int</th>
              <th scope="col">Tyre</th>
              <th scope="col">Age</th>
              <th scope="col">Last</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => {
              const selected = String(row.driver_number) === String(focusDriver?.driver_number);
              return (
                <tr key={`${row.driver_number}-${row.position || index}`} className={selected ? 'focus' : ''}>
                  <td className="pitwall-position">{row.position || index + 1}</td>
                  <td>
                    <button
                      className="pitwall-driver-button"
                      type="button"
                      onClick={() => onFocus(row)}
                      aria-pressed={selected}
                      aria-label={`聚焦 ${row.full_name || row.acronym || row.driver_number}`}
                    >
                      <span className="pitwall-driver-dot" style={{ '--driver-color': DRIVER_COLORS[index % DRIVER_COLORS.length] }} aria-hidden="true" />
                      <span>
                        <strong>{row.acronym || `#${row.driver_number}`}</strong>
                        <small>{row.team_name || row.full_name || '—'}</small>
                      </span>
                    </button>
                  </td>
                  <td className="pitwall-number">{row.position === 1 ? '—' : formatSeconds(row.gap_to_leader_s)}</td>
                  <td className="pitwall-number">{formatSeconds(row.interval_ahead_s)}</td>
                  <td><span className={`pitwall-tyre ${tyreClass(row.compound)}`}>{row.compound || '—'}</span></td>
                  <td className="pitwall-number">{row.tyre_age_laps == null ? '—' : `${row.tyre_age_laps}L`}</td>
                  <td className="pitwall-number">{formatSeconds(row.last_lap_s)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function TrackCanvas({ track, focusDriver, strategy }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const panel = canvas.closest('.pitwall-track-panel');
    const draw = () => {
      const bounds = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const width = Math.max(240, Math.round(bounds.width));
      const height = Math.max(210, Math.round(bounds.height));
      canvas.width = width * dpr;
      canvas.height = height * dpr;
      const context = canvas.getContext('2d');
      context.setTransform(dpr, 0, 0, dpr, 0, 0);
      context.clearRect(0, 0, width, height);
      const styles = getComputedStyle(panel || canvas);
      const grid = styles.getPropertyValue('--pit-grid').trim() || '#26303a';
      const trackColor = styles.getPropertyValue('--pit-track').trim() || '#93a0ad';
      const accent = styles.getPropertyValue('--pit-accent').trim() || '#e10600';
      const ghost = styles.getPropertyValue('--pit-ghost').trim() || '#e0a400';
      context.fillStyle = styles.getPropertyValue('--pit-canvas').trim() || '#0b0d10';
      context.fillRect(0, 0, width, height);
      context.strokeStyle = grid;
      context.lineWidth = 1;
      for (let x = 16; x < width; x += 32) {
        context.beginPath(); context.moveTo(x, 0); context.lineTo(x, height); context.stroke();
      }
      for (let y = 16; y < height; y += 32) {
        context.beginPath(); context.moveTo(0, y); context.lineTo(width, y); context.stroke();
      }
      const points = Array.isArray(track?.points) ? track.points.filter((point) => Number.isFinite(point?.x) && Number.isFinite(point?.y)) : [];
      const cars = Array.isArray(track?.cars) ? track.cars : [];
      if (!points.length) {
        context.fillStyle = styles.getPropertyValue('--pit-muted').trim() || '#93a0ad';
        context.font = '12px monospace';
        context.fillText('WAITING FOR LOCATION DATA', 18, height / 2);
        return;
      }
      const xs = points.map((point) => point.x);
      const ys = points.map((point) => point.y);
      const minX = Math.min(...xs); const maxX = Math.max(...xs);
      const minY = Math.min(...ys); const maxY = Math.max(...ys);
      const pad = 28;
      const scale = Math.min((width - pad * 2) / Math.max(1, maxX - minX), (height - pad * 2) / Math.max(1, maxY - minY));
      const project = (point) => ({
        x: pad + (point.x - minX) * scale + (width - pad * 2 - (maxX - minX) * scale) / 2,
        y: height - pad - (point.y - minY) * scale - (height - pad * 2 - (maxY - minY) * scale) / 2,
      });
      context.strokeStyle = trackColor;
      context.lineWidth = 3;
      context.beginPath();
      points.forEach((point, index) => {
        const projected = project(point);
        if (index === 0) context.moveTo(projected.x, projected.y);
        else context.lineTo(projected.x, projected.y);
      });
      context.closePath(); context.stroke();
      const positionByDistance = (distance) => {
        const target = Number(distance) || 0;
        return points.reduce((best, point) => Math.abs(Number(point.distance_pct || 0) - target) < Math.abs(Number(best.distance_pct || 0) - target) ? point : best, points[0]);
      };
      cars.forEach((car, index) => {
        const source = positionByDistance(car.distance_pct);
        const projected = project(source);
        const focused = String(car.driver_number) === String(focusDriver?.driver_number);
        context.fillStyle = focused ? accent : DRIVER_COLORS[index % DRIVER_COLORS.length];
        context.fillRect(projected.x - (focused ? 5 : 3), projected.y - (focused ? 5 : 3), focused ? 10 : 6, focused ? 10 : 6);
        if (focused) {
          context.strokeStyle = accent;
          context.lineWidth = 1;
          context.strokeRect(projected.x - 9, projected.y - 9, 18, 18);
        }
      });
      const ghostPosition = strategy?.pit_rejoin_simulation?.if_pit_now_position;
      if (ghostPosition && cars.length) {
        const focusCar = cars.find((car) => String(car.driver_number) === String(focusDriver?.driver_number));
        const ghostPoint = focusCar ? positionByDistance((Number(focusCar.distance_pct) + 7) % 100) : points[0];
        const projected = project(ghostPoint);
        context.strokeStyle = ghost;
        context.setLineDash([3, 3]);
        context.strokeRect(projected.x - 6, projected.y - 6, 12, 12);
        context.setLineDash([]);
        context.fillStyle = ghost;
        context.font = '10px monospace';
        context.fillText(`GHOST P${ghostPosition}`, projected.x + 9, projected.y - 8);
      }
    };
    draw();
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(draw) : null;
    observer?.observe(canvas);
    return () => observer?.disconnect();
  }, [track, focusDriver, strategy]);

  return (
    <section className="pitwall-panel pitwall-track-panel" aria-labelledby="track-title">
      <SectionHeader kicker="02 / CIRCUIT" title="Track Position" meta={track?.lap ? `LAP ${track.lap}` : 'LOCATION'} />
      <div className="pitwall-canvas-wrap">
        <canvas ref={canvasRef} aria-label="赛道位置图，焦点车手与虚拟进站落位以方块显示" />
        <div className="pitwall-track-legend" aria-hidden="true">
          <span><i className="focus-mark" />焦点车</span>
          <span><i className="ghost-mark" />进站幽灵</span>
          <span><i className="field-mark" />车阵</span>
        </div>
      </div>
    </section>
  );
}

function linePoints(samples, field, width = 640, height = 96) {
  const values = samples.map((point) => Number(point?.[field])).filter(Number.isFinite);
  if (!values.length) return '';
  const min = Math.min(...values); const max = Math.max(...values);
  const range = Math.max(1, max - min);
  return samples.map((point, index) => {
    const value = Number(point?.[field]);
    if (!Number.isFinite(value)) return null;
    const x = (Number(point.distance_pct || 0) / 100) * width;
    const y = height - ((value - min) / range) * (height - 12) - 6;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).filter(Boolean).join(' ');
}

function TelemetryChart({ telemetry }) {
  const a = telemetry?.driver_a;
  const b = telemetry?.driver_b;
  const aSamples = Array.isArray(a?.samples) ? a.samples : [];
  const bSamples = Array.isArray(b?.samples) ? b.samples : [];
  const charts = [
    ['速度', 'speed_kph', 'km/h'],
    ['油门', 'throttle_pct', '%'],
    ['刹车', 'brake_pct', '%'],
    ['档位', 'gear', ''],
  ];
  return (
    <section className="pitwall-panel pitwall-telemetry-panel" aria-labelledby="telemetry-title">
      <SectionHeader kicker="03 / DATA" title="Driver Delta" meta={telemetry?.lap ? `LAP ${telemetry.lap}` : 'WAITING'} />
      <div className="pitwall-telemetry-head">
        <span className="telemetry-driver telemetry-a"><i />{driverLabel(a)}</span>
        <span className="telemetry-driver telemetry-b"><i />{driverLabel(b)}</span>
        <span className="telemetry-hint">按赛道距离 0–100% 对齐</span>
      </div>
      <div className="pitwall-chart-list">
        {charts.map(([label, field, unit]) => (
          <div className="pitwall-chart-row" key={field}>
            <div className="pitwall-chart-label"><strong>{label}</strong><small>{unit}</small></div>
            <svg viewBox="0 0 640 96" preserveAspectRatio="none" role="img" aria-label={`${label}遥测对比`}>
              <line x1="0" x2="640" y1="48" y2="48" className="chart-midline" />
              <polyline points={linePoints(aSamples, field)} className="chart-line chart-line-a" />
              <polyline points={linePoints(bSamples, field)} className="chart-line chart-line-b" />
            </svg>
          </div>
        ))}
      </div>
      <div className="pitwall-delta-strip">
        <span>速度差</span>
        <strong>{formatSeconds(telemetry?.comparison?.[telemetry.comparison.length - 1]?.speed_delta_kph, ' km/h')}</strong>
        <span>终点线同步</span>
      </div>
    </section>
  );
}

function StrategyPanel({ strategy }) {
  const focus = strategy?.focus_driver;
  const simulation = strategy?.pit_rejoin_simulation;
  return (
    <section className="pitwall-panel pitwall-strategy-panel" aria-labelledby="strategy-title">
      <SectionHeader kicker="04 / STRATEGY" title="Strategy Desk" meta={strategy?.source || 'NO FEED'} />
      <div className="pitwall-callout">
        <span className="pitwall-call-label">RADIO CALL</span>
        <strong>{simulation?.recommended_call || '等待数据'}</strong>
        <p>{simulation?.summary_zh || '暂无策略摘要。'}</p>
      </div>
      <dl className="pitwall-stats-grid">
        <div><dt>FOCUS</dt><dd>{driverLabel(focus)}</dd></div>
        <div><dt>POS</dt><dd>{focus?.position ? `P${focus.position}` : '—'}</dd></div>
        <div><dt>PIT LOSS</dt><dd>{formatSeconds(strategy?.pit_loss_seconds)}</dd></div>
        <div><dt>REJOIN</dt><dd>{simulation?.if_pit_now_position ? `P${simulation.if_pit_now_position}` : '—'}</dd></div>
        <div><dt>UNDERCUT</dt><dd className={simulation?.undercut_viable ? 'good' : ''}>{simulation?.undercut_viable ? 'VIABLE' : 'NO'}</dd></div>
        <div><dt>OVERCUT</dt><dd className={simulation?.overcut_viable ? 'good' : ''}>{simulation?.overcut_viable ? 'VIABLE' : 'NO'}</dd></div>
      </dl>
    </section>
  );
}

function ReplayControls({ session, lap, totalLaps, playing, setPlaying, speed, setSpeed, onLapChange }) {
  const isLive = session?.status === 'live';
  return (
    <section className="pitwall-panel pitwall-replay-panel" aria-labelledby="replay-title">
      <SectionHeader kicker="05 / CONTROL" title="Replay / Live" meta={isLive ? 'LIVE LINK' : 'REPLAY'} />
      <div className="pitwall-replay-status">
        <span className={isLive ? 'status-live' : 'status-replay'}>{isLive ? 'LIVE' : 'REPLAY'}</span>
        <strong>{session?.meeting_name || session?.circuit_short_name || '—'}</strong>
        <span>{session?.session_name || 'Race'}</span>
        <span className="pitwall-lap-readout">L{lap || 0} / {totalLaps || '—'}</span>
      </div>
      <div className="pitwall-replay-controls">
        <button type="button" className="pitwall-control-button" onClick={() => setPlaying((value) => !value)} disabled={isLive}>
          {playing ? '暂停' : '播放'}
        </button>
        {[1, 2, 4].map((value) => (
          <button type="button" key={value} className={`pitwall-speed-button ${speed === value ? 'active' : ''}`} onClick={() => setSpeed(value)}>{value}×</button>
        ))}
        <label className="pitwall-range-label" htmlFor="pitwall-lap-range">圈数</label>
        <input id="pitwall-lap-range" type="range" min="0" max={Math.max(1, totalLaps || 1)} value={Math.min(lap || 0, totalLaps || 1)} onChange={(event) => onLapChange(Number(event.target.value))} />
      </div>
    </section>
  );
}

function SessionSelector({ sessions, selected, onSelect }) {
  return (
    <section className="pitwall-session-strip" aria-label="F1 分站选择">
      <div className="pitwall-session-strip-title">SESSION FEED</div>
      <div className="pitwall-session-list">
        {sessions.map((session) => {
          const active = sessionKeyOf(selected) === sessionKeyOf(session);
          return (
            <button type="button" className={`pitwall-session-chip ${active ? 'active' : ''}`} key={sessionKeyOf(session)} onClick={() => onSelect(session)}>
              <span className={`session-dot ${session.status}`} />
              <span>{sessionLabel(session)}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export default function F1PitwallPage() {
  const params = useMemo(() => new URLSearchParams(window.location.search), []);
  const requestedSession = params.get('session_key');
  const [sessions, setSessions] = useState([]);
  const [session, setSession] = useState(null);
  const [replay, setReplay] = useState(null);
  const [strategy, setStrategy] = useState(null);
  const [telemetry, setTelemetry] = useState(null);
  const [focusDriver, setFocusDriver] = useState(null);
  const [lap, setLap] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [focusSync, setFocusSync] = useState('idle');

  const loadSessions = useCallback(async () => {
    try {
      const data = await fetchJson('/api/f1/pitwall/sessions');
      const list = Array.isArray(data.sessions) ? data.sessions : [];
      setSessions(list);
      const requested = list.find((item) => sessionKeyOf(item) === requestedSession);
      const preferred = requested
        || list.find((item) => item.status === 'live')
        || list.find((item) => item.status === 'final' && ['Race', 'Sprint'].includes(item.session_name))
        || list.find((item) => ['Race', 'Sprint'].includes(item.session_name))
        || list[0];
      setSession((current) => current || preferred || null);
      setError(null);
    } catch (err) {
      setError(err.message || '无法加载 OpenF1 分站');
    } finally {
      setLoading(false);
    }
  }, [requestedSession]);

  const loadReplay = useCallback(async (nextSession) => {
    if (!nextSession) return;
    try {
      const data = await fetchJson(`/api/f1/pitwall/replay?session_key=${encodeURIComponent(sessionKeyOf(nextSession))}`);
      setReplay(data);
      const rows = Array.isArray(data.leaderboard) ? data.leaderboard : [];
      setFocusDriver((current) => current || rows[0] || null);
      const currentLap = Number(data.session?.current_lap) || 0;
      setLap(currentLap);
      setPlaying(false);
    } catch (err) {
      setError(err.message || '无法加载分站回放');
    }
  }, []);

  const syncFocus = useCallback(async (driver, nextLap = lap, mode = session?.status === 'live' ? 'live' : 'replay') => {
    if (!session || !driver?.driver_number) return;
    setFocusSync('sending');
    try {
      await fetchJson('/api/f1/pitwall/focus', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_key: sessionKeyOf(session), lap: nextLap, focus_driver: driver.driver_number, mode }),
      });
      setFocusSync('synced');
    } catch {
      setFocusSync('offline');
    }
  }, [lap, session]);

  const loadStrategy = useCallback(async () => {
    if (!session) return;
    const query = new URLSearchParams({ session_key: sessionKeyOf(session) });
    if (focusDriver?.driver_number) query.set('driver', String(focusDriver.driver_number));
    if (lap) query.set('lap', String(lap));
    try {
      const data = await fetchJson(`/api/f1/pitwall/strategy?${query.toString()}`);
      setStrategy(data);
      if (data.focus_driver?.driver_number && String(data.focus_driver.driver_number) !== String(focusDriver?.driver_number)) {
        setFocusDriver(data.focus_driver);
      }
      if (session.status === 'live' && Number(data.session?.current_lap) > 0) setLap(Number(data.session.current_lap));
    } catch (err) {
      setError(err.message || '策略接口暂时不可用');
    }
  }, [focusDriver, lap, session]);

  const loadTelemetry = useCallback(async () => {
    if (!session || !focusDriver?.driver_number) return;
    const rows = Array.isArray(replay?.leaderboard) ? replay.leaderboard : [];
    const second = rows.find((row) => String(row.driver_number) !== String(focusDriver.driver_number));
    if (!second) return;
    const query = new URLSearchParams({ session_key: sessionKeyOf(session), driver_a: String(focusDriver.driver_number), driver_b: String(second.driver_number) });
    if (lap) query.set('lap', String(lap));
    try {
      setTelemetry(await fetchJson(`/api/f1/pitwall/telemetry?${query.toString()}`));
    } catch {
      setTelemetry(null);
    }
  }, [focusDriver, lap, replay, session]);

  useEffect(() => { loadSessions(); }, [loadSessions]);
  useEffect(() => { loadReplay(session); }, [loadReplay, session]);
  useEffect(() => {
    loadStrategy();
    const timer = window.setInterval(loadStrategy, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [loadStrategy]);
  useEffect(() => {
    loadTelemetry();
    const timer = window.setInterval(loadTelemetry, TELEMETRY_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [loadTelemetry]);
  useEffect(() => {
    if (!session || !focusDriver) return;
    syncFocus(focusDriver, lap);
  }, [focusDriver, session]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!playing || session?.status === 'live') return undefined;
    const timer = window.setInterval(() => {
      setLap((value) => {
        const total = Number(replay?.session?.total_laps) || Number(strategy?.session?.total_laps) || value;
        if (value >= total) { setPlaying(false); return value; }
        return value + 1;
      });
    }, Math.max(250, 1000 / speed));
    return () => window.clearInterval(timer);
  }, [playing, replay, session, speed, strategy]);
  useEffect(() => {
    if (session && focusDriver) syncFocus(focusDriver, lap);
  }, [lap]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    document.title = `F1 Pit Wall · ${session?.meeting_name || 'OpenF1'}`;
  }, [session]);

  const leaderboard = (Array.isArray(replay?.leaderboard) && replay.leaderboard.length ? replay.leaderboard : (strategy?.leaderboard_top10 || [])).slice(0, 20);
  const totalLaps = Number(replay?.session?.total_laps) || Number(strategy?.session?.total_laps) || 0;
  const statusText = focusSync === 'synced' ? 'VP398 SYNCED' : focusSync === 'sending' ? 'SYNCING…' : focusSync === 'offline' ? 'LINK DEGRADED' : 'VP398 READY';

  return (
    <div className="pitwall-page">
      <PitwallHeader />
      <main className="pitwall-shell pitwall-main">
        <section className="pitwall-hero">
          <div>
            <span className="pitwall-kicker">F1 OPERATIONS CONSOLE / REAL DATA</span>
            <h1>车队维修墙 <span>PIT WALL</span></h1>
            <p>OpenF1 遥测 · 确定性进站窗口 · VP398 对讲机同步</p>
          </div>
          <div className="pitwall-hero-status">
            <span className={`status-led ${session?.status || 'idle'}`} />
            <strong>{session?.status === 'live' ? 'LIVE SESSION' : 'HISTORICAL REPLAY'}</strong>
            <small>{strategy?.updated_at ? `UPDATED ${formatTime(strategy.updated_at)}` : 'CONNECTING…'}</small>
          </div>
        </section>

        {loading && !session ? <div className="pitwall-empty">正在发现 OpenF1 分站…</div> : null}
        {error && !session ? <div className="pitwall-error" role="alert">{error.message}<button type="button" onClick={loadSessions}>重试</button></div> : null}
        {session ? <SessionSelector sessions={sessions} selected={session} onSelect={setSession} /> : null}

        {session ? (
          <>
            <div className="pitwall-grid pitwall-grid-top">
              <TimingTower rows={leaderboard} focusDriver={focusDriver} onFocus={(driver) => { setFocusDriver(driver); syncFocus(driver); }} />
              <TrackCanvas track={replay?.track} focusDriver={focusDriver} strategy={strategy} />
            </div>
            <div className="pitwall-grid pitwall-grid-bottom">
              <TelemetryChart telemetry={telemetry} />
              <div className="pitwall-side-stack">
                <StrategyPanel strategy={strategy} />
                <ReplayControls session={session} lap={lap} totalLaps={totalLaps} playing={playing} setPlaying={setPlaying} speed={speed} setSpeed={setSpeed} onLapChange={setLap} />
              </div>
            </div>
            <div className="pitwall-link-bar" role="status" aria-live="polite">
              <span className={`link-led ${focusSync}`} />
              <strong>{statusText}</strong>
              <span>SESSION {sessionKeyOf(session)}</span>
              <span>LAP {lap || 0}</span>
              <span>FOCUS {driverLabel(focusDriver)}</span>
              <span className="pitwall-link-summary">{strategy?.pit_rejoin_simulation?.summary_zh || '等待策略摘要…'}</span>
            </div>
          </>
        ) : null}
      </main>
    </div>
  );
}

