import fitz
import io
import logging
import os
import xml.etree.ElementTree as ET
import asyncio
import traceback

logger = logging.getLogger(__name__)

class PDFHandler:
    def __init__(self, file_io_handler):
        self.file_io_handler = file_io_handler

    async def extract_text_and_create_xml(self, pdf_data, use_memory=True):
        try:
            loop = asyncio.get_running_loop()
            
            if use_memory:
                doc = await loop.run_in_executor(None, lambda: fitz.open(stream=pdf_data, filetype="pdf"))
            else:
                doc = await loop.run_in_executor(None, lambda: fitz.open(pdf_data))  # pdf_data는 파일 경로

            root = ET.Element("document")

            for page_num, page in enumerate(doc):
                logger.info(f"Extracting text from page {page_num + 1}")
                page_element = ET.SubElement(root, "page", number=str(page_num + 1))

                page_width, page_height = page.rect.width, page.rect.height
                page_element.set("width", f"{page_width:.2f}")
                page_element.set("height", f"{page_height:.2f}")

                blocks = await loop.run_in_executor(None, lambda: page.get_text("dict")["blocks"])
                for block in blocks:
                    if block["type"] == 0:  # Text block
                        for line in block["lines"]:
                            for span in line["spans"]:
                                text_element = ET.SubElement(page_element, "text")
                                text_element.text = span["text"]
                                bbox = span["bbox"]
                                text_element.set("x0", f"{bbox[0]:.2f}")
                                text_element.set("y0", f"{bbox[1]:.2f}")
                                text_element.set("x1", f"{bbox[2]:.2f}")
                                text_element.set("y1", f"{bbox[3]:.2f}")
                                text_element.set("font", span["font"])
                                text_element.set("size", f"{span['size']:.2f}")
                                text_element.set("source", "fitz")

            xml_content = ET.tostring(root, encoding="unicode")
            doc.close()
            return xml_content
        except Exception as e:
            logger.error(f"Error in extract_text_and_create_xml: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise

    async def remove_text(self, pdf_data, output_path, use_memory=True):
        try:
            loop = asyncio.get_running_loop()
            
            if use_memory:
                doc = await loop.run_in_executor(None, lambda: fitz.open(stream=pdf_data, filetype="pdf"))
            else:
                doc = await loop.run_in_executor(None, lambda: fitz.open(pdf_data))  # pdf_data는 파일 경로
            
            text_removed = False

            for page_num, page in enumerate(doc):
                logger.info(f"Removing text from page {page_num + 1}")

                original_rotation = page.rotation
                original_rect = page.rect

                extraction_methods = ["words", "blocks", "text", "rawdict", "xhtml", "dict", "json"]
                for method in extraction_methods:
                    try:
                        text_instances = await loop.run_in_executor(None, lambda: page.get_text(method))
                        if method in ["words", "blocks", "dict"]:
                            if isinstance(text_instances, list):
                                for inst in text_instances:
                                    if isinstance(inst, dict) and 'bbox' in inst:
                                        rect = fitz.Rect(inst['bbox'])
                                        await loop.run_in_executor(None, lambda: page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1)))
                                    elif isinstance(inst, (list, tuple)) and len(inst) >= 4:
                                        rect = fitz.Rect(inst[:4])
                                        await loop.run_in_executor(None, lambda: page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1)))
                            elif isinstance(text_instances, dict):
                                for block in text_instances.get('blocks', []):
                                    for line in block.get('lines', []):
                                        for span in line.get('spans', []):
                                            rect = fitz.Rect(span['bbox'])
                                            await loop.run_in_executor(None, lambda: page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1)))
                        elif method in ["text", "xhtml", "json"]:
                            pix = await loop.run_in_executor(None, lambda: page.get_pixmap(matrix=fitz.Matrix(4, 4), alpha=False))
                            await loop.run_in_executor(None, lambda: page.clean_contents())
                            await loop.run_in_executor(None, lambda: page.insert_image(original_rect, pixmap=pix, keep_proportion=True))

                        text_removed = True
                        page.set_rotation(original_rotation)
                        break
                    except Exception as e:
                        logger.warning(f"Error with method '{method}' on page {page_num + 1}: {str(e)}")
                        continue

                if not text_removed:
                    logger.warning(f"Failed to remove text from page {page_num + 1} using all methods")

                paths = await loop.run_in_executor(None, lambda: page.get_drawings())
                for path in paths:
                    if path["type"] != "t":
                        shape = page.new_shape()
                        for item in path["items"]:
                            if item[0] == "l":
                                shape.draw_line(item[1], item[2])
                            elif item[0] == "c":
                                shape.draw_bezier(item[1], item[2], item[3], item[4])
                            elif item[0] == "m":
                                shape.move_to(item[1])
                        shape.finish(fill=path.get("fill"), color=path.get("color"))
                        shape.commit()

            if not text_removed:
                logger.warning("Failed to remove text from PDF using all methods. Returning original PDF data.")
                return pdf_data if use_memory else output_path

            if use_memory:
                output_buffer = io.BytesIO()
                await loop.run_in_executor(None, lambda: doc.save(output_buffer, garbage=4, deflate=True, clean=True, linear=True))
                doc.close()
                output_buffer.seek(0)
                return output_buffer.getvalue()
            else:
                await loop.run_in_executor(None, lambda: doc.save(output_path, garbage=4, deflate=True, clean=True, linear=True))
                doc.close()
                return output_path

        except Exception as e:
            logger.error(f"Unexpected error in remove_text: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            return pdf_data if use_memory else output_path

    async def convert_pdf_to_images(self, pdf_data):
        try:
            loop = asyncio.get_running_loop()
            
            if isinstance(pdf_data, bytes):
                doc = await loop.run_in_executor(None, lambda: fitz.open(stream=pdf_data, filetype="pdf"))
            else:
                doc = await loop.run_in_executor(None, lambda: fitz.open(pdf_data))  # pdf_data는 파일 경로
            images = []
            for page in doc:
                pix = await loop.run_in_executor(None, lambda: page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False))
                img_data = await loop.run_in_executor(None, lambda: pix.tobytes("png"))
                images.append(img_data)
            doc.close()
            return images
        except Exception as e:
            logger.error(f"Error converting PDF to images: {str(e)}")
            error_detail = traceback.format_exc()
            logger.error(f"오류 상세 정보: {error_detail}")
            raise