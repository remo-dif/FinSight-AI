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

const [outputDirectory, ...baselineReports] = process.argv.slice(2);
const weightsFile = new URL("./playwright-shard-weights.json", import.meta.url);
if (baselineReports.length) {
  // Average each group's cumulative duration across the reports where it ran.
  const samples = new Map();
  for (const report of baselineReports) {
    for (const [key, { duration }] of groups(JSON.parse(readFileSync(report, "utf8")))) {
      const durations = samples.get(key) ?? [];
      durations.push(duration);
      samples.set(key, durations);
    }
  }
  const timings = [...samples]
    .map(([key, durations]) => [key, Math.ceil(durations.reduce((sum, duration) => sum + duration, 0) / durations.length / 1000)])
    .sort(([a], [b]) => a.localeCompare(b));
  writeFileSync(weightsFile, JSON.stringify(Object.fromEntries(timings), null, 2) + "\n");
}

const timings = JSON.parse(readFileSync(weightsFile, "utf8"));
const fullSuite = discover();
const known = Object.values(timings).filter(seconds => seconds > 0).sort((a, b) => a - b);
const fallback = known[Math.floor(known.length / 2)] ?? 1;
const projects = new Map();
for (const key of fullSuite.keys()) {
  const project = key.slice(0, key.indexOf(" › "));
  const entries = projects.get(project) ?? [];
  entries.push({ key, seconds: timings[key] ?? fallback });
  projects.set(project, entries);
}

const emptyShards = () => Array.from({ length: shardCount }, () => ({ seconds: 0, keys: [] }));
const byLoad = (a, b) => a.seconds - b.seconds || a.keys.length - b.keys.length;
const shards = emptyShards();
for (const [, entries] of [...projects].sort(([a], [b]) => a.localeCompare(b))) {
  // Spread each browser's work so timing changes in one project affect both runners.
  const projectShards = emptyShards();
  entries.sort((a, b) => b.seconds - a.seconds || a.key.localeCompare(b.key));
  for (const { key, seconds } of entries) {
    const shard = projectShards.reduce((a, b) => byLoad(a, b) <= 0 ? a : b);
    shard.keys.push(key);
    shard.seconds += seconds;
  }
  const lightestFirst = [...shards].sort(byLoad);
  projectShards.sort((a, b) => byLoad(b, a));
  for (const [index, projectShard] of projectShards.entries()) {
    lightestFirst[index].keys.push(...projectShard.keys);
    lightestFirst[index].seconds += projectShard.seconds;
  }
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
