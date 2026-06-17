import io
import os
import json
import logging
import pandas as pd
import xml.etree.ElementTree as ET
import openpyxl
from io import BytesIO
from openpyxl.utils import get_column_letter
import aiofiles
import asyncio
import traceback

logger = logging.getLogger(__name__)

class FileIOHandler:
    async def read_file(self, file_path, mode='rb'):
        try:
            async with aiofiles.open(file_path, mode) as file:
                return await file.read()
        except IOError as e:
            logger.error(f"Error reading file {file_path}: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

    async def save_file(self, content, file_path, mode='w', encoding='utf-8'):
        try:
            if 'b' in mode:
                async with aiofiles.open(file_path, mode) as file:
                    await file.write(content)
            else:
                async with aiofiles.open(file_path, mode, encoding=encoding) as file:
                    await file.write(content)
            logger.info(f"File saved to {file_path}")
        except IOError as e:
            logger.error(f"Error saving file to {file_path}: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

    async def save_excel(self, data, output_path, file_name):
        try: 
            # JSON 형식으로 변환
            json_data = json.dumps(data, ensure_ascii=False, indent=2)

            
            # filename과 response 두 개의 컬럼을 가진 DataFrame 생성
            df = pd.DataFrame({'file_name': [file_name], 'response': [json_data]})
            
            # DataFrame.to_excel은 CPU 바운드 작업이므로 별도 쓰레드에서 실행
            loop = asyncio.get_running_loop()
            
            if isinstance(output_path, io.BytesIO):
                await loop.run_in_executor(None, lambda: df.to_excel(output_path, index=False, engine='openpyxl'))
                output_path.seek(0)
                logger.info("Excel data saved to memory")
                return output_path
            else:
                await loop.run_in_executor(None, lambda: df.to_excel(output_path, index=False, engine='openpyxl'))
                logger.info(f"Excel file saved to: {output_path}")
        except Exception as e:
            logger.error(f"Error saving Excel file: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

    async def get_output_path(self, output_dir, file_name):
        return os.path.join(output_dir, file_name)

    async def create_user_input_for_llm(self, merged_xml_content, output_dir, file_name, use_memory=True):
        try:
            if use_memory:
                # 메모리 모드: merged_xml_content는 XML 문자열
                root = ET.fromstring(merged_xml_content)
            else:
                # 파일 시스템 모드: merged_xml_content는 파일 경로
                # ET.parse는 파일 I/O를 수행하므로 별도 쓰레드에서 실행
                loop = asyncio.get_running_loop()
                tree = await loop.run_in_executor(None, lambda: ET.parse(merged_xml_content))
                root = tree.getroot()

            user_input = io.StringIO()

            # 엑셀 파일의 경우 (workbook 구조)
            if root.tag == 'workbook':
                for sheet in root.findall('sheet'):
                    sheet_name = sheet.get('name', 'Unknown Sheet')
                    user_input.write(f"--- Sheet: {sheet_name} ---\n\n")

                    for cell in sheet.findall('.//cell'):
                        column = cell.get('column', '')
                        row = cell.get('row', '')
                        x = cell.get('x', '0')
                        y = cell.get('y', '0')
                        content = cell.text if cell.text else ""

                        user_input.write(f"x:{x}|y:{y}|cell:{column}{row}\n")
                        user_input.write(f"{content}\n\n")

            # PDF나 이미지 파일의 경우 (page 구조)
            else:
                for page in root.findall('.//page'):
                    page_number = page.get('number', 'unknown')
                    user_input.write(f"--- Page {page_number} ---\n\n")

                    for text in page.findall('.//text'):
                        x0 = text.get('x0', '0')
                        y0 = text.get('y0', '0')
                        size = text.get('size', '0')
                        source = text.get('source', 'unknown')
                        content = text.text if text.text else ""

                        user_input.write(f"x0:{x0}|y0:{y0}|size:{size}|src:{source}\n")
                        user_input.write(f"{content}\n\n")

            user_input.write("\n")

            user_input_str = user_input.getvalue()
            logger.info(f"User input created. Length: {len(user_input_str)} characters")
            
            # # 생성된 사용자 입력 텍스트의 상세 로깅
            # logger.info("=" * 60)
            # logger.info("DETAILED USER INPUT CREATION:")
            # logger.info("=" * 60)
            # logger.info(f"Total user input length: {len(user_input_str)} characters")
            
            # # 첫 500자와 마지막 500자 미리보기
            # if len(user_input_str) > 10:
            #     logger.info("First 500 characters:")
            #     logger.info(user_input_str)
            #     logger.info("...")
            #     logger.info("Last 500 characters:")
            #     logger.info(user_input_str)
            # else:
            #     logger.info("Full user input:")
            #     logger.info(user_input_str)
            # logger.info("=" * 60)
            
            return user_input_str

        except ET.ParseError as e:
            logger.error(f"XML parsing error in create_user_input_for_llm: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            return None

    async def save_user_input(self, user_input, output_dir, file_name):
        user_input_file = os.path.join(output_dir, f"{file_name}_user_input.txt")
        try:
            async with aiofiles.open(user_input_file, 'w', encoding='utf-8') as f:
                await f.write(user_input)
            logger.info(f"User input saved to {user_input_file}")
            return user_input_file
        except IOError as e:
            logger.error(f"Error saving user input to {user_input_file}: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

    async def extract_xlsx_to_xml(self, file_data, use_memory=True):
        try:
            loop = asyncio.get_running_loop()

            # read_only=True: 선언 차원이 부풀려진(예: max_row=1,048,503) 시트의
            # phantom 셀 순회로 인한 무한 행을 방지. (xlsx는 미리보기/박스가 없어
            # 픽셀 좌표가 불필요하므로 셀 텍스트만 추출한다.)
            src = BytesIO(file_data) if use_memory else file_data
            workbook = await loop.run_in_executor(
                None, lambda: openpyxl.load_workbook(filename=src, data_only=True, read_only=True)
            )

            root = ET.Element("workbook")
            MAX_EMPTY_STREAK = 1000  # 데이터 이후 빈 행이 길게 이어지면(부풀려진 차원) 중단

            for sheet_name in workbook.sheetnames:
                sheet = workbook[sheet_name]
                sheet_elem = ET.SubElement(root, 'sheet', name=sheet_name)
                empty_streak = 0
                for row_index, row in enumerate(sheet.iter_rows(), start=1):
                    row_elem = None
                    for cell in row:
                        val = cell.value
                        if val is None or str(val).strip() == "":
                            continue
                        if row_elem is None:
                            row_elem = ET.SubElement(sheet_elem, 'row')
                        cell_elem = ET.SubElement(
                            row_elem, 'cell',
                            column=get_column_letter(cell.column), row=str(row_index),
                        )
                        cell_elem.text = str(val).strip()
                    if row_elem is not None:
                        empty_streak = 0
                    else:
                        empty_streak += 1
                        if empty_streak > MAX_EMPTY_STREAK:
                            break

            xml_content = ET.tostring(root, encoding="unicode")
            workbook.close()

            return xml_content
        except Exception as e:
            logger.error(f"Error in extract_xlsx_to_xml: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise