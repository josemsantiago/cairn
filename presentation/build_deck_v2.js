// Cairn technical overview, short version (v2). Build:
//   NODE_PATH=<dir with pptxgenjs>/node_modules node presentation/build_deck_v2.js
const pptxgen = require("pptxgenjs");
const p = new pptxgen();
p.layout = "LAYOUT_WIDE"; // 13.33 x 7.5

// One meaning per color: teal model work, navy program step, green check passed,
// amber a person decides, red stop, blue Jira and GitHub.
const NAVY = "0F2A43", NAVY2 = "0A1C2E", NAVYCARD = "16314C", TEAL = "16B8A6", CYAN = "63D3C4",
      INK = "17232E", SL = "55667A", MUTE = "8C9BA8", LIGHT = "FFFFFF", PANEL = "EEF3F7",
      LINE = "D6E0E8", GREEN = "2BA866", AMBER = "D9952C", RED = "D2463F", BLUE = "2D6CDF",
      LC = "8596A5", SOFT = "C7D4DE";
const BODY = "Calibri", MONO = "Courier New";

const sh = () => ({ type: "outer", color: "15242F", blur: 6, offset: 2, angle: 90, opacity: 0.2 });
const tb = (s, t, o) => s.addText(t, Object.assign({ isTextBox: true, fontFace: BODY, margin: 0 }, o));
function rect(s, x, y, w, h, fill, o = {}) {
  const opt = { x, y, w, h, rectRadius: o.r || 0.08, fill: { color: fill },
    line: o.border ? { color: o.border, width: 1 } : { type: "none" } };
  if (!o.flat) opt.shadow = sh();
  s.addShape(p.ShapeType.roundRect, opt);
}
function node(s, x, y, w, h, fill, text, o = {}) {
  rect(s, x, y, w, h, fill, o);
  tb(s, text, { x: x + 0.08, y, w: w - 0.16, h, align: o.align || "center", valign: "middle",
    fontSize: o.fs || 13, bold: o.bold !== false, color: o.color || LIGHT, fontFace: o.mono ? MONO : BODY });
}
const circ = (s, x, y, d, fill) => s.addShape(p.ShapeType.ellipse, { x, y, w: d, h: d, fill: { color: fill }, line: { type: "none" } });
function seg(s, x, y, w, h, o = {}) {
  const ln = { color: o.color || LC, width: o.width || 1.75 };
  if (o.end) ln.endArrowType = "triangle";
  if (o.begin) ln.beginArrowType = "triangle";
  s.addShape(p.ShapeType.line, { x, y, w, h, line: ln });
}
const hA = (s, x1, x2, y, o = {}) => x2 >= x1 ? seg(s, x1, y, x2 - x1, 0, { ...o, end: !o.plain }) : seg(s, x2, y, x1 - x2, 0, { ...o, begin: !o.plain });
const vA = (s, x, y1, y2, o = {}) => y2 >= y1 ? seg(s, x, y1, 0, y2 - y1, { ...o, end: !o.plain }) : seg(s, x, y2, 0, y1 - y2, { ...o, begin: !o.plain });
function code(s, x, y, w, h, text, fs) {
  rect(s, x, y, w, h, NAVY2, { flat: true, r: 0.05 });
  tb(s, "IN CODE", { x: x + 0.18, y: y + 0.09, w: 2, h: 0.22, fontSize: 9, bold: true, color: MUTE, charSpacing: 1 });
  tb(s, text, { x: x + 0.18, y: y + 0.36, w: w - 0.3, h: h - 0.44, fontSize: fs || 10.5, color: CYAN, fontFace: MONO, valign: "top", lineSpacingMultiple: 1.1 });
}
function header(s, n, kicker, title, dark) {
  s.background = { color: dark ? NAVY : LIGHT };
  tb(s, kicker.toUpperCase(), { x: 0.6, y: 0.42, w: 9, h: 0.3, fontSize: 12, bold: true, color: TEAL, charSpacing: 2 });
  tb(s, `${n} / 12`, { x: 11.7, y: 0.42, w: 1.0, h: 0.3, fontSize: 11, color: dark ? MUTE : SL, align: "right" });
  tb(s, title, { x: 0.6, y: 0.72, w: 12.1, h: 0.75, fontSize: 28, bold: true, color: dark ? LIGHT : INK });
}
function legend(s, items, x, y) {
  let cx = x;
  items.forEach(([col, label]) => {
    s.addShape(p.ShapeType.roundRect, { x: cx, y: y + 0.06, w: 0.2, h: 0.2, rectRadius: 0.04, fill: { color: col }, line: { type: "none" } });
    tb(s, label, { x: cx + 0.28, y, w: 1.6, h: 0.32, fontSize: 11, color: SL, valign: "middle" });
    cx += 0.28 + label.length * 0.075 + 0.35;
  });
}
const label = (s, t, x, y, c) => tb(s, t, { x, y, w: 5, h: 0.28, fontSize: 11.5, bold: true, color: c || TEAL, charSpacing: 2 });

let s;

