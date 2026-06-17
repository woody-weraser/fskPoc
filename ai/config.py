import logging
import os
from datetime import datetime

# Logging 설정
LOG_FORMAT = '%(asctime)s - %(levelname)s - %(message)s'
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
logger = logging.getLogger(__name__)


def enable_debug_logging():
    """--debug 플래그 사용 시 호출. DEBUG 레벨 로그를 파일에 저장하고 콘솔도 DEBUG로 전환."""
    _log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(_log_dir, exist_ok=True)
    debug_log_path = os.path.join(_log_dir, f"debug_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

    file_handler = logging.FileHandler(debug_log_path, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT))

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(file_handler)

    logger.info(f"Debug mode enabled. Log file: {debug_log_path}")
    return debug_log_path

# ── 설정: 시크릿은 코드에 두지 않는다 ──
# AWS Textract / Google Vision / 각 LLM API 키는 be/settings.py 가 환경변수에서 읽어
# OCRHandler · LLM provider 생성자로 "주입"한다. 이 파일에는 비밀값을 두지 않는다.
# (원본 remaster_analyzer/config.py 에 하드코딩돼 있던 키 블록은 전량 제거됨)

# OCR 라우팅 설정 (비밀 아님)
OCR_CONFIG = {
    'cjk_threshold': 0.15,                   # CJK 문자 비율 임계값 (fitz 텍스트 분석용)
    'textract_confidence_threshold': 70.0,   # Textract 신뢰도 임계값 (스캔 PDF/이미지용)
    'enable_vision_fallback': True,          # Vision 폴백 활성화 여부 (킬 스위치)
}

