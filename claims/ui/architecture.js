const phases = [
  ["Agent integration", "Workflow tests verified locally"],
  ["Ground-truth evals", "Baseline verified locally · 10 of 11 passed"],
  ["Parallel PyTest", "Two test workers verified locally"],
  ["HTTP API testing", "200, 201, 400, 404 and 500 covered locally"],
  ["SonarQube quality", "Coverage verified locally · live gate pending"],
  ["Defensive security checks", "Bandit and error handling checked locally"],
  ["QA release readiness", "Jenkinsfile ready · live release job pending"],
  ["Playwright UI testing", "Chromium checks verified locally"],
  ["Database testing", "SQLite persistence verified locally"],
  ["System integration testing", "Browser, API and SQLite restart scenario"],
  ["JMeter performance", "Planned"],
  ["OpenAI classifier and hosting", "Optional extensions"],
];

const list = document.querySelector("#phase-list");
const progress = document.querySelector("#progress");
const label = document.querySelector("#progress-label");
const storageKey = "claims-qa-phase-verification-v1";
let status = {};
try {
  status = JSON.parse(localStorage.getItem(storageKey) || "{}") || {};
} catch {
  status = {};
}

function updateProgress() {
  const done = phases.slice(0, 10).filter((_, index) => status[index] === "Verified").length;
  progress.value = done;
  label.textContent = `${done} of 10 implemented phases verified by you`;
}

phases.forEach(([name, projectStatus], index) => {
  const row = document.createElement("div");
  row.className = "phase";
  const description = document.createElement("div");
  const title = document.createElement("strong");
  const detail = document.createElement("small");
  title.textContent = index < 11 ? `${index + 1}. ${name}` : name;
  detail.textContent = projectStatus;
  description.append(title, detail);
  row.append(description);
  if (index < 10) {
    const select = document.createElement("select");
    select.setAttribute("aria-label", `Your verification status for ${name}`);
    for (const option of ["To do", "In progress", "Verified"]) {
      select.add(new Option(option, option));
    }
    select.value = status[index] || "To do";
    select.addEventListener("change", () => {
      status[index] = select.value;
      updateProgress();
      try {
        localStorage.setItem(storageKey, JSON.stringify(status));
      } catch {
        label.textContent += " · browser storage unavailable";
      }
    });
    row.append(select);
  }
  list.append(row);
});
updateProgress();