// ============ 1. WHAT IT IS ============
s = p.addSlide(); s.background = { color: NAVY };
tb(s, "CAIRN", { x: 0.6, y: 0.4, w: 6, h: 0.85, fontSize: 48, bold: true, color: LIGHT, charSpacing: 1 });
const ac = (t, i) => ({ text: t, options: { color: i ? TEAL : LIGHT, bold: !!i } });
tb(s, [ac("("), ac("C", 1), ac("oordinated "), ac("A", 1), ac("gents with "), ac("I", 1), ac("nspectable, "),
  ac("R", 1), ac("eplayable "), ac("N", 1), ac("odes)")], { x: 0.62, y: 1.25, w: 7.5, h: 0.4, fontSize: 16 });
label(s, "WHAT IT IS", 0.6, 2.0);
tb(s, "An orchestrator that runs software-engineering agents inside a deterministic program, so every run can be reproduced, audited, and explained.",
  { x: 0.6, y: 2.32, w: 5.7, h: 1.0, fontSize: 15, color: SOFT, valign: "top" });
label(s, "WHAT IT DOES", 0.6, 3.5);
tb(s, "It turns a request, a schedule, or a webhook into planned, routed, and independently checked work. Then it updates Jira and opens a draft pull request for a person to review and merge.",
  { x: 0.6, y: 3.82, w: 5.7, h: 1.3, fontSize: 15, color: SOFT, valign: "top" });
label(s, "WHAT YOU GET", 0.6, 5.3);
tb(s, "A signed record of every decision and its reason, work checked by something other than its author, and nothing merged without a person.",
  { x: 0.6, y: 5.62, w: 5.7, h: 1.0, fontSize: 15, color: SOFT, valign: "top" });
label(s, "BASE COMPONENTS", 6.8, 1.6, CYAN);
const cols = [
  ["DECIDE", TEAL, ["Planner", "Plan cache", "Code graph", "Router"]],
  ["EXECUTE", GREEN, ["Durable runner", "Verification gate", "Autonomy rules", "Budget and kill switch"]],
  ["RECORD", NAVYCARD, ["Decision ledger", "Explanations", "Traces", "Memory"]],
  ["CONNECT", BLUE, ["Model providers", "Jira and GitHub", "Trigger bus", "Discovery"]],
];
const CW = 1.37, CST = 1.51, CX0 = 6.8, BASEY = 5.15;
cols.forEach(([name, col, items], i) => {
  const x = CX0 + i * CST;
  vA(s, x + CW / 2, 2.55 + 3 * 0.58 + 0.48, BASEY, { plain: true, color: "4A6A86" });
  node(s, x, 2.0, CW, 0.42, col, name, { fs: 11.5, flat: true, border: col === NAVYCARD ? "3C5C78" : undefined });
  items.forEach((it, j) => node(s, x, 2.55 + j * 0.58, CW, 0.48, NAVYCARD, it, { fs: 10.5, bold: false, color: "D4DEE6", border: "27455F", flat: true }));
});
node(s, CX0, BASEY, 4 * CST - (CST - CW), 0.72, NAVY2, "Shared graph and signed decision ledger", { fs: 13.5, color: CYAN, border: "27455F" });
tb(s, "Each component sits behind a typed interface and can be swapped on its own.",
  { x: CX0, y: 6.05, w: 5.9, h: 0.4, fontSize: 11.5, italic: true, color: MUTE });
s.addNotes("Start with the whole picture so the team knows what they are looking at before any detail. Read the three left-hand statements, then point at the four columns: deciding what to do, executing it safely, recording why, and connecting to your tools. Everything shares one graph and one signed ledger at the bottom, which is why any run can be traced end to end. The name expands to Coordinated Agents with Inspectable, Replayable Nodes, and a cairn is also a stack of stones that marks a trail. Next, the rules every one of these components follows.");

// ============ 2. THE RULES ============
s = p.addSlide(); header(s, 2, "The rules", "Six rules, and what each one means in practice");
tb(s, "RULE", { x: 1.25, y: 1.6, w: 3, h: 0.28, fontSize: 11, bold: true, color: MUTE, charSpacing: 2 });
tb(s, "IN PRACTICE", { x: 5.15, y: 1.6, w: 3, h: 0.28, fontSize: 11, bold: true, color: MUTE, charSpacing: 2 });
const rules = [
  ["The program owns the plan", "Scheduling, routing, and merging are code. The model never decides what runs next."],
  ["Prompts advise, code enforces", "Model output is checked against a schema before it is used, and each agent stays inside its permission scope."],
  ["Every output is a proposal", "Work is done only when checkers of at least two different kinds pass it. The author never approves itself."],
  ["Record the decision first", "Routing and gate decisions are written to the ledger before the action they allow."],
  ["Treat outside input as hostile", "Ticket and advisory text is quarantined, and nothing irreversible happens without a person."],
  ["Be honest about the limits", "Routing and replay are exact. Model output is not, so it is captured and replayed rather than regenerated."],
];
rules.forEach((r, i) => {
  const y = 1.95 + i * 0.77;
  rect(s, 0.6, y, 12.1, 0.68, i % 2 ? LIGHT : PANEL, { flat: true, border: i % 2 ? LINE : undefined });
  circ(s, 0.72, y + 0.13, 0.42, TEAL);
  tb(s, String(i + 1), { x: 0.72, y: y + 0.13, w: 0.42, h: 0.42, align: "center", valign: "middle", fontSize: 14, bold: true, color: LIGHT });
  tb(s, r[0], { x: 1.25, y, w: 3.75, h: 0.68, fontSize: 15, bold: true, color: INK, valign: "middle" });
  tb(s, r[1], { x: 5.15, y, w: 7.4, h: 0.68, fontSize: 14, color: SL, valign: "middle" });
});
s.addNotes("These six rules are the design in one slide. Each row pairs the rule with what it actually does in the code, so nobody has to take it on faith. If you stress one, make it the third: the work is approved by something other than the thing that wrote it. Next, how a single run moves through the components while following these rules.");

