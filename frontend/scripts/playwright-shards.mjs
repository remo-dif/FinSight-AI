import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";

const cli = createRequire(import.meta.url).resolve("@playwright/test/cli");
const shardCount = 2;

function groups(report) {
  const result = new Map();
  function visit(suite) {
    for (const spec of suite.specs ?? []) {
      for (const test of spec.tests) {
        const key = `[${test.projectName}] › ${spec.file}`;
        const group = result.get(key) ?? { ids: [], duration: 0 };
        group.ids.push(JSON.stringify([test.projectName, spec.file, spec.id]));
        group.duration += test.results.reduce((total, attempt) => total + Math.max(0, attempt.duration), 0);
        result.set(key, group);
      }
    }
    (suite.suites ?? []).forEach(visit);
  }
  report.suites.forEach(visit);
  return result;
}

function discover(...args) {
  const output = execFileSync(process.execPath, [cli, "test", "--list", "--reporter=json", ...args], {
    encoding: "utf8",
    maxBuffer: 8 * 1024 * 1024,
    env: { ...process.env, PLAYWRIGHT_JSON_OUTPUT_FILE: "", PLAYWRIGHT_JSON_OUTPUT_NAME: "" },
  });
  return groups(JSON.parse(output));
}

const [outputDirectory, baselineReport] = process.argv.slice(2);
const weightsFile = new URL("./playwright-shard-weights.json", import.meta.url);
if (baselineReport) {
  // Regenerate weights from a merged Playwright JSON report.
  const timings = [...groups(JSON.parse(readFileSync(baselineReport, "utf8")))]
    .map(([key, group]) => [key, Math.ceil(group.duration / 1000)])
    .sort(([a], [b]) => a.localeCompare(b));
  writeFileSync(weightsFile, JSON.stringify(Object.fromEntries(timings), null, 2) + "\n");
}

const timings = JSON.parse(readFileSync(weightsFile, "utf8"));
const fullSuite = discover();
const known = Object.values(timings).filter(seconds => seconds > 0).sort((a, b) => a - b);
const fallback = known[Math.floor(known.length / 2)] ?? 1;
const planned = [...fullSuite.keys()]
  .map(key => ({ key, seconds: timings[key] ?? fallback }))
  .sort((a, b) => b.seconds - a.seconds || a.key.localeCompare(b.key));
const shards = Array.from({ length: shardCount }, () => ({ seconds: 0, keys: [] }));

for (const { key, seconds } of planned) {
  const shard = shards.reduce((lightest, candidate) =>
    candidate.seconds < lightest.seconds ||
    (candidate.seconds === lightest.seconds && candidate.keys.length < lightest.keys.length)
      ? candidate : lightest);
  shard.keys.push(key);
  shard.seconds += seconds;
}

mkdirSync(outputDirectory, { recursive: true });
const expected = new Set([...fullSuite.values()].flatMap(group => group.ids));
const seen = new Set();
for (const [index, shard] of shards.entries()) {
  const list = join(outputDirectory, `shard-${index + 1}.txt`);
  writeFileSync(list, shard.keys.join("\n") + "\n");
  const selected = [...discover("--test-list", list).values()].flatMap(group => group.ids);
  if (!selected.length) throw new Error(`Shard ${index + 1} selects no tests`);
  for (const id of selected) {
    if (!expected.has(id) || seen.has(id)) throw new Error(`Invalid or duplicate test: ${id}`);
    seen.add(id);
  }
  console.log(`Shard ${index + 1}: ${selected.length} tests, ${shard.seconds}s estimated cumulative test time`);
}
if (seen.size !== expected.size) {
  throw new Error(`Shard lists cover ${seen.size} of ${expected.size} tests`);
}
