import logging
import re
import shutil
import os
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatRegion:
    left: int
    top: int
    width: int
    height: int


@dataclass(frozen=True)
class OcrLine:
    text: str
    left: int
    top: int
    confidence: float = 0.0
    author: str = "game"


class OcrError(RuntimeError):
    pass


class ChatReader:
    def read(self) -> list[str]:
        return [line.text for line in self.read_lines()]

    def read_lines(self) -> list[OcrLine]:
        raise NotImplementedError


class WindowsChatReader(ChatReader):
    def __init__(
        self,
        window_title: str,
        region: ChatRegion | None = None,
        language: str = "eng+rus",
        region_height: int = 320,
        region_width_ratio: float = 0.65,
        region_top_ratio: float = 0.0,
        region_height_ratio: float = 0.75,
        min_confidence: float = 38.0,
    ) -> None:
        self.window_title = window_title
        self.region = region
        self.language = language
        self.region_height = region_height
        self.region_width_ratio = region_width_ratio
        self.region_top_ratio = region_top_ratio
        self.region_height_ratio = region_height_ratio
        self.min_confidence = min_confidence

    def capture(self) -> Any:
        if __import__("sys").platform != "win32":
            raise OcrError("Захват окна доступен только на Windows.")
        try:
            import mss
            import win32gui
            from PIL import Image
        except ImportError as exc:
            raise OcrError(f"Не установлена зависимость OCR: {exc.name}") from exc

        hwnd, candidates = _find_window(win32gui, self.window_title)
        logger.info("Sky window candidates: %s", candidates)
        if not hwnd:
            titles = _visible_window_titles(win32gui)
            logger.warning("Окно '%s' не найдено. Видимые окна: %s", self.window_title, titles[:30])
            raise OcrError(f"Окно с заголовком '{self.window_title}' не найдено.")
        client_left, client_top = win32gui.ClientToScreen(hwnd, (0, 0))
        client_right, client_bottom = win32gui.ClientToScreen(hwnd, win32gui.GetClientRect(hwnd)[2:])
        width = max(1, client_right - client_left)
        height = max(1, client_bottom - client_top)
        capture_width = min(width, max(1, int(width * self.region_width_ratio)))
        capture_height = min(
            height,
            max(1, min(self.region_height, int(height * self.region_height_ratio))),
        )
        if self.region_height_ratio >= 1.0:
            capture_height = height
        region = self.region or ChatRegion(
            0,
            min(max(0, height - capture_height), int(height * self.region_top_ratio)),
            capture_width,
            capture_height,
        )
        monitor = {
            "left": client_left + region.left,
            "top": client_top + region.top,
            "width": region.width,
            "height": region.height,
        }
        logger.info("OCR selected hwnd=%s title=%r region=%s language=%s", hwnd, win32gui.GetWindowText(hwnd), monitor, self.language)
        with mss.mss() as screen:
            screenshot = screen.grab(monitor)
            image = Image.frombytes("RGB", screenshot.size, screenshot.rgb)
        return image

    def read(self) -> list[str]:
        try:
            import pytesseract
        except ImportError as exc:
            raise OcrError(f"Не установлена зависимость OCR: {exc.name}") from exc

        if not shutil.which("tesseract"):
            for candidate in (
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ):
                if os.path.exists(candidate):
                    pytesseract.pytesseract.tesseract_cmd = candidate
                    break
        if not shutil.which("tesseract") and not os.path.exists(pytesseract.pytesseract.tesseract_cmd):
            raise OcrError("Tesseract не найден. Установите Tesseract OCR и добавьте его в PATH.")

        image = self.capture()
        try:
            paddle_lines = _try_paddle_ocr(image)
            if paddle_lines is not None:
                logger.info("OCR engine=paddleocr accepted=%s", len(paddle_lines))
                return [OcrLine(text=line, left=0, top=index) for index, line in enumerate(paddle_lines)]
            lines: list[OcrLine] = []
            word_count = 0
            for processed in _prepare_images(image):
                for page_mode in (6, 11):
                    data = pytesseract.image_to_data(
                        processed,
                        lang=self.language,
                        config=f"--oem 3 --psm {page_mode}",
                        output_type=pytesseract.Output.DICT,
                    )
                    word_count += len(data.get("text", []))
                    lines.extend(_lines_from_data(data, self.min_confidence))
        except (pytesseract.TesseractError, FileNotFoundError) as exc:
            raise OcrError(
                f"Tesseract не смог распознать изображение языком '{self.language}'. "
                "Установите Tesseract и языковые данные или задайте SKYCHAT_OCR_LANGUAGE=eng."
            ) from exc
        unique_lines = _merge_ocr_lines(lines, image.width * 2)
        logger.info("OCR engine=tesseract accepted=%s words=%s", len(unique_lines), word_count)
        return unique_lines