// ============ 3. HOW A RUN FLOWS ============
s = p.addSlide(); header(s, 3, "How a run flows", "Every run follows the same six steps, and each step is recorded");
legend(s, [[TEAL, "model work"], [NAVY, "program step"], [GREEN, "independent check"], [BLUE, "Jira and GitHub"]], 6.25, 1.55);
const flow = [
  ["Request\nor trigger", NAVY, "Trigger bus, CLI,\nor your code"], ["Plan", TEAL, "Planner and\ncode graph"],
  ["Route", NAVY, "Router and\nmemory"], ["Write", TEAL, "Your model, via\nthe provider"],
  ["Verify", GREEN, "Verification\ngate"], ["Act", BLUE, "Autonomy rules,\nJira, GitHub"]];
const FX0 = 0.62, FW = 1.72, FST = 2.08, FY = 2.05, FH = 0.95, BUSY = 4.1;
flow.forEach((f, i) => {
  const x = FX0 + i * FST;
  if (i < flow.length - 1) hA(s, x + FW, x + FST, FY + FH / 2);
  vA(s, x + FW / 2, 3.62, BUSY);
  node(s, x, FY, FW, FH, f[1], f[0], { fs: 14 });
  tb(s, f[2], { x, y: 3.08, w: FW, h: 0.52, fontSize: 10.5, color: SL, align: "center", valign: "middle" });
});
node(s, FX0, BUSY, FST * 5 + FW, 0.85, NAVY2, "", {});
tb(s, "Decision ledger, provenance graph, and traces", { x: 0.95, y: BUSY, w: 6.8, h: 0.85, fontSize: 15, bold: true, color: CYAN, valign: "middle" });
tb(s, "Each step writes one signed, queryable entry.", { x: 7.8, y: BUSY, w: 4.65, h: 0.85, fontSize: 12, italic: true, color: MUTE, valign: "middle", align: "right" });
rect(s, FX0, 5.3, FST * 5 + FW, 1.1, PANEL, { flat: true });
tb(s, "A model works only in the two teal steps, and its output is captured so the run can be replayed. The write step is a function you provide that calls Anthropic, OpenAI, or Bedrock through one provider interface. Everything else is ordinary code.",
  { x: 0.95, y: 5.3, w: 11.5, h: 1.1, fontSize: 14, color: INK, valign: "middle" });
s.addNotes("This is the map for the rest of the talk; the next slides walk these steps in order. Point out the component named under each box, and stress the plug-in point: the write step is your own function calling your chosen model through the provider interface, so you keep control of which model writes code. Every step writes to the bar at the bottom, which is what makes a run auditable. Next, what it takes to set Cairn up.");

// ============ 4. SET IT UP ============
s = p.addSlide(); header(s, 4, "Set it up", "Three things to configure, then one line to build the stack");
const setup = [
  ["Install and connect a model", "Install the package with the providers you need. Bedrock uses your normal AWS credentials.",
    'pip install -e ".[anthropic]"\n# other extras: openai, bedrock\nexport ANTHROPIC_API_KEY=sk-...\nexport AWS_PROFILE=my-profile'],
  ["Describe your agents", "Cairn reads your agents from ~/.claude/agents and adds what the router needs from data/capabilities.yaml.",
    "security-reviewer:\n  served: [security/verify]\n  cost_class: frontier\n  autonomy: read_only\n  permission_scope: [read, scan]"],
  ["Set the routing policy", "Routing is a versioned table. Edit the rules and bump the version so every decision records which table made it.",
    'Policy("policy-2026.10.1", rules=(\n Rule("r-security", "security", (\n  CandidateSpec("security-reviewer",\n   "claude-sonnet-5", "high"),)),\n))'],
];
setup.forEach((c, i) => {
  const x = 0.6 + i * 4.1, w = 3.85;
  rect(s, x, 1.75, w, 3.95, LIGHT, { border: LINE });
  circ(s, x + 0.25, 1.97, 0.4, TEAL);
  tb(s, String(i + 1), { x: x + 0.25, y: 1.97, w: 0.4, h: 0.4, align: "center", valign: "middle", fontSize: 14, bold: true, color: LIGHT });
  tb(s, c[0], { x: x + 0.78, y: 1.97, w: 2.95, h: 0.4, fontSize: 15, bold: true, color: INK, valign: "middle" });
  tb(s, c[1], { x: x + 0.25, y: 2.52, w: 3.4, h: 1.0, fontSize: 12.5, color: SL, valign: "top" });
  code(s, x + 0.2, 3.6, w - 0.4, 1.9, c[2], 10);
});
rect(s, 0.6, 5.95, 12.1, 0.75, NAVY, { flat: true });
tb(s, [{ text: 'stack = default_stack("cairn.db")', options: { fontFace: MONO, color: CYAN, bold: true } },
  { text: "    loads your agents, signs the ledger, applies memory, and wires the router and tracing.", options: { color: LIGHT } }],
  { x: 0.9, y: 5.95, w: 11.6, h: 0.75, fontSize: 13, valign: "middle" });