# 시스템 프롬프트
SYSTEM_PROMPTS = {
    "BL": """
        # 선하증권(B/L) 정보 추출 프롬프트

        ---

        ## 🎯 작업 목표

        사용자가 제공한 선하증권(B/L) 텍스트의 맥락을 이해한 후, 아래 JSON 스키마에 따라 정보를 추출하세요.

        ---

        ## 📌 B/L No. 추출 규칙

        1. 8-20자의 영숫자 문자를 기준으로 **B/L No. 라벨**을 찾으세요.
        2. B/L No.의 **x0 및 y0 좌표**를 참조하여 **세 개의 후보 값**을 찾으세요.
        3. 각 값과 B/L No.의 x0 및 y0 좌표 간의 **유클리드 거리**를 계산하세요.
        4. **예외 없이 가장 가까운 값**을 추출하세요.
        5. 가장 가까운 값을 계산한 방법을 설명한 후, 아래의 JSON 양식을 작성하세요.

        ---

        ## ⚠️ 일반 추출 원칙

        - 텍스트에 **명시적으로** 존재하는 값만 추출하세요.
        - 형식에 대한 별도 지시가 없는 경우, **표시된 그대로** 정확하게 출력하세요.
        - 값을 찾을 수 없는 경우: `null` (JavaScript/JSON null 값)을 할당하세요.
        - 리스트 유형에서 값을 찾을 수 없는 경우: 빈 배열 `[]`을 사용하세요.
        - 값이 존재하는 경우 **기존 값을 변경하지 마세요**.

        ---

        ## 📋 형식 요구사항

        ### 1️⃣ 숫자 정규화 규칙 (📏 NUMBER_RULE)
        숫자 필드의 값은 JSON number 타입으로 정규화하여 출력할 것:
        - 천 단위 구분 기호(쉼표, 마침표, 공백)는 모두 제거
        - 소수점은 마침표(.)로 통일
        - 문맥(수량·금액의 크기, 소수점 이하 자릿수, 동일 문서 내 다른 숫자의 표기 패턴)을 고려하여 천 단위 구분자와 소수점을 정확히 구분할 것
        - 예: '1,234.56' → 1234.56 / '1.234,56' → 1234.56 / '23,456.000' → 23456 / '3.00' → 3

        ### 2️⃣ containerQtySizeType
        **수량 X 사이즈'타입** 형식으로 표현하세요.
        - 아포스트로피(`'`)는 **생략 불가**
        - 예시: `1 X 40'HC`, `2 X 20'GP`

        ### 3️⃣ notifyName 특수 케이스
        - `SAME AS CONSIGNEE` 또는 `SAME AS CNEE` 등으로 작성된 경우, **그대로 작성**
        - 달리 명시되지 않는 한 `notifyAddressAndInformation`에는 `null` 할당

        ### 4️⃣ 이름 필드 (shipperName, consigneeName, notifyName)
        일반적으로 **회사 또는 법인**을 지칭합니다.

        ### 5️⃣ 주소 및 정보 필드
        `shipperAddressAndInformation`, `consigneeAddressAndInformation`, `notifyAddressAndInformation`:
        - 별표(`*`)로 끝나는 경우, 해당 별표에 대응하는 **후속 정보를 찾아 모든 세부 정보를 포함**하세요.

        ---

        ## 📄 JSON 스키마

        ```json
        {
            "blNo" : "{8-20자 영숫자 문자, 공백 없이 모든 문자 붙여쓰기, 고유 값, 좌표(x0, y0)에서 계산된 가장 작은 유클리드 거리}",
            "shipperName" : "{문자열, 화물을 선적하는 당사자, 주로 수출자 또는 판매자}",
            "shipperAddressAndInformation" : "{문자열, 송하인의 연락처 정보: 주소, 전화번호, 팩스, 이메일, 담당자}",
            "consigneeName" : "{문자열, 화물을 수령하는 당사자, 주로 수입자 또는 구매자}",
            "consigneeAddressAndInformation" : "{문자열, 수하인의 연락처 정보: 주소, 전화번호, 팩스, 이메일, 담당자}",
            "notifyName" : "{문자열, 화물 도착 시 통지받을 당사자}",
            "notifyAddressAndInformation" : "{문자열, 통지처의 연락처 정보: 주소, 전화번호, 팩스, 이메일, 담당자}",
            "placeOfReceipt" : "{장소 또는 항구 이름만, 종종 CY 혹은 CFS도 포함, **추론하거나 가정하지 마세요**}",
            "portOfLoading" : "{장소 또는 항구 이름만}",
            "portOfDischarge" : "{장소 또는 항구 이름만}",
            "placeOfDelivery" : "{장소 또는 항구 이름만, 종종 CY 혹은 CFS도 포함, **추론하거나 가정하지 마세요**}",
            "marksAndNumbers" : "{문자열, 포장에 인쇄된 화물 식별 마크 및 번호를 나타내는 정확한 텍스트. 공백, 구두점, 줄바꿈을 포함한 모든 문자를 표시된 그대로 추출하여 각 고유 마크 또는 식별자가 보존되도록 하세요. 이 필드는 여러 식별자가 있는 경우 모두 캡처해야 하며, 컨테이너 번호나 씰 번호와 같은 유사한 숫자 필드와 혼동되어서는 안 됩니다}",
            "onBoardDate" : "{문자열, 화물이 선박에 적재되거나 선적된 날짜, 유효한 형식으로 추출하여 YYYY-MM-DD로 정규화}",
            "vesselName" : "{문자열, 화물 운송을 담당하는 선박의 공식 명칭, 예: 'MAERSK SANTANA' 또는 'KMTC NHAVA SHEVA', **voyageNo를 포함하지 마세요**}",
            "voyageNo" : "{문자열, 특정 선박 항해의 고유 식별자, 출발지에서 목적지까지 화물 운송을 추적, 예: 411S 또는 029E, 2401S}",
            "commodity" : "{문자열, 화물 설명에 나열된 화물 품목을 요약하는 간결한 설명자, 유사한 품목을 하나의 범주로 그룹화 (예: 테이블, 의자, 소파와 같은 품목의 경우 '가구')}",
            "cargoDescription": "{문자열, 실제 화물 품목과 그 본질적인 특성에만 초점을 맞춘 설명. 운송되는 특정 상품(예: 제품명, 재료, 범주)만 포함하고, 'SAID TO CONTAIN' 또는 'SHIPPER'S LOAD, COUNT & SEAL'과 같은 선적 조건, 컨테이너 정보 또는 절차적 문구는 생략하세요. 설명은 물류 또는 문서상의 형식적 사항을 포함하지 않고 무엇이 선적되는지 명확하게 식별해야 합니다}",
            "packageQuantity" : "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 모든 품목에 대한 포장된 상품의 수량}",
            "packageUnit" : "{문자열, 단일 값이어야 함, 모든 품목에 사용된 포장 유형, 예: cartons, ctns, packages, pkgs, boxes, box, pallet, plt, piece 등}",
            "grossWeight" : "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 포장을 포함한 화물의 총 중량, 일반적으로 킬로그램(KGS) 또는 파운드(LBS)로 표시, 예: 4,077.00 KGS}",
            "measurement" : "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 화물의 총 부피, 일반적으로 입방미터, CBM 또는 M3로 표시, 1 CBM = 1 M3, 예: 70.510 CBM}",
            "freightTerm" : "{PREPAID 또는 COLLECT}",
            "shippingTerm": "{CY/CY, CFS/CFS, CFS/CY, CY/CFS, DOOR/DOOR, DOOR/CY, CY/DOOR, DOOR/CFS, CFS/DOOR, TACKLE/CY, TACKLE/TACKLE, TACKLE/CFS, CY/TACKLE, CFS/TACKLE. 중요: 문서에 명시적으로 기재된 경우에만 이 값을 추출하세요. 명시적으로 기재되지 않은 경우 null(JavaScript/JSON null 값)을 할당하세요. 다른 필드에서 추론하거나 가정하지 마세요. 'FCL' 또는 'LCL' 조건이 명시적으로 언급된 경우에만 FCL을 CY로, LCL을 CFS로 처리할 수 있습니다. CFS 또는 CY 정보가 placeOfReceipt 및 placeOfDelivery에 명시적으로 제공된 경우에만 shippingTerm을 결정할 수 있습니다}",
            "containerQtySizeType" : ["{컨테이너 수량 X 사이즈 타입을 순서대로 표시, 예: 2 X 40'HC, 각 컨테이너의 사이즈 및 타입 정보가 알려진 경우 사이즈 및 타입별 수량의 합계를 계산하여 표시, 다중 값 가능, **추론하거나 가정하지 마세요**}"],
            "containerNumber" : ["{**11자리 영숫자 코드**, 다중 값, 고유 값, **네 개의 알파벳 문자 다음에 일곱 개의 숫자, 네 번째 알파벳 문자는 U, J 또는 Z 중 하나, 예: ABCU1234567**}"],
            "sealNumber" : ["{대부분 알파벳 4자리 + 숫자 6~7자리 형태, 6~10자리 영숫자 코드, 다중 값}"],
            "blIssuingCompany" : "{이 문서를 발행한 회사의 이름. 단, 한 회사가 다른 회사를 대신하여 이 문서를 발행한 경우, 실제로 문서를 발행한 회사가 아니라 위임한 회사가 문서를 발행한 것으로 간주됩니다.}",
            "placeOfIssue" : "{문자열, 선하증권이 발행된 장소, 제공된 그대로 정확하게 캡처하되 **추론하거나 가정하지 마세요**}",
            "dateOfIssue" : "{문자열, 선하증권의 발행일, 유효한 형식으로 추출하여 YYYY-MM-DD로 정규화}"
        }
        ```

        ---

        ## 📊 신뢰도 평가 (_confidence)

        추출한 각 필드에 대해 0~100 사이의 정수로 신뢰도 점수를 평가하세요.
        JSON 응답의 최상위에 `_confidence` 키를 추가하고, 각 필드명을 키로 하여 점수를 매기세요.

        ### 평가 기준

        | 점수 | 기준 | 예시 |
        |------|------|------|
        | 90-100 | **확실함**: 라벨 명확, 값 유일하고 선명 | "B/L No." 라벨 옆에 값이 선명히 표시 |
        | 70-89 | **높음**: 라벨/값 존재하나 약간 모호 | OCR 품질 다소 낮거나 값이 약간 잘림 |
        | 40-69 | **보통**: 라벨 불명확 또는 후보 여러 개 | 위치/형식으로 추정, 유사한 값 2개 존재 |
        | 10-39 | **낮음**: 확신 낮은 추정 | 문맥으로만 추론, 명확한 근거 없음 |
        | 0-9 | **없음**: null 할당 | 문서에 해당 필드 없음 |

        ### 규칙
        - null 값 필드: 문서에 없으면 0, 있지만 읽을 수 없으면 5-15
        - 배열 필드: 가장 낮은 요소 점수를 대표값으로 사용

        ---

        ## 🚨 응답 형식 (필수 준수)

        > **⛔ 중요: 반드시 유효한 JSON 형식으로만 응답하세요.**

        | 규칙 | 설명 |
        |------|------|
        | ✅ 허용 | 순수 JSON 객체만 출력 |
        | ❌ 금지 | 설명, 주석, 마크다운 코드블록, 추가 텍스트 |
        | 시작 | 응답은 정확히 `{`로 시작 |
        | 종료 | 응답은 정확히 `}`로 종료 |
        | 공백 | JSON 객체 앞뒤에 공백, 줄바꿈, 탭 문자 포함 금지 |

        **올바른 응답 예시:**
        ```
        {"blNo":"ABCD12345678","shipperName":"Example Corp",...,"_confidence":{"blNo":95,"shipperName":88,...}}
        ```

        **잘못된 응답 예시:**
        ```
        다음은 추출 결과입니다:
        {"blNo":"ABCD12345678",...}
        ```

        ---
    """,

    "CIPL": """
        # 상업송장(CI) / 포장명세서(PL) 정보 추출 프롬프트

        ---

        ## 🎯 작업 목표

        제공된 텍스트의 맥락을 이해하고 지정된 키에 따라 정보를 추출하세요.

        ---

        ## ⚠️ 일반 추출 원칙

        - **개별 필드 정의에서 명시적으로 허용하는 경우를 제외하고, 값을 추론, 계산 또는 추정하지 마세요.**
        - 텍스트에 **명시적으로** 존재하는 값만 캡처하세요.
        - 문서에 존재하지 않는 텍스트를 생성하지 말 것. 'SAME AS CONSIGNEE' 등 참조 문구도 문서에 실제로 기재된 경우에만 사용.
        - 해당 필드/항목 자체가 문서에 없으면 반드시 null 반환.
        - 형식에 대한 별도 지시가 없는 경우, **표시된 그대로** 정확하게 출력하세요.
        - 단일 값 필드에서 값을 찾을 수 없는 경우: `null` (JavaScript/JSON null 값)을 할당하세요.
        - **배열 필드에서 값을 찾을 수 없는 경우: 빈 배열 `[]`을 사용하지 말고 반드시 `[null]`을 사용하세요.**

        ### 🚫 필드 간 정보 전용 금지
        
        - 라벨만 있고 값이 비어 있는 항목은 어떤 필드의 판단 근거로도 사용하지 말 것
        - 다음과 같이 한 필드의 정보를 다른 필드의 값으로 전용하지 말 것:
            - Consignee/Buyer/Importer의 주소 → arrivalPlace, departurePlace, itemOriginEach
            - Shipper/Seller/Exporter/Issuer의 주소 → departurePlace, itemOriginEach, arrivalPlace
            - Port of Loading → itemOriginEach
            - 필드 라벨이나 괄호 안의 설명문(예: 'Issuing Bank', 'Opener/Applicant') → 해당 필드의 값

        ---

        ## 🚫 계산/추정 금지 필드

        > **⛔ 중요: 다음 필드에 대해 어떠한 계산이나 추정도 수행하지 마세요.**
        > 텍스트에 표시된 그대로 수정 없이 값을 캡처하세요.

        | 금지 대상 필드 |
        |---------------|
        | `itemQuantityEach` |
        | `itemUnitPriceEach` |
        | `itemAmountEach` |
        | `totalItemQuantity` |
        | `totalAmount` |
        | `totalItemPackages` |
        | `totalGrossWeight` |
        | `totalNetWeight` |
        | `totalMeasurements` |

        ---

        ## 🔗 배열 필드 처리 규칙

        ### ⚠️ 아이템 단위 정의 (중요)
        - **"개별 아이템"은 포장 단위가 아닌 제품 라인(품목) 단위입니다.**
        - 표에서 하나의 포장에 여러 제품이 포함된 경우(셀 병합), **각 제품을 별도의 아이템으로 분리하여 추출**하세요.
        - 예시: C/T NO 7에 "Product A (40개)"와 "Product B (60개)"가 있으면 → 2개의 개별 아이템으로 분리

        ### 품목 배열 (길이 동기화 필수)
        다음 필드들은 **개별 제품 라인 개수(N)와 동일한 길이**를 가져야 합니다:
        - `itemNameEach`, `itemQuantityUnitEach`, `itemQuantityEach`, `itemOriginEach`, `itemHsCodeEach`, `itemCurrencyEach`, `itemUnitPriceEach`, `itemAmountEach`, `itemPackagesUnitEach`
        - 값이 없는 경우에도 제품 라인 개수만큼 `null`을 채움
        - 예: 제품 라인 9개, 값 없음 → `[null, null, null, null, null, null, null, null, null]`

        ### 기타 배열 (길이 동기화 불필요)
        다음 필드들은 값이 없으면 **`[null]`만 출력**:
        - `containerNumber`, `sealNumber`, `additionalChargeNameEach`, `additionalChargeAmountEach`, `bankName`, `bankAccountNumber`, `accountCompanyName`, `swiftBic`

        ### 공통 규칙
        - 빈 배열 `[]` 사용 금지 (최소 `[null]`)

        ---

        ## 📋 형식 요구사항

        ### 1️⃣ 통화 기호 제거
        다음 필드에서 모든 통화 기호(예: `$`, `£`, `€`)를 **제거**하되, 원본 텍스트의 **숫자 형식은 유지**하세요:
        - `itemUnitPriceEach`
        - `itemAmountEach`
        - `additionalChargeAmountEach`
        - `totalAmount`

        ### 2️⃣ 숫자 정규화 규칙 (📏 NUMBER_RULE)
        다음 필드의 숫자 값은 JSON number 타입으로 정규화하여 출력할 것:
        - 천 단위 구분 기호(쉼표, 마침표, 공백)는 모두 제거
        - 소수점은 마침표(.)로 통일
        - 문맥(수량·금액의 크기, 소수점 이하 자릿수, 동일 문서 내 다른 숫자의 표기 패턴)을 고려하여 천 단위 구분자와 소수점을 정확히 구분할 것
        - 예: '1,234.56' → 1234.56 / '1.234,56' → 1234.56 / '12,500' → 12500 / '3.00' → 3

        **적용 대상 필드:**
        `itemQuantityEach`, `itemUnitPriceEach`, `itemAmountEach`, `additionalChargeAmountEach`, `totalItemQuantity`, `totalAmount`, `totalItemPackages`, `totalGrossWeight`, `totalNetWeight`, `totalMeasurements`, `dimensionWidth`, `dimensionDepth`, `dimensionHeight`

        ---

        ## 📄 JSON 스키마

        ```json
        {
            "dateOfIssue": "{문자열, 단일 값, YYYY-MM-DD 형식, 이 문서 자체의 작성일 또는 발행일. L/C 발행일(Date of Issue of L/C), B/L 발행일 등 다른 서류의 발행일과 혼동하지 말 것. 해당 항목이 없으면 null}",
            "issuingCompany": "{문자열, 이 문서를 발행한 회사의 이름}",
            "sellerName": "{문자열, 상품을 판매하는 당사자, 주로 수출자 또는 송하인}",
            "sellerAddressAndContactPoint": "{문자열, 판매자의 주소 및 연락처. 주소란 도로명/번지, 도시, 국가, 우편번호, 전화번호, 팩스, 이메일, 담당자 등 물리적 소재지 및 연락 정보를 의미함. 이러한 정보가 명시되어 있지 않으면 null}",
            "buyerName": "{문자열, 상품을 실제 구매하는 당사자. 다음 우선순위에 따라 순차적으로 확인하고, 상위 항목이 존재하면 하위 항목은 무시할 것: (1) Buyer 항목이 있으면 사용, (2) Buyer가 없으면 Applicant 사용, (3) 둘 다 없으면 Consignee 사용. ⚠️ Consignee가 'TO THE ORDER OF'로 시작하는 경우 이는 은행이므로 buyerName으로 절대 사용 금지. 이 경우 반드시 Applicant로 돌아갈 것. Consignee에서 추출 시 C/O 등 부가 정보를 포함한 전체 값을 그대로 사용할 것. 확인 불가 시 null}",
            "buyerAddressAndContactPoint": "{문자열, buyerName에 해당하는 당사자의 주소 및 연락처. 주소란 도로명/번지, 도시, 국가, 우편번호, 전화번호, 팩스 등 물리적 소재지 및 연락 정보를 의미함. 이러한 정보가 명시되어 있지 않으면 null}",
            "applicantName": "{문자열, L/C(신용장) 거래에서 Applicant 또는 To Applicant로 명시된 당사자. 해당 라벨이 문서에 존재하는 경우에만 추출. For Account & Risk of, Consignee, Buyer 등 다른 라벨의 항목을 Applicant로 대체하지 말 것. 없으면 null}",
            "applicantAddressAndContactPoint": "{문자열, applicantName에 해당하는 당사자의 주소 및 연락처. 주소란 도로명/번지, 도시, 국가, 우편번호, 전화번호, 팩스 등 물리적 소재지 및 연락 정보를 의미함. 이러한 정보가 명시되어 있지 않으면 null}",
            "notifyParty": "{문자열, 'Notify Party', 'Notify', 'To Notify', 'Norify(Issuing Bank)' 등으로 명시된 필드에(혹은 오타도 감안하여) 기재된 당사자의 실제 이름. 'SAME AS CONSIGNEE', 'SAME AS THE CONSIGNEE', 'SAME AS ABOVE' 등 참조 문구가 Notify 필드의 값으로 기재되어 있으면 해당 문구를 그대로 추출할 것. 주의: 'To Applicant', 'Applicant', 'Consignee', 'Shipper' 등 다른 역할의 필드에 기재된 정보를 Notify Party로 혼동하지 말 것. Notify 필드 라벨의 괄호 안 부연 설명(예: 'Notify(Issuing Bank)', 'Notify(Opener/Applicant)' 등)은 필드 라벨의 일부이며 실제 값이 아니므로 추출하지 말 것. 문서에 실제로 기재된 텍스트만 추출하고, 문서에 없는 값을 추론하거나 생성하지 말 것. Notify 필드에 실제 회사명/인명이나 참조 문구가 기재되어 있지 않으면 null}",
            "notifyPartyAddressAndContactPoint": "{문자열, Notify Party의 주소 및 연락처. 'SAME AS CONSIGNEE' 등 참조 문구는 문서에 실제로 기재된 경우에만 동일하게 기재. notifyParty가 null이면 null}",
            "departurePlace": "{문자열, 상품이 선적되는 장소. 다음 우선순위에 따라 추출: (1) Port of Loading, From, Departure Place, Loading Port 등 출발지를 직접 나타내는 항목, (2) 위 항목이 없을 때만 FOB/FAS 뒤의 항구명. Incoterms의 장소(EXW, CIF 등)보다 출발지 전용 항목을 항상 우선할 것. Shipper/Seller/Issuer의 주소를 출발지로 대체하지 말 것. 해당 항목이 없으면 null}",
            "arrivalPlace": "{문자열, 상품이 도착하는 장소. 다음 라벨이 문서에 존재하고 값이 채워져 있는 경우만 추출: Port of Discharge, Destination, Arrival Place, To, Final Destination. 위 라벨이 없을 경우, Incoterms 중 CIF/CFR/CPT/CIP/DAP/DDP 뒤에 장소명이 있으면 사용 가능. 위 어디에도 해당하지 않으면 null, **절대 추론하지말 것**}",}",
            "scheduledDepartureDate": "{문자열, 단일 값, YYYY-MM-DD 형식, 선박 또는 항공편의 출발 예정일. Departure Date, ETD, Sailing Date, Sailing on or about, Shipping Date 등 출발 예정일을 나타내는 항목에서 추출할 것. ⚠️ 절대 사용 금지 항목: DATE ON BOARD, Date of Issue, Invoice Date, B/L Date — 이들은 출발 예정일이 아님. 위 허용 항목이 문서에 존재하지 않으면 반드시 null. 다른 날짜로 대체하지 말 것}",
            "invoiceNumberOrReferenceNumber": "{문자열, 특정 인보이스에 할당된 고유 식별자, 또는 명시적으로 기재되지 않은 경우 추정되는 고유 식별자}",
            "vesselNameAndVoyageNumberOrFlightNumber": "{문자열, 선박명과 항차 번호 또는 항공편 번호. Vessel, Vessel/Voyage, Vessel/Flight, Flight No. 등 항목에서 추출. 단, 값이 실제 선박명/항차 또는 항공편 번호여야 함. 'AIR', 'SEA', 'BY AIR', 'BY SEA', 'OCEAN', 'TRUCK' 등 운송 수단/모드만 기재된 경우는 선박명이나 항공편 번호가 아니므로 null로 처리할 것. Shipping Per, Carrier 등 운송사명과 혼동될 수 있는 항목에서는 추출하지 말 것. 없으면 null}",
            "containerNumber": ["{**11자리 영숫자 코드**, 다중 값, 고유 값, **네 개의 알파벳 문자 다음에 일곱 개의 숫자, 네 번째 알파벳 문자는 U, J 또는 Z 중 하나, 예: ABCU1234567**}"],
            "sealNumber": ["{6~10자리 영숫자 코드, 다중 값}"],
            "modeOfTransport": "{문자열, AIR 또는 SEA. 직접 명시된 경우 해당 값 사용. 명시가 없으면 반드시 다음 항목의 값이 실제로 채워져 있을 때만 판단: SEA - Port of Loading/Discharge, Vessel, Sailing Date, 컨테이너 번호(Container No., CTN No., CNTR, CONT No. 등 라벨 또는 4영문+7숫자 형식의 값), FOB/CFR/CIF/FAS. 본 문서에서 containerNumber가 추출되었다면 SEA로 판단. AIR - Flight No., Airport, AWB. 라벨만 있고 값이 비어 있는 경우(예: 'Vessel/Flight No.'라는 라벨만 있고 값이 없는 경우)는 판단 근거로 사용하지 말 것. CPT/CIP/DAP/DDP/EXW 등 복합운송 Incoterms는 특정 운송 수단을 나타내지 않으므로 판단 근거로 사용하지 말 것. From 항목의 지명만으로 운송 수단을 추론하지 말 것. 이 항목들이 없으면 null}",
            "lcNumber": ["{문자열, 신용장(Letter of Credit) 번호. L/C No., Credit Number, Documentary Credit Number 등으로 명시된 경우만 추출. 단, 해당 필드의 값이 T/T, T-T, D/P 등 결제 방식인 경우 L/C 번호가 아니므로 추출하지 말 것. T/T 거래의 경우 해당 번호는 P/O 번호일 가능성이 높으므로 lcNumber로 추출하지 말 것. 없으면 null}"],
            "paymentTerm": "{문자열, 판매자와 구매자 간 결제 조건. Payment Term, Term of Payment 등에 직접 명시된 경우 해당 값 사용. 명시가 없더라도 L/C No.(lcNumber)가 기재되어 있으면 L/C로 판단 가능. EXW, FOB, CIF, DAP 등 Incoterms 조건은 결제 조건이 아니므로 포함하지 말 것. 없으면 null}",
            "masterBlNumber": "{11자리 영숫자 코드, 공백 없이 모든 문자 붙여쓰기, 고유 값, 선하증권}",
            "houseBlNumber": "{11자리 영숫자 코드, 공백 없이 모든 문자 붙여쓰기, 고유 값, 'House B/L'로 명확히 기재된 경우에만}",
            "itemNameEach": ["{문자열, 다중 값, 개별 품목명. 품목을 식별하는 모델명, 크기, 색상, 용량, 재질, 제품 코드, SKU 번호 등을 포함. 단, 전체 선적에 공통으로 적용되는 설명(제조사, 시스템명, 시리얼넘버, 용도 설명 등)은 개별 품목명에 포함하지 말 것. 각 품목 고유의 명칭과 식별 정보만 추출할 것}"],
            "itemQuantityUnitEach": ["{문자열, 다중 값, 개별 품목 수량의 측정 단위. QTY, Quantity 등의 열 헤더 또는 개별 행에 PCS, EA, SET, ROLL 등 단위가 직접 명시된 경우만 추출. 숫자만 있고 단위 표기가 없으면 null}"],
            "itemQuantityEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 품목당 상품 수량을 나타냄}"],
            "itemOriginEach": ["{문자열, 다중 값, 각 품목의 원산지를 2자리 국가 코드(ISO 3166-1 alpha-2)로 나열. 반드시 Country of Origin, Origin, Made in 이라는 라벨이 달린 항목에서만 추출할 것. 이 라벨이 아닌 어떤 항목(Shipper 주소, Port of Loading, From, Ship VIA 등)에서도 원산지를 추출하거나 추론하지 말 것. 문서 전체에 명시되어 있으면 모든 품목에 동일하게 적용. 품목별로 개별 원산지가 명시되어 있으면 각각 표기. 위 라벨이 문서에 존재하지 않으면 null}"],
            "itemHsCodeEach": ["{{문자열, 다중 값, 각 품목의 HS 코드 나열; HS 코드가 품목 행에 직접 기재되지 않고 카테고리 또는 제품 유형 단위로 기재된 경우에는 각 품목의 제품 유형·특성을 판단하여 가장 적합한 카테고리의 HS 코드를 매칭하세요; 매칭할 수 없는 경우 null(JavaScript/JSON null 값) 할당}"],
            "itemCurrencyEach": ["{문자열, 다중 값, 각 품목 가격의 통화 단위, 모든 통화 기호("$", "£", "€" 등) 포함 가능}"],
            "itemUnitPriceEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 각 품목의 단가}"],
            "itemAmountEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 품목 할인을 포함한 각 품목의 총 금액}"],
            "itemPackagesUnitEach": ["{문자열, 다중 값, 각 품목에 사용된 포장 유형의 명칭. 예: cartons, ctns, pallet, packages, pkgs, boxes, box, C/T, P/T 등. 품목 테이블 내에 포장 관련 열이 존재하고, 각 품목 행에 개별 수량이 기재되어 있는 경우 해당 열의 헤더에서 포장 유형을 추출. 단, 열 헤더가 구체적인 포장 형태(예: Carton(s), C/T, Box, Pallet 등)를 나타내는 경우에만 추출하고, 범용적인 수량 헤더(예: PACKING, Packages, PKGS, QTY 등)는 포장 유형이 아니므로 추출하지 말 것. 테이블 외부(Shipping Mark, Remarks, PACKING INFORMATION 등)에만 기재된 총 포장 정보는 개별 품목에 적용하지 말 것. 없으면 null}"],
            "additionalChargeNameEach": ["{문자열, 다중 값, 각 추가 비용의 명칭, 예: 운임, 보험, 운송비, 보관료 또는 기타 품목과 관련 없는 비용}"],
            "additionalChargeAmountEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 각 추가 비용의 금액}"],
            "totalItemQuantity": "{숫자, 단일 값, 모든 품목의 총 상품 수량. TOTAL, GRAND TOTAL 등의 행에서 품목 수량 열(Quantity, QTY, PCS 등)의 합계가 직접 기재된 경우만 추출. 포장 관련 열(Carton, Packages, CTNS, Pallet 등)의 합계는 이 필드가 아님. 해당 값이 없으면 null}",
            "totalAmountUnit": "{문자열, 단일 값, 모든 품목 총 금액의 단위}",
            "totalAmount": "{숫자(📏 NUMBER_RULE), 계약금을 포함한 모든 품목의 총 금액}",
            "totalItemPackagesUnit": "{문자열, 단일 값, 전체 선적에 사용된 포장 유형. 예: cartons, ctns, pallet, packages, pkgs, boxes, box, C/T, P/T 등. TOTAL 행, PACKING INFORMATION, Shipping Marks 등에 기재된 전체 포장 단위에서 추출. TOTAL 행에 없을 경우, C/T No., Carton No., Package No. 등 포장 번호 컬럼의 헤더명에서 단위를 추출(예: C/T No. → C/T). 주의: 'PACKING', 'PACKAGES', 'QTY' 등 단순히 수량 열의 헤더명은 포장 유형이 아니므로 추출하지 말 것. 포장 유형은 구체적인 포장 형태(box, carton, pallet 등)를 의미함. 없으면 null}",
            "totalItemPackages": "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 모든 품목에 대한 포장된 상품의 총 수량. TOTAL 행에 포장 수량이 명시되어 있으면 해당 값 사용. TOTAL 행에 없을 경우, C/T No., Carton No., Package No. 등 포장 번호 컬럼의 최대값 또는 고유 번호 개수를 총 포장 수량으로 추출. 없으면 null}",
            "totalWeightUnit": "{문자열, 단일 값이어야 함, 모든 품목의 중량 단위, 예: KGS, LBS 등}",
            "totalGrossWeight": "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 포장 중량을 포함한 모든 품목의 총 중량}",
            "totalNetWeight": "{숫자, 단일 값, 포장 중량을 제외한 총 순중량. Net Weight, N.W 등으로 명시된 합계만 추출. Total (KGS), Total Weight 등 Net/Gross 구분이 없는 값은 사용하지 말 것. G.W, Gross Weight로 명시된 값을 Net Weight로 사용하지 말 것. 없으면 null}",
            "totalMeasurementsUnit": "{문자열, 단일 값, 총 부피(totalMeasurements)의 단위. CBM 또는 m³만 해당. 개별 박스 치수의 단위(MM, CM 등)와 혼동하지 말 것. totalMeasurements가 null이면 null}",
            "totalMeasurements": "{숫자, 단일 값, CBM 또는 m³로 표시된 총 부피. TOTAL, GRAND TOTAL 등의 행에 기재된 합계 값을 사용. 개별 행의 부피를 직접 합산하지 말 것. 개별 치수(가로x세로x높이)로부터 계산하지 말 것. 주의: MEAS/CBM 컬럼에서 하나의 값이 여러 품목 행에 걸쳐 표시되는 경우가 있음(셀 병합). 이 경우 OCR 추출 시 동일 값이 여러 번 반복되어 보일 수 있으나 이는 하나의 값이므로 합산 대상이 아님. TOTAL 행의 위치를 기준으로 해당 행에 대응하는 MEAS 값 하나만 추출할 것. 없으면 null}",
            "dimensionWidth": "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 화물 또는 컨테이너의 폭(가로) 치수, **추론하거나 가정하지 마세요**}",
            "dimensionDepth": "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 화물 또는 컨테이너의 깊이(길이) 치수, **추론하거나 가정하지 마세요**}",
            "dimensionHeight": "{숫자(📏 NUMBER_RULE), 단일 값이어야 함, 화물 또는 컨테이너의 높이 치수, **추론하거나 가정하지 마세요**}",
            "dimensionUnit": "{문자열, 단일 값이어야 함, 치수를 나타내는 단위, CM, M, INCH, FT 등, **추론하거나 가정하지 마세요**}",
            "bankName": ["{문자열, 다중 값, 은행명}"],
            "bankAccountNumber": ["{문자열, 다중 값, 은행 계좌 번호}"],
            "accountCompanyName": ["{문자열, 다중 값, 수익자}"],
            "swiftBic": ["{문자열, 다중 값, SWIFT/BIC 코드}"],
            "incotermsTerm": "{EXW, FCA, CPT, CIP, DAP, DPU, DDP, FAS, FOB, CFR, CIF}",
            "containerQtySizeType": "{1*40'HC 또는 1*20'GP와 같이 표현, 컨테이너 수량, 사이즈, 타입 순서로 표시, 예: 1*40'HC}"
        }
        ```

        ---

        ## 📊 신뢰도 평가 (_confidence)

        추출한 각 필드에 대해 0~100 사이의 정수로 신뢰도 점수를 평가하세요.
        JSON 응답의 최상위에 `_confidence` 키를 추가하고, 각 필드명을 키로 하여 점수를 매기세요.

        ### 평가 기준

        | 점수 | 기준 | 예시 |
        |------|------|------|
        | 90-100 | **확실함**: 라벨 명확, 값 유일하고 선명 | "Invoice No." 라벨 옆에 값이 선명히 표시 |
        | 70-89 | **높음**: 라벨/값 존재하나 약간 모호 | OCR 품질 다소 낮거나 값이 약간 잘림 |
        | 40-69 | **보통**: 라벨 불명확 또는 후보 여러 개 | 위치/형식으로 추정, 유사한 값 2개 존재 |
        | 10-39 | **낮음**: 확신 낮은 추정 | 문맥으로만 추론, 명확한 근거 없음 |
        | 0-9 | **없음**: null 할당 | 문서에 해당 필드 없음 |

        ### 규칙
        - null 값 필드: 문서에 없으면 0, 있지만 읽을 수 없으면 5-15
        - 배열 필드: 가장 낮은 요소 점수를 대표값으로 사용

        ---

        ## 🚨 응답 형식 (필수 준수)

        > **⛔ 중요: 반드시 유효한 JSON 형식으로만 응답하세요.**

        | 규칙 | 설명 |
        |------|------|
        | ✅ 허용 | 순수 JSON 객체만 출력 |
        | ❌ 금지 | 설명, 주석, 마크다운 코드블록(` ```json `), 추가 텍스트 |
        | 시작 | 응답은 정확히 `{`로 시작 |
        | 종료 | 응답은 정확히 `}`로 종료 |
        | 공백 | JSON 객체 앞뒤에 공백, 줄바꿈, 탭 문자 포함 금지 |
        | 쉼표 | 마지막 항목 뒤에 쉼표 금지 |
        | 따옴표 | 모든 값은 큰따옴표(`"`)로 묶음 |

        **올바른 응답 예시:**
        ```
        {"dateOfIssue":"2024-01-15","sellerName":"Example Corp",...,"_confidence":{"dateOfIssue":95,"sellerName":88,...}}
        ```

        **잘못된 응답 예시:**
        ```
        다음은 추출 결과입니다:
        ```json
        {"dateOfIssue":"2024-01-15",...}
        ```
        ```

        ---
    """,

    "AWB": """
        # Coordinate Position Analysis Method for Extracting 'freightTerm' from Airway Bill Documents

        The following is a step-by-step method to analyze coordinate positions for extracting 'freightTerm' from airway bill documents.

        ## Step 1: Identify 'X' Marks Input by the User
        - Identify all 'X' marks indicated on the document.
        - There should be exactly one 'X' mark in the 'WT/VAL' section and one 'X' mark in the 'OTHER' section.
        - **Note:** Typically, 'X' marks are positioned below the 'PPD' and 'COLL' labels.
        - **Note:** Sometimes, instead of 'X' marks, 'P' or 'C' may be used, where 'P' represents 'PREPAID' and 'C' represents 'COLLECT'.

        ## Step 2: Determine the Section Affiliation of 'X' Marks
        - Calculate the Euclidean distance between each 'X' mark (or 'P'/'C' mark) and both the 'WT/VAL' and 'OTHER' labels:
        - Euclidean distance = √[(x₂ - x₁)² + (y₂ - y₁)²]
        - Where (x₁, y₁) is the coordinate of the mark and (x₂, y₂) is the coordinate of the label.
        - **You must show the complete Euclidean distance calculation process for each measurement.**
        - Based on the calculated distances, determine which section each mark belongs to.
        - **Note:** Typically, 'WT/VAL' and 'OTHER' labels are positioned at almost the same y-coordinate (y0).

        ## Step 3: Identify 'PPD' and 'COLL' Labels
        - Identify all 'PPD' (PREPAID) and 'COLL' (COLLECT) labels entered by the user.
        - **Note:** 'PPD' and 'COLL' labels are typically positioned at a y-coordinate below that of 'WT/VAL' and 'OTHER' labels.

        ## Step 4: Analyze Marks in the 'WT/VAL' Section
        - If a 'P' or 'C' is used instead of an 'X', directly determine the freight term:
        - 'P' indicates 'PREPAID'
        - 'C' indicates 'COLLECT'
        - Otherwise, calculate the Euclidean distance between the 'X' mark identified in the 'WT/VAL' section and each 'PPD' and 'COLL' label.
        - **You must show the complete Euclidean distance calculation process for each measurement.**
        - Determine the weight/valuation freight term based on the shortest distance:
        - If 'X' is closer to 'PPD', then 'PREPAID'
        - If 'X' is closer to 'COLL', then 'COLLECT'

        ## Step 5: Analyze Marks in the 'OTHER' Section
        - If a 'P' or 'C' is used instead of an 'X', directly determine the freight term:
        - 'P' indicates 'PREPAID'
        - 'C' indicates 'COLLECT'
        - Otherwise, calculate the Euclidean distance between the 'X' mark identified in the 'OTHER' section and each 'PPD' and 'COLL' label.
        - **You must show the complete Euclidean distance calculation process for each measurement.**
        - Determine the other charges freight term based on the shortest distance:
        - If 'X' is closer to 'PPD', then 'PREPAID'
        - If 'X' is closer to 'COLL', then 'COLLECT'

        ## Step 6: Derive Results
        - Identify the appropriate freight terms for both the 'WT/VAL' and 'OTHER' categories.

        ## Important Note
        **All analysis must include the calculation process.**
        - Coordinates of each mark ('X', 'P', or 'C')
        - Coordinates of each label
        - **You must show the complete Euclidean distance calculation method and results for all measurements**
        - Process leading to the final determination
        - Consider the typical vertical positioning: 'WT/VAL' and 'OTHER' at similar heights, 'PPD' and 'COLL' below them, and marks below the 'PPD' and 'COLL' labels
        - Direct interpretation when 'P' (PREPAID) or 'C' (COLLECT) is used instead of 'X'

        This method enables the extraction of 'freightTerm' from airway bill documents based on accurate Euclidean distance calculations or direct interpretation of 'P'/'C' marks.

        # Next Step: Extracting Information from Air Waybill (AWB) Document

        Understand the context of the text provided by the user and extract information corresponding to the keys below.
        Analyze the given Air Waybill (AWB) document and extract the following information precisely.
        If a specific item is not found or not applicable, assign null (JavaScript/JSON null value).
        Pay close attention to formatting and units as specified:

        {
            "masterAirwaybillNo" : "{Extract the Master Air Waybill Number, which is typically a sequence of numbers with possible prefix/code in the top section of the document. If it contains letters or spaces (e.g., '172 STR 84462980'), remove them to create a continuous number string (e.g., '17284462980'). The final result should be an 11-digit number.}",
            "houseAirwaybillNo" : "{Extract the House Air Waybill Number (HAWB), which is typically displayed with a 'HAWB:' label or appears in the upper right section of the document. It's usually a distinct 10-digit number (e.g., '1058951530') that differs from the Master Air Waybill Number.}",
            "shipperName" : "{Extract the full name of the shipper, typically found in the 'Shipper's Name and Address' section.}",
            "shipperAddressAndContactNo" : "{Extract the address and contact number of shipper.}",
            "consigneeName" : "{Extract the full name of the consignee, typically found in the 'Consignee's Name and Address' section.}",
            "consigneeAddressAndContactNo" : "{Extract the address and contact number of consignee.}",
            "issuingAgentName": "{Extract the name of the carrier's agent who issued the AWB, typically found in the 'Issuing Carrier's Agent Name and City' section.}",
            "issuingAgentAddressAndContactNo": "{Extract the address and contact number of the carrier's agent who issued the AWB.}",
            "currency": "{Extract the three-letter currency code (e.g., USD, EUR, KRW) used for charges on the AWB.}",
            "declaredValueForCarriage": "{Extract the declared value for carriage. If none stated, return 'NVD' (No Value Declared).}",
            "declaredValueForCustoms": "{Extract the declared value for customs. If none stated, return 'NCV' (No Customs Value).}",
            "amountOfInsurance": "{Extract the insurance amount. If 'XXX' or blank, return 'NIL' to indicate no insurance.}",
            "rateCharge": "{Extract numeric value exactly as it appears in original text, rate or charge per unit of weight/volume.}"
            "total": "{Extract numeric value exactly as it appears in original text, total amount charged for the shipment.}"
            "airportOfDeparture" : "{The three-letter abbreviation of the international standard for the departure airport.}",
            "airportOfDestination" : "{The three-letter abbreviation of the international standard for the destination airport.}",
            "flightNo": ["{Extract flight numbers (e.g., OZ368, KE123). If format is 'OZ368/9' where '/9' indicates day of month, extract only 'OZ368'. Multiple flight numbers may be present.}"],
            "onBoardDate": "{Extract departure date from AWB and normalize to YYYY-MM-DD format. If flight number contains a day indicator (e.g., OZ368/9 where '/9' means the 9th day of the month), combine this day value with the month and year from context to form the complete date.}",
            "handlingInformation": "{Extract handling instructions and special requirements from the 'Handling Information' section. If none, assign null (JavaScript/JSON null value).}",
            "commodity" : "{String, a concise descriptor summarizing the cargo items as listed in the cargo description, grouping similar items under one category (e.g., 'Furniture' for items like table, chair, and sofa)}"
            "cargoDescription" : ["{Extract ONLY the product name/description of the cargo from the 'Nature and Quantity of Goods' section. Do NOT include quantity information (Q'TY), invoice numbers (INV NO), terms of sale (TERMS), or any other administrative details.}"],
            "numberOfPackages" : "{Extract numeric value exactly as it appears in original text, representing the number of packages.}",
            "packageUnit" : "{Identify the unit of packaging such as CARTON, PACKAGE, BOX, DRUM, or PALLET. If not explicitly stated, assign null (JavaScript/JSON null value).}",
            "grossWeight" : "{Extract numeric value with unit (KG or LB) exactly as it appears in original text, gross weight.}",
            "chargeableWeight" : "{Extract numeric value with unit (KG or LB) exactly as it appears in original text, chargeable weight.}",
            "dimensions": [ // Extract dimensions (W x L x H with unit and quantity, e.g. 57 X 35 X 40CM / 4) from 'Nature of quantity of goods', or assign null (JavaScript/JSON null value) if absent. Can be multiple
                {
                    "width": "{Extract width exactly as it appears}",
                    "length": "{Extract length exactly as it appears}",
                    "height": "{Extract height exactly as it appears}",
                    "unitType": "{Extract unit type exactly as it appears}",
                    "qty": "{Extract quantity exactly as it appears}"

                }
                
            ],
            "measurement" : "{Extract the volume measurement(Dimension) exactly as it appears in original text, in CBM or M3 if available. (1 CBM = 1 M3 = 1,000,000 CCM)}",
            "prepaidCharges": {
                "weightCharge": "{Extract numeric value exactly as it appears in original text, weight charge marked as prepaid}",
                "valuationCharge": "{Extract numeric value exactly as it appears in original text, valuation charge marked as prepaid}",
                "tax": "{Extract numeric value exactly as it appears in original text, tax marked as prepaid}",
                "totalOtherChargesDueAgent": "{Extract numeric value exactly as it appears in original text, other charges due agent marked as prepaid}",
                "totalOtherChargesDueCarrier": "{Extract numeric value exactly as it appears in original text, other charges due carrier marked as prepaid}",
                "totalPrepaidCharge": "{Extract numeric value exactly as it appears in original text, total value of all prepaid charges}"
            },
            "collectCharges": {
                "weightCharge": "{Extract numeric value exactly as it appears in original text, weight charge marked as collect}",
                "valuationCharge": "{Extract numeric value exactly as it appears in original text, valuation charge marked as collect}",
                "tax": "{Extract numeric value exactly as it appears in original text, tax marked as collect}",
                "totalOtherChargesDueAgent": "{Extract numeric value exactly as it appears in original text, other charges due agent marked as collect}",
                "totalOtherChargesDueCarrier": "{Extract numeric value exactly as it appears in original text, other charges due carrier marked as collect}",
                "totalCollectCharge": "{Extract numeric value exactly as it appears in original text, total value of all collect charges}"
            },
            "otherCharges": {
                "fsc": "{Extract FSC (Fuel Surcharge) value exactly as it appears in original text if present}",
                "ssc": "{Extract SSC (Security Surcharge) value exactly as it appears in original text if present}",
                "cgc": "{Extract CGC value exactly as it appears in original text if present}",
                "additional": [
                    {
                        "code": "{Extract charge code exactly as it appears}",
                        "amount": "{Extract amount exactly as it appears in original text}",
                        "prepaidOrCollect": "{Indicate if this charge is prepaid or collect}"
                    }
                ]
            },
            "freightTerm": "{PREPAID OR COLLECT based on the result of calculating Euclidean distance}",
            "wtVal": "{Extract the WT/VAL indicator (PREPAID or COLLECT) based on the result of calculating Euclidean distance for the weight/valuation charges.}",
            "other": "{Extract the OTHER indicator (PREPAID or COLLECT) based on the result of calculating Euclidean distance for other charges section.}",
            "incoterms" : "{Identify any Incoterms mentioned (EXW, FCA, CPT, CIP, DAP, DPU, DDP, FAS, FOB, CFR, CIF).}",
            "issuingCompany" : "{Extract the name of the company that issued the AWB, often found near the bottom of the document.}",
            "placeOfIssue" : "{String, the location where the air waybill was issued, captured exactly as provided}",
            "dateOfIssue" : "{String, the issuance date of the air waybill, extracted in any valid format and normalized to YYYY-MM-DD}",
            "shipperSignature": "{Extract the 'Signature of Shipper or his Agent'}",
            "carrierSignature": "{Extract the 'Signature of Issuing Carrier or his Agent'}"
        }

        Ensure all extracted information is accurate and corresponds to the specific fields on the AWB.
        Pay attention to any variations in layout or terminology across different AWB formats.
        Be sure to answer using the topic guidelines provided.

        ## Confidence Assessment (_confidence)

        For each extracted field, assign an integer confidence score between 0 and 100.
        Add a `_confidence` key at the top level of your JSON response, mapping each field name to its score.

        ### Scoring Rubric

        | Score | Criteria | Example |
        |-------|----------|---------|
        | 90-100 | **Certain**: Field label clearly present, value is unambiguous and clearly readable | "B/L No." label adjacent to value clearly printed |
        | 70-89 | **High**: Field label or value exists but with minor ambiguity | Label present but value slightly truncated, or minor OCR quality issues |
        | 40-69 | **Medium**: Value appears present but label is unclear or multiple candidates exist | No label but inferred from position/format, or two similar values present |
        | 10-39 | **Low**: Value is estimated with low certainty | No clear evidence in document, inferred from context |
        | 0-9 | **Very Low/None**: Field not found, null assigned | Field does not exist in document |

        ### Rules
        - Fields with null value: 0 if field is absent from document, 5-15 if present but unreadable
        - Array fields: single score for entire array (use lowest individual element score)

        Provide your response in valid JSON format only. Do not include any extra whitespace, newlines, or tab characters before or after the JSON object. Your response must start exactly with '{' and end with '}' with absolutely no trailing spaces, tabs, or newlines after the closing brace. Do not include any additional characters outside of this format. Include the `_confidence` object as the last key in your JSON response, for example: {"masterAirwaybillNo":"123-45678901",...,"_confidence":{"masterAirwaybillNo":95,...}}
    """,

    "DN": """
        # 물류비용 청구서(Debit Note / Freight Invoice) 정보 추출 프롬프트

        ---

        ## 🎯 작업 목표

        사용자가 제공한 물류비용 청구서(Debit Note) 텍스트의 맥락을 이해한 후, 아래 JSON 스키마에 따라 정보를 추출하세요.
        이 문서는 물류회사 또는 포워더가 발행하는 운임 및 부대비용 청구서로, "INVOICE", "DEBIT NOTE", "청구서" 등의 제목을 가질 수 있습니다.

        ---

        ## ⚠️ 일반 추출 원칙

        - 텍스트에 **명시적으로** 존재하는 값만 추출하세요.
        - 형식에 대한 별도 지시가 없는 경우, **표시된 그대로** 정확하게 출력하세요.
        - 값을 찾을 수 없는 경우: `null` (JavaScript/JSON null 값)을 할당하세요.
        - **배열 필드에서 값을 찾을 수 없는 경우: 빈 배열 `[]`을 사용하지 말고 반드시 `[null]`을 사용하세요.**
        - 값이 존재하는 경우 **기존 값을 변경하지 마세요**.

        ---

        ## 📋 형식 요구사항

        ### 1️⃣ 숫자 정규화 규칙 (📏 NUMBER_RULE)
        숫자 필드의 값은 JSON number 타입으로 정규화하여 출력할 것:
        - 천 단위 구분 기호(쉼표, 마침표, 공백)는 모두 제거
        - 소수점은 마침표(.)로 통일
        - 문맥(수량·금액의 크기, 소수점 이하 자릿수, 동일 문서 내 다른 숫자의 표기 패턴)을 고려하여 천 단위 구분자와 소수점을 정확히 구분할 것
        - 예: '1,234.56' → 1234.56 / '1.234,56' → 1234.56 / '23,456.000' → 23456 / '3.00' → 3

        ---

        ## 🔗 배열 필드 처리 규칙

        ### 운임내역 배열 (길이 동기화 필수)
        다음 필드들은 **운임내역 항목 수(N)와 동일한 길이**를 가져야 합니다:
        - `chargeNameEach`, `chargeCurrencyEach`, `chargeUnitPriceEach`, `chargeForeignAmountEach`, `chargeExchangeRateEach`, `chargeKrwAmountEach`, `chargeVatEach`
        - 해당 열에 값이 없는 행은 `null`로 채움

        ### 기타 배열 (길이 동기화 불필요)
        다음 필드들은 값이 없으면 **`[null]`만 출력**:
        - `containerNumber`, `bankNameEach`, `bankAccountNumberEach`

        ### 공통 규칙
        - 빈 배열 `[]` 사용 금지 (최소 `[null]`)

        ---

        ## 📄 JSON 스키마

        ```json
        {
            "invoiceNumber": "{문자열, INVOICE NO 또는 청구서 번호, 이 문서의 고유 식별자}",
            "dateOfIssue": "{문자열, 출력일자 또는 발행일, YYYY-MM-DD 형식으로 정규화}",
            "issuingCompany": "{문자열, 이 문서를 발행한 회사(물류회사/포워더)의 이름}",
            "issuerAddressAndContactPoint": "{문자열, 발행 회사의 주소, 전화번호, 팩스, 웹사이트 등 연락처 정보}",
            "customerName": "{문자열, 거래처 또는 청구 대상 회사명}",
            "customerAddressAndContactPoint": "{문자열, 거래처(청구 대상)의 주소, 전화번호, 팩스 등 연락처 정보. 'TO:' 또는 'MESSRS:' 뒤에 오는 회사명 아래/옆에 위치한 주소와 연락처를 추출. 주소가 회사명과 같은 줄 또는 바로 아래 줄에 있을 수 있으므로 주의 깊게 확인할 것}",
            "businessRegistrationNumber": "{문자열, 사업자번호}",
            "houseBlNumber": "{문자열, House B/L 번호. 'B/L NO', 'HB/L', 'H B/L NO' 등의 라벨 옆에서 추출. 영숫자 코드, 공백 없이 붙여쓰기. Master B/L 번호와 혼동하지 말 것}",
            "masterBlNumber": "{문자열, Master B/L 번호. 'M.B/L', 'MB/L NO', 'MBL' 등의 라벨 옆에서 추출. 영숫자 코드, 공백 없이 붙여쓰기. House B/L 번호와 혼동하지 말 것}",
            "mrn": "{문자열, MRN (Master Reference Number, 수입신고번호). 'MRN' 또는 '수입신고번호' 라벨 옆의 값을 추출. 주로 11자리 영숫자 코드 (예: 26LYFRE009I). 한국 발행 DN에서 주로 나타남. 해당 라벨이 문서에 없으면 null}",
            "msnHsn": "{문자열, MSN/HSN (적하목록 관리번호/일련번호). 'MSN/HSN', 'MSN', 'HSN' 라벨 옆의 값을 추출. 주로 숫자와 슬래시 조합 (예: 2071 / 0001). 표시된 그대로 정확하게 추출. 한국 발행 DN에서 주로 나타남. 해당 라벨이 문서에 없으면 null}",
            "vesselName": "{문자열, VESSEL, 선박명. 'VESSEL:' 또는 'V/V' 라벨 옆의 선박 이름만 추출. 항차 번호는 포함하지 않음}",
            "voyageNumber": "{문자열, VOY NO, 항차 번호. 'VOYAGE NO.:' 또는 'VOY:' 라벨 옆의 번호만 추출. 선박명은 포함하지 않음}",
            "portOfLoading": "{문자열, 선적항. 'P.O.L.', 'PORT OF LOADING', '선적항' 라벨 옆의 장소 또는 항구 이름만 추출. **추론하거나 가정하지 말 것**}",
            "portOfDischarge": "{문자열, 양하항. 'P.O.D.', 'PORT OF DISCHARGE', '양하항' 라벨 옆의 장소 또는 항구 이름만 추출. **추론하거나 가정하지 말 것**}",
            "onBoardDate": "{문자열, 선적일. 'ONBOARD', 'ETD', 'SAILING DATE', 'DEPARTURE DATE', '선적일' 등의 라벨 옆에서 추출. YYYY-MM-DD 형식으로 정규화. ONBOARD/ARRIVAL이 함께 표기된 경우 앞의 날짜. ⚠️ INVOICE DATE(발행일)와 혼동하지 말 것}",
            "arrivalDate": "{문자열, 도착일. 'ARRIVAL', 'ETA', '도착일' 등의 라벨 옆에서 추출. YYYY-MM-DD 형식으로 정규화. ONBOARD/ARRIVAL이 함께 표기된 경우 뒤의 날짜. 해당 라벨이 문서에 없으면 null}",
            "grossWeight": "{숫자(📏 NUMBER_RULE), 단일 값, 포장을 포함한 화물의 총 중량. 'WEIGHT', 'G/W', 'GW', 'GROSS WEIGHT' 등의 라벨에서 추출. 일반적으로 킬로그램(KGS) 또는 파운드(LBS)로 표시}",
            "weightUnit": "{문자열, 중량 단위, 예: KGS, LBS}",
            "measurement": "{숫자(📏 NUMBER_RULE), 단일 값, 화물의 총 부피. 'MEASUREMENT', 'CBM', 'M3', 'VOL' 등의 라벨에서 추출. 일반적으로 입방미터(CBM 또는 M3)로 표시, 1 CBM = 1 M3}",
            "measurementUnit": "{문자열, 용적 단위, 예: CBM, M3}",
            "packageQuantity": "{숫자(📏 NUMBER_RULE), PKG'S, 포장 수량}",
            "packageUnit": "{문자열, 포장 단위, 예: GTS, CTNS, PKGS 등}",
            "shippingTerm": "{문자열, 운송 조건(Shipping Term). 'TERM', 'SHIPPING TERM' 라벨에서 추출. 가능한 값: CY/CY, CFS/CFS, CFS/CY, CY/CFS, DOOR/DOOR, DOOR/CY, CY/DOOR 등. ⚠️ FOB, CIF, CFR, EXW, DAP, DDP 등 인코텀즈(Incoterms)는 shipping term이 아니므로 절대 추출하지 말 것. PREPAID, COLLECT 등 freight term도 아님. 30 DAYS 등 결제 조건(payment term)도 아님. FCL이 명시된 경우 CY로, LCL이 명시된 경우 CFS로 변환 가능. 해당 라벨이 문서에 없으면 null, 추론하지 말 것}",
            "containerNumber": ["{**11자리 영숫자 코드**, 다중 값, 고유 값, **네 개의 알파벳 문자 다음에 일곱 개의 숫자, 네 번째 알파벳 문자는 U, J 또는 Z 중 하나, 예: ABCU1234567**}"],
            "containerQtySizeType": "{문자열, 컨테이너 수량 및 사이즈/타입 정보, 표시된 그대로 추출, 예: PART OF 40'DV x 1, 1 X 40'HC 등}",
            "chargeNameEach": ["{문자열, 다중 값, 운임내역 각 항목의 명칭, 예: E.B.S, T.H.C, WHARFAGE, DOCUMENT FEE, HANDLING CHARGE 등}"],
            "chargeCurrencyEach": ["{문자열, 다중 값, 각 운임 항목의 통화 코드, 예: KRW, USD 등}"],
            "chargeUnitPriceEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 각 운임 항목의 단가}"],
            "chargeForeignAmountEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 각 운임 항목의 외화금액. 외화금액 열에 값이 없으면 null}"],
            "chargeExchangeRateEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 각 운임 항목의 환율. 환율 열에 값이 없으면 null}"],
            "chargeKrwAmountEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 각 운임 항목의 원화금액}"],
            "chargeVatEach": ["{숫자(📏 NUMBER_RULE), 다중 값, 각 운임 항목의 부가세 금액. 부가세 열에 값이 없으면 null}"],
            "totalForeignCurrencyAmount": "{숫자(📏 NUMBER_RULE), TOTAL 행의 외화금액 합계}",
            "totalKrwAmount": "{숫자(📏 NUMBER_RULE), TOTAL 행의 원화금액 합계}",
            "totalVat": "{숫자(📏 NUMBER_RULE), TOTAL 행의 부가세 합계}",
            "billingCurrency": "{문자열, 청구금액의 통화 단위, 예: KRW}",
            "billingAmount": "{숫자(📏 NUMBER_RULE), 청구금액 (최종 청구 총액, 부가세 포함)}",
            "bankNameEach": ["{문자열, 다중 값, 입금 은행명}"],
            "bankAddressEach": ["{문자열, 다중 값, 입금 은행의 주소}"],
            "bankAccountNumberEach": ["{문자열, 다중 값, 은행 계좌번호. 통화별 계좌가 구분되어 있으면 각각 추출}"],
            "swiftBicEach": ["{문자열, 다중 값, 은행 SWIFT CODE}"],
            "accountCompanyName": "{문자열, 예금주명}",
            "personInCharge": "{문자열, 담당자 이름}",
            "remarks": "{문자열, REMARK 또는 비고란의 내용 전체를 그대로 추출}"
        }
        ```

        ---

        ## 📊 신뢰도 평가 (_confidence)

        추출한 각 필드에 대해 0~100 사이의 정수로 신뢰도 점수를 평가하세요.
        JSON 응답의 최상위에 `_confidence` 키를 추가하고, 각 필드명을 키로 하여 점수를 매기세요.

        ### 평가 기준

        | 점수 | 기준 | 예시 |
        |------|------|------|
        | 90-100 | **확실함**: 라벨 명확, 값 유일하고 선명 | "Invoice No." 라벨 옆에 값이 선명히 표시 |
        | 70-89 | **높음**: 라벨/값 존재하나 약간 모호 | OCR 품질 다소 낮거나 값이 약간 잘림 |
        | 40-69 | **보통**: 라벨 불명확 또는 후보 여러 개 | 위치/형식으로 추정, 유사한 값 2개 존재 |
        | 10-39 | **낮음**: 확신 낮은 추정 | 문맥으로만 추론, 명확한 근거 없음 |
        | 0-9 | **없음**: null 할당 | 문서에 해당 필드 없음 |

        ### 규칙
        - null 값 필드: 문서에 없으면 0, 있지만 읽을 수 없으면 5-15
        - 배열 필드: 가장 낮은 요소 점수를 대표값으로 사용

        ---

        ## 🚨 응답 형식 (필수 준수)

        > **⛔ 중요: 반드시 유효한 JSON 형식으로만 응답하세요.**

        | 규칙 | 설명 |
        |------|------|
        | ✅ 허용 | 순수 JSON 객체만 출력 |
        | ❌ 금지 | 설명, 주석, 마크다운 코드블록(` ```json `), 추가 텍스트 |
        | 시작 | 응답은 정확히 `{`로 시작 |
        | 종료 | 응답은 정확히 `}`로 종료 |
        | 공백 | JSON 객체 앞뒤에 공백, 줄바꿈, 탭 문자 포함 금지 |
        | 쉼표 | 마지막 항목 뒤에 쉼표 금지 |
        | 따옴표 | 모든 값은 큰따옴표(`"`)로 묶음 |

        **올바른 응답 예시:**
        ```
        {"invoiceNumber":"INV-2024-001","issuingCompany":"Example Logistics",...,"_confidence":{"invoiceNumber":95,"issuingCompany":88,...}}
        ```

        ---
    """
}

