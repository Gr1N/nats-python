import os
import socket
import struct
import subprocess
import sys
import threading
import time

import msgpack
import pytest

from pynats import NATSClient
from pynats.exceptions import (
    NATSInvalidSchemeError,
    NATSReadSocketError,
    NATSUnexpectedResponse,
)


@pytest.fixture
def nats_plain_url():
    return os.environ.get("NATS_PLAIN_URL", "nats://127.0.0.1:4222")


@pytest.fixture
def nats_tls_url():
    return os.environ.get("NATS_TLS_URL", "tls://127.0.0.1:4224")


@pytest.fixture
def fake_server():
    """Accept connections, greet them, and pass each one to a handler."""
    servers = []

    def start(handler, host="127.0.0.1", family=socket.AF_INET):
        server = socket.create_server((host, 0), family=family)
        servers.append(server)

        def worker():
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    return
                with conn:
                    conn.sendall(b"INFO {}\r\n")
                    conn.recv(4096)  # CONNECT
                    handler(conn)

        threading.Thread(target=worker, daemon=True).start()
        return server.getsockname()[1]

    yield start

    for server in servers:
        server.close()


def test_import_without_pkg_resources():
    code = "import sys, pynats; assert 'pkg_resources' not in sys.modules"
    subprocess.run([sys.executable, "-W", "error", "-c", code], check=True)


def test_connect_and_close(nats_plain_url):
    client = NATSClient(nats_plain_url, socket_timeout=2)

    client.connect()
    client.ping()
    client.close()


def test_connect_and_close_using_context_manager(nats_plain_url):
    with NATSClient(nats_plain_url, socket_timeout=2) as client:
        client.ping()


def test_connect_ipv6(fake_server):
    port = fake_server(lambda conn: None, host="::1", family=socket.AF_INET6)

    with NATSClient(f"nats://[::1]:{port}", socket_timeout=2) as client:
        assert client._socket.family == socket.AF_INET6


@pytest.mark.parametrize(
    "url,port", [("nats://127.0.0.1", 4222), ("nats://127.0.0.1:4223", 4223)]
)
def test_default_port(url, port):
    assert NATSClient(url)._conn_options.port == port


def test_connect_timeout():
    client = NATSClient("nats://127.0.0.1:4223", socket_timeout=2)

    with pytest.raises(socket.error):
        client.connect()


def test_reconnect(nats_plain_url):
    client = NATSClient(nats_plain_url, socket_timeout=2)

    client.connect()
    client.ping()

    client.reconnect()
    client.ping()

    client.close()


def test_close_and_reconnect_after_server_disconnect(fake_server):
    def reset(conn):
        # close with RST, so that the client socket becomes "not connected"
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))

    client = NATSClient(f"nats://127.0.0.1:{fake_server(reset)}", socket_timeout=2)
    client.connect()
    with pytest.raises(ConnectionResetError):
        client.wait()

    client.reconnect()
    with pytest.raises(ConnectionResetError):
        client.wait()

    client.close()


def test_tls_connect(nats_tls_url):
    client = NATSClient(nats_tls_url, socket_timeout=2)

    client.connect()
    client.ping()
    client.close()


def test_invalid_scheme():
    client = NATSClient("http://127.0.0.1:4224")

    with pytest.raises(NATSInvalidSchemeError):
        client.connect()


def test_server_error_text(fake_server):
    port = fake_server(lambda conn: conn.sendall(b"-ERR 'Authorization Violation'\r\n"))

    with NATSClient(f"nats://127.0.0.1:{port}", socket_timeout=2) as client:
        with pytest.raises(NATSUnexpectedResponse, match="Authorization Violation"):
            client.wait()


def test_subscribe_unsubscribe(nats_plain_url):
    with NATSClient(nats_plain_url, socket_timeout=2) as client:
        sub = client.subscribe(
            "test-subject", callback=lambda x: x, queue="test-queue", max_messages=2
        )
        client.unsubscribe(sub)


def test_subscribe_timeout(nats_plain_url):
    with NATSClient(nats_plain_url, socket_timeout=2) as client:
        sub = client.subscribe(
            "test-subject", callback=lambda x: x, queue="test-queue", max_messages=1
        )

        with pytest.raises(socket.timeout):
            client.wait(count=1)

        client.unsubscribe(sub)


