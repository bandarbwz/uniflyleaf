export const MAX_BYTES = 2 * 1024 * 1024;
export const MAX_UPLOADS = 16;

export async function fileType(file) {
  if (!file || file.size < 1) return null;
  if (file.size > MAX_BYTES) throw Error("The file is larger than 2 MB.");
  const bytes = new Uint8Array(await file.slice(0, 16).arrayBuffer());
  const begins = (n) => n.every((v, i) => v === bytes[i]);
  if (begins([37, 80, 68, 70, 45])) return "application/pdf";
  if (begins([137, 80, 78, 71, 13, 10, 26, 10])) return "image/png";
  if (begins([255, 216, 255])) return "image/jpeg";
  if (/\.txt$/i.test(file.name) && !bytes.includes(0)) return "text/plain";
  throw Error("Choose a valid PDF, PNG, JPEG or TXT file.");
}
export function listSources(base, changes) {
  const seeded = new Map(base.map(source => [source.id, source]));
  for (const change of changes) seeded.set(change.id, {...(seeded.get(change.id) || {}),...change});
  return [...seeded.values()].filter(source => source.status !== "removed");
}
const stop = new Set("a an i my me you our the do did how can may is are was were to in on at for as about what which when with this of and or if from need does will please city university malaysia student handbook exact page cite source".split(" "));
const equivalence = {
  classes:"class", subjects:"subject", course:"subject", courses:"subject", enrol:"register",
  enroll:"register", registration:"register", registered:"register", register:"register",
  examinations:"exam", examination:"exam", exams:"exam", hours:"hour", credits:"credit",
  fees:"fee", charges:"fee", attend:"attendance", attended:"attendance", attending:"attendance",
  payments:"payment", instalment:"installment", instalments:"installment", installments:"installment",
};
function tokens(s) {
  return (String(s).toLowerCase().match(/[\p{L}\p{N}]{2,}/gu) || [])
    .filter(word => !stop.has(word)).map(word => equivalence[word] || word);
}
export function findEvidence(question, sources) {
  const terms = [...new Set(tokens(question))].slice(0, 18);
  if (!terms.length) return [];
  const found = [];
  for (const source of sources.filter(item => ["published","draft","in_review","approved"].includes(item.status))) {
    for (const page of source.pages || []) {
      const words = String(page.text).replace(/\s+/g, " ").trim().split(" ");
      if (words.join("").length < 22) continue;
      for (let i = 0; i < words.length; i += 29) {
        const text = words.slice(i, i + 59).join(" ");
        const local = new Set(tokens(text));
        const score = terms.filter(term => local.has(term)).length;
        const needed = terms.length > 6 ? 3 : terms.length > 2 ? 2 : terms.length;
        if (score < needed) continue;
        found.push({source, page:page.page, text, score:score * 10 + Math.min(2,terms.filter(t => tokens(source.title).includes(t)).length)});
      }
    }
  }
  const seen = new Set();
  return found.sort((a,b) => b.score-a.score).filter(hit => {
    const k=hit.source.id + ":" + (hit.page ?? "");
    if(seen.has(k)) return false;
    seen.add(k);
    return true;
  }).slice(0, 2);
}
