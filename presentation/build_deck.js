const pptxgen = require("pptxgenjs");
const p = new pptxgen();
p.layout = "LAYOUT_WIDE"; // 13.33 x 7.5

// One meaning per color across the whole deck.
const NAVY = "0F2A43", NAVY2 = "0A1C2E", NAVYCARD = "16314C", TEAL = "16B8A6", CYAN = "63D3C4",
      INK = "17232E", SL = "55667A", MUTE = "8C9BA8", LIGHT = "FFFFFF", PANEL = "EEF3F7",
      LINE = "D6E0E8", GREEN = "2BA866", AMBER = "D9952C", RED = "D2463F", BLUE = "2D6CDF",
      LC = "8596A5", DLC = "4A6A86";
const BODY = "Calibri", MONO = "Courier New";
const PARTS = ["The problem", "The solution", "How it works", "In practice", "Trust and status"];

// ---------- primitives ----------
const sh = () => ({ type: "outer", color: "15242F", blur: 6, offset: 2, angle: 90, opacity: 0.2 });
const tb = (s, t, o) => s.addText(t, Object.assign({ isTextBox: true, fontFace: BODY, margin: 0 }, o));
function rect(s, x, y, w, h, fill, o = {}) {
  const opt = { x, y, w, h, rectRadius: o.r || 0.08, fill: { color: fill },
    line: o.border ? { color: o.border, width: o.bw || 1 } : { type: "none" } };
  if (!o.flat) opt.shadow = sh();
  s.addShape(p.ShapeType.roundRect, opt);
}
function node(s, x, y, w, h, fill, text, o = {}) {
  rect(s, x, y, w, h, fill, o);
  tb(s, text, { x: x + 0.1, y, w: w - 0.2, h, align: o.align || "center", valign: "middle",
    fontSize: o.fs || 13, bold: o.bold !== false, color: o.color || LIGHT, fontFace: o.mono ? MONO : BODY });
}
const circ = (s, x, y, d, fill) => s.addShape(p.ShapeType.ellipse, { x, y, w: d, h: d, fill: { color: fill }, line: { type: "none" } });
function seg(s, x, y, w, h, o = {}) {
  const ln = { color: o.color || LC, width: o.width || 1.75 };
  if (o.end) ln.endArrowType = "triangle";
  if (o.begin) ln.beginArrowType = "triangle";
  if (o.dash) ln.dashType = "dash";
  s.addShape(p.ShapeType.line, { x, y, w, h, line: ln });
}
// Horizontal connector from x1 to x2 at y. Arrowhead sits on x2 unless plain.
const hA = (s, x1, x2, y, o = {}) => x2 >= x1
  ? seg(s, x1, y, x2 - x1, 0, { ...o, end: !o.plain })
  : seg(s, x2, y, x1 - x2, 0, { ...o, begin: !o.plain });
// Vertical connector from y1 to y2 at x. Arrowhead sits on y2 unless plain.
const vA = (s, x, y1, y2, o = {}) => y2 >= y1
  ? seg(s, x, y1, 0, y2 - y1, { ...o, end: !o.plain })
  : seg(s, x, y2, 0, y1 - y2, { ...o, begin: !o.plain });

function header(s, part, title, dark) {
  s.background = { color: dark ? NAVY : LIGHT };
  tb(s, `PART ${part}  ·  ${PARTS[part - 1].toUpperCase()}`, { x: 0.6, y: 0.42, w: 9, h: 0.3,
    fontSize: 12, bold: true, color: TEAL, charSpacing: 2 });
  PARTS.forEach((_, i) => circ(s, 11.45 + i * 0.26, 0.5, 0.14, i === part - 1 ? TEAL : (dark ? "28455F" : LINE)));
  tb(s, title, { x: 0.6, y: 0.72, w: 12.1, h: 0.75, fontSize: 28, bold: true, color: dark ? LIGHT : INK });
}
function legend(s, items, x, y) {
  let cx = x;
  items.forEach(([col, label]) => {
    s.addShape(p.ShapeType.roundRect, { x: cx, y: y + 0.06, w: 0.2, h: 0.2, rectRadius: 0.04, fill: { color: col }, line: { type: "none" } });
    tb(s, label, { x: cx + 0.28, y, w: 1.5, h: 0.32, fontSize: 11, color: SL, valign: "middle" });
    cx += 0.28 + label.length * 0.075 + 0.35;
  });
}

let s;

// ===================== 1. TITLE =====================
s = p.addSlide(); s.background = { color: NAVY };
[[1.7, 5.15], [1.35, 4.55], [1.0, 4.05], [0.65, 3.65]].forEach(([w, yy], i) =>
  s.addShape(p.ShapeType.roundRect, { x: 10.75 - w / 2, y: yy, w, h: 0.52, rectRadius: 0.22,
    fill: { color: i === 1 ? TEAL : NAVYCARD }, line: { color: i === 1 ? TEAL : "28455F", width: 1 } }));
tb(s, "CAIRN", { x: 0.9, y: 1.95, w: 9, h: 1.1, fontSize: 68, bold: true, color: LIGHT, charSpacing: 1 });
const ac = (t, init) => init ? { text: t, options: { color: TEAL, bold: true } } : { text: t, options: { color: LIGHT } };
tb(s, [ac("("), ac("C", 1), ac("oordinated "), ac("A", 1), ac("gents with "), ac("I", 1), ac("nspectable, "),
  ac("R", 1), ac("eplayable "), ac("N", 1), ac("odes)")], { x: 0.95, y: 3.05, w: 8.6, h: 0.45, fontSize: 18 });
tb(s, "An orchestrator for software-engineering agents that you can reproduce, audit, and explain",
  { x: 0.95, y: 3.7, w: 8.6, h: 0.9, fontSize: 20, color: CYAN });
tb(s, "The model writes the code. A program makes every other decision, records it, and can explain it afterward.",
  { x: 0.95, y: 4.65, w: 8.3, h: 0.9, fontSize: 14, color: MUTE });
tb(s, "Technical overview", { x: 0.95, y: 6.4, w: 6, h: 0.4, fontSize: 13, bold: true, color: LIGHT });
tb(s, "\u00a9 2026 Jose Santiago Echevarria (jose.santiago.echevarria@outlook.com). Research work, licensed to AidFinder; other use requires a license agreement.",
  { x: 0.95, y: 6.85, w: 11, h: 0.3, fontSize: 10, italic: true, color: MUTE });
s.addNotes("The name stands for Coordinated Agents with Inspectable, Replayable Nodes, and a cairn is also the stack of stones that marks a trail, which is what the decision ledger is for a run. Cairn takes an engineering request, or an event such as a new vulnerability, and turns it into reviewed and fully tracked work. The talk follows one thread: what goes wrong when AI agents run real engineering work, why it keeps going wrong, how Cairn is built to fix it, what it looks like running on its own, and how much you can trust it.");