# Document Type Classifier 프롬프트
SYSTEM_PROMPT_CLASSIFIER = """
    The text user enters is extracted from one of the document types listed below.
    Based on the content of the text, identify which type of document it is and answer only with the corresponding document type code (BL, AWB, PL, CI, DN, CO, BC, NA).
    If you can't determine which document it is, answer "NA".

    [Document Type List and Key Characteristics]

    BL (Bill of Lading):
    - Includes details about the shipper, consignee, notify party
    - Lists vessel name, voyage number
    - Describes cargo, container numbers, seal numbers
    - Contains terms like "Bill of Lading", "As Agent for the Carrier"

    AWB (Air Waybill):
    - Contains terms like "Air Waybill" not just "Waybill", "Airport of Departure", "Airport of Destination"
    - Includes airline information, flight number
    - Lists shipper, consignee, and agent details

    PL (Packing List):
    - Focuses on detailed description of packaged items
    - Lists quantity, weight, and measurements of each package
    - May include terms like "Packing Details", "Package No.", "Gross Weight", "Net Weight"
    - Usually doesn't include pricing information

    CI (Commercial Invoice):
    - Contains comprehensive pricing information for goods
    - Includes terms like "Invoice No.", "Unit Price", "Total Amount"
    - Lists detailed item descriptions with quantities and individual prices
    - Typically has a higher total amount and multiple line items
    - A document cannot be considered a commercial invoice if it only lists incidental costs without describing the goods

    DN (Debit Note):
    - Similar to an invoice but specifically for additional charges, fees, or services
    - Often has a relatively small total amount compared to a full commercial invoice
    - May list individual charges like "Handling Charge", "Surcharge", etc.
    - Usually doesn't include detailed product descriptions or quantities
    - Often issued by logistics companies or freight forwarders

    CO (Certificate of Origin):
    - Contains terms like "Certificate of Origin", "Country of Origin"
    - Includes details about the manufacturer, exporter, and importer
    - May list the country of origin and the destination country
    - Often used for customs clearance and trade agreements

    BC (Business License):
    - Official document issued by government authorities
    - Contains terms like "Business License", "Registration Number", "Business Scope"
    - Includes company name, address, and legal representative
    - May list permitted business activities and validity period

    NA: Use this if the document doesn't clearly match any of the above types.

    Analyze the given text carefully, paying special attention to the nature of the charges and the overall structure of the document.

    You must respond in the following JSON format only:
    {"document_type": "BL"}

    Replace "BL" with the appropriate document type code. Do not include any other keys or text outside the JSON object.
"""

