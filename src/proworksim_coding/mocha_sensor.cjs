// Passive observer for the installed CommonJS Mocha runner. No reporter replacement.
const Module = require("module"), fs = require("fs"), crypto = require("crypto");
const load = Module._load, marked = new WeakSet();
function observe(runner, c) {
  const command_id = fs.readFileSync(__dirname + "/active", "utf8").trim();
  const run_id = crypto.randomBytes(16).toString("hex");
  const cases = Object.create(null), started = Date.now()/1000;
  let ambiguous = false;
  const add = state => test => {
    try {
      const key = test.fullTitle();
      if (!key || key in cases) ambiguous = true;
      cases[key] = state;
    } catch { ambiguous = true; }
  };
  runner.on(c.EVENT_TEST_PASS, add("passed"));
  runner.on(c.EVENT_TEST_FAIL, add("failed"));
  runner.on(c.EVENT_TEST_PENDING, add("skipped"));
  runner.once(c.EVENT_RUN_END, () => {
    try {
      if (ambiguous) return;
      const dest = __dirname + "/" + run_id + ".json";
      const report = {command_id,run_id,started,ended:Date.now()/1000,framework:"mocha",
        cases,collection_errors:[],collected:runner.total,collect_only:!!runner._opts?.dryRun,
        exit:runner.failures ? 1 : 0};
      fs.writeFileSync(dest+".part", JSON.stringify(report), {flag:"wx"});
      fs.renameSync(dest+".part", dest);
    } catch {}
  });
}
Module._load = function(request, parent, ...rest) {
  const value = load.call(this,request,parent,...rest);
  if (typeof value === "function" && /(?:^|\/)runner(?:\.js)?$/.test(request)
      && parent?.filename?.includes("/mocha/") && !marked.has(value)) {
    try {
      const c = value.constants, run = value.prototype.run;
      if (c?.EVENT_RUN_END && c.EVENT_TEST_PASS && c.EVENT_TEST_FAIL && c.EVENT_TEST_PENDING && typeof run === "function") {
        value.prototype.run = function(...args) {
          try { observe(this,c); } catch {}
          return run.apply(this,args);
        };
        marked.add(value);
      }
    } catch {}
  }
  return value;
};