// ===================== 2. AGENDA =====================
s = p.addSlide(); s.background = { color: LIGHT };
tb(s, "AGENDA", { x: 0.6, y: 0.42, w: 9, h: 0.3, fontSize: 12, bold: true, color: TEAL, charSpacing: 2 });
tb(s, "From the problem to a working system", { x: 0.6, y: 0.72, w: 12.1, h: 0.75, fontSize: 28, bold: true, color: INK });
const agenda = [
  ["The problem", "What goes wrong when AI agents run real engineering work."],
  ["The solution", "The core idea, the rules behind it, and the parts that carry it out."],
  ["How it works", "Each feature, in the order a run uses it."],
  ["In practice", "Two complete workflows that run without anyone prompting them."],
  ["Trust and status", "Security, honest limits, what is built, and your questions."],
];
agenda.forEach((a, i) => {
  const x = 0.65 + i * 2.46;
  node(s, x, 2.0, 2.18, 1.15, i === 0 ? TEAL : NAVY, [
    { text: `PART ${i + 1}`, options: { fontSize: 11, bold: true, color: i === 0 ? LIGHT : CYAN, breakLine: true } },
    { text: a[0], options: { fontSize: 16, bold: true, color: LIGHT } }]);
  if (i < 4) hA(s, x + 2.18, x + 2.46, 2.575);
  tb(s, a[1], { x, y: 3.4, w: 2.18, h: 1.5, fontSize: 13, color: SL, valign: "top" });
});
rect(s, 0.65, 5.35, 12.02, 1.0, PANEL, { flat: true });
tb(s, "Each part answers the question the one before it raises: what breaks, why it keeps breaking, what fixes it, how the fix works in practice, and whether you can rely on it.",
  { x: 0.95, y: 5.35, w: 11.4, h: 1.0, fontSize: 14, color: INK, valign: "middle" });
s.addNotes("Set expectations. The first two parts are short and explain why the system exists. Part three is the core of the talk and walks through each feature in the same order a real run touches it, so by the end of it you have seen one complete run. Part four shows two workflows that start on their own, and part five covers security, the limits we are honest about, and current status.");

// ===================== 3. THE PROBLEM =====================
s = p.addSlide(); header(s, 1, "Running AI agents today breaks in four places");
const probs = [
  ["Runs cannot be reproduced", "The same request produces a different plan each time, so a run cannot be reviewed or repeated with confidence."],
  ["Logs do not explain anything", "A transcript shows what an agent did. It does not show why it chose one path over another."],
  ["Autonomy has no guardrails", "An agent that can change your systems while reading untrusted tickets can be steered by whoever wrote the ticket."],
  ["The model grades its own work", "When the author of the work also approves it, mistakes get approved with the same confidence as correct work."],
];
probs.forEach((c, i) => {
  const x = 0.6 + (i % 2) * 6.15, y = 1.8 + Math.floor(i / 2) * 2.45;
  rect(s, x, y, 5.9, 2.15, PANEL);
  circ(s, x + 0.3, y + 0.3, 0.46, RED);
  tb(s, String(i + 1), { x: x + 0.3, y: y + 0.3, w: 0.46, h: 0.46, align: "center", valign: "middle", fontSize: 18, bold: true, color: LIGHT });
  tb(s, c[0], { x: x + 0.95, y: y + 0.3, w: 4.75, h: 0.46, fontSize: 18, bold: true, color: INK, valign: "middle" });
  tb(s, c[1], { x: x + 0.32, y: y + 0.98, w: 5.3, h: 1.0, fontSize: 14, color: SL });
});
s.addNotes("Most people in the room will recognize at least two of these. Keep the numbers in mind, because every part of the solution maps back to one of them, and slide five says exactly which. Next we look at whether these are bad luck or something structural.");

// ===================== 4. WHY IT MATTERS =====================
s = p.addSlide(); header(s, 1, "The research says these failures are structural");
const ev = [
  ["~79%", "of multi-agent failures come from weak specifications, poor coordination, or missing verification, not from a lack of model ability.", "MAST failure taxonomy, NeurIPS 2025"],
  ["#1 risk", "Prompt injection tops the OWASP list for LLM applications, and indirect injection now works against real coding agents.", "OWASP LLM and Agentic Top 10, 2026"],
  ["Self-graded", "A model judging its own output is consistent but often wrong, so its approval cannot be what releases a change.", "LLM-as-judge study, 2026"],
  ["Not repeatable", "A hosted model cannot be made to give bit-identical answers, so repeatability has to come from somewhere else.", "Thinking Machines, 2025"],
];
ev.forEach((c, i) => {
  const x = 0.6 + i * 3.06;
  rect(s, x, 1.8, 2.86, 3.0, LIGHT, { border: LINE });
  tb(s, c[0], { x: x + 0.25, y: 2.0, w: 2.4, h: 0.6, fontSize: 25, bold: true, color: TEAL });
  tb(s, c[1], { x: x + 0.25, y: 2.7, w: 2.4, h: 1.55, fontSize: 14, color: INK, valign: "top" });
  tb(s, c[2], { x: x + 0.25, y: 4.32, w: 2.4, h: 0.4, fontSize: 10, italic: true, color: MUTE });
});
rect(s, 0.6, 5.15, 12.1, 1.0, NAVY);
tb(s, "The failures come from how agents are run, not from how capable the model is. That makes them a design problem, and a design problem can be solved by design.",
  { x: 0.95, y: 5.15, w: 11.4, h: 1.0, fontSize: 14.5, color: LIGHT, valign: "middle" });
s.addNotes("This is the bridge from problem to solution. The key sentence is the one in the dark bar: a better model would not fix these, because they are about the way agents are run. Pick the one or two numbers that matter most to this audience rather than reading all four. Full citations are in the research document.");

// ===================== 5. THE APPROACH =====================
s = p.addSlide(); header(s, 2, "Let the model write. Let a program run everything else.", true);
tb(s, "Determinism belongs to the control plane, not to the model. That single shift addresses all four problems.",
  { x: 0.6, y: 1.6, w: 12.1, h: 0.6, fontSize: 16, color: CYAN });
const pil = [
  ["The program decides", "Scheduling, routing, and checking are ordinary code, so the same inputs give the same plan and the same route.", "Fixes problem 1"],
  ["Every decision is recorded", "Each choice is stored with its inputs, the options it weighed, its reason, and its outcome.", "Fixes problem 2"],
  ["The agent is contained", "Outside text is treated as hostile, independent checkers approve the work, and risky actions wait for a person.", "Fixes problems 3 and 4"],
];
pil.forEach((c, i) => {
  const x = 0.6 + i * 4.1;
  rect(s, x, 2.6, 3.85, 3.6, NAVYCARD, { border: "27455F" });
  tb(s, "0" + (i + 1), { x: x + 0.3, y: 2.85, w: 1.2, h: 0.6, fontSize: 28, bold: true, color: TEAL });
  tb(s, c[0], { x: x + 0.3, y: 3.55, w: 3.3, h: 0.5, fontSize: 18, bold: true, color: LIGHT });
  tb(s, c[1], { x: x + 0.3, y: 4.1, w: 3.3, h: 1.35, fontSize: 14, color: "C7D4DE", valign: "top" });
  node(s, x + 0.3, 5.6, 2.4, 0.38, TEAL, c[2], { fs: 11.5, flat: true });
});
s.addNotes("This is the thesis, so say it slowly. You cannot make a hosted model deterministic, but you can make everything around it deterministic and keep a record of every decision. Point at the tags at the bottom of each card to tie them back to the four problems. Next, the six rules that turn this idea into code.");

