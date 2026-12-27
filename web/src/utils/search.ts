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

export const REGION_LABELS: Record<string, string> = {
  ALL: "ALL (全サーバー)",
  JP1: "JP1",
  KR: "KR",
  EUW1: "EUW1",
  NA1: "NA1",
};

export function buildDataPath(patch: string, region?: string | null): string {
  if (!region || region === "ALL") {
    return `/data/${patch}`;
  }
  return `/data/${patch}/regions/${region}`;
}

const CHAMPION_ALIASES: Record<string, string[]> = {
  MonkeyKing: ["wukong", "ウーコン", "ごくう", "悟空", "さる", "猿"],
  Leblanc: ["lb", "leblanc", "ルブ"],
  Warwick: ["ww", "おおかみ", "狼"],
  MissFortune: ["mf", "エムエフ", "フォーチュン"],
  TwistedFate: ["tf", "ティーエフ", "フェイト"],
  JarvanIV: ["j4", "jv", "ジャーヴァン4", "じゃーばん"],
  MasterYi: ["yi", "マイ"],
  AurelionSol: ["asol", "オレソル"],
  TahmKench: ["tk", "タムケン"],
  Gangplank: ["gp", "ガンプラ"],
  DrMundo: ["mundo", "ムンド"],
  XinZhao: ["xin", "ジャオ"],
  LeeSin: ["lee", "リー"],
  Blitzcrank: ["blitz", "ブリッツ"],
  Nautilus: ["naut", "ノーチ"],
  Volibear: ["voli", "ボリ"],
  Mordekaiser: ["morde", "モルデ"],
  Heimerdinger: ["heimer", "ハイマー"],
  Vladimir: ["vlad", "ブラッド", "ヴラッド"],
  Tryndamere: ["trynd", "トリン"],
  Fiddlesticks: ["fiddle", "フィドル"],
  Cassiopeia: ["cass", "カシ"],
  Katarina: ["kata", "カタ"],
  Kassadin: ["kassa", "カサ"],
  Malzahar: ["malz", "マルザ"],
  Malphite: ["malph", "マルファ"],
  Aphelios: ["aphe", "アフェ"],
  Ezreal: ["ez", "エズ"],
  Caitlyn: ["cait", "ケイト"],
  Tristana: ["tris", "トリス"],
  Evelynn: ["eve", "イヴリン", "エヴリン"],
  Sejuani: ["seju", "セジュ"],
  Lissandra: ["lissa", "リサ"],
  Nidalee: ["nida", "ニダ"],
  Hecarim: ["heca", "ヘカ"],
  Nocturne: ["noc", "ノク"],
  Renekton: ["renek", "レネク", "ワニ", "わに"],
  Nasus: ["いぬ", "犬"],
  Anivia: ["とり", "鳥"],
  Azir: ["はと", "鳩"],
  Yuumi: ["ねこ", "猫"],
  Twitch: ["ねずみ", "ネズミ"],
  Teemo: ["ちーも", "チーモ"],
  KSante: ["ksante", "カサンテ"],
  Khazix: ["khazix", "k6", "カジ"],
  Kaisa: ["kaisa", "カイサ"],
  Chogath: ["cho", "チョガス"],
  KogMaw: ["kog", "コグ"],
  Velkoz: ["vel", "ヴェルコズ", "ベルコズ"],
  RekSai: ["rek", "レクサイ"],
  Belveth: ["bel", "ベルヴェス", "べるべす"],
  Nunu: ["ヌヌ"],
  Renata: ["レナータ"],
  Seraphine: ["sera", "セラ"],
  Samira: ["サミラ"],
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

const SMALL_KANA_MAP: Record<string, string> = {
  ァ: "ア",
  ィ: "イ",
  ゥ: "ウ",
  ェ: "エ",
  ォ: "オ",
  ャ: "ヤ",
  ュ: "ユ",
  ョ: "ヨ",
  ッ: "ツ",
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

function foldSmallKana(text: string): string {
  return text.replace(/[ァィゥェォャュョッ]/g, (ch) => SMALL_KANA_MAP[ch] ?? ch);
}

function relaxKana(text: string): string {
  return foldSmallKana(text).replace(/ー/g, "");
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

export function scoreChampionMatch(query: string, name: string, key: string): number {
  const normQuery = normalizeSearchText(query);
  if (!normQuery) return 100;

  const normName = normalizeSearchText(name);
  const normKey = normalizeSearchText(key);
  const aliases = CHAMPION_ALIASES[key] ?? [];
  const normAliases = aliases.map((a) => normalizeSearchText(a)).filter(Boolean);

  if (normName === normQuery || normKey === normQuery || normAliases.includes(normQuery)) {
    return 100;
  }

  let best = 0;

  if (normName.startsWith(normQuery) || normKey.startsWith(normQuery)) {
    best = Math.max(best, 90);
  }

  for (const alias of normAliases) {
    const isShortAscii = /^[a-z0-9]+$/.test(alias) && alias.length <= 3;
    if (isShortAscii) {
      if (normQuery.length >= 2 && alias.startsWith(normQuery)) {
        best = Math.max(best, 80);
      }
    } else {
      if (alias.startsWith(normQuery)) {
        best = Math.max(best, 80);
      } else if (alias.length >= 4 && normQuery.length >= 2 && alias.includes(normQuery)) {
        best = Math.max(best, 55);
      }
    }
  }

  const isAsciiQuery = /^[a-z0-9]+$/.test(normQuery);
  if (isAsciiQuery && normQuery.length >= 2) {
    const romaQuery = normalizeRomajiInput(normQuery);
    const romaName = katakanaToRomaji(name);
    if (romaName.startsWith(romaQuery)) {
      best = Math.max(best, 75);
    } else if (romaName.includes(romaQuery)) {
      best = Math.max(best, 45);
    }
  }

  if (normName.includes(normQuery) || normKey.includes(normQuery)) {
    best = Math.max(best, 65);
  }

  if (normQuery.length >= 2) {
    const relaxedQuery = relaxKana(normQuery);
    const relaxedName = relaxKana(normName);
    if (relaxedQuery && relaxedName.includes(relaxedQuery)) {
      best = Math.max(best, 55);
    }
  }

  return best;
}

export function matchesChampion(query: string, name: string, key: string): boolean {
  return scoreChampionMatch(query, name, key) > 0;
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
    case "?":
      return "bg-slate-50 text-slate-400 border-slate-200 border-dashed";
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
