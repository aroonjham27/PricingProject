const structuredForm = document.getElementById("structuredForm");
const nlForm = document.getElementById("nlForm");
const structuredModeButton = document.getElementById("structuredModeButton");
const nlModeButton = document.getElementById("nlModeButton");
const loadStructuredExampleButton = document.getElementById("loadStructuredExample");
const loadCreativeExampleButton = document.getElementById("loadCreativeExample");
const loadInsufficientExampleButton = document.getElementById("loadInsufficientExample");
const naturalLanguageInput = document.getElementById("naturalLanguageInput");
const statusText = document.getElementById("statusText");
const summaryPanel = document.getElementById("summaryPanel");
const toplineResult = document.getElementById("toplineResult");
const recommendationResult = document.getElementById("recommendationResult");
const missingInfoResult = document.getElementById("missingInfoResult");
const traceResult = document.getElementById("traceResult");
const comparablesResult = document.getElementById("comparablesResult");
const rawJsonOutput = document.getElementById("rawJsonOutput");

let examples = {
  structured_examples: [],
  natural_language_examples: [],
};
let liveTraceMessages = [];

function setMode(mode) {
  const structuredActive = mode === "structured";
  structuredModeButton.classList.toggle("is-active", structuredActive);
  nlModeButton.classList.toggle("is-active", !structuredActive);
  structuredForm.classList.toggle("is-hidden", !structuredActive);
  nlForm.classList.toggle("is-hidden", structuredActive);
}

function renderList(target, items, emptyText = "n/a") {
  if (!items || items.length === 0) {
    target.innerHTML = `<p class="subtle">${emptyText}</p>`;
    return;
  }
  const listItems = items.map((item) => `<li>${item}</li>`).join("");
  target.innerHTML = `<ul class="result-list">${listItems}</ul>`;
}