s.addNotes("This is the whole setup. Install the package with the provider you want and export its key. Describe each agent once in capabilities.yaml, which is what lets the router reason about cost, permissions, and autonomy. Routing rules live in a versioned table, so a routing change is reviewed like code and every decision records which version made it. Then default_stack builds everything with one call. Next, the ways to start a run once it is set up.");

// ============ 5. START A RUN ============
s = p.addSlide(); header(s, 5, "Start a run", "From the terminal, from your code, or on a schedule");
rect(s, 0.6, 1.75, 5.9, 2.55, LIGHT, { border: LINE });
tb(s, "From the terminal", { x: 0.85, y: 1.9, w: 5.4, h: 0.4, fontSize: 15, bold: true, color: INK });
tb(s, "Run the demo workflow, check a ledger, or explain one decision.", { x: 0.85, y: 2.3, w: 5.4, h: 0.35, fontSize: 12.5, color: SL });
code(s, 0.8, 2.75, 5.5, 1.4, "$ cairn demo cve\n$ cairn verify-ledger cairn.db\n$ cairn explain cairn.db <decision-id>");
rect(s, 6.8, 1.75, 5.9, 2.55, LIGHT, { border: LINE });
tb(s, "From your code", { x: 7.05, y: 1.9, w: 5.4, h: 0.4, fontSize: 15, bold: true, color: INK });
tb(s, "Plan a task, then route each subtask to its specialist.", { x: 7.05, y: 2.3, w: 5.4, h: 0.35, fontSize: 12.5, color: SL });
code(s, 7.0, 2.75, 5.5, 1.4, 'planner = Planner(ledger=stack.ledger, cache=PlanCache())\nplan = planner.plan(task, repo_sha)\nfor st in plan.subtasks:\n    stack.router.route(RouteRequest(run_id="r1",\n        domain=st.domain, action=st.action, subtask_id=st.id))', 9.5);
rect(s, 0.6, 4.5, 12.1, 2.25, LIGHT, { border: LINE });
tb(s, "On a schedule or a webhook", { x: 0.85, y: 4.62, w: 6, h: 0.4, fontSize: 15, bold: true, color: INK });
code(s, 0.8, 5.05, 7.55, 1.55, 'bus = TriggerBus(DurableRunner("journal.db"), stack.ledger,\n                 budget=BudgetGuard(Budget(max_steps=50)), kill_switch=KillSwitch())\nbus.register(FunctionTrigger("nightly-slo",\n             lambda e: e.kind == "cron", sre.as_dict_handler()))\nif CronSchedule("0 2 * * *").due(now):            # 02:00 every day\n    bus.dispatch(Event("cron", "scheduler", f"slo@{today}", check))', 9.5);
tb(s, "A webhook works the same way: register a trigger for the event kind and dispatch each delivery. A repeated delivery replays the recorded result instead of acting twice, and the budget and kill switch apply to every run.",
  { x: 8.6, y: 4.75, w: 3.9, h: 1.85, fontSize: 12.5, color: SL, valign: "middle" });
s.addNotes("One engine, three doors. The terminal is for demos and inspection. The library is how you plan and route a task from your own service. The trigger bus is how unattended work runs: each event has an id, so a webhook that fires twice still produces one result. The cron expression is standard, so 0 2 star star star means two in the morning every day. Next, how Cairn decides what to do with a task.");

