// Cells come from untrusted files: they only ever enter the page as text, never as HTML.

const $ = (id) => document.getElementById(id);

function element(tag, properties = {}, ...children) {
  const { dataset, ...rest } = properties;
  const node = Object.assign(document.createElement(tag), rest);
  Object.assign(node.dataset, dataset);
  node.append(...children);
  return node;
}

/** A row of choices that behaves like radio buttons, keyboard included. */
function choices(container, options, selected, onChange) {
  container.replaceChildren(
    ...options.map(([value, text]) => {
      const input = element("input", { type: "radio", name: container.id, value });
      input.checked = value === selected;
      input.addEventListener("change", () => onChange(value));
      return element("label", {}, input, text);
    }),
  );
}

// --- The trap ---------------------------------------------------------------------------------

const MARKS = {
  damaged: ["!", "Damaged by Excel"],
  "edit-lost": ["✕", "Edit lost"],
  "wrong-row": ["⇄", "Belongs to another patient"],
  asked: ["?", "Asks you"],
  kept: ["✎", "Edit kept"],
  restored: ["↺", "Restored"],
};

const STRATEGIES = {
  excel: [
    "Leave it",
    (n) => `${n.damaged} of 56 cells are wrong. All eight samples have the same ID.`,
  ],
  original: [
    "Go back to the original",
    (n) => `The damage is gone, and so are all ${n["edit-lost"]} edits. With 300 edits, you start again.`,
  ],
  paste: [
    "Paste the original columns back",
    (n) =>
      `${n["wrong-row"]} cells now belong to a different patient, because the rows were sorted. ` +
      "Nothing looks broken, which makes it the worst result.",
  ],
  unmangle: [
    "Unmangle",
    (n) => `${n.restored} cells restored and no edit overwritten. Where the answer is not in the files, it does not guess: it asks about ${n.asked}.`,
  ],
};

function showStrategy(demo, name) {
  const { rows, states, counts } = demo.strategies[name];
  $("outcome").textContent = STRATEGIES[name][1](counts);
  $("asked").hidden = name !== "unmangle";
  const head = element("tr", {}, element("th"));
  head.append(...demo.header.map((text) => element("th", { scope: "col" }, text)));
  const body = rows.map((row, r) => {
    const line = element("tr", {}, element("th", { scope: "row" }, String(r + 2)));
    row.forEach((text, c) => {
      const mark = MARKS[states[r][c]];
      const cell = element("td", {}, text);
      if (mark) {
        cell.className = `mark ${states[r][c]}`;
        cell.dataset.icon = mark[0];
        cell.title = mark[1];
      }
      line.append(cell);
    });
    return line;
  });
  $("sheet").replaceChildren(
    element("thead", {}, head),
    element("tbody", {}, ...body),
  );
  $("legend").replaceChildren(
    ...Object.entries(MARKS)
      .filter(([state]) => counts[state])
      .map(([state, [icon, label]]) =>
        element("li", { className: state }, element("b", {}, icon), ` ${label}: ${counts[state]}`),
      ),
  );
}

// --- The quiz ---------------------------------------------------------------------------------

function showQuiz(questions) {
  let answered = 0;
  let right = 0;
  const items = questions.map(({ before, after, excel, why }) => {
    const answer = element("p", { className: "answer", hidden: true });
    const buttons = [["Excel", true], ["A person", false]].map(([text, guess]) => {
      const button = element("button", { type: "button" }, text);
      button.addEventListener("click", () => {
        buttons.forEach((other) => (other.disabled = true));
        const correct = guess === excel;
        answered += 1;
        right += correct;
        answer.className = `answer ${correct ? "right" : "wrong"}`;
        answer.textContent = `${correct ? "Right" : "Wrong"}: it was ${excel ? "Excel" : "a person"}. ${why}`;
        answer.hidden = false;
        $("score").textContent =
          answered === questions.length
            ? `You got ${right} of ${answered}. Unmangle makes this decision for every changed cell.`
            : `${right} of ${answered} right so far.`;
      });
      return button;
    });
    return element(
      "li",
      {},
      element("span", { className: "pair" }, `${before} → ${after}`),
      element("span", { className: "choices" }, ...buttons),
      answer,
    );
  });
  $("questions").replaceChildren(...items);
}

function showFacts(facts) {
  $("facts").replaceChildren(
    ...facts.flatMap(([number, text]) => [element("dt", {}, number), element("dd", {}, text)]),
  );
}

