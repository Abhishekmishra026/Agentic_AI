const form = document.querySelector("#claim-form");
const input = document.querySelector("#document");
const submit = form.querySelector("button[type=submit]");
const status = document.querySelector("#status");
const details = document.querySelector("#details");
const error = document.querySelector("#error");

document.querySelector("#sample").addEventListener("click", () => {
  input.value = [
    "claim_id: CLAIM-101",
    "policy_id: DEMO-001",
    "incident_date: 2026-09-10",
    "amount_inr: 25000",
    "description: Follow-up visit for a wrist fracture.",
  ].join("\n");
  input.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  submit.disabled = true;
  details.hidden = true;
  error.hidden = true;
  status.textContent = "Processing claim…";

  try {
    const response = await fetch("/claims", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document: input.value }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error?.message || "Claim processing failed.");
    }
    status.textContent = result.status === "checks_passed" ? "Checks passed" : "Needs review";
    document.querySelector("#claim-id").textContent = result.claim_id;
    document.querySelector("#queue").textContent = result.review_queue;
    document.querySelector("#issues").textContent = result.issues.join(", ") || "None";
    document.querySelector("#report").href = "/claims/" + encodeURIComponent(result.report_id);
    details.hidden = false;
  } catch (failure) {
    status.textContent = "Claim could not be processed.";
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    submit.disabled = false;
  }
});
