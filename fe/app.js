// FSK Mail Analyzer — FE (vanilla JS, no build). be REST(/api/*) 소비.

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function chip(t) { t = t || "GENERAL"; return `<span class="chip ${esc(t)}">${esc(t)}</span>`; }
// 판단 근거를 문장 단위로 줄바꿈 (소수점 7306.30 등은 마침표+공백이 아니라 보존됨)
function formatReason(t) {
  if (!t || !String(t).trim()) return "(근거 미기록)";
  return esc(t).replace(/([.!?])\s+/g, "$1<br>");
}
function cost(n) { return "$" + (Number(n) || 0).toFixed(4); }
function jsonBlock(obj) { return `<pre class="json">${esc(JSON.stringify(obj, null, 2))}</pre>`; }

async function loadConfig() {
  const el = document.getElementById("config");
  if (!el) return;
  try {
    const c = await (await fetch("/api/config")).json();
    const ocr = c.ocr_enabled ? (c.vision_enabled ? "OCR(Textract+Vision)" : "OCR(Textract)") : "OCR off";
    const llm = (c.llm_providers || []).join(",") || "LLM 미구성";
    el.textContent = `${ocr} · LLM: ${llm}`;
  } catch (e) { el.textContent = ""; }
}

function costPanel(r) {
  return `<div class="cost">
    <div>이메일 종류<b>${chip(r.email_type)}</b></div>
    <div>입력 토큰<b>${(r.total_input_tokens || 0).toLocaleString()}</b></div>
    <div>출력 토큰<b>${(r.total_output_tokens || 0).toLocaleString()}</b></div>
    <div>추정 비용<b>${cost(r.est_cost_usd)}</b></div>
    <div>분류 모델<b style="font-size:13px;">${esc(r.classifier_model || "-")}</b></div>
  </div>`;
}