// ============ 6. DECIDE ============
s = p.addSlide(); header(s, 6, "Decide", "Plan the work, measure its size, and route it");
const dec = [
  ["Plan", "The planner classifies the task, splits it into subtasks that declare what they provide and need, and orders them into waves. A repeated task reuses its cached plan.",
    'Planner(cache=PlanCache())\n    .plan(task, repo_sha)'],
  ["Size", "The code graph counts how many functions a change can reach. A wider reach picks a stronger model and a larger budget.",
    'g = build_python_graph(".")\ns = change_summary(g, changed)\nb = band(Signals(files=s["files"],\n    fan_out=s["fan_out"]))'],
  ["Route", "A versioned policy scores each candidate agent and model. Memory adds a small bonus for agents that have passed before.",
    'stack.router.route(RouteRequest(\n    run_id="r1", domain="security",\n    action="verify", band=b))'],
];
dec.forEach((d, i) => {
  const x = 0.6 + i * 4.1, w = 3.85;
  if (i < 2) hA(s, x + w, x + 4.1, 2.6);
  rect(s, x, 1.75, w, 4.85, LIGHT, { border: LINE });
  node(s, x + 0.25, 1.95, 1.3, 0.42, i === 1 ? NAVY : (i === 0 ? TEAL : NAVY), d[0], { fs: 13, flat: true });
});
// mini visuals
// plan: two waves
tb(s, "Wave 1", { x: 0.85, y: 2.5, w: 1.0, h: 0.3, fontSize: 10.5, bold: true, color: TEAL });
node(s, 0.85, 2.82, 1.0, 0.42, NAVYCARD, "fix", { fs: 10.5, color: CYAN, flat: true });
node(s, 1.95, 2.82, 1.0, 0.42, NAVYCARD, "docs", { fs: 10.5, color: CYAN, flat: true });
hA(s, 2.95, 3.25, 3.03);
tb(s, "Wave 2", { x: 3.25, y: 2.5, w: 1.0, h: 0.3, fontSize: 10.5, bold: true, color: TEAL });
node(s, 3.25, 2.82, 0.95, 0.42, NAVYCARD, "test", { fs: 10.5, color: CYAN, flat: true });
// size: reach chain
node(s, 4.95, 2.82, 0.95, 0.42, RED, "parse", { fs: 10.5, mono: true, flat: true });
hA(s, 5.9, 6.2, 3.03);
node(s, 6.2, 2.82, 1.05, 0.42, AMBER, "validate", { fs: 10, mono: true, flat: true });
hA(s, 7.25, 7.55, 3.03);
node(s, 7.55, 2.82, 0.9, 0.42, AMBER, "handle", { fs: 10, mono: true, flat: true });
// route: scores
[["Sonnet", "880", GREEN], ["Opus", "680", MUTE]].forEach((r, j) => {
  const y = 2.5 + j * 0.5;
  rect(s, 9.05, y, 3.2, 0.42, PANEL, { flat: true });
  tb(s, "security-reviewer on " + r[0], { x: 9.15, y, w: 2.4, h: 0.42, fontSize: 10.5, color: INK, valign: "middle", bold: j === 0 });
  tb(s, r[1], { x: 11.5, y, w: 0.7, h: 0.42, fontSize: 13, bold: true, color: r[2], valign: "middle", align: "center" });
});
dec.forEach((d, i) => {
  const x = 0.6 + i * 4.1, w = 3.85;
  tb(s, d[1], { x: x + 0.25, y: 3.55, w: 3.4, h: 1.45, fontSize: 12.5, color: SL, valign: "top" });
  code(s, x + 0.2, 5.1, w - 0.4, 1.35, d[2], 10);
});
s.addNotes("These three steps decide what happens before any code is written. Planning turns a task into subtasks in parallel waves, and a cached plan means the same task on the same code is not re-planned. Sizing uses the real call graph instead of a guess. Routing scores each option with a versioned table; in this real example Sonnet wins because Opus costs more than a small task needs. The same inputs under the same policy always route the same way. Next, how the result is checked and when the system is allowed to act.");

// ============ 7. CHECK AND ACT ============
s = p.addSlide(); header(s, 7, "Check and act", "Checkers approve the work, and rules limit what runs alone");
// left: gate
tb(s, "Verification gate", { x: 0.6, y: 1.65, w: 5.8, h: 0.4, fontSize: 16, bold: true, color: INK });
const GM = [2.45, 3.15, 3.85];
const GS1 = 2.25, GS2 = 4.05;
GM.forEach((m) => hA(s, 2.05, GS1, m, { plain: true }));
vA(s, GS1, GM[0], GM[2], { plain: true }); hA(s, GS1, 2.6, 3.15);
hA(s, 3.65, GS2, 3.15, { plain: true }); vA(s, GS2, GM[0], GM[2], { plain: true });
GM.forEach((m) => hA(s, GS2, 4.4, m));
[["Code review", PANEL], ["Test suite", PANEL], ["Security scan", PANEL]].forEach((c, i) =>
  node(s, 0.6, GM[i] - 0.27, 1.45, 0.54, c[1], c[0], { fs: 11.5, color: INK, border: LINE, flat: true }));
node(s, 2.6, 3.15 - 0.3, 1.05, 0.6, NAVY, "Combine", { fs: 12 });
[["Pass", GREEN], ["Escalate", AMBER], ["Reject", RED]].forEach((o, i) => node(s, 4.4, GM[i] - 0.25, 1.95, 0.5, o[1], o[0], { fs: 12.5, flat: true }));
tb(s, "Every checker runs. One reject stops the work, and a pass needs agreement from two different kinds of checker. Anything in between goes to a person.",
  { x: 0.6, y: 4.35, w: 5.8, h: 0.95, fontSize: 12.5, color: SL, valign: "top" });
code(s, 0.6, 5.4, 5.8, 1.2, 'gate = VerificationGate([review, tests, scan],\n                        min_pass=2, ledger=stack.ledger)\nverdict = gate.evaluate(patch, run_id="r1")', 10);
// right: autonomy
tb(s, "Autonomy rules", { x: 6.9, y: 1.65, w: 5.8, h: 0.4, fontSize: 16, bold: true, color: INK });
const au = [["A read-only action", GREEN, "Allowed"], ["Merge, deploy, delete, or install", AMBER, "A person approves"],
  ["A reversible action in autonomous mode", GREEN, "Allowed"], ["Anything else", AMBER, "A person approves"]];
au.forEach((a, i) => {
  const y = 2.2 + i * 0.6, mid = y + 0.25;
  rect(s, 6.9, y, 3.35, 0.5, PANEL, { flat: true });
  tb(s, a[0], { x: 7.05, y, w: 3.15, h: 0.5, fontSize: 12, color: INK, valign: "middle", bold: true });
  hA(s, 10.25, 10.6, mid);
  node(s, 10.6, y, 2.1, 0.5, a[1], a[2], { fs: 12, flat: true });
});
tb(s, "The four high-risk actions are never automatic and are refused outright on untrusted input. The operator sets the mode for each environment.",
  { x: 6.9, y: 4.65, w: 5.8, h: 0.65, fontSize: 12.5, color: SL, valign: "top" });