def test_publish(nats_plain_url):
    received = []

    def worker():
        with NATSClient(nats_plain_url, socket_timeout=2) as client:

            def callback(message):
                received.append(message)

            client.subscribe(
                "test-subject", callback=callback, queue="test-queue", max_messages=2
            )
            client.wait(count=2)

    t = threading.Thread(target=worker)
    t.start()

    time.sleep(1)

    with NATSClient(nats_plain_url, socket_timeout=2) as client:
        # publish without payload
        client.publish("test-subject")
        # publish with payload
        client.publish("test-subject", payload=b"test-payload")

    t.join()

    assert len(received) == 2

    assert received[0].subject == "test-subject"
    assert received[0].reply == ""
    assert received[0].payload == b""

    assert received[1].subject == "test-subject"
    assert received[1].reply == ""
    assert received[1].payload == b"test-payload"


def test_request(nats_plain_url):
    def worker():
        with NATSClient(nats_plain_url, socket_timeout=2) as client:

            def callback(message):
                client.publish(message.reply, payload=b"test-callback-payload")

            client.subscribe(
                "test-subject", callback=callback, queue="test-queue", max_messages=2
            )
            client.wait(count=2)

    t = threading.Thread(target=worker)
    t.start()

    time.sleep(1)

    with NATSClient(nats_plain_url, socket_timeout=2) as client:
        # request without payload
        resp = client.request("test-subject")
        assert resp.subject.startswith("_INBOX.")
        assert resp.reply == ""
        assert resp.payload == b"test-callback-payload"

        # request with payload
        resp = client.request("test-subject", payload=b"test-payload")
        assert resp.subject.startswith("_INBOX.")
        assert resp.reply == ""
        assert resp.payload == b"test-callback-payload"

    t.join()


def test_request_msgpack(nats_plain_url):
    def worker():
        with NATSClient(nats_plain_url, socket_timeout=2) as client:

            def callback(message):
                client.publish(
                    message.reply,
                    payload=msgpack.packb(
                        {b"v": 3338} if message.payload else {b"v": 32}
                    ),
                )

            client.subscribe(
                "test-subject", callback=callback, queue="test-queue", max_messages=2
            )
            client.wait(count=2)

    t = threading.Thread(target=worker)
    t.start()

    time.sleep(1)

    with NATSClient(nats_plain_url, socket_timeout=2) as client:
        # request without payload
        resp = client.request("test-subject")
        assert resp.subject.startswith("_INBOX.")
        assert resp.reply == ""
        assert msgpack.unpackb(resp.payload) == {b"v": 32}

        # request with payload
        resp = client.request("test-subject", payload=msgpack.packb("test-payload"))
        assert resp.subject.startswith("_INBOX.")
        assert resp.reply == ""
        assert msgpack.unpackb(resp.payload) == {b"v": 3338}

    t.join()


def test_request_timeout(nats_plain_url):
    with NATSClient(nats_plain_url, socket_timeout=2) as client:
        with pytest.raises(socket.timeout):
            client.request("test-subject")


def test_graceful_shutdown(nats_plain_url):
    def worker(client, connected_event):
        client.connect()
        connected_event.set()
        try:
            client.wait()
        except NATSReadSocketError:
            assert True
        except Exception as e:
            raise AssertionError("unexpected Exception raised") from e

    client = NATSClient(nats_plain_url)
    connected_event = threading.Event()
    thread = threading.Thread(target=worker, args=[client, connected_event])
    thread.start()
    assert connected_event.wait(5), "unable to connect"
    client.close()
    thread.join(5)
    assert not thread.is_alive(), "thread did not finish"


def test_request_with_existing_subscription(nats_plain_url):
    received = []
    with NATSClient(nats_plain_url, socket_timeout=2) as client:

        def callback(message):
            received.append(message)
            client.publish(message.reply, payload=b"response")

        sub = client.subscribe("request-with-subscription", callback=callback)
        response = client.request("request-with-subscription", payload=b"question")

        assert response.payload == b"response"
        assert len(received) == 1
        assert received[0].sid == sub.sid
        assert received[0].payload == b"question"