// 값이 비었는지(스칼라 null/"", 전부 null인 배열, 전부 빈 객체) 판정
function isEmptyVal(v) {
  if (v === null || v === undefined || v === "") return true;
  if (Array.isArray(v)) return v.filter(x => !isEmptyVal(x)).length === 0;
  if (typeof v === "object") return Object.values(v).filter(x => !isEmptyVal(x)).length === 0;
  return false;
}
// 필드 영문키 → 한글 라벨 (BL/AWB/CIPL/DN/GENERAL 통합)
const FIELD_LABELS = {
  // 공통/BL
  blNo: "선하증권 번호(B/L No)", shipperName: "송하인(Shipper)", shipperAddressAndInformation: "송하인 주소·정보",
  consigneeName: "수하인(Consignee)", consigneeAddressAndInformation: "수하인 주소·정보",
  notifyName: "통지처(Notify)", notifyAddressAndInformation: "통지처 주소·정보", placeOfReceipt: "수취지",
  portOfLoading: "선적항", portOfDischarge: "양하항", placeOfDelivery: "인도지", marksAndNumbers: "화인·번호",
  onBoardDate: "선적일(On Board)", vesselName: "선박명", voyageNo: "항차", commodity: "품명",
  cargoDescription: "화물 명세", packageQuantity: "포장 수량", packageUnit: "포장 단위", grossWeight: "총중량",
  measurement: "용적(CBM)", freightTerm: "운임 조건", shippingTerm: "인도 조건",
  containerQtySizeType: "컨테이너 수량/규격/타입", containerNumber: "컨테이너 번호", sealNumber: "씰 번호",
  blIssuingCompany: "B/L 발행사", placeOfIssue: "발행지", dateOfIssue: "발행일",
  // AWB
  masterAirwaybillNo: "마스터 항공운송장(MAWB)", houseAirwaybillNo: "하우스 항공운송장(HAWB)",
  shipperAddressAndContactNo: "송하인 주소·연락처", consigneeAddressAndContactNo: "수하인 주소·연락처",
  issuingAgentName: "발행 대리점", issuingAgentAddressAndContactNo: "발행 대리점 주소·연락처", currency: "통화",
  declaredValueForCarriage: "운송 신고가", declaredValueForCustoms: "세관 신고가", amountOfInsurance: "보험금액",
  rateCharge: "요율/요금", total: "합계", airportOfDeparture: "출발 공항", airportOfDestination: "도착 공항",
  flightNo: "편명", handlingInformation: "취급 정보", numberOfPackages: "포장 개수", chargeableWeight: "청구 중량",
  dimensions: "치수", prepaidCharges: "선불 요금", collectCharges: "착불 요금", otherCharges: "기타 요금",
  wtVal: "중량/가액 구분", other: "기타", incoterms: "인코텀즈", issuingCompany: "발행사",
  shipperSignature: "송하인 서명", carrierSignature: "운송인 서명",
  // CIPL
  sellerName: "판매자(Seller)", sellerAddressAndContactPoint: "판매자 주소·연락처",
  buyerName: "구매자(Buyer)", buyerAddressAndContactPoint: "구매자 주소·연락처",
  applicantName: "신청인", applicantAddressAndContactPoint: "신청인 주소·연락처",
  notifyParty: "통지처", notifyPartyAddressAndContactPoint: "통지처 주소·연락처",
  departurePlace: "출발지", arrivalPlace: "도착지", scheduledDepartureDate: "출항 예정일",
  invoiceNumberOrReferenceNumber: "인보이스/참조 번호", vesselNameAndVoyageNumberOrFlightNumber: "선박명·항차/편명",
  modeOfTransport: "운송 수단", lcNumber: "L/C 번호", paymentTerm: "결제 조건",
  masterBlNumber: "마스터 B/L 번호", houseBlNumber: "하우스 B/L 번호",
  itemNameEach: "품목명", itemQuantityUnitEach: "품목 수량 단위", itemQuantityEach: "품목 수량",
  itemOriginEach: "품목 원산지", itemHsCodeEach: "품목 HS코드", itemCurrencyEach: "품목 통화",
  itemUnitPriceEach: "품목 단가", itemAmountEach: "품목 금액", itemPackagesUnitEach: "품목 포장 단위",
  additionalChargeNameEach: "추가 비용 항목", additionalChargeAmountEach: "추가 비용 금액",
  totalItemQuantity: "총 품목 수량", totalAmountUnit: "총액 통화", totalAmount: "총액",
  totalItemPackagesUnit: "총 포장 단위", totalItemPackages: "총 포장 수", totalWeightUnit: "총중량 단위",
  totalGrossWeight: "총 총중량", totalNetWeight: "총 순중량", totalMeasurementsUnit: "총 용적 단위",
  totalMeasurements: "총 용적", bankName: "은행명", bankAccountNumber: "계좌번호",
  accountCompanyName: "예금주", swiftBic: "SWIFT/BIC", incotermsTerm: "인코텀즈",
  // DN
  invoiceNumber: "인보이스 번호", issuerAddressAndContactPoint: "발행자 주소·연락처", customerName: "고객명",
  customerAddressAndContactPoint: "고객 주소·연락처", businessRegistrationNumber: "사업자등록번호",
  mrn: "MRN", msnHsn: "MSN/HSN", voyageNumber: "항차", arrivalDate: "도착일", weightUnit: "중량 단위",
  measurementUnit: "용적 단위", chargeNameEach: "비용 항목", chargeCurrencyEach: "비용 통화",
  chargeUnitPriceEach: "비용 단가", chargeForeignAmountEach: "외화 금액", chargeExchangeRateEach: "환율",
  chargeKrwAmountEach: "원화 금액", chargeVatEach: "부가세", totalForeignCurrencyAmount: "총 외화금액",
  totalKrwAmount: "총 원화금액", totalVat: "총 부가세", billingCurrency: "청구 통화", billingAmount: "청구 금액",
  bankNameEach: "은행명", bankAddressEach: "은행 주소", bankAccountNumberEach: "계좌번호",
  swiftBicEach: "SWIFT/BIC", personInCharge: "담당자", remarks: "비고",
  // GENERAL
  doc_or_email_kind: "문서/메일 종류", sender: "발신", recipient: "수신", dates: "날짜",
  reference_numbers: "참조 번호", amounts: "금액", items: "품목", summary: "요약", action_items: "조치 사항",
  // GENERAL 중첩
  name: "이름", org: "회사", email: "이메일", label: "항목", value: "값",
  description: "설명", quantity: "수량", unit: "단위", unit_price: "단가", amount: "금액",
};
// FSK 타입별 키 라벨(정의서)
const FSK_KEY_LABELS = {
  customer_name: "고객사명", order_ref_no: "오더/PO/참조번호", transport_mode: "운송 모드",
  incoterms: "인코텀즈", origin: "출발지(POL)", destination: "도착지(POD/최종)", cargo_desc: "화물 품명",
  qty_weight: "수량/중량/부피", req_schedule: "요청 일정", consignee: "수하인(Consignee)",
  special_req: "특이 요청사항", attached_docs: "첨부 서류 유형",
  quote_route: "견적 구간(O/D)", freight_rate: "운임 단가", surcharges: "부대비용", fuel_surcharge: "유류할증료",
  validity: "적용/유효기간", currency: "통화", transit_time: "운송 소요기간(T/T)", at_cost_items: "실비(AT COST)",
  quote_doc: "견적서 첨부", vendor_name: "실행사/선사명", settlement_period: "정산 대상 기간",
  invoice_no: "청구서/인보이스 번호", invoice_date: "청구 일자", invoice_amount: "청구 금액",
  account_name: "대상 고객/계정명", account_no: "고객/계정번호", service_type: "비용 구분",
  item_count: "청구 건수", due_date: "마감/회신 기한", shipper_name: "화주명", sk_entity: "대상 SK법인",
  booking_no: "부킹번호", pol: "출발지(POL)", pod_fdest: "도착지(POD/최종)", etd_eta: "ETD/ETA",
  doc_cutoff: "서류 마감(SI)", cargo_cutoff: "카고 마감(CY)", container_qty: "컨테이너 타입·수량",
  vessel_voyage: "선사/선명·항차", ship_date_plant: "출하일/출하 공장", booking_status: "부킹 상태",
  cargo_info: "화물 정보", consignee_buyer: "바이어/수하인", quote_date: "견적 회신일",
  doc_type: "문서 성격", bl_no: "B/L 번호", amount_rate: "금액/운임 단가", currency_fx: "통화·환율",
  route: "구간(POL/POD)", sc_contract_no: "S/C·계약 번호", container_alloc: "타입별 단가/할당량",
  cost_item: "비용 항목",
};
function label(k) { return FIELD_LABELS[k] || FSK_KEY_LABELS[k] || k; }

