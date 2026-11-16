import React from 'react';
import { SPORTS } from './metadata.jsx';

function ArrowIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
      <path d="M2 6h8M7 3l3 3-3 3" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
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
  'Russia': '俄罗斯', 'Belarus': '白俄罗斯', 'Kazakhstan': '哈萨克斯坦',
  'Greece': '希腊', 'Bulgaria': '保加利亚', 'Serbia': '塞尔维亚',
  'Romania': '罗马尼亚', 'Slovakia': '斯洛伐克', 'Slovenia': '斯洛文尼亚',
  'Latvia': '拉脱维亚', 'Estonia': '爱沙尼亚', 'Lithuania': '立陶宛',
  'Finland': '芬兰', 'Hungary': '匈牙利', 'Great Britain': '英国',
  'United Kingdom': '英国',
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

const COUNTRY_TO_ISO = {
  // English lowercase
  'argentina': 'ar', 'australia': 'au', 'austria': 'at', 'belarus': 'by', 'belgium': 'be',
  'brazil': 'br', 'bulgaria': 'bg', 'canada': 'ca', 'chile': 'cl', 'china': 'cn',
  'china pr': 'cn', 'colombia': 'co', 'croatia': 'hr', 'czechia': 'cz', 'czech republic': 'cz',
  'denmark': 'dk', 'ecuador': 'ec', 'egypt': 'eg', 'estonia': 'ee', 'finland': 'fi',
  'france': 'fr', 'germany': 'de', 'great britain': 'gb', 'united kingdom': 'gb', 'england': 'gb',
  'scotland': 'gb', 'wales': 'gb', 'greece': 'gr', 'hungary': 'hu', 'india': 'in',
  'ireland': 'ie', 'israel': 'il', 'italy': 'it', 'japan': 'jp', 'kazakhstan': 'kz',
  'latvia': 'lv', 'lithuania': 'lt', 'mexico': 'mx', 'monaco': 'mc', 'morocco': 'ma',
  'netherlands': 'nl', 'new zealand': 'nz', 'norway': 'no', 'peru': 'pe', 'philippines': 'ph',
  'poland': 'pl', 'portugal': 'pt', 'romania': 'ro', 'russia': 'ru', 'serbia': 'rs',
  'slovakia': 'sk', 'slovenia': 'si', 'south africa': 'za', 'south korea': 'kr', 'korea': 'kr',
  'spain': 'es', 'sweden': 'se', 'switzerland': 'ch', 'thailand': 'th', 'turkey': 'tr',
  'türkiye': 'tr', 'ukraine': 'ua', 'usa': 'us', 'united states': 'us', 'uruguay': 'uy',
  'uzbekistan': 'uz', 'venezuela': 've', 'taiwan': 'tw', 'chinese taipei': 'tw',
  'hong kong': 'hk', 'singapore': 'sg', 'indonesia': 'id', 'malaysia': 'my',

  // Chinese names
  '阿根廷': 'ar', '澳大利亚': 'au', '奥地利': 'at', '白俄罗斯': 'by', '比利时': 'be',
  '巴西': 'br', '保加利亚': 'bg', '加拿大': 'ca', '智利': 'cl', '中国': 'cn',
  '哥伦比亚': 'co', '克罗地亚': 'hr', '捷克': 'cz', '丹麦': 'dk', '厄瓜多尔': 'ec',
  '埃及': 'eg', '爱沙尼亚': 'ee', '芬兰': 'fi', '法国': 'fr', '德国': 'de',
  '英国': 'gb', '英格兰': 'gb', '苏格兰': 'gb', '威尔士': 'gb', '希腊': 'gr',
  '匈牙利': 'hu', '印度': 'in', '爱尔兰': 'ie', '以色列': 'il', '意大利': 'it',
  '日本': 'jp', '哈萨克斯坦': 'kz', '拉脱维亚': 'lv', '立陶宛': 'lt', '墨西哥': 'mx',
  '摩纳哥': 'mc', '摩洛哥': 'ma', '荷兰': 'nl', '新西兰': 'nz', '挪威': 'no',
  '秘鲁': 'pe', '菲律宾': 'ph', '波兰': 'pl', '葡萄牙': 'pt', '罗马尼亚': 'ro',
  '俄罗斯': 'ru', '塞尔维亚': 'rs', '斯洛伐克': 'sk', '斯洛文尼亚': 'si', '南非': 'za',
  '韩国': 'kr', '西班牙': 'es', '瑞典': 'se', '瑞士': 'ch', '泰国': 'th',
  '土耳其': 'tr', '乌克兰': 'ua', '美国': 'us', '乌拉圭': 'uy', '乌兹别克斯坦': 'uz',

  // 3-letter codes
  'arg': 'ar', 'aus': 'au', 'aut': 'at', 'blr': 'by', 'bel': 'be', 'bra': 'br',
  'bul': 'bg', 'can': 'ca', 'chi': 'cl', 'chn': 'cn', 'col': 'co', 'cro': 'hr',
  'cze': 'cz', 'den': 'dk', 'ecu': 'ec', 'egy': 'eg', 'est': 'ee', 'fin': 'fi',
  'fra': 'fr', 'ger': 'de', 'gbr': 'gb', 'eng': 'gb', 'gre': 'gr', 'hun': 'hu',
  'ind': 'in', 'irl': 'ie', 'isr': 'il', 'ita': 'it', 'jpn': 'jp', 'kaz': 'kz',
  'lat': 'lv', 'ltu': 'lt', 'mex': 'mx', 'mon': 'mc', 'mar': 'ma', 'ned': 'nl',
  'nzl': 'nz', 'nor': 'no', 'per': 'pe', 'phi': 'ph', 'pol': 'pl', 'por': 'pt',
  'rou': 'ro', 'rus': 'ru', 'srb': 'rs', 'svk': 'sk', 'slo': 'si', 'rsa': 'za',
  'kor': 'kr', 'esp': 'es', 'swe': 'se', 'sui': 'ch', 'tha': 'th', 'tur': 'tr',
  'ukr': 'ua', 'uru': 'uy', 'uzb': 'uz',
};