// ===================== 6. PRINCIPLES =====================
s = p.addSlide(); header(s, 2, "Six rules turn that idea into enforced behavior");
const princ = [
  ["Cairn decides what runs next", "Cairn's own code schedules, routes, and merges. The model is never asked what to do next."],
  ["Prompts guide, Cairn checks", "Cairn checks every model answer against the expected format before using it."],
  ["Every output is a proposal", "Work counts as done only when independent checkers approve it. The author never approves itself."],
  ["Record the verdict first", "A decision is written down before its action runs, so a crash or retry cannot skip it."],
  ["Treat outside input as hostile", "Untrusted text is quarantined, and each agent works only within the permissions it was given."],
  ["Be honest about the limits", "The system says where it is deterministic and where it is not, and it does not blur the two."],
];
princ.forEach((c, i) => {
  const x = 0.6 + (i % 3) * 4.08, y = 1.8 + Math.floor(i / 3) * 2.35;
  rect(s, x, y, 3.85, 2.1, PANEL);
  circ(s, x + 0.3, y + 0.28, 0.44, TEAL);
  tb(s, String(i + 1), { x: x + 0.3, y: y + 0.28, w: 0.44, h: 0.44, align: "center", valign: "middle", bold: true, color: LIGHT, fontSize: 16 });
  tb(s, c[0], { x: x + 0.3, y: y + 0.85, w: 3.35, h: 0.45, fontSize: 15, bold: true, color: INK });
  tb(s, c[1], { x: x + 0.3, y: y + 1.3, w: 3.35, h: 0.72, fontSize: 12.5, color: SL, valign: "top" });
});
s.addNotes("These are the rules every component answers to. If you only stress one, make it the third: separating the author of the work from the approver is what makes the output trustworthy. Next is the map of the parts that carry these rules out.");

// ===================== 7. ARCHITECTURE =====================
s = p.addSlide(); header(s, 2, "Four groups of parts share one graph and one record");
const HX = 5.1, HY = 3.45, HW = 3.13, HH = 1.15;
const quads = [
  ["DECIDE", TEAL, "The planner, the code graph, and the router turn a request into routed subtasks.", 0.6, 1.8],
  ["RECORD", NAVY, "The ledger, the provenance graph, the explanation engine, and tracing keep the reasons.", 8.73, 1.8],
  ["EXECUTE", GREEN, "The durable runner, the verification gate, and the guardrails carry out the work safely.", 0.6, 5.0],
  ["INTEGRATE", BLUE, "GitHub, Jira, the trigger bus, and memory connect the system to your environment.", 8.73, 5.0],
];
// connectors first, so boxes sit cleanly on top of the line ends
const cxL = HX + 0.55, cxR = HX + HW - 0.55;
hA(s, 4.6, cxL, 2.6, { plain: true }); vA(s, cxL, 2.6, HY);
hA(s, cxR, 8.73, 2.6, { plain: true }); vA(s, cxR, 2.6, HY);
hA(s, 4.6, cxL, 5.8, { plain: true }); vA(s, cxL, 5.8, HY + HH);
hA(s, cxR, 8.73, 5.8, { plain: true }); vA(s, cxR, 5.8, HY + HH);
node(s, HX, HY, HW, HH, NAVY2, [
  { text: "Shared state", options: { fontSize: 11, color: CYAN, breakLine: true } },
  { text: "Graph and decision ledger", options: { fontSize: 15, bold: true, color: LIGHT } }]);
quads.forEach(([name, col, text, x, y]) => {
  rect(s, x, y, 4.0, 1.6, PANEL);
  node(s, x + 0.25, y + 0.2, 1.6, 0.4, col, name, { fs: 12, flat: true });
  tb(s, text, { x: x + 0.25, y: y + 0.7, w: 3.55, h: 0.8, fontSize: 13, color: INK, valign: "top" });
});
s.addNotes("Give the room four verbs to hold on to: decide, record, execute, integrate. Every group reads from and writes to the same shared graph and ledger in the middle, which is why a run can be traced end to end. Each part sits behind a typed interface, so adding a specialist or a new check does not touch the others. Next, how these parts take turns during one run.");

// ===================== 8. RUN AT A GLANCE =====================
s = p.addSlide(); header(s, 2, "Every run follows one path, and every step is recorded");
legend(s, [[TEAL, "model writes"], [NAVY, "program decides"], [GREEN, "independent check"], [BLUE, "Jira and GitHub"]], 6.1, 1.55);
const flow = [["Request\nor trigger", NAVY], ["Plan the\nwork", TEAL], ["Route", NAVY], ["Specialist\nwrites", TEAL], ["Verify", GREEN], ["Update Jira,\ndraft PR", BLUE]];
const FX0 = 0.62, FW = 1.72, FSTEP = 2.08, FY = 2.05, FH = 1.1, BUSY = 3.8, BUSH = 1.0;
flow.forEach((f, i) => {
  const x = FX0 + i * FSTEP;
  if (i < flow.length - 1) hA(s, x + FW, x + FSTEP, FY + FH / 2);
  vA(s, x + FW / 2, FY + FH, BUSY);
  node(s, x, FY, FW, FH, f[1], f[0], { fs: 13 });
});
node(s, FX0, BUSY, FSTEP * 5 + FW, BUSH, NAVY2, "", {});
tb(s, "Decision ledger, provenance graph, and traces", { x: 0.95, y: BUSY, w: 6.8, h: BUSH, fontSize: 15, bold: true, color: CYAN, valign: "middle" });
tb(s, "Every step writes here, in one signed record you can query.", { x: 7.6, y: BUSY, w: 4.85, h: BUSH, fontSize: 12, italic: true, color: MUTE, valign: "middle", align: "right" });
rect(s, 0.62, 5.2, FSTEP * 5 + FW, 1.1, PANEL, { flat: true });
tb(s, "The model works only in the two teal steps, and its output is captured so the run can be replayed. Every other step is ordinary code. Memory from earlier runs feeds the routing step.",
  { x: 0.95, y: 5.2, w: 11.5, h: 1.1, fontSize: 14, color: INK, valign: "middle" });
s.addNotes("This is the whole system on one slide, and the rest of part three zooms into each box in this order. Trace the top row left to right, then point at the dark bar: every step writes there, which is why a run can be audited and recovered. Next, how a run gets started in the first place.");

// ===================== 9. STARTING A RUN =====================
s = p.addSlide(); header(s, 3, "Most runs start in Claude Code; unattended ones start from an event");
const modes = [
  ["From Claude Code", "Type /cairn and the task; Claude Code runs Cairn.", "> /cairn <task>\n$ cairn plan \"<task>\"\n$ cairn run \"<task>\""],
  ["Each subtask", "Runs as its own Claude Code session with only its allowed tools.", "claude -p --model sonnet\n --permission-mode dontAsk\n --tools Read,Edit,Write"],
  ["From an event", "For unattended work driven by a schedule or a webhook.", "bus = TriggerBus(runner, ledger)\nbus.register(trigger)\nbus.dispatch(event)"],
];
const ENG_Y = 5.15;
modes.forEach((m, i) => {
  const x = 0.6 + i * 4.1, w = 3.85;
  vA(s, x + w / 2, 4.6, ENG_Y);
  rect(s, x, 1.8, w, 2.8, LIGHT, { border: LINE });
  circ(s, x + 0.3, 2.05, 0.42, TEAL);
  tb(s, String(i + 1), { x: x + 0.3, y: 2.05, w: 0.42, h: 0.42, align: "center", valign: "middle", bold: true, color: LIGHT, fontSize: 15 });
  tb(s, m[0], { x: x + 0.85, y: 2.05, w: 2.8, h: 0.42, fontSize: 17, bold: true, color: INK, valign: "middle" });
  tb(s, m[1], { x: x + 0.3, y: 2.6, w: 3.3, h: 0.6, fontSize: 13, color: SL, valign: "top" });
  rect(s, x + 0.3, 3.25, 3.25, 1.15, NAVY2, { flat: true, r: 0.05 });
  tb(s, m[2], { x: x + 0.45, y: 3.25, w: 3.05, h: 1.15, fontSize: 11, color: CYAN, fontFace: MONO, valign: "middle", lineSpacingMultiple: 1.15 });
});
node(s, 0.6, ENG_Y, 12.05, 0.9, NAVY, "Every run goes through the same engine: plan, route, verify, act, and record.", { fs: 15 });
tb(s, "The event path is how Cairn runs unattended. If an event is delivered twice, the second delivery replays the recorded result instead of acting again.",
  { x: 0.6, y: 6.3, w: 12.05, h: 0.6, fontSize: 13, color: SL });
