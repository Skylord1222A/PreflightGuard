"use strict";

const EXPLORER_PREFIX = "https://atlantic.pharosscan.xyz/";

const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function fmtInt(value) {
  return Number(value).toLocaleString("en-US");
}

function chipClass(decision) {
  if (decision === "APPROVE") return "chip approve";
  if (decision === "InsufficientBudget") return "chip budget";
  return "chip reject";
}

function decisionLabel(decision) {
  return decision === "InsufficientBudget" ? "InsufficientBudget" : decision;
}

function explorerLink(hash, url) {
  const href = typeof url === "string" && url.startsWith(EXPLORER_PREFIX)
    ? url
    : EXPLORER_PREFIX + "tx/" + hash;
  const a = el("a", "tx-hash", hash);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.title = hash;
  return a;
}

function renderHeader(data) {
  $("sponsor").textContent = data.meta.sponsorShort;
  $("sponsor").title = data.meta.sponsor;
  $("chain").textContent = "688689";

  const badge = $("live-badge");
  badge.hidden = false;
  badge.classList.toggle("fail", !data.live.allPassed);
  badge.replaceChildren(
    el("span", "dot"),
    el("span", "", `${data.live.passed}/${data.live.total} live verify ${data.live.allPassed ? "pass" : "fail"}`)
  );
}

function renderQuota(cards) {
  const grid = $("quota-cards");
  grid.replaceChildren();
  for (const card of cards) {
    const box = el("article", "quota-card" + (Number(card.total) === 0 ? " empty" : ""));
    const top = el("div", "quota-top");
    top.append(el("span", "slot-chip", card.slot));
    top.append(
      el("span", card.granted ? "granted" : "not-granted",
        card.granted ? "granted" : "not granted")
    );
    box.append(top);

    const value = el("p", "quota-value");
    value.append(document.createTextNode(card.remaining));
    value.append(el("span", "unit", "PROS"));
    box.append(value);
    box.append(el("p", "quota-total", `/ ${card.total} PROS allocated`));

    const bar = el("div", "bar");
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label",
      `Account ${card.slot}: ${card.remaining} of ${card.total} PROS remaining (${card.percent}%)`);
    const fill = el("span");
    fill.style.width = `${Math.max(0, Math.min(100, card.percent))}%`;
    bar.append(fill);
    box.append(bar);

    const foot = el("div", "quota-foot");
    foot.append(el("span", "", `${card.percent}% remaining`));
    foot.append(el("span", "mono", card.slot === "C" ? "zero budget" : "sponsor pool"));
    box.append(foot);
    grid.append(box);
  }
}

function renderVerify(live) {
  const summary = $("verify-summary");
  summary.replaceChildren();
  const stats = [
    ["Cases", `${live.passed}/${live.total} passed`],
    ["Block", fmtInt(live.block)],
    ["Gas used", fmtInt(live.gasUsed)],
    ["Source", live.source],
  ];
  for (const [k, v] of stats) {
    const s = el("div", "stat");
    s.append(document.createTextNode(k + " "));
    s.append(el("strong", "", v));
    summary.append(s);
  }

  const grid = $("verify-cases");
  grid.replaceChildren();
  for (const c of live.cases) {
    const box = el("article", "case-card");
    const top = el("div", "case-top");
    const left = el("div");
    left.append(el("span", "case-id", c.id + " · "));
    left.append(el("span", "case-title", c.title));
    top.append(left);
    const chip = el("span", chipClass(c.decision), decisionLabel(c.decision));
    top.append(chip);
    box.append(top);
    box.append(el("p", "case-detail", c.detail));
    grid.append(box);
  }
}

function renderBloat(bloat) {
  const panel = $("bloat-panel");
  panel.replaceChildren();

  const flow = el("div", "bloat-flow");
  const nodes = [
    { k: "Estimate", v: fmtInt(bloat.estimatedGas), bad: false },
    { k: "Recommended (+20%)", v: fmtInt(bloat.recommendedGasLimit), bad: false },
    { k: "Requested", v: fmtInt(bloat.requestedGasLimit), bad: true },
  ];
  nodes.forEach((n, i) => {
    if (i > 0) flow.append(el("div", "bloat-node arrow", "→"));
    const node = el("div", "bloat-node" + (n.bad ? " bad" : ""));
    node.append(el("div", "k", n.k));
    node.append(el("div", "v", n.v));
    flow.append(node);
  });
  panel.append(flow);

  const outcome = el("div", "bloat-outcome");
  const left = el("div");
  left.append(el("span", chipClass(bloat.decision), bloat.decision));
  left.append(document.createTextNode(
    `  extra ${fmtInt(bloat.extraGas)} gas over the recommended limit`
  ));
  const saved = el("div", "saved", `${bloat.savedPros} PROS reservation avoided`);
  saved.title = "Extra gas × 10 gwei maxFeePerGas";
  outcome.append(left, saved);
  panel.append(outcome);
}

