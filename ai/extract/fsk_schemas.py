"""FSK L&S 메일 분류 체계 — 정의서(메일타입별_키값_정의서_v1.xlsx) 기반.

6개 메일 타입 + 타입별 키값 정의. 분류·추출이 이 정의를 따른다.
"""

# code: (한글 타입명, 분류 단서, [(key_id, 한글 라벨), ...])
FSK_TYPES = {
    "CUSTOMER_ORDER": {
        "name": "고객사 오더",
        "clue": "고객사(화주)가 수출입 선적 진행을 요청하는 오더 접수. PO/CI/PL 첨부, '진행 요청'·'shipment' 표현, 오더번호(SK·SSC 등) 포함.",
        "keys": [
            ("customer_name", "고객사(화주)명"),
            ("order_ref_no", "오더/PO/참조번호"),
            ("transport_mode", "운송 모드"),
            ("incoterms", "인코텀즈"),
            ("origin", "출발지(POL)"),
            ("destination", "도착지(POD/최종 목적지)"),
            ("cargo_desc", "화물 품명"),
            ("qty_weight", "수량/중량/부피"),
            ("req_schedule", "요청 일정"),
            ("consignee", "수하인(Consignee) 정보"),
            ("special_req", "특이 요청사항"),
            ("attached_docs", "첨부 서류 유형"),
        ],
    },
    "AR_QUOTE": {
        "name": "내부 영업 AR 견적",
        "clue": "고객사에 운임 요율·견적을 제안·회신하는 매출(AR) 견적. '견적'·'요율 제안'·'운임 안내'·'QUOTATION', 요율표·견적서 첨부.",
        "keys": [
            ("customer_name", "고객사명"),
            ("quote_route", "견적 구간(O/D)"),
            ("transport_mode", "운송 모드"),
            ("incoterms", "견적 조건"),
            ("freight_rate", "기본 운임 단가"),
            ("surcharges", "부대비용 항목·단가"),
            ("fuel_surcharge", "유류할증료"),
            ("validity", "적용 기간/유효기간"),
            ("currency", "통화"),
            ("transit_time", "운송 소요기간(T/T)"),
            ("at_cost_items", "실비(AT COST) 항목"),
            ("quote_doc", "견적서 첨부 정보"),
        ],
    },
    "VENDOR_INVOICE": {
        "name": "실행사 매입 청구서",
        "clue": "실행사(협력 포워더·캐리어)가 월 마감 내역·청구서를 송부하는 매입 정산. '마감 내역서'·'청구서'·'정산', 월 단위 정산 엑셀, 발신자가 실행사.",
        "keys": [
            ("vendor_name", "실행사명"),
            ("settlement_period", "정산 대상 기간"),
            ("invoice_no", "청구서 번호"),
            ("invoice_date", "청구 일자"),
            ("invoice_amount", "청구 금액"),
            ("currency", "통화"),
            ("account_name", "대상 고객/계정명"),
            ("account_no", "고객번호/계정번호"),
            ("service_type", "비용 구분"),
            ("item_count", "청구 건수"),
            ("attached_docs", "첨부 정산 서류"),
            ("due_date", "마감/회신 기한"),
        ],
    },
    "BOOKING": {
        "name": "오더(부킹)",
        "clue": "화주가 해상/철송 스케줄 부킹을 요청. '부킹 요청'·'가부킹', 스케줄 표(ETD/ETA/Cut-off/컨테이너 수) 포함.",
        "keys": [
            ("shipper_name", "화주명"),
            ("sk_entity", "대상 SK법인"),
            ("booking_no", "부킹번호"),
            ("transport_mode", "운송 모드"),
            ("pol", "출발지(POL)"),
            ("pod_fdest", "도착지(POD/최종 목적지)"),
            ("etd_eta", "ETD/ETA"),
            ("doc_cutoff", "서류 마감(SI Cut-off)"),
            ("cargo_cutoff", "카고 마감(CY Cut-off)"),
            ("container_qty", "컨테이너 타입·수량"),
            ("qty_weight", "중량/파렛트"),
            ("vessel_voyage", "선사/선명·항차"),
            ("ship_date_plant", "출하일/출하 공장"),
            ("booking_status", "부킹 상태"),
        ],
    },
    "SALES_QUOTE": {
        "name": "매출(견적 회신)",
        "clue": "고객 견적 요청에 대해 FSK가 견적서를 회신·공유하는 매출(AR). '[FSK L&S 견적회신]'·'견적 송부', FSK 양식 견적서 PDF/XLSX 첨부.",
        "keys": [
            ("customer_name", "고객사명"),
            ("quote_route", "견적 구간(O/D)"),
            ("transport_mode", "운송 모드"),
            ("cargo_info", "화물 정보"),
            ("freight_rate", "운임 단가"),
            ("surcharges", "부대비용"),
            ("incoterms", "견적 조건"),
            ("validity", "유효기간"),
            ("currency", "통화"),
            ("consignee_buyer", "바이어/수하인 정보"),
            ("quote_doc", "견적서 파일 정보"),
            ("quote_date", "견적 회신일"),
        ],
    },
    "PURCHASE_BILLING": {
        "name": "매입(운임·청구)",
        "clue": "선사·실행사로부터 받는 매입 운임 견적·S/C·청구서(DEM 등). 발신자가 선사/실행사(MSC·SITC 등), 'Rate'·'Invoice'·'BILLING'·입찰 표현.",
        "keys": [
            ("vendor_name", "실행사/선사명"),
            ("doc_type", "문서 성격"),
            ("invoice_no", "인보이스 번호"),
            ("bl_no", "B/L 번호"),
            ("amount_rate", "금액/운임 단가"),
            ("currency_fx", "통화·환율"),
            ("route", "구간(POL/POD)"),
            ("transport_mode", "운송 모드"),
            ("validity", "적용 기간"),
            ("sc_contract_no", "S/C·계약 번호"),
            ("container_alloc", "타입별 단가/할당량"),
            ("cost_item", "비용 항목"),
        ],
    },
}

FSK_TYPE_CODES = list(FSK_TYPES.keys())
# 6타입 + OTHER(기타·미분류) — 어느 타입에도 안 맞는 메일용 폴백
OTHER_CODE = "OTHER"
ALLOWED_CODES = FSK_TYPE_CODES + [OTHER_CODE]
FSK_NAME_BY_CODE = {c: v["name"] for c, v in FSK_TYPES.items()}
FSK_NAME_BY_CODE[OTHER_CODE] = "기타(미분류)"

# 키 영문ID → 한글 라벨 (FE 라벨 매핑용, 전 타입 통합)
FSK_KEY_LABELS = {}
for _c, _v in FSK_TYPES.items():
    for _kid, _klabel in _v["keys"]:
        FSK_KEY_LABELS.setdefault(_kid, _klabel)


def keys_for(code):
    """타입 code 의 키 리스트 [(id, label)]. 모르면 빈 리스트."""
    return FSK_TYPES.get(code, {}).get("keys", [])