s.addNotes("The team works in Claude Code, so that is the main door: type /cairn with the task, review the plan, and let Cairn run it. Each subtask runs as its own headless Claude Code session with only the tools Cairn grants, and nothing is committed without a person. The event path is the same engine running unattended, which powers the workflows in part four. Next, what that engine does once it has a task.");

// ===================== 10. TASK WORKFLOW =====================
s = p.addSlide(); header(s, 3, "A task becomes subtasks that run in ordered waves");
const PCX = 0.6, PCW = 1.5, CX0 = 2.4, CW = 10.3;
// phase column
const phases = [["Plan", 1.75, 0.8], ["Execute", 3.575, 0.8], ["Deliver", 5.42, 0.8]];
vA(s, PCX + PCW / 2, 1.75 + 0.8, 3.575);
vA(s, PCX + PCW / 2, 3.575 + 0.8, 5.42);
phases.forEach(([t, y, h]) => node(s, PCX, y, PCW, h, NAVY2, t, { fs: 14 }));
// plan row
const planRow = [["You describe\nthe task", LIGHT, INK, TEAL], ["Classify the\ndomains", TEAL], ["Split into\nsubtasks", TEAL], ["Order them\ninto waves", NAVY]];
planRow.forEach((r, i) => {
  const x = CX0 + i * 2.65;
  if (i < 3) hA(s, x + 2.35, x + 2.65, 2.15);
  node(s, x, 1.75, 2.35, 0.8, r[1], r[0], { fs: 13, color: r[2] || LIGHT, border: r[3] });
});
// execute row
rect(s, CX0, 2.95, CW, 2.05, PANEL, { flat: true });
rect(s, 2.65, 3.2, 4.0, 1.55, LIGHT, { border: LINE, flat: true });
tb(s, "Wave 1", { x: 2.8, y: 3.25, w: 2, h: 0.35, fontSize: 12, bold: true, color: TEAL });
node(s, 2.85, 3.68, 1.7, 0.85, NAVYCARD, "Route, write,\ncheck", { fs: 11.5, color: CYAN });
node(s, 4.75, 3.68, 1.7, 0.85, NAVYCARD, "Route, write,\ncheck", { fs: 11.5, color: CYAN });
hA(s, 6.65, 7.05, 4.1);
rect(s, 7.05, 3.2, 2.2, 1.55, LIGHT, { border: LINE, flat: true });
tb(s, "Wave 2", { x: 7.2, y: 3.25, w: 2, h: 0.35, fontSize: 12, bold: true, color: TEAL });
node(s, 7.3, 3.68, 1.7, 0.85, NAVYCARD, "Route, write,\ncheck", { fs: 11.5, color: CYAN });
tb(s, "Subtasks that only read run side by side; subtasks that edit take turns in the same checkout. A wave starts once the one before it has passed.",
  { x: 9.55, y: 3.2, w: 2.95, h: 1.55, fontSize: 13, color: SL, valign: "middle" });
// deliver row
node(s, CX0, 5.42, 2.9, 0.8, GREEN, "Tests and a\nreviewer check it", { fs: 13 });
hA(s, CX0 + 2.9, 5.7, 5.82);
node(s, 5.7, 5.42, 2.9, 0.8, BLUE, "Open a draft\npull request", { fs: 13 });
rect(s, 9.0, 5.42, 3.7, 0.8, LIGHT, { border: LINE });
tb(s, "If a check fails, the run stops before the next wave and asks a person. It never merges by itself.",
  { x: 9.2, y: 5.42, w: 3.35, h: 0.8, fontSize: 12, color: INK, valign: "middle" });
tb(s, "A finished plan is cached. The same task on the same code replays that plan instead of planning again.",
  { x: CX0, y: 6.45, w: CW, h: 0.4, fontSize: 12, italic: true, color: SL });
s.addNotes("This answers the most common question: what happens when I give it a task. Walk the plan row once. Then stop on the execution box, because the waves are where the speed comes from: independent subtasks that only read run side by side. Finish on the deliver row and stress that the end state is a draft pull request for a person to review. Next, how it decides how big each subtask is.");

// ===================== 11. CODE GRAPH =====================
s = p.addSlide(); header(s, 3, "A code graph measures how far a change reaches");
const NW = 1.85, NH = 0.7;
const gp = { x: 1.0, y: 3.65 }, gv = { x: 4.3, y: 2.35 }, gf = { x: 4.3, y: 4.95 }, gh = { x: 7.35, y: 2.35 }, gr = { x: 7.35, y: 4.95 };
const SPX = 3.6;
hA(s, gp.x + NW, SPX, gp.y + NH / 2, { plain: true });
vA(s, SPX, gv.y + NH / 2, gf.y + NH / 2, { plain: true });
hA(s, SPX, gv.x, gv.y + NH / 2);
hA(s, SPX, gf.x, gf.y + NH / 2);
hA(s, gv.x + NW, gh.x, gv.y + NH / 2);
node(s, gp.x, gp.y, NW, NH, RED, "parse()", { mono: true, fs: 13 });
node(s, gv.x, gv.y, NW, NH, AMBER, "validate()", { mono: true, fs: 13 });
node(s, gf.x, gf.y, NW, NH, AMBER, "format()", { mono: true, fs: 13 });
node(s, gh.x, gh.y, NW, NH, AMBER, "handle()", { mono: true, fs: 13 });
node(s, gr.x, gr.y, NW, NH, PANEL, "report()", { mono: true, fs: 13, color: MUTE, border: LINE });
legend(s, [[RED, "changed"], [AMBER, "reached by the change"], [LINE, "not reached"]], 1.0, 6.05);
rect(s, 9.6, 1.95, 3.1, 3.7, PANEL);
tb(s, "Why it matters", { x: 9.85, y: 2.15, w: 2.7, h: 0.4, fontSize: 15, bold: true, color: INK });
tb(s, "The graph is built from the actual code: its functions, calls, imports, and classes. An arrow follows a change to the code that calls it. The router uses that reach to pick the model tier and the budget, so the effort matches the real size of the change.",
  { x: 9.85, y: 2.65, w: 2.7, h: 3.6, fontSize: 13, color: SL, valign: "top" });
s.addNotes("Walk the arrows: changing parse() reaches validate() and format(), which call it, and handle() calls validate(), so it is reached too. report() is untouched. A wider reach means a stronger model and a larger budget. Calls are matched by name, so the graph can overcount, which is the safe direction for estimating impact. Next, how that size feeds the routing decision.");

