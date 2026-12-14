import type { Role, RoleFilterValue, Tier } from "../types/stats";

export const ALL_ROLES: Role[] = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"];

export const ROLE_SHORT_LABELS: Record<RoleFilterValue, string> = {
  ALL: "ALL",
  TOP: "TOP",
  JUNGLE: "JG",
  MIDDLE: "MID",
  BOTTOM: "BOT",
  UTILITY: "SUP",
};

export const ROLE_JA_LABELS: Record<Role, string> = {
  TOP: "トップ",
  JUNGLE: "ジャングル",
  MIDDLE: "ミッド",
  BOTTOM: "ボット",
  UTILITY: "サポート",
};

const CHAMPION_ALIASES: Record<string, string[]> = {
  MissFortune: ["mf", "エムエフ"],
  TwistedFate: ["tf", "ティーエフ"],
  JarvanIV: ["j4", "じゃーばん", "ジャーバン4"],
  MasterYi: ["yi", "マイ"],
  AurelionSol: ["asol", "オレソル"],
  TahmKench: ["tk", "タムケン"],
  LeBlanc: ["lb", "ルブ"],
  Gangplank: ["gp"],
  Blitzcrank: ["ブリッツ"],
  Mordekaiser: ["モルデ"],
  Heimerdinger: ["ハイマー"],
  Vladimir: ["ブラッド"],
  Tryndamere: ["トリン"],
  Fiddlesticks: ["フィドル"],
  Cassiopeia: ["カシ"],
  KSante: ["カサンテ"],
  Khazix: ["カジ", "かじっくす"],
  KhaZix: ["カジ", "かじっくす"],
  Chogath: ["チョガス"],
  KogMaw: ["コグ"],
  Velkoz: ["ヴェルコズ", "ベルコズ"],
  RekSai: ["レクサイ"],
  Nunu: ["ヌヌ"],
  Renata: ["レナータ"],
  Belveth: ["ベルヴェス", "べるべす"],
};

const KATAKANA_DIGRAPHS: Record<string, string> = {
  キャ: "kya", キュ: "kyu", キョ: "kyo",
  シャ: "sha", シュ: "shu", ショ: "sho",
  チャ: "cha", チュ: "chu", チョ: "cho",
  ニャ: "nya", ニュ: "nyu", ニョ: "nyo",
  ヒャ: "hya", ヒュ: "hyu", ヒョ: "hyo",
  ミャ: "mya", ミュ: "myu", ミョ: "myo",
  リャ: "rya", リュ: "ryu", リョ: "ryo",
  ギャ: "gya", ギュ: "gyu", ギョ: "gyo",
  ジャ: "ja", ジュ: "ju", ジョ: "jo",
  ヂャ: "ja", ヂュ: "ju", ヂョ: "jo",
  ビャ: "bya", ビュ: "byu", ビョ: "byo",
  ピャ: "pya", ピュ: "pyu", ピョ: "pyo",
  ファ: "fa", フィ: "fi", フェ: "fe", フォ: "fo",
  ティ: "ti", ディ: "di", デュ: "dyu",
  ウィ: "wi", ウェ: "we", ウォ: "wo",
  ヴァ: "ba", ヴィ: "bi", ヴェ: "be", ヴォ: "bo",
  トゥ: "tu", ドゥ: "du",
  シェ: "she", ジェ: "je", チェ: "che",
  ツァ: "tsa", ツィ: "tsi", ツェ: "tse", ツォ: "tso",
};

const KATAKANA_SINGLE: Record<string, string> = {
  ア: "a", イ: "i", ウ: "u", エ: "e", オ: "o",
  カ: "ka", キ: "ki", ク: "ku", ケ: "ke", コ: "ko",
  サ: "sa", シ: "shi", ス: "su", セ: "se", ソ: "so",
  タ: "ta", チ: "chi", ツ: "tsu", テ: "te", ト: "to",
  ナ: "na", ニ: "ni", ヌ: "nu", ネ: "ne", ノ: "no",
  ハ: "ha", ヒ: "hi", フ: "fu", ヘ: "he", ホ: "ho",
  マ: "ma", ミ: "mi", ム: "mu", メ: "me", モ: "mo",
  ヤ: "ya", ユ: "yu", ヨ: "yo",
  ラ: "ra", リ: "ri", ル: "ru", レ: "re", ロ: "ro",
  ワ: "wa", ヲ: "o", ン: "n",
  ガ: "ga", ギ: "gi", グ: "gu", ゲ: "ge", ゴ: "go",
  ザ: "za", ジ: "ji", ズ: "zu", ゼ: "ze", ゾ: "zo",
  ダ: "da", ヂ: "ji", ヅ: "zu", デ: "de", ド: "do",
  バ: "ba", ビ: "bi", ブ: "bu", ベ: "be", ボ: "bo",
  パ: "pa", ピ: "pi", プ: "pu", ペ: "pe", ポ: "po",
  ヴ: "bu",
  ァ: "a", ィ: "i", ゥ: "u", ェ: "e", ォ: "o",
  ャ: "ya", ュ: "yu", ョ: "yo",
};

