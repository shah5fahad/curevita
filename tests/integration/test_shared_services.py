"""Integration & security tests for File, Notification, and Audit Log core services."""

import asyncio
from io import BytesIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import BackgroundTasks, UploadFile
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine
from app.core.exceptions import AppError, NotFoundError
from app.core.security import hash_password
from app.main import create_app
from app.models.identity import Role, User
from app.models.platform import EmailTemplate
from app.scripts.seed import run_seed
from app.services.audit_service import AuditService
from app.services.file_service import FileService, sanitize_original_filename
from app.services.notification_service import NotificationService, strip_header_newlines

_MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
_MINIMAL_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


def _make_upload(filename: str, content: bytes) -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content))


def _setup(tmp_path: Path):
    db_file = tmp_path / "services.db"
    db_url = f"sqlite:///{db_file}"
    upload_dir = tmp_path / "uploads"

    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with session_factory() as db:
        run_seed(db, admin_email="adm@example.org", admin_password="Admin-Services-Pass-2026!")
        user_role = db.query(Role).filter_by(name="user").one()
        alice = User(
            full_name="Alice",
            email="alice@example.org",
            password_hash=hash_password("Alice-Passphrase-2026!"),
            email_verified=True,
            is_active=True,
            roles=[user_role],
        )
        bob = User(
            full_name="Bob",
            email="bob@example.org",
            password_hash=hash_password("Bob-Passphrase-2026!"),
            email_verified=True,
            is_active=True,
            roles=[user_role],
        )
        db.add_all([alice, bob])
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="services-test-key-" + ("s" * 32),
        database_url=db_url,
        upload_dir=upload_dir,
        max_upload_size_mb=1,
        session_cookie_secure=False,
    )
    return cfg, engine, session_factory, upload_dir


def test_no_standalone_files_api_mounted() -> None:
    app = create_app(enable_trusted_hosts=False)
    client = TestClient(app)
    assert client.get("/api/v1/files/1").status_code == 404
    paths = set(app.openapi()["paths"].keys())
    assert "/api/v1/files" not in paths
    assert "/api/v1/files/{file_id}" not in paths


def test_file_service_validation_storage_and_access_control(tmp_path: Path) -> None:
    cfg, engine, session_factory, upload_dir = _setup(tmp_path)

    # Filename sanitization strips path traversal
    assert sanitize_original_filename("../../etc/passwd.pdf") == "passwd.pdf"

    with session_factory() as db:
        alice = db.query(User).filter_by(email="alice@example.org").one()
        bob = db.query(User).filter_by(email="bob@example.org").one()
        admin = db.query(User).filter_by(email="adm@example.org").one()
        svc = FileService(db, app_settings=cfg)

        # Spoofed PDF containing script payload must be rejected (415)
        with pytest.raises(AppError) as spoof_exc:
            asyncio.run(
                svc.save_upload(
                    _make_upload("evil.pdf", b"<?php echo 'hack'; ?>"),
                    purpose="application",
                    uploaded_by=alice.id,
                )
            )
        assert spoof_exc.value.status_code == 415

        # Unsupported extension rejected (415)
        with pytest.raises(AppError) as ext_exc:
            asyncio.run(
                svc.save_upload(
                    _make_upload("shell.exe", b"MZ..."),
                    purpose="application",
                    uploaded_by=alice.id,
                )
            )
        assert ext_exc.value.status_code == 415

        # Oversize upload rejected (413)
        with pytest.raises(AppError) as size_exc:
            asyncio.run(
                svc.save_upload(
                    _make_upload("big.pdf", _MINIMAL_PDF + (b"x" * (1024 * 1024 + 10))),
                    purpose="application",
                    uploaded_by=alice.id,
                )
            )
        assert size_exc.value.status_code == 413

        # Valid PDF stored under random UUID inside upload_dir
        record = asyncio.run(
            svc.save_upload(
                _make_upload("../../cv.pdf", _MINIMAL_PDF),
                purpose="application",
                uploaded_by=alice.id,
            )
        )
        assert record.original_name == "cv.pdf"
        assert record.mime_type == "application/pdf"
        stored_files = list(upload_dir.rglob("*.pdf"))
        assert len(stored_files) == 1
        assert record.uuid in stored_files[0].name

        # Owner and admin can resolve download target; another user gets 404 (IDOR protection)
        rec_out, disk_path = svc.get_download_target(record.id, alice)
        assert rec_out.id == record.id
        assert disk_path.read_bytes() == _MINIMAL_PDF

        _, admin_path = svc.get_download_target(record.id, admin)
        assert admin_path == disk_path

        with pytest.raises(NotFoundError):
            svc.get_download_target(record.id, bob)
        with pytest.raises(NotFoundError):
            svc.soft_delete(record.id, bob)

        # Public file readable anonymously
        pub = asyncio.run(
            svc.save_upload(
                _make_upload("photo.png", _MINIMAL_PNG),
                purpose="gallery",
                uploaded_by=alice.id,
                is_public=True,
            )
        )
        pub_rec, _ = svc.get_download_target(pub.id, None)
        assert pub_rec.mime_type == "image/png"

        # Owner soft-delete hides record from subsequent access
        svc.soft_delete(record.id, alice)
        with pytest.raises(NotFoundError):
            svc.get_download_target(record.id, alice)

    engine.dispose()