// ===================== 12. ROUTER =====================
s = p.addSlide(); header(s, 3, "A versioned policy picks the specialist and the model");
const ins = ["Task domain and action", "Size from the code graph", "Budget remaining", "Agent permissions", "Past reliability"];
const IX = 0.6, IW = 2.55, IH = 0.5, IY0 = 1.95, IST = 0.66, SP2 = 3.55;
ins.forEach((t, i) => hA(s, IX + IW, SP2, IY0 + i * IST + IH / 2, { plain: true }));
vA(s, SP2, IY0 + IH / 2, IY0 + 4 * IST + IH / 2, { plain: true });
const MIDY = IY0 + 2 * IST + IH / 2;
hA(s, SP2, 3.95, MIDY);
ins.forEach((t, i) => node(s, IX, IY0 + i * IST, IW, IH, PANEL, t, { fs: 12, color: INK, border: LINE, flat: true }));
node(s, 3.95, MIDY - 0.55, 2.3, 1.1, NAVY, "Versioned\npolicy table", { fs: 14 });
hA(s, 6.25, 6.65, MIDY);
rect(s, 6.65, 1.95, 3.9, 3.15, PANEL);
tb(s, "Scored candidates", { x: 6.9, y: 2.08, w: 3.4, h: 0.4, fontSize: 14, bold: true, color: INK });
[["security-reviewer\non Sonnet", "880", GREEN], ["security-reviewer\non Opus", "680", MUTE]].forEach((r, i) => {
  const y = 2.6 + i * 0.95;
  rect(s, 6.9, y, 3.4, 0.8, LIGHT, { border: LINE, flat: true });
  tb(s, r[0], { x: 7.05, y, w: 2.3, h: 0.8, fontSize: 12, bold: i === 0, color: INK, valign: "middle" });
  tb(s, r[1], { x: 9.3, y, w: 0.9, h: 0.8, fontSize: 19, bold: true, color: r[2], valign: "middle", align: "center" });
});
tb(s, "Margin of 200 is recorded with the decision.", { x: 6.9, y: 4.5, w: 3.45, h: 0.45, fontSize: 11.5, italic: true, color: SL });
hA(s, 10.55, 10.95, MIDY);
node(s, 10.95, MIDY - 0.75, 1.75, 1.5, TEAL, "Work goes to\nsecurity-reviewer\non Sonnet", { fs: 12 });
rect(s, 0.6, 5.4, 12.1, 0.95, PANEL, { flat: true });
tb(s, "Example: a small security check. Both options can do the job, but Opus carries a larger cost penalty on a task this size, so Sonnet wins. The same request under the same policy version always routes the same way.",
  { x: 0.9, y: 5.4, w: 11.5, h: 0.95, fontSize: 13, color: INK, valign: "middle" });
tb(s, "Learned routers add about 4% quality while cutting about 31% of cost (LLMRouterBench, 2026), so here routing is a cost and permission decision.",
  { x: 0.6, y: 6.55, w: 12.1, h: 0.4, fontSize: 11, italic: true, color: MUTE });
s.addNotes("This is a real decision taken from the system, not a mock-up. Five signals go into a policy table, which is versioned like code, and the table scores every candidate. No model takes part in routing, which is why a route can be reproduced exactly. The margin is the gap between the top two scores, and a small margin is flagged for a person. Next, what happens after the specialist writes its work.");

// ===================== 13. VERIFICATION GATE =====================
s = p.addSlide(); header(s, 3, "Independent checkers decide when work is done");
const VM = [2.25, 3.7, 5.15]; // row centres
const S1 = 2.95, S2 = 6.85, S3 = 9.65;
hA(s, 2.5, S1, 3.7, { plain: true }); vA(s, S1, VM[0], VM[2], { plain: true });
VM.forEach((m) => { hA(s, S1, 3.4, m); hA(s, 6.4, S2, m, { plain: true }); });
vA(s, S2, VM[0], VM[2], { plain: true }); hA(s, S2, 7.3, 3.7);
hA(s, 9.2, S3, 3.7, { plain: true }); vA(s, S3, VM[0], VM[2], { plain: true });
VM.forEach((m) => hA(s, S3, 10.1, m));
node(s, 0.6, 3.25, 1.9, 0.9, TEAL, "Proposed\nwork", { fs: 14 });
[["Code review", "Anthropic model family"], ["Test suite", "CI, not a model"], ["Security scan", "scanner, not a model"]].forEach((v, i) => {
  const y = VM[i] - 0.45;
  rect(s, 3.4, y, 3.0, 0.9, PANEL);
  tb(s, v[0], { x: 3.6, y: y + 0.08, w: 2.7, h: 0.4, fontSize: 14, bold: true, color: INK });
  tb(s, v[1], { x: 3.6, y: y + 0.46, w: 2.7, h: 0.36, fontSize: 11.5, italic: true, color: SL });
});
node(s, 7.3, 3.25, 1.9, 0.9, NAVY, "Combine\nverdicts", { fs: 14 });
[["Pass", "the work moves on", GREEN], ["Escalate", "a person decides", AMBER], ["Reject", "the work stops", RED]].forEach((o, i) => {
  node(s, 10.1, VM[i] - 0.4, 2.6, 0.8, o[2], [
    { text: o[0], options: { bold: true, fontSize: 14, breakLine: true } },
    { text: o[1], options: { bold: false, fontSize: 11.5 } }]);
});
rect(s, 0.6, 5.88, 12.1, 0.8, PANEL, { flat: true });
tb(s, "One reject stops the work. A pass needs agreement from at least two different kinds of checker, because checkers of the same kind share the same blind spots. Anything in between goes to a person.",
  { x: 0.9, y: 5.88, w: 11.5, h: 0.8, fontSize: 13, color: INK, valign: "middle" });
tb(s, "Each checker returns a machine-readable verdict. Reading that instead of free text cut action mismatches from about 22% to about 1% in a 2026 study.",
  { x: 0.6, y: 6.82, w: 12.1, h: 0.4, fontSize: 11, italic: true, color: MUTE });
s.addNotes("This is the check that replaces self-grading. The detail worth explaining is the rule about different kinds of checker: three reviewers that are all the same model are really one opinion repeated three times. Every check runs, so one failure can never be outvoted. Next, the rules for what the system may do on its own once work passes.");

// ===================== 14. AUTONOMY =====================
s = p.addSlide(); header(s, 3, "Autonomy rules decide when it acts and when it asks");
const QX = 0.6, QW = 5.6, QH = 0.85, QD = 3.4;
const qs = [
  ["Does the action change anything outside the system?", 1.8, "No", GREEN, "Allowed", "Reading and analysis run freely."],
  ["Is it a merge, deploy, delete, or install?", 3.05, "Yes", AMBER, "A person approves", "Never automatic. Refused outright on untrusted input."],
  ["Is it reversible, and did the work pass the checks?", 4.3, "Yes", GREEN, "Allowed", "For example, a branch, its push, or a draft pull request."],
];
const downLabels = ["Yes", "No", "No"];
qs.forEach((q, i) => {
  const mid = q[1] + QH / 2, nextTop = i < 2 ? qs[i + 1][1] : 5.55;
  vA(s, QD, q[1] + QH, nextTop);
  tb(s, downLabels[i], { x: QD + 0.12, y: q[1] + QH + 0.02, w: 0.6, h: 0.36, fontSize: 11.5, bold: true, color: SL, valign: "middle" });
  hA(s, QX + QW, 7.1, mid);
  tb(s, q[2], { x: QX + QW + 0.1, y: mid - 0.38, w: 0.8, h: 0.32, fontSize: 11.5, bold: true, color: q[3] });
  rect(s, QX, q[1], QW, QH, PANEL);
  tb(s, q[0], { x: QX + 0.25, y: q[1], w: QW - 0.4, h: QH, fontSize: 14, bold: true, color: INK, valign: "middle" });
  node(s, 7.1, mid - 0.32, 2.45, 0.64, q[3], q[4], { fs: 13 });
  tb(s, q[5], { x: 9.75, y: mid - 0.42, w: 2.95, h: 0.84, fontSize: 12.5, color: SL, valign: "middle" });
});
node(s, QX, 5.55, QW, 0.75, AMBER, "Otherwise, a person approves", { fs: 14 });
tb(s, "The operator sets the mode for each environment, and the agent cannot raise it. A read-only role can never make changes, whatever the task asks for.",
  { x: 7.1, y: 5.55, w: 5.6, h: 0.75, fontSize: 12.5, color: SL, valign: "middle" });