function toKatakanaNormalized(input: string): string {
  return input
    .trim()
    .replace(/[\u3041-\u3096]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) + 0x60))
    .replace(/Ⅳ/g, "4")
    .replace(/Ⅲ/g, "3")
    .replace(/Ⅱ/g, "2")
    .replace(/Ⅰ/g, "1")
    .toLowerCase()
    .replace(/[\s・'’\-_.=＝&＆]/g, "");
}

function foldKanaVariants(text: string): string {
  return text
    .replace(/ヴァ/g, "バ")
    .replace(/ヴィ/g, "ビ")
    .replace(/ヴェ/g, "ベ")
    .replace(/ヴォ/g, "ボ")
    .replace(/ヴ/g, "ブ");
}

function katakanaToRomaji(kata: string): string {
  const clean = foldKanaVariants(toKatakanaNormalized(kata)).replace(/ー/g, "");
  let out = "";
  let doubleNext = false;

  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    if (ch === "ッ") {
      doubleNext = true;
      continue;
    }

    const pair = clean.slice(i, i + 2);
    let roma = KATAKANA_DIGRAPHS[pair];
    if (roma) {
      i += 1;
    } else {
      roma = KATAKANA_SINGLE[ch] ?? ch;
    }

    if (doubleNext && roma.length > 0 && /^[a-z]/.test(roma)) {
      out += roma[0];
    }
    doubleNext = false;
    out += roma;
  }

  return normalizeRomajiInput(out);
}

function normalizeRomajiInput(input: string): string {
  return input
    .toLowerCase()
    .replace(/[\s\-_.']/g, "")
    .replace(/l/g, "r")
    .replace(/si/g, "shi")
    .replace(/sy/g, "sh")
    .replace(/ti/g, "chi")
    .replace(/ty/g, "ch")
    .replace(/tu/g, "tsu")
    .replace(/hu/g, "fu")
    .replace(/zi/g, "ji")
    .replace(/jy/g, "j")
    .replace(/v/g, "b")
    .replace(/ou/g, "o")
    .replace(/oo/g, "o");
}

export function normalizeSearchText(input: string): string {
  return foldKanaVariants(toKatakanaNormalized(input));
}

export function matchesChampion(query: string, name: string, key: string): boolean {
  const normQuery = normalizeSearchText(query);
  if (!normQuery) return true;

  const normName = normalizeSearchText(name);
  const normKey = normalizeSearchText(key);

  if (normName.includes(normQuery) || normKey.includes(normQuery)) {
    return true;
  }

  // Strip prolonged sound mark 'ー' for 2+ char queries (e.g., 'りしん' -> 'リー・シン')
  if (normQuery.length >= 2) {
    const noBarQuery = normQuery.replace(/ー/g, "");
    const noBarName = normName.replace(/ー/g, "");
    if (noBarQuery && noBarName.includes(noBarQuery)) {
      return true;
    }
  }

  // IME-off Romaji match against Japanese Katakana name (e.g. 'keitorin' -> 'ケイトリン')
  if (/^[a-z0-9]+$/.test(normQuery) && normQuery.length >= 2) {
    const romaQuery = normalizeRomajiInput(normQuery);
    const romaName = katakanaToRomaji(name);
    if (romaName.includes(romaQuery)) {
      return true;
    }
  }

  // Common Japanese LoL abbreviations
  const aliases = CHAMPION_ALIASES[key];
  if (aliases) {
    for (const alias of aliases) {
      if (normalizeSearchText(alias).includes(normQuery) || normQuery === normalizeSearchText(alias)) {
        return true;
      }
    }
  }

  return false;
}

export function championIconUrl(version: string, image: string): string {
  return `https://ddragon.leagueoflegends.com/cdn/${version}/img/champion/${image}`;
}

export function itemIconUrl(version: string, itemId: number): string {
  return `https://ddragon.leagueoflegends.com/cdn/${version}/img/item/${itemId}.png`;
}

export function spellIconUrl(version: string, image: string): string {
  return `https://ddragon.leagueoflegends.com/cdn/${version}/img/spell/${image}`;
}

export function runeIconUrl(icon: string): string {
  return `https://ddragon.leagueoflegends.com/cdn/img/${icon}`;
}

export function tierBadgeClass(tier: Tier): string {
  switch (tier) {
    case "S+":
      return "bg-amber-50 text-amber-800 border-amber-300";
    case "S":
      return "bg-blue-50 text-blue-700 border-blue-200";
    case "A":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "B":
      return "bg-slate-100 text-slate-700 border-slate-200";
    case "C":
      return "bg-orange-50 text-orange-700 border-orange-200";
    case "D":
      return "bg-rose-50 text-rose-700 border-rose-200";
  }
}

export function winRateTextClass(winRate: number): string {
  if (winRate >= 52.0) return "text-blue-600 font-semibold";
  if (winRate >= 50.0) return "text-emerald-600 font-medium";
  if (winRate >= 48.5) return "text-slate-700";
  return "text-rose-600";
}

export function formatRelativeTime(isoDate: string): string {
  const ts = Date.parse(isoDate);
  if (Number.isNaN(ts)) return isoDate;
  const diffMin = Math.max(0, Math.floor((Date.now() - ts) / 60000));
  if (diffMin < 1) return "たった今";
  if (diffMin < 60) return `${diffMin}分前`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}時間前`;
  const diffDay = Math.floor(diffHr / 24);
  return `${diffDay}日前`;
}