function compactObj(o) {
  return Object.entries(o).filter(([, v]) => !isEmptyVal(v))
    .map(([k, v]) => `${esc(label(k))}: ${esc(v)}`).join(" · ");
}
// 값 → 표시 문자열(HTML escaped). 비면 null 반환.
function fmtVal(v) {
  if (isEmptyVal(v)) return null;
  if (Array.isArray(v)) {
    const items = v.filter(x => !isEmptyVal(x));
    if (items.every(x => typeof x !== "object")) return items.map(esc).join(", ");
    return items.map(x => (typeof x === "object" ? compactObj(x) : esc(x))).join(" <span class='sep'>|</span> ");
  }
  if (typeof v === "object") return compactObj(v);
  return esc(v);
}
// 신뢰도 줄 (값 아래). 0~100, 색상 구분.
function confLine(c) {
  if (c === null || c === undefined || c === "") return "";
  const n = Number(c);
  const tier = n >= 90 ? "hi" : n >= 50 ? "mid" : "lo";
  return `<div class="field-conf ${tier}">신뢰도 ${esc(c)} / 100</div>`;
}
// 값에서 원문 매칭 후보 문자열들 추출 (스칼라/배열/객체 평탄화)
function candidates(v) {
  const out = [];
  const walk = x => {
    if (x === null || x === undefined || x === "") return;
    if (Array.isArray(x)) x.forEach(walk);
    else if (typeof x === "object") Object.values(x).forEach(walk);
    else { const s = String(x).trim(); if (s) out.push(s); }
  };
  walk(v);
  return out;
}
function fieldBlocks(obj, conf, scope, skip, evidence, source) {
  const skipSet = new Set(["_confidence", "_evidence", "_source", ...(skip || [])]);
  const ev = evidence || {};
  const src = source || {};
  const filled = [], empty = [];
  for (const [k, v] of Object.entries(obj || {})) {
    if (skipSet.has(k)) continue;
    const fv = fmtVal(v);
    if (fv === null) { empty.push(k); continue; }
    const c = conf ? conf[k] : undefined;
    // 매칭 후보: 원문 구절(_source)이 있으면 그것으로(정확), 없으면 값으로
    const mcands = (src[k] && String(src[k]).trim()) ? candidates(src[k]) : candidates(v);
    const attrs = scope
      ? ` class="field clickable" data-scope="${esc(scope)}" data-match="${esc(JSON.stringify(mcands))}"`
      : ` class="field"`;
    const evLine = (ev[k] && String(ev[k]).trim())
      ? `<div class="field-evidence">📌 추출 근거: ${esc(ev[k])}</div>` : "";
    filled.push(`<div${attrs}>
      <div class="field-title">${esc(label(k))} <span class="field-key">${esc(k)}</span></div>
      <div class="field-value">${fv}</div>
      ${confLine(c)}
      ${evLine}
    </div>`);
  }
  return { filled, empty };
}
function extractionCard(title, ex, meta, scope) {
  if (!ex) return `<div class="att"><h3>${esc(title)}</h3><div class="muted">추출 결과 없음</div></div>`;
  const ej = ex.extracted_json || {};
  // GENERAL 추출: 요약 → 상단 강조 줄, 문서/메일 종류 → 부제로 분리(필드 목록에서 제외)
  const isGeneral = ex.schema_kind === "GENERAL";
  let summaryLine = "", subtitle = "", actionsBlock = "", skip = [];
  if (isGeneral) {
    if (!isEmptyVal(ej.doc_or_email_kind)) {
      subtitle = `<div class="doc-kind">${esc(ej.doc_or_email_kind)}</div>`;
      skip.push("doc_or_email_kind");
    }
    if (!isEmptyVal(ej.summary)) {
      summaryLine = `<div class="doc-summary"><span class="ds-label">요약</span><span>${esc(ej.summary)}</span></div>`;
      skip.push("summary");
    }
    if (Array.isArray(ej.action_items) && ej.action_items.filter(x => !isEmptyVal(x)).length) {
      const lis = ej.action_items.filter(x => !isEmptyVal(x)).map(a => `<li>${esc(a)}</li>`).join("");
      actionsBlock = `<div class="doc-actions"><div class="da-label">조치 사항</div><ul>${lis}</ul></div>`;
      skip.push("action_items");
    }
  }
  const { filled, empty } = fieldBlocks(ej, ex.confidence, scope, skip, ej._evidence, ej._source);
  const body = filled.length
    ? `<div class="fields">${filled.join("")}</div>`
    : `<div class="muted">추출된 값 없음</div>`;
  const emptyBlock = empty.length
    ? `<details class="more"><summary>추출되지 않은 항목 ${empty.length}개</summary><div class="muted empty-list">${empty.map(k => esc(label(k))).join(", ")}</div></details>`
    : "";
  return `<div class="att">
    <h3>${esc(title)} <span class="muted">[${esc(ex.schema_kind)} · ${esc(ex.model_name || "-")}]</span></h3>
    ${subtitle}
    ${meta || ""}
    ${summaryLine}
    ${actionsBlock}
    ${body}
    ${emptyBlock}
    <details class="more"><summary>원본 JSON</summary>${jsonBlock(ej)}</details>
  </div>`;
}

