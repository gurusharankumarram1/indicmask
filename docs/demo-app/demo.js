// indicmask demo: runs the built TypeScript package in the page. The text is
// never sent anywhere and never stored.
import { Analyzer, Masker, VERSION } from "./indicmask.js";

const SAMPLES = {
  hinglish:
    "Hi, mera naam Priya Pinto hai. Mera number 98765 43210 hai aur UPI priya.p@okaxis hai. " +
    "Refund ke liye PAN ABCPE1234F bhej diya. Kal 10 baje call karna, thanks!",
  hindi:
    "नमस्ते, मेरा नाम सुनीता देवी है। मेरा मोबाइल नंबर ९८७६५ ४३२१० है " +
    "और आधार २३४५ ६७८९ ०१२४ है। कृपया कल सुबह फोन करें।",
  log:
    "2026-12-01T10:15:02Z INFO payment ok user=ravi.kumar@example.com upi=9876543210@ybl\n" +
    "2026-12-01T10:15:04Z WARN card declined card=4111 1111 1111 1111 attempt=2\n" +
    "2026-12-01T10:15:07Z INFO kyc verified pan=ABCPE1234F ifsc=SBIN0001234 status=ok",
  kyc:
    "Name: Farhan Mehta\n" +
    "Father's name: Sameer Mehta\n" +
    "Date of birth: 24/11/1990\n" +
    "Mobile: +91 98765 43210\n" +
    "Aadhaar: 2345 6789 0124\n" +
    "PAN: ABCPE1234F\n" +
    "Address: Model Town, pincode 560001",
  spoken:
    "Agent: aapka mobile number bataiye.\n" +
    "Customer: mera number nau aath saat chhe paanch chaar teen do ek shunya hai.\n" +
    "Agent: aur aadhaar?\n" +
    "Customer: do teen chaar paanch chhe saat aath nau shunya ek do chaar.",
  clean:
    "Namaste team, release 2.4 ka QA complete ho gaya hai. p95 latency 120 ms se 95 ms ho " +
    "gayi. Sprint me 34 of 40 points close hue. Kal standup 10:30 baje hoga, demo Friday ko.",
};

// hash and fake need a key: a random one for this page only, never stored.
const KEY = crypto.getRandomValues(new Uint8Array(32));
const analyzer = new Analyzer();
const maskers = new Map();

const input = document.getElementById("input");
const strategy = document.getElementById("strategy");
const findingsBody = document.getElementById("findings");
const summary = document.getElementById("summary");
const output = document.getElementById("output");

function masker(name) {
  if (!maskers.has(name)) maskers.set(name, new Masker({ analyzer, strategy: name, secret: KEY }));
  return maskers.get(name);
}

const ALNUM = /[\p{L}\p{N}]/u;

// A partial preview, as the partial strategy shows it: never the whole value.
function preview(finding, value) {
  if (finding.reasons.includes("transcript:spoken_number")) return "(number in words)";
  if (finding.entity === "EMAIL" || finding.entity === "UPI") {
    return `${value.slice(0, 1)}***${value.slice(value.lastIndexOf("@"))}`;
  }
  if (finding.entity === "NAME") {
    return value
      .split(/\s+/u)
      .map((word) => `${Array.from(word)[0]}.`)
      .join(" ");
  }
  const chars = Array.from(value);
  const total = chars.filter((c) => ALNUM.test(c)).length;
  let left = total >= 10 ? 4 : 2;
  for (let i = chars.length - 1; i >= 0; i -= 1) {
    if (!ALNUM.test(chars[i])) continue;
    if (left > 0) left -= 1;
    else chars[i] = "X";
  }
  return chars.join("");
}

function cell(text) {
  const td = document.createElement("td");
  td.textContent = text;
  return td;
}

let run = 0;

async function update() {
  const current = (run += 1);
  const text = input.value;
  const result = await masker(strategy.value).maskAsync(text);
  if (current !== run) return; // a newer update is on its way
  const rows = result.findings.map((finding) => {
    const row = document.createElement("tr");
    row.append(
      cell(finding.entity),
      cell(preview(finding, finding.valueIn(text))),
      cell(finding.score.toFixed(2)),
    );
    return row;
  });
  findingsBody.replaceChildren(...rows);
  const count = result.findings.length;
  summary.textContent =
    count === 0 ? "No personal data found." : `${count} finding${count === 1 ? "" : "s"}.`;
  output.textContent = result.text;
  document.body.dataset.updates = String(current);
}

function show(error) {
  summary.textContent = `Error: ${error instanceof Error ? error.name : "unknown"}`;
}

for (const button of document.querySelectorAll("button[data-sample]")) {
  button.addEventListener("click", () => {
    input.value = SAMPLES[button.dataset.sample];
    update().catch(show);
  });
}
input.addEventListener("input", () => update().catch(show));
strategy.addEventListener("change", () => update().catch(show));

document.getElementById("version").textContent = `indicmask ${VERSION}`;
input.value = SAMPLES.hinglish;
update()
  .catch(show)
  .finally(() => {
    document.body.dataset.ready = "true";
  });
