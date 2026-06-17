import boto3
import logging
import xml.etree.ElementTree as ET
import fitz
from PIL import Image
import io
import asyncio
import aiofiles
import traceback

logger = logging.getLogger(__name__)

class OCRHandler:
    def __init__(self, aws_config, pdf_handler, file_io_handler, google_vision_config=None):
        self.textract = boto3.client('textract', **aws_config)
        self.pdf_handler = pdf_handler
        self.file_io_handler = file_io_handler

        # Google Cloud Vision 클라이언트 (설정이 있을 때만 초기화)
        self.vision_client = None
        if google_vision_config and google_vision_config.get('enabled'):
            try:
                from google.cloud import vision
                credentials_path = google_vision_config.get('credentials_path')
                if credentials_path:
                    import os
                    os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = credentials_path
                self.vision_client = vision.ImageAnnotatorClient()
                logger.info("Google Cloud Vision 클라이언트 초기화 완료")
            except ImportError:
                logger.warning("google-cloud-vision 패키지가 설치되지 않았습니다. Vision OCR을 사용할 수 없습니다.")
            except Exception as e:
                logger.warning(f"Google Cloud Vision 클라이언트 초기화 실패: {e}")

    async def process_document_with_textract(self, file_data, file_type, use_memory=True):
        logger.info(f"Starting process_document_with_textract function for {file_type}")

        try:
            loop = asyncio.get_running_loop()

            if file_type == 'pdf':
                if use_memory:
                    doc = await loop.run_in_executor(None, lambda: fitz.open(stream=file_data, filetype="pdf"))
                else:
                    doc = await loop.run_in_executor(None, lambda: fitz.open(file_data))  # file_data는 파일 경로
                images = await self.pdf_handler.convert_pdf_to_images(file_data)
            elif file_type == 'image':
                if use_memory:
                    images = [file_data]
                    img = await loop.run_in_executor(None, lambda: Image.open(io.BytesIO(file_data)))
                else:
                    async with aiofiles.open(file_data, 'rb') as f:
                        images = [f.read()]
                    img = await loop.run_in_executor(None, lambda: Image.open(file_data))
                width, height = img.size
                doc = [{'width': width, 'height': height}]
            else:
                raise ValueError(f"Unsupported file type: {file_type}")

            root = ET.Element("Document")

            for page_num, img_data in enumerate(images):
                logger.info(f"Processing page/image {page_num + 1}")

                if file_type == 'pdf':
                    page = doc[page_num]
                    page_width, page_height = page.rect.width, page.rect.height
                else:
                    page_width, page_height = doc[0]['width'], doc[0]['height']

                try:
                    response = await loop.run_in_executor(None, lambda: self.textract.detect_document_text(Document={'Bytes': img_data}))
                    logger.info("Successfully received response from Textract")
                except Exception as e:
                    logger.error(f"Error calling Textract: {str(e)}")
                    raise

                page_element = ET.SubElement(root, "page", number=str(page_num + 1))
                page_element.set("width", f"{page_width:.2f}")
                page_element.set("height", f"{page_height:.2f}")

                for item in response.get("Blocks", []):
                    if item["BlockType"] == "LINE":
                        line = ET.SubElement(page_element, "text")
                        line.text = item["Text"]
                        bbox = item["Geometry"]["BoundingBox"]
                        line.set("x0", f"{bbox['Left'] * page_width:.2f}")
                        line.set("y0", f"{bbox['Top'] * page_height:.2f}")
                        line.set("x1", f"{(bbox['Left'] + bbox['Width']) * page_width:.2f}")
                        line.set("y1", f"{(bbox['Top'] + bbox['Height']) * page_height:.2f}")
                        line.set("font", "unknown")
                        line.set("size", "8.00")
                        line.set("source", "ocr")

            if file_type == 'pdf':
                doc.close()

            logger.info(f"Finished processing {file_type} with Textract")
            return ET.tostring(root, encoding="unicode")
        except Exception as e:
            logger.error(f"Error in OCR processing: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

    async def process_document_with_vision(self, file_data, file_type, use_memory=True):
        """
        Google Cloud Vision API로 OCR을 수행합니다.
        Textract 메서드와 동일한 XML 포맷을 출력합니다.
        """
        logger.info(f"Starting process_document_with_vision function for {file_type}")

        if not self.vision_client:
            raise RuntimeError("Google Cloud Vision 클라이언트가 초기화되지 않았습니다.")

        from google.cloud import vision

        try:
            loop = asyncio.get_running_loop()

            if file_type == 'pdf':
                if use_memory:
                    doc = await loop.run_in_executor(None, lambda: fitz.open(stream=file_data, filetype="pdf"))
                else:
                    doc = await loop.run_in_executor(None, lambda: fitz.open(file_data))
                images = await self.pdf_handler.convert_pdf_to_images(file_data)
            elif file_type == 'image':
                if use_memory:
                    images = [file_data]
                    img = await loop.run_in_executor(None, lambda: Image.open(io.BytesIO(file_data)))
                else:
                    async with aiofiles.open(file_data, 'rb') as f:
                        img_bytes = await f.read()
                    images = [img_bytes]
                    img = await loop.run_in_executor(None, lambda: Image.open(file_data))
                width, height = img.size
                doc = [{'width': width, 'height': height}]
            else:
                raise ValueError(f"Unsupported file type: {file_type}")

            root = ET.Element("Document")

            for page_num, img_data in enumerate(images):
                logger.info(f"[Vision] Processing page/image {page_num + 1}")

                # 페이지 크기 (PDF 원본 좌표계)
                if file_type == 'pdf':
                    page = doc[page_num]
                    page_width, page_height = page.rect.width, page.rect.height
                else:
                    page_width, page_height = doc[0]['width'], doc[0]['height']

                # 실제 이미지 크기 (Vision API는 픽셀 좌표 반환)
                pil_img = await loop.run_in_executor(None, lambda: Image.open(io.BytesIO(img_data)))
                img_width, img_height = pil_img.size

                # Vision API 호출
                try:
                    vision_image = vision.Image(content=img_data)
                    # 한국어 힌트를 포함한 이미지 컨텍스트
                    image_context = vision.ImageContext(
                        language_hints=["ko", "en", "ja", "zh"]
                    )
                    response = await loop.run_in_executor(
                        None,
                        lambda: self.vision_client.document_text_detection(
                            image=vision_image,
                            image_context=image_context
                        )
                    )
                    logger.info("[Vision] Successfully received response from Google Cloud Vision")
                except Exception as e:
                    logger.error(f"[Vision] Error calling Google Cloud Vision: {str(e)}")
                    raise

                # 에러 체크
                if response.error.message:
                    raise RuntimeError(f"Vision API 오류: {response.error.message}")

                page_element = ET.SubElement(root, "page", number=str(page_num + 1))
                page_element.set("width", f"{page_width:.2f}")
                page_element.set("height", f"{page_height:.2f}")

                # full_text_annotation에서 paragraph 단위로 텍스트 추출
                if response.full_text_annotation:
                    for page_annot in response.full_text_annotation.pages:
                        for block in page_annot.blocks:
                            for paragraph in block.paragraphs:
                                # paragraph의 word들을 합쳐서 텍스트 구성
                                para_text = ""
                                for word in paragraph.words:
                                    word_text = "".join(
                                        symbol.text for symbol in word.symbols
                                    )
                                    if para_text:
                                        para_text += " "
                                    para_text += word_text

                                if not para_text.strip():
                                    continue

                                # bounding box 좌표 변환 (픽셀 → 페이지 좌표)
                                vertices = paragraph.bounding_box.vertices
                                x_coords = [v.x for v in vertices]
                                y_coords = [v.y for v in vertices]

                                # 픽셀 좌표를 페이지 좌표로 변환
                                x0 = min(x_coords) * page_width / img_width
                                y0 = min(y_coords) * page_height / img_height
                                x1 = max(x_coords) * page_width / img_width
                                y1 = max(y_coords) * page_height / img_height

                                line = ET.SubElement(page_element, "text")
                                line.text = para_text
                                line.set("x0", f"{x0:.2f}")
                                line.set("y0", f"{y0:.2f}")
                                line.set("x1", f"{x1:.2f}")
                                line.set("y1", f"{y1:.2f}")
                                line.set("font", "unknown")
                                line.set("size", "8.00")
                                line.set("source", "ocr")

            if file_type == 'pdf':
                doc.close()

            logger.info(f"[Vision] Finished processing {file_type} with Google Cloud Vision")
            return ET.tostring(root, encoding="unicode")

        except Exception as e:
            logger.error(f"[Vision] Error in Vision OCR processing: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

    async def probe_textract_confidence(self, first_page_image: bytes) -> float:
        """
        Textract로 첫 페이지만 OCR하여 평균 신뢰도를 반환합니다.
        스캔 PDF나 이미지 파일에서 언어 판별이 불가능할 때 사용합니다.

        Returns:
            평균 신뢰도 (0.0 ~ 100.0). 실패 시 100.0 반환 (Textract 사용 유도)
        """
        try:
            loop = asyncio.get_running_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.textract.detect_document_text(Document={'Bytes': first_page_image})
            )
            confidences = [
                block["Confidence"]
                for block in response.get("Blocks", [])
                if block["BlockType"] == "LINE"
            ]
            if not confidences:
                logger.info("Textract probe: LINE 블록 없음 (텍스트 미감지)")
                return 0.0

            avg_confidence = sum(confidences) / len(confidences)
            logger.info(f"Textract probe: 평균 신뢰도 {avg_confidence:.1f}% ({len(confidences)}개 LINE)")
            return avg_confidence

        except Exception as e:
            logger.warning(f"Textract probe 실패: {e}. Textract로 폴백합니다.")
            return 100.0  # 실패 시 보수적으로 Textract 사용