// FSK 카드 전용: 필드마다 _source 구절로 "실제 출처 한 곳"을 찾아 그곳만 강조 + 출처/근거 표시
function renderFskCard(fskResult, d, bodyRaw) {
  const ej = fskResult.extracted || fskResult.extracted_json || {};
  const src = ej._source || {}, ev = ej._evidence || {};
  const bn = _norm(bodyRaw || "");
  const attBoxes = (d.attachments || []).map(a => ({
    id: a.id, filename: a.filename, file_type: a.file_type,
    normText: _norm((a.ocr_boxes || []).map(b => b.text).join(" ")),
  }));
  const fileAtts = (d.attachments || []).filter(a => !["pdf", "image"].includes(a.file_type));
  const rows = [];
  const empty = [];
  for (const [k, v] of Object.entries(ej)) {
    if (k.charAt(0) === "_") continue;
    if (isEmptyVal(v)) { empty.push(k); continue; }
    const snippets = (src[k] && String(src[k]).trim()) ? candidates(src[k]) : candidates(v);
    const hit = snippets.filter(s => _norm(s).length >= 3);
    // 출처 한 곳 찾기: 본문 우선 → 첨부(박스) 순
    let scope = null, fname = null;
    if (hit.some(s => bn.includes(_norm(s)))) scope = "body";
    if (!scope) for (const a of attBoxes) {
      if (a.normText && hit.some(s => a.normText.includes(_norm(s)))) { scope = "att-" + a.id; fname = a.filename; break; }
    }
    let extra = "";
    if (ev[k]) extra += `<div class="field-evidence">📌 추출 근거: ${esc(ev[k])}</div>`;
    if (scope && scope.startsWith("att-")) extra += `<div class="field-evidence src">📎 «${esc(fname)}» 에서 추출 — 클릭 시 해당 위치 강조</div>`;
    else if (!scope && fileAtts.length) extra += `<div class="field-evidence src">📎 첨부 «${esc(fileAtts.map(a => a.filename).join(", "))}» 에서 추출 (미리보기 불가)</div>`;
    const attrs = scope
      ? ` class="field clickable" data-scope="${esc(scope)}" data-match="${esc(JSON.stringify(snippets))}"`
      : ` class="field"`;
    rows.push(`<div${attrs}>
      <div class="field-title">${esc(label(k))} <span class="field-key">${esc(k)}</span></div>
      <div class="field-value">${fmtVal(v)}</div>
      ${extra}
    </div>`);
  }
  const emptyBlock = empty.length
    ? `<details class="more"><summary>추출되지 않은 항목 ${empty.length}개</summary><div class="muted empty-list">${empty.map(k => esc(label(k))).join(", ")}</div></details>`
    : "";
  return `<div class="att"><div class="muted">[${esc(fskResult.schema_kind)} · ${esc(fskResult.model_name || "-")}]</div>
    <div class="fields">${rows.join("") || '<div class="muted">추출된 값 없음</div>'}</div>
    ${emptyBlock}
    <details class="more"><summary>원본 JSON</summary>${jsonBlock(ej)}</details></div>`;
}

