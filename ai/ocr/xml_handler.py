import xml.etree.ElementTree as ET
import io
import logging
import os

logger = logging.getLogger(__name__)

class XMLHandler:
    def __init__(self, file_io_handler):
        self.file_io_handler = file_io_handler

    async def save_xml(self, xml_content, output_path):
        try:
            await self.file_io_handler.save_file(xml_content, output_path, mode='w', encoding='utf-8')
            logger.info(f"XML saved to: {output_path}")
        except Exception as e:
            logger.error(f"Error saving XML: {str(e)}")
            raise

    async def parse_xml(self, file):
        try:
            if file is None:
                return [], None
            
            # file 공백 제거 
            file = await self.sanitize_xml(file)
            
            if isinstance(file, str):
                root = ET.fromstring(file)
            elif isinstance(file, io.IOBase):
                content = file.read()
                root = ET.fromstring(content)
            else:
                content = await self.file_io_handler.read_file(file, 'r')
                root = ET.fromstring(content)

            texts = []
            if root.tag == 'workbook':  # Excel XML 구조인 경우
                for sheet in root.findall('sheet'):
                    sheet_name = sheet.get('name', 'Unknown')
                    for row in sheet.findall('row'):
                        for cell in row.findall('cell'):
                            texts.append({
                                'content': cell.text if cell.text else "",
                                'x0': float(cell.get('x', 0)),
                                'y0': float(cell.get('y', 0)),
                                'x1': float(cell.get('x', 0)) + float(cell.get('width', 0)),
                                'y1': float(cell.get('y', 0)) + float(cell.get('height', 0)),
                                'font': 'default',
                                'size': '11',
                                'page_width': max(float(cell.get('x', 0)) + float(cell.get('width', 0)), texts[-1]['page_width'] if texts else 0),
                                'page_height': max(float(cell.get('y', 0)) + float(cell.get('height', 0)), texts[-1]['page_height'] if texts else 0),
                                'page_number': 1,  # Excel은 단일 페이지로 취급
                                'source': 'excel'
                            })
            else:  # 기존 PDF/이미지 XML 구조인 경우
                for page in root.findall('.//page'):
                    page_number = int(page.get('number', 0))
                    page_width = float(page.get('width', 0))
                    page_height = float(page.get('height', 0))
                    for text in page.findall('.//text'):
                        texts.append({
                            'content': text.text if text.text else "",
                            'x0': float(text.get('x0', 0)),
                            'y0': float(text.get('y0', 0)),
                            'x1': float(text.get('x1', 0)),
                            'y1': float(text.get('y1', 0)),
                            'font': text.get('font', 'unknown'),
                            'size': text.get('size', 'unknown'),
                            'page_width': page_width,
                            'page_height': page_height,
                            'page_number': page_number,
                            'source': text.get('source', 'unknown')
                        })
            
            return texts, root
        

        except ET.ParseError as e:
            logger.error(f"XML 파싱 오류: {str(e)}")            
            raise
    
    async def sanitize_xml(self, xml_string):
        # 제어 문자 제거
        import re
        xml_string = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', xml_string)
        
        xml_string = xml_string.strip()
        
        return xml_string

    async def merge_xmls_async(self, original_xml, ocr_xml, memory_use=True):
        try:
            if original_xml is None:
                merged_xml = ocr_xml
            else:
                original_root = ET.fromstring(original_xml)
                ocr_root = ET.fromstring(ocr_xml)

                for ocr_page in ocr_root.findall('.//page'):
                    page_number = ocr_page.get('number')
                    original_page = original_root.find(f".//page[@number='{page_number}']")
                    
                    if original_page is not None:
                        for ocr_text in ocr_page.findall('.//text'):
                            original_page.append(ocr_text)
                    else:
                        original_root.append(ocr_page)

                merged_xml = ET.tostring(original_root, encoding='unicode')

            extracted_text = await self.extract_text_from_xml(merged_xml)
            
            return merged_xml, extracted_text
        except Exception as e:
            logger.error(f"Error merging XMLs: {str(e)}")
            raise

    async def extract_text_from_xml(self, xml_content):
        root = ET.fromstring(xml_content)
        text_elements = root.findall('.//text')
        return ' '.join(elem.text for elem in text_elements if elem.text)

    async def merge_xmls(self, file1, file2, output_dir, original_filename, use_memory=True):
        logger.info("XML 파일 병합 중...")
        try:
            texts1, root1 = await self.parse_xml(file1)
            texts2, root2 = await self.parse_xml(file2)
            logger.info(f"원본문서 추출가능 텍스트 수: {len(texts1)}")
            logger.info(f"추출가능 텍스트 마스킹 후 OCR 결과 텍스트 수: {len(texts2)}")

            merged_texts = texts1 + texts2
            merged_texts.sort(key=lambda t: (t['page_number'], t['y0'], t['x0']))

            merged_root = ET.Element('document')
            
            if (root1 and root1.tag == 'workbook') or (root2 and root2.tag == 'workbook'):
                # Excel 데이터가 포함된 경우
                sheet_elem = ET.SubElement(merged_root, 'sheet', name="MergedSheet")
                for text in merged_texts:
                    cell_elem = ET.SubElement(sheet_elem, 'cell',
                                              x=f"{text['x0']:.2f}",
                                              y=f"{text['y0']:.2f}",
                                              width=f"{text['x1'] - text['x0']:.2f}",
                                              height=f"{text['y1'] - text['y0']:.2f}")
                    cell_elem.text = text['content']
            else:
                # PDF/이미지 데이터만 있는 경우
                pages = {}
                for text in merged_texts:
                    page_number = text['page_number']
                    if page_number not in pages:
                        page = ET.SubElement(merged_root, 'page', {
                            'number': str(page_number),
                            'width': str(text['page_width']),
                            'height': str(text['page_height'])
                        })
                        pages[page_number] = page
                    else:
                        page = pages[page_number]

                    text_elem = ET.SubElement(page, 'text', {
                        'x0': f"{text['x0']:.2f}",
                        'y0': f"{text['y0']:.2f}",
                        'x1': f"{text['x1']:.2f}",
                        'y1': f"{text['y1']:.2f}",
                        'font': text['font'],
                        'size': text['size'],
                        'source': text['source']
                    })
                    text_elem.text = text['content']

            merged_xml_content = ET.tostring(merged_root, encoding='unicode')
            extracted_text = ' '.join(text['content'] for text in merged_texts)
            
            if use_memory:
                logger.info("병합된 XML 콘텐츠를 메모리에 유지")
                return merged_xml_content, extracted_text
            else:
                base_name = os.path.splitext(os.path.basename(original_filename))[0]
                new_filename = f"{base_name}_merged.xml"
                output_file = os.path.join(output_dir, new_filename)
                os.makedirs(output_dir, exist_ok=True)
                
                await self.file_io_handler.save_file(merged_xml_content, output_file, 'w', encoding='utf-8')
                
                logger.info(f"병합 및 정렬된 XML을 {output_file}에 저장")
                return output_file, extracted_text

        except Exception as e:
            logger.error(f"XML 병합 중 오류 발생: {str(e)}")
            raise