import csv
import importlib.util
import pathlib

import pytest

spec = importlib.util.spec_from_file_location(
    "report_qoo10", pathlib.Path(__file__).parents[1] / "scripts" / "report_qoo10.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class _Cur:
    description = [type("C", (), {"name": "seller"}), type("C", (), {"name": "follower_cnt"})]

    def execute(self, q, params=None):
        self.q, self.params = q, params

    def fetchall(self):
        return [("샵A", 100), ("shopB", None)]


class _Conn:
    def cursor(self):
        return _Cur()

    def close(self):
        self.closed = True


def test_write_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(report.psycopg2, "connect", lambda dsn: _Conn())
    path = tmp_path / "out.csv"

    assert report.write_csv(path) == 2

    # Excel 대비 BOM
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["seller", "follower_cnt"]
    assert rows[1] == ["샵A", "100"]
    assert rows[2] == ["shopB", ""]  # NULL 은 빈 칸


def test_send_mail_builds_attachment(tmp_path, monkeypatch):
    path = tmp_path / "qoo10_report_2026-09-06.csv"
    path.write_text("seller\n샵A\n", encoding="utf-8-sig")

    sent = {}

    class _SMTP:
        def __init__(self, host, port):
            sent["host"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, u, p):
            sent["login"] = (u, p)

        def send_message(self, msg):
            sent["msg"] = msg

    monkeypatch.setattr(report.smtplib, "SMTP_SSL", _SMTP)
    monkeypatch.setenv("GMAIL_USER", "me@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "pw")
    monkeypatch.setenv("MAIL_TO", "a@x.com, b@x.com")

    report.send_mail([(path, 2)], 2, "2026-09-06")

    msg = sent["msg"]
    assert sent["host"] == ("smtp.gmail.com", 465)
    assert sent["login"] == ("me@gmail.com", "pw")
    assert msg["To"] == "a@x.com, b@x.com"
    assert "2026-09-06" in msg["Subject"]
    att = list(msg.iter_attachments())
    assert len(att) == 1
    assert att[0].get_filename() == "qoo10_report_2026-09-06.csv"


def test_main_fails_when_a_main_category_is_empty(tmp_path, monkeypatch, capsys):
    """대분류 하나가 통째로 비면 '적게 긁고 깨끗한' 결과가 통과하면 안 된다."""
    monkeypatch.chdir(tmp_path)
    empty_for = list(report.MAIN_CATEGORIES)[2]
    monkeypatch.setattr(report, "write_csv",
                        lambda path, main=None: 0 if main == empty_for else 5)
    sent = []
    monkeypatch.setattr(report, "send_mail", lambda *a: sent.append(a))

    with pytest.raises(SystemExit) as e:
        report.main()

    assert empty_for in str(e.value)
    assert sent == []


def test_main_writes_one_csv_per_main_category(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    calls = []

    def fake(path, main=None):
        calls.append((path, main))
        return 3

    monkeypatch.setattr(report, "write_csv", fake)
    monkeypatch.setattr(report, "send_mail", lambda paths, n, today: None)
    monkeypatch.setenv("MAIL_TO", "a@x.com")   # main() 이 발송 후 출력에 쓴다

    report.main()

    assert [m for _, m in calls] == list(report.MAIN_CATEGORIES)
    for path, main in calls:
        assert report.MAIN_CATEGORIES[main] in path