function renderManualResult(payload) {
  const r = payload.result;
  let html = `<div class="card">
    <div class="reason"><div class="reason-label">판단 근거</div>${formatReason(r.email_type_reason)}</div>
    ${costPanel(r)}
  </div>`;
  if (r.fsk_result) {
    html += `<div class="card fsk-card"><h2>FSK 타입 키값 <span class="muted">${esc(r.email_type || "")}</span></h2>` +
      extractionCard("키값", { schema_kind: "FSK", model_name: r.fsk_result.model_name,
        extracted_json: r.fsk_result.extracted_json, confidence: r.fsk_result.confidence }) + `</div>`;
  }
  const brs = r.body_results || [];
  if (brs.length) html += `<div class="card"><h2>본문 인라인 문서 (${brs.length})</h2>`;
  else html += `<div class="card" style="display:none">`;
  if (!brs.length) html += `<div class="muted">본문 추출 결과 없음</div>`;
  for (const br of brs) html += extractionCard(`본문 문서 — ${esc(br.doc_type_or_email_type || "GENERAL")}`, br);
  html += `</div>`;
  if (r.attachments && r.attachments.length) {
    html += `<div class="card"><h2>첨부파일 (${r.attachments.length})</h2>`;
    for (const a of r.attachments) {
      const meta = `<div class="muted">type: ${esc(a.file_type)} · doc_type: ${esc(a.doc_type || "-")} · OCR: ${esc(a.ocr_engine || "-")} ·
        <span class="status-${esc(a.status)}">${esc(a.status)}</span>${a.error ? " · " + esc(a.error) : ""}</div>`;
      html += extractionCard(a.filename, a.extraction, meta);
    }
    html += `</div>`;
  }
  if (payload.email_id) html += `<div class="muted">저장됨: email #${payload.email_id} (처리 내역에서 확인)</div>`;
  return html;
}

