import json
import logging
import re
import io
import os
# LLM SDK들은 지연 import(provider 생성자/메서드 안에서) — 미설치 프로바이더가 있어도
# 모듈 전체가 깨지지 않게 한다. (POC는 보유 키 프로바이더만 구성)
from ..config import SYSTEM_PROMPT_CLASSIFIER, EXPECTED_KEYS, SYSTEM_PROMPTS
import asyncio
import aiofiles
from concurrent.futures import ThreadPoolExecutor
import traceback
import random
import requests


logger = logging.getLogger(__name__)

class UnknownDocumentTypeError(Exception):
    pass

class LLMHandler:
    def __init__(self, claude_llm=None, openai_llm=None, groq_llm=None, gemini_llm=None, openrouter_llm=None):
        self.claude_llm = claude_llm
        self.openai_llm = openai_llm
        self.groq_llm = groq_llm
        self.gemini_llm = gemini_llm
        self.openrouter_llm = openrouter_llm

        # 폴백 순서(원본과 동일): Gemini → OpenAI → Claude → Groq → OpenRouter.
        # 키가 없어 None 으로 들어온 프로바이더는 자동으로 건너뛴다(POC는 보유 키만 구성).
        self.providers = [
            (name, p) for name, p in [
                ("Gemini", gemini_llm),
                ("OpenAI", openai_llm),
                ("Claude", claude_llm),
                ("Groq", groq_llm),
                ("OpenRouter", openrouter_llm),
            ] if p is not None
        ]
        if not self.providers:
            logger.warning("구성된 LLM provider가 없습니다. 추출/분류가 동작하지 않습니다.")
        
    async def get_system_prompt(self, document_type):
        if document_type in ["CI", "PL"]:
            document_type = "CIPL"
        return SYSTEM_PROMPTS.get(document_type, SYSTEM_PROMPTS.get("default", ""))

    async def determine_doc_type_by_text(self, xml_content):
        document_types = {
            "PL": ["Packing List"],
            "CI": ["Commercial Invoice"],
            "BL": ["Bill of Lading"],
            "AWB": ["Air Waybill"],
            "DN": ["Debit Note"],
            "CO": ["Certificate of Origin"],
            "BC": ["사업자등록증"],
            "PO": ["Purchase Order", "발주서"],  # 발주서 — 고정 스키마 없음 → GENERAL 추출로 라우팅(동일섹션 tie 시 무역서류 우선)
        }
        
        lower_content = xml_content.lower()
        
        # 문서를 5개의 섹션으로 나눕니다
        sections = 5
        section_length = len(lower_content) // sections
        
        # 각 문서 유형별로 가장 앞쪽에서 발견된 섹션을 저장합니다
        type_sections = {}
        
        for doc_type, keywords in document_types.items():
            for keyword in keywords:
                keyword_lower = keyword.lower()
                index = lower_content.find(keyword_lower)
                if index != -1:
                    # 키워드가 발견된 섹션을 계산합니다
                    section = index // section_length
                    # 해당 문서 유형에 대해 가장 앞쪽 섹션을 저장합니다
                    if doc_type not in type_sections or section < type_sections[doc_type]:
                        type_sections[doc_type] = section
        
        if type_sections:
            # 가장 앞쪽 섹션에서 발견된 문서 유형을 선택합니다
            selected_type = min(type_sections, key=type_sections.get)
            logger.info(f"Document type determined by keyword: {selected_type} (Found in section {type_sections[selected_type]+1})")
            return selected_type
        else:
            logger.info("Document type could not be determined by keywords")
            return None

    async def determine_doc_type(self, xml_content, text):
        # XML 내용 읽기
        if isinstance(xml_content, str) and xml_content.endswith('.xml'):
            # xml_content가 파일 경로인 경우
            async with aiofiles.open(xml_content, 'r', encoding='utf-8') as file:
                xml_text = await file.read()
        else:
            # xml_content가 이미 XML 문자열인 경우
            xml_text = xml_content

        # 먼저 키워드 기반 분류 시도
        doc_type = await self.determine_doc_type_by_text(xml_text)
        
        if doc_type:
            return doc_type
        
        # 키워드로 분류되지 않았다면 LLM 기반 분류 시도
        logger.info("Using LLM for document classification (Gemini)")
        user_prompt = f"Determine the document type for the following text:\n\n{text[:1000]}"

        result, input_tokens, output_tokens = await self.gemini_llm.generate_response(SYSTEM_PROMPT_CLASSIFIER, user_prompt, max_tokens=50, thinking_budget="minimal")
        logger.info(f"Tokens used - Input: {input_tokens}, Output: {output_tokens}")

        # JSON 구조화 응답 파싱
        valid_types = ["BL", "AWB", "CI", "PL", "DN", "CO", "BC"]
        try:
            parsed = json.loads(result.strip())
            doc_type = parsed.get("document_type", "").strip().upper()
        except (json.JSONDecodeError, AttributeError):
            logger.warning(f"LLM classification JSON parsing failed, raw response: {result}")
            doc_type = result.strip().upper()

        logger.info(f"Document type determined by LLM: {doc_type}")

        if doc_type in valid_types:
            return doc_type
        else:
            # POC 정책: 분류 불가/비타겟 문서는 거부하지 않고 GENERAL 로 라우팅한다.
            logger.info(f"문서타입 판별 불가(LLM: {result}). GENERAL 로 처리합니다.")
            return "GENERAL"

    async def process_with_llm(self, llm, user_input, system_prompt, document_type, max_tokens, valid_keys=None):
        try:
            model_name = getattr(llm, 'model_name', 'Unknown Model')
            logger.info(f"🤖 사용 모델: {model_name}")

            response, input_tokens, output_tokens = await llm.generate_response(system_prompt, user_input, max_tokens)

            # 응답이 None인 경우 (모든 API 키가 실패한 경우)
            if response is None:
                return None, None, 0, 0, model_name

            extracted_info = await self.extract_json_from_response(response, document_type, valid_keys=valid_keys)
            return response, extracted_info, input_tokens, output_tokens, model_name
        except Exception as e:
            logger.error(f"Error in {llm.__class__.__name__} processing: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            return None, None, 0, 0, getattr(llm, 'model_name', 'Unknown Model')

    async def process_with_multiple_llms(self, user_input, system_prompt, output_json_path, document_type,
                                         use_memory=True, max_tokens=8192, valid_keys=None, attempts_per_provider=2):
        """구성된 provider 들을 폴백 순서로 시도. 성공 시
        (extracted_info, input_tokens, output_tokens, result, model_name) 반환.
        valid_keys=None 이면 GENERAL(스키마 비고정) 추출."""
        for name, llm in self.providers:
            for attempt in range(attempts_per_provider):
                logger.info(f"Attempting {name}, round {attempt + 1}/{attempts_per_provider}")
                response, extracted_info, input_tokens, output_tokens, model_name = await self.process_with_llm(
                    llm, user_input, system_prompt, document_type, max_tokens, valid_keys=valid_keys
                )
                if response is None:
                    logger.warning(f"{name} round {attempt + 1} failed")
                    continue
                if extracted_info:
                    logger.info(f"Successful extraction with {name} on round {attempt + 1}")
                    result = await self.save_response(
                        response, extracted_info, None if use_memory else output_json_path, name, use_memory
                    )
                    return extracted_info, input_tokens, output_tokens, result, model_name
                else:
                    logger.warning(f"{name} round {attempt + 1} returned response but extraction failed")

        logger.error("All LLM attempts failed")
        return None, 0, 0, None, None

    def _extract_first_json_object(self, text):
        """Brace counting으로 첫 번째 완전한 JSON 객체만 추출합니다.
        
        LLM이 두 개 이상의 JSON 객체를 연속 반환했을 때 (Extra data 에러 원인)
        첫 번째 완전한 {...} 블록만 안전하게 추출합니다.
        """
        start = text.find('{')
        if start == -1:
            return None
        
        depth = 0
        in_string = False
        escape_next = False
        
        for i in range(start, len(text)):
            ch = text[i]
            
            if escape_next:
                escape_next = False
                continue
            
            if ch == '\\' and in_string:
                escape_next = True
                continue
            
            if ch == '"' and not escape_next:
                in_string = not in_string
                continue
            
            if in_string:
                continue
            
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
        
        return None  # 완전한 JSON 객체를 찾지 못함

    def _strip_markdown_codeblock(self, text):
        """마크다운 ```json ... ``` 코드블록에서 JSON 본문만 추출합니다."""
        pattern = r'```(?:json)?\s*\n?([\s\S]*?)\n?\s*```'
        match = re.search(pattern, text)
        if match:
            extracted = match.group(1).strip()
            if extracted.startswith('{'):
                logger.info("Extracted JSON from markdown code block.")
                return extracted
        return text

    def _remove_trailing_commas(self, json_str):
        """JSON 문자열에서 trailing comma를 제거합니다."""
        cleaned = re.sub(r',\s*([}\]])', r'\1', json_str)
        return cleaned

    async def extract_json_from_response(self, response, document_type=None, valid_keys=None):
        """응답에서 JSON 추출.

        valid_keys 가 주어지면(FIXED) 해당 키로 필터링 + 누락키 null-fill.
        valid_keys=None 이면(GENERAL) 파싱된 JSON 객체를 그대로 반환(스키마 비고정).
        document_type 이 EXPECTED_KEYS 에 있으면 자동으로 그 키셋을 valid_keys 로 쓴다.
        """
        if document_type in ['CI', 'PL']:
            document_type = 'CIPL'  # Changed to map CI or PL to CIPL

        if valid_keys is None and document_type and document_type in EXPECTED_KEYS:
            valid_keys = set(EXPECTED_KEYS[document_type])
        elif valid_keys is not None:
            valid_keys = set(valid_keys)
        # valid_keys 가 끝까지 None 이면 GENERAL 모드(아래 분기에서 전체 dict 반환)

        extracted_info = {}
        json_str = None # 추출된 JSON 문자열 저장 변수
        json_response = None # 파싱된 JSON 객체 저장 변수

        # DEBUG: LLM 응답 원문 기록 (파일 로그에만 저장됨)
        logger.debug(f"[LLM_RAW_RESPONSE] document_type={document_type}, response length={len(response) if response else 0}")
        logger.debug(f"[LLM_RAW_RESPONSE_CONTENT_START]\n{response}\n[LLM_RAW_RESPONSE_CONTENT_END]")

        # 0. 마크다운 코드블록 제거 (GLM-5 등 reasoning 모델 대응)
        response = self._strip_markdown_codeblock(response)

        try:
            # 1. 정규식을 사용하여 JSON 블록 찾기 (기존 방식)
            json_match = re.search(r'\{[\s\S]*\}', response)
            if json_match:
                potential_json_str = json_match.group()
                try:
                    # 1.1. 찾은 블록 파싱 시도
                    json_response = json.loads(potential_json_str)
                    json_str = potential_json_str # 성공 시 저장
                    logger.debug("Successfully parsed JSON using regex.")
                except json.JSONDecodeError as e1:
                    logger.warning(f"Regex JSON parsing failed: {e1}. Trying trailing comma removal.")
                    # 1.1b. trailing comma 제거 후 재시도
                    try:
                        cleaned = self._remove_trailing_commas(potential_json_str)
                        json_response = json.loads(cleaned)
                        json_str = cleaned
                        logger.info("Successfully parsed JSON after removing trailing commas.")
                    except json.JSONDecodeError:
                        logger.warning("Trailing comma removal didn't help. Attempting stricter extraction.")
                        # 1.2. Regex 실패 시, 첫 '{'와 마지막 '}' 사이 추출 시도
                        try:
                            start_index = response.find('{')
                            end_index = response.rfind('}')
                            if start_index != -1 and end_index != -1 and start_index < end_index:
                                stricter_json_str = response[start_index : end_index + 1]
                                json_response = json.loads(stricter_json_str)
                                json_str = stricter_json_str
                                logger.debug("Successfully parsed JSON using boundary markers.")
                            else:
                                logger.warning("Could not find valid JSON boundary markers '{' and '}'.")
                        except json.JSONDecodeError as e2:
                            logger.warning(f"Stricter JSON parsing failed: {e2}. Attempting brace-counting extraction.")
                            # 1.3. Brace counting으로 첫 번째 완전한 JSON 객체만 추출 시도
                            try:
                                first_json_str = self._extract_first_json_object(response)
                                if first_json_str:
                                    json_response = json.loads(first_json_str)
                                    json_str = first_json_str
                                    logger.info("Successfully parsed JSON using brace-counting (first complete object).")
                                else:
                                    logger.warning("Brace-counting could not find a complete JSON object.")
                            except json.JSONDecodeError as e3:
                                logger.warning(f"Brace-counting JSON parsing also failed: {e3}. Falling back to line-by-line parsing.")
            else:
                logger.warning("No JSON-like structure found using regex.")
                # json_response remains None

            # 성공적으로 파싱된 JSON 데이터 처리
            if json_str and json_response:
                # GENERAL 모드(스키마 비고정): 파싱된 객체를 그대로 반환
                if valid_keys is None:
                    if isinstance(json_response, dict):
                        logger.info("Successfully extracted information (GENERAL schema, no key filtering).")
                        return json_response
                    logger.warning("GENERAL 추출 결과가 dict 가 아님 → 추출 실패 처리.")
                    return None

                # _confidence / _evidence 캡처 (valid_keys 필터링 전)
                confidence_data = None
                if isinstance(json_response.get("_confidence"), dict):
                    confidence_data = json_response["_confidence"]
                    logger.info(f"Confidence scores captured for {len(confidence_data)} fields")
                evidence_data = json_response["_evidence"] if isinstance(json_response.get("_evidence"), dict) else None
                source_data = json_response["_source"] if isinstance(json_response.get("_source"), dict) else None

                for key, value in json_response.items():
                    if key in valid_keys:
                        if isinstance(value, str):
                            extracted_info[key] = value.strip()
                        elif isinstance(value, list):
                            # 리스트 내 문자열 요소만 strip 적용
                            extracted_info[key] = [
                                v.strip() if isinstance(v, str) else v for v in value
                            ]
                        else:
                            extracted_info[key] = value

                # 유효 키 중 누락된 키 처리
                for key in valid_keys:
                    if key not in extracted_info:
                        extracted_info[key] = None

                # confidence / evidence 첨부
                if confidence_data:
                    extracted_info["_confidence"] = confidence_data
                if evidence_data:
                    extracted_info["_evidence"] = evidence_data
                if source_data:
                    extracted_info["_source"] = source_data

                logger.info("Successfully extracted information using JSON parsing.")
                return extracted_info

            # JSON 파싱이 성공하지 못했거나 적용되지 않은 경우 라인별 파싱 진행
            logger.warning("JSON parsing failed or not applicable, falling back to line-by-line parsing")
            # 여기서 json_response는 None 상태이므로 아래의 라인별 파싱 로직으로 넘어감

        except Exception as e:
            # JSON 처리 중 예기치 않은 오류 발생 시 처리
            logger.error(f"Unexpected error during JSON extraction attempt: {e}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            json_response = None # 실패로 처리하여 라인별 파싱이 실행되도록 함

        # ----- Fallback: Line-by-line parsing (멀티라인 배열 지원) -----
        # 이 부분은 json_response가 None일 때 (JSON 파싱 실패 또는 예외 발생 시) 실행됩니다.
        if json_response is None:
            # GENERAL 모드(valid_keys 없음)는 키 필터링 기반 라인 파싱이 의미 없으므로 실패 처리.
            if valid_keys is None:
                logger.warning("GENERAL 모드 JSON 파싱 실패 → 추출 실패 처리.")
                return None
            logger.info("Attempting line-by-line parsing (with multi-line array support).")
            
            # 멀티라인 배열 누적을 위한 상태 변수
            current_array_key = None  # 현재 누적 중인 배열의 키
            array_buffer = []  # 배열 라인 누적 버퍼
            bracket_depth = 0  # '[' ']' 깊이 추적
            
            for line in response.split('\n'):
                # --- 배열 누적 모드 (이전 라인에서 '['로 시작한 배열이 아직 닫히지 않은 경우) ---
                if current_array_key is not None:
                    array_buffer.append(line)
                    bracket_depth += line.count('[') - line.count(']')
                    
                    if bracket_depth <= 0:
                        # 배열이 닫힘 - 누적된 내용을 합쳐서 파싱 시도
                        full_array_str = '\n'.join(array_buffer)
                        # 앞뒤 공백, 후행 쉼표 정리
                        full_array_str = full_array_str.strip().rstrip(',').strip()
                        
                        try:
                            parsed_list = json.loads(full_array_str)
                            extracted_info[current_array_key] = [
                                v.strip() if isinstance(v, str) else v for v in parsed_list
                            ]
                        except json.JSONDecodeError:
                            # JSON 파싱 실패 시, 대괄호 제거 및 쉼표 기준으로 분리
                            inner = full_array_str.strip('[]')
                            value_list = inner.split(',')
                            extracted_info[current_array_key] = [
                                v.strip().strip('"').strip("'") for v in value_list if v.strip()
                            ]
                        
                        current_array_key = None
                        array_buffer = []
                        bracket_depth = 0
                    continue
                
                # --- 일반 라인 처리 ---
                if ':' not in line:
                    continue
                    
                try:
                    # 콜론을 기준으로 분리하되, 값 부분에 콜론이 포함될 수 있으므로 maxsplit=1 사용
                    key, value = line.split(':', 1)
                    key = key.strip().strip('"').strip() # 양쪽 공백 및 따옴표 제거 강화
                    value = value.strip().strip('"').rstrip(',').strip().rstrip('"') # 양쪽 공백, 따옴표, 쉼표 제거 강화

                    if key in valid_keys:
                        # 한 줄에 배열이 완성된 경우 (예: "key": ["a", "b"])
                        if value.startswith('[') and value.endswith(']'):
                            try:
                                # JSON 리스트로 파싱 시도
                                parsed_list = json.loads(value)
                                extracted_info[key] = [
                                    v.strip() if isinstance(v, str) else v for v in parsed_list
                                ]
                            except json.JSONDecodeError:
                                # 파싱 실패 시, 대괄호 제거 및 쉼표 기준으로 분리
                                value_list = value.strip('[]').split(',')
                                extracted_info[key] = [v.strip().strip('"') for v in value_list if v.strip()]
                        # 멀티라인 배열 시작 (예: "key": [  로 끝나거나 "key": [\n)
                        elif value.startswith('[') and not value.endswith(']'):
                            current_array_key = key
                            array_buffer = [value]
                            bracket_depth = value.count('[') - value.count(']')
                        else:
                            extracted_info[key] = value
                except ValueError:
                    # 콜론이 있지만 분리할 수 없는 라인은 건너뜀
                    logger.debug(f"Skipping line due to split error: {line}")
                    continue
            
            # 혹시 배열이 닫히지 않은 채 끝난 경우 처리
            if current_array_key is not None:
                logger.warning(f"Array for key '{current_array_key}' was not properly closed. Attempting partial parse.")
                full_array_str = '\n'.join(array_buffer).strip().rstrip(',').strip()
                # 닫는 괄호가 없으면 추가
                if not full_array_str.endswith(']'):
                    full_array_str += ']'
                try:
                    parsed_list = json.loads(full_array_str)
                    extracted_info[current_array_key] = [
                        v.strip() if isinstance(v, str) else v for v in parsed_list
                    ]
                except json.JSONDecodeError:
                    inner = full_array_str.strip('[]')
                    value_list = inner.split(',')
                    extracted_info[current_array_key] = [
                        v.strip().strip('"').strip("'") for v in value_list if v.strip()
                    ]

            # 유효 키 중 누락된 키 처리 (라인별 파싱 후에도 필요)
            for key in valid_keys:
                if key not in extracted_info:
                    extracted_info[key] = None

            # 파싱 결과 유효성 검증: 명백히 잘못된 값 감지
            invalid_values = {'[', ']', '{', '}', ''}
            invalid_field_count = 0
            for key, value in extracted_info.items():
                if isinstance(value, str) and value in invalid_values:
                    logger.warning(f"Line-by-line parsing produced invalid value for '{key}': '{value}' → replaced with null")
                    extracted_info[key] = None
                    invalid_field_count += 1

            if invalid_field_count > 0:
                logger.warning(f"Line-by-line parsing had {invalid_field_count} field(s) with invalid values (replaced with null).")

            # 추출된 값이 하나라도 있는지 확인
            if not any(value is not None for value in extracted_info.values()):
                logger.error("Failed to extract any valid information from the response using any method.")
                logger.error(f"[PARSE_FAIL] Response length: {len(response) if response else 0}")
                logger.error(f"[PARSE_FAIL] Full LLM response:\n{response if response else '(empty)'}")
                return None

            logger.warning("_confidence scores not available (line-by-line fallback was used)")
            logger.info("Successfully extracted information using line-by-line parsing fallback.")
            return extracted_info
        else:
            # 이 경우는 발생하지 않아야 하지만, 안정성을 위해 추가
            logger.error("Reached unexpected state after JSON parsing check.")
            return None

    async def save_response(self, response, extracted_info, output_path, llm_name, use_memory=True):
        if use_memory:
            # 메모리 모드: 결과를 딕셔너리로 반환
            memory_output = {
                "extracted_info": extracted_info,
                "llm_response": response,
                "llm_name": llm_name
            }
            logger.info(f"Response and extracted information saved to memory")
            return memory_output
        else:
            # 파일 시스템 모드: 파일로 저장
            output_txt_path = output_path.replace('.json', f'_{llm_name}_response.txt')
            async with aiofiles.open(output_txt_path, 'w', encoding='utf-8') as file:
                await file.write(response)
            logger.info(f"Original LLM response saved to {output_txt_path}")

            async with aiofiles.open(output_path, 'w', encoding='utf-8') as file:
                json.dump(extracted_info, file, ensure_ascii=False, indent=2)
            logger.info(f"Extracted information saved to {output_path}")

            return output_path
class ClaudeLLM:
    def __init__(self, api_keys=None):
        self.api_keys = api_keys
        self.clients = {}
        self._executor = ThreadPoolExecutor(max_workers=4)
        self.model_name = "claude-haiku-4-5"
        
    def _get_client(self, api_key):
        from anthropic import Anthropic
        if api_key not in self.clients:
            self.clients[api_key] = Anthropic(api_key=api_key)
        return self.clients[api_key]
        
    async def generate_response(self, system_prompt, user_prompt, max_tokens, thinking=None): # thinking="thinking" | thinking=None
        shuffled_keys = random.sample(self.api_keys, len(self.api_keys))
        
        # 일반적인 응답을 생성하는 메서드
        for api_key in shuffled_keys:
            try:
                print(f"Claude API key 로드 시도")
                client = self._get_client(api_key)
                
                params = {
                    "model": self.model_name,
                    "max_tokens": max_tokens,
                    "system": [
                        {
                            "type": "text",
                            "text": system_prompt,
                            "cache_control": {
                                "type": "ephemeral"
                            }
                        }
                    ],
                    "messages": [
                        {"role": "user", "content": user_prompt}
                    ]
                }
                
                # thinking 파라미터가 명시적으로 전달되고 None이 아닌 경우에만 추가
                if thinking is not None:
                    params["thinking"] = {
                        "type": "enabled",
                        "budget_tokens": 0
                    }
                
                loop = asyncio.get_running_loop()
                message = await loop.run_in_executor(self._executor, lambda: client.messages.create(**params))
                
                text_content = ""
                for block in message.content:
                    if block.type == "text":
                        print(f"Claude API key 로드 성공")
                        text_content = block.text
                        break
                
                return text_content, message.usage.input_tokens, message.usage.output_tokens
                
            except Exception as e:
                logger.error(f"Error with Claude API key {api_key}...: {str(e)}")
                error_detail = traceback.format_exc()
                # logger.error(f"오류 상세 정보: {error_detail}")
                
                
                # 다음 키로 계속
                continue
        
        # 모든 키가 실패한 경우
        logger.error("All Claude API keys failed")
        return None, 0, 0  # 실패를 나타내는 None 반환

class OpenAILLM:
    def __init__(self, api_keys = None):
        self.api_keys = api_keys
        self.clients = {}
        self._executor = ThreadPoolExecutor(max_workers=4)
        self.model_name = "gpt-4.1"
    
    def _get_client(self, api_key):
        from openai import AsyncOpenAI
        if api_key not in self.clients:
            self.clients[api_key] = AsyncOpenAI(api_key=api_key)
        return self.clients[api_key]

    async def generate_response(self, system_prompt, user_prompt, max_tokens):
        # API 키 리스트를 무작위로 섞기
        shuffled_keys = random.sample(self.api_keys, len(self.api_keys))
        
        # 무작위 순서로 API 키 시도
        for api_key in shuffled_keys:
            try:
                print(f"OpenAI API key 로드 시도")
                client = self._get_client(api_key)
                
                response = await client.chat.completions.create(
                    model=self.model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    response_format={"type": "json_object"}
                    # reasoning_effort="high"
                    # temperature=0.0
                    # max_tokens=max_tokens
                )
                
                print(f"OpenAI API key 로드 성공")

                return response.choices[0].message.content, response.usage.prompt_tokens, response.usage.completion_tokens
                
            except Exception as e:
                logger.error(f"Error with OpenAI API key {api_key}...: {str(e)}")
                error_detail = traceback.format_exc()
                # logger.error(f"오류 상세 정보: {error_detail}")
                
                # 다음 키로 계속
                continue
        
        # 모든 키가 실패한 경우
        logger.error("All OpenAI API keys failed")
        return None, 0, 0  # 실패를 나타내는 None 반환
    
    async def close(self):
        for client in self.clients.values():
            if hasattr(client, 'close') and callable(client.close):
                await client.close()

class GroqLLM:
    def __init__(self, api_key):
        from groq import Groq
        self.model_name = "openai/gpt-oss-120b"
        self._executor = ThreadPoolExecutor(max_workers=4)  # 먼저 설정

        try:
            self.client = Groq(api_key=api_key)
        
        except TypeError as e:
            if "unexpected keyword argument 'proxies'" in str(e):
                # proxies 매개변수 없이 다시 시도
                import httpx
                httpx_client = httpx.Client()
                self.client = Groq(api_key=api_key, http_client=httpx_client)
            else:
                # 다른 TypeError는 그대로 발생시킵니다
                raise

    async def generate_response(self, system_prompt, user_prompt, max_tokens):
        try:
            loop = asyncio.get_running_loop()
            chat_completion = await loop.run_in_executor(
                self._executor,
                lambda: self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt}
                    ],
                    max_tokens=max_tokens
                )
            )
            return chat_completion.choices[0].message.content, chat_completion.usage.prompt_tokens, chat_completion.usage.completion_tokens
        except Exception as e:
            logger.error(f"Error in GroqLLM generate_response: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

class GeminiLLM:
    def __init__(self, api_key, model_name="gemini-3.1-flash-lite"):
        from google import genai
        self.client = genai.Client(api_key=api_key)
        self._executor = ThreadPoolExecutor(max_workers=4)
        self.model_name = model_name
        
    async def generate_response(self, system_prompt, user_prompt, max_tokens, thinking_budget="low"):
        """
        Gemini API를 사용하여 응답 생성
        
        Args:
            system_prompt: 시스템 프롬프트
            user_prompt: 사용자 프롬프트
            max_tokens: 최대 토큰 수
            thinking_budget: 사고 모드 예산 (gemini-2.5-pro의 경우 128이 최소값, None은 비활성화)
        
        Returns:
            tuple: (응답 텍스트, 입력 토큰, 출력 토큰)
        """
        try:
            from google.genai import types
            
            loop = asyncio.get_running_loop()
            messages = system_prompt + "\n" + user_prompt
            
            # GenerateContentConfig 객체 생성
            config_params = {
                'response_mime_type': 'application/json',
                'temperature': 0.0,
                'max_output_tokens': max_tokens
            }
            
            # thinking_config 추가 (값이 제공된 경우)
            if thinking_budget is not None:
                # Gemini 3 모델: thinking_level (문자열: "low", "medium", "high")
                # Gemini 2.5 모델: thinking_budget (정수)
                if isinstance(thinking_budget, str):
                    config_params['thinking_config'] = types.ThinkingConfig(thinking_level=thinking_budget)
                else:
                    config_params['thinking_config'] = types.ThinkingConfig(thinking_budget=thinking_budget)
            
            # GenerateContentConfig 객체 생성
            config = types.GenerateContentConfig(**config_params)
            
            response = await loop.run_in_executor(
                self._executor,
                lambda: self.client.models.generate_content(
                    model=self.model_name,
                    contents=messages,
                    config=config  # GenerateContentConfig 객체 전달
                )
            )
            
            # Gemini API 토큰 사용량 추출 (usage_metadata 사용)
            input_tokens = 0
            output_tokens = 0
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                input_tokens = getattr(response.usage_metadata, 'prompt_token_count', 0) or 0
                output_tokens = getattr(response.usage_metadata, 'candidates_token_count', 0) or 0
            
            return response.text, input_tokens, output_tokens
        except Exception as e:
            logger.error(f"Error in GeminiLLM generate_response: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

class OpenRouterLLM:
    def __init__(self, api_keys=None):
        self.api_keys = api_keys if isinstance(api_keys, list) else [api_keys]
        self._executor = ThreadPoolExecutor(max_workers=4)
        self.base_url = "https://openrouter.ai/api/v1/chat/completions"
        self.model_name = "z-ai/glm-5"

    def _make_request(self, api_key, system_prompt, user_prompt, max_tokens):
        """동기 요청 메서드 (executor에서 실행됨)"""
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "WiseConvey AI Team",
        }

        is_glm5 = "glm-5" in self.model_name

        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.6,
            "max_tokens": max_tokens,
        }

        payload["response_format"] = {"type": "json_object"}
        # if is_glm5: # thinking mode 사용시에만 주석해제
        #     payload["reasoning"] = {"enabled": True, "max_tokens": 16384}
        #     payload["max_tokens"] = max_tokens + 16384
        
        if is_glm5: # thinking mode 미사용시에만 주석해제
            payload["reasoning"] = {"enabled": False}

        response = requests.post(
            self.base_url,
            headers=headers,
            json=payload,
            timeout=180
        )

        if not response.ok:
            logger.error(f"OpenRouter HTTP {response.status_code}: {response.text[:500]}")
            response.raise_for_status()

        raw_text = response.text
        if not raw_text or not raw_text.strip():
            raise ValueError("OpenRouter returned empty response body")

        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as e:
            logger.error(f"OpenRouter response JSON decode failed: {e}")
            logger.error(f"Response body preview (first 500 chars): {raw_text[:500]}")
            logger.error(f"Response body tail (last 200 chars): {raw_text[-200:]}")
            raise

    async def generate_response(self, system_prompt, user_prompt, max_tokens):
        # API 키 리스트를 무작위로 섞기
        shuffled_keys = random.sample(self.api_keys, len(self.api_keys))
        is_glm5 = "glm-5" in self.model_name

        # 무작위 순서로 API 키 시도
        for api_key in shuffled_keys:
            try:
                print(f"OpenRouter API key 로드 시도")
                loop = asyncio.get_running_loop()

                result = await loop.run_in_executor(
                    self._executor,
                    lambda: self._make_request(api_key, system_prompt, user_prompt, max_tokens)
                )

                print(f"OpenRouter API key 로드 성공")

                # DEBUG: API 응답 전체 구조 기록
                logger.debug(f"[OPENROUTER_RAW_API_RESPONSE] keys={list(result.keys())}")
                choices = result.get("choices", [])
                if choices:
                    first_choice = choices[0]
                    logger.debug(f"[OPENROUTER_RAW_API_RESPONSE] choices[0] keys={list(first_choice.keys())}")
                    logger.debug(f"[OPENROUTER_RAW_API_RESPONSE] choices[0].finish_reason={first_choice.get('finish_reason')}")
                    msg = first_choice.get("message", {})
                    logger.debug(f"[OPENROUTER_RAW_API_RESPONSE] message keys={list(msg.keys())}")
                    logger.debug(f"[OPENROUTER_RAW_API_RESPONSE] message.role={msg.get('role')}")
                    content_val = msg.get("content")
                    logger.debug(f"[OPENROUTER_RAW_API_RESPONSE] content type={type(content_val).__name__}, length={len(content_val) if content_val else 0}")
                    logger.debug(f"[OPENROUTER_RAW_API_RESPONSE] content preview (first 500):\n{content_val[:500] if content_val else '(None/empty)'}")
                else:
                    logger.warning(f"[OPENROUTER_RAW_API_RESPONSE] No choices in response! Full response: {json.dumps(result, ensure_ascii=False)[:2000]}")

                # 응답에서 내용과 토큰 사용량 추출
                message = result.get("choices", [{}])[0].get("message", {})
                content = message.get("content", "")

                # glm-5 reasoning 모드: reasoning_details 로깅
                if is_glm5:
                    reasoning_details = message.get("reasoning_details")
                    if reasoning_details:
                        logger.debug(f"[GLM5_REASONING] reasoning_details 수신 (길이: {len(str(reasoning_details))} chars)")
                        logger.debug(f"[GLM5_REASONING] reasoning_details preview:\n{str(reasoning_details)[:1000]}")

                if not content:
                    logger.warning(f"[OPENROUTER] content is empty or None! message keys: {list(message.keys())}")
                    logger.warning(f"[OPENROUTER] Full message object: {json.dumps(message, ensure_ascii=False)[:2000]}")

                usage = result.get("usage", {})
                prompt_tokens = usage.get("prompt_tokens", 0)
                completion_tokens = usage.get("completion_tokens", 0)

                return content, prompt_tokens, completion_tokens

            except Exception as e:
                logger.error(f"Error with OpenRouter API key {api_key}...: {str(e)}")
                error_detail = traceback.format_exc()
                # logger.error(f"오류 상세 정보: {error_detail}")

                # 다음 키로 계속
                continue

        # 모든 키가 실패한 경우
        logger.error("All OpenRouter API keys failed")
        return None, 0, 0  # 실패를 나타내는 None 반환
        