function getCountryIso(country) {
  if (!country) return null;
  const key = String(country).trim().toLowerCase();
  if (COUNTRY_TO_ISO[key]) return COUNTRY_TO_ISO[key];
  if (key.length === 2) return key;
  return null;
}

function getCountryFlagEmoji(country) {
  const iso = getCountryIso(country);
  if (!iso || iso.length !== 2) return '';
  const code = iso.toUpperCase();
  return String.fromCodePoint(127397 + code.charCodeAt(0), 127397 + code.charCodeAt(1));
}

function FlagIcon({ country, size = 14, className = '', style = {} }) {
  const iso = getCountryIso(country);
  const emoji = getCountryFlagEmoji(country);
  const countryZh = formatTennisCountry(country) || country;
  const [hasError, setHasError] = React.useState(false);

  if (!iso && !emoji) return null;

  if (hasError || !iso) {
    return (
      <span
        className={`sb-flag-emoji ${className}`}
        style={{ fontSize: size, lineHeight: 1, display: 'inline-flex', verticalAlign: 'middle', ...style }}
        aria-label={countryZh}
        title={countryZh}
      >
        {emoji}
      </span>
    );
  }

  const height = size;
  const width = Math.round(size * 1.35);

  return (
    <span
      className={`sb-flag-img-wrap ${className}`}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        width,
        height,
        borderRadius: 2,
        overflow: 'hidden',
        verticalAlign: 'middle',
        flexShrink: 0,
        boxShadow: '0 0 0 0.5px rgba(0,0,0,0.2)',
        ...style,
      }}
      title={countryZh}
    >
      <img
        src={`https://flagcdn.com/w40/${iso}.png`}
        srcSet={`https://flagcdn.com/w80/${iso}.png 2x`}
        alt={countryZh}
        onError={() => setHasError(true)}
        style={{ width: '100%', height: '100%', objectFit: 'cover' }}
      />
    </span>
  );
}

// ESPN team logos are served from a US CDN; route them through our own disk
// cache proxy so pages don't re-download 20-30 icons per visit.
// Matches /i/teamlogos/{sport}/500/{abbr}.png and the /500/scoreboard/{abbr}.png
// variant used by the ESPN scoreboard feeds. Anything else is returned as-is.
const ESPN_TEAM_LOGO_PATTERN = /^https?:\/\/a\.espncdn\.com\/i\/teamlogos\/(nba|nhl)\/500\/(?:scoreboard\/)?([a-z0-9]{2,5})\.png(?:\?.*)?$/i;

function cachedLogoUrl(url) {
  if (!url) return url;
  const raw = String(url).trim();
  const match = ESPN_TEAM_LOGO_PATTERN.exec(raw);
  if (!match) return url;
  return `/api/logo/${match[1].toLowerCase()}/${match[2].toLowerCase()}.png`;
}