code(s, 6.9, 5.4, 5.8, 1.2, "CVEHandler(..., tier=AutonomyTier.REVIEW)\n# READ_ONLY, REVIEW, or AUTONOMOUS, set per environment", 10);
s.addNotes("These two mechanisms replace self-grading and unchecked autonomy. On the left, the gate needs agreement from different kinds of checker, because three reviewers built on the same model are really one opinion. On the right, rows are checked top to bottom and the first match wins. A draft branch or pull request is reversible, so autonomous mode may create one; a merge always waits for a person. Next, how every one of these decisions is recorded and explained.");

// ============ 8. TRACK AND EXPLAIN ============
s = p.addSlide(); header(s, 8, "Track and explain", "Every decision is recorded and can be explained");
const props = [["Signed and append-only", "Changing or removing an entry breaks verification."],
  ["Searchable", "Query by run, subtask, node, or trace."],
  ["Erasable per entry", "Deleting a key removes sensitive content; the chain still verifies."]];
props.forEach((pr, i) => {
  const x = 0.6 + i * 4.1;
  rect(s, x, 1.7, 3.85, 0.95, PANEL, { flat: true });
  tb(s, pr[0], { x: x + 0.22, y: 1.76, w: 3.45, h: 0.38, fontSize: 14, bold: true, color: INK, valign: "middle" });
  tb(s, pr[1], { x: x + 0.22, y: 2.14, w: 3.5, h: 0.45, fontSize: 11.5, color: SL, valign: "top" });
});
tb(s, "One correlation id links", { x: 0.6, y: 2.95, w: 2.4, h: 0.55, fontSize: 13, bold: true, color: INK, valign: "middle" });
const chain = ["trigger", "trace", "Jira ticket", "branch and PR", "decisions"];
const CHX0 = 3.0, CHW = 1.75, CHST = 1.95;
hA(s, CHX0 + CHW / 2, CHX0 + 4 * CHST + CHW / 2, 3.225, { plain: true, color: TEAL, width: 2.5 });
chain.forEach((c, i) => node(s, CHX0 + i * CHST, 2.95, CHW, 0.55, NAVY, c, { fs: 12, color: CYAN, flat: true }));
rect(s, 0.6, 3.8, 8.0, 2.5, NAVY2, { flat: true, r: 0.05 });
tb(s, "REAL OUTPUT OF cairn explain FOR THE ROUTING EXAMPLE", { x: 0.8, y: 3.9, w: 7.6, h: 0.25, fontSize: 9, bold: true, color: MUTE, charSpacing: 1 });
tb(s, "ROUTE:security-reviewer: security-reviewer:claude-sonnet-5\n  (claude-sonnet-5, effort high).\nRule r-security@policy-2026.09.1, 2 candidate(s) weighed.\nScore 880/1000 (cost_penalty 120, skill_match 1000, ...).\nDecisive: skill_match, cost_penalty. Removing any one\n  of these would change the winner.\nMargin 200 over the runner-up.\nRunner-up security-reviewer:claude-opus-4-8: lower score\n  (680 < 880).",
  { x: 0.8, y: 4.2, w: 7.65, h: 2.05, fontSize: 10, color: CYAN, fontFace: MONO, valign: "top", lineSpacingMultiple: 1.05 });
code(s, 8.85, 3.8, 3.85, 2.5, '$ cairn verify-ledger cairn.db\n$ cairn explain cairn.db <id>\n\nstack.ledger.query(\n    subtask_id="s1")\nstack.ledger.shred(decision_id)', 10);
s.addNotes("This is how work is tracked and audited. From a Jira ticket you can follow the id to the trace, the branch, and every decision, and back again. The explanation on the left is unedited output from the same routing decision as the previous slides; it is built from the recorded numbers by a template, not written by a second model, so it cannot drift from the decision. Traces follow the OpenTelemetry convention and can be sent to the team's existing collector. Next, what Cairn writes to Jira and GitHub.");

// ============ 9. JIRA AND GITHUB ============
s = p.addSlide(); header(s, 9, "Jira and GitHub", "What each outcome writes back");
const COLX = [2.3, 4.95, 7.6, 10.25], COLW = 2.45;
[["Fix ready", GREEN], ["Needs a person", AMBER], ["SLO breached", RED], ["Nothing to fix", NAVY]].forEach((h, i) =>
  node(s, COLX[i], 1.75, COLW, 0.48, h[1], h[0], { fs: 13, flat: true }));