function initManualPage() {
  loadConfig();
  const form = document.getElementById("form");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("submit");
    btn.disabled = true; btn.textContent = "분석 중…";
    const fd = new FormData();
    fd.append("subject", document.getElementById("subject").value);
    fd.append("body", document.getElementById("body").value);
    fd.append("persist", document.getElementById("persist").checked ? "true" : "false");
    const f = document.getElementById("file").files[0];
    if (f) fd.append("file", f);
    try {
      const res = await fetch("/api/analyze", { method: "POST", body: fd });
      if (!res.ok) throw new Error("HTTP " + res.status + " — " + (await res.text()));
      document.getElementById("result").innerHTML = renderManualResult(await res.json());
    } catch (err) {
      document.getElementById("result").innerHTML = `<div class="card status-error">오류: ${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false; btn.textContent = "분석 실행";
    }
  });
}

async function loadEmails() {
  const tbody = document.getElementById("rows");
  const list = await (await fetch("/api/emails")).json();
  if (!list.length) { tbody.innerHTML = `<tr><td colspan="8" class="muted">처리된 메일이 없습니다.</td></tr>`; return; }
  tbody.innerHTML = list.map(e => `<tr class="clickable" data-id="${e.id}">
    <td>${esc((e.received_at || "").slice(0, 19).replace("T", " "))}</td>
    <td>${esc((e.from_addr || "").slice(0, 40))}</td>
    <td>${esc((e.subject || "(제목없음)").slice(0, 60))}</td>
    <td>${chip(e.email_type)}</td>
    <td>${e.attachment_count}</td>
    <td class="status-${esc(e.status)}">${esc(e.status)}</td>
    <td>${(e.total_input_tokens || 0)}/${(e.total_output_tokens || 0)}</td>
    <td>${cost(e.est_cost_usd)}</td>
  </tr>`).join("");
  tbody.querySelectorAll("tr.clickable").forEach(tr =>
    tr.addEventListener("click", () => loadDetail(tr.dataset.id)));
}

// 한 페이지의 OCR 박스들을 % 좌표 오버레이로
function boxLayer(boxes, page) {
  const W = page.width || 1, H = page.height || 1;
  const cells = (boxes || []).filter(b => b.page === page.page).map(b => {
    const l = b.x0 / W * 100, t = b.y0 / H * 100, w = (b.x1 - b.x0) / W * 100, h = (b.y1 - b.y0) / H * 100;
    return `<div class="ocr-box" data-text="${esc(b.text)}" style="left:${l}%;top:${t}%;width:${w}%;height:${h}%"></div>`;
  }).join("");
  return `<div class="ocr-layer">${cells}</div>`;
}
function attachmentPreview(a) {
  const pages = a.ocr_pages || [], boxes = a.ocr_boxes || [];
  if (a.file_type === "pdf" && a.has_data) {
    if (!pages.length)  // 좌표 없으면 기본 뷰어로 폴백
      return `<iframe class="preview" src="/api/attachments/${a.id}/raw" title="${esc(a.filename)}"></iframe>`;
    return pages.map(p => `<div class="page-wrap">
      <img class="page-img" src="/api/attachments/${a.id}/page/${p.page - 1}" alt="page ${p.page}">
      ${boxLayer(boxes, p)}
    </div>`).join("");
  }
  if (a.file_type === "image" && a.has_data) {
    const p = pages[0] || { page: 1, width: 1, height: 1 };
    return `<div class="page-wrap">
      <img class="page-img" src="/api/attachments/${a.id}/raw" alt="${esc(a.filename)}">
      ${boxLayer(boxes, p)}
    </div>`;
  }
  if (a.has_data)
    return `<div class="nopreview">미리보기 불가 (${esc(a.file_type)}) ·
      <a href="/api/attachments/${a.id}/raw" target="_blank" rel="noopener">다운로드</a></div>`;
  return `<div class="nopreview muted">첨부 원본 없음</div>`;
}

// ── 필드 클릭 → 원문 하이라이트 ──
function _norm(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9가-힣]/g, ""); }
// 라인박스 안에서 후보값이 차지하는 가로 구간(박스폭 대비 비율) 추정.
// OCR 박스가 줄(LINE) 단위라 값이 줄 한쪽 끝에만 있는 경우가 많음 → 값 위치만 좁혀 강조.
function _normSubRange(orig, candNorm) {
  const map = [];
  let ns = "";
  for (let i = 0; i < orig.length; i++) {
    const c = orig[i].toLowerCase();
    if (/[a-z0-9가-힣]/.test(c)) { ns += c; map.push(i); }
  }
  const pos = ns.indexOf(candNorm);
  if (pos < 0) return null;
  const L = orig.length || 1;
  const o0 = map[pos], o1 = map[pos + candNorm.length - 1] + 1;
  const pad = 0.02;  // 균일폭 추정 오차 보정(양쪽 여유)
  return [Math.max(0, o0 / L - pad), Math.min(1, o1 / L + pad)];
}
function _matchAny(text, cands) {
  const t = _norm(text);
  return cands.some(c => { const cc = _norm(c); return cc.length >= 3 && t.includes(cc); });
}
function highlightBoxes(attId, cands) {
  const cont = document.getElementById("prev-" + attId);
  if (!cont) return 0;
  const boxes = [...cont.querySelectorAll(".ocr-box")];
  const cn = cands.map(_norm).filter(s => s.length >= 3);
  if (!cn.length) return 0;
  // 1) 정확 일치(박스 텍스트 전체 == 후보) 우선 → 부분일치로 엉뚱한 줄 점등 방지
  let matched = boxes.filter(b => cn.includes(_norm(b.dataset.text)));
  // 2) 없으면 '박스가 후보를 포함' (가장 긴 후보 우선)
  if (!matched.length) {
    const longest = [...cn].sort((a, b) => b.length - a.length);
    matched = boxes.filter(b => { const t = _norm(b.dataset.text); return longest.some(c => t.includes(c)); });
  }
  const ordered = [...cn].sort((a, b) => b.length - a.length);
  let first = null;
  matched.forEach(b => {
    b.classList.add("hl");
    // 넓은 라인박스면 값에 해당하는 부분만 좁혀 강조(빈 영역 점등 방지)
    b.querySelectorAll(".ocr-sub-hl").forEach(s => s.remove());
    const txt = b.dataset.text || "";
    let range = null;
    for (const c of ordered) { range = _normSubRange(txt, c); if (range) break; }
    if (range && (range[1] - range[0]) < 0.9) {
      b.classList.add("partial");
      const sub = document.createElement("div");
      sub.className = "ocr-sub-hl";
      sub.style.left = (range[0] * 100) + "%";
      sub.style.width = ((range[1] - range[0]) * 100) + "%";
      b.appendChild(sub);
    }
    if (!first) first = b;
  });
  if (first) first.scrollIntoView({ behavior: "smooth", block: "center" });
  return matched.length;
}
function _escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
function _applyMarks(html, terms) {
  let count = 0;
  [...new Set(terms)].filter(t => t.length >= 3).sort((a, b) => b.length - a.length).forEach(t => {
    const re = new RegExp(_escapeRe(esc(t)), "gi");
    html = html.replace(re, m => { count++; return `<mark class="hl">${m}</mark>`; });
  });
  return { html, count };
}
// 구두점/공백 무시 느슨한 매칭: "2 X 40'HC" ↔ "2 X 40HC", "10,000" ↔ "10000" 등
function _looseMark(html, cand) {
  const chunks = String(cand).split(/[^A-Za-z0-9가-힣]+/).filter(Boolean);
  if (chunks.join("").length < 3) return { html, count: 0 };
  const pat = chunks.map(c => _escapeRe(esc(c))).join("[^A-Za-z0-9가-힣]{0,4}");
  let count = 0;
  html = html.replace(new RegExp(pat, "gi"), m => { count++; return `<mark class="hl">${m}</mark>`; });
  return { html, count };
}
function highlightBody(cands) {
  const pre = document.getElementById("bodyText");
  if (!pre) return 0;
  const base = esc(pre.dataset.raw || "");
  let { html, count } = _applyMarks(base, cands);            // 1) 정확 매칭
  if (count === 0) {                                          // 2) 느슨한 매칭(구두점/공백 무시) + 합쳐진 값 조각내기
    const loose = [];
    cands.forEach(c => {
      loose.push(c);
      String(c).split(/[,/;|]/).forEach(piece => { piece = piece.trim(); if (piece.length >= 2) loose.push(piece); });
    });
    let h = base, n = 0;
    [...new Set(loose)].sort((a, b) => b.length - a.length).forEach(c => { const r = _looseMark(h, c); h = r.html; n += r.count; });
    if (n) { html = h; count = n; }
  }
  if (count === 0) {                                          // 3) 단어(토큰) 부분 매칭
    const tokens = [];
    cands.forEach(c => String(c).split(/[^A-Za-z0-9가-힣]+/).forEach(t => { if (t.length >= 4) tokens.push(t); }));
    ({ html, count } = _applyMarks(base, tokens));
  }
  pre.innerHTML = html;
  const m = pre.querySelector("mark.hl");
  if (m) m.scrollIntoView({ behavior: "smooth", block: "center" });
  return count;
}
function flashNote(msg) {
  let el = document.getElementById("flash-note");
  if (!el) { el = document.createElement("div"); el.id = "flash-note"; document.body.appendChild(el); }
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), 2400);
}
function onFieldClick(e) {
  const f = e.target.closest(".field.clickable");
  if (!f) return;
  const scope = f.dataset.scope;
  let cands = [];
  try { cands = JSON.parse(f.dataset.match || "[]"); } catch (_) {}
  document.querySelectorAll(".field.active").forEach(x => x.classList.remove("active"));
  document.querySelectorAll(".ocr-box.hl").forEach(b => {
    b.classList.remove("hl", "partial");
    b.querySelectorAll(".ocr-sub-hl").forEach(s => s.remove());
  });
  f.classList.add("active");
  if (scope === "body") {
    if (!highlightBody(cands)) flashNote("본문에서 해당 값을 찾지 못했습니다 (요약·정규화된 값일 수 있음)");
  } else if (scope === "all") {
    // FSK 키값: 본문 + 모든 첨부 미리보기에서 동시 검색
    let n = highlightBody(cands);
    document.querySelectorAll('[id^="prev-"]').forEach(cont => { n += highlightBoxes(cont.id.slice(5), cands); });
    if (!n) flashNote("본문·첨부에서 해당 값을 찾지 못했습니다 (정규화·추론된 값일 수 있음)");
  } else if (scope && scope.startsWith("att-")) {
    highlightBoxes(scope.slice(4), cands);
  }
}

async function loadDetail(id) {
  const d = await (await fetch("/api/emails/" + id)).json();
  const e = d.email;
  const FSK_CODES = new Set(["CUSTOMER_ORDER", "AR_QUOTE", "VENDOR_INVOICE", "BOOKING", "SALES_QUOTE", "PURCHASE_BILLING", "OTHER"]);
  const resultsByAtt = {};
  const bodyResults = [];
  let fskResult = null;
  for (const r of d.results) {
    if (r.attachment_id == null) {
      if (FSK_CODES.has(r.doc_type_or_email_type)) fskResult = r;  // 메일 단위 타입 결과(6타입 또는 OTHER)
      else bodyResults.push(r);                                     // 본문 인라인 무역서류(BL/CIPL 등)
    } else (resultsByAtt[r.attachment_id] = resultsByAtt[r.attachment_id] || []).push(r);
  }

  // ── 왼쪽: 메일 본문 + 첨부 미리보기 ──
  let left = `<div class="card">
    <h2>메일 #${e.id}</h2>
    <div class="muted">${esc(e.from_addr)} → ${esc(e.to_addr)}</div>
    <div class="muted">${esc(e.received_at || "")}</div>
    <p class="subj"><b>${esc(e.subject || "(제목없음)")}</b></p>
    <label>본문 <span class="muted">(오른쪽 필드 클릭 시 해당 위치 강조)</span></label>
    <pre class="body" id="bodyText" data-raw="${esc(e.body_text || "")}">${esc(e.body_text || "(본문 없음)")}</pre>
  </div>`;
  for (const a of d.attachments) {
    left += `<div class="card">
      <h3>${esc(a.filename)} <span class="muted">[${esc(a.file_type)}]</span></h3>
      <div id="prev-${a.id}" class="preview-container">${attachmentPreview(a)}</div>
    </div>`;
  }

  // ── 상단 전체폭: 분류 결과 요약 (목록과 같은 폭, 아래에) ──
  const summary = `<div class="card detail-summary">
    <h2>분류 결과 &nbsp;${chip(e.email_type)} &nbsp;<span class="muted">${esc(e.subject || "")}</span></h2>
    <div class="reason"><div class="reason-label">판단 근거</div>${formatReason(e.email_type_reason)}</div>
    ${costPanel({ email_type: e.email_type, total_input_tokens: e.total_input_tokens,
      total_output_tokens: e.total_output_tokens, est_cost_usd: e.est_cost_usd, classifier_model: e.classifier_model })}
  </div>`;

  // ── 오른쪽: 추출 결과 ──
  let right = "";
  // 메일 단위 타입 키값 (메인 산출물) — 최상단
  if (fskResult) {
    const fskTitle = fskResult.schema_kind === "FSK" ? "FSK 타입 키값" : "메일 정보 (기타·미분류)";
    const inner = fskResult.schema_kind === "FSK"
      ? renderFskCard(fskResult, d, e.body_text)   // 6타입: 필드별 출처 추적 + 정확 강조
      : extractionCard("", { schema_kind: fskResult.schema_kind, model_name: fskResult.model_name,
          extracted_json: fskResult.extracted, confidence: fskResult.confidence }, "", "body");  // OTHER: 요약/조치
    right += `<div class="card fsk-card"><h2>${fskTitle} <span class="muted">${esc(e.email_type || "")}</span></h2>${inner}</div>`;
  }
  if (bodyResults.length) {
    right += `<div class="card"><h2>본문 추출 (${bodyResults.length})</h2>`;
    bodyResults.forEach((br) => {
      right += extractionCard(`본문 문서 — ${esc(br.doc_type_or_email_type || "GENERAL")}`,
        { schema_kind: br.schema_kind, model_name: br.model_name,
          extracted_json: br.extracted, confidence: br.confidence }, "", "body");
    });
    right += `</div>`;
  }
  for (const a of d.attachments) {
    const rs = resultsByAtt[a.id] || [];
    const ex = rs[0] ? { schema_kind: rs[0].schema_kind, model_name: rs[0].model_name,
      extracted_json: rs[0].extracted, confidence: rs[0].confidence } : null;
    const meta = `<div class="muted">doc_type: <b>${esc(a.doc_type || "-")}</b> · OCR: ${esc(a.ocr_engine || "-")} ·
      <span class="status-${esc(a.status)}">${esc(a.status)}</span>${a.error ? " · " + esc(a.error) : ""} ·
      토큰 ${a.input_tokens}/${a.output_tokens} · ${cost(a.est_cost_usd)}</div>`;
    right += `<div class="card"><h2>첨부 추출 — ${esc(a.filename)}</h2>${extractionCard("추출 JSON", ex, meta, "att-" + a.id)}</div>`;
  }

  const det = document.getElementById("detail");
  det.innerHTML = `${summary}<div class="detail-grid">
    <div>${left}</div>
    <div><h2 class="pane-h">추출 결과 <span class="muted">(필드 클릭 → 왼쪽에서 위치 강조)</span></h2>${right || '<div class="muted">추출 결과 없음</div>'}</div>
  </div>`;
  det.scrollIntoView({ behavior: "smooth" });
}

function initHistoryPage() {
  loadConfig();
  loadEmails();
  document.addEventListener("click", onFieldClick);
  document.getElementById("poll").addEventListener("click", async () => {
    const btn = document.getElementById("poll");
    const msg = document.getElementById("pollmsg");
    btn.disabled = true; msg.textContent = "폴링 중…";
    const fd = new FormData();
    fd.append("source", document.getElementById("source").value);
    try {
      const res = await fetch("/api/poll", { method: "POST", body: fd });
      const j = await res.json();
      if (!res.ok) throw new Error(j.detail || ("HTTP " + res.status));
      msg.textContent = `${j.processed}건 처리됨`;
      await loadEmails();
    } catch (err) {
      msg.textContent = "오류: " + err.message;
    } finally {
      btn.disabled = false;
    }
  });
}