function renderTransactions(txs) {
  const body = $("tx-body");
  body.replaceChildren();

  for (const tx of txs) {
    const tr = el("tr");

    const caseCell = el("td", "case-cell");
    caseCell.append(el("div", "name", tx.label));
    caseCell.append(el("div", "sub", `Account ${tx.slot}`));
    tr.append(caseCell);

    tr.append(el("td", "num", fmtInt(tx.block)));

    const hashCell = el("td");
    hashCell.append(explorerLink(tx.hash, tx.explorer));
    hashCell.append(el("div", "sub", tx.classification));
    tr.append(hashCell);

    tr.append(el("td", "", tx.type));

    const status = el("td");
    status.append(el("span", "status-" + tx.status,
      tx.status === "success" ? "Success" : "Reverted"));
    tr.append(status);

    const payer = el("td", "payer-" + tx.feePayer, tx.feePayerLabel);
    payer.title = tx.feeBearer;
    tr.append(payer);

    tr.append(el("td", "num", fmtInt(tx.gasUsed)));
    tr.append(el("td", "num", tx.quotaDeltaPros));
    tr.append(el("td", "num", tx.senderDeltaPros));

    body.append(tr);
  }
}

function renderFeeAttribution(fee) {
  const wrap = $("fee-attribution");
  wrap.replaceChildren();

  const cards = [
    {
      k: "Sponsor-paid",
      v: `${fee.sponsorPaid} of ${fee.sponsorPaid + fee.senderPaid}`,
      p: "Approved 0x53 calls, including the app revert — the protocol still charges the payer.",
    },
    {
      k: "Self-paid",
      v: `${fee.senderPaid} of ${fee.sponsorPaid + fee.senderPaid}`,
      p: "Declined sponsored attempts and the direct willPay call paid their own gas.",
    },
    {
      k: "B control sender delta",
      v: `${fee.bControlSenderDeltaPros} PROS`,
      p: "The sponsored clean control moved zero balance from the sender.",
    },
  ];
  for (const c of cards) {
    const card = el("article", "fee-card");
    card.append(el("div", "k", c.k));
    card.append(el("div", "v", c.v));
    card.append(el("p", "", c.p));
    wrap.append(card);
  }
}

function renderRerun(rerun) {
  const section = $("rerun-section");
  if (!rerun) {
    section.hidden = true;
    return;
  }
  section.hidden = false;
  const panel = $("rerun-panel");
  panel.replaceChildren();

  const line = el("div");
  line.append(document.createTextNode("Later hard-test rerun: "));
  line.append(explorerLink(rerun.txHash, rerun.explorer));
  panel.append(line);

  const row = el("div", "row");
  const items = [
    ["Block", fmtInt(rerun.block)],
    ["Gas used", fmtInt(rerun.gasUsed)],
    ["Fee bearer", rerun.feeBearer],
    ["B quota", `${rerun.quotaBeforePros} → ${rerun.quotaAfterPros} PROS`],
    ["Final quota A / B / C", `${rerun.finalQuota.A} / ${rerun.finalQuota.B} / ${rerun.finalQuota.C} PROS`],
  ];
  for (const [k, v] of items) {
    const span = el("span");
    span.append(document.createTextNode(k + ": "));
    span.append(el("strong", "", v));
    row.append(span);
  }
  panel.append(row);

  panel.append(el("p", "", 
    `The quota cards and table above show the published six-transaction proof snapshot (B = 0.00893046). ` +
    `This later rerun sent one more clean B control, so current on-chain B is ${rerun.finalQuota.B}. ` +
    `Both are kept visible so the published evidence is not rewritten.`
  ));
}

function renderSources(data) {
  const list = $("source-list");
  list.replaceChildren();
  for (const src of data.meta.sources) {
    list.append(el("li", "mono", src));
  }
  const generated = data.meta.generatedAt;
  $("meta-line").textContent =
    `RPC hostname: ${data.meta.rpcHost} · explorer: ${data.meta.explorerBase} · generated ${generated}`;
}

async function main() {
  const response = await fetch("data.json", { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`data.json returned HTTP ${response.status}`);
  }
  const data = await response.json();

  renderHeader(data);
  renderQuota(data.quotaCards);
  renderVerify(data.live);
  renderBloat(data.bloat);
  renderTransactions(data.transactions);
  renderFeeAttribution(data.feeAttribution);
  renderRerun(data.rerun);
  renderSources(data);
}

main().catch((err) => {
  const panel = $("error-panel");
  panel.hidden = false;
  panel.textContent =
    `Could not load data.json (${err.message}). Serve this folder over HTTP: ` +
    `python -m http.server 8000 --directory dashboard`;
});