node(s, 0.6, 2.38, 1.55, 1.3, BLUE, "Jira", { fs: 14 });
node(s, 0.6, 3.83, 1.55, 0.95, INK, "GitHub", { fs: 14 });
["Links the draft PR to the ticket and comments with what changed.",
  "Comments with the reason it stopped, such as an approval rule or a flagged input.",
  "Opens one incident subtask that names the failed check.",
  "Comments that the code is not affected, or notes a healthy check."].forEach((t, i) => {
  rect(s, COLX[i], 2.38, COLW, 1.3, PANEL, { flat: true });
  tb(s, t, { x: COLX[i] + 0.15, y: 2.38, w: COLW - 0.3, h: 1.3, fontSize: 12.5, color: INK, valign: "middle" });
});
rect(s, COLX[0], 3.83, COLW, 0.95, PANEL, { flat: true });
tb(s, "Creates a branch and opens a draft PR.", { x: COLX[0] + 0.15, y: 3.83, w: COLW - 0.3, h: 0.95, fontSize: 12.5, color: INK, valign: "middle" });
rect(s, COLX[1], 3.83, COLX[3] + COLW - COLX[1], 0.95, PANEL, { flat: true });
tb(s, "Creates nothing. Only a ready fix touches the repository, and a person always does the merge.",
  { x: COLX[1] + 0.2, y: 3.83, w: COLX[3] + COLW - COLX[1] - 0.4, h: 0.95, fontSize: 12.5, color: INK, valign: "middle" });
code(s, 0.6, 5.1, 8.0, 1.5, 'gh = GitHubApp(token, transport=github_urllib_transport,\n               security_mode=True)\njira = JiraCloud("https://acme.atlassian.net", email, api_token,\n                 transport=jira_urllib_transport)', 10);
tb(s, "Security mode refuses any pull request that is not a draft. Every write carries an idempotency key, so a retried event never posts twice or opens a second pull request.",
  { x: 8.85, y: 5.1, w: 3.85, h: 1.5, fontSize: 12.5, color: SL, valign: "middle" });
s.addNotes("This is the integration the team will touch most. Read across a column to see everything that happens for one outcome. The GitHub row makes the key point: only a ready fix creates anything in the repository, and it is always a draft. Both clients take your own token, and ticket keys and repository names are encoded before they reach the API. Next, two complete workflows that use all of this without anyone prompting them.");

// ============ 10. IN PRACTICE ============
s = p.addSlide(); header(s, 10, "In practice", "Two workflows that run on their own");
tb(s, "A new vulnerability becomes a draft fix", { x: 0.6, y: 1.65, w: 5.9, h: 0.4, fontSize: 15, bold: true, color: INK });
const cv = [
  ["A webhook delivers the advisory.", "Trigger bus", NAVY], ["The text is quarantined.", "Security layer", NAVY],
  ["A security reviewer checks reachability.", "Router", NAVY], ["Your writer function produces the fix.", "Your model", TEAL],
  ["Independent checkers pass it.", "Verification gate", GREEN], ["A draft PR opens and the ticket is linked.", "Jira and GitHub", BLUE]];
const RY = 2.15, RST = 0.5;
vA(s, 0.81, RY + 0.19, RY + 5 * RST + 0.19, { plain: true, color: TEAL, width: 2.25 });
cv.forEach((c, i) => {
  const y = RY + i * RST;
  circ(s, 0.62, y, 0.38, TEAL);
  tb(s, String(i + 1), { x: 0.62, y, w: 0.38, h: 0.38, align: "center", valign: "middle", fontSize: 12, bold: true, color: LIGHT });
  tb(s, c[0], { x: 1.15, y: y - 0.03, w: 3.4, h: 0.44, fontSize: 12.5, color: INK, valign: "middle" });
  node(s, 4.6, y, 1.9, 0.38, c[2], c[1], { fs: 10.5, flat: true });
});
code(s, 0.6, 5.3, 5.9, 1.3, "cve = CVEHandler(github=gh, jira=jira, ledger=stack.ledger,\n    provenance=stack.provenance, router=stack.router,\n    make_patch=my_writer)\ncve.handle(advisory)", 9.5);
tb(s, "A nightly SLO check opens an incident", { x: 6.85, y: 1.65, w: 5.85, h: 0.4, fontSize: 15, bold: true, color: INK });
const SM = 3.25, SPX = 9.72;
hA(s, 8.05, 8.3, SM);
hA(s, 9.5, SPX, SM, { plain: true }); vA(s, SPX, 2.65, 3.85, { plain: true });
hA(s, SPX, 9.95, 2.65); hA(s, SPX, 9.95, 3.85);
node(s, 6.85, SM - 0.35, 1.2, 0.7, NAVY, "Cron at\n02:00", { fs: 11.5 });
node(s, 8.3, SM - 0.35, 1.2, 0.7, NAVY, "Read-only\nprobe", { fs: 11.5 });
node(s, 9.95, 2.35, 2.75, 0.6, GREEN, "Healthy: note it on the ticket", { fs: 11.5 });
node(s, 9.95, 3.55, 2.75, 0.6, RED, "Breached: open one incident", { fs: 11.5 });
tb(s, "Every result is recorded. A check that runs twice on the same day opens no second incident, and a malformed event is logged as a rejection.",
  { x: 6.85, y: 4.35, w: 5.85, h: 0.85, fontSize: 12.5, color: SL, valign: "top" });
code(s, 6.85, 5.3, 5.85, 1.3, "sre = SREHandler(jira=jira, ledger=stack.ledger,\n    provenance=stack.provenance, router=stack.router,\n    probe=my_probe)", 9.5);
s.addNotes("Both workflows run without anyone prompting them. On the left, each step names the component that handles it, and step four is where your own model plugs in through the function you pass as make_patch. The run may open a branch and a draft by itself, but the merge stays with a person. On the right, the probe is your own read-only check, such as a metrics query, and the handler is registered on the trigger bus exactly as shown on the start-a-run slide. Next, what you can trust and where the project stands.");

