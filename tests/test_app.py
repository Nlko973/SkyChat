from fastapi.testclient import TestClient

from skychat.app import create_app
from skychat.config import Settings
from skychat.input import InputError
from skychat.ocr import ChatReader


class FakeReader(ChatReader):
    def read(self):
        return []


class FakeController:
    def __init__(self, active=True):
        self.active = active
        self.sent = []

    def is_sky_active(self):
        return self.active

    def send_message(self, text):
        if not self.active:
            raise InputError("inactive")
        self.sent.append(text)


def test_health_and_index():
    client = TestClient(create_app(Settings(access_token="secret+token/"), FakeReader(), FakeController()))
    assert client.get("/health").json()["ok"] is True
    assert "ocr" in client.get("/health").json()
    assert "SkyChat" in client.get("/").text
    assert client.get("/qr.png").headers["content-type"] == "image/png"
    assert "secret%2Btoken%2F" in client.get("/api/connection").json()["url"]
    assert client.get("/api/connections").json()["urls"]


def test_websocket_history_and_send():
    controller = FakeController()
    with TestClient(create_app(Settings(access_token="secret"), FakeReader(), controller)) as client:
        with client.websocket_connect("/ws?token=secret") as websocket:
            assert websocket.receive_json()["type"] == "history"
            websocket.send_json({"type": "send_message", "text": "Привет"})
            event = websocket.receive_json()
            assert event["type"] == "message"
            assert event["message"]["text"] == "Привет"
    assert controller.sent == ["Привет"]


def test_websocket_rejects_bad_token():
    with TestClient(create_app(Settings(access_token="secret"), FakeReader(), FakeController())) as client:
        try:
            client.websocket_connect("/ws?token=bad")
        except Exception as exc:
            assert "1008" in str(exc)


def test_websocket_stays_connected_after_input_error():
    controller = FakeController(active=False)
    with TestClient(create_app(Settings(access_token="secret"), FakeReader(), controller)) as client:
        with client.websocket_connect("/ws?token=secret") as websocket:
            websocket.receive_json()
            websocket.send_json({"type": "send_message", "text": "Не отправилось"})
            error = websocket.receive_json()
            assert error["type"] == "error"
            controller.active = True
            websocket.send_json({"type": "send_message", "text": "Повтор"})
            event = websocket.receive_json()
            assert event["type"] == "message"
            assert event["message"]["text"] == "Повтор"