def _try_paddle_ocr(image: Any) -> list[str] | None:
    try:
        from paddleocr import PaddleOCR
    except ImportError:
        return None
    try:
        engine = PaddleOCR(
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="PP-OCRv5_mobile_rec",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
        result = engine.predict(image)
        texts: list[str] = []
        for page in result or []:
            if isinstance(page, dict):
                texts.extend(str(value).strip() for value in page.get("rec_texts", []) if str(value).strip())
            else:
                texts.extend(_legacy_paddle_texts(page))
        lines = _normalize_lines("\n".join(texts))
        return lines or None
    except Exception:
        logger.exception("PaddleOCR failed; falling back to Tesseract")
        return None


def _legacy_paddle_texts(page: Any) -> list[str]:
    texts: list[str] = []
    for item in page or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            value = item[1]
            if isinstance(value, (list, tuple)) and value and float(value[1]) >= 0.4:
                texts.append(str(value[0]))
    return texts


def _find_window(win32gui, title_fragment: str) -> tuple[int, list[str]]:
    matches: list[tuple[int, str, int]] = []

    def callback(hwnd: int, _: object) -> None:
        if win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd):
            title = win32gui.GetWindowText(hwnd).strip()
            lowered = title.casefold()
            if title_fragment.casefold() in lowered and not any(
                excluded in lowered for excluded in ("skychat", "chrome", "edge", "firefox", "opera")
            ):
                rect = win32gui.GetClientRect(hwnd)
                area = max(0, rect[2]) * max(0, rect[3])
                matches.append((hwnd, title, area))

    win32gui.EnumWindows(callback, None)
    matches.sort(key=lambda item: _window_score(item[1], item[2], title_fragment), reverse=True)
    return (matches[0][0] if matches else 0, [f"{hwnd}:{title} ({area}px)" for hwnd, title, area in matches])


def _window_score(title: str, area: int, requested: str) -> int:
    score = area
    lowered = title.casefold()
    if lowered == requested.casefold():
        score -= area // 2
    if "children of the light" in lowered:
        score += 10_000_000
    return score


def _visible_window_titles(win32gui) -> list[str]:
    titles: list[str] = []

    def callback(hwnd: int, _: object) -> None:
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd).strip()
            if title:
                titles.append(title)

    win32gui.EnumWindows(callback, None)
    return titles


def _normalize_lines(text: str) -> list[str]:
    return [line for line in (re.sub(r"\s+", " ", raw).strip() for raw in text.splitlines()) if line]


def _prepare_image(image: Any) -> Any:
    from PIL import ImageEnhance, ImageFilter, ImageOps

    image = image.resize((image.width * 2, image.height * 2))
    grayscale = ImageOps.grayscale(image)
    grayscale = ImageEnhance.Contrast(grayscale).enhance(2.2)
    grayscale = grayscale.filter(ImageFilter.SHARPEN)
    return grayscale.point(lambda pixel: 255 if pixel > 150 else 0)


def _prepare_images(image: Any) -> list[Any]:
    from PIL import ImageEnhance, ImageFilter, ImageOps

    enlarged = image.resize((image.width * 2, image.height * 2))
    grayscale = ImageOps.grayscale(enlarged)
    grayscale = ImageOps.autocontrast(grayscale, cutoff=1)
    contrast = ImageEnhance.Contrast(grayscale).enhance(2.8)
    sharpened = contrast.filter(ImageFilter.SHARPEN)
    return [
        sharpened.point(lambda pixel: 255 if pixel > 130 else 0),
        sharpened.point(lambda pixel: 255 if pixel > 180 else 0),
        ImageOps.invert(sharpened).point(lambda pixel: 255 if pixel > 130 else 0),
    ]


def _lines_from_data(data: dict[str, list[Any]], min_confidence: float) -> list[OcrLine]:
    grouped: dict[tuple[int, int], list[tuple[int, int, str]]] = {}
    for index, raw in enumerate(data.get("text", [])):
        text = re.sub(r"\s+", " ", str(raw)).strip()
        try:
            confidence = float(data["conf"][index])
        except (KeyError, ValueError, IndexError):
            confidence = 0
        if not text or confidence < min_confidence or not _looks_like_chat_text(text):
            continue
        block = int(data.get("block_num", [0])[index])
        line = int(data.get("line_num", [index])[index])
        top = int(data.get("top", [index])[index])
        left = int(data.get("left", [index])[index])
        grouped.setdefault((block, line), []).append((top, left, text))

    result: list[OcrLine] = []
    for words in grouped.values():
        words.sort(key=lambda item: item[1])
        text = " ".join(word for _, _, word in words)
        result.append(OcrLine(text=text, left=words[0][1], top=words[0][0]))
    result.sort(key=lambda item: item.top)
    return result


def _looks_like_chat_text(text: str) -> bool:
    letters = sum(character.isalpha() for character in text)
    digits = sum(character.isdigit() for character in text)
    punctuation = sum(
        not character.isalnum() and not character.isspace() for character in text
    )
    return (letters >= 2 or digits >= 2) and letters + digits >= punctuation


def _merge_ocr_lines(lines: list[OcrLine], processed_width: int) -> list[OcrLine]:
    merged: dict[str, OcrLine] = {}
    for line in lines:
        normalized = re.sub(r"\s+", " ", line.text).strip()
        key = normalized.casefold()
        if not key:
            continue
        previous = merged.get(key)
        if previous is None or line.confidence > previous.confidence:
            merged[key] = OcrLine(
                text=normalized,
                left=line.left,
                top=line.top,
                confidence=line.confidence,
                author=_line_author(normalized, line.left, processed_width),
            )
    return sorted(merged.values(), key=lambda line: line.top)


def _line_author(text: str, left: int, processed_width: int) -> str:
    # Sky renders incoming bubbles on the far left and the player's bubbles
    # farther right. The trailing name after the last hyphen is preserved.
    return "player" if left >= int(processed_width * 0.45) else "game"