function formatMoney(value) {
  if (value == null) {
    return "n/a";
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(value);
}

function formatNumber(value, digits = 2) {
  if (value == null) {
    return "n/a";
  }
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(value);
}

function renderComparables(target, comparableDeals) {
  if (!comparableDeals || comparableDeals.length === 0) {
    target.innerHTML = `<p class="subtle">No comparable deals were returned.</p>`;
    return;
  }

  const rows = comparableDeals.map((deal) => `
    <tr>
      <td>${deal.account_name ?? "n/a"}</td>
      <td>${formatNumber(deal.match_score)}</td>
      <td>${deal.lifecycle_type ?? "n/a"}</td>
      <td>${deal.term_months ?? "n/a"}</td>
      <td>${formatMoney(deal.total_contract_value)}</td>
      <td>${formatMoney(deal.implementation_fee)}</td>
    </tr>
  `).join("");

  target.innerHTML = `
    <p class="subtle comparables-summary">Showing ${comparableDeals.length} comparable deals returned by the benchmark engine.</p>
    <div class="comparables-table-wrap">
      <table class="comparables-table">
        <thead>
          <tr>
            <th>Account</th>
            <th>Match</th>
            <th>Lifecycle</th>
            <th>Term</th>
            <th>TCV</th>
            <th>Impl. Fee</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}

function renderResult(payload) {
  const result = payload.result;
  summaryPanel.innerHTML = `<pre>${payload.summary}</pre>`;

  const finalRecommendation = result.final_recommendation;
  const recommendationChoice = finalRecommendation?.recommendation_choice;
  const termPackage = finalRecommendation?.term_recommendation;
  const missingInfo = result.missing_information;
  const comparableDeals =
    finalRecommendation?.benchmark_facts?.comparable_deals_result?.comparable_deals
    || result.baseline_recommendation?.benchmark_facts?.comparable_deals_result?.comparable_deals
    || [];

  renderList(toplineResult, [
    `Route: ${result.routing_decision.decision}`,
    `Final mode: ${result.final_recommendation_mode}`,
    `Reliability: ${result.reliability_tier ?? "n/a"}${result.reliability_score != null ? ` (${result.reliability_score.toFixed(2)})` : ""}`,
    `Escalation required: ${result.escalation_required == null ? "n/a" : String(result.escalation_required)}`,
    `Approval recommended: ${result.approval_recommended == null ? "n/a" : String(result.approval_recommended)}`,
  ]);

  renderList(recommendationResult, finalRecommendation ? [
    `Recommended package: ${formatMoney(recommendationChoice?.recommended_price?.total_contract_value)}`,
    `Floor / target / ceiling: ${formatMoney(recommendationChoice?.benchmark_floor_price?.total_contract_value)} / ${formatMoney(recommendationChoice?.benchmark_target_price?.total_contract_value)} / ${formatMoney(recommendationChoice?.benchmark_ceiling_price?.total_contract_value)}`,
    `Term: ${termPackage?.recommended_contract_length_months ?? "n/a"} months`,
    `Support tier: ${termPackage?.recommended_support_tier ?? "n/a"}`,
    `Recommendation strength: ${recommendationChoice?.recommendation_strength ?? "n/a"}`,
  ] : [], "No final recommendation was returned.");

  if (missingInfo) {
    renderList(missingInfoResult, [
      `Missing fields: ${missingInfo.missing_required_fields.join(", ") || "n/a"}`,
      ...missingInfo.guidance,
    ]);
  } else if (result.multi_hop_suggestion?.suggested) {
    renderList(missingInfoResult, [
      "Multi-hop was not auto-run.",
      ...result.multi_hop_suggestion.reasons,
    ]);
  } else {
    renderList(missingInfoResult, []);
  }

  const traceItems = [
    ...result.routing_decision.reasons,
    ...(result.trace_notes || []),
    ...liveTraceMessages,
  ];
  if (result.multi_hop_result?.acceptance_reason) {
    traceItems.push(`Multi-hop: ${result.multi_hop_result.acceptance_reason}`);
  }
  if (result.evaluator_optimizer_result?.acceptance_reason) {
    traceItems.push(`Optimization: ${result.evaluator_optimizer_result.acceptance_reason}`);
  }
  renderList(traceResult, traceItems);
  renderComparables(comparablesResult, comparableDeals);

  rawJsonOutput.textContent = JSON.stringify(result, null, 2);
}

function renderTraceMessages(messages) {
  liveTraceMessages = messages;
  renderList(traceResult, liveTraceMessages, "Awaiting progress...");
}

async function postRun(payload) {
  liveTraceMessages = [];
  statusText.textContent = "Running pricing agent...";
  try {
    const response = await fetch("/api/pricing-agent/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const errorBody = await response.json();
      throw new Error(errorBody.detail || "Failed to run pricing agent.");
    }
    const data = await response.json();
    renderResult(data);
    statusText.textContent = "Run completed.";
  } catch (error) {
    statusText.innerHTML = `<span class="warning">${error.message}</span>`;
  }
}

async function postRunStream(payload) {
  liveTraceMessages = [];
  renderTraceMessages(["Connecting to live multi-hop stream..."]);
  statusText.textContent = "Running live creative pricing...";
  let finalResultReceived = false;
  try {
    const response = await fetch("/api/pricing-agent/run-stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok || !response.body) {
      const errorBody = await response.json();
      throw new Error(errorBody.detail || "Failed to start pricing agent stream.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() || "";
      for (const chunk of chunks) {
        const eventLine = chunk.split("\n").find((line) => line.startsWith("event:"));
        const dataLine = chunk.split("\n").find((line) => line.startsWith("data:"));
        if (!eventLine || !dataLine) {
          continue;
        }
        const eventName = eventLine.slice(6).trim();
        const eventPayload = JSON.parse(dataLine.slice(5).trim());
        if (eventName === "routing_decision") {
          liveTraceMessages.push(eventPayload.message);
          renderTraceMessages(liveTraceMessages);
          statusText.textContent = "Routing request into live multi-hop workflow...";
        } else if (eventName === "final_result") {
          finalResultReceived = true;
          renderResult(eventPayload.payload);
          statusText.textContent = "Live run completed.";
        } else if (eventName === "workflow_failed") {
          liveTraceMessages.push(eventPayload.message);
          renderTraceMessages(liveTraceMessages);
          statusText.innerHTML = `<span class="warning">${eventPayload.message}</span>`;
        } else {
          liveTraceMessages.push(eventPayload.message);
          renderTraceMessages(liveTraceMessages);
          statusText.textContent = eventPayload.message;
        }
      }
    }
    if (!finalResultReceived) {
      throw new Error("The live stream ended before a final pricing result was received.");
    }
  } catch (error) {
    statusText.innerHTML = `<span class="warning">${error.message}</span>`;
  }
}

function serializeStructuredForm() {
  const formData = new FormData(structuredForm);
  const payload = {};
  for (const [key, value] of formData.entries()) {
    if (value === "") {
      continue;
    }
    if (["annual_transactions", "user_count", "contract_length_months"].includes(key)) {
      payload[key] = Number(value);
      continue;
    }
    if (key === "competitor_present") {
      payload[key] = value === "true";
      continue;
    }
    payload[key] = value;
  }
  payload.live_optimization_requested = structuredForm.elements.live_optimization_requested.checked;
  payload.creative_pricing_requested = structuredForm.elements.creative_pricing_requested.checked;
  return payload;
}

function loadStructuredExample(example) {
  if (!example) {
    return;
  }
  for (const [key, value] of Object.entries(example)) {
    const field = structuredForm.elements.namedItem(key);
    if (!field) {
      continue;
    }
    if (field.type === "checkbox") {
      field.checked = Boolean(value);
    } else {
      field.value = value == null ? "" : String(value);
    }
  }
}

structuredModeButton.addEventListener("click", () => setMode("structured"));
nlModeButton.addEventListener("click", () => setMode("natural_language"));

structuredForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const payload = {
    input_mode: "structured",
    structured_request: serializeStructuredForm(),
  };
  if (payload.structured_request.creative_pricing_requested) {
    await postRunStream(payload);
    return;
  }
  await postRun(payload);
});

nlForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await postRun({
    input_mode: "natural_language",
    natural_language_request: naturalLanguageInput.value,
  });
});

loadStructuredExampleButton.addEventListener("click", () => {
  setMode("structured");
  loadStructuredExample(examples.structured_examples[0]);
});

loadCreativeExampleButton.addEventListener("click", () => {
  setMode("natural_language");
  naturalLanguageInput.value = examples.natural_language_examples[1] || "";
});

loadInsufficientExampleButton.addEventListener("click", () => {
  setMode("natural_language");
  naturalLanguageInput.value = examples.natural_language_examples[2] || "";
});

async function initializeExamples() {
  try {
    const response = await fetch("/api/pricing-agent/examples");
    if (!response.ok) {
      throw new Error("Could not load example requests.");
    }
    examples = await response.json();
    if (examples.structured_examples.length > 0) {
      loadStructuredExample(examples.structured_examples[0]);
    }
    if (examples.natural_language_examples.length > 0) {
      naturalLanguageInput.value = examples.natural_language_examples[0];
    }
  } catch (error) {
    statusText.innerHTML = `<span class="warning">${error.message}</span>`;
  }
}

setMode("structured");
initializeExamples();