// --- Repairing the visitor's files --------------------------------------------------------------

let worker;
let nextId = 0;
const waiting = new Map();

function startEngine() {
  if (worker) return;
  worker = new Worker("worker.js", { type: "module" });
  const fail = (reason) => {
    for (const { reject } of waiting.values()) reject(new Error(reason));
    waiting.clear();
    worker = undefined; // the next click tries again
  };
  worker.addEventListener("error", () => fail("Python could not start in this browser."));
  worker.addEventListener("message", ({ data }) => {
    if (data.ready) return;
    const request = waiting.get(data.id);
    if (!request) return fail("Python could not be loaded. Check your connection and try again.");
    waiting.delete(data.id);
    if (data.failed) request.reject(new Error("Something went wrong while comparing the files."));
    else request.resolve(JSON.parse(data.result));
  });
}

function compare(files, answers = {}) {
  startEngine();
  const id = (nextId += 1);
  return new Promise((resolve, reject) => {
    waiting.set(id, { resolve, reject });
    worker.postMessage({ id, ...files, answers });
  });
}

const LABELS = {
  lost: ["!", "Lost by Excel"],
  check: ["?", "Check"],
  edit: ["✎", "Your edit"],
  restored: ["↺", "Restored"],
};
const PAGE = 100;
const chosen = { original: null, edited: null };
let current; // { files, result, answers, filter, shown }

function setStatus(text, isError = false) {
  $("status").textContent = text;
  $("status").className = isError ? "error" : "";
}

function choose(which, file) {
  chosen[which] = file;
  const drop = $(`drop-${which}`);
  drop.classList.add("filled");
  drop.querySelector("output").textContent = `${file.name} (${Math.ceil(file.size / 1024).toLocaleString()} KB)`;
  $("run").disabled = !(chosen.original && chosen.edited);
  startEngine();
}

async function run() {
  const files = {
    original: new Uint8Array(await chosen.original.arrayBuffer()),
    edited: new Uint8Array(await chosen.edited.arrayBuffer()),
    names: [chosen.original.name, chosen.edited.name],
  };
  $("result").hidden = true;
  $("run").disabled = true;
  const large = files.original.length + files.edited.length > 20_000_000;
  setStatus(
    large
      ? "Comparing. Files this large can take minutes here; the command is faster."
      : "Comparing. The first time, this also loads Python, which can take a few seconds.",
  );
  try {
    const result = await compare(files);
    if (result.error) return setStatus(result.error, true);
    setStatus("");
    current = { files, result, answers: {}, filter: "all", shown: PAGE };
    showResult();
    $("verdict").focus();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    $("run").disabled = false;
  }
}

function showResult() {
  const { result } = current;
  $("result").hidden = false;
  $("verdict").textContent = result.verdict;
  const notes = [...result.structure];
  if (result.total > result.decisions.length) {
    const listed = result.decisions.length.toLocaleString();
    notes.push(`The ${listed} most important of ${result.total.toLocaleString()} changes are listed. The CSV contains all of them.`);
  }
  $("warnings").replaceChildren(
    ...result.warnings.map((text) => element("p", { className: "warning" }, `? ${text}`)),
  );
  $("notes").replaceChildren(...notes.map((text) => element("li", {}, text)));
  showGroups();
  showFilters();
  showChanges();
}

const canAnswer = (decision) => decision.state === "check" && decision.original !== null;

function answer(decisions, useOriginal) {
  const { answers, result } = current;
  const state = useOriginal ? "restored" : "edit";
  for (const decision of decisions) {
    answers[`${decision.row},${decision.column}`] = useOriginal;
    result.counts[decision.state] -= 1;
    result.counts[state] += 1;
    Object.assign(decision, { state, reason: "You decided." });
  }
  const given = Object.keys(answers).length;
  setStatus(`Your ${given === 1 ? "answer is" : `${given} answers are`} included in the downloads.`);
  showGroups();
  showFilters();
  showChanges();
}

function answerButtons(decisions) {
  return [["Use original", true], ["Keep saved", false]].map(([text, useOriginal]) => {
    const button = element("button", { type: "button" }, text);
    button.addEventListener("click", () => answer(decisions, useOriginal));
    return button;
  });
}

/** Many questions about one column usually have one answer. */
function showGroups() {
  const columns = Map.groupBy
    ? Map.groupBy(current.result.decisions.filter(canAnswer), (d) => d.column)
    : new Map();
  const groups = [...columns.values()].filter((group) => group.length > 1);
  $("groups").replaceChildren(
    ...groups.map((group) =>
      element(
        "p",
        { className: "group" },
        `${group.length} questions about “${group[0].column_name}”. Answer all:`,
        ...answerButtons(group),
      ),
    ),
  );
}

