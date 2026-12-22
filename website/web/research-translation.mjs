const chinese = /\p{Script=Han}/u;
const translationOptions = { sourceLanguage: 'zh', targetLanguage: 'en' };

export function containsChinese(text) {
  return chinese.test(text);
}

export async function createResearchTranslator() {
  if (!globalThis.Translator || globalThis.navigator?.userActivation?.isActive === false) return null;

  // Search is the user gesture that allows the browser to initialize the language pack.
  // Never send the excerpts to a hosted translation service.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 90_000);
  try {
    return await Translator.create({ ...translationOptions, signal: controller.signal });
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

const sourceUnits={
  "万亿美元":"trillion USD","万亿港元":"trillion HKD","万亿元":"trillion CNY",
  "亿股":"100 million shares","万股":"10,000 shares","亿吨":"100 million tonnes","万吨":"10,000 tonnes",
  "亿港元":"100 million HKD","亿日元":"100 million JPY","亿元":"100 million CNY","百万元":"million CNY","万元":"10,000 CNY",
  "亿美元":"100 million USD","百万美元":"million USD","万美元":"10,000 USD","元/股":"CNY per share",
  "美元":"USD","港元":"HKD","日元":"JPY","元":"CNY","个百分点":"percentage points","基点":"bps","倍":"times"
};
// Chinese magnitude units (万 = 1e4, 亿 = 1e8, 万亿 = 1e12) are converted to English magnitudes before translation,
// so "200亿美元" becomes "USD 20 billion" instead of "200 100 million USD".
const scaledUnits={
  "万亿美元":[1e12,"USD"],"万亿港元":[1e12,"HKD"],"万亿日元":[1e12,"JPY"],"万亿元":[1e12,"CNY"],
  "亿美元":[1e8,"USD"],"亿港元":[1e8,"HKD"],"亿日元":[1e8,"JPY"],"亿元":[1e8,"CNY"],
  "百万美元":[1e6,"USD"],"百万元":[1e6,"CNY"],"万美元":[1e4,"USD"],"万港元":[1e4,"HKD"],"万元":[1e4,"CNY"],
  "亿股":[1e8,"","shares"],"万股":[1e4,"","shares"],"亿吨":[1e8,"","tonnes"],"万吨":[1e4,"","tonnes"],
  "万亿":[1e12,""],"亿":[1e8,""],"万":[1e4,""]
};
const scaledKeys=Object.keys(scaledUnits).sort((a,b)=>b.length-a.length);
const scaledNumber=new Intl.NumberFormat("en-US",{maximumFractionDigits:4});
function scaledAmount(clean) {
  const unit=scaledKeys.find(key=>clean.endsWith(key));
  if (!unit) return null;
  const match=/^([-−+]?)(\d[\d,]*(?:\.\d+)?)((?:\s*[-–—~～至到]\s*\d[\d,]*(?:\.\d+)?)*)$/.exec(clean.slice(0,-unit.length).trim());
  if (!match) return null;
  const [multiplier,currency,noun]=scaledUnits[unit];
  const amounts=[match[2],...match[3].split(/\s*[-–—~～至到]\s*/).filter(Boolean)].map(text=>Number(text.replaceAll(",",""))*multiplier);
  if (!amounts.every(Number.isFinite)) return null;
  const top=Math.max(...amounts);
  const [divisor,word]=top>=1e12?[1e12,"trillion"]:top>=1e9?[1e9,"billion"]:top>=1e6?[1e6,"million"]:[1,""];
  const figures=amounts.map(value=>scaledNumber.format(Number((value/divisor).toPrecision(12)))).join("–");
  return [currency,match[1].replace("−","-")+figures,word,noun].filter(Boolean).join(" ").replace(/^(-|\+) /,"$1");
}
// A range such as "4000—5000亿元" shares one unit, so both ends are scaled together.
const scaledRange="\\d[\\d,]*(?:\\.\\d+)?(?:\\s*[—~～至到]\\s*\\d[\\d,]*(?:\\.\\d+)?)+\\s*(?:"+
  scaledKeys.filter(key=>key.length>1&&key!=="万亿").join("|")+"|万亿(?!\\p{Script=Han})|[万亿](?!\\p{Script=Han}))|";
const orderedUnits = Object.keys(sourceUnits).sort((a, b) => b.length - a.length);
const currencies="USD|CNY|RMB|EUR|GBP|JPY|HKD";
const sourceAmount=new RegExp(
  "\\d{4}年(?:\\d{1,2}月(?:\\d{1,2}日)?)?|\\d{1,2}月(?:\\d{1,2}日)?|\\d{1,2}日|"+
  scaledRange+
  "(?:(?:"+currencies+")\\s+|[$¥€£]\\s*)?[-−+]?\\d+(?:,\\d{3})*(?:\\.\\d+)?(?:[-–]\\d+)*"+
  "(?:\\s*(?:"+orderedUnits.map(key=>key.replace("/","\\/")).join("|")+
  "|[%％]|万亿(?=颗|台|辆|个|人|桶|片|座|套|件|名|家|户|次|条|小时)|[万亿](?=颗|台|辆|个|人|桶|片|座|套|件|名|家|户|次|条|小时)|[万亿](?!\\p{Script=Han})|(?:"+currencies+")\\b))?","gu"
);
const monthNames=new Intl.DateTimeFormat("en-US",{month:"long",timeZone:"UTC"});
function financialTokens(text,bracket=false) {
  const values=[];
  const masked=text.replace(sourceAmount,(raw,offset)=>{
    const clean=raw.trim().replace(/^(?:(\d{4})年)?(\d{1,2})月(?:(\d{1,2})日)?$/,(all,year,month,day)=>{
      if (Number(month)<1 || Number(month)>12) return all;
      if (year && day) return year+"-"+month.padStart(2,"0")+"-"+day.padStart(2,"0");
      return monthNames.format(new Date(Date.UTC(2000,Number(month)-1)))+(day?" "+Number(day):"")+(year?(day?", ":" ")+year:"");
    }).replace(/^(\d{4})年$/,"$1").replace(/^(\d{1,2})日$/,(all,days)=>/^(?:均|移动平均|线)/.test(text.slice(offset+raw.length))?days+"-day":"day "+days).replaceAll("％","%");
    const unit=orderedUnits.find(key => clean.endsWith(key));
    values.push(scaledAmount(clean) ?? (unit?clean.slice(0,-unit.length).trim()+" "+sourceUnits[unit]:clean.replace(/万$/," × 10,000").replace(/亿$/," × 100 million")));
    return bracket?" [987650"+values.length+"] ":" ZXQ"+values.length+"QXZ ";
  });
  return {masked,values};
}
function restoreFinancialPassage(masked, values, rendered, marker) {
  const restored=[];
  const english=rendered.replace(marker,(_,index)=>{
    restored.push(Number(index));
    return values[Number(index)-1] ?? "";
  });
  const remainder=rendered.replace(marker,"");
  const units=/\b(?:trillion|billion|million|thousand|USD|CNY|RMB|EUR|GBP|JPY|HKD|basis points?|percentage points?)\b|%/gi;
  const unboundUnits=(remainder.match(units) ?? []).filter(unit=>!masked.toLowerCase().includes(unit.toLowerCase()));
  if (english.trim() && !containsChinese(english) && restored.length===values.length &&
      restored.every((index,i)=>index===i+1) && !/\d|[$¥€£]/.test(remainder) && !unboundUnits.length) {
    return english.trim().replace(/\s+([,.;:!?])/g,"$1");
  }
  return null;
}

async function translateFinancialPassage(translator, part, signal) {
  for (const bracket of [false, true]) {
    signal.throwIfAborted();
    const {masked,values}=financialTokens(part,bracket);
    const marker=bracket?/\[\s*987650(\d+)\s*\]/g:/ZXQ\s*(\d+)\s*QXZ/gi;
    const rendered=await translator.translate(masked, { signal });
    const english = restoreFinancialPassage(masked, values, rendered, marker);
    if (english !== null) return english;
    if (!values.length) break;
  }
  return null;
}

export async function translateResearchText(translator, text, signal) {
  let omitted = false;
  const paragraphs = [];

  for (const line of text.split('\n')) {
    signal.throwIfAborted();
    const parts = line.match(/[^。！？；]+[。！？；]*|[。！？；]+/g) ?? [line];
    const translated = [];
    for (const part of parts) {
      if (!containsChinese(part)) {
        translated.push(part);
        continue;
      }
      const english = await translateFinancialPassage(translator, part, signal);
      if (english === null) {
        omitted = true;
      } else {
        translated.push(english);
      }
    }
    paragraphs.push(translated.join(' '));
  }
  return { text: paragraphs.join('\n').replace(/\n{3,}/g, '\n\n').trim(), omitted };
}
