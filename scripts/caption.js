// 字幕字符替换（可选）：本次内容需要把某字显示成 emoji/别的字时在这里加映射。
// 例：把「钱」显示成钱袋 → const REPLACEMENTS = { "钱": "💰" };
// 只改渲染文本，不改 ASR 卡片原文；重点词染色游标仍按原文长度推进，否则会错位。
const REPLACEMENTS = {};

function applyReplacements(s) {
  let out = String(s || "");
  for (const [from, to] of Object.entries(REPLACEMENTS)) {
    out = out.split(from).join(to);
  }
  return out;
}

// 重点词（整词染黄 #FFE45C，无底色，不做跟读逐字变色）
const KEYWORDS = [
  "命运", "运气", "正反馈", "顺风顺水", "大财", "温饱",
  "完全不值一提", "真正的成功", "往前走去", "巴掌扇到自己的身上",
];

// 逐行忠实翻译，保持原顺序，不新增观点。
const TRANSLATIONS = {
  "我看了这么多人下来": "Having watched so many people,",
  "自己也验证过": "and having tested it myself too,",
  "我很负责任地跟你讲": "I tell you in all seriousness:",
  "努力在运气面前真的是小小的小小": "effort is nothing at all before luck.",
  "什么是小小的小小": "What do you mean by \"so-so small\"?",
  "完全不值一提": "It isn't worth mentioning at all.",
  "不要听那些成功人士跟你乱说": "Don't listen to successful people talking nonsense",
  "当时多么的努力": "about how hard they worked back then.",
  "实际上当一个人在顺风顺水的时候": "Actually, when a person is sailing smoothly,",
  "命运会用正反馈推着他往前走": "fate pushes them forward with positive feedback.",
  "说白了": "In plain words,",
  "当你走一步有两步三步收入的时候": "when you take one step and earn from two or three,",
  "你就是巴掌扇到自己的身上": "it is you slapping yourself.",
  "你都会让自己往前走去": "And you keep walking forward.",
  "所以千万不要觉得自己没有成功": "So never think you have not succeeded,",
  "没有大财": "or that you have no real fortune,",
  "是因为自己不够努力": "just because you have not worked hard enough.",
  "实际上当我们回头望去就知道": "Actually, looking back, we know",
  "努力很多时候只能让一个人": "that effort most of the time can only keep a person",
  "维持到温饱的状态": "at the level of making a living.",
  "真正的大财": "Real fortune",
  "真正的成功都是运气所致": "and real success all come from luck;",
  "没有运气": "without luck,",
  "很多时候": "many things",
  "很多东西万万不行": "simply don't work.",
};

function normalize(text) {
  return String(text || "").replace(/[\s，。、！？；：,.!?;:“”"']/g, "");
}

function translationFor(text) {
  const clean = normalize(text);
  if (!clean) return "";
  if (TRANSLATIONS[clean]) return TRANSLATIONS[clean];
  const keys = Object.keys(TRANSLATIONS);
  for (const k of keys) {
    if (clean === k || clean.includes(k)) return TRANSLATIONS[k];
  }
  return "";
}

function buildMarks(text) {
  const clean = normalize(text);
  const marks = new Array(clean.length).fill(false);
  KEYWORDS.forEach((word) => {
    const target = normalize(word);
    if (!target) return;
    let from = 0;
    while (from <= clean.length - target.length) {
      const hit = clean.indexOf(target, from);
      if (hit < 0) break;
      for (let i = hit; i < hit + target.length; i++) marks[i] = true;
      from = hit + Math.max(1, target.length);
    }
  });
  return marks;
}

function captionFrom(props) {
  const c = props && props.caption;
  if (!c) return null;
  if (c.content && c.content.words) return c;
  if (typeof c.text === "string") {
    return {
      content: { text: c.text, words: (c.words || []).map((w) => ({ text: w.text })) },
    };
  }
  return null;
}

export default function mount({ root }) {
  let latest = null;
  root.style.cssText = [
    "width:100%", "height:100%", "display:flex", "flex-direction:column",
    "align-items:center", "justify-content:flex-end", "gap:8px",
    "padding-bottom:4px", "box-sizing:border-box", "pointer-events:none",
  ].join(";");

  function render() {
    root.textContent = "";
    const cap = captionFrom(latest);
    if (!cap || !cap.content) return;

    const words = Array.isArray(cap.content.words) ? cap.content.words : [];
    const fullText = words.map((w) => w.text || "").join("") || cap.content.text || "";
    const marks = buildMarks(fullText);
    let cursor = 0;

    const line = document.createElement("div");
    line.style.cssText = [
      "display:flex", "flex-wrap:wrap", "justify-content:center", "align-items:center",
      "max-width:96%", "line-height:1.3", "font-family:'Songti SC','Apple Color Emoji',serif",
      "font-size:54px", "font-weight:700", "color:#FFFFFF",
      "-webkit-text-stroke:3px #000000", "paint-order:stroke fill",
      "text-shadow:0 3px 14px rgba(0,0,0,0.85)",
    ].join(";");

    words.forEach((w) => {
      const raw = String(w.text || "");
      const text = applyReplacements(raw);
      const span = document.createElement("span");
      span.textContent = text;
      let emphasized = false;
      for (let i = 0; i < normalize(raw).length; i++) {
        if (marks[cursor + i]) { emphasized = true; break; }
      }
      cursor += normalize(raw).length;
      if (emphasized) span.style.color = "#FFE45C";
      line.appendChild(span);
    });

    if (!words.length) line.textContent = applyReplacements(fullText);
    root.appendChild(line);

    const english = translationFor(fullText);
    if (english) {
      const enLine = document.createElement("div");
      enLine.textContent = english;
      enLine.style.cssText = [
        "max-width:96%", "text-align:center", "line-height:1.25",
        "font-family:'Songti SC',serif", "font-size:36px", "font-weight:700",
        "color:#FFFFFF", "-webkit-text-stroke:2px #000000", "paint-order:stroke fill",
        "text-shadow:0 2px 10px rgba(0,0,0,0.85)", "word-break:break-word",
      ].join(";");
      root.appendChild(enLine);
    }
  }

  return {
    update({ props }) { latest = props; render(); },
    render,
    dispose() { root.textContent = ""; },
  };
}