function showFilters() {
  const { counts, total } = current.result;
  const options = Object.entries(LABELS)
    .filter(([state]) => counts[state])
    .map(([state, [icon, label]]) => [state, `${icon} ${label} ${counts[state].toLocaleString()}`]);
  if (!options.some(([state]) => state === current.filter)) current.filter = "all";
  choices($("filters"), [["all", `All ${total.toLocaleString()}`], ...options], current.filter, (value) => {
    current.filter = value;
    current.shown = PAGE;
    showChanges();
  });
}

function showChanges() {
  const { result, filter, shown } = current;
  const matching = result.decisions.filter((d) => filter === "all" || d.state === filter);
  $("changes").replaceChildren(...matching.slice(0, shown).map(changeRow));
  $("more").hidden = matching.length <= shown;
}

function value(text, missing) {
  if (text === null) return element("td", { className: "value" }, element("span", { className: "empty" }, missing));
  if (text === "") return element("td", { className: "value" }, element("span", { className: "empty" }, "empty"));
  return element("td", { className: "value" }, text.length > 300 ? `${text.slice(0, 300)}…` : text);
}

function changeRow(decision) {
  const [icon, label] = LABELS[decision.state];
  const why = element("td", {}, decision.reason);
  if (canAnswer(decision)) why.append(element("br"), ...answerButtons([decision]));
  return element(
    "tr",
    { className: decision.state },
    element("td", {}, String(decision.row)),
    element("td", {}, decision.column_name),
    element("td", { className: "state" }, `${icon} ${label}`),
    value(decision.original, "not known"),
    value(decision.saved),
    why,
  );
}

function save(name, bytes, type) {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  element("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

async function download(kind) {
  let { result } = current;
  if (Object.keys(current.answers).length) {
    setStatus("Applying your answers.");
    try {
      result = await compare(current.files, current.answers);
    } catch (error) {
      return setStatus(error.message, true);
    }
    setStatus("");
  }
  const stem = current.files.names[1].replace(/\.[^.]*$/, "");
  if (kind === "csv") {
    const bytes = Uint8Array.from(atob(result.file), (c) => c.charCodeAt(0));
    save(`${stem}.fixed.csv`, bytes, "text/csv");
  } else {
    save(`${stem}.report.html`, result.report, "text/html");
  }
}

async function useExample() {
  const names = ["students.csv", "students_after_excel.csv"];
  try {
    const files = await Promise.all(
      names.map(async (name) => {
        const response = await fetch(`examples/${name}`);
        if (!response.ok) throw new Error();
        return new File([await response.arrayBuffer()], name);
      }),
    );
    choose("original", files[0]);
    choose("edited", files[1]);
  } catch {
    return setStatus("The example could not be loaded. Check your connection.", true);
  }
  await run();
}

function connectTool() {
  for (const which of ["original", "edited"]) {
    const drop = $(`drop-${which}`);
    $(`file-${which}`).addEventListener("change", (event) => {
      if (event.target.files[0]) choose(which, event.target.files[0]);
    });
    drop.addEventListener("dragover", (event) => {
      event.preventDefault();
      drop.classList.add("over");
    });
    drop.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop.addEventListener("drop", (event) => {
      event.preventDefault();
      drop.classList.remove("over");
      if (event.dataTransfer.files[0]) choose(which, event.dataTransfer.files[0]);
    });
  }
  // A file dropped beside the boxes must not replace the page.
  for (const type of ["dragover", "drop"]) addEventListener(type, (event) => event.preventDefault());
  $("run").addEventListener("click", run);
  $("example").addEventListener("click", useExample);
  $("save-csv").addEventListener("click", () => download("csv"));
  $("save-report").addEventListener("click", () => download("report"));
  $("more").addEventListener("click", () => {
    current.shown += PAGE;
    showChanges();
  });
}

connectTool();
const demo = await (await fetch("demo.json")).json();
$("damage-count").textContent = demo.strategies.excel.counts.damaged;
choices(
  $("strategies"),
  Object.entries(STRATEGIES).map(([name, [label]]) => [name, label]),
  "excel",
  (name) => showStrategy(demo, name),
);
showStrategy(demo, "excel");
showQuiz(demo.quiz);
showFacts(demo.facts);
