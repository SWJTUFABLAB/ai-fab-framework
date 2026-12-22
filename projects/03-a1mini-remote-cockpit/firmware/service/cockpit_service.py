#!/usr/bin/env python3
"""Orange Pi Zero 3 盒子端服务：本地预览、远程推流、心跳与只读打印状态。"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import signal
import socket
import ssl
import struct
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


HEARTBEAT_INTERVAL_S = 30.0


class Backoff:
    """所有重连统一采用 1、2、4…30 秒指数退避。"""

    def __init__(self) -> None:
        self._delay = 1.0

    def reset(self) -> None:
        self._delay = 1.0

    def wait(self, stop: threading.Event) -> None:
        delay = self._delay
        self._delay = min(self._delay * 2.0, 30.0)
        stop.wait(delay)


class StatusStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[str, object] = {
            "network_connected": False,
            "local_camera_connected": False,
            "remote_stream_connected": False,
            "mqtt_connected": False,
            "printing": False,
            "printer_fault": False,
        }

    def update(self, **fields: object) -> None:
        with self._lock:
            self._values.update(fields)

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return dict(self._values)


class LatestJpeg:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._sequence = 0
        self._frame: bytes | None = None

    def publish(self, frame: bytes) -> None:
        with self._condition:
            self._frame = frame
            self._sequence += 1
            self._condition.notify_all()

    def wait(self, sequence: int) -> tuple[int, bytes | None]:
        with self._condition:
            self._condition.wait_for(lambda: self._sequence != sequence, timeout=1.0)
            return self._sequence, self._frame


def _jpeg_frames(stream) -> object:
    """从 ffmpeg 的 MJPEG 原始输出中逐帧切分，不解码、不转码。"""
    buffer = b""
    while True:
        chunk = stream.read(65536)
        if not chunk:
            return
        buffer += chunk
        while True:
            start = buffer.find(b"\xff\xd8")
            if start < 0:
                buffer = buffer[-1:]
                break
            end = buffer.find(b"\xff\xd9", start + 2)
            if end < 0:
                buffer = buffer[start:]
                break
            yield buffer[start : end + 2]
            buffer = buffer[end + 2 :]


class MjpegCapture:
    def __init__(self, device: str, hub: LatestJpeg, status: StatusStore,
                 stop: threading.Event) -> None:
        self.device = device
        self.hub = hub
        self.status = status
        self.stop = stop
        self._process: subprocess.Popen | None = None

    def run(self) -> None:
        retry = Backoff()
        while not self.stop.is_set():
            command = [
                "ffmpeg", "-hide_banner", "-loglevel", "error",
                "-f", "v4l2", "-input_format", "mjpeg",
                "-video_size", "1920x1080", "-framerate", "30",
                "-i", self.device, "-an", "-c:v", "copy",
                "-f", "image2pipe", "pipe:1",
            ]
            try:
                self._process = subprocess.Popen(
                    command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
                )
                for frame in _jpeg_frames(self._process.stdout):
                    self.hub.publish(frame)
                    self.status.update(local_camera_connected=True)
                    retry.reset()
                    if self.stop.is_set():
                        break
            except OSError:
                pass
            finally:
                self.status.update(local_camera_connected=False)
                self._stop_process()
            if not self.stop.is_set():
                retry.wait(self.stop)

    def _stop_process(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if process.stdout:
            process.stdout.close()

    def stop(self) -> None:
        self._stop_process()


def _mjpeg_handler(hub: LatestJpeg, token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:  # noqa: N802 - 标准库接口固定命名
            path = self.path.split("?", 1)[0]
            if path == "/health":
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")
                return
            if path != "/mjpeg":
                self.send_error(404)
                return
            supplied = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if token and not hmac.compare_digest(supplied, token):
                self.send_error(401)
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            sequence = 0
            try:
                while True:
                    next_sequence, frame = hub.wait(sequence)
                    if next_sequence == sequence or frame is None:
                        continue
                    sequence = next_sequence
                    header = (
                        b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                        + str(len(frame)).encode("ascii") + b"\r\n\r\n"
                    )
                    self.wfile.write(header + frame + b"\r\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return

    return Handler


class RemoteRtmpStreamer:
    """复用本地采集帧向既有 RTMP 地址推流，不重复独占摄像头。"""

    def __init__(self, hub: LatestJpeg, url: str, status: StatusStore,
                 stop: threading.Event) -> None:
        self.hub = hub
        self.url = url
        self.status = status
        self.stop = stop
        self._process: subprocess.Popen | None = None

    def command(self) -> list[str]:
        return [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-f", "mjpeg", "-framerate", "30", "-i", "pipe:0",
            "-an", "-vf", "scale=1280:720,fps=15",
            "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
            "-pix_fmt", "yuv420p", "-r", "15", "-g", "30",
            "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "5000k",
            "-f", "flv", self.url,
        ]

    def run(self) -> None:
        retry = Backoff()
        while not self.stop.is_set():
            started = time.monotonic()
            try:
                # 不回显命令和 ffmpeg 日志，避免泄露 RTMP stream key。
                process = subprocess.Popen(
                    self.command(), stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                self._process = process
                self.status.update(remote_stream_connected=True)
                sequence = 0
                while not self.stop.is_set() and process.poll() is None:
                    next_sequence, frame = self.hub.wait(sequence)
                    if next_sequence == sequence or frame is None:
                        continue
                    sequence = next_sequence
                    process.stdin.write(frame)
                    process.stdin.flush()
            except OSError:
                pass
            finally:
                self.status.update(remote_stream_connected=False)
                self._stop_process()
            if time.monotonic() - started >= 60.0:
                retry.reset()
            if not self.stop.is_set():
                retry.wait(self.stop)

    def _stop_process(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass

    def stop(self) -> None:
        self._stop_process()


class HeartbeatSender:
    def __init__(self, device_id: str, url: str, token: str,
                 status: StatusStore, stop: threading.Event) -> None:
        if urlsplit(url).scheme != "https":
            raise ValueError("心跳地址必须使用 HTTPS")
        self.device_id = device_id
        self.url = url
        self.token = token
        self.status = status
        self.stop = stop

    def send_once(self) -> None:
        payload = dict(self.status.snapshot(), device_id=self.device_id, timestamp=int(time.time()))
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        request = urllib.request.Request(
            self.url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        with urllib.request.urlopen(
            request, timeout=10, context=ssl.create_default_context()
        ) as response:
            if not 200 <= response.status < 300:
                raise OSError("心跳返回非成功状态")

    def run(self) -> None:
        retry = Backoff()
        while not self.stop.is_set():
            try:
                self.send_once()
                self.status.update(network_connected=True)
                retry.reset()
            except (OSError, ValueError):
                self.status.update(network_connected=False)
                retry.wait(self.stop)
                continue
            self.stop.wait(HEARTBEAT_INTERVAL_S)


# 以下为最小 MQTT 3.1.1 客户端，只含连接、订阅与保活，不提供发布入口。
def _mqtt_text(value: str) -> bytes:
    raw = value.encode("utf-8")
    if len(raw) > 65535:
        raise ValueError("MQTT 字符串过长")
    return struct.pack("!H", len(raw)) + raw


def _mqtt_packet(header: int, payload: bytes = b"") -> bytes:
    remaining = b""
    length = len(payload)
    while True:
        digit = length % 128
        length //= 128
        remaining += bytes([digit | (128 if length else 0)])
        if not length:
            return bytes([header]) + remaining + payload


def _recv_exact(sock: socket.socket, length: int) -> bytes:
    data = b""
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise ConnectionError("MQTT 连接已关闭")
        data += chunk
    return data


def _read_mqtt_packet(sock: socket.socket) -> tuple[int | None, bytes]:
    try:
        header = _recv_exact(sock, 1)[0]
    except socket.timeout:
        return None, b""
    length = 0
    multiplier = 1
    for _ in range(4):
        digit = _recv_exact(sock, 1)[0]
        length += (digit & 127) * multiplier
        if not digit & 128:
            break
        multiplier *= 128
    else:
        raise ValueError("MQTT 剩余长度非法")
    if length > 1024 * 1024:
        raise ValueError("MQTT 报文过大")
    return header, _recv_exact(sock, length)


class ReadOnlyMqttClient:
    def __init__(self, host: str, port: int, username: str, password: str,
                 topic: str, ca_file: str, device_id: str, status: StatusStore,
                 stop: threading.Event) -> None:
        if topic.rsplit("/", 1)[-1] != "report":
            raise ValueError("只读接口只允许订阅 report 主题")
        self.host, self.port = host, port
        self.username, self.password = username, password
        self.topic, self.ca_file = topic, ca_file
        self.device_id, self.status, self.stop = device_id, status, stop
        self._socket: socket.socket | None = None

    def _open(self) -> socket.socket:
        raw = socket.create_connection((self.host, self.port), timeout=10)
        try:
            context = ssl.create_default_context(cafile=self.ca_file or None)
            sock = context.wrap_socket(raw, server_hostname=self.host)
            sock.settimeout(10)
            flags = 0x02 | (0x80 if self.username else 0) | (0x40 if self.password else 0)
            variable = _mqtt_text("MQTT") + bytes([4, flags]) + struct.pack("!H", 30)
            payload = _mqtt_text(self.device_id)
            if self.username:
                payload += _mqtt_text(self.username)
            if self.password:
                payload += _mqtt_text(self.password)
            sock.sendall(_mqtt_packet(0x10, variable + payload))
            header, response = _read_mqtt_packet(sock)
            if header != 0x20 or len(response) != 2 or response[1] != 0:
                raise ConnectionError("MQTT CONNECT 被拒绝")
            subscribe = struct.pack("!H", 1) + _mqtt_text(self.topic) + b"\x00"
            sock.sendall(_mqtt_packet(0x82, subscribe))
            header, response = _read_mqtt_packet(sock)
            if header != 0x90 or len(response) < 3 or response[-1] == 0x80:
                raise ConnectionError("MQTT SUBSCRIBE 被拒绝")
            sock.settimeout(1.0)
            return sock
        except Exception:
            raw.close()
            raise

    def _consume(self, sock: socket.socket) -> None:
        next_ping = time.monotonic() + 25.0
        while not self.stop.is_set():
            header, payload = _read_mqtt_packet(sock)
            if header is not None and header & 0xF0 == 0x30 and len(payload) >= 2:
                topic_length = struct.unpack("!H", payload[:2])[0]
                if len(payload) >= 2 + topic_length:
                    body = payload[2 + topic_length :]
                    self._update_printer_status(body)
            if time.monotonic() >= next_ping:
                sock.sendall(_mqtt_packet(0xC0))
                next_ping = time.monotonic() + 25.0

    def _update_printer_status(self, payload: bytes) -> None:
        try:
            report = json.loads(payload).get("print", {})
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            return
        fields: dict[str, object] = {}
        for source, target in (
            ("mc_percent", "progress_percent"),
            ("nozzle_temper", "nozzle_temperature_c"),
            ("bed_temper", "bed_temperature_c"),
            ("mc_remaining_time", "remaining_minutes"),
        ):
            if source in report:
                fields[target] = report[source]
        state = str(report.get("gcode_state", "")).upper()
        if state:
            fields.update(
                printer_state=state,
                printing=state == "RUNNING",
                printer_fault=state in {"FAILED", "FAULT", "ERROR"},
            )
        self.status.update(**fields)

    def run(self) -> None:
        retry = Backoff()
        while not self.stop.is_set():
            try:
                self._socket = self._open()
                self.status.update(mqtt_connected=True)
                retry.reset()
                self._consume(self._socket)
            except (OSError, ValueError, ConnectionError):
                pass
            finally:
                self.status.update(mqtt_connected=False)
                self.stop_connection()
            if not self.stop.is_set():
                retry.wait(self.stop)

    def stop_connection(self) -> None:
        sock, self._socket = self._socket, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def stop(self) -> None:
        self.stop_connection()


@dataclass(frozen=True)
class Config:
    device_id: str
    camera: str
    mjpeg_host: str
    mjpeg_port: int
    mjpeg_token: str
    rtmp_url: str
    heartbeat_url: str
    heartbeat_token: str
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    mqtt_serial: str
    mqtt_ca_file: str

    @classmethod
    def from_env(cls) -> "Config":
        env = os.environ.get
        return cls(
            device_id=env("DEVICE_ID", "a1mini-cockpit"),
            camera=env("CAMERA_DEVICE", "/dev/video0"),
            mjpeg_host=env("MJPEG_HOST", "127.0.0.1"),
            mjpeg_port=int(env("MJPEG_PORT", "8080")),
            mjpeg_token=env("MJPEG_TOKEN", ""),
            rtmp_url=env("RTMP_URL", ""),
            heartbeat_url=env("HEARTBEAT_URL", ""),
            heartbeat_token=env("HEARTBEAT_TOKEN", ""),
            mqtt_host=env("MQTT_HOST", ""),
            mqtt_port=int(env("MQTT_PORT", "8883")),
            mqtt_username=env("MQTT_USERNAME", "bblp"),
            mqtt_password=env("MQTT_PASSWORD", ""),
            mqtt_serial=env("MQTT_SERIAL", ""),
            mqtt_ca_file=env("MQTT_CA_FILE", ""),
        )

    def validate(self) -> None:
        if self.heartbeat_url and urlsplit(self.heartbeat_url).scheme != "https":
            raise ValueError("HEARTBEAT_URL 必须使用 HTTPS")
        if self.rtmp_url and urlsplit(self.rtmp_url).scheme not in {"rtmp", "rtmps"}:
            raise ValueError("RTMP_URL 协议必须为 rtmp 或 rtmps")
        if self.mjpeg_host not in {"127.0.0.1", "localhost", "::1"} and not self.mjpeg_token:
            raise ValueError("局域网 MJPEG 必须配置 MJPEG_TOKEN")


class CockpitService:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.stop_event = threading.Event()
        self.status = StatusStore()
        self.hub = LatestJpeg()
        self.capture = MjpegCapture(config.camera, self.hub, self.status, self.stop_event)
        handler = _mjpeg_handler(self.hub, config.mjpeg_token)
        self.httpd = ThreadingHTTPServer((config.mjpeg_host, config.mjpeg_port), handler)
        self.httpd.daemon_threads = True
        self.streamer = (
            RemoteRtmpStreamer(self.hub, config.rtmp_url, self.status, self.stop_event)
            if config.rtmp_url else None
        )
        self.heartbeat = (
            HeartbeatSender(config.device_id, config.heartbeat_url, config.heartbeat_token,
                            self.status, self.stop_event)
            if config.heartbeat_url else None
        )
        self.mqtt = (
            ReadOnlyMqttClient(
                config.mqtt_host, config.mqtt_port, config.mqtt_username,
                config.mqtt_password, f"device/{config.mqtt_serial or '+'}/report",
                config.mqtt_ca_file, config.device_id, self.status, self.stop_event,
            ) if config.mqtt_host else None
        )
        self._threads: list[threading.Thread] = []

    def _start(self, name: str, target) -> None:
        thread = threading.Thread(target=target, name=name, daemon=True)
        thread.start()
        self._threads.append(thread)

    def request_stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        self._start("mjpeg-http", self.httpd.serve_forever)
        self._start("mjpeg-capture", self.capture.run)
        for name, component in (
            ("rtmp-push", self.streamer),
            ("https-heartbeat", self.heartbeat),
            ("mqtt-readonly", self.mqtt),
        ):
            if component is not None:
                self._start(name, component.run)
        try:
            self.stop_event.wait()
        finally:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.capture.stop()
            for component in (self.streamer, self.mqtt):
                if component is not None:
                    component.stop()
            for thread in self._threads:
                thread.join(timeout=3)


def main() -> int:
    parser = argparse.ArgumentParser(description="A1 mini 远程驾驶舱盒子端服务")
    parser.add_argument("--check", action="store_true", help="仅检查环境配置，不启动设备")
    args = parser.parse_args()
    config = Config.from_env()
    try:
        config.validate()
    except ValueError as exc:
        parser.error(str(exc))
    if args.check:
        print("配置检查通过；未启动摄像头、网络连接或服务。")
        return 0

    service = CockpitService(config)
    signal.signal(signal.SIGINT, lambda _signum, _frame: service.request_stop())
    signal.signal(signal.SIGTERM, lambda _signum, _frame: service.request_stop())
    service.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