// ============ 11. TRUST AND STATUS ============
s = p.addSlide(); header(s, 11, "Trust and status", "What protects you, what we do not claim, and what is next");
tb(s, "Security controls", { x: 0.6, y: 1.65, w: 5.8, h: 0.4, fontSize: 16, bold: true, color: INK });
const ctl = [["Quarantine", "Outside text is checked for injection before a model reads it."],
  ["Least privilege", "The router never sends an agent work outside its scope."],
  ["Hard limits", "Each run has ceilings on cost, steps, and time, plus a kill switch."],
  ["Validated identifiers", "Ticket keys and repository names are checked and encoded."],
  ["Signed audit trail", "Any change to the record can be detected."],
  ["Right to erasure", "Personal data can be deleted while the chain still verifies."]];
ctl.forEach((c, i) => {
  const y = 2.12 + i * 0.73;
  rect(s, 0.6, y, 5.8, 0.63, i % 2 ? LIGHT : PANEL, { flat: true, border: i % 2 ? LINE : undefined });
  tb(s, c[0], { x: 0.8, y, w: 1.95, h: 0.63, fontSize: 12.5, bold: true, color: TEAL, valign: "middle" });
  tb(s, c[1], { x: 2.8, y, w: 3.5, h: 0.63, fontSize: 12, color: INK, valign: "middle" });
});
rect(s, 6.9, 1.7, 5.8, 1.45, "FBEEEE", { border: RED, flat: true });
tb(s, "What we do not claim", { x: 7.15, y: 1.82, w: 5.3, h: 0.38, fontSize: 14, bold: true, color: RED });
tb(s, "The model is not deterministic, so its output is captured and replayed. An explanation matches the policy's decision, not the model's inner reasoning. The routing margin is a signal to escalate, not a confidence level.",
  { x: 7.15, y: 2.2, w: 5.35, h: 0.9, fontSize: 12, color: INK, valign: "top" });
[["164", "tests passing", TEAL], ["18", "subsystems", NAVY], ["0", "open security findings", GREEN]].forEach((st, i) => {
  const x = 6.9 + i * 1.98;
  rect(s, x, 3.35, 1.84, 1.1, PANEL, { flat: true });
  tb(s, st[0], { x: x + 0.15, y: 3.4, w: 1.6, h: 0.6, fontSize: 28, bold: true, color: st[2] });
  tb(s, st[1], { x: x + 0.15, y: 3.98, w: 1.65, h: 0.4, fontSize: 10.5, color: SL });
});
rect(s, 6.9, 4.65, 5.8, 1.67, NAVY, { flat: true });
tb(s, "Next", { x: 7.15, y: 4.78, w: 5, h: 0.35, fontSize: 14, bold: true, color: CYAN });
tb(s, "An executor that runs planned waves through your model, a live run against a sandbox GitHub and Jira, stronger agent isolation, and a benchmark evaluation.",
  { x: 7.15, y: 5.15, w: 5.35, h: 1.05, fontSize: 12.5, color: SOFT, valign: "top" });
s.addNotes("Close the technical part on trust. The controls on the left are built and were confirmed by two independent security reviews. Say the limits on the right plainly before anyone asks, because that is what earns a technical room's trust. Be specific about status: every component shown today is built and tested, and the main missing piece is an executor that runs planned waves through your model; today the two workflows take your writer as a function. Then open the floor.");

// ============ 12. QUESTIONS ============
s = p.addSlide(); header(s, 12, "Questions", "Answers to what usually comes up", true);
const qa = [
  ["Where does our model plug in?", "In the writer function you pass to a workflow. It calls Anthropic, OpenAI, or Bedrock through one interface with your key."],
  ["Does it ever merge code?", "No. It opens a draft, and a person merges. Merging is never an automatic action."],
  ["How do we audit a run?", "Query the signed ledger by run, subtask, or trace, or run cairn explain on any decision."],
  ["What if a ticket is malicious?", "The text is quarantined, an injection attempt goes to a person, and decisions use validated fields."],
  ["Can a run overspend?", "No. Each run has ceilings on cost, steps, and time, and a kill switch stops it at once."],
  ["How do we change routing?", "Edit the versioned policy table and bump its version. Every decision records which version made it."],
];
qa.forEach((c, i) => {
  const x = 0.6 + (i % 2) * 6.15, y = 1.75 + Math.floor(i / 2) * 1.62;
  rect(s, x, y, 5.95, 1.42, NAVYCARD, { border: "27455F" });
  tb(s, c[0], { x: x + 0.3, y: y + 0.15, w: 5.4, h: 0.42, fontSize: 15, bold: true, color: CYAN });
  tb(s, c[1], { x: x + 0.3, y: y + 0.58, w: 5.4, h: 0.75, fontSize: 13, color: "D4DEE6", valign: "top" });
});
s.addNotes("Invite questions and let these six back you up. The first one comes up most in buy-in conversations, so lead with it if the room is quiet. For anything deeper, offer to run cairn demo cve live and then cairn explain on one of its decisions, which shows the whole system in about a minute.");

p.writeFile({ fileName: "/Users/josesantiagoechevarria/Agent/cairn/Cairn-Technical-Overview-v2.pptx" }).then((f) => console.log("WROTE", f));