s.addNotes("Read the diagram from the top. Most of the room's safety questions are answered here. Say two things out loud: the four highest-risk actions are never automatic, and untrusted input makes every answer stricter. Unknown actions are treated as risky by default, so a renamed command cannot slip through. Next, where all of these decisions are written down.");

// ===================== 15. LEDGER =====================
s = p.addSlide(); header(s, 3, "Every decision lands in a signed, linked record", true);
const led = [
  ["Signed and append-only", "Each decision is one signed entry, so changing or removing one breaks verification of the whole chain."],
  ["Searchable by key", "You can ask why a subtask was handled a certain way and get the answer from a query instead of a log search."],
  ["Erasable where required", "Sensitive content is encrypted per entry, so deleting its key removes it while the record still verifies."],
];
led.forEach((c, i) => {
  const x = 0.6 + i * 4.1;
  rect(s, x, 1.85, 3.85, 1.8, NAVYCARD, { border: "27455F" });
  tb(s, c[0], { x: x + 0.3, y: 2.05, w: 3.3, h: 0.45, fontSize: 16, bold: true, color: CYAN });
  tb(s, c[1], { x: x + 0.3, y: 2.55, w: 3.3, h: 1.3, fontSize: 13.5, color: "C7D4DE", valign: "top" });
});
tb(s, "One correlation id threads through the whole run", { x: 0.6, y: 4.35, w: 11, h: 0.4, fontSize: 16, bold: true, color: LIGHT });
const chain = ["Trigger event", "Trace", "Jira ticket", "Branch and PR", "Decisions"];
const CHW = 2.1, CHST = 2.49, CHY = 4.95, CHH = 0.72;
hA(s, 0.6 + CHW / 2, 0.6 + 4 * CHST + CHW / 2, CHY + CHH / 2, { plain: true, color: TEAL, width: 2.5 });
chain.forEach((c, i) => node(s, 0.6 + i * CHST, CHY, CHW, CHH, NAVY2, c, { fs: 13.5, color: CYAN, border: "27455F" }));
tb(s, "Traces follow the OpenTelemetry convention for model calls, with one extra span that records why each choice was made.",
  { x: 0.6, y: 6.0, w: 12.1, h: 0.5, fontSize: 13, italic: true, color: MUTE });
s.addNotes("This is how work is tracked. The thread in the middle is the practical part: from a Jira ticket you can reach the trace, the branch, and every decision, and from any decision you can reach back to the ticket. Because the traces follow a standard, they drop into whatever observability tool the team already uses. Next, how one of these records is turned into a plain explanation.");

// ===================== 16. EXPLAINABILITY =====================
s = p.addSlide(); header(s, 3, "Any decision can be explained from its own numbers");
const ex = [["The decision is recorded\nwith its scores", NAVY], ["A fixed template turns\nthe scores into text", NAVY], ["An auditor changes an input\nand checks the result moves", GREEN]];
ex.forEach((e, i) => {
  const x = 0.6 + i * 4.2;
  if (i < 2) hA(s, x + 3.7, x + 4.2, 2.17);
  node(s, x, 1.75, 3.7, 0.85, e[1], e[0], { fs: 13 });
});
rect(s, 0.6, 2.9, 12.1, 1.95, NAVY2, { flat: true, r: 0.05 });
tb(s, "Real output for the routing example on the previous slides", { x: 0.85, y: 3.0, w: 8, h: 0.35, fontSize: 11, italic: true, color: MUTE });
tb(s, "ROUTE:security-reviewer: security-reviewer:claude-sonnet-5 (claude-sonnet-5, effort high).\nRule r-security@policy-2026.09.1, 2 candidates weighed.\nScore 880/1000 (autonomy_fit 0, cost_penalty 120, reliability 0, skill_match 1000).\nDecisive: cost_penalty. Without it, the winner would lose its lead.\nMargin 200 over the runner-up.\nRunner-up security-reviewer:claude-opus-4-8: lower score (680 < 880).",
  { x: 0.85, y: 3.35, w: 11.7, h: 1.9, fontSize: 11.5, color: CYAN, fontFace: MONO, valign: "top", lineSpacingMultiple: 1.15 });
rect(s, 0.6, 5.15, 12.1, 0.95, PANEL, { flat: true });
tb(s, "It answers the questions people actually ask: why this specialist was chosen, why the runner-up lost, and which factor would have changed the outcome. No second model writes the explanation, so it cannot drift from the decision.",
  { x: 0.9, y: 5.15, w: 11.5, h: 0.95, fontSize: 13, color: INK, valign: "middle" });
s.addNotes("This output is unedited, from the same decision shown on the router slide. A factor counts as decisive when, without it, the winner would lose its lead, which anyone can check. Fit is not decisive here because both models score 1000 on it. The auditor in the green box does exactly that on a sample of decisions. Be precise if challenged: the explanation matches the decision the policy made, and it does not claim to describe a model's inner reasoning. Next, how the system improves from one run to the next.");

// ===================== 17. MEMORY =====================
s = p.addSlide(); header(s, 3, "Memory makes routing better with every run");
const MW = 2.9, MH = 0.85;
const A = { x: 1.0, y: 2.0 }, B = { x: 6.0, y: 2.0 }, C = { x: 6.0, y: 4.3 }, D = { x: 1.0, y: 4.3 };
hA(s, A.x + MW, B.x, A.y + MH / 2);
vA(s, B.x + MW / 2, B.y + MH, C.y);
hA(s, C.x, D.x + MW, C.y + MH / 2);
vA(s, D.x + MW / 2, D.y, A.y + MH);
node(s, A.x, A.y, MW, MH, NAVY, "A run finishes", { fs: 14 });
node(s, B.x, B.y, MW, MH, NAVY, "Its outcome is recorded", { fs: 14 });
node(s, C.x, C.y, MW, MH, NAVY, "Reliability is updated", { fs: 14 });
node(s, D.x, D.y, MW, MH, TEAL, "Routing favors\nproven agents", { fs: 14 });
tb(s, "Each run makes the next routing decision better informed.", { x: A.x + MW + 0.2, y: 3.15, w: B.x - A.x - MW - 0.4, h: 0.85, fontSize: 12.5, italic: true, color: SL, align: "center", valign: "middle" });
hA(s, B.x + MW, 9.55, B.y + MH / 2, { plain: true, dash: true });
rect(s, 9.55, 1.85, 3.15, 1.15, PANEL);
tb(s, "Each record holds the agent, the domain, the verdict, and whether it passed.", { x: 9.75, y: 1.85, w: 2.8, h: 1.15, fontSize: 12.5, color: INK, valign: "middle" });
hA(s, 9.55, C.x + MW, C.y + MH / 2, { dash: true });
rect(s, 9.55, 4.15, 3.15, 1.15, PANEL);
tb(s, "Old records expire and stop counting, because stale history is what usually goes wrong.", { x: 9.75, y: 4.15, w: 2.8, h: 1.15, fontSize: 12.5, color: INK, valign: "middle" });
rect(s, 0.6, 5.65, 12.1, 0.9, NAVY);
tb(s, "Memory only nudges the router score. It never overrides a policy rule or a permission, so it improves routing without taking control of it.",
  { x: 0.95, y: 5.65, w: 11.4, h: 0.9, fontSize: 14, color: LIGHT, valign: "middle" });
s.addNotes("Follow the loop clockwise from the top left. The two side notes answer the obvious questions: what is stored, and how old history stops mattering. Keep the claim modest, as the bottom bar does. Memory is a small, bounded bonus in the routing score and can never outweigh a permission. Next, how all of this shows up in Jira and GitHub.");