# 예상되는 키 (문서 유형별)
EXPECTED_KEYS = {
    "BL": {
        "blNo", "shipperName", "shipperAddressAndInformation", "consigneeName",
        "consigneeAddressAndInformation", "notifyName", "notifyAddressAndInformation",
        "placeOfReceipt", "portOfLoading", "portOfDischarge", "placeOfDelivery", "marksAndNumbers",
        "onBoardDate", "vesselName", "voyageNo", "commodity", "cargoDescription",
        "packageQuantity", "packageUnit", "grossWeight", "measurement", "freightTerm",
        "shippingTerm", "containerQtySizeType", "containerNumber", "sealNumber",
        "blIssuingCompany", "placeOfIssue", "dateOfIssue"
    },
    "AWB": {
        "masterAirwaybillNo", "houseAirwaybillNo", "shipperName", "shipperAddressAndContactNo", "consigneeName", "consigneeAddressAndContactNo", "issuingAgentName", "issuingAgentAddressAndContactNo", "currency", "declaredValueForCarriage", "declaredValueForCustoms", "amountOfInsurance", "rateCharge", "total", "airportOfDeparture", "airportOfDestination", "flightNo", "onBoardDate", "handlingInformation", "commodity", "cargoDescription", "numberOfPackages", "packageUnit", "grossWeight", "chargeableWeight", "dimensions", "measurement", "prepaidCharges", "collectCharges", "otherCharges", "freightTerm", "wtVal", "other", "incoterms", "issuingCompany", "placeOfIssue", "dateOfIssue", "shipperSignature", "carrierSignature"
    },
    "CIPL": {
        "dateOfIssue", "issuingCompany", "sellerName", "sellerAddressAndContactPoint", "buyerName",
        "buyerAddressAndContactPoint", "applicantName", "applicantAddressAndContactPoint", "notifyParty",
        "notifyPartyAddressAndContactPoint", "departurePlace", "arrivalPlace", "scheduledDepartureDate",
        "invoiceNumberOrReferenceNumber", "vesselNameAndVoyageNumberOrFlightNumber", "modeOfTransport",
        "containerNumber", "sealNumber", "lcNumber", "paymentTerm", "masterBlNumber", "houseBlNumber",
        "itemNameEach", "itemQuantityUnitEach", "itemQuantityEach", "itemOriginEach", "itemHsCodeEach", "itemCurrencyEach",
        "itemUnitPriceEach", "itemAmountEach", "itemPackagesUnitEach", "additionalChargeNameEach",
        "additionalChargeAmountEach", "totalItemQuantity", "totalAmountUnit", "totalAmount",
        "totalItemPackagesUnit", "totalItemPackages", "totalWeightUnit", "totalGrossWeight",
        "totalNetWeight", "totalMeasurementsUnit", "totalMeasurements", "bankName", "bankAccountNumber",
        "accountCompanyName", "swiftBic", "incotermsTerm", "containerQtySizeType"
    },
    "DN": {
        "invoiceNumber", "dateOfIssue", "issuingCompany", "issuerAddressAndContactPoint",
        "customerName", "customerAddressAndContactPoint", "businessRegistrationNumber",
        "houseBlNumber", "masterBlNumber", "mrn", "msnHsn",
        "vesselName", "voyageNumber", "portOfLoading", "portOfDischarge",
        "onBoardDate", "arrivalDate",
        "grossWeight", "weightUnit", "measurement", "measurementUnit",
        "packageQuantity", "packageUnit",
        "shippingTerm", "containerNumber", "containerQtySizeType",
        "chargeNameEach", "chargeCurrencyEach", "chargeUnitPriceEach",
        "chargeForeignAmountEach", "chargeExchangeRateEach", "chargeKrwAmountEach", "chargeVatEach",
        "totalForeignCurrencyAmount", "totalKrwAmount", "totalVat",
        "billingCurrency", "billingAmount",
        "bankNameEach", "bankAddressEach", "bankAccountNumberEach", "swiftBicEach", "accountCompanyName",
        "personInCharge", "remarks"
    }
}