def test_notification_service_and_audit_service(tmp_path: Path) -> None:
    _cfg, engine, session_factory, _upload_dir = _setup(tmp_path)
    sent: list[tuple[str, str, str, str]] = []

    def fake_transport(to_email: str, subject: str, body_text: str, body_html: str) -> None:
        sent.append((to_email, subject, body_text, body_html))

    assert "\n" not in strip_header_newlines("Hello\r\nBcc: evil@example.org")

    with session_factory() as db:
        alice = db.query(User).filter_by(email="alice@example.org").one()

        tpl = db.query(EmailTemplate).filter_by(code="application_submitted").one()
        assert tpl.is_active is True

        svc = NotificationService(db, transport=fake_transport)
        bg = BackgroundTasks()
        subject, _text, html = svc.queue_email(
            bg,
            "alice@example.org",
            "application_submitted",
            {"full_name": "<script>alert(1)</script>", "reference_no": "CRN-AWD-2026-0001"},
        )
        assert "CRN-AWD-2026-0001" in subject
        assert "<script>" not in html
        assert "&lt;script&gt;" in html
        assert len(sent) == 0
        for task in bg.tasks:
            task.func(*task.args, **task.kwargs)
        assert len(sent) == 1

        note = svc.create_in_app_notification(
            alice.id, "Status Update", "Your application was received.", link_url="/dashboard"
        )
        assert len(svc.list_user_notifications(alice.id, unread_only=True)) == 1
        assert svc.mark_read(note.id, user_id=alice.id + 999) is False
        assert svc.mark_read(note.id, user_id=alice.id) is True
        assert len(svc.list_user_notifications(alice.id, unread_only=True)) == 0

        audit = AuditService(db)
        entry = audit.record(
            "payment_record.update",
            actor=alice,
            entity_type="payment_records",
            entity_id=88,
            change_summary={
                "status": ["pending", "paid"],
                "password": "should-never-appear",
                "nested": {"otp_code": "123456", "reset_token": "abc"},
            },
            ip_address="203.0.113.10",
        )
        assert entry.change_summary_json["password"] == "[REDACTED]"
        assert entry.change_summary_json["nested"]["otp_code"] == "[REDACTED]"
        assert entry.change_summary_json["nested"]["reset_token"] == "[REDACTED]"
        assert entry.change_summary_json["status"] == ["pending", "paid"]

        rows, total = audit.list_logs(action="payment_record.update", entity_type="payment_records")
        assert total == 1
        assert rows[0].entity_id == 88

    engine.dispose()