// ===================== 18. JIRA AND GITHUB =====================
s = p.addSlide(); header(s, 3, "Each outcome writes back to Jira and GitHub");
const jf = [["Read the ticket\nor alert", BLUE], ["Quarantine\nthe text", NAVY], ["Route and\nverify", NAVY], ["Write back\nthe result", BLUE]];
jf.forEach((f, i) => {
  const x = 0.62 + i * 3.13;
  if (i < 3) hA(s, x + 2.7, x + 3.13, 2.05);
  node(s, x, 1.7, 2.7, 0.7, f[1], f[0], { fs: 12.5 });
});
const COLX = [2.3, 4.95, 7.6, 10.25], COLW = 2.45;
[["Fix ready", GREEN], ["Needs a person", AMBER], ["SLO breached", RED], ["Nothing to fix", NAVY]].forEach((h, i) =>
  node(s, COLX[i], 2.75, COLW, 0.5, h[1], h[0], { fs: 13, flat: true }));
node(s, 0.62, 3.4, 1.5, 1.45, BLUE, "Jira", { fs: 14 });
node(s, 0.62, 5.0, 1.5, 1.15, INK, "GitHub", { fs: 14 });
const jira = [
  "Links the draft PR to the ticket and comments with what changed.",
  "Comments with the reason it stopped, such as an approval rule or a flagged input.",
  "Opens one incident subtask that names the failed check.",
  "Comments that the code is not affected, or notes a healthy check.",
];
jira.forEach((t, i) => {
  rect(s, COLX[i], 3.4, COLW, 1.45, PANEL, { flat: true });
  tb(s, t, { x: COLX[i] + 0.15, y: 3.4, w: COLW - 0.3, h: 1.45, fontSize: 12.5, color: INK, valign: "middle" });
});
rect(s, COLX[0], 5.0, COLW, 1.15, PANEL, { flat: true });
tb(s, "Creates a branch and opens a draft pull request.", { x: COLX[0] + 0.15, y: 5.0, w: COLW - 0.3, h: 1.15, fontSize: 12.5, color: INK, valign: "middle" });
rect(s, COLX[1], 5.0, COLX[3] + COLW - COLX[1], 1.15, PANEL, { flat: true });
tb(s, "Creates nothing. Only a ready fix produces a branch and a draft pull request, and a person always does the merge.",
  { x: COLX[1] + 0.2, y: 5.0, w: COLX[3] + COLW - COLX[1] - 0.4, h: 1.15, fontSize: 12.5, color: INK, valign: "middle" });
tb(s, "Every write carries an idempotency key, so a retried event never posts twice or opens a second pull request.",
  { x: 0.62, y: 6.4, w: 12.1, h: 0.4, fontSize: 12, italic: true, color: SL });
s.addNotes("This is the integration the team will touch most, so be concrete. The top row is the path every ticket or alert takes. The grid shows exactly what gets written for each possible outcome, and the GitHub row makes the point that only a ready fix produces anything in the repository. The Jira comment is written from the same record as the ledger entry, so the two never disagree. Next, two workflows that use every piece we just covered.");

// ===================== 19. USE CASE: CVE =====================
s = p.addSlide(); header(s, 4, "A new vulnerability becomes a draft fix, start to finish");
const cve = [
  ["A security webhook delivers a new advisory.", "Trigger bus", NAVY],
  ["The advisory text is quarantined and its fields are validated.", "Security layer", NAVY],
  ["A read-only security specialist checks whether the code is affected.", "Router to specialist", TEAL],
  ["If it is affected, an implementer writes the fix.", "Router to specialist", TEAL],
  ["The fix has to pass the independent checkers.", "Verification gate", GREEN],
  ["Opening a branch and a draft PR is allowed because both are reversible.", "Autonomy rules", NAVY],
  ["The PR is opened, the ticket is linked, and every step is recorded.", "Jira, GitHub, ledger", BLUE],
];
const RY0 = 1.75, RH = 0.56, RST = 0.66, SPX2 = 0.86;
vA(s, SPX2, RY0 + RH / 2, RY0 + 6 * RST + RH / 2, { plain: true, color: TEAL, width: 2.5 });
cve.forEach((c, i) => {
  const y = RY0 + i * RST;
  circ(s, SPX2 - 0.22, y + RH / 2 - 0.22, 0.44, TEAL);
  tb(s, String(i + 1), { x: SPX2 - 0.22, y: y + RH / 2 - 0.22, w: 0.44, h: 0.44, align: "center", valign: "middle", fontSize: 14, bold: true, color: LIGHT });
  rect(s, 1.35, y, 8.3, RH, PANEL, { flat: true });
  tb(s, c[0], { x: 1.55, y, w: 8.0, h: RH, fontSize: 14, color: INK, valign: "middle" });
  node(s, 9.85, y + 0.07, 2.85, RH - 0.14, c[2], c[1], { fs: 12, flat: true });
});
tb(s, "Nobody prompts this run. If the advisory contains an injection attempt, the run stops at step 2 and asks a person.",
  { x: 1.35, y: 6.45, w: 11.35, h: 0.45, fontSize: 13, italic: true, color: TEAL });
s.addNotes("This slide ties part three together: each step names the component from the earlier slides that handles it. Two things to stress. The run starts on its own from a webhook, and the agent can open a branch and a draft by itself because both are reversible, while the merge stays with a person. If the webhook fires twice, the second delivery replays the first result, so there is still only one pull request. Next, the same machinery on a schedule.");

// ===================== 20. USE CASE: SRE =====================
s = p.addSlide(); header(s, 4, "A nightly check opens an incident when an SLO breaks");
const SY = 3.0;
hA(s, 2.9, 3.35, SY);
hA(s, 5.75, 6.2, SY, { plain: true }); vA(s, 6.2, 2.15, 3.85, { plain: true });
hA(s, 6.2, 6.65, 2.15); hA(s, 6.2, 6.65, 3.85);
hA(s, 9.65, 10.1, 2.15, { plain: true }); hA(s, 9.65, 10.1, 3.85, { plain: true });
vA(s, 10.1, 2.15, 3.85, { plain: true }); hA(s, 10.1, 10.5, SY);
node(s, 0.6, SY - 0.45, 2.3, 0.9, NAVY, "A nightly\ncron fires", { fs: 13.5 });
node(s, 3.35, SY - 0.45, 2.4, 0.9, NAVY, "A read-only\nprobe runs", { fs: 13.5 });
node(s, 6.65, 1.8, 3.0, 0.7, GREEN, "Healthy: note it on the ticket", { fs: 12.5 });
node(s, 6.65, 3.5, 3.0, 0.7, RED, "Breached: open one incident", { fs: 12.5 });
node(s, 10.5, SY - 0.45, 2.2, 0.9, NAVY, "Recorded in\nthe ledger", { fs: 13.5 });
const safe = [
  ["Read-only role", "It observes and reports, and it cannot change anything itself."],
  ["Validated input", "A malformed event is recorded as a rejection instead of crashing the run."],
  ["Bounded runs", "A budget ceiling and a kill switch cap every run, and a repeat delivery replays rather than reopening."],
];
tb(s, "Why it is safe to run unattended", { x: 0.6, y: 4.55, w: 8, h: 0.4, fontSize: 15, bold: true, color: INK });
safe.forEach((c, i) => {
  const x = 0.6 + i * 4.1;
  rect(s, x, 5.05, 3.85, 1.3, PANEL);
  tb(s, c[0], { x: x + 0.25, y: 5.15, w: 3.4, h: 0.4, fontSize: 14, bold: true, color: TEAL });
  tb(s, c[1], { x: x + 0.25, y: 5.55, w: 3.4, h: 0.95, fontSize: 12.5, color: SL, valign: "top" });
});
s.addNotes("Same engine, started by a schedule instead of a person or a webhook. This is the pattern an SRE or on-call team cares about: it will tell you and open one incident, but it will not try to repair production on its own. A check run twice on the same day is keyed by the check and the date, so it never opens a second incident. Next, a closer look at the security design behind all of this.");