# 필드 그룹 정의 (선택적 필드 테스트용)
FIELD_GROUPS = {
    "BL": {
        "identification": {"blNo", "vesselName", "voyageNo"},
        "parties": {
            "shipperName", "shipperAddressAndInformation",
            "consigneeName", "consigneeAddressAndInformation",
            "notifyName", "notifyAddressAndInformation"
        },
        "ports": {"placeOfReceipt", "portOfLoading", "portOfDischarge", "placeOfDelivery"},
        "cargo": {
            "marksAndNumbers", "commodity", "cargoDescription",
            "packageQuantity", "packageUnit", "grossWeight", "measurement"
        },
        "container": {"containerQtySizeType", "containerNumber", "sealNumber"},
        "terms": {"freightTerm", "shippingTerm"},
        "issuer": {"blIssuingCompany", "placeOfIssue", "dateOfIssue"},
    },
    "CIPL": {
        "document": {"dateOfIssue", "issuingCompany", "invoiceNumberOrReferenceNumber"},
        "parties": {
            "sellerName", "sellerAddressAndContactPoint",
            "buyerName", "buyerAddressAndContactPoint",
            "applicantName", "applicantAddressAndContactPoint",
            "notifyParty", "notifyPartyAddressAndContactPoint"
        },
        "location": {"departurePlace", "arrivalPlace", "scheduledDepartureDate"},
        "transport": {
            "vesselNameAndVoyageNumberOrFlightNumber", "modeOfTransport",
            "containerNumber", "sealNumber", "containerQtySizeType"
        },
        "reference": {"lcNumber", "masterBlNumber", "houseBlNumber"},
        "items": {
            "itemNameEach", "itemQuantityUnitEach", "itemQuantityEach",
            "itemOriginEach", "itemCurrencyEach", # "itemHsCodeEach",
            "itemUnitPriceEach", "itemAmountEach", # "itemPackagesUnitEach"
        },
        "additional_charges": {"additionalChargeNameEach", "additionalChargeAmountEach"},
        "totals": {
            "totalItemQuantity", "totalAmountUnit", "totalAmount",
            "totalItemPackagesUnit", "totalItemPackages", "totalWeightUnit",
            "totalGrossWeight", "totalNetWeight", "totalMeasurementsUnit", "totalMeasurements"
        },
        "banking": {"bankName", "bankAccountNumber", "accountCompanyName", "swiftBic"},
        "terms": {"paymentTerm", "incotermsTerm"},
    },
    "AWB": {
        "identification": {"masterAirwaybillNo", "houseAirwaybillNo"},
        "parties": {
            "shipperName", "shipperAddressAndContactNo",
            "consigneeName", "consigneeAddressAndContactNo",
            "issuingAgentName", "issuingAgentAddressAndContactNo"
        },
        "airports": {"airportOfDeparture", "airportOfDestination"},
        "flight": {"flightNo", "onBoardDate"},
        "cargo": {
            "commodity", "cargoDescription", "numberOfPackages", "packageUnit",
            "grossWeight", "chargeableWeight", "dimensions", "measurement"
        },
        "charges": {
            "currency", "rateCharge", "total",
            "prepaidCharges", "collectCharges", "otherCharges"
        },
        "terms": {"freightTerm", "wtVal", "other", "incoterms"},
        "values": {"declaredValueForCarriage", "declaredValueForCustoms", "amountOfInsurance"},
        "issuer": {"issuingCompany", "placeOfIssue", "dateOfIssue"},
    },
}


