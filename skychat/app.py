import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .chat import ChatHub
from .config import Settings, get_settings
from .input import InputError, create_window_controller
from .logging_setup import configure_logging
from .models import ChatMessage, ClientMessage
from .ocr import ChatReader, OcrError, WindowsChatReader
from .qr import connection_url, local_ips, qr_png
from .security import token_matches

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"


def create_app(
    settings: Settings | None = None,
    reader: ChatReader | None = None,
    controller=None,
) -> FastAPI:
    config = settings or get_settings()
    log_path = configure_logging(config.log_level, Path(config.log_file))
    logger.info(
        "Starting SkyChat host=%s port=%s window_title=%r input_backend=%s "
        "ocr_region=(width=%s,top=%s,height=%s) log_file=%s",
        config.host,
        config.port,
        config.window_title,
        config.input_backend,
        config.ocr_region_width_ratio,
        config.ocr_region_top_ratio,
        config.ocr_region_height_ratio,
        log_path,
    )
    hub = ChatHub()
    chat_reader = reader or WindowsChatReader(
        config.window_title,
        language=config.ocr_language,
        region_height=config.ocr_region_height,
        region_width_ratio=config.ocr_region_width_ratio,
        region_top_ratio=config.ocr_region_top_ratio,
        region_height_ratio=config.ocr_region_height_ratio,
        min_confidence=config.ocr_min_confidence,
    )
    window_controller = controller or create_window_controller(
        config.window_title,
        backend=config.input_backend,
    )
    stop_event = asyncio.Event()
    ocr_state = {
        "enabled": False,
        "last_success": False,
        "last_error": "OCR временно отключён; используйте трансляцию области чата.",
        "lines": 0,
    }
    last_ocr_error: str | None = None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # OCR publication is intentionally disabled. The live capture preview
        # is currently the reliable way to view the in-game chat.
        task = None
        yield
        stop_event.set()
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    api = FastAPI(title="SkyChat", version="0.1.0", lifespan=lifespan)
    api.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @api.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    @api.get("/health")
    async def health():
        try:
            window_active = window_controller.is_sky_active()
            controller_error = None
        except Exception as exc:
            window_active = False
            controller_error = f"{type(exc).__name__}: {exc}"
            logger.exception("Window status check failed")
        return {
            "ok": True,
            "window_active": window_active,
            "ocr": ocr_state,
            "controller_error": controller_error,
            "connection": connection_url(config.port, config.access_token, config.lan_ip),
            "connection_candidates": [
                connection_url(config.port, config.access_token, address)
                for address in local_ips()
            ],
            "log_file": str(log_path),
        }

    @api.get("/qr.png")
    async def qr_code():
        return Response(qr_png(connection_url(config.port, config.access_token, config.lan_ip)), media_type="image/png")

    @api.get("/ocr-preview.mjpg")
    async def ocr_preview(token: str = Query(default="")):
        if not token_matches(token, config.access_token):
            return Response(status_code=401, content="Invalid access token")
        if not isinstance(chat_reader, WindowsChatReader):
            return Response(status_code=503, content="OCR preview is unavailable")

        async def frames():
            while True:
                try:
                    image = await asyncio.to_thread(chat_reader.capture)
                    buffer = await asyncio.to_thread(_jpeg_bytes, image)
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(buffer)}\r\n\r\n".encode()
                        + buffer
                        + b"\r\n"
                    )
                except OcrError as exc:
                    logger.warning("OCR preview unavailable: %s", exc)
                    return
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("OCR preview failed")
                    return
                await asyncio.sleep(0.01)

        return StreamingResponse(
            frames(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @api.get("/api/connection")
    async def connection():
        url = connection_url(config.port, config.access_token, config.lan_ip)
        logger.info("Connection URL requested: %s", url.split("?")[0])
        return {"url": url}

    @api.get("/api/connections")
    async def connections():
        return {
            "urls": [
                connection_url(config.port, config.access_token, address)
                for address in local_ips()
            ]
        }

    @api.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket, token: str = Query(default="")):
        if not token_matches(token, config.access_token):
            logger.warning("Rejected WebSocket connection from %s: invalid token", websocket.client)
            await websocket.close(code=1008, reason="Invalid access token")
            return
        logger.info("WebSocket connected from %s", websocket.client)
        await hub.connect(websocket)
        try:
            while True:
                try:
                    payload = ClientMessage.model_validate(await websocket.receive_json())
                except ValidationError:
                    await websocket.send_json({"type": "error", "error": "Некорректный формат сообщения."})
                    continue
                text = payload.text.strip()
                if not text:
                    await websocket.send_json({"type": "error", "error": "Сообщение не может быть пустым."})
                    continue
                try:
                    window_controller.send_message(text)
                except InputError as exc:
                    logger.error("Message was not sent to Sky: %s", exc)
                    await websocket.send_json({"type": "error", "error": str(exc)})
                    continue
                except Exception as exc:
                    logger.exception("Unexpected error while sending message to Sky")
                    await websocket.send_json(
                        {
                            "type": "error",
                            "error": f"Ошибка отправки в Sky: {type(exc).__name__}: {exc}",
                        }
                    )
                    continue
                logger.info("Sending user message to Sky: %r", text[:100])
                await hub.publish(ChatMessage(text=text, author="player"))
        except WebSocketDisconnect:
            await hub.disconnect(websocket)
        except Exception:
            await hub.disconnect(websocket)
            logger.exception("WebSocket connection failed")

    return api


def _jpeg_bytes(image) -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=82)
    return buffer.getvalue()


app = create_app()