// ===================== 21. SECURITY =====================
s = p.addSlide(); header(s, 5, "Security is part of the architecture, not an add-on", true);
const sec = [
  ["Quarantine", "Outside text is checked for injection and fenced off before any model reads it."],
  ["Least privilege", "Each agent has a permission scope, and the router never sends it work outside that scope."],
  ["Hard limits", "Caps on cost, steps, and time, plus a kill switch for new work, keep every run small."],
  ["Sandbox", "The agents' code cannot read your credentials or Cairn's state, or reach the network."],
  ["Own worktree", "Each run works on its own branch; your checkout is never touched, and state lives outside it."],
  ["Signed audit trail", "Decisions are signed and chained; the journal refuses rows it did not write."],
];
sec.forEach((c, i) => {
  const x = 0.6 + (i % 3) * 4.1, y = 1.85 + Math.floor(i / 3) * 1.95;
  rect(s, x, y, 3.85, 1.65, NAVYCARD, { border: "27455F" });
  tb(s, c[0], { x: x + 0.3, y: y + 0.2, w: 3.3, h: 0.45, fontSize: 16, bold: true, color: CYAN });
  tb(s, c[1], { x: x + 0.3, y: y + 0.68, w: 3.3, h: 0.85, fontSize: 13, color: "C7D4DE", valign: "top" });
});
tb(s, "These controls map to the OWASP lists for LLM and agentic applications. Detecting an attack helps, but the protection itself is architectural.",
  { x: 0.6, y: 5.75, w: 12.1, h: 0.5, fontSize: 12.5, italic: true, color: MUTE });
s.addNotes("The autonomy slide covered when the system acts. This one covers the containment underneath it. If you are pressed, the sentence to repeat is that detection can fail, so the real protection is structural: scoped permissions, small limits, and a signed record of everything. The system passed two independent security reviews, and every finding was fixed and tested. Next, the limits we are honest about.");

// ===================== 22. STRAIGHT ANSWERS =====================
s = p.addSlide(); header(s, 5, "What deterministic means here, stated plainly");
const det = [
  ["What we claim", GREEN, "EAF7F1", [
    "Scheduling and routing depend only on their inputs and the policy version.",
    "A recorded run replays exactly, and a cached plan is reused unchanged.",
    "Each explanation matches the decision the policy made, and an auditor checks it.",
  ]],
  ["What we do not claim", RED, "FBEEEE", [
    "That the model itself is deterministic, since nobody controls that on a hosted API.",
    "That an explanation describes the model's inner reasoning.",
    "That the routing margin is a confidence level. It is a signal to escalate.",
  ]],
];
det.forEach((d, i) => {
  const x = 0.6 + i * 6.2;
  rect(s, x, 1.85, 5.9, 4.1, d[2], { border: d[1] });
  tb(s, d[0], { x: x + 0.35, y: 2.1, w: 5.2, h: 0.5, fontSize: 19, bold: true, color: d[1] });
  tb(s, d[3].map((t) => ({ text: t, options: { bullet: { code: "2022" }, breakLine: true, paraSpaceAfter: 16 } })),
    { x: x + 0.35, y: 2.85, w: 5.25, h: 2.95, fontSize: 16.5, color: INK, valign: "top" });
});
s.addNotes("Bring this up before anyone forces you to. Stating the limits plainly is what earns a technical room's trust. The value is a control plane you can replay and audit, wrapped around a model you cannot, and that is what makes a run reviewable and recoverable. Next, where the project stands.");

// ===================== 23. STATUS =====================
s = p.addSlide(); header(s, 5, "Where the project stands today");
[["236", "automated tests passing", TEAL], ["19", "subsystems behind typed interfaces", NAVY], ["0", "open security findings", GREEN]].forEach((st, i) => {
  const x = 0.6 + i * 4.1;
  rect(s, x, 1.85, 3.85, 1.75, PANEL);
  tb(s, st[0], { x: x + 0.3, y: 1.98, w: 3.3, h: 0.95, fontSize: 50, bold: true, color: st[2] });
  tb(s, st[1], { x: x + 0.32, y: 2.95, w: 3.4, h: 0.5, fontSize: 13.5, color: SL });
});
rect(s, 0.6, 3.9, 5.95, 1.95, LIGHT, { border: LINE });
tb(s, "Working today", { x: 0.9, y: 4.05, w: 5, h: 0.45, fontSize: 16, bold: true, color: GREEN });
tb(s, "Every feature in this deck runs end to end, including both workflows and runs started from Claude Code, which were checked live on a small repository.",
  { x: 0.9, y: 4.55, w: 5.45, h: 1.2, fontSize: 13.5, color: INK, valign: "top" });
rect(s, 6.75, 3.9, 5.95, 1.95, NAVY);
tb(s, "Next steps, all infrastructure", { x: 7.05, y: 4.05, w: 5.4, h: 0.45, fontSize: 16, bold: true, color: CYAN });
tb(s, "A live run against real Jira, Confluence, and Slack workspaces, the signing key in a key manager, a production workflow engine and graph database behind the existing interfaces, and a formal benchmark evaluation.",
  { x: 7.05, y: 4.55, w: 5.45, h: 1.2, fontSize: 13.5, color: "C7D4DE", valign: "top" });
s.addNotes("End the build story on a confident note. Every feature shown today runs and is tested, and what remains needs an account or a piece of infrastructure rather than a new design. Each next step already has an interface waiting for it, so adoption is a wiring task, not a rewrite. Then open the floor.");

// ===================== 24. QUESTIONS =====================
s = p.addSlide(); header(s, 5, "Questions", true);
const qa = [
  ["Which models can it use?", "Anthropic, OpenAI, or AWS Bedrock, with your own key. Others plug into the same interface."],
  ["Does it ever merge code?", "No. It opens a draft, and a person merges. Merging is never an automatic action."],
  ["How do we audit a run?", "Query the signed ledger by run, subtask, or trace. Every decision carries its reason."],
  ["What if a ticket is malicious?", "The text is quarantined, an injection attempt goes to a person, and decisions use validated fields."],
  ["Can a run overspend?", "Not once you set a budget. A run that crosses its cost, step, or time cap stops, and a kill switch blocks new runs at once."],
  ["Can we reproduce a route?", "Yes. The same inputs under the same policy version always route the same way."],
];
qa.forEach((c, i) => {
  const x = 0.6 + (i % 2) * 6.15, y = 1.75 + Math.floor(i / 2) * 1.62;
  rect(s, x, y, 5.95, 1.42, NAVYCARD, { border: "27455F" });
  tb(s, c[0], { x: x + 0.3, y: y + 0.15, w: 5.4, h: 0.42, fontSize: 15, bold: true, color: CYAN });
  tb(s, c[1], { x: x + 0.3, y: y + 0.58, w: 5.4, h: 0.75, fontSize: 13, color: "D4DEE6", valign: "top" });
});
s.addNotes("Invite questions and let these six back you up. Most questions about why the system did something are best answered by querying a real run, so offer to pull up a ledger entry live. For depth beyond these answers, point people to the research and design-decision documents in the repository.");

p.writeFile({ fileName: "/Users/josesantiagoechevarria/Agent/cairn/Cairn-Technical-Overview.pptx" }).then((f) => console.log("WROTE", f));