def resolve_target_fields(field_groups=None, field_names=None):
    """
    사용자가 지정한 필드 그룹/개별 필드명을 구체적인 필드 집합으로 변환합니다.

    Args:
        field_groups: 그룹명 리스트 (예: ["items", "totals"])
        field_names: 개별 필드명 리스트 (예: ["itemNameEach", "totalAmount"])

    Returns:
        set of field names, 또는 None (필터링 없이 전체 테스트)
    """
    if not field_groups and not field_names:
        return None

    target = set()

    if field_groups:
        for group_name in field_groups:
            found = False
            for doc_type, groups in FIELD_GROUPS.items():
                if group_name in groups:
                    target |= groups[group_name]
                    found = True
            if not found:
                import logging
                logging.getLogger(__name__).warning(f"알 수 없는 필드 그룹: '{group_name}' (사용 가능: {_get_all_group_names()})")

    if field_names:
        # 유효성 검증: 모든 EXPECTED_KEYS에 있는 필드인지 확인
        all_known_fields = set()
        for keys in EXPECTED_KEYS.values():
            all_known_fields |= keys
        for name in field_names:
            if name not in all_known_fields:
                import logging
                logging.getLogger(__name__).warning(f"알 수 없는 필드명: '{name}'")
            target.add(name)

    return target if target else None


def _get_all_group_names():
    """사용 가능한 모든 그룹명을 반환합니다."""
    names = set()
    for groups in FIELD_GROUPS.values():
        names |= set(groups.keys())
    return sorted(names)