function TeamLogo({ team, className, color, style: customStyle }) {
  const label = displayTeamName(team);
  const code = team?.code || '';
  const fallback = team?.flag || COUNTRY_CODE_ZH[code] || COUNTRY_CODE_ZH[code.toUpperCase()] || code || '待定';
  const logo = team?.logo;
  const [failedLogo, setFailedLogo] = React.useState(null);
  const style = { borderColor: color || 'var(--border-default)', ...customStyle };
  if (logo && failedLogo !== logo) {
    return (
      <span className={className} style={style}>
        <img
          src={cachedLogoUrl(logo)}
          alt={`${label} 标志`}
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
  'Atlanta Hawks': '亚特兰大老鹰',
  'Boston Celtics': '波士顿凯尔特人',
  'Brooklyn Nets': '布鲁克林篮网',
  'Canada': '加拿大',
  'Charlotte Hornets': '夏洛特黄蜂',
  'Chicago Bulls': '芝加哥公牛',
  'Cleveland Cavaliers': '克利夫兰骑士',
  'Dallas Mavericks': '达拉斯独行侠',
  'Denver Nuggets': '丹佛掘金',
  'Detroit Pistons': '底特律活塞',
  'England': '英格兰',
  'Florida Panthers': '佛罗里达美洲豹',
  'France': '法国',
  'Golden State Warriors': '金州勇士',
  'Houston Rockets': '休斯敦火箭',
  'Indiana Pacers': '印第安纳步行者',
  'LA Clippers': '洛杉矶快船',
  'Los Angeles Clippers': '洛杉矶快船',
  'Los Angeles Lakers': '洛杉矶湖人',
  'Memphis Grizzlies': '孟菲斯灰熊',
  'Miami Heat': '迈阿密热火',
  'Milwaukee Bucks': '密尔沃基雄鹿',
  'Minnesota Timberwolves': '明尼苏达森林狼',
  'New Orleans Pelicans': '新奥尔良鹈鹕',
  'New York Knicks': '纽约尼克斯',
  'Oklahoma City Thunder': '俄克拉荷马城雷霆',
  'Orlando Magic': '奥兰多魔术',
  'Philadelphia 76ers': '费城76人',
  'Phoenix Suns': '菲尼克斯太阳',
  'Portland Trail Blazers': '波特兰开拓者',
  'Sacramento Kings': '萨克拉门托国王',
  'San Antonio Spurs': '圣安东尼奥马刺',
  'Senegal': '塞内加尔',
  'South Africa': '南非',
  'Toronto Raptors': '多伦多猛龙',
  'Utah Jazz': '犹他爵士',
  'Washington Wizards': '华盛顿奇才',
  Argentina: '阿根廷',
  Brazil: '巴西',
  Celtics: '凯尔特人',
  Clippers: '快船',
  'Czech Republic': '捷克',
  Czechia: '捷克',
  Hawks: '老鹰',
  Hornets: '黄蜂',
  Japan: '日本',
  Kings: '国王',
  'Korea Republic': '韩国',
  'South Korea': '韩国',
  Korea: '韩国',
  Magic: '魔术',
  Mexico: '墨西哥',
  Morocco: '摩洛哥',
  Knicks: '尼克斯',
  Oilers: '油人',
  Panthers: '美洲豹',
  Spain: '西班牙',
  Spurs: '马刺',
  Thunder: '雷霆',
  USA: '美国',
};

const TENNIS_PLAYER_NAME_ZH = {
  'Jannik Sinner': '辛纳',
  'Carlos Alcaraz': '阿尔卡拉斯',
  'Novak Djokovic': '德约科维奇',
  'Alexander Zverev': '兹维列夫',
  'Daniil Medvedev': '梅德韦杰夫',
  'Taylor Fritz': '弗里茨',
  'Casper Ruud': '鲁德',
  'Andrey Rublev': '卢布列夫',
  'Alex de Minaur': '德米纳尔',
  'Tommy Paul': '保罗',
  'Stefanos Tsitsipas': '西西帕斯',
  'Holger Rune': '鲁内',
  'Hubert Hurkacz': '胡尔卡奇',
  'Grigor Dimitrov': '迪米特洛夫',
  'Lorenzo Musetti': '穆塞蒂',
  'Ben Shelton': '谢尔顿',
  'Frances Tiafoe': '蒂亚福',
  'Jack Draper': '德雷珀',
  'Felix Auger-Aliassime': '阿利亚西姆',
  'Felix Auger Aliassime': '阿利亚西姆',
  'Ugo Humbert': '安贝尔',
  'Karen Khachanov': '卡恰诺夫',
  'Sebastian Korda': '科达',
  'Francisco Cerundolo': '塞伦多洛',
  'Nicolas Jarry': '贾里',
  'Arthur Fils': '菲斯',
  'Matteo Berrettini': '贝雷蒂尼',
  'Gael Monfils': '孟菲尔斯',
  'Stan Wawrinka': '瓦林卡',
  'Kei Nishikori': '锦织圭',
  'Denis Shapovalov': '沙波瓦洛夫',
  'Cameron Norrie': '诺里',
  'Tomas Machac': '马哈奇',
  'Alejandro Davidovich Fokina': '达维多维奇-福基纳',
  'Jiri Lehecka': '莱赫奇卡',
  'Alexei Popyrin': '波佩林',
  'Sebastian Baez': '巴埃斯',
  'Tallon Griekspoor': '格里克斯普尔',
  'Brandon Nakashima': '中岛布兰登',
  'Jan-Lennard Struff': '施特鲁夫',
  'Jordan Thompson': '汤普森',
  'Miomir Kecmanovic': '凯茨曼诺维奇',
  'Roberto Bautista Agut': '阿古特',
  'Alexander Bublik': '布勃利克',
  'Lorenzo Sonego': '索内戈',
  'Marin Cilic': '西里奇',
  'Aryna Sabalenka': '萨巴伦卡',
  'Iga Świątek': '斯瓦泰克',
  'Iga Swiatek': '斯瓦泰克',
  'Coco Gauff': '高芙',
  'Jessica Pegula': '佩古拉',
  'Elena Rybakina': '莱巴金娜',
  'Jasmine Paolini': '保利尼',
  'Qinwen Zheng': '郑钦文',
  'Zheng Qinwen': '郑钦文',
  'Mirra Andreeva': '安德烈耶娃',
  'Emma Navarro': '纳瓦罗',
  'Danielle Collins': '柯林斯',
  'Barbora Krejcikova': '克雷吉茨科娃',
  'Barbora Krejčíková': '克雷吉茨科娃',
  'Paula Badosa': '巴多萨',
  'Daria Kasatkina': '卡萨金娜',
  'Madison Keys': '凯斯',
  'Karolina Muchova': '穆霍娃',
  'Karolína Muchová': '穆霍娃',
  'Beatriz Haddad Maia': '玛雅',
  'Marketa Vondrousova': '万卓索娃',
  'Markéta Vondroušová': '万卓索娃',
  'Ons Jabeur': '贾巴尔',
  'Maria Sakkari': '萨卡里',
  'Elina Svitolina': '斯维托丽娜',
  'Naomi Osaka': '大坂直美',
  'Victoria Azarenka': '阿扎伦卡',
  'Belinda Bencic': '本西奇',
  'Leylah Fernandez': '费尔南德斯',
  'Donna Vekic': '维基奇',
  'Donna Vekić': '维基奇',
  'Marta Kostyuk': '科斯秋克',
  'Liudmila Samsonova': '萨姆索诺娃',
  'Anastasia Pavlyuchenkova': '帕夫柳琴科娃',
  'Ekaterina Alexandrova': '亚历山德罗娃',
  'Veronika Kudermetova': '库德梅托娃',
  'Jelena Ostapenko': '奥斯塔彭科',
  'Petra Kvitova': '科维托娃',
  'Caroline Garcia': '加西亚',
  'Sofia Kenin': '凯宁',
  'Amanda Anisimova': '阿尼西莫娃',
  'Emma Raducanu': '拉杜卡努',
  'Karolina Pliskova': '普利斯科娃',
  'Karolína Plíšková': '普利斯科娃',
  'Katerina Siniakova': '西尼亚科娃',
  'Kateřina Siniaková': '西尼亚科娃',
  'Anna Kalinskaya': '卡林斯卡娅',
  'Clara Tauson': '陶森',
  'Diana Shnaider': '施耐德',
  'Linda Noskova': '诺斯科娃',
  'Katie Boulter': '博尔特',
  'Elise Mertens': '梅尔滕斯',
  'Dayana Yastremska': '雅斯特雷姆斯卡',
  'Anastasia Potapova': '波塔波娃',
  'Marie Bouzkova': '鲍兹科娃',
  'Sloane Stephens': '斯蒂芬斯',
  'Shelby Rogers': '罗杰斯',
  // Extended women's roster — players commonly appearing on slates but
  // missing from the original dictionary. Order doesn't matter.
  'Alexandra Eala': '伊拉',
  'Anna Blinkova': '布林科娃',
  'Ashlyn Krueger': '克鲁格',
  'Camila Osorio': '奥索里奥',
  'Catherine McNally': '麦克纳利',
  'Claire Liu': '刘婧文',
  'Daria Snigur': '斯尼古尔',
  'Iva Jovic': '约维奇',
  'Jessica Bouzas Maneiro': '布扎斯·马内罗',
  'Kamilla Rakhimova': '拉希莫娃',
  'Katie Swan': '斯旺',
  'Kimberly Birrell': '比勒尔',
  'Lanlana Tararudee': '塔拉鲁蒂',
  'Leolia Jeanjean': '让让',
  'Mananchaya Sawangkaew': '萨旺卡乌',
  'Maria Timofeeva': '季莫菲耶娃',
  'Mariam Bolkvadze': '博尔克瓦泽',
  'Maya Joint': '乔伊特',
  'Nikola Bartunkova': '巴通科娃',
  'Oksana Selekhmeteva': '谢列赫梅捷娃',
  'Sorana Cirstea': '齐尔斯泰亚',
  'Tyra Caterina Grant': '格兰特',
  'Viktorija Golubic': '戈卢比奇',
  'Wang Xinyu': '王欣瑜',
  'Lucia Bronzetti': '布朗泽蒂',
  'Yulia Putintseva': '普丁塞娃',
  'Anhelina Kalinina': '卡利尼娜',
  'Lesia Tsurenko': '楚连科',
  'Moyuka Uchijima': '内岛萌夏',
  'Aoi Ito': '伊藤葵',
  'Nao Hibino': '日比野菜绪',
  'Mai Hontama': '本玉真唯',
  'Harriet Dart': '达特',
  'Sonay Kartal': '卡塔尔',
  'Francesca Jones': '琼斯',
  'Heather Watson': '沃森',
  'Jodie Burrage': '巴勒奇',
  'Renata Zarazua': '萨拉萨尔',
  'Julia Riera': '里拉',
  'Peyton Stearns': '斯特恩斯',
  'Caroline Dolehide': '多勒海德',
  'Hailey Baptiste': '巴蒂斯特',
  'Bernarda Pera': '佩拉',
  'Katie Volynets': '沃利内茨',
  'Laura Siegemund': '西格蒙德',
  'Tatjana Maria': '玛丽亚',
  'Eva Lys': '吕丝',
  'Jule Niemeier': '尼迈尔',
  'Alize Cornet': '科尔内',
  'Oceane Dodin': '多丹',
  'Clara Burel': '布雷尔',
  'Diane Parry': '帕里',
  'Kristina Mladenovic': '姆拉德诺维奇',
  'Harmony Tan': '谭',
  'Magdalena Frech': '弗雷赫',
  'Magda Linette': '里内特',
  'Dalma Galfi': '加尔菲',
  'Anna Bondar': '邦达尔',
  'Rebeka Masarova': '马萨罗娃',
  'Sara Sorribes Tormo': '索里贝斯·托尔莫',
  'Cristina Bucsa': '布克萨',
  'Aliona Bolsova': '波尔索娃',
  'Tamara Korpatsch': '科尔帕奇',
  'Anna-Lena Friedsam': '弗里德萨姆',
};

const TENNIS_PLAYER_NAME_ZH_BY_KEY = Object.fromEntries(
  Object.entries(TENNIS_PLAYER_NAME_ZH).map(([name, zhName]) => [normalizePersonNameKey(name), zhName]),
);
const TENNIS_WOMEN_PLAYER_NAME_KEYS = new Set([
  'Aryna Sabalenka',
  'Iga Świątek',
  'Iga Swiatek',
  'Coco Gauff',
  'Jessica Pegula',
  'Elena Rybakina',
  'Jasmine Paolini',
  'Qinwen Zheng',
  'Zheng Qinwen',
  'Mirra Andreeva',
  'Emma Navarro',
  'Danielle Collins',
  'Barbora Krejcikova',
  'Barbora Krejčíková',
  'Paula Badosa',
  'Daria Kasatkina',
  'Madison Keys',
  'Karolina Muchova',
  'Karolína Muchová',
  'Beatriz Haddad Maia',
  'Marketa Vondrousova',
  'Markéta Vondroušová',
  'Ons Jabeur',
  'Maria Sakkari',
  'Elina Svitolina',
  'Naomi Osaka',
  'Victoria Azarenka',
  'Belinda Bencic',
  'Leylah Fernandez',
  'Donna Vekic',
  'Donna Vekić',
  'Marta Kostyuk',
  'Liudmila Samsonova',
  'Anastasia Pavlyuchenkova',
  'Ekaterina Alexandrova',
  'Veronika Kudermetova',
  'Jelena Ostapenko',
  'Petra Kvitova',
  'Caroline Garcia',
  'Sofia Kenin',
  'Amanda Anisimova',
  'Emma Raducanu',
  'Karolina Pliskova',
  'Karolína Plíšková',
  'Katerina Siniakova',
  'Kateřina Siniaková',
  'Anna Kalinskaya',
  'Clara Tauson',
  'Diana Shnaider',
  'Linda Noskova',
  'Katie Boulter',
  'Elise Mertens',
  'Dayana Yastremska',
  'Anastasia Potapova',
  'Marie Bouzkova',
  'Sloane Stephens',
  'Shelby Rogers',
  // Extended roster — see comment in TENNIS_PLAYER_NAME_ZH above.
  'Alexandra Eala',
  'Anna Blinkova',
  'Ashlyn Krueger',
  'Camila Osorio',
  'Catherine McNally',
  'Claire Liu',
  'Daria Snigur',
  'Iva Jovic',
  'Jessica Bouzas Maneiro',
  'Kamilla Rakhimova',
  'Katie Swan',
  'Kimberly Birrell',
  'Lanlana Tararudee',
  'Leolia Jeanjean',
  'Mananchaya Sawangkaew',
  'Maria Timofeeva',
  'Mariam Bolkvadze',
  'Maya Joint',
  'Nikola Bartunkova',
  'Oksana Selekhmeteva',
  'Sorana Cirstea',
  'Tyra Caterina Grant',
  'Viktorija Golubic',
  'Wang Xinyu',
  'Lucia Bronzetti',
  'Yulia Putintseva',
  'Anhelina Kalinina',
  'Lesia Tsurenko',
  'Moyuka Uchijima',
  'Aoi Ito',
  'Nao Hibino',
  'Mai Hontama',
  'Harriet Dart',
  'Sonay Kartal',
  'Francesca Jones',
  'Heather Watson',
  'Jodie Burrage',
  'Renata Zarazua',
  'Julia Riera',
  'Peyton Stearns',
  'Caroline Dolehide',
  'Hailey Baptiste',
  'Bernarda Pera',
  'Katie Volynets',
  'Laura Siegemund',
  'Tatjana Maria',
  'Eva Lys',
  'Jule Niemeier',
  'Alize Cornet',
  'Oceane Dodin',
  'Clara Burel',
  'Diane Parry',
  'Kristina Mladenovic',
  'Harmony Tan',
  'Magdalena Frech',
  'Magda Linette',
  'Dalma Galfi',
  'Anna Bondar',
  'Rebeka Masarova',
  'Sara Sorribes Tormo',
  'Cristina Bucsa',
  'Aliona Bolsova',
  'Tamara Korpatsch',
  'Anna-Lena Friedsam',
  'Sofia Costoulas',
  'Petra Marcinko',
  'Jana Fett',
  'Tereza Valentova',
  'Lucie Havlickova',
  'Linda Fruhvirtova',
  'Brenda Fruhvirtova',
  'Darja Semenistaja',
  'Suzan Lamens',
  'Arantxa Rus',
  'Arianne Hartono',
  'Demi Schuurs',
  'Bianca Andreescu',
  'Leylah Annie Fernandez',
  'Rebecca Marino',
  'Carol Zhao',
  'Stacey Dong',
  'Kayla Day',
  'Robin Montgomery',
  'Liv Hovde',
  'Alexis Blokhina',
  'Coco Vandeweghe',
  'Sachia Vickery',
  'Whitney Osuigwe',
  'Usue Maitane Arconada',
  'Varvara Gracheva',
  'Anastasia Zakharova',
  'Anastasia Gasanova',
  'Anastasia Dețiuc',
  'Katarina Zavatska',
  'Valeriya Strakhova',
  'Marina Bassols Ribera',
  'Guiomar Maristany Zuleta De Reales',
  'Rosa Vicens Mas',
  'Alina Tscharoschkina',
  'Tina Nadine Smith',
  'Priscilla Hon',
  'Storm Hunter',
  'Ajla Tomljanović',
  'Ajla Tomljanovic',
  'Olivia Gadecki',
  'Daria Saville',
  'Destanee Aiava',
  'Lizette Cabrera',
  'Jaimee Fourlis',
  'Seone Mendez',
  'Jaime Fitzgibbon',
  'Talia Gibson',
  'Ankita Raina',
  'Karman Thandi',
  'Rutuja Bhosale',
  'Sai Samhitha Chamarthi',
].map(normalizePersonNameKey));

const CITY_NAME_ZH = {
  Atlanta: '亚特兰大',
  Boston: '波士顿',
  Brooklyn: '布鲁克林',
  Charlotte: '夏洛特',
  Chicago: '芝加哥',
  Cleveland: '克利夫兰',
  Dallas: '达拉斯',
  Denver: '丹佛',
  Detroit: '底特律',
  Edmonton: '埃德蒙顿',
  Florida: '佛罗里达',
  Golden: '金州',
  'Golden State': '金州',
  Houston: '休斯敦',
  Indiana: '印第安纳',
  LA: '洛杉矶',
  'Los Angeles': '洛杉矶',
  Memphis: '孟菲斯',
  Miami: '迈阿密',
  Milwaukee: '密尔沃基',
  Minnesota: '明尼苏达',
  'New Orleans': '新奥尔良',
  'New York': '纽约',
  'Oklahoma City': '俄克拉荷马城',
  Orlando: '奥兰多',
  Philadelphia: '费城',
  Phoenix: '菲尼克斯',
  Portland: '波特兰',
  Sacramento: '萨克拉门托',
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
function normalizePersonNameKey(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[-.'’]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase();
}
function isTennisParticipant(team) {
  if (!team) return false;
  const tour = String(team.tour || '').toLowerCase();
  return tour === 'atp' || tour === 'wta' || Boolean(team.country);
}
function formatTennisEnglishName(player) {
  // Best-effort English fallback. Prefer the full name from the API; if
  // that's missing, fall back to the short code (e.g. "A. Swiatek" -> "A. Swiatek").
  const name = String(player?.name || '').trim();
  const code = String(player?.code || '').trim();
  if (name) return name;
  return code || '';
}

function displayTennisPlayerName(player) {
  const name = String(player?.name || '').trim();
  if (!name || name === 'TBD') return '待定';
  if (/[\u4e00-\u9fff]/.test(name)) return name;
  const byName = TENNIS_PLAYER_NAME_ZH_BY_KEY[normalizePersonNameKey(name)];
  if (byName) return byName;
  const code = String(player?.code || '').trim();
  const byCode = TENNIS_PLAYER_NAME_ZH_BY_KEY[normalizePersonNameKey(code)];
  if (byCode) return byCode;
  // No Chinese translation -> surface the English name directly instead of
  // the old "X 国选手" placeholder.
  return formatTennisEnglishName(player) || name;
}

function tennisPlayerNamePair(player) {
  // Returns { primary, secondary, hasTranslation } for tennis cards.
  // - primary is the Chinese name when translated, otherwise the English name.
  // - secondary is the English name when primary is Chinese (so we can show
  //   "高芙 / Coco Gauff" together); null when the translation is missing.
  const english = formatTennisEnglishName(player);
  const name = String(player?.name || '').trim();
  if (!name || name === 'TBD') {
    return { primary: '待定', secondary: '', hasTranslation: false };
  }
  if (/[\u4e00-\u9fff]/.test(name)) {
    return { primary: name, secondary: english && english !== name ? english : '', hasTranslation: true };
  }
  const byName = TENNIS_PLAYER_NAME_ZH_BY_KEY[normalizePersonNameKey(name)];
  const code = String(player?.code || '').trim();
  const byCode = TENNIS_PLAYER_NAME_ZH_BY_KEY[normalizePersonNameKey(code)];
  const zh = byName || byCode || '';
  if (zh) {
    return { primary: zh, secondary: english, hasTranslation: true };
  }
  return { primary: english || name, secondary: '', hasTranslation: false };
}
function getTennisDivision(event) {
  // Backend may mis-tag WTA draws as "men" (ESPN ATP/WTA endpoints return
  // both draws without a gender flag), so always cross-check the player
  // roster before trusting the explicit field.
  const playerDivisions = [event?.away, event?.home, event?.awayTeam, event?.homeTeam]
    .map(getTennisPlayerDivision)
    .filter(Boolean);
  if (playerDivisions.includes('women')) return 'women';
  if (playerDivisions.includes('men')) return 'men';

  const explicit = String(event?.tennisDivision || event?.division || '').toLowerCase();
  if (explicit === 'women' || explicit === 'wta') return 'women';
  if (explicit === 'men' || explicit === 'atp') return 'men';
  const tour = String(event?.tour || '').toLowerCase();
  if (tour.includes('wta')) return 'women';
  if (tour.includes('atp')) return 'men';
  return 'men';
}
function getTennisPlayerDivision(player) {
  if (!player) return null;
  const key = normalizePersonNameKey(player.name || player.code);
  if (TENNIS_WOMEN_PLAYER_NAME_KEYS.has(key)) return 'women';
  const tour = String(player.tour || '').toLowerCase();
  if (tour === 'wta') return 'women';
  if (tour === 'atp') return 'men';
  return null;
}
function formatTennisDivision(division) {
  return division === 'women' ? '女单' : '男单';
}
// Parse a tournament stage string like "Wimbledon · Round 2" into a
// short Chinese label for the current round. Returns "" when nothing
// useful can be derived.
function formatTennisRound(stage) {
  const text = String(stage || '').trim();
  if (!text) return '';
  // Stage is "Tournament · Round". Take the trailing piece so we
  // ignore the tournament name (which already lives in the header).
  const parts = text.split(/[·•]/).map((p) => p.trim()).filter(Boolean);
  const round = parts[parts.length - 1] || text;
  if (!round) return '';

  // Late rounds — checked first so "Quarterfinal" doesn't get confused
  // with "Round 4".
  if (/quarterfinal/i.test(round) || /quarter[-\s]?final/i.test(round)) return '8强';
  if (/semifinal/i.test(round) || /semi[-\s]?final/i.test(round)) return '半决赛';
  if (/final/i.test(round) && !/qualifying/i.test(round)) return '决赛';

  // "Round of 16" / "Round of 32" → 16强 / 32强 etc.
  const rOf = round.match(/round\s+of\s+(\d+)/i);
  if (rOf) {
    const n = parseInt(rOf[1], 10);
    if (Number.isFinite(n)) return `${n}强`;
  }

  // "Round 1" / "Round 2" / "1st Round" / "2nd Round" etc.
  const rNum = round.match(/(\d+)(?:st|nd|rd|th)?\s*round/i);
  if (rNum) {
    const n = parseInt(rNum[1], 10);
    if (Number.isFinite(n)) {
      if (/qualifying/i.test(round)) return `资格赛 R${n}`;
      return `第 ${n} 轮`;
    }
  }

  // Qualifying with no round number
  if (/qualifying/i.test(round)) return '资格赛';

  return round;
}
function tennisPlayerSeed(player) {
  const rank = Number(player?.rank);
  return Number.isFinite(rank) && rank > 0 ? rank : null;
}
function tennisEventSeedRank(event) {
  const ranks = [tennisPlayerSeed(event?.away), tennisPlayerSeed(event?.home)]
    .filter((rank) => rank !== null);
  return ranks.length > 0 ? Math.min(...ranks) : null;
}
function compareTennisSeedOrder(a, b) {
  const aSeed = tennisEventSeedRank(a);
  const bSeed = tennisEventSeedRank(b);
  if (aSeed === null && bSeed === null) return 0;
  if (aSeed === null) return 1;
  if (bSeed === null) return -1;
  if (aSeed !== bSeed) return aSeed - bSeed;
  return (a.time || '').localeCompare(b.time || '');
}
function formatTennisCountry(country) {
  const text = String(country || '').trim();
  if (!text) return '';
  return COUNTRY_NAME_ZH[text] || COUNTRY_CODE_ZH[text] || COUNTRY_CODE_ZH[text.toUpperCase()] || text;
}
function formatTennisPlayerSub(player) {
  const parts = [];
  const country = formatTennisCountry(player?.country);
  if (country) parts.push(country);
  const seed = tennisPlayerSeed(player);
  if (seed !== null) parts.push(`第 ${seed} 种子`);
  const division = getTennisPlayerDivision(player);
  if (division) parts.push(formatTennisDivision(division));
  return parts.join(' · ') || '单打';
}
function isTennisDivisionView(events, filter) {
  const tennisCount = events.filter((event) => event.sport === 'tennis').length;
  if (tennisCount === 0) return false;
  if (filter.sports.has('tennis')) return true;
  const sports = new Set(events.map((event) => event.sport));
  return sports.size === 1 && sports.has('tennis');
}
function countTennisDivisions(events, statuses) {
  const counts = { men: 0, women: 0 };
  events.forEach((event) => {
    if (event.sport !== 'tennis') return;
    if (statuses.size > 0 && !statuses.has(event.status)) return;
    counts[getTennisDivision(event)] += 1;
  });
  return counts;
}
function pickSeededTennisHero(events, division) {
  let best = null;
  let bestRank = Infinity;
  events.forEach((event) => {
    if (event.sport !== 'tennis' || getTennisDivision(event) !== division) return;
    const seedRank = tennisEventSeedRank(event);
    if (seedRank === null) return;
    if (seedRank < bestRank) {
      best = event;
      bestRank = seedRank;
    }
  });
  return best;
}
function displayTeamName(team) {
  if (!team) return '待定';
  if (isTennisParticipant(team)) {
    return displayTennisPlayerName(team);
  }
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
  // Show compact uppercase league codes next to the localized name.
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
  const city = displayTeamCity(team);
  if (city) parts.push(city);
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
  if (parts.length === 3) {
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
// Hero stage badge: the kicker usually already names the stage (e.g.
// "NBA · 常规赛"), so only append the localized stage when it adds something.
// Tennis stages carry the tournament name again, so use the short round label.
function formatEventStageBadge(event) {
  if (!event) return '';
  const kicker = getEventKicker(event);
  const stage = event.sport === 'tennis'
    ? formatTennisRound(event.stage)
    : localizeText(event.stage || '');
  if (!stage) return kicker;
  if (kicker.includes(stage)) return kicker;
  return kicker ? `${kicker} · ${stage}` : stage;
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
function hexToRgba(hex, a) {
  const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex);
  if (!m) return `rgba(255,255,255,${a})`;
  return `rgba(${parseInt(m[1], 16)},${parseInt(m[2], 16)},${parseInt(m[3], 16)},${a})`;
}

// -------------------------------------------------------------
// Outcome / schedule-window helpers (CONTRACT B2)
// -------------------------------------------------------------
const OUTCOME_LABELS = {
  walkover: '不战而胜',
  retired: '退赛',
  defaulted: '判负',
  postponed: '延期',
  canceled: '取消',
  suspended: '中断',
  delayed: '延迟',
};

const SHANGHAI_TIME_ZONE = 'Asia/Shanghai';
// Schedule-provided "today" key (from day.today). Falls back to the current
// Asia/Shanghai date when the backend payload predates the `today` flag.
let scheduleTodayKey = null;

function parseDateKeyUtc(dateKey) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateKey || '').trim());
  if (!m) return null;
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

function formatShanghaiTodayKey() {
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone: SHANGHAI_TIME_ZONE }).format(new Date());
  } catch {
    return null;
  }
}

function setScheduleTodayKey(days) {
  const list = Array.isArray(days) ? days : [];
  const flagged = list.find((d) => d && d.today === true);
  scheduleTodayKey = (flagged && flagged.key) || null;
  return scheduleTodayKey;
}

function getScheduleTodayKey() {
  return scheduleTodayKey || formatShanghaiTodayKey();
}

function formatOutcomeLabel(outcome) {
  if (!outcome) return null;
  const key = String(outcome).trim().toLowerCase();
  return OUTCOME_LABELS[key] || null;
}

function eventHasScore(event) {
  if (!event) return false;
  if (event.sport === 'tennis') {
    const sets = event.sets;
    return Boolean(
      sets
      && ((Array.isArray(sets.away) && sets.away.length > 0)
        || (Array.isArray(sets.home) && sets.home.length > 0))
    );
  }
  return event.away?.score != null && event.home?.score != null;
}

function eventSideWinner(event, side) {
  if (!event || (side !== 'away' && side !== 'home')) return null;
  const own = side === 'away' ? event.away : event.home;
  const opponent = side === 'away' ? event.home : event.away;
  // Explicit ESPN competitor.winner always wins over derived scores.
  if (own?.winner === true) return true;
  if (own?.winner === false) return false;
  if (opponent?.winner === true) return false;
  if (opponent?.winner === false) return true;
  // Fall back to scores, only for completed events.
  if (event.status !== 'final') return null;
  if (event.sport === 'tennis') {
    const setsWon = event.setsWon || {};
    const ownWon = Number(setsWon[side]);
    const oppWon = Number(setsWon[side === 'away' ? 'home' : 'away']);
    if (Number.isFinite(ownWon) && Number.isFinite(oppWon) && ownWon !== oppWon) {
      return ownWon > oppWon;
    }
    return null;
  }
  const ownScore = Number(own?.score);
  const oppScore = Number(opponent?.score);
  if (own?.score != null && opponent?.score != null
    && Number.isFinite(ownScore) && Number.isFinite(oppScore) && ownScore !== oppScore) {
    return ownScore > oppScore;
  }
  return null;
}

function eventWinnerSide(event) {
  if (eventSideWinner(event, 'away') === true) return 'away';
  if (eventSideWinner(event, 'home') === true) return 'home';
  return null;
}

function formatEventDayLabel(dateKey) {
  const key = String(dateKey || '').trim();
  if (!key) return '';
  const todayKey = getScheduleTodayKey();
  const keyUtc = parseDateKeyUtc(key);
  const todayUtc = parseDateKeyUtc(todayKey);
  if (keyUtc !== null && todayUtc !== null) {
    const diffDays = Math.round((keyUtc - todayUtc) / 86400000);
    if (diffDays === 0) return '今日';
    if (diffDays === 1) return '明日';
    if (diffDays === 2) return '后天';
  }
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(key);
  if (m) return `${m[2]}/${m[3]}`;
  return key;
}

function formatUpcomingLabel(event) {
  if (!event) return '';
  const time = String(event.time || '').trim();
  const dayLabel = formatEventDayLabel(event.dateKey);
  if (dayLabel && time) return `${dayLabel} ${time}`;
  return dayLabel || time || '即将开赛';
}

/* 让手机状态栏颜色跟随当前主题（主题由 cookie 控制，不跟随系统）。 */
function syncThemeColor() {
  if (typeof document === 'undefined') return;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) return;
  const canvas = getComputedStyle(document.documentElement)
    .getPropertyValue('--bg-canvas')
    .trim();
  if (canvas) meta.setAttribute('content', canvas);
}


export {
  ArrowIcon,
  F1TrackVisual,
  TeamLogo,
  cachedLogoUrl,
  COUNTRY_CODE_ZH,
  COUNTRY_NAME_ZH,
  MONTH_LABELS,
  WEEKDAY_SHORT_LABELS,
  TEAM_NAME_ZH,
  TENNIS_PLAYER_NAME_ZH,
  TENNIS_PLAYER_NAME_ZH_BY_KEY,
  TENNIS_WOMEN_PLAYER_NAME_KEYS,
  CITY_NAME_ZH,
  VENUE_TEXT_ZH,
  TEXT_TRANSLATIONS,
  getSportColor,
  getSportName,
  formatMonthLabel,
  formatShortWeekday,
  localizeText,
  normalizePersonNameKey,
  isTennisParticipant,
  formatTennisEnglishName,
  displayTennisPlayerName,
  tennisPlayerNamePair,
  getTennisDivision,
  getTennisPlayerDivision,
  formatTennisDivision,
  formatTennisRound,
  tennisPlayerSeed,
  tennisEventSeedRank,
  compareTennisSeedOrder,
  formatTennisCountry,
  formatTennisPlayerSub,
  COUNTRY_TO_ISO,
  getCountryIso,
  getCountryFlagEmoji,
  FlagIcon,
  isTennisDivisionView,
  countTennisDivisions,
  pickSeededTennisHero,
  displayTeamName,
  displayTeamAbbreviation,
  displayTeamCity,
  displayTeamLabel,
  displayTeamCode,
  displayVenue,
  formatTeamSub,
  formatRecord,
  getEventKicker,
  formatEventStageBadge,
  getEventTitle,
  getEventStory,
  formatTime,
  formatTimezone,
  getSourceSummary,
  hexToRgba,
  OUTCOME_LABELS,
  formatOutcomeLabel,
  eventHasScore,
  eventSideWinner,
  eventWinnerSide,
  formatEventDayLabel,
  formatUpcomingLabel,
  syncThemeColor,
  setScheduleTodayKey,
  getScheduleTodayKey,
